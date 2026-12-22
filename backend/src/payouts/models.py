import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.constants import PUBLIC_ID_ALPHABET


def generate_payout_ref():
    return "".join(secrets.choice(PUBLIC_ID_ALPHABET) for _ in range(12))


class PayoutDestination(models.Model):
    """Le compte Mobile Money sur lequel un exploitant reçoit ses retraits."""

    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payout_destination",
        verbose_name="exploitant",
    )
    network = models.CharField("réseau", max_length=20)
    phone = models.CharField("numéro", max_length=20)
    updated_at = models.DateTimeField("modifié le", auto_now=True)

    class Meta:
        verbose_name = "compte de retrait"
        verbose_name_plural = "comptes de retrait"

    def __str__(self):
        return f"{self.network} {self.phone}"


class Payout(models.Model):
    """
    Un retrait demandé par un exploitant.

    Son montant est déduit du solde dès la demande, et rendu uniquement si le
    retrait échoue : la même somme ne peut donc jamais être retirée deux fois.
    """

    class Status(models.TextChoices):
        REQUESTED = "requested", "Demandé"
        PROCESSING = "processing", "En cours d'envoi"
        PAID = "paid", "Versé"
        FAILED = "failed", "Échoué"

    OPEN_STATUSES = (Status.REQUESTED, Status.PROCESSING)

    public_ref = models.CharField(
        "référence", max_length=12, unique=True, default=generate_payout_ref, editable=False
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payouts",
        verbose_name="exploitant",
    )
    # Clé fournie par l'application : une demande envoyée deux fois n'en crée qu'une.
    idempotency_key = models.CharField(max_length=64)

    amount = models.PositiveIntegerField("montant")
    currency = models.CharField("devise", max_length=3)
    country_code = models.CharField("pays", max_length=2)
    # Copie du compte de retrait au moment de la demande.
    network = models.CharField("réseau", max_length=20)
    phone = models.CharField("numéro", max_length=20)

    status = models.CharField(
        "statut", max_length=12, choices=Status.choices, default=Status.REQUESTED
    )
    provider = models.CharField("prestataire", max_length=50, blank=True)
    provider_payout_id = models.CharField(max_length=150, blank=True)
    failure_reason = models.CharField("motif d'échec", max_length=255, blank=True)

    created_at = models.DateTimeField("demandé le", auto_now_add=True)
    sent_at = models.DateTimeField("envoyé le", null=True, blank=True)
    finished_at = models.DateTimeField("terminé le", null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "retrait"
        verbose_name_plural = "retraits"
        indexes = [
            models.Index(fields=["owner", "status"]),
            models.Index(fields=["status", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="payout_amount_positive"),
            models.UniqueConstraint(
                fields=["owner", "idempotency_key"], name="payout_idempotency_key_unique"
            ),
            # Garde-fou de la base : un seul retrait ouvert à la fois par exploitant.
            models.UniqueConstraint(
                fields=["owner"],
                condition=Q(status__in=["requested", "processing"]),
                name="payout_one_open_per_owner",
            ),
        ]

    def __str__(self):
        return f"{self.public_ref} · {self.amount} {self.currency} · {self.get_status_display()}"


class PayoutEvent(models.Model):
    """Journal d'un retrait : on y ajoute des lignes, on n'en modifie jamais."""

    payout = models.ForeignKey(Payout, on_delete=models.CASCADE, related_name="events")
    status = models.CharField("statut", max_length=12, choices=Payout.Status.choices)
    source = models.CharField("origine", max_length=150)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField("date", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "événement"

    def __str__(self):
        return f"{self.payout_id} · {self.status}"
