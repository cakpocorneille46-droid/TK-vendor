from unittest.mock import patch

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from payments.exceptions import ProviderRejected, ProviderUnavailable
from payments.providers.base import PayoutResult
from payments.providers.fake import FakeProvider
from sales.models import Ledger, Notification
from sales.tests import make_zone

from . import services
from .models import Payout, PayoutDestination

PASSWORD = "motdepasse-solide-1"
SEND = "payments.providers.fake.FakeProvider.send_payout"
FETCH = "payments.providers.fake.FakeProvider.fetch_payout"


def give_money(zone, owner_share=5000, ref="R1"):
    return Ledger.objects.create(
        order_ref=ref, owner_profile=zone.owner.profile.profile_id, owner_email=zone.owner.email,
        zone_public_id=str(zone.public_id), zone_name=zone.name, plan_name="1 heure",
        duration_minutes=60, code=f"C{ref}", username=f"C{ref}", price=owner_share + 600, currency="XOF",
        commission_rate=12, platform_share=600, owner_share=owner_share, payment_ref=f"P{ref}",
    )


@override_settings(DEBUG=True, PAYOUTS_AUTO_SEND=False)
class PayoutServiceTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        self.user = self.zone.owner
        give_money(self.zone)
        services.set_destination(self.user, network="mtn", phone="97000001")

    def ask(self, amount=3000, key="clef-0001"):
        return services.request_payout(self.user, amount=amount, idempotency_key=key)[0]

    def available(self):
        return services.balance(self.user, "XOF")["available"]

    def test_money_leaves_the_balance_as_soon_as_requested(self):
        payout = self.ask()
        self.assertEqual((payout.status, payout.phone, payout.network), ("requested", "+2290197000001", "MTN"))
        self.assertEqual(self.available(), 2000)

    def test_same_key_gives_the_same_payout(self):
        self.assertEqual(self.ask().pk, self.ask().pk)
        with self.assertRaises(services.DuplicateRequest):
            self.ask(amount=1500)

    def test_refusals(self):
        for amount in (999, 5001):
            with self.subTest(amount), self.assertRaises(services.PayoutError):
                self.ask(amount=amount)
        self.ask()
        with self.assertRaises(services.PayoutError):
            self.ask(amount=1000, key="clef-0002")
        self.assertEqual(Payout.objects.count(), 1)

    def test_needs_a_destination(self):
        PayoutDestination.objects.all().delete()
        with self.assertRaises(services.PayoutError):
            self.ask()

    def test_database_allows_one_open_payout(self):
        payout = self.ask()
        payout.pk, payout.public_ref, payout.idempotency_key = None, "AUTRE", "autre-clef"
        with self.assertRaises(IntegrityError), transaction.atomic():
            payout.save(force_insert=True)

    def test_another_owner_money_is_not_counted(self):
        other = make_zone(name="B", email="b@example.com")
        give_money(other, 9000, "R2")
        self.assertEqual(self.available(), 5000)

    def test_success(self):
        payout = services.send_payout(self.ask().pk)
        self.assertEqual(payout.status, "paid")
        self.assertEqual(services.balance(self.user, "XOF"),
                         {"earned": 5000, "pending": 0, "paid": 3000, "available": 2000})
        self.assertEqual(Notification.objects.get().type, "payout_paid")

    def test_certain_refusal_gives_the_money_back(self):
        with patch(SEND, side_effect=ProviderRejected("numéro inconnu")):
            payout = services.send_payout(self.ask().pk)
        self.assertEqual((payout.status, payout.failure_reason), ("failed", "numéro inconnu"))
        self.assertEqual(self.available(), 5000)

    def test_lost_answer_is_never_sent_twice(self):
        payout = self.ask()
        with patch(SEND, side_effect=ProviderUnavailable("coupure", provider_payout_id="77")) as send:
            services.send_payout(payout.pk)
            services.send_payout(payout.pk)
            with override_settings(PAYOUTS_AUTO_SEND=True), patch(FETCH, side_effect=ProviderUnavailable("x")):
                services.reconcile_payouts()
        self.assertEqual(send.call_count, 1)
        payout.refresh_from_db()
        self.assertEqual((payout.status, payout.provider_payout_id), ("processing", "77"))
        self.assertEqual(self.available(), 2000)
        # Le prestataire répond enfin : le retrait se termine.
        self.assertEqual(services.reconcile_payouts(), 1)
        payout.refresh_from_db()
        self.assertEqual(payout.status, "paid")

    def test_pending_then_failed(self):
        with patch(SEND, return_value=PayoutResult("9", "PENDING")):
            payout = services.send_payout(self.ask().pk)
        self.assertEqual(payout.status, "processing")
        with patch(FETCH, return_value=PayoutResult("9", "FAILED")):
            services.reconcile_payouts()
        self.assertEqual(self.available(), 5000)

    def test_finished_payout_never_changes(self):
        payout = services.send_payout(self.ask().pk)
        services.finish_payout(payout.pk, paid=False, source="test")
        payout.refresh_from_db()
        self.assertEqual(payout.status, "paid")

    def test_without_capable_provider_it_waits_for_a_person(self):
        with patch.object(FakeProvider, "supports_payouts", False):
            payout = services.send_payout(self.ask().pk)
        self.assertEqual(payout.status, "requested")
        self.assertEqual(services.finish_payout(payout.pk, paid=True, source="admin").status, "paid")


@override_settings(DEBUG=True)
class PayoutApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone = make_zone()
        self.user = self.zone.owner
        self.user.is_verify = True
        self.user.save()
        profile = self.user.profile
        profile.first_name, profile.last_name, profile.phone = "Ada", "Kossi", "+2290197000001"
        profile.save()
        give_money(self.zone)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def set_destination(self, password=PASSWORD):
        return self.client.put("/api/v1/payouts/destination/",
                               {"network": "MOOV", "phone": "0195000001", "password": password}, format="json")

    def test_password_is_needed_to_change_the_destination(self):
        self.assertEqual(self.set_destination("faux").status_code, 400)
        self.assertFalse(PayoutDestination.objects.exists())
        self.assertEqual(self.set_destination().data, {"network": "MOOV", "phone": "•••• 0001"})

    @override_settings(PAYOUTS_AUTO_SEND=True)
    def test_full_journey(self):
        self.set_destination()
        body = {"amount": 5000, "idempotency_key": "abcdefgh"}
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/v1/payouts/", body, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post("/api/v1/payouts/", body, format="json").status_code, 200)
        balance = self.client.get("/api/v1/payouts/balance/").data
        self.assertEqual((balance["available"], balance["paid"], balance["minimum"]), (0, 5000, 1000))
        rows = self.client.get("/api/v1/payouts/").data["results"]
        self.assertEqual([r["status"] for r in rows], ["paid"])

    def test_refusal_is_readable(self):
        self.set_destination()
        response = self.client.post("/api/v1/payouts/", {"amount": 9999, "idempotency_key": "abcdefgh"}, format="json")
        self.assertEqual((response.status_code, response.data["error"]), (400, "Ce montant dépasse votre solde disponible."))

    def test_login_is_required(self):
        self.assertEqual(APIClient().get("/api/v1/payouts/balance/").status_code, 401)
