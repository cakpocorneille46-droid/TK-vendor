"""
Formulaires de l'administration des comptes.

Ils servent uniquement à l'admin : l'API passe par les serializers. Les
règles sont les mêmes des deux côtés (email unique à la casse près, mot de
passe assez fort), pour qu'un compte créé à la main ne soit pas plus faible
qu'un compte créé par l'inscription.
"""
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserChangeForm, UserCreationForm

from .validators import validate_password_strength

User = get_user_model()


class UniqueEmailMixin:
    """
    Email en minuscules et unique à la casse près.

    Sans cela, « Bob@x.com » passerait la validation du formulaire (qui
    compare à l'identique) puis serait refusé par la contrainte de la base :
    une erreur 500 au lieu d'un message clair.
    """

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        doublons = User.objects.filter(email__iexact=email)
        if self.instance.pk:
            doublons = doublons.exclude(pk=self.instance.pk)
        if doublons.exists():
            raise forms.ValidationError(
                "Un compte existe déjà avec cet email.", code="unique"
            )
        return email


class CustomUserCreationForm(UniqueEmailMixin, UserCreationForm):
    class Meta:
        model = User
        fields = ("email",)

    def clean_password1(self):
        return validate_password_strength(self.cleaned_data["password1"])


class CustomUserChangeForm(UniqueEmailMixin, UserChangeForm):
    class Meta:
        model = User
        fields = (
            "email",
            "is_active",
            "is_verify",
            "is_staff",
            "is_superuser",
            "groups",
            "user_permissions",
        )
