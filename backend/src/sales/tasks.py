"""Tâches périodiques de la vente de tickets (planifiées dans CELERY_BEAT_SCHEDULE)."""
from celery import shared_task

from . import services


@shared_task(name="sales.release_expired_orders")
def release_expired_orders_task():
    """Annule les commandes non payées à temps et remet leurs tickets en vente."""
    return services.release_expired_orders()


@shared_task(name="sales.deliver_waiting_orders")
def deliver_waiting_orders_task():
    """Livre les commandes payées qui attendaient un ticket, dès qu'il y en a."""
    return services.deliver_waiting_orders()


@shared_task(name="sales.audit_ledger")
def audit_ledger_task():
    """Contrôle quotidien : chaque paiement reçu a sa ligne de compte, et inversement."""
    return services.audit_ledger()
