from rest_framework import serializers

from core.phones import mask_phone

from .models import Ledger, Notification, Order


class SaleSerializer(serializers.ModelSerializer):
    """
    Une vente vue par l'exploitant. Le code du ticket n'est jamais renvoyé : il
    appartient au client, et l'exploitant peut le retrouver dans son stock.
    """

    class Meta:
        model = Ledger
        fields = (
            "order_ref",
            "zone_public_id",
            "zone_name",
            "plan_name",
            "duration_minutes",
            "price",
            "currency",
            "commission_rate",
            "platform_share",
            "owner_share",
            "network",
            "created_at",
        )
        read_only_fields = fields


class WaitingOrderSerializer(serializers.ModelSerializer):
    """Une commande payée qui attend un ticket (stock épuisé au moment du paiement)."""

    customer_phone = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = (
            "public_ref", "zone_public_id", "zone_name", "plan_name",
            "duration_minutes", "price", "currency", "customer_phone", "paid_at",
        )
        read_only_fields = fields

    def get_customer_phone(self, obj):
        return mask_phone(obj.customer_phone)


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ("id", "type", "message", "is_read", "created_at")
        read_only_fields = fields


class PeriodSerializer(serializers.Serializer):
    """Paramètres communs aux écrans de ventes."""

    days = serializers.IntegerField(min_value=1, max_value=366, default=7)
    zone = serializers.UUIDField(required=False)


class SaleFilterSerializer(serializers.Serializer):
    zone = serializers.UUIDField(required=False)
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    search = serializers.CharField(required=False, allow_blank=True, max_length=50)
