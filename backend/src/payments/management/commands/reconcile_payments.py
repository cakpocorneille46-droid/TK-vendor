from django.core.management.base import BaseCommand

from payments.tasks import reannounce_pending, reconcile_payments


class Command(BaseCommand):
    help = "Vérifie auprès du prestataire les paiements au résultat incertain, puis ré-annonce les résultats non acquittés."

    def handle(self, *args, **options):
        self.stdout.write(f"Réconciliation : {reconcile_payments()}")
        self.stdout.write(f"Ré-annonces : {reannounce_pending()}")
