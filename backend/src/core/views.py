from rest_framework import mixins, viewsets
from rest_framework.permissions import IsAuthenticated

from .models import Country
from .serializers import CountrySerializer


class CountryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """
    Liste des pays actifs, pour l'écran de profil.
    """

    serializer_class = CountrySerializer
    permission_classes = [IsAuthenticated]
    pagination_class = None

    def get_queryset(self):
        return Country.objects.active()
