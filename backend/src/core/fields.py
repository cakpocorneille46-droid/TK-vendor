import re

from django import forms
from django.core.exceptions import ValidationError
from django.db import models

RESEAU_PATTERN = re.compile(r"^[A-Z0-9_]{2,20}$")


def normaliser_reseaux(valeurs):
    """Majuscules, sans espaces ni doublons, dans l'ordre de saisie."""
    resultat = []
    for valeur in valeurs:
        code = str(valeur).strip().upper()
        if code and code not in resultat:
            resultat.append(code)
    return resultat


def valider_reseaux(value):
    if not isinstance(value, list):
        raise ValidationError("Une liste de réseaux est attendue.")
    for code in value:
        if not isinstance(code, str) or not RESEAU_PATTERN.match(code):
            raise ValidationError(
                f"Code de réseau invalide : {code!r} "
                "(2 à 20 caractères : lettres majuscules, chiffres ou _)."
            )


class ReseauxFormField(forms.CharField):
    """Saisie en texte simple (MTN, MOOV, CELTIIS) au lieu de JSON."""

    def prepare_value(self, value):
        if isinstance(value, list):
            return ", ".join(value)
        return value

    def to_python(self, value):
        value = super().to_python(value)
        if not value:
            return []
        return normaliser_reseaux(value.split(","))

    def has_changed(self, initial, data):
        return self.prepare_value(initial) != self.prepare_value(self.to_python(data))


class ReseauxField(models.JSONField):
    """Liste de codes de réseaux Mobile Money, par exemple ["MTN", "MOOV"]."""

    default_validators = [valider_reseaux]

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("default", list)
        super().__init__(*args, **kwargs)

    def formfield(self, **kwargs):
        return models.Field.formfield(
            self, **{"form_class": ReseauxFormField, **kwargs}
        )
