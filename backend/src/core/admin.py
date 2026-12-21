"""
Administration des pays et des prestataires de paiement.

Ouvrir un pays, dans l'ordre :
1. créer les prestataires (une seule fois, ils servent à tous les pays) ;
2. créer le pays avec ses réseaux, sans l'activer ;
3. enregistrer, puis ajouter ses prestataires (quels réseaux chacun sert) ;
4. cocher « ouvert aux nouveaux exploitants ».
Tant qu'un pays n'est pas actif, les exploitants ne peuvent pas le choisir.
"""
from django.contrib import admin, messages

from .models import Country, CountryGateway, PaymentGateway


@admin.register(PaymentGateway)
class PaymentGatewayAdmin(admin.ModelAdmin):
    list_display = ("nom", "provider", "is_active", "served_countries")
    list_filter = ("is_active",)
    search_fields = ("nom", "provider")

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related("pays_servis__country")

    def get_readonly_fields(self, request, obj=None):
        # Le provider choisit le connecteur dans le code : on ne le change pas
        # après création.
        if obj is not None:
            return ("provider",)
        return ()

    @admin.display(description="Pays desservis")
    def served_countries(self, obj):
        return ", ".join(lien.country.nom for lien in obj.pays_servis.all()) or "—"

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if change and "is_active" in form.changed_data and not obj.is_active:
            actifs = list(
                obj.pays_servis.filter(country__is_active=True).values_list(
                    "country__nom", flat=True
                )
            )
            if actifs:
                self.message_user(
                    request,
                    "Ce prestataire est désactivé mais sert encore des pays "
                    f"ouverts aux exploitants : {', '.join(actifs)}.",
                    messages.WARNING,
                )


class CountryGatewayInline(admin.TabularInline):
    model = CountryGateway
    extra = 1


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ("nom", "code", "devise", "taux_commission", "reseaux", "is_active")
    list_filter = ("is_active",)
    search_fields = ("nom", "code")
    inlines = [CountryGatewayInline]
    fieldsets = (
        (None, {"fields": ("nom", "code", "devise", "langue")}),
        ("Argent", {"fields": ("taux_commission", "retrait_minimum")}),
        ("Réseaux", {"fields": ("reseaux",)}),
        ("Ouverture", {"fields": ("is_active",)}),
    )

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        country = form.instance
        if not country.is_active:
            return
        # Les prestataires viennent d'être enregistrés : on revérifie.
        if not country.prestataires.exists():
            country.is_active = False
            country.save(update_fields=["is_active"])
            self.message_user(
                request,
                "Ce pays n'a plus aucun prestataire : il a été désactivé.",
                messages.WARNING,
            )
            return
        manquants = country.reseaux_non_couverts()
        if manquants:
            self.message_user(
                request,
                "Ce pays est ouvert, mais aucun prestataire actif ne sert : "
                f"{', '.join(manquants)}.",
                messages.WARNING,
            )
