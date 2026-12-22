from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, TransactionTestCase, override_settings

from payouts.models import Payout
from sales.models import Ledger, Order

from .models import Country


class SetupCountryTests(TestCase):
    def test_can_be_run_again_without_losing_settings(self):
        call_command("setup_country", provider="fake", stdout=StringIO())
        Country.objects.update(commission_rate=10)
        call_command("setup_country", provider="fedapay", stdout=StringIO())
        country = Country.objects.get()
        self.assertEqual(country.commission_rate, 10)
        self.assertEqual([g.provider for g in country.gateways_for("MTN")], ["fedapay"])
        self.assertEqual(country.uncovered_networks(), [])


class DemoTests(TransactionTestCase):
    @override_settings(DEBUG=True)
    def test_fills_the_database_once(self):
        call_command("create_demo", stdout=StringIO())
        call_command("create_demo", stdout=StringIO())
        call_command("run_periodic_tasks", stdout=StringIO())
        self.assertEqual(Ledger.objects.count(), 48)
        self.assertFalse(Order.objects.exclude(status=Order.Status.DELIVERED).exists())
        self.assertFalse(Payout.objects.exists())

    def test_refused_outside_development(self):
        with self.assertRaises(CommandError):
            call_command("create_demo", stdout=StringIO())
