"""API HTTP du module de paiement, en ViewSets DRF.

Deux ViewSets, à enregistrer sur le routeur du projet :

    PaymentViewSet  -> POST  <préfixe>/               créer un paiement
                       GET   <préfixe>/<reference>/   consulter un paiement
    WebhookViewSet  -> POST  <préfixe>/webhooks/<provider>/   notification du prestataire

Les erreurs suivent le format standard de DRF : {"detail": "..."}.
"""
from rest_framework import mixins, status, viewsets
from rest_framework.exceptions import APIException, NotFound
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from . import conf, services
from .auth import ApiTokenAuthentication
from .exceptions import (
    IdempotencyConflict,
    InvalidPayment,
    InvalidSignature,
    InvalidWebhook,
    ProviderError,
    UnknownProvider,
)
from .models import Payment
from .serializers import PaymentCreateSerializer, PaymentSerializer

UUID_REGEX = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


# --------------------------------------------------------------------------
# Erreurs HTTP que DRF ne fournit pas toutes
# --------------------------------------------------------------------------
class BadRequest(APIException):
    status_code = 400
    default_detail = "Requête invalide."
    default_code = "invalid"


class Unauthorized(APIException):
    status_code = 401
    default_detail = "Non autorisé."
    default_code = "unauthorized"


class Conflict(APIException):
    status_code = 409
    default_detail = "Conflit."
    default_code = "conflict"


class PayloadTooLarge(APIException):
    status_code = 413
    default_detail = "Corps trop volumineux."
    default_code = "payload_too_large"


class ServiceUnavailable(APIException):
    status_code = 503
    default_detail = "Service indisponible."
    default_code = "unavailable"


# --------------------------------------------------------------------------
# Paiements
# --------------------------------------------------------------------------
class PaymentViewSet(mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Créer et consulter des paiements. Réservé à l'app métier (jeton d'API)."""

    queryset = Payment.objects.all()
    authentication_classes = [ApiTokenAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]
    lookup_field = "reference"
    lookup_value_regex = UUID_REGEX

    def get_serializer_class(self):
        if self.action == "create":
            return PaymentCreateSerializer
        return PaymentSerializer

    def create(self, request, *args, **kwargs):
        """Crée une demande de paiement et la lance chez le prestataire.

        Codes de retour :
          201 créé · 200 même demande rejouée (idempotence) · 202 résultat incertain,
          vérifié ensuite par la réconciliation · 422 refusé avec certitude par le prestataire ·
          400 demande invalide · 409 clé d'idempotence déjà utilisée pour une demande différente.
        """
        data = request.data
        if isinstance(data, dict):
            data = dict(data)
            if not data.get("idempotency_key"):
                header_key = request.headers.get("Idempotency-Key")
                if header_key:
                    data["idempotency_key"] = header_key

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)

        try:
            payment, created = services.create_payment(**serializer.validated_data)
        except (InvalidPayment, UnknownProvider) as exc:
            raise BadRequest(str(exc))
        except IdempotencyConflict as exc:
            raise Conflict(str(exc))

        if payment.status == Payment.Status.FAILED:
            http_status = 422  # refusé avec certitude par le prestataire
        elif payment.status == Payment.Status.UNKNOWN:
            http_status = status.HTTP_202_ACCEPTED  # accepté, résultat en cours de vérification
        else:
            http_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK

        output = PaymentSerializer(payment, context=self.get_serializer_context())
        return Response(output.data, status=http_status)


# --------------------------------------------------------------------------
# Webhooks du prestataire
# --------------------------------------------------------------------------
class WebhookViewSet(viewsets.ViewSet):
    """Reçoit les notifications du prestataire.

    Pas d'authentification par jeton : le prestataire n'en a pas, la sécurité vient de la
    signature du corps. Aucun parser non plus : la signature porte sur les octets bruts du
    corps, il ne faut donc surtout pas toucher à request.data avant de les avoir lus.

    L'adresse contient le nom du provider : <préfixe>/webhooks/(?P<provider>[\\w-]+)/
    """

    authentication_classes = []  # sans authentificateur, DRF n'applique pas non plus le contrôle CSRF
    permission_classes = [AllowAny]

    def create(self, request, provider, **kwargs):
        max_bytes = conf.get("MAX_WEBHOOK_BYTES")
        try:
            declared_size = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            declared_size = 0
        if declared_size > max_bytes:
            raise PayloadTooLarge()
        body = request.body
        if len(body) > max_bytes:
            raise PayloadTooLarge()

        try:
            services.process_webhook(provider, body, request.headers)
        except UnknownProvider:
            raise NotFound("Provider inconnu.")
        except InvalidSignature:
            raise Unauthorized("Signature invalide.")
        except InvalidWebhook:
            raise BadRequest("Webhook invalide.")
        except ProviderError:
            raise ServiceUnavailable("Réessayez plus tard.")  # le prestataire réessaiera
        return Response({"ok": True})
