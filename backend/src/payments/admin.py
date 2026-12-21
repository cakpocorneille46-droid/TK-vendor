from django import forms
from django.contrib import admin, messages
from django.db.models import Exists, OuterRef

from . import services
from .models import Announcement, Anomaly, Payment, PaymentEvent, WebhookEvent


class ReadOnlyAdmin(admin.ModelAdmin):
    """Ces données ne se modifient jamais à la main : elles viennent du prestataire ou du module."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class ReadOnlyInline(admin.TabularInline):
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# --------------------------------------------------------------------------
# Paiements
# --------------------------------------------------------------------------
class PaymentEventInline(ReadOnlyInline):
    model = PaymentEvent
    fields = ("created_at", "kind", "from_status", "to_status", "source", "note")
    readonly_fields = fields


class AnnouncementInline(ReadOnlyInline):
    model = Announcement
    fields = ("created_at", "kind", "status", "attempts", "next_attempt_at", "delivered_at", "last_error")
    readonly_fields = fields


class AnomalyInline(ReadOnlyInline):
    model = Anomaly
    fields = ("last_seen_at", "kind", "state", "occurrences", "detail", "resolution_note")
    readonly_fields = fields


class _YesNoAnnotationFilter(admin.SimpleListFilter):
    """Filtre Oui / Non sur une colonne calculée par PaymentAdmin.get_queryset."""

    annotation = None

    def lookups(self, request, model_admin):
        return (("yes", "Oui"), ("no", "Non"))

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(**{self.annotation: True})
        if self.value() == "no":
            return queryset.filter(**{self.annotation: False})
        return queryset


class OpenAnomalyFilter(_YesNoAnnotationFilter):
    title = "anomalie ouverte"
    parameter_name = "open_anomaly"
    annotation = "has_open_anomaly"


class PendingAnnouncementFilter(_YesNoAnnotationFilter):
    title = "annonce à livrer"
    parameter_name = "pending_announcement"
    annotation = "has_pending_announcement"


@admin.register(Payment)
class PaymentAdmin(ReadOnlyAdmin):
    list_display = (
        "reference", "caller_reference", "amount", "currency", "status", "provider",
        "method", "pending_announcement", "open_anomaly", "created_at",
    )
    list_filter = (
        "status", "provider", "method", "currency",
        OpenAnomalyFilter, PendingAnnouncementFilter,
    )
    search_fields = ("reference", "caller_reference", "provider_payment_id")
    exclude = ("provider_data",)
    inlines = [PaymentEventInline, AnnouncementInline, AnomalyInline]

    def get_queryset(self, request):
        """Calcule en une seule requête les deux colonnes d'alerte (évite une requête par ligne)."""
        return super().get_queryset(request).annotate(
            has_open_anomaly=Exists(
                Anomaly.objects.filter(payment=OuterRef("pk"), state=Anomaly.State.OPEN)
            ),
            has_pending_announcement=Exists(
                Announcement.objects.filter(
                    payment=OuterRef("pk"), status=Announcement.DeliveryStatus.PENDING
                )
            ),
        )

    @admin.display(description="Annonce", ordering="has_pending_announcement")
    def pending_announcement(self, obj):
        return "À livrer" if obj.has_pending_announcement else "—"

    @admin.display(description="Anomalie", ordering="has_open_anomaly")
    def open_anomaly(self, obj):
        return "Ouverte" if obj.has_open_anomaly else "—"

    def get_search_results(self, request, queryset, search_term):
        """Ajoute la recherche par numéro de téléphone, qui vit dans metadata et non dans une colonne."""
        base = queryset
        results, may_have_duplicates = super().get_search_results(request, queryset, search_term)
        term = (search_term or "").strip()
        if term:
            results = results | base.filter(metadata__phone_number__icontains=term)
        return results, may_have_duplicates


