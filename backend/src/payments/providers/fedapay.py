"""
Connecteur FedaPay (https://fedapay.com) : encaissement Mobile Money sans
redirection, et versements aux exploitants.

Config :
    "fedapay": {
        "CLASS": "payments.providers.fedapay.FedaPayProvider",
        "SECRET_KEY": "sk_...",        # clé secrète du compte
        "WEBHOOK_SECRET": "wh_...",    # secret du webhook, pour vérifier les notifications
        "ENVIRONMENT": "sandbox",      # ou "live"
    }

Encaisser se fait en trois appels : créer la transaction, obtenir un jeton,
puis envoyer la demande sur le téléphone du client. Seul le troisième peut le
débiter : tout échec avant lui est donc un refus certain.

Le contenu d'une notification n'est jamais cru sur parole : elle sert de signal,
et l'état est relu auprès de l'API (reverify_webhook).
"""
import hashlib
import hmac
import json
import time

import requests

from ..exceptions import InvalidPayment, InvalidWebhook, ProviderRejected, ProviderUnavailable
from ..models import Payment
from .base import (
    BaseProvider,
    InitiationResult,
    PayoutResult,
    StatusResult,
    WebhookNotification,
)

BASE_URLS = {
    "sandbox": "https://sandbox-api.fedapay.com/v1",
    "live": "https://api.fedapay.com/v1",
}
TIMEOUT = (5, 25)  # connexion, réponse (secondes)
SIGNATURE_TOLERANCE = 300  # secondes : une notification plus vieille est refusée

# (pays, réseau) -> nom de la méthode chez FedaPay.
MODES = {
    ("BJ", "MTN"): "mtn_open",
    ("BJ", "MOOV"): "moov",
    ("BJ", "CELTIIS"): "sbin",
}
_CURRENCY_BY_ID = {1: "XOF"}

_STATUSES = {
    "created": Payment.Status.PENDING,
    "pending": Payment.Status.PENDING,
    "approved": Payment.Status.SUCCESS,
    "transferred": Payment.Status.SUCCESS,
    "approved_partially_refunded": Payment.Status.SUCCESS,
    "transferred_partially_refunded": Payment.Status.SUCCESS,
    "declined": Payment.Status.FAILED,
    "canceled": Payment.Status.FAILED,
    "expired": Payment.Status.EXPIRED,
    "refunded": Payment.Status.REFUNDED,
}
_PAYOUT_STATUSES = {"sent": "SUCCESS", "failed": "FAILED"}  # le reste : en cours


class _NotFound(ProviderUnavailable):
    pass


