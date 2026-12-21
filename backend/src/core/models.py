from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .fields import ReseauxField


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
    nom = models.CharField(max_length=100)
    is_active = models.BooleanField(
        "active",
        default=False,
        help_text="Permet de couper un prestataire sans le supprimer.",
    )

    class Meta:
        ordering = ["nom"]
        verbose_name = "prestataire de paiement"
        verbose_name_plural = "prestataires de paiement"

    def __str__(self):
        return self.nom


class CountryQuerySet(models.QuerySet):
    def actifs(self):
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
    nom = models.CharField(max_length=100)
    devise = models.CharField(
        max_length=3,
        help_text="Code ISO 4217 de la monnaie, par exemple XOF.",
    )
    reseaux = ReseauxField(
        "réseaux Mobile Money",
        blank=True,
        help_text="Réseaux disponibles dans ce pays, séparés par des virgules : MTN, MOOV, CELTIIS.",
    )
    taux_commission = models.DecimalField(
        "taux de commission (%)",
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Part de chaque vente gardée par la plateforme, par exemple 12.00.",
    )
    retrait_minimum = models.PositiveIntegerField(
        "retrait minimum",
        help_text="Montant entier, dans la devise du pays (sans décimales).",
    )
    langue = models.CharField(max_length=5, default="fr")
    is_active = models.BooleanField(
        "ouvert aux nouveaux exploitants",
        default=False,
        help_text="Un pays n'est proposé aux exploitants qu'une fois activé.",
    )

    objects = CountryQuerySet.as_manager()

    class Meta:
        ordering = ["nom"]
        verbose_name = "pays"
        verbose_name_plural = "pays"

    def __str__(self):
        return self.nom

    def clean(self):
        super().clean()
        if self.is_active and not (self.pk and self.prestataires.exists()):
            raise ValidationError(
                {
                    "is_active": "Un pays ne peut être activé que s'il a au moins un "
                    "prestataire de paiement. Enregistrez-le, ajoutez ses prestataires, "
                    "puis activez-le."
                }
            )
        if self.pk:
            utilises = {r for lien in self.prestataires.all() for r in lien.reseaux}
            retires = sorted(utilises - set(self.reseaux))
            if retires:
                raise ValidationError(
                    {
                        "reseaux": "Ces réseaux sont encore utilisés par un prestataire : "
                        f"{', '.join(retires)}."
                    }
                )

    def reseaux_non_couverts(self):
        """Réseaux du pays qu'aucun prestataire actif ne sait encaisser."""
        couverts = set()
        for lien in self.prestataires.select_related("gateway"):
            if lien.gateway.is_active:
                couverts.update(lien.reseaux)
        return [r for r in self.reseaux if r not in couverts]

    def gateways_pour(self, reseau):
        """
        Les prestataires actifs qui servent ce réseau dans ce pays, du plus
        prioritaire au moins prioritaire (le suivant sert de secours).
        """
        liens = self.prestataires.filter(gateway__is_active=True).select_related(
            "gateway"
        )
        return [
            lien.gateway
            for lien in liens.order_by("priorite", "id")
            if reseau.upper() in lien.reseaux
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
        related_name="prestataires",
        verbose_name="pays",
    )
    gateway = models.ForeignKey(
        PaymentGateway,
        on_delete=models.PROTECT,
        related_name="pays_servis",
        verbose_name="prestataire",
    )
    reseaux = ReseauxField(
        "réseaux servis",
        help_text="Réseaux que ce prestataire encaisse dans ce pays (parmi ceux du pays).",
    )
    priorite = models.PositiveSmallIntegerField(
        "priorité",
        default=1,
        help_text="1 = essayé en premier. Sert à départager deux prestataires sur un même réseau.",
    )

    class Meta:
        ordering = ["country", "priorite", "id"]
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
        if not self.reseaux:
            raise ValidationError({"reseaux": "Indiquez au moins un réseau."})
        if self.country_id:
            inconnus = [r for r in self.reseaux if r not in self.country.reseaux]
            if inconnus:
                raise ValidationError(
                    {
                        "reseaux": "Réseaux absents de la configuration du pays : "
                        f"{', '.join(inconnus)}."
                    }
                )
