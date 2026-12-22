from django.urls import path
from rest_framework import routers
from rest_framework_simplejwt.views import TokenRefreshView

from accounts.views import AuthViewSet, ProfileViewSet
from catalog.views import ZONE_ID_REGEX, PlanViewSet, TicketViewSet, ZoneViewSet
from core.views import CountryViewSet
from payments.views import PaymentViewSet, WebhookViewSet
from payouts.views import PayoutViewSet

from sales.views import NotificationViewSet, SaleViewSet


class OptionalSlashRouter(routers.DefaultRouter):
    """Accepte les adresses avec ou sans « / » final (/auth/login et /auth/login/)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.trailing_slash = "/?"


router = OptionalSlashRouter()

router.register(r"accounts/auth", AuthViewSet, basename="auth")
router.register(r"accounts/profile", ProfileViewSet, basename="profile")

# Liste des pays ouverts, pour que l'exploitant choisisse le sien dans son profil.
router.register(r"core/countries", CountryViewSet, basename="pays")

# Catalogue : tarifs et tickets sont imbriqués sous leur zone.
_ZONE = rf"catalog/zones/(?P<zone_public_id>{ZONE_ID_REGEX})"
router.register(r"catalog/zones", ZoneViewSet, basename="zone")
router.register(_ZONE + "/plans", PlanViewSet, basename="plan")
router.register(_ZONE + "/tickets", TicketViewSet, basename="ticket")

# Encaissement : notifications du prestataire, puis API interne (jeton PAYMENTS["API_TOKEN"]).
router.register(
    r"payments/webhooks/(?P<provider>[\w-]+)", WebhookViewSet, basename="payment-webhook"
)
router.register(r"payments", PaymentViewSet, basename="payment")

# Côté exploitant : ventes, notifications et retraits.
router.register(r"sales/notifications", NotificationViewSet, basename="notification")
router.register(r"sales", SaleViewSet, basename="sale")
router.register(r"payouts", PayoutViewSet, basename="payout")

urlpatterns = [
    path("accounts/auth/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
] + router.urls
