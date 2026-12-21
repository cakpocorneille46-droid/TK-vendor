"""
Serializers du catalogue : ils valident les données reçues et formatent les
réponses. Ils n'écrivent jamais eux-mêmes en base : create() et update()
passent par catalog.services, où vivent les règles métier.

Les vérifications d'unicité faites ici donnent un message précis, champ par
champ. La garantie réelle reste celle de la base (voir services.py).
"""
from accounts.services import get_user_country
from rest_framework import serializers

from . import services
from .models import Plan, Ticket, WifiZone

# Plus grand entier accepté par une colonne PositiveIntegerField sous PostgreSQL
# (définie une seule fois, dans services.py, où l'import la réutilise).
MAX_INTEGER = services.MAX_INTEGER


class ZoneSerializer(serializers.ModelSerializer):
    plans_count = serializers.IntegerField(read_only=True)
    tickets_vendables = serializers.IntegerField(read_only=True)
    devise = serializers.SerializerMethodField()

    class Meta:
        model = WifiZone
        fields = (
            "public_id",
            "nom",
            "city",
            "area",
            "is_active",
            "devise",
            "plans_count",
            "tickets_vendables",
            "created_at",
        )
        # public_id est déjà non modifiable (editable=False sur le modèle) ;
        # on le redit ici pour que ce soit lisible.
        read_only_fields = ("public_id", "created_at")

    def get_devise(self, obj):
        """La devise vient du pays de l'exploitant, jamais de la zone."""
        country = get_user_country(self.context["request"].user)
        return country.devise if country else None

    def validate_nom(self, value):
        owner = self.context["request"].user
        same_name = WifiZone.objects.filter(owner=owner, nom__iexact=value)
        if self.instance is not None:
            same_name = same_name.exclude(pk=self.instance.pk)
        if same_name.exists():
            raise serializers.ValidationError(services.ZONE_DUPLICATE)
        return value

    def create(self, validated_data):
        owner = self.context["request"].user
        zone = services.create_zone(owner=owner, **validated_data)
        # On relit la zone avec ses compteurs : la réponse est identique à la liste.
        return services.zones_for(owner).get(pk=zone.pk)

    def update(self, instance, validated_data):
        zone = services.update_zone(instance, **validated_data)
        return services.zones_for(zone.owner).get(pk=zone.pk)


class PlanSerializer(serializers.ModelSerializer):
    stock = serializers.IntegerField(read_only=True)

    class Meta:
        model = Plan
        fields = (
            "id",
            "nom",
            "duree_minutes",
            "prix",
            "is_active",
            "stock",
            "created_at",
        )
        read_only_fields = ("id", "created_at")
        extra_kwargs = {
            "duree_minutes": {"max_value": MAX_INTEGER},
            "prix": {"max_value": MAX_INTEGER},
        }

    def validate(self, attrs):
        zone = self.context["zone"]
        others = Plan.objects.filter(zone=zone)
        if self.instance is not None:
            others = others.exclude(pk=self.instance.pk)

        errors = {}
        if "nom" in attrs and others.filter(nom__iexact=attrs["nom"]).exists():
            errors["nom"] = ["Un tarif de ce nom existe déjà dans cette WiFi zone."]
        if (
            "duree_minutes" in attrs
            and others.filter(duree_minutes=attrs["duree_minutes"]).exists()
        ):
            errors["duree_minutes"] = [
                "Un tarif de cette durée existe déjà dans cette WiFi zone."
            ]
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def create(self, validated_data):
        zone = self.context["zone"]
        plan = services.create_plan(zone=zone, **validated_data)
        return services.plans_for(zone).get(pk=plan.pk)

    def update(self, instance, validated_data):
        plan = services.update_plan(instance, **validated_data)
        return services.plans_for(plan.zone).get(pk=plan.pk)


class TicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = Ticket
        fields = (
            "id",
            "code",
            "username",
            "duree_minutes",
            "statut",
            "reserved_at",
            "delivered_at",
            "is_active",
            "created_at",
        )
        # Le statut et ses dates ne sont jamais modifiables par l'API : seuls les
        # services de la réservation et de la vente (phase 4) les font évoluer.
        # Sinon un exploitant pourrait se marquer des tickets « vendus ».
        read_only_fields = ("id", "statut", "reserved_at", "delivered_at", "created_at")
        # Identifiant et code sont obligatoires et non vides (colonnes du model,
        # reprises automatiquement ici).
        extra_kwargs = {"duree_minutes": {"max_value": MAX_INTEGER}}

    def validate(self, attrs):
        zone = self.context["zone"]
        ticket = self.instance

        if ticket is not None:
            # 409 plutôt que 400 : la demande est valide, c'est l'état du ticket
            # qui l'interdit.
            services.check_ticket_editable(ticket, attrs)

        if "username" in attrs and services.find_ticket_duplicate(
            zone, attrs["username"], exclude_pk=ticket.pk if ticket else None
        ):
            raise serializers.ValidationError(
                {"username": ["Cet identifiant existe déjà dans cette WiFi zone."]}
            )
        return attrs

    def create(self, validated_data):
        return services.create_ticket(zone=self.context["zone"], **validated_data)

    def update(self, instance, validated_data):
        return services.update_ticket(instance, **validated_data)


class TicketImportSerializer(serializers.Serializer):
    """
    Le fichier CSV envoyé pour l'import. Il vérifie seulement le fichier lui-même
    (extension, taille) ; la lecture de son contenu et l'écriture sont dans
    services.import_tickets.
    """

    file = serializers.FileField()

    def validate_file(self, value):
        if not value.name.lower().endswith(".csv"):
            raise serializers.ValidationError("Le fichier doit être au format CSV (.csv).")
        if value.size > services.IMPORT_MAX_BYTES:
            raise serializers.ValidationError(
                f"Le fichier est trop volumineux (maximum {services.IMPORT_MAX_BYTES // 1000} Ko)."
            )
        return value
