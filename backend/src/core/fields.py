import re

from django import forms
from django.core.exceptions import ValidationError
from django.db import models

NETWORK_PATTERN = re.compile(r"^[A-Z0-9_]{2,20}$")


def normalize_networks(values):
    """Majuscules, sans espaces ni doublons, dans l'ordre de saisie."""
    result = []
    for value in values:
        code = str(value).strip().upper()
        if code and code not in result:
            result.append(code)
    return result


def validate_networks(value):
    if not isinstance(value, list):
        raise ValidationError("Une liste de réseaux est attendue.")
    for code in value:
        if not isinstance(code, str) or not NETWORK_PATTERN.match(code):
            raise ValidationError(
                f"Code de réseau invalide : {code!r} "
                "(2 à 20 caractères : lettres majuscules, chiffres ou _)."
            )


class NetworksFormField(forms.CharField):
    """Saisie en texte simple (MTN, MOOV, CELTIIS) au lieu de JSON."""

    def prepare_value(self, value):
        if isinstance(value, list):
            return ", ".join(value)
        return value

    def to_python(self, value):
        value = super().to_python(value)
        if not value:
            return []
        return normalize_networks(value.split(","))

    def has_changed(self, initial, data):
        return self.prepare_value(initial) != self.prepare_value(self.to_python(data))


class NetworksField(models.JSONField):
    """Liste de codes de réseaux Mobile Money, par exemple ["MTN", "MOOV"]."""

    default_validators = [validate_networks]

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("default", list)
        super().__init__(*args, **kwargs)

    def formfield(self, **kwargs):
        return models.Field.formfield(
            self, **{"form_class": NetworksFormField, **kwargs}
        )
