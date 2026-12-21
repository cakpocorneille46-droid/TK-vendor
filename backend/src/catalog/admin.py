"""
Administration du catalogue : zones, tarifs et tickets.

Sert surtout au support : retrouver un ticket par son code, voir où en est un
stock, retirer de la vente des tickets douteux. Contrairement à l'API
exploitant, l'admin peut corriger le statut d'un ticket ; les contraintes de la
base (un ticket vendu a une date de livraison, et inversement) s'appliquent
quand même et apparaissent comme des erreurs de formulaire.
"""
from django.contrib import admin, messages

from .models import Plan, Ticket, WifiZone


class PlanInline(admin.TabularInline):
    model = Plan
    extra = 0
    fields = ("nom", "duree_minutes", "prix", "is_active")


@admin.register(WifiZone)
class WifiZoneAdmin(admin.ModelAdmin):
    list_display = ("nom", "city", "area", "owner", "public_id", "is_active", "created_at")
    list_filter = ("is_active", "city")
    search_fields = ("nom", "city", "area", "public_id", "owner__email")
    list_select_related = ("owner",)
    # Beaucoup d'exploitants : un champ de saisie, pas une liste déroulante.
    raw_id_fields = ("owner",)
    readonly_fields = ("public_id", "created_at")
    inlines = [PlanInline]


@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("nom", "zone", "duree_minutes", "prix", "is_active")
    list_filter = ("is_active",)
    search_fields = ("nom", "zone__nom", "zone__public_id", "zone__owner__email")
    list_select_related = ("zone",)
    raw_id_fields = ("zone",)
    readonly_fields = ("created_at",)


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "username",
        "zone",
        "duree_minutes",
        "statut",
        "is_active",
        "delivered_at",
    )
    list_filter = ("statut", "is_active")
    search_fields = ("code", "username", "zone__nom", "zone__public_id")
    list_select_related = ("zone",)
    raw_id_fields = ("zone",)
    readonly_fields = ("created_at",)
    actions = ["retirer_de_la_vente", "remettre_en_vente"]

    @admin.action(description="Retirer de la vente (désactiver)")
    def retirer_de_la_vente(self, request, queryset):
        count = queryset.update(is_active=False)
        self.message_user(request, f"{count} ticket(s) retiré(s) de la vente.", messages.SUCCESS)

    @admin.action(description="Remettre en vente (activer)")
    def remettre_en_vente(self, request, queryset):
        count = queryset.update(is_active=True)
        self.message_user(request, f"{count} ticket(s) remis en vente.", messages.SUCCESS)
