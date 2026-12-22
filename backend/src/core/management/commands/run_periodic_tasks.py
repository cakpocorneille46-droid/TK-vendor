"""
Exécute les tâches périodiques sans Celery.

    python manage.py run_periodic_tasks           # un passage (à mettre dans cron)
    python manage.py run_periodic_tasks --loop    # en continu, pour le développement
"""
import logging
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from payments.tasks import deliver_due_announcements, reconcile_payments
from payouts.services import reconcile_payouts
from sales.services import deliver_waiting_orders, release_expired_orders

logger = logging.getLogger(__name__)

# Les paiements d'abord : une confirmation retrouvée doit passer avant l'expiration.
TASKS = (
    reconcile_payments,
    deliver_due_announcements,
    release_expired_orders,
    deliver_waiting_orders,
    reconcile_payouts,
)


class Command(BaseCommand):
    help = "Exécute les tâches périodiques (paiements, commandes, retraits)"

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="recommencer en continu")
        parser.add_argument("--interval", type=int, default=60, help="secondes entre deux passages")

    def handle(self, *args, loop, interval, **options):
        while True:
            close_old_connections()
            for task in TASKS:
                try:
                    self.stdout.write(f"{task.__name__} : {task()}")
                except Exception:  # une tâche en panne ne doit pas arrêter les autres
                    logger.exception("Échec de %s", task.__name__)
                    self.stderr.write(f"{task.__name__} : échec, voir les journaux")
            if not loop:
                return
            time.sleep(max(5, interval))