# --------------------------------------------------------------------------
# Annonces à livrer à l'app métier
# --------------------------------------------------------------------------
@admin.register(Announcement)
class AnnouncementAdmin(ReadOnlyAdmin):
    list_display = (
        "created_at", "payment", "kind", "status", "attempts", "next_attempt_at", "delivered_at",
    )
    list_filter = ("status", "kind")
    search_fields = ("payment__reference", "payment__caller_reference")
    list_select_related = ("payment",)
    actions = ["deliver_now"]

    def has_deliver_permission(self, request):
        """L'action n'est proposée qu'à qui a le droit de modifier les annonces (superutilisateur inclus)."""
        return request.user.has_perm(f"{self.opts.app_label}.change_{self.opts.model_name}")

    @admin.action(description="Livrer maintenant les annonces sélectionnées", permissions=["deliver"])
    def deliver_now(self, request, queryset):
        """Évite d'attendre le prochain essai (jusqu'à 1 h) une fois le problème du récepteur corrigé."""
        ids = list(
            queryset.filter(status=Announcement.DeliveryStatus.PENDING).values_list("pk", flat=True)
        )
        delivered = sum(1 for announcement_id in ids if services.deliver_announcement(announcement_id))
        level = messages.SUCCESS if delivered == len(ids) else messages.WARNING
        self.message_user(
            request,
            f"{delivered} annonce(s) livrée(s) sur {len(ids)} à livrer. Les échecs sont détaillés dans « last_error ».",
            level,
        )


# --------------------------------------------------------------------------
# Anomalies à examiner
# --------------------------------------------------------------------------
class AnomalyResolutionForm(forms.ModelForm):
    """Seul champ modifiable : la note de résolution. L'enregistrer résout l'anomalie."""

    class Meta:
        model = Anomaly
        fields = ["resolution_note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "resolution_note" in self.fields:
            self.fields["resolution_note"].required = True
            self.fields["resolution_note"].label = "Note de résolution (obligatoire pour résoudre)"


@admin.register(Anomaly)
class AnomalyAdmin(admin.ModelAdmin):
    form = AnomalyResolutionForm
    # « OPEN » se trie avant « RESOLVED » : les anomalies ouvertes apparaissent en premier.
    ordering = ("state", "-last_seen_at")
    list_display = (
        "last_seen_at", "kind", "state", "payment", "occurrences", "source", "short_detail",
    )
    list_filter = ("state", "kind", "source")
    search_fields = ("payment__reference", "payment__caller_reference", "detail", "fingerprint")
    list_select_related = ("payment",)
    fields = (
        "kind", "state", "payment", "fingerprint", "source", "detail", "occurrences",
        "first_seen_at", "last_seen_at", "resolved_at", "resolution_note",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        """Tout est en lecture seule, sauf la note tant que l'anomalie est ouverte."""
        names = [name for name in self.fields]
        if obj is not None and obj.state == Anomaly.State.OPEN:
            return [name for name in names if name != "resolution_note"]
        return names

    @admin.display(description="Détail")
    def short_detail(self, obj):
        return obj.detail if len(obj.detail) <= 80 else obj.detail[:77] + "…"

    def save_model(self, request, obj, form, change):
        """Enregistrer la note résout l'anomalie via le service (pas d'écriture directe du modèle)."""
        if obj.state != Anomaly.State.OPEN:
            return
        note = form.cleaned_data["resolution_note"].strip()
        source = f"admin:{request.user.get_username()}"
        if services.resolve_anomaly(obj.pk, note, source=source):
            self.message_user(request, "Anomalie résolue.", messages.SUCCESS)
        else:
            self.message_user(request, "Cette anomalie était déjà résolue.", messages.WARNING)


# --------------------------------------------------------------------------
# Webhooks reçus
# --------------------------------------------------------------------------
@admin.register(WebhookEvent)
class WebhookEventAdmin(ReadOnlyAdmin):
    list_display = ("received_at", "provider", "event_id", "payment", "signature_valid", "processed")
    list_filter = ("provider", "signature_valid", "processed")
    search_fields = ("event_id", "body")
