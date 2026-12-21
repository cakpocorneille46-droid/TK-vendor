"""Petits outils de validation, sans dépendance au reste du module."""
import re
from urllib.parse import urlsplit

# Plafond de sécurité : 1 000 milliards de XOF
MAX_AMOUNT = 10**12

_DIGITS = re.compile(r"[0-9]+")
# Suite de 13 à 19 chiffres, éventuellement séparés par des espaces ou des tirets, isolée dans un texte
_CARD_LIKE = re.compile(r"(?<![0-9])(?:[0-9][ -]?){12,18}[0-9](?![0-9])")

# Noms de clés qui trahissent des données de carte bancaire
_FORBIDDEN_KEYS = {
    "card", "card_number", "cardnumber", "pan", "cvv", "cvc", "cvn",
    "expiry", "expiry_date", "card_expiry",
}

# Clé de metadata qui contient un numéro de téléphone : on n'y cherche pas de numéro de carte,
# car un numéro à 13 chiffres (ex. Bénin : 229 + 10 chiffres) peut valider l'algorithme de Luhn par hasard.
_PHONE_KEYS = {"phone_number"}


def parse_integer_amount(value):
    """Convertit en montant entier strictement positif, ou lève ValueError.

    Accepte un entier ou un texte de chiffres. Refuse volontairement les décimaux
    (5000.50, 5000.0), les booléens et les nombres négatifs : le XOF n'a pas de centimes.
    """
    if isinstance(value, bool):
        raise ValueError("Montant invalide.")
    if isinstance(value, int):
        amount = value
    elif isinstance(value, str) and _DIGITS.fullmatch(value.strip()):
        amount = int(value.strip())
    else:
        raise ValueError("Un montant entier est attendu.")
    if amount <= 0 or amount > MAX_AMOUNT:
        raise ValueError("Montant hors limites.")
    return amount


def _luhn_valid(digits):
    total = 0
    for i, char in enumerate(reversed(digits)):
        n = int(char)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def find_card_data(value, _key=""):
    """Cherche des données de carte bancaire dans metadata. Retourne le chemin fautif, ou None.

    Deux détecteurs : un nom de clé suspect (card_number, cvv...) et une valeur qui
    ressemble à un numéro de carte (13 à 19 chiffres validant l'algorithme de Luhn),
    même noyé dans une phrase.
    """
    if isinstance(value, dict):
        for key, sub in value.items():
            if str(key).lower() in _FORBIDDEN_KEYS:
                return str(key)
            found = find_card_data(sub, _key=str(key).lower())
            if found:
                return found
    elif isinstance(value, (list, tuple)):
        for sub in value:
            found = find_card_data(sub, _key=_key)
            if found:
                return found
    elif isinstance(value, str) and _key not in _PHONE_KEYS:
        for match in _CARD_LIKE.finditer(value):
            digits = re.sub(r"[ -]", "", match.group())
            if 13 <= len(digits) <= 19 and _luhn_valid(digits):
                return _key or "valeur"
    return None


def is_allowed_return_url(url, allowed_domains):
    """Vrai si l'adresse est en https et son domaine est dans la liste blanche.

    On lit le vrai nom d'hôte (pas de piège « https://autorise.com@pirate.com »)
    et on accepte le domaine exact ou un de ses sous-domaines.
    """
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host or parts.username or parts.password:
            return False
    except ValueError:
        return False
    for domain in allowed_domains:
        domain = domain.lower().lstrip(".")
        if host == domain or host.endswith("." + domain):
            return True
    return False
