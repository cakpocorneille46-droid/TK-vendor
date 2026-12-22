"""
Administration des comptes.

Principes :
- Les exploitants s'inscrivent par l'API (vérification par code). Les comptes
  créés depuis l'admin sont donc des comptes d'administration.
- On ne supprime jamais un compte : les zones, commandes, écritures comptables
  et retraits y seront rattachés. On le désactive, ce qui coupe aussi ses
  sessions.
- Seul un superutilisateur gère les droits (is_staff, is_superuser, groupes),
  crée un compte d'administration, ou modifie un compte d'administration
  autre que le sien : sinon un simple administrateur pourrait prendre la main
  sur un compte plus puissant en changeant son mot de passe ou son email.
- Le pays de l'exploitant se change ici sans restriction : c'est la voie prévue
  pour un changement après verrouillage (voir services.country_is_locked).
"""
from django.contrib import admin, messages
from django.contrib.admin.utils import unquote
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.utils.translation import gettext_lazy as _

from .forms import CustomUserChangeForm, CustomUserCreationForm
from .models import UserProfile
from .services import revoke_all_sessions

User = get_user_model()

# Champs de droits : réservés aux superutilisateurs.
PERMISSION_FIELDS = ("is_staff", "is_superuser", "groups", "user_permissions")
# Champs qu'un administrateur ne peut pas toucher sur son propre compte
# (évite de se couper l'accès par erreur).
SELF_PROTECTED_FIELDS = ("is_active", "is_staff", "is_superuser")


class UserProfileInline(admin.StackedInline):
    """Le profil s'édite directement sur la fiche de l'utilisateur."""

    model = UserProfile
    can_delete = False
    max_num = 1
    extra = 0
    fields = ("profile_id", "country", "last_name", "first_name", "phone", "photo")
    readonly_fields = ("profile_id",)
    verbose_name_plural = _("Profil")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Pas de champ « username » : on remplace tout ce qui en dépend.
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm
    inlines = [UserProfileInline]

    ordering = ("-date_joined",)
    list_display = (
        "email",
        "country",
        "is_verify",
        "is_active",
        "is_staff",
        "date_joined",
    )
    list_filter = ("is_verify", "is_active", "is_staff", "is_superuser", "profile__country")
    search_fields = (
        "email",
        "profile__profile_id",
        "profile__phone",
        "profile__last_name",
        "profile__first_name",
    )
    # Une seule requête pour la liste, malgré le pays lu via le profil.
    list_select_related = ("profile__country",)
    readonly_fields = ("last_login", "date_joined")
    actions = ["desactiver_comptes", "reactiver_comptes", "marquer_verifies"]

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (_("Statut"), {"fields": ("is_active", "is_verify")}),
        (
            _("Droits"),
            {"fields": ("is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        (_("Dates"), {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "password1", "password2"),
            },
        ),
    )

    # ── Affichage ────────────────────────────────────────────────────────

    @admin.display(description=_("Pays"), ordering="profile__country")
    def country(self, obj):
        profile = getattr(obj, "profile", None)
        return profile.country if profile and profile.country_id else "—"

    # ── Droits ───────────────────────────────────────────────────────────

    def get_inline_instances(self, request, obj=None):
        # À la création, le signal fabrique le profil : un formulaire de profil
        # en plus créerait un doublon et ferait échouer l'enregistrement.
        if obj is None:
            return []
        return super().get_inline_instances(request, obj)

    def get_readonly_fields(self, request, obj=None):
        readonly = set(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            readonly.update(PERMISSION_FIELDS)
        if obj is not None and obj.pk == request.user.pk:
            readonly.update(SELF_PROTECTED_FIELDS)
        return tuple(readonly)

    def has_add_permission(self, request):
        # Un compte créé ici est un compte d'administration (voir save_model).
        return request.user.is_superuser and super().has_add_permission(request)

    def has_change_permission(self, request, obj=None):
        # Un simple administrateur ne gère que les exploitants (et son propre
        # compte), jamais un autre administrateur ni un superutilisateur.
        if (
            obj is not None
            and (obj.is_staff or obj.is_superuser)
            and obj.pk != request.user.pk
            and not request.user.is_superuser
        ):
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        # Désactiver, jamais supprimer : l'historique de l'argent y est rattaché.
        return False

    # ── Enregistrement ───────────────────────────────────────────────────

    def save_model(self, request, obj, form, change):
        obj.email = obj.email.lower().strip()

        if not change:
            # Compte créé depuis l'admin = compte d'administration : pas de
            # parcours d'inscription, donc pas de code de vérification.
            obj.is_staff = True
            obj.is_verify = True

        super().save_model(request, obj, form, change)

        if not change:
            return
        # Un compte désactivé ne doit pas garder de sessions valides, ni un
        # compte dont l'email a changé (même règle que le changement par l'API).
        desactive = "is_active" in form.changed_data and not obj.is_active
        if desactive or "email" in form.changed_data:
            revoke_all_sessions(obj)

    def user_change_password(self, request, id, form_url=""):
        response = super().user_change_password(request, id, form_url)
        # Succès = redirection après envoi du formulaire. Les sessions
        # ouvertes avec l'ancien mot de passe sont alors coupées.
        if request.method == "POST" and response.status_code == 302:
            user = self.get_object(request, unquote(id))
            if user is not None:
                revoke_all_sessions(user)
        return response

    # ── Actions groupées ─────────────────────────────────────────────────

    def _modifiables(self, request, queryset):
        """
        Écarte l'administrateur lui-même, et les comptes d'administration
        (staff ou superutilisateur) si l'administrateur n'est pas superutilisateur.
        """
        queryset = queryset.exclude(pk=request.user.pk)
        if not request.user.is_superuser:
            queryset = queryset.filter(is_staff=False, is_superuser=False)
        return queryset

    @admin.action(description=_("Désactiver les comptes sélectionnés (et couper leurs sessions)"))
    def desactiver_comptes(self, request, queryset):
        users = list(self._modifiables(request, queryset).filter(is_active=True))
        for user in users:
            user.is_active = False
            user.save(update_fields=["is_active"])
            revoke_all_sessions(user)
        self.message_user(
            request, _("%d compte(s) désactivé(s).") % len(users), messages.SUCCESS
        )

    @admin.action(description=_("Réactiver les comptes sélectionnés"))
    def reactiver_comptes(self, request, queryset):
        count = self._modifiables(request, queryset).filter(is_active=False).update(
            is_active=True
        )
        self.message_user(
            request, _("%d compte(s) réactivé(s).") % count, messages.SUCCESS
        )

    @admin.action(description=_("Marquer l'email comme vérifié (cas de support)"))
    def marquer_verifies(self, request, queryset):
        count = self._modifiables(request, queryset).filter(is_verify=False).update(
            is_verify=True
        )
        self.message_user(
            request, _("%d compte(s) marqué(s) vérifié(s).") % count, messages.SUCCESS
        )
