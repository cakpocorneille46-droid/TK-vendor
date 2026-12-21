"""
API du catalogue (côté exploitant) : WiFi zones, tarifs et tickets.

Les vues sont volontairement fines : elles vérifient l'accès, appellent un
service, renvoient la réponse. Les règles métier sont dans services.py.

Cloisonnement : chaque requête est filtrée sur l'exploitant connecté. Une zone,
un tarif ou un ticket d'un autre exploitant répond « introuvable » (404) et non
« interdit » (403) : on ne révèle même pas son existence.

Toutes ces vues exigent la permission par défaut de l'API (IsProfileComplete,
voir REST_FRAMEWORK dans config/base.py) : on ne la redéclare pas ici.
"""
import django_filters
from core.constants import PUBLIC_ID_ALPHABET, PUBLIC_ID_LENGTH
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from . import services
from .models import Plan, Ticket, WifiZone
from .serializers import (
    PlanSerializer,
    TicketImportSerializer,
    TicketSerializer,
    ZoneSerializer,
)

# Format d'un identifiant de zone dans l'adresse (utilisé aussi par api/v1.py).
ZONE_ID_REGEX = f"[{PUBLIC_ID_ALPHABET}]{{{PUBLIC_ID_LENGTH}}}"


class CatalogErrorMixin:
    """Transforme les erreurs métier des services en réponses claires (pas de 500)."""

    def handle_exception(self, exc):
        # `exc.extra` porte d'éventuels détails (lignes en erreur d'un import).
        if isinstance(exc, (services.DuplicateError, services.NotEditableError)):
            # La demande est valide mais l'état des données l'interdit.
            return Response(
                {"error": exc.message, **exc.extra}, status=status.HTTP_409_CONFLICT
            )
        if isinstance(exc, services.CatalogError):
            return Response(
                {"error": exc.message, **exc.extra}, status=status.HTTP_400_BAD_REQUEST
            )
        return super().handle_exception(exc)


class ZoneScopedMixin:
    """
    Pour les vues imbriquées sous une zone (/zones/<identifiant>/plans, /tickets).
    La zone est retrouvée parmi celles de l'exploitant connecté seulement.
    """

    def get_zone(self):
        if not hasattr(self, "_zone"):
            self._zone = get_object_or_404(
                WifiZone.objects.filter(owner=self.request.user),
                public_id=self.kwargs["zone_public_id"],
            )
        return self._zone

    def get_serializer_context(self):
        context = super().get_serializer_context()
        # La génération de la documentation (Swagger) n'a pas de vraie requête.
        if not getattr(self, "swagger_fake_view", False):
            context["zone"] = self.get_zone()
        return context


class CatalogViewSet(
    CatalogErrorMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Base commune : créer, lister, lire, modifier, supprimer."""


# ─── WiFi zones ───────────────────────────────────────────────────────────

class ZoneViewSet(CatalogViewSet):
    """
    Les WiFi zones de l'exploitant. Une zone est désignée par son identifiant
    public (celui du bouton d'achat), jamais par un numéro séquentiel.
    """

    serializer_class = ZoneSerializer
    lookup_field = "public_id"
    lookup_value_regex = ZONE_ID_REGEX
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return WifiZone.objects.none()
        return services.zones_for(self.request.user)

    def destroy(self, request, *args, **kwargs):
        """
        Supprime la zone ET ses tarifs ET ses tickets, vendus compris. Action
        irréversible : elle exige une confirmation explicite (?confirm=true).
        """
        zone = self.get_object()
        if request.query_params.get("confirm") != "true":
            return Response(
                {
                    "error": (
                        "Suppression irréversible : la zone, ses tarifs et tous ses "
                        "tickets seront supprimés. Ajoutez ?confirm=true pour confirmer."
                    ),
                    "code": "confirmation_required",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        deleted = services.delete_zone(zone)
        return Response({"ok": True, "deleted": deleted})

    @action(detail=True, methods=["get"])
    def stock(self, request, public_id=None):
        """
        Le stock de la zone, durée par durée, avec les tickets sans tarif
        (invendables tant qu'aucun tarif de cette durée n'existe).
        """
        return Response(services.zone_stock(self.get_object()))


# ─── Tarifs ───────────────────────────────────────────────────────────────

class PlanViewSet(ZoneScopedMixin, CatalogViewSet):
    """Les tarifs d'une zone."""

    serializer_class = PlanSerializer
    pagination_class = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Plan.objects.none()
        return services.plans_for(self.get_zone())

    def perform_destroy(self, instance):
        services.delete_plan(instance)


# ─── Tickets ──────────────────────────────────────────────────────────────

class TicketPagination(PageNumberPagination):
    """Une zone peut contenir des milliers de tickets : jamais de liste complète."""

    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200


class TicketFilter(django_filters.FilterSet):
    class Meta:
        model = Ticket
        fields = ("statut", "is_active", "duree_minutes")


class TicketViewSet(ZoneScopedMixin, CatalogViewSet):
    """
    Les tickets d'une zone. Filtres : statut, is_active, duree_minutes.
    Recherche (?search=) sur le code et l'identifiant, tri (?ordering=) sur la
    date de création, la durée ou le statut.
    """

    serializer_class = TicketSerializer
    pagination_class = TicketPagination
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_class = TicketFilter
    search_fields = ("code", "username")
    ordering_fields = ("created_at", "duree_minutes", "statut")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Ticket.objects.none()
        return services.tickets_for(self.get_zone())

    def perform_destroy(self, instance):
        services.delete_ticket(instance)

    @action(
        detail=False,
        methods=["post"],
        url_path="import",
        parser_classes=[MultiPartParser],
        serializer_class=TicketImportSerializer,
    )
    def import_file(self, request, **kwargs):
        """
        Ajoute à la zone les tickets d'un export CSV de Mikhmon (champ « file »).

        Tout ou rien : une ligne en erreur annule l'import et la réponse (400)
        liste toutes les lignes fautives. Un ticket déjà présent dans la zone
        est ignoré et compté, jamais modifié. Réponse : 201 si des tickets ont
        été ajoutés, 200 si tout existait déjà.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = services.import_tickets(
            self.get_zone(), serializer.validated_data["file"].read()
        )
        return Response(
            report,
            status=status.HTTP_201_CREATED if report["imported"] else status.HTTP_200_OK,
        )
