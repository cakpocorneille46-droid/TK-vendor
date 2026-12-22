"""Provider de simulation pour développer et tester sans vrai prestataire.

Config :
    "fake": {"CLASS": "payments.providers.fake.FakeProvider", "SECRET": "..."}

Le webhook est signé en HMAC-SHA256 (en-tête X-Signature), comme le font la plupart
des vrais prestataires.

Le « résultat du prestataire » est lu dans payment.provider_data["fake_status"],
un champ PRIVÉ que l'appelant ne peut pas écrire (contrairement à metadata).
Ne JAMAIS l'activer en production : il refuse de démarrer hors DEBUG, sauf si
"ALLOW_WITHOUT_DEBUG": True est explicitement ajouté à sa configuration.
"""
import hashlib
import hmac
import json

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from ..exceptions import InvalidWebhook
from ..models import Payment
from ..utils import parse_integer_amount
from .base import (
    BaseProvider,
    InitiationResult,
    PayoutResult,
    StatusResult,
    WebhookNotification,
)

_STATUSES = {
    "success": Payment.Status.SUCCESS,
    "failed": Payment.Status.FAILED,
    "pending": Payment.Status.PENDING,
    "expired": Payment.Status.EXPIRED,
    "unknown": Payment.Status.UNKNOWN,
}


class FakeProvider(BaseProvider):
    supported_methods = ("MOBILE_MONEY", "CARD")
    required_metadata = {"MOBILE_MONEY": ("phone_number", "operator")}
    reverify_webhook = False
    supports_payouts = True

    def __init__(self, name, config):
        if not settings.DEBUG and not config.get("ALLOW_WITHOUT_DEBUG"):
            raise ImproperlyConfigured(
                "Le provider de simulation ne démarre pas hors DEBUG (risque de faux paiements en production)."
            )
        super().__init__(name, config)

    def initiate(self, payment):
        return InitiationResult(
            provider_payment_id=f"fake_{payment.reference.hex}",
            payment_url=f"https://fake-psp.invalid/pay/{payment.reference}",
        )

    def verify_signature(self, body, headers):
        secret = self.config.get("SECRET", "")
        if not secret:
            return False  # sans secret configuré, on refuse tout
        expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        received = headers.get("X-Signature", "")
        return hmac.compare_digest(expected, received)

    def parse_webhook(self, body):
        try:
            data = json.loads(body)
            amount = data.get("amount")
            return WebhookNotification(
                event_id=str(data["event_id"]),
                status=_STATUSES[data["status"]],
                reference=str(data.get("reference", "")),
                provider_payment_id=str(data.get("provider_payment_id", "")),
                amount=parse_integer_amount(amount) if amount is not None else None,
                currency=str(data["currency"]).upper() if data.get("currency") else None,
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise InvalidWebhook(f"Webhook illisible : {exc!r}") from exc

    def fetch_status(self, payment):
        status = payment.provider_data.get("fake_status", "PENDING")
        if status not in Payment.Status.values:
            status = "PENDING"
        return StatusResult(status=status, amount=payment.amount, currency=payment.currency)

    def send_payout(self, *, amount, currency, destination, reference, idempotency_key):
        return PayoutResult(provider_payout_id=f"fake_payout_{reference}", status="SUCCESS")

    def fetch_payout(self, *, provider_payout_id, reference):
        return PayoutResult(provider_payout_id=provider_payout_id, status="SUCCESS")
