"""
Remplit une base de développement pour essayer l'application tout de suite :
un exploitant, deux zones, des tarifs, des tickets et deux semaines de ventes.

    python manage.py create_demo

Développement uniquement (DEBUG). Sans effet si l'exploitant de démonstration a
déjà des zones.
"""
import random
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from accounts.management.commands.populate_accounts import TEST_PASSWORD
from catalog import services as catalog
from catalog.models import Ticket, WiFiZone
from payments.models import Payment
from payments.services import apply_status
from payouts.services import set_destination
from sales import services as sales
from sales.models import Ledger, Order

ZONES = (("Akpakpa Wi-Fi", "Cotonou", "Akpakpa"), ("Calavi Wi-Fi", "Abomey-Calavi", "Zogbadjè"))
PLANS = (("1 heure", 60, 200, 60), ("3 heures", 180, 400, 45), ("Pass journée", 1440, 600, 6))
PAST_SALES = 48


class Command(BaseCommand):
    help = "Crée des données de démonstration (développement uniquement)"

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Cette commande ne tourne qu'en développement (DEBUG=True).")
        call_command("setup_country", provider="fake", stdout=self.stdout)
        call_command("populate_accounts", count=1, stdout=self.stdout)
        owner = get_user_model().objects.get(email="test1@example.com")
        if owner.wifi_zones.exists():
            self.stdout.write("Les données de démonstration existent déjà.")
        else:
            self._fill(owner)
        path = reverse("shop:zone", args=[owner.wifi_zones.first().public_id])
        self.stdout.write(self.style.SUCCESS(f"Page d'achat : http://localhost:8000{path}"))
        self.stdout.write(f"Espace exploitant : test1@example.com / {TEST_PASSWORD}")

    def _fill(self, owner):
        rng = random.Random(7)
        for index, (name, city, area) in enumerate(ZONES):
            zone = catalog.create_zone(owner=owner, name=name, city=city, area=area)
            for plan_name, duration, price, stock in PLANS:
                catalog.create_plan(zone, plan_name, duration, price)
                Ticket.objects.bulk_create(
                    Ticket(zone=zone, code=code, username=code, duration=duration)
                    for code in (f"{'AC'[index]}{duration}-{rng.randrange(16**5):05x}{n:02d}" for n in range(stock))
                )
        set_destination(owner, network="MTN", phone="0197000001")

        zones = list(WiFiZone.objects.filter(owner=owner))
        now = timezone.now()
        for n in range(PAST_SALES):
            # Plus de ventes sur la semaine en cours que sur la précédente.
            age = rng.uniform(0, 7) if rng.random() < 0.6 else rng.uniform(7, 14)
            self._sell(rng, rng.choice(zones), n, now - timedelta(days=age))

    def _sell(self, rng, zone, n, when):
        """Une vraie vente, par le parcours normal, puis datée dans le passé."""
        plan = rng.choices(PLANS, weights=(6, 4, 0.3))[0]
        order = sales.create_order(
            zone_public_id=zone.public_id, duration_minutes=plan[1], customer_phone=f"+2290197{n:06d}"
        )
        payment = sales.start_payment(order, network=rng.choices(["MTN", "MOOV", "CELTIIS"], weights=(6, 3, 1))[0])
        with transaction.atomic():
            apply_status(
                payment.reference, Payment.Status.SUCCESS, amount=payment.amount,
                currency=payment.currency, source="demonstration",
            )
        Order.objects.filter(pk=order.pk).update(created_at=when, paid_at=when, delivered_at=when)
        Ledger.objects.filter(order_ref=order.public_ref).update(created_at=when)
        Payment.objects.filter(pk=payment.pk).update(created_at=when, confirmed_at=when)