def _whole(amount):
    """200 ou 200.0 -> 200. Un montant à centimes n'existe pas en FCFA : on le signale."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount != int(amount):
        return None
    return int(amount)


class FedaPayProvider(BaseProvider):
    supported_methods = ("MOBILE_MONEY",)
    required_metadata = {"MOBILE_MONEY": ("phone_number", "operator")}
    reverify_webhook = True
    supports_payouts = True

    # ─── Appels HTTP ──────────────────────────────────────────────────────

    def _call(self, method, path, **kwargs):
        """
        Un appel à l'API. Lève ProviderRejected pour un refus net (4xx),
        ProviderUnavailable si l'on ne sait pas ce qui s'est passé.
        """
        environment = self.config.get("ENVIRONMENT", "sandbox")
        key = self.config.get("SECRET_KEY")
        if not key or environment not in BASE_URLS:
            raise ProviderRejected("FedaPay n'est pas configuré.")
        try:
            response = requests.request(
                method, BASE_URLS[environment] + path, timeout=TIMEOUT,
                headers={"Authorization": f"Bearer {key}", "Accept": "application/json"}, **kwargs,
            )
        except requests.RequestException as exc:
            # Le nom de l'erreur suffit : son texte peut contenir l'adresse complète.
            raise ProviderUnavailable(f"FedaPay injoignable ({type(exc).__name__}).") from exc
        if response.status_code == 404:
            raise _NotFound("Introuvable chez FedaPay.")
        if response.status_code in (408, 409, 425, 429) or response.status_code >= 500:
            raise ProviderUnavailable(f"FedaPay a répondu {response.status_code}.")
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code >= 400:
            message = data.get("message") if isinstance(data, dict) else ""
            raise ProviderRejected(f"FedaPay a refusé ({response.status_code}) : {message or 'sans détail'}"[:300])
        if not isinstance(data, dict):
            raise ProviderUnavailable("Réponse illisible de FedaPay.")
        return data

    def _prepare(self, method, path, **kwargs):
        """Un appel qui ne peut débiter personne : tout échec est un refus certain."""
        try:
            return self._call(method, path, **kwargs)
        except ProviderUnavailable as exc:
            raise ProviderRejected(str(exc)) from exc

    # ─── Encaisser ────────────────────────────────────────────────────────

    def validate_metadata(self, method, metadata):
        super().validate_metadata(method, metadata)
        self._country_and_mode(metadata)

    @staticmethod
    def _country_and_mode(metadata):
        network = str(metadata["operator"]).upper()
        country = str(metadata.get("country") or "BJ").upper()
        try:
            return country, MODES[(country, network)]
        except KeyError:
            raise InvalidPayment(f"FedaPay ne sert pas {network} au pays {country}.") from None

    def initiate(self, payment):
        country, mode = self._country_and_mode(payment.metadata)
        transaction = self._prepare("POST", "/transactions", json={
            "description": payment.label or "Ticket WiFi",
            "amount": payment.amount,
            "currency": {"iso": payment.currency},
            "merchant_reference": str(payment.reference),
        }).get("v1/transaction") or {}
        transaction_id = transaction.get("id")
        if not transaction_id:
            raise ProviderRejected("FedaPay n'a pas renvoyé d'identifiant de transaction.")
        token = self._prepare("POST", f"/transactions/{transaction_id}/token").get("token")
        if not token:
            raise ProviderRejected("FedaPay n'a pas renvoyé de jeton de paiement.")

        # À partir d'ici, le client peut être débité : une erreur réseau reste ambiguë.
        # L'état sera retrouvé grâce à merchant_reference (voir fetch_status).
        self._call("POST", f"/{mode}", json={
            "token": token,
            "phone_number": {"number": payment.metadata["phone_number"], "country": country.lower()},
        })
        return InitiationResult(provider_payment_id=str(transaction_id))

    def fetch_status(self, payment):
        path = (
            f"/transactions/{payment.provider_payment_id}"
            if payment.provider_payment_id
            else f"/transactions/merchant/{payment.reference}"
        )
        try:
            data = self._call("GET", path, params={"include": "currency"})
        except _NotFound:
            return StatusResult(status=Payment.Status.UNKNOWN)
        transaction = data.get("v1/transaction") or {}
        currency = (transaction.get("currency") or {}).get("iso") or _CURRENCY_BY_ID.get(
            transaction.get("currency_id")
        )
        return StatusResult(
            status=_STATUSES.get(transaction.get("status"), Payment.Status.UNKNOWN),
            amount=_whole(transaction.get("amount")),
            currency=currency,
        )

    # ─── Notifications ────────────────────────────────────────────────────

    def verify_signature(self, body, headers):
        """En-tête X-FEDAPAY-SIGNATURE : « t=<horodatage>,s=<HMAC-SHA256 de "t.corps"> »."""
        secret = self.config.get("WEBHOOK_SECRET", "")
        if not secret:
            return False
        parts = [
            item.strip().split("=", 1)
            for item in headers.get("X-Fedapay-Signature", "").split(",") if "=" in item
        ]
        timestamp = next((value for name, value in parts if name == "t"), "")
        if not (timestamp.isascii() and timestamp.isdigit()):
            return False
        if abs(time.time() - int(timestamp)) > SIGNATURE_TOLERANCE:
            return False
        expected = hmac.new(
            secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256
        ).hexdigest()
        return any(
            hmac.compare_digest(expected.encode(), value.encode())
            for name, value in parts if name == "s"
        )

    def parse_webhook(self, body):
        try:
            event = json.loads(body)
            entity = event["entity"]
            if isinstance(entity, str):  # selon la version de l'API, un objet ou son texte JSON
                entity = json.loads(entity)
            kind = str(event.get("name") or event.get("type") or "")
            if not kind.startswith("transaction."):
                raise InvalidWebhook(f"Événement non géré : {kind!r} (n'activez que transaction.*).")
            return WebhookNotification(
                event_id=str(event.get("id") or ""),
                status=_STATUSES.get(entity.get("status"), Payment.Status.UNKNOWN),
                reference=str(entity.get("merchant_reference") or ""),
                provider_payment_id=str(entity["id"]),
            )
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise InvalidWebhook(f"Webhook illisible : {exc!r}") from exc

    # ─── Verser ───────────────────────────────────────────────────────────

    def send_payout(self, *, amount, currency, destination, reference, idempotency_key):
        """Créer le versement ne déplace pas d'argent ; seul son démarrage le fait."""
        country = destination["country"].upper()
        mode = MODES.get((country, destination["network"].upper()))
        if mode is None:
            raise ProviderRejected(f"FedaPay ne verse pas sur {destination['network']}.")
        phone = {"number": destination["phone"], "country": country.lower()}
        payout = self._prepare("POST", "/payouts", json={
            "amount": amount,
            "currency": {"iso": currency},
            "mode": mode,
            "merchant_reference": reference,
            "customer": {
                "firstname": destination["first_name"],
                "lastname": destination["last_name"],
                "email": destination["email"],
                "phone_number": phone,
            },
        }).get("v1/payout") or {}
        payout_id = payout.get("id")
        if not payout_id:
            raise ProviderRejected("FedaPay n'a pas renvoyé d'identifiant de versement.")
        try:
            started = self._call("PUT", "/payouts/start", json={
                "payouts": [{"id": payout_id, "phone_number": phone}]
            })
        except ProviderUnavailable as exc:
            raise ProviderUnavailable(str(exc), provider_payout_id=str(payout_id)) from exc
        items = started.get("payouts") or started.get("v1/payouts") or []
        status = next((i.get("status") for i in items if i.get("id") == payout_id), None)
        return PayoutResult(str(payout_id), _PAYOUT_STATUSES.get(status, "PENDING"))

    def fetch_payout(self, *, provider_payout_id, reference):
        if not provider_payout_id:
            raise ProviderUnavailable("Identifiant FedaPay inconnu : à vérifier sur leur tableau de bord.")
        payout = self._call("GET", f"/payouts/{provider_payout_id}").get("v1/payout") or {}
        return PayoutResult(
            str(provider_payout_id), _PAYOUT_STATUSES.get(payout.get("status"), "PENDING")
        )
