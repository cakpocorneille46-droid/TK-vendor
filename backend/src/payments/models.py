import uuid

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Payment(models.Model):
    """Un paiement : l'argent demandé, son état, et ce que dit le prestataire.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "En attente"
        SUCCESS = "SUCCESS", "Reçu"
        FAILED = "FAILED", "Échoué"
        EXPIRED = "EXPIRED", "Expiré"
        UNKNOWN = "UNKNOWN", "Inconnu"
        REFUNDED = "REFUNDED", "Remboursé"

    class Method(models.TextChoices):
        """Valeurs connues. Le champ `method` reste libre (voir plus bas) :
        c'est le provider qui déclare les moyens qu'il supporte."""

        MOBILE_MONEY = "MOBILE_MONEY", "Mobile Money"
        CARD = "CARD", "Carte"

    TRANSITIONS = {
        "PENDING": {"SUCCESS", "FAILED", "EXPIRED", "UNKNOWN"},
        "UNKNOWN": {"PENDING", "SUCCESS", "FAILED", "EXPIRED"},
        "EXPIRED": {"SUCCESS"},
        "SUCCESS": {"REFUNDED"},
        "FAILED": set(),
        "REFUNDED": set(),
    }

    # États qui sont des résultats à annoncer (PENDING et UNKNOWN n'en sont pas).
    ANNOUNCEABLE_STATUSES = {"SUCCESS", "FAILED", "EXPIRED", "REFUNDED"}

    # -- Identité
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    caller_reference = models.CharField(max_length=100, db_index=True)
    idempotency_key = models.CharField(max_length=200, unique=True)

    # -- Ce qui est demandé
    amount = models.PositiveBigIntegerField(validators=[MinValueValidator(1)])
    currency = models.CharField(max_length=3)
    method = models.CharField(max_length=30)
    provider = models.CharField(max_length=50)
    label = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    # -- Ce que dit le prestataire
    provider_payment_id = models.CharField(max_length=150, blank=True, db_index=True)
    payment_url = models.URLField(max_length=1000, blank=True)
    provider_data = models.JSONField(default=dict, blank=True, editable=False)

    # -- État
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)

    # -- Dates
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.reference} · {self.amount} {self.currency} · {self.status}"

    def can_transition_to(self, new_status):
        return new_status in self.TRANSITIONS.get(self.status, set())


class PaymentEvent(models.Model):
    """Journal de ce qui arrive à un paiement, pour le support.

    On y ajoute des lignes, on n'en modifie jamais.
    """

    class Kind(models.TextChoices):
        CREATED = "CREATED", "Création"
        STATUS_CHANGE = "STATUS_CHANGE", "Changement de statut"
        ANOMALY = "ANOMALY", "Anomalie"
        ANOMALY_RESOLVED = "ANOMALY_RESOLVED", "Anomalie résolue"
        ANNOUNCED = "ANNOUNCED", "Résultat annoncé"

    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="events")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    from_status = models.CharField(max_length=10, blank=True)
    to_status = models.CharField(max_length=10, blank=True)
    source = models.CharField(max_length=30, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.payment_id} · {self.kind} {self.from_status}→{self.to_status}"


class Announcement(models.Model):
    """Un résultat à annoncer à l'application de vente : une file de travail.

    Chaque ligne est créée dans la MÊME transaction que le changement d'état du
    paiement : il ne peut donc jamais exister un paiement « reçu » sans annonce.
    La livraison est réessayée tant que le destinataire n'a pas réussi.
    """

    class Kind(models.TextChoices):
        SUCCESS = "SUCCESS", "Reçu"
        FAILED = "FAILED", "Échoué"
        EXPIRED = "EXPIRED", "Expiré"
        REFUNDED = "REFUNDED", "Remboursé"

    class DeliveryStatus(models.TextChoices):
        PENDING = "PENDING", "À livrer"
        DELIVERED = "DELIVERED", "Livré"

    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name="announcements")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    # Copie des données à l'instant de l'événement (montant, état, références…).
    payload = models.JSONField(default=dict, blank=True)

    status = models.CharField(
        max_length=10, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING
    )
    attempts = models.PositiveIntegerField(default=0)
    last_error = models.TextField(blank=True)
    next_attempt_at = models.DateTimeField(default=timezone.now)

    created_at = models.DateTimeField(auto_now_add=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            # Un même résultat n'est annoncé qu'une fois. « Expiré » puis « Reçu »
            # sont deux types différents : les deux restent possibles.
            models.UniqueConstraint(fields=["payment", "kind"], name="unique_announcement_per_payment_kind"),
        ]
        indexes = [
            models.Index(fields=["status", "next_attempt_at"]),
        ]

    def __str__(self):
        return f"{self.payment_id} · {self.kind} · {self.status}"


class Anomaly(models.Model):
    """Un problème à examiner à la main : une liste de travail, ouverte ou résolue.

    Elle peut exister sans paiement (webhook pour une référence inconnue).
    Le rattrapage repasse sur les mêmes paiements à chaque cycle : la
    `fingerprint` évite de recréer la même anomalie ; si elle se reproduit,
    on incrémente `occurrences` et on met à jour `last_seen_at`.
    """

    class Kind(models.TextChoices):
        AMOUNT_MISMATCH = "AMOUNT_MISMATCH", "Montant différent"
        CURRENCY_MISMATCH = "CURRENCY_MISMATCH", "Devise différente"
        UNKNOWN_REFERENCE = "UNKNOWN_REFERENCE", "Référence inconnue"
        IMPOSSIBLE_TRANSITION = "IMPOSSIBLE_TRANSITION", "État impossible reçu"
        STUCK_UNKNOWN = "STUCK_UNKNOWN", "Resté inconnu trop longtemps"
        ANNOUNCEMENT_FAILING = "ANNOUNCEMENT_FAILING", "Annonce qui échoue à répétition"

    class State(models.TextChoices):
        OPEN = "OPEN", "Ouverte"
        RESOLVED = "RESOLVED", "Résolue"

    payment = models.ForeignKey(
        Payment, null=True, blank=True, on_delete=models.SET_NULL, related_name="anomalies"
    )
    kind = models.CharField(max_length=30, choices=Kind.choices)
    # Identifie « le même problème » : par exemple "AMOUNT_MISMATCH:<reference>"
    # ou "UNKNOWN_REFERENCE:<référence reçue>". Calculée par le service.
    fingerprint = models.CharField(max_length=200)
    detail = models.TextField(blank=True)  # attendu / reçu, en clair
    source = models.CharField(max_length=30, blank=True)  # webhook, reconciliation, creation

    occurrences = models.PositiveIntegerField(default=1)
    first_seen_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(default=timezone.now)

    state = models.CharField(max_length=10, choices=State.choices, default=State.OPEN)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-last_seen_at"]
        constraints = [
            # Une seule anomalie OUVERTE par problème. Une fois résolue, une
            # récidive crée une nouvelle ligne.
            models.UniqueConstraint(
                fields=["fingerprint"],
                condition=models.Q(state="OPEN"),
                name="unique_open_anomaly_per_fingerprint",
            ),
        ]
        indexes = [
            models.Index(fields=["state", "last_seen_at"]),
        ]

    def __str__(self):
        return f"{self.kind} · {self.state} · x{self.occurrences}"


class WebhookEvent(models.Model):
    """Journal de chaque webhook reçu (audit et débogage)."""

    provider = models.CharField(max_length=50)
    event_id = models.CharField(max_length=150, blank=True)
    payment = models.ForeignKey(
        Payment, null=True, blank=True, on_delete=models.SET_NULL, related_name="webhooks"
    )
    body = models.TextField()
    headers = models.JSONField(default=dict, blank=True)
    signature_valid = models.BooleanField(null=True)
    processed = models.BooleanField(default=False)
    error = models.TextField(blank=True)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "event_id"],
                condition=~models.Q(event_id=""),
                name="unique_webhook_event_per_provider",
            ),
        ]

    def __str__(self):
        return f"{self.provider} · {self.event_id or '?'} · {self.received_at:%Y-%m-%d %H:%M}"
