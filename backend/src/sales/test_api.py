"""API des ventes de l'exploitant, contrôle comptable et règles liées aux commandes."""
from datetime import datetime, timedelta, timezone as tz

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.services import country_is_locked
from catalog.models import Ticket
from catalog.services import NotEditableError, delete_ticket, delete_zone
from payments.models import Payment
from payments.services import apply_status

from . import reports, services
from .models import Ledger, Notification
from .tests import add_tickets, announce, make_zone, order_for


def sell(case, zone, phone="+2290197000001", network="MTN"):
    order = order_for(zone, phone=phone)
    payment = services.start_payment(order, network=network)
    announce(payment)
    return Ledger.objects.get(order_ref=order.public_ref)


@override_settings(DEBUG=True)
class SalesApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.zone = make_zone()
        add_tickets(self.zone, 6)
        self.other = make_zone(name="Zone B", email="autre@example.com")
        add_tickets(self.other, 2, prefix="B")
        profile = self.zone.owner.profile
        profile.first_name, profile.last_name, profile.phone = "Ada", "Kossi", "+2290197000001"
        profile.save()
        self.zone.owner.is_verify = True
        self.zone.owner.save()
        self.client = APIClient()
        self.client.force_authenticate(self.zone.owner)

    def test_list_only_shows_own_sales_and_no_code(self):
        sale = sell(self, self.zone)
        sell(self, self.other)
        data = self.client.get("/api/v1/sales/").data
        self.assertEqual([row["order_ref"] for row in data["results"]], [sale.order_ref])
        self.assertNotIn("code", data["results"][0])

    def test_filters(self):
        old = sell(self, self.zone)
        Ledger.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=10))
        new = sell(self, self.zone, phone="+2290197000002")
        today = timezone.localdate(timezone=reports.LOCAL_TZ).isoformat()

        def refs(query):
            return [r["order_ref"] for r in self.client.get(f"/api/v1/sales/?{query}").data["results"]]

        self.assertEqual(refs(f"start={today}"), [new.order_ref])
        self.assertEqual(refs(f"search={old.order_ref.lower()}"), [old.order_ref])
        self.assertEqual(refs(f"zone={self.other.public_id}"), [])
        self.assertEqual(self.client.get("/api/v1/sales/?zone=x").status_code, 400)

    def test_summary(self):
        sell(self, self.zone)
        sell(self, self.zone, phone="+2290197000002", network="MOOV")
        old = sell(self, self.zone, phone="+2290197000003")
        Ledger.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=8))
        sell(self, self.other)
        data = self.client.get("/api/v1/sales/summary/?days=7").data
        self.assertEqual(data["totals"], {"count": 2, "gross": 400, "owner_share": 352, "platform_share": 48})
        self.assertEqual(data["previous"]["count"], 1)
        self.assertEqual((len(data["by_day"]), data["by_day"][-1]["gross"]), (7, 400))
        self.assertEqual({r["network"]: r["count"] for r in data["by_network"]}, {"MTN": 1, "MOOV": 1})

    def test_a_day_is_a_day_in_benin(self):
        # 23 h 30 UTC = 0 h 30 le lendemain au Bénin.
        sale = sell(self, self.zone)
        Ledger.objects.filter(pk=sale.pk).update(created_at=datetime(2026, 1, 1, 23, 30, tzinfo=tz.utc))
        day = datetime(2026, 1, 2).date()
        self.assertEqual(reports.between(Ledger.objects.all(), day, day).count(), 1)

    def test_export_neutralises_formulas(self):
        self.zone.name = "=1+1"
        self.zone.save()
        sale = sell(self, self.zone)
        text = self.client.get("/api/v1/sales/export/").content.decode("utf-8-sig")
        self.assertIn(sale.order_ref, text)
        self.assertIn("'=1+1", text)

    def test_waiting_orders(self):
        zone = self.zone
        order = order_for(zone)
        payment = services.start_payment(order, network="MTN")
        services.release_expired_orders(now=timezone.now() + timedelta(hours=1))
        Ticket.objects.filter(zone=zone).update(is_active=False)
        announce(payment)
        rows = self.client.get("/api/v1/sales/waiting/").data
        self.assertEqual([r["public_ref"] for r in rows], [order.public_ref])
        self.assertEqual(rows[0]["customer_phone"], "•••• 0001")
        self.assertEqual(self.client.get("/api/v1/sales/summary/").data["awaiting_ticket"], 1)

    def test_notifications(self):
        for user in (self.zone.owner, self.other.owner):
            Notification.objects.create(owner=user, type="awaiting_ticket", message="x")
        self.assertEqual(self.client.get("/api/v1/sales/notifications/unread_count/").data, {"unread": 1})
        self.assertEqual(self.client.post("/api/v1/sales/notifications/read_all/").data["updated"], 1)
        self.assertEqual(Notification.objects.filter(is_read=False).get().owner, self.other.owner)

    def test_login_is_required(self):
        for path in ("", "summary/", "export/", "waiting/", "notifications/"):
            with self.subTest(path):
                self.assertEqual(APIClient().get(f"/api/v1/sales/{path}").status_code, 401)


@override_settings(DEBUG=True)
class HistoryRulesTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        self.tickets = add_tickets(self.zone, 2)

    def test_country_is_locked_by_the_first_order(self):
        self.assertFalse(country_is_locked(self.zone.owner))
        order_for(self.zone)
        self.assertTrue(country_is_locked(self.zone.owner))

    def test_zone_with_sales_can_be_deleted_and_the_ledger_stays(self):
        sale = sell(self, self.zone)
        delete_zone(self.zone)
        self.assertEqual(Ledger.objects.get().code, sale.code)

    def test_zone_with_a_customer_paying_cannot(self):
        order_for(self.zone)
        with self.assertRaises(NotEditableError):
            delete_zone(self.zone)

    def test_ticket_from_an_expired_order_can_be_deleted(self):
        order = order_for(self.zone)
        ticket = order.ticket_links.get().ticket
        services.release_expired_orders(now=timezone.now() + timedelta(hours=1))
        ticket.refresh_from_db()
        delete_ticket(ticket)
        self.assertEqual(Ticket.objects.count(), 1)


@override_settings(DEBUG=True)
class AuditTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        add_tickets(self.zone, 2)

    def test_clean_books(self):
        sell(self, self.zone)
        self.assertEqual(services.audit_ledger(), {"unrecorded": 0, "wrong_amount": 0, "without_payment": 0})

    def test_finds_each_kind_of_gap(self):
        sale = sell(self, self.zone)
        Ledger.objects.filter(pk=sale.pk).update(price=1, platform_share=0, owner_share=1)
        order = order_for(self.zone, phone="+2290197000009")
        payment = services.start_payment(order, network="MTN")
        apply_status(payment.reference, Payment.Status.SUCCESS, amount=200, currency="XOF", source="t")
        later = timezone.now() + timedelta(hours=1)
        with self.assertLogs("sales.services", "ERROR"):
            report = services.audit_ledger(now=later)
        self.assertEqual(report, {"unrecorded": 1, "wrong_amount": 1, "without_payment": 0})
