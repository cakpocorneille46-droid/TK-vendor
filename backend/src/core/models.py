from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .fields import NetworksField


class PaymentGateway(models.Model):
    """
    Un prestataire de paiement : l'intermédiaire technique dont on appelle
    l'API pour encaisser un  paiement.
    """

    provider = models.CharField(
        max_length=50,
        unique=True,
        help_text="Identifiant technique stable du prestataire : il sert à choisir le connecteur.",
    )
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(
        "active",
        default=False,
        help_text="Permet de couper un prestataire sans le supprimer.",
    )

    class Meta:
        ordering = ["name"]
        verbose_name = "prestataire de paiement"
        verbose_name_plural = "prestataires de paiement"

    def __str__(self):
        return self.name


class CountryQuerySet(models.QuerySet):
    def active(self):
        """Les pays ouverts aux nouveaux exploitants."""
        return self.filter(is_active=True)


class Country(models.Model):
    """
    Un pays où la plateforme peut opérer, avec sa configuration propre.
    """

    code = models.CharField(
        "code ISO",
        max_length=2,
        unique=True,
        help_text="Code ISO 3166-1 sur 2 lettres, par exemple BJ.",
    )
    name = models.CharField(max_length=100)
    currency = models.CharField(
        max_length=3,
        help_text="Code ISO 4217 de la monnaie, par exemple XOF.",
    )
    networks = NetworksField(
        "réseaux Mobile Money",
        blank=True,
        help_text="Réseaux disponibles dans ce pays, séparés par des virgules : MTN, MOOV, CELTIIS.",
    )
    commission_rate = models.DecimalField(
        "taux de commission (%)",
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Part de chaque vente gardée par la plateforme, par exemple 12.00.",
    )
    minimum_payout = models.PositiveIntegerField(
        "retrait minimum",
        help_text="Montant entier, dans la devise du pays (sans décimales).",
    )
    language = models.CharField(max_length=5, default="fr")
    is_active = models.BooleanField(
        "ouvert aux nouveaux exploitants",
        default=False,
        help_text="Un pays n'est proposé aux exploitants qu'une fois activé.",
    )

    objects = CountryQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        verbose_name = "pays"
        verbose_name_plural = "pays"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.is_active and not (self.pk and self.country_gateways.exists()):
            raise ValidationError(
                {
                    "is_active": "Un pays ne peut être activé que s'il a au moins un "
                    "prestataire de paiement. Enregistrez-le, ajoutez ses prestataires, "
                    "puis activez-le."
                }
            )
        if self.pk:
            used = {r for link in self.country_gateways.all() for r in link.networks}
            removed = sorted(used - set(self.networks))
            if removed:
                raise ValidationError(
                    {
                        "networks": "Ces réseaux sont encore utilisés par un prestataire : "
                        f"{', '.join(removed)}."
                    }
                )

    def uncovered_networks(self):
        """Réseaux du pays qu'aucun prestataire actif ne sait encaisser."""
        covered = set()
        for link in self.country_gateways.select_related("gateway"):
            if link.gateway.is_active:
                covered.update(link.networks)
        return [r for r in self.networks if r not in covered]

    def gateways_for(self, network):
        """
        Les prestataires actifs qui servent ce réseau dans ce pays, du plus
        prioritaire au moins prioritaire (le suivant sert de secours).
        """
        links = self.country_gateways.filter(gateway__is_active=True).select_related(
            "gateway"
        )
        return [
            link.gateway
            for link in links.order_by("priority", "id")
            if network.upper() in link.networks
        ]


class CountryGateway(models.Model):
    """
    Quel prestataire sert quels réseaux dans quel pays. Un pays peut avoir
    plusieurs prestataires, et un même réseau peut être servi par plusieurs
    d'entre eux : la priorité décide lequel est essayé en premier.
    """

    country = models.ForeignKey(
        Country,
        on_delete=models.CASCADE,
        related_name="country_gateways",
        verbose_name="pays",
    )
    gateway = models.ForeignKey(
        PaymentGateway,
        on_delete=models.PROTECT,
        related_name="served_countries",
        verbose_name="prestataire",
    )
    networks = NetworksField(
        "réseaux servis",
        help_text="Réseaux que ce prestataire encaisse dans ce pays (parmi ceux du pays).",
    )
    priority = models.PositiveSmallIntegerField(
        "priorité",
        default=1,
        help_text="1 = essayé en premier. Sert à départager deux prestataires sur un même réseau.",
    )

    class Meta:
        ordering = ["country", "priority", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["country", "gateway"], name="unique_gateway_par_pays"
            ),
        ]
        verbose_name = "prestataire du pays"
        verbose_name_plural = "prestataires du pays"

    def __str__(self):
        return f"{self.country} / {self.gateway}"

    def clean(self):
        super().clean()
        if not self.networks:
            raise ValidationError({"networks": "Indiquez au moins un réseau."})
        if self.country_id:
            unknown = [r for r in self.networks if r not in self.country.networks]
            if unknown:
                raise ValidationError(
                    {
                        "networks": "Réseaux absents de la configuration du pays : "
                        f"{', '.join(unknown)}."
                    }
                )
