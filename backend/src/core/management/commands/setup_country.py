"""
Ouvre le Bénin : crée le pays, le prestataire et leur lien.

    python manage.py setup_country                      # simulation (développement)
    python manage.py setup_country --provider fedapay   # vrai prestataire

Sans risque à relancer : un pays déjà configuré garde ses réglages (commission,
retrait minimum...), qui se modifient ensuite dans l'administration.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Country, CountryGateway, PaymentGateway

NAMES = {"fake": "Simulation", "fedapay": "FedaPay"}
NETWORKS = ["MTN", "MOOV", "CELTIIS"]


class Command(BaseCommand):
    help = "Configure le Bénin et son prestataire de paiement"

    def add_arguments(self, parser):
        parser.add_argument("--provider", choices=NAMES, default="fake" if settings.DEBUG else "fedapay")

    @transaction.atomic
    def handle(self, *args, provider, **options):
        if provider not in settings.PAYMENTS["PROVIDERS"]:
            raise CommandError(f"Le prestataire « {provider} » n'est pas disponible ici.")
        gateway, _ = PaymentGateway.objects.update_or_create(
            provider=provider, defaults={"is_active": True}, create_defaults={"name": NAMES[provider], "is_active": True}
        )
        country, created = Country.objects.get_or_create(
            code="BJ",
            defaults={
                "name": "Bénin", "currency": "XOF", "networks": NETWORKS,
                "commission_rate": "12.00", "minimum_payout": 1000, "language": "fr",
            },
        )
        CountryGateway.objects.get_or_create(
            country=country, gateway=gateway, defaults={"networks": country.networks or NETWORKS}
        )
        if provider != "fake":
            # La simulation ne doit pas rester en secours d'un vrai prestataire.
            country.country_gateways.filter(gateway__provider="fake").delete()
        country.is_active = True
        country.full_clean()
        country.save()
        self.stdout.write(self.style.SUCCESS(
            f"Bénin {'créé' if created else 'déjà présent'}, ouvert avec {gateway.name}."
        ))
