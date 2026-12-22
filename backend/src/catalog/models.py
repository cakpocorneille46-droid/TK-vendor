import uuid

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower


class WiFiZone(models.Model):
    """
    Une WiFi zone : un lieu où l'exploitant vend de l'accès à internet.
    """

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="wifi_zones",
        verbose_name="exploitant",
    )
    
    public_id = models.UUIDField(
        "identifiant public",
        default=uuid.uuid4,
        unique=True,
        editable=False,
        help_text="Identifiant visible dans l'adresse du bouton d'achat.",
    )
    
    name = models.CharField(max_length=100)
    
    city = models.CharField(
        "ville",
        max_length=100,
        help_text="Par exemple « Cotonou ».",
    )
    
    area = models.CharField(
        "quartier",
        max_length=100,
        help_text="Par exemple « Akpakpa ».",
    )
    
    is_active = models.BooleanField(
        "active",
        default=True,
        help_text="L'achat en ligne ne fonctionne plus pour une zone inactive.",
    )
    
    created_at = models.DateTimeField("créée le", auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "WiFi-zone"
        verbose_name_plural = "WiFi-zones"
        constraints = [
            models.UniqueConstraint(
                "owner", Lower("name"), name="wifizone_owner_name_ci_unique"
            ),
        ]

    def __str__(self):
        return self.name


class Plan(models.Model):
    """
    Un tarif d'une WiFi zone : une durée de connexion vendue à un prix.
    """

    zone = models.ForeignKey(
        "catalog.WiFiZone",
        on_delete=models.CASCADE,
        related_name="plans",
        verbose_name="WiFi-zone",
    )
    name = models.CharField(
        max_length=100,
        help_text="Par exemple « 1 heure » ou « Pass journée ».",
    )
    duration = models.PositiveIntegerField(
        "durée (minutes)",
        validators=[MinValueValidator(1)],
        help_text="Durée de connexion en minutes : 60 pour 1 heure, 1440 pour 1 jour.",
    )
    price = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
        help_text="Montant entier, dans la devise du pays de l'exploitant (sans décimales).",
    )
    is_active = models.BooleanField(
        "actif",
        default=True,
        help_text="Un tarif inactif n'est plus proposé à l'achat, sans être supprimé.",
    )
    created_at = models.DateTimeField("créé le", auto_now_add=True)

    class Meta:
        ordering = ["duration", "price"]
        verbose_name = "tarif"
        verbose_name_plural = "tarifs"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(duration__gt=0),
                name="plan_duration_positive",
            ),
            models.CheckConstraint(
                condition=models.Q(price__gt=0),
                name="plan_price_positive",
            ),
            models.UniqueConstraint(
                "zone", Lower("name"), name="plan_zone_name_ci_unique"
            ),
            models.UniqueConstraint(
                "zone", "duration", name="plan_zone_duration_unique"
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.zone})"


class TicketQuerySet(models.QuerySet):
    def sellable(self):
        """Tickets que l'on peut vendre : actifs et disponibles."""
        return self.filter(is_active=True, status=Ticket.Status.AVAILABLE)


class Ticket(models.Model):
    """
   Un identifiant et un code de connexion généré par le routeur de l'exploitant, importé puis vendu.
    """

    class Status(models.TextChoices):
        AVAILABLE = "available", "Disponible"
        RESERVED = "reserved", "Réservé"
        SOLD = "sold", "Vendu"

    zone = models.ForeignKey(
        "catalog.WiFiZone",
        on_delete=models.CASCADE,
        related_name="tickets",
        verbose_name="WiFi zone",
    )
    code = models.CharField(
        max_length=64,
        help_text="Mot de passe saisi par le client (identique à l'identifiant pour un ticket voucher).",
    )
    username = models.CharField(
        "identifiant",
        max_length=64,
        help_text="Identifiant saisi par le client (identique au code pour un ticket voucher).",
    )
    duration = models.PositiveIntegerField(
        "durée (minutes)",
        validators=[MinValueValidator(1)],
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.AVAILABLE,
    )
    reserved_at = models.DateTimeField(
        "réservé le",
        null=True,
        blank=True,
        help_text="Sert à libérer un ticket réservé puis abandonné (mécanisme complet en phase 4).",
    )
    delivered_at = models.DateTimeField(
        "livré le",
        null=True,
        blank=True,
        help_text="Renseigné si et seulement si le ticket est vendu.",
    )
    is_active = models.BooleanField(
        "actif",
        default=True,
        help_text="Un ticket inactif n'est jamais vendu, sans être supprimé.",
    )
    created_at = models.DateTimeField("créé le", auto_now_add=True)

    objects = TicketQuerySet.as_manager()

    class Meta:
        ordering = ["created_at", "id"]
        verbose_name = "ticket"
        verbose_name_plural = "tickets"
        indexes = [
            models.Index(
                fields=["zone", "duration", "status", "is_active"],
                name="ticket_sale_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(duration__gt=0),
                name="ticket_duration_positive",
            ),
            # L'identifiant est ce que le routeur reconnaît : il est unique par zone.
            models.UniqueConstraint(
                fields=["zone", "username"],
                name="ticket_zone_username_unique",
            ),
            # Ni identifiant ni code vide. Les espaces sont retirés avant l'écriture
            # (save(), services, import), donc un texte d'espaces devient vide.
            models.CheckConstraint(
                condition=~models.Q(username=""),
                name="ticket_username_not_blank",
            ),
            models.CheckConstraint(
                condition=~models.Q(code=""),
                name="ticket_code_not_blank",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="sold", delivered_at__isnull=False)
                    | (~models.Q(status="sold") & models.Q(delivered_at__isnull=True))
                ),
                name="ticket_sold_iff_delivered",
            ),
        ]

    def save(self, *args, **kwargs):
        self.code = (self.code or "").strip()
        self.username = (self.username or "").strip()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} ({self.zone})"
