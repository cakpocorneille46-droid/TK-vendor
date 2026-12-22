from celery import shared_task

from . import services


@shared_task(name="payouts.reconcile")
def reconcile_payouts_task():
    """Suit les retraits en cours auprès du prestataire."""
    return services.reconcile_payouts()
