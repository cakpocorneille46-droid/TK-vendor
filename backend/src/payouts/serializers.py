from rest_framework import serializers

from core.phones import mask_phone

from .models import Payout


class PayoutSerializer(serializers.ModelSerializer):
    phone = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = Payout
        fields = (
            "public_ref", "amount", "currency", "network", "phone", "status",
            "status_label", "failure_reason", "created_at", "finished_at",
        )
        read_only_fields = fields

    def get_phone(self, obj):
        return mask_phone(obj.phone)


class PayoutRequestSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=1, max_value=2_147_483_647)
    idempotency_key = serializers.CharField(min_length=8, max_length=64)


class DestinationSerializer(serializers.Serializer):
    network = serializers.CharField(max_length=20)
    phone = serializers.CharField(max_length=30)
    password = serializers.CharField(write_only=True, max_length=128, trim_whitespace=False)
