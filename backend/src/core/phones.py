"""Numéros de téléphone : un seul format en base, E.164 (« +22901... »)."""
import re

import phonenumbers


def normalize_phone(value, country_code):
    """
    Convertit une saisie libre en numéro E.164, ou lève ValueError.

    Bénin : les numéros ont dix chiffres et commencent par 01. Beaucoup de gens
    donnent encore l'ancien format à huit chiffres : on ajoute alors le 01.
    """
    text = re.sub(r"[^\d+]", "", str(value or ""))
    if country_code == "BJ":
        national = re.sub(r"^(\+|00)?229(?=\d{8}(\d{2})?$)", "", text)
        if re.fullmatch(r"\d{8}", national):
            text = f"01{national}"
    try:
        number = phonenumbers.parse(text, country_code)
    except phonenumbers.NumberParseException:
        raise ValueError("Numéro de téléphone invalide.") from None
    if (
        not phonenumbers.is_valid_number(number)
        or phonenumbers.region_code_for_number(number) != country_code
    ):
        raise ValueError("Numéro de téléphone invalide.")
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def mask_phone(value):
    """« +2290197000042 » -> « •••• 0042 »."""
    return f"•••• {value[-4:]}" if value else ""
