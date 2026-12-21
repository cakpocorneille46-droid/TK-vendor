"""Tâches périodiques : réconciliation avec le prestataire et livraison des annonces dues.

À lancer régulièrement (toutes les 1 à 5 minutes) :
  - cron :   python manage.py reconcile_payments
  - Celery : planifier les tâches "payments.reconcile" et "payments.reannounce"
            (cette dernière livre les annonces dues ; son nom est conservé pour vos planifications)
"""
import logging
from collections import Counter
from datetime import timedelta

from django.utils import timezone

from . import conf
from .exceptions import AmountMismatch, PaymentsError
from .models import Announcement, Anomaly, Payment
from .providers import get_provider
from .services import apply_status, deliver_announcement, flag_anomaly

logger = logging.getLogger(__name__)

Status = Payment.Status
AnomalyKind = Anomaly.Kind


def reconcile_payments(min_age_minutes=2, expired_window_hours=48, limit=500):
    """Interroge le prestataire pour les paiements dont le résultat n'est pas connu.

    Sont vérifiés : les paiements PENDING et UNKNOWN assez anciens, et les EXPIRED récents
    (le client a pu payer après notre délai). Retourne un bilan, ex. {"success": 2, "errors": 1, ...}.
    """
    now = timezone.now()
    references = list(
        Payment.objects.filter(
            status__in=[Status.PENDING, Status.UNKNOWN],
            created_at__lte=now - timedelta(minutes=min_age_minutes),
        ).order_by("created_at").values_list("reference", flat=True)[:limit]
    ) + list(
        Payment.objects.filter(
            status=Status.EXPIRED,
            expires_at__gte=now - timedelta(hours=expired_window_hours),
        ).order_by("expires_at").values_list("reference", flat=True)[:limit]
    )

    report = Counter()
    for reference in references:
        try:
            _reconcile_one(reference, now, report)
        except AmountMismatch:
            # Déjà enregistré comme anomalie sur le paiement (sans nouvelle alerte).
            report["anomalies"] += 1
        except PaymentsError:
            logger.exception("Réconciliation impossible pour %s", reference)
            report["errors"] += 1
    report["checked"] = len(references)
    return dict(report)


def _reconcile_one(reference, now, report):
    payment = Payment.objects.get(reference=reference)
    original_status = payment.status
    provider = get_provider(payment.provider)

    if payment.status == Status.PENDING and not payment.provider_payment_id:
        # L'initiation n'a jamais été confirmée (plantage en plein milieu, par exemple) :
        # on ne sait pas si le prestataire a reçu la demande.
        payment = apply_status(
            reference, Status.UNKNOWN, source="reconciliation",
            note="Initiation jamais confirmée : état incertain.",
        )

    result = provider.fetch_status(payment)  # ProviderError => compté en erreur, statut inchangé

    target = result.status
    if target == Status.PENDING and payment.status == Status.PENDING \
            and payment.expires_at and payment.expires_at <= now:
        target = Status.EXPIRED

    final = apply_status(
        reference, target, amount=result.amount, currency=result.currency, source="reconciliation"
    )

    if final.status == Status.UNKNOWN:
        limit = timedelta(hours=conf.get("UNKNOWN_ALERT_HOURS"))
        if now - final.created_at > limit:
            flag_anomaly(
                AnomalyKind.STUCK_UNKNOWN,
                f"Statut inconnu depuis plus de {conf.get('UNKNOWN_ALERT_HOURS')} h : vérification manuelle.",
                payment=final, source="reconciliation",
            )
    if final.status != original_status:
        report[final.status.lower()] += 1


def deliver_due_announcements(limit=500):
    """Livre les annonces dont l'échéance est passée : c'est le filet de sécurité de l'annonce.

    Couvre : serveur planté après le commit, récepteur en erreur, app métier indisponible.
    Le délai avant chaque nouvel essai est porté par la ligne elle-même (next_attempt_at).
    Retourne un bilan, ex. {"checked": 3, "delivered": 2, "failed": 1}.
    """
    ids = list(
        Announcement.objects.filter(
            status=Announcement.DeliveryStatus.PENDING,
            next_attempt_at__lte=timezone.now(),
        ).order_by("next_attempt_at").values_list("pk", flat=True)[:limit]
    )
    report = Counter(checked=len(ids))
    for announcement_id in ids:
        report["delivered" if deliver_announcement(announcement_id) else "failed"] += 1
    return dict(report)


# Ancien nom, conservé pour les commandes et planifications existantes.
reannounce_pending = deliver_due_announcements


try:  # Celery est optionnel
    from celery import shared_task
except ImportError:
    pass
else:

    @shared_task(name="payments.reconcile")
    def reconcile_task():
        return reconcile_payments()

    @shared_task(name="payments.reannounce")
    def reannounce_task():
        return deliver_due_announcements()
