from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from ..exceptions import InvalidPayment, PayoutNotSupported


@dataclass(frozen=True)
class InitiationResult:
    provider_payment_id: str
    # Lien où rediriger le client (vide si paiement « push », ex. Mobile Money)
    payment_url: str = ""


@dataclass(frozen=True)
class StatusResult:
    status: str  # une valeur de Payment.Status ("PENDING", "SUCCESS", ...)
    amount: Optional[int] = None
    currency: Optional[str] = None


@dataclass(frozen=True)
class WebhookNotification:
    event_id: str
    status: str
    reference: str = ""            # notre référence, si le prestataire la renvoie
    provider_payment_id: str = ""  # l'identifiant côté prestataire
    amount: Optional[int] = None
    currency: Optional[str] = None


@dataclass(frozen=True)
class PayoutResult:
    provider_payout_id: str
    status: str  # "PENDING", "SUCCESS" ou "FAILED"


class BaseProvider(ABC):
    """Un connecteur traduit le langage du module vers celui d'un prestataire.

    Il déclare ce qu'il supporte, puis implémente les quatre opérations :
    lancer un paiement, vérifier son état, recevoir une notification, verser.
    """

    # Moyens de paiement supportés (ex. ("MOBILE_MONEY",)).
    supported_methods = ()

    # Clés exigées dans metadata, par moyen. Vérifiées à la création, avec un message clair.
    # Ex. {"MOBILE_MONEY": ("phone_number", "operator")}
    required_metadata = {}

    # True : après un webhook, on rappelle l'API du prestataire pour confirmer
    reverify_webhook = False

    # True si send_payout et fetch_payout sont implémentés.
    supports_payouts = False

    def __init__(self, name, config):
        self.name = name
        self.config = config

    def validate_metadata(self, method, metadata):
        """Contrôle metadata pour ce moyen. Lève InvalidPayment. À surcharger pour contrôler les formats."""
        for key in self.required_metadata.get(method, ()):
            value = metadata.get(key)
            if value is None or (isinstance(value, str) and not value.strip()):
                raise InvalidPayment(f"Le champ metadata '{key}' est obligatoire pour le moyen {method}.")

    @abstractmethod
    def initiate(self, payment) -> InitiationResult:
        """Crée le paiement chez le prestataire.

        Lève ProviderRejected si le refus est certain, ProviderUnavailable (ou toute
        autre ProviderError) si on ne sait pas si la demande est passée.
        """

    @abstractmethod
    def verify_signature(self, body: bytes, headers) -> bool:
        """True seulement si le webhook vient bien du prestataire."""

    @abstractmethod
    def parse_webhook(self, body: bytes) -> WebhookNotification:
        """Transforme le corps du webhook. Lève InvalidWebhook si illisible.

        Les montants doivent être des entiers : un montant décimal est refusé.
        """

    @abstractmethod
    def fetch_status(self, payment) -> StatusResult:
        """Interroge le prestataire (par son identifiant, ou à défaut par notre référence).

        Renvoie UNKNOWN si le prestataire ne sait pas répondre. Lève ProviderError si injoignable.
        """

    def send_payout(self, *, amount, currency, destination, reference, idempotency_key) -> PayoutResult:
        """Envoie un versement.

        `destination` : dict avec phone, network, country, first_name, last_name, email.
        Lève ProviderRejected si l'argent n'est certainement PAS parti ; toute autre
        exception signifie « résultat inconnu », et le versement ne sera jamais renvoyé.
        """
        raise PayoutNotSupported(f"Le provider {self.name!r} ne gère pas encore les versements.")

    def fetch_payout(self, *, provider_payout_id, reference) -> PayoutResult:
        """Demande l'état d'un versement déjà envoyé."""
        raise PayoutNotSupported(f"Le provider {self.name!r} ne gère pas encore les versements.")
