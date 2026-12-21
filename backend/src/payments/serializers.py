"""Sérialiseurs de l'API de paiement.

Ils décrivent la FORME des échanges (quels champs, de quel type). Les règles métier
(montant entier, devise valide, moyen supporté par le provider, contenu de metadata,
adresse de retour autorisée...) restent dans services.create_payment : une seule source
de vérité, sinon deux contrôles finissent par se contredire.

C'est pour cela que amount, ttl_minutes et metadata sont des JSONField : on les transmet
tels quels au service, sans que DRF ne les convertisse en silence (par exemple "30" en 30).
"""
from rest_framework import serializers

from .models import Payment


class PaymentCreateSerializer(serializers.Serializer):
    """Demande de paiement : ce que l'app métier envoie. Le module reste aveugle sur son sens."""

    amount = serializers.JSONField(
        help_text="Montant en unités entières (pas de centimes), strictement positif."
    )
    method = serializers.CharField(help_text="Moyen de paiement (ex. MOBILE_MONEY, CARD).")
    caller_reference = serializers.CharField(
        help_text="Référence de l'appelant. Stockée et renvoyée telle quelle, jamais interprétée."
    )
    idempotency_key = serializers.CharField(
        help_text="Clé d'idempotence. Peut aussi venir de l'en-tête Idempotency-Key."
    )

    label = serializers.CharField(
        required=False, allow_blank=True, allow_null=True,
        help_text="Libellé neutre que le payeur peut voir.",
    )
    currency = serializers.CharField(
        required=False, allow_blank=True, allow_null=True,
        help_text="Code à 3 lettres. Valeur par défaut de la configuration si absent.",
    )
    provider = serializers.CharField(
        required=False, allow_blank=True, allow_null=True,
        help_text="Nom du provider. Provider par défaut de la configuration si absent.",
    )
    ttl_minutes = serializers.JSONField(
        required=False, allow_null=True,
        help_text="Durée de validité en minutes (entier). Valeur par défaut si absent.",
    )
    metadata = serializers.JSONField(
        required=False, allow_null=True,
        help_text="Informations propres au moyen choisi (téléphone, opérateur, e-mail, return_url...).",
    )


class PaymentSerializer(serializers.ModelSerializer):
    """Ce que l'API révèle d'un paiement.

    metadata et provider_data ne sortent jamais (numéros de téléphone, données du prestataire).
    Les anomalies et l'état des annonces ne sont pas exposés non plus : ils concernent
    l'administrateur du module, pas l'app métier.
    """

    class Meta:
        model = Payment
        fields = [
            "reference", "caller_reference", "status", "amount", "currency",
            "provider", "method", "payment_url",
            "created_at", "expires_at", "confirmed_at",
        ]
        read_only_fields = fields
