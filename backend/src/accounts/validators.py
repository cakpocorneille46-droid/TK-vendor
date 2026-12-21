"""
Validators pour l'app accounts.

Ils lèvent l'erreur standard de Django : les serializers de l'API comme les
formulaires de l'admin la comprennent, ce qui garde une seule règle de mot de
passe pour les deux.
"""
from django.core.exceptions import ValidationError

PASSWORD_MIN_LENGTH = 8
# Plafond : hacher un mot de passe est volontairement coûteux, donc accepter un
# texte de plusieurs mégaoctets permettrait de saturer le serveur.
PASSWORD_MAX_LENGTH = 128


def validate_password_strength(value):
    """
    Valide la force du mot de passe.

    Règles :
    - de 8 à 128 caractères
    - au moins 1 majuscule
    - au moins 1 minuscule
    - au moins 1 chiffre
    - au moins 1 caractère spécial (tout ce qui n'est ni lettre ni chiffre :
      !@#$%^&*, mais aussi espace, ~, ', etc.)
    """
    if len(value) < PASSWORD_MIN_LENGTH:
        raise ValidationError(
            f"Le mot de passe doit contenir au moins {PASSWORD_MIN_LENGTH} caractères."
        )

    if len(value) > PASSWORD_MAX_LENGTH:
        raise ValidationError(
            f"Le mot de passe ne doit pas dépasser {PASSWORD_MAX_LENGTH} caractères."
        )

    if not any(c.isupper() for c in value):
        raise ValidationError("Le mot de passe doit contenir au moins une majuscule.")

    if not any(c.islower() for c in value):
        raise ValidationError("Le mot de passe doit contenir au moins une minuscule.")

    if not any(c.isdigit() for c in value):
        raise ValidationError("Le mot de passe doit contenir au moins un chiffre.")

    if not any(not c.isalnum() for c in value):
        raise ValidationError(
            "Le mot de passe doit contenir au moins un caractère spécial (!@#$%^&*…)."
        )

    return value
