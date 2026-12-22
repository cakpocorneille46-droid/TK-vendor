"""La page d'achat publique."""
import re
import uuid

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from unittest.mock import patch

from catalog.models import Plan, Ticket
from payments.exceptions import ProviderRejected
from payments.models import Payment

from .models import Ledger, Order
from .tests import add_tickets, make_zone


@override_settings(DEBUG=True)
class ShopTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone = make_zone()
        add_tickets(self.zone, 3)
        self.url = reverse("shop:zone", args=[self.zone.public_id])

    def buy(self, token=None, **changes):
        data = {"plan": "60", "network": "MTN", "phone": "0197000001",
                "token": token or uuid.uuid4().hex, **changes}
        return self.client.post(self.url, data)

    def test_shows_offers_without_leaking_codes(self):
        page = self.client.get(self.url)
        self.assertContains(page, "1 heure")
        self.assertContains(page, "200 FCFA")
        self.assertNotContains(page, "T0")
        # CELTIIS n'a pas de prestataire actif : il n'est pas proposé.
        self.assertNotContains(page, "CELTIIS")
        self.assertLess(len(page.content), 12_000)

    def test_full_purchase(self):
        response = self.buy()
        order = Order.objects.get()
        url = reverse("shop:order", args=[order.public_ref])
        self.assertRedirects(response, url)
        self.assertEqual((order.customer_phone, order.network, order.country_code), ("+2290197000001", "MTN", "BJ"))
        page = self.client.get(url)
        self.assertContains(page, "Validez sur votre téléphone")
        self.assertContains(page, 'http-equiv="refresh"')
        self.assertNotContains(page, "fake-psp")

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("shop:simulate", args=[order.public_ref]), {"outcome": "success"})
        page = self.client.get(url)
        sale = Ledger.objects.get()
        self.assertContains(page, sale.code)
        self.assertNotContains(page, 'http-equiv="refresh"')
        self.assertEqual((sale.network, sale.provider, sale.country_code), ("MTN", "fake", "BJ"))
        self.assertEqual((sale.platform_share, sale.owner_share), (24, 176))
        # Le ticket se retrouve ensuite avec la référence, même mal tapée.
        ref = order.public_ref.lower()
        self.assertRedirects(self.client.get(reverse("shop:find-order"), {"ref": f"{ref[:6]} {ref[6:]}"}), url)
        self.assertContains(self.client.get(self.url), "Voir mon dernier achat")

    def test_refused_payment_puts_the_ticket_back(self):
        self.buy()
        order = Order.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("shop:simulate", args=[order.public_ref]), {"outcome": "failed"})
        self.assertContains(self.client.get(reverse("shop:order", args=[order.public_ref])), "pas abouti")
        self.assertEqual(Ticket.objects.filter(status="available").count(), 3)

    def test_provider_refusal_frees_the_ticket_at_once(self):
        with patch("payments.providers.fake.FakeProvider.initiate", side_effect=ProviderRejected("non")):
            response = self.buy()
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'role="alert"', status_code=400)
        self.assertEqual(Ticket.objects.filter(status="available").count(), 3)
        self.assertEqual(Order.objects.get().status, "failed")

    def test_double_tap_creates_one_order(self):
        token = uuid.uuid4().hex
        first, second = self.buy(token), self.buy(token)
        self.assertEqual(first.url, second.url)
        self.assertEqual((Order.objects.count(), Payment.objects.count()), (1, 1))

    def test_bad_input_creates_nothing(self):
        for changes in ({"phone": "12"}, {"network": "CELTIIS"}, {"plan": "abc"}, {"plan": "61"}, {"token": "x"}):
            with self.subTest(changes):
                self.assertEqual(self.buy(**changes).status_code, 400)
        self.assertFalse(Order.objects.exists())

    def test_typed_text_is_escaped(self):
        page = self.buy(phone='"><script>x</script>')
        self.assertNotContains(page, "<script>", status_code=400)

    def test_out_of_stock_and_closed_zone(self):
        Ticket.objects.all().delete()
        self.assertContains(self.client.get(self.url), "Aucun ticket en vente")
        type(self.zone).objects.update(is_active=False)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.get(reverse("shop:zone", args=[uuid.uuid4()])).status_code, 404)

    def test_inactive_plan_is_hidden(self):
        Plan.objects.create(zone=self.zone, name="Cachée", duration=90, price=100, is_active=False)
        self.assertNotContains(self.client.get(self.url), "Cachée")

    def test_unknown_order(self):
        self.assertEqual(self.client.get(reverse("shop:order", args=["ABCDEFGHJKMN"])).status_code, 404)

    def test_no_simulation_outside_development(self):
        self.buy()
        order = Order.objects.get()
        with override_settings(DEBUG=False):
            url = reverse("shop:simulate", args=[order.public_ref])
            self.assertEqual(self.client.post(url, {"outcome": "success"}).status_code, 404)
        order.refresh_from_db()
        self.assertEqual(order.status, "pending")

    def test_username_and_password_are_both_shown(self):
        Ticket.objects.exclude(username="T0").delete()
        Ticket.objects.update(username="wifi-user")
        self.buy()
        order = Order.objects.get()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("shop:simulate", args=[order.public_ref]), {"outcome": "success"})
        page = self.client.get(reverse("shop:order", args=[order.public_ref])).content.decode()
        self.assertTrue(re.search("wifi-user.*Mot de passe", page, re.S))
