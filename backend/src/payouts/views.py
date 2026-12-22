"""API des retraits, côté exploitant."""
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from accounts.services import get_user_country
from core.phones import mask_phone
from sales.views import SalesPagination

from . import services
from .models import Payout, PayoutDestination
from .serializers import DestinationSerializer, PayoutRequestSerializer, PayoutSerializer


class PayoutViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Solde, compte de retrait, demandes et historique."""

    serializer_class = PayoutSerializer
    pagination_class = SalesPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Payout.objects.none()
        return Payout.objects.filter(owner=self.request.user)

    def get_throttles(self):
        # Le changement de compte vérifie le mot de passe : pas d'essais en rafale.
        if self.action == "destination":
            self.throttle_scope = "auth_sensitive"
            return [ScopedRateThrottle()]
        return super().get_throttles()

    def handle_exception(self, exc):
        if isinstance(exc, services.DuplicateRequest):
            return Response({"error": str(exc)}, status=status.HTTP_409_CONFLICT)
        if isinstance(exc, services.PayoutError):
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return super().handle_exception(exc)

    def create(self, request):
        """Demande un retrait. La même idempotency_key ne crée jamais deux retraits."""
        serializer = PayoutRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payout, created = services.create_or_conflict(request.user, **serializer.validated_data)
        payout.refresh_from_db()
        return Response(
            PayoutSerializer(payout).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"])
    def balance(self, request):
        """Solde et réglages utiles à l'écran de retrait."""
        country = get_user_country(request.user)
        if country is None:  # administrateur sans pays
            return Response({"error": "Complétez d'abord votre profil."}, status=400)
        destination = PayoutDestination.objects.filter(owner=request.user).first()
        return Response({
            **services.balance(request.user, country.currency),
            "currency": country.currency,
            "commission_rate": country.commission_rate,
            "minimum": country.minimum_payout,
            "networks": country.networks,
            "destination": destination and {
                "network": destination.network, "phone": mask_phone(destination.phone),
            },
        })

    @action(detail=False, methods=["put"])
    def destination(self, request):
        """
        Change le compte qui reçoit les retraits. Le mot de passe est exigé : une
        session laissée ouverte ne suffit pas à détourner l'argent.
        """
        serializer = DestinationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not request.user.check_password(data["password"]):
            return Response({"error": "Mot de passe incorrect."}, status=400)
        destination = services.set_destination(
            request.user, network=data["network"], phone=data["phone"]
        )
        return Response({"network": destination.network, "phone": mask_phone(destination.phone)})
