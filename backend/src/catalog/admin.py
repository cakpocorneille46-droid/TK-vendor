"""
Administration du catalogue : zones, tarifs et tickets.

Sert surtout au support : retrouver un ticket par son code, voir où en est un
stock, retirer de la vente des tickets douteux. Contrairement à l'API
exploitant, l'admin peut corriger le statut d'un ticket ; les contraintes de la
base (un ticket vendu a une date de livraison, et inversement) s'appliquent
quand même et apparaissent comme des erreurs de formulaire.
"""
from django.contrib import admin, messages

from .models import Plan, Ticket, WiFiZone


class PlanInline(admin.TabularInline):
    model = Plan
    extra = 0
    fields = ("name", "duration", "price", "is_active")


@admin.register(WiFiZone)
class WiFiZoneAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "area", "owner", "public_id", "is_active", "created_at")
    list_filter = ("is_active", "city")
    search_fields = ("name", "city", "area", "public_id", "owner__email")
    list_select_related = ("owner",)
    # Beaucoup d'exploitants : un champ de saisie, pas une liste déroulante.
    raw_id_fields = ("owner",)
    readonly_fields = ("public_id", "created_at")
    inlines = [PlanInline]


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("name", "zone", "duration", "price", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "zone__name", "zone__public_id", "zone__owner__email")
    list_select_related = ("zone",)
    raw_id_fields = ("zone",)
    readonly_fields = ("created_at",)


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "username",
        "zone",
        "duration",
        "status",
        "is_active",
        "delivered_at",
    )
    list_filter = ("status", "is_active")
    search_fields = ("code", "username", "zone__name", "zone__public_id")
    list_select_related = ("zone",)
    raw_id_fields = ("zone",)
    readonly_fields = ("created_at",)
    actions = ["remove_from_sale", "put_back_on_sale"]

    @admin.action(description="Retirer de la vente (désactiver)")
    def remove_from_sale(self, request, queryset):
        count = queryset.update(is_active=False)
        self.message_user(request, f"{count} ticket(s) retiré(s) de la vente.", messages.SUCCESS)

    @admin.action(description="Remettre en vente (activer)")
    def put_back_on_sale(self, request, queryset):
        count = queryset.update(is_active=True)
        self.message_user(request, f"{count} ticket(s) remis en vente.", messages.SUCCESS)
