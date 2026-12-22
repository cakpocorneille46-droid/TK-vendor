import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

PUBLIC_REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
PUBLIC_REF_LENGTH = 12


def generate_public_ref():
    return "".join(secrets.choice(PUBLIC_REF_ALPHABET) for _ in range(PUBLIC_REF_LENGTH))


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "En attente de paiement"
        AWAITING_TICKET = "awaiting_ticket", "Payée, en attente de ticket"
        DELIVERED = "delivered", "Livrée"
        FAILED = "failed", "Échouée"

    public_ref = models.CharField(
        max_length=PUBLIC_REF_LENGTH,
        unique=True,
        default=generate_public_ref,
        editable=False,
    )
    owner_profile = models.CharField(max_length=32)
    owner_email = models.EmailField()

    zone_public_id = models.CharField(max_length=36)
    zone_name = models.CharField(max_length=255)
    plan_name = models.CharField(max_length=255)
    duration_minutes = models.PositiveIntegerField()
    price = models.PositiveIntegerField()
    currency = models.CharField(max_length=3)

    customer_phone = models.CharField(max_length=20)
    # Pays, réseau Mobile Money et prestataire de la transaction (vides pour les
    # lignes antérieures à ces colonnes).
    country_code = models.CharField(max_length=2, blank=True, default="")
    network = models.CharField(max_length=20, blank=True, default="")

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    # Fin de la réservation du ticket : passé ce délai, une commande encore en
    # attente de paiement est annulée et son ticket est libéré.
    expires_at = models.DateTimeField()
    paid_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "expires_at"]),
            models.Index(fields=["status", "paid_at"]),
            models.Index(fields=["owner_profile", "status"]),
            models.Index(fields=["zone_public_id", "duration_minutes", "status"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name="order_price_positive",
            ),
            models.CheckConstraint(
                condition=Q(duration_minutes__gt=0),
                name="order_duration_positive",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=["awaiting_ticket", "delivered"])
                | Q(paid_at__isnull=False),
                name="order_paid_status_requires_paid_at",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="delivered", delivered_at__isnull=False)
                    | (~Q(status="delivered") & Q(delivered_at__isnull=True))
                ),
                name="order_delivered_iff_delivered_at",
            ),
        ]

    def __str__(self):
        return f"{self.public_ref} ({self.status})"


class OrderTicket(models.Model):
    """
    Le lien entre une commande et le ticket qui lui est réservé.

    Un ticket est réservé dès la création de la commande. Si la commande
    expire, le lien est « libéré » (released_at) mais conservé : on garde
    l'historique de qui a eu quel ticket, et le ticket peut être réattribué.

    Garanties de la base de données, sur les liens non libérés :
    - une commande a au plus un ticket ;
    - un ticket est lié à au plus une commande.
    """

    order = models.ForeignKey(
        Order,
        on_delete=models.PROTECT,
        related_name="ticket_links",
    )
    ticket = models.ForeignKey(
        "catalog.Ticket",
        on_delete=models.PROTECT,
        related_name="order_links",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["order"],
                condition=Q(released_at__isnull=True),
                name="orderticket_one_active_per_order",
            ),
            models.UniqueConstraint(
                fields=["ticket"],
                condition=Q(released_at__isnull=True),
                name="orderticket_one_active_per_ticket",
            ),
        ]

    def __str__(self):
        state = "libéré" if self.released_at else "is_active"
        return f"{self.order_id} / {self.ticket_id} ({state})"


class Ledger(models.Model):
    owner_profile = models.CharField(max_length=32)
    owner_email = models.EmailField()
    order_ref = models.CharField(max_length=PUBLIC_REF_LENGTH, unique=True)

    zone_public_id = models.CharField(max_length=36)
    zone_name = models.CharField(max_length=255)
    plan_name = models.CharField(max_length=255)
    duration_minutes = models.PositiveIntegerField()
    code = models.CharField(max_length=255)
    username = models.CharField(max_length=255, blank=True, default="")

    price = models.PositiveIntegerField()
    currency = models.CharField(max_length=3)
    commission_rate = models.PositiveSmallIntegerField(
        help_text="Points de base (1200 = 12 %).",
    )
    platform_share = models.PositiveIntegerField()
    owner_share = models.PositiveIntegerField()

    payment_ref = models.CharField(max_length=255, unique=True)
    # Pays, réseau Mobile Money et prestataire de la transaction (vides pour les
    # lignes antérieures à ces colonnes).
    country_code = models.CharField(max_length=2, blank=True, default="")
    network = models.CharField(max_length=20, blank=True, default="")
    provider = models.CharField(max_length=50, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner_profile", "created_at"]),
            models.Index(fields=["owner_profile", "zone_public_id", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gt=0),
                name="ledger_price_positive",
            ),
            models.CheckConstraint(
                condition=Q(duration_minutes__gt=0),
                name="ledger_duration_positive",
            ),
            models.CheckConstraint(
                condition=Q(commission_rate__lte=10000),
                name="ledger_commission_rate_max",
            ),
            models.CheckConstraint(
                condition=Q(platform_share__lte=models.F("price")),
                name="ledger_platform_share_max",
            ),
            models.CheckConstraint(
                condition=Q(platform_share__exact=models.F("price") - models.F("owner_share")),
                name="ledger_shares_sum_to_price",
            ),
            models.CheckConstraint(
                condition=~Q(code=""),
                name="ledger_code_not_empty",
            ),
            models.CheckConstraint(
                condition=~Q(payment_ref=""),
                name="ledger_payment_ref_not_empty",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Une ligne du cahier de compte ne peut pas être modifiée.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Une ligne du cahier de compte ne peut pas être supprimée.")

    def __str__(self):
        return f"{self.order_ref} : {self.price} {self.currency}"


class Notification(models.Model):
    class Type(models.TextChoices):
        AWAITING_TICKET = "awaiting_ticket", "Client en attente de ticket"
        PAYOUT_PAID = "payout_paid", "Retrait versé"
        PAYOUT_FAILED = "payout_failed", "Retrait échoué"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    type = models.CharField(max_length=30, choices=Type.choices)
    message = models.TextField()
    is_read = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "created_at"]),
            models.Index(fields=["owner", "is_read"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(is_read=True, read_at__isnull=False)
                    | Q(is_read=False, read_at__isnull=True)
                ),
                name="notification_read_iff_read_at",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.is_read and self.read_at is None:
            self.read_at = timezone.now()
        elif not self.is_read:
            self.read_at = None
        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "is_read" in update_fields:
            kwargs["update_fields"] = {*update_fields, "read_at"}
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.owner_id} {self.type}"
