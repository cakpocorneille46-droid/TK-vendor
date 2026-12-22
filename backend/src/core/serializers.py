from rest_framework import serializers

from .models import Country


class CountrySerializer(serializers.ModelSerializer):
    """
    Ce que le frontend voit d'un pays. Volontairement minimal : ni la
    commission ni la passerelle ne sont exposées.
    """

    class Meta:
        model = Country
        fields = ("id", "code", "name", "currency", "language")
        read_only_fields = fields
