"""
API des ventes, côté exploitant : résumé, liste, export et notifications.

Tout est filtré sur l'exploitant connecté. La permission par défaut de l'API
(profil complet) s'applique.
"""
import csv
from datetime import date

from django.http import HttpResponse
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response

from . import reports
from .models import Ledger, Notification, Order
from .serializers import (
    NotificationSerializer,
    PeriodSerializer,
    SaleFilterSerializer,
    SaleSerializer,
    WaitingOrderSerializer,
)

EXPORT_MAX_ROWS = 50_000
FIRST_DAY = date(2000, 1, 1)  # borne basse quand seul « end » est donné


class SalesPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


def _csv_text(value):
    """Un texte commençant par = + - @ serait exécuté comme formule par un tableur."""
    text = str(value)
    return f"'{text}" if text[:1] in "=+-@\t\r" and text else text


class SaleViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Ventes livrées. Filtres : zone, start, end (AAAA-MM-JJ), search (référence)."""

    serializer_class = SaleSerializer
    pagination_class = SalesPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Ledger.objects.none()
        filters = SaleFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        sales = reports.sales_for(self.request.user, params.get("zone"))
        if params.get("start") or params.get("end"):
            end = params.get("end") or timezone.localdate(timezone=reports.LOCAL_TZ)
            sales = reports.between(sales, params.get("start") or FIRST_DAY, end)
        if params.get("search"):
            sales = sales.filter(order_ref__icontains=params["search"].strip())
        return sales.order_by("-created_at", "-id")

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Totaux sur les derniers jours (?days=7&zone=...), comparés à la période précédente."""
        params = PeriodSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        return Response(reports.summary(request.user, **params.validated_data))

    @action(detail=False, methods=["get"], pagination_class=None)
    def waiting(self, request):
        """Commandes payées en attente d'un ticket : à livrer en ajoutant du stock."""
        orders = Order.objects.filter(
            owner_profile=request.user.profile.profile_id,
            status=Order.Status.AWAITING_TICKET,
        ).order_by("paid_at")[:100]
        return Response(WaitingOrderSerializer(orders, many=True).data)

    @action(detail=False, methods=["get"])
    def export(self, request):
        """Export CSV des ventes filtrées, lisible par Excel en français."""
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="ventes.csv"'
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        writer.writerow(
            ["Référence", "Date", "WiFi zone", "Tarif", "Réseau", "Prix", "Commission", "Votre part", "Devise"]
        )
        for sale in self.get_queryset()[:EXPORT_MAX_ROWS].iterator():
            writer.writerow([
                sale.order_ref,
                timezone.localtime(sale.created_at, reports.LOCAL_TZ).strftime("%d/%m/%Y %H:%M"),
                _csv_text(sale.zone_name),
                _csv_text(sale.plan_name),
                sale.network,
                sale.price,
                sale.platform_share,
                sale.owner_share,
                sale.currency,
            ])
        return response


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """Notifications de l'exploitant, les plus récentes d'abord."""

    serializer_class = NotificationSerializer
    pagination_class = SalesPagination

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        return Notification.objects.filter(owner=self.request.user)

    @action(detail=False, methods=["get"])
    def unread_count(self, request):
        return Response({"unread": self.get_queryset().filter(is_read=False).count()})

    @action(detail=False, methods=["post"])
    def read_all(self, request):
        updated = self.get_queryset().filter(is_read=False).update(
            is_read=True, read_at=timezone.now()
        )
        return Response({"ok": True, "updated": updated})
