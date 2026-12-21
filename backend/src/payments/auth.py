"""Authentification de l'app métier auprès de l'API de paiement.

L'app métier n'est pas une personne : elle s'identifie avec le jeton partagé API_TOKEN
(en-tête « Authorization: Bearer <jeton> »), et non avec le JWT réservé aux utilisateurs.
"""
import hmac

from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import APIException, AuthenticationFailed

from . import conf


class ApiNotConfigured(APIException):
    """Aucun jeton n'est configuré : l'API reste fermée plutôt que d'être ouverte à tous."""

    status_code = 503
    default_detail = "API non configurée."
    default_code = "api_not_configured"


class ServiceUser:
    """L'appelant authentifié par le jeton d'API : une application, pas une personne."""

    pk = None
    username = "payments-api-client"
    is_authenticated = True
    is_anonymous = False
    is_active = True

    def __str__(self):
        return self.username


class ApiTokenAuthentication(BaseAuthentication):
    """Authorization: Bearer <API_TOKEN>."""

    keyword = "Bearer"

    def authenticate(self, request):
        expected = conf.get("API_TOKEN")
        if not expected:  # sécurité par défaut : pas de jeton configuré = API fermée
            raise ApiNotConfigured()

        header = request.headers.get("Authorization", "")
        if not header:
            return None  # DRF répond 401 (grâce à authenticate_header)
        parts = header.split()
        if len(parts) != 2 or parts[0].lower() != self.keyword.lower():
            raise AuthenticationFailed("En-tête Authorization invalide.")
        if not hmac.compare_digest(parts[1].encode(), expected.encode()):
            raise AuthenticationFailed("Jeton invalide.")
        return ServiceUser(), None

    def authenticate_header(self, request):
        return self.keyword
