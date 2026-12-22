class PaymentsError(Exception):
    """Base de toutes les erreurs du module."""


class InvalidPayment(PaymentsError):
    """Données de création invalides (montant, devise, metadata...)."""


class IdempotencyConflict(PaymentsError):
    """Une clé d'idempotence déjà utilisée l'a été pour une demande différente."""


class UnknownProvider(PaymentsError):
    """Le provider demandé n'est pas configuré."""


class ProviderError(PaymentsError):
    """Le prestataire a échoué ou est injoignable."""


class ProviderRejected(ProviderError):
    """Le prestataire a refusé la demande de façon certaine : le client ne peut pas payer."""


class ProviderUnavailable(ProviderError):
    """Réponse perdue, délai dépassé, prestataire en panne : on ne sait pas si la demande est passée."""

    def __init__(self, message="", *, provider_payout_id=""):
        super().__init__(message)
        # Identifiant du versement chez le prestataire, s'il est connu malgré l'erreur.
        self.provider_payout_id = provider_payout_id


class PayoutNotSupported(PaymentsError):
    """Ce connecteur ne sait pas encore envoyer de versements."""


class InvalidSignature(PaymentsError):
    """La signature du webhook ne correspond pas."""


class InvalidWebhook(PaymentsError):
    """Le contenu du webhook est illisible ou incomplet."""


class AmountMismatch(PaymentsError):
    """Le montant ou la devise confirmés ne correspondent pas au paiement."""
