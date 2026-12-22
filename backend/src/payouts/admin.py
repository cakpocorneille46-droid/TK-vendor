"""
Traitement des retraits par l'équipe.

« Envoyer » passe par le prestataire. « Marquer versé » et « Marquer échoué »
servent quand le transfert est fait à la main, ou quand la réponse du
prestataire s'est perdue : vérifiez toujours chez lui avant de trancher, car un
retrait marqué échoué rend l'argent au solde de l'exploitant.
"""
from django.contrib import admin, messages

from payments.admin import ReadOnlyAdmin, ReadOnlyInline

from . import services
from .models import Payout, PayoutDestination, PayoutEvent


class PayoutEventInline(ReadOnlyInline):
    model = PayoutEvent
    fields = ("created_at", "status", "source", "note")
    readonly_fields = fields


@admin.register(Payout)
class PayoutAdmin(ReadOnlyAdmin):
    list_display = ("public_ref", "owner", "amount", "currency", "network", "phone", "status", "created_at")
    list_filter = ("status", "network", "country_code")
    search_fields = ("public_ref", "owner__email", "phone")
    list_select_related = ("owner",)
    inlines = [PayoutEventInline]
    actions = ["send", "mark_paid", "mark_failed"]

    def has_process_permission(self, request):
        return request.user.has_perm("payouts.change_payout")

    @admin.action(description="Envoyer par le prestataire", permissions=["process"])
    def send(self, request, queryset):
        for payout in queryset.filter(status=Payout.Status.REQUESTED):
            result = services.send_payout(payout.pk, source=request.user.email)
            level = messages.WARNING if result.status in (Payout.Status.REQUESTED, Payout.Status.FAILED) else messages.SUCCESS
            self.message_user(request, f"{result}", level)

    def _finish(self, request, queryset, paid):
        for payout in queryset.filter(status__in=Payout.OPEN_STATUSES):
            result = services.finish_payout(
                payout.pk, paid=paid, source=request.user.email,
                note="" if paid else "Refusé par l'équipe",
            )
            self.message_user(request, f"{result}", messages.SUCCESS)

    @admin.action(description="Marquer versé (transfert vérifié)", permissions=["process"])
    def mark_paid(self, request, queryset):
        self._finish(request, queryset, True)

    @admin.action(description="Marquer échoué (rend l'argent au solde)", permissions=["process"])
    def mark_failed(self, request, queryset):
        self._finish(request, queryset, False)


@admin.register(PayoutDestination)
class PayoutDestinationAdmin(ReadOnlyAdmin):
    list_display = ("owner", "network", "phone", "updated_at")
    search_fields = ("owner__email", "phone")
    list_select_related = ("owner",)
