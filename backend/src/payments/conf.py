"""Lecture des réglages du module.

Tout se configure via un dictionnaire PAYMENTS dans settings.py.
"""
from django.conf import settings

DEFAULTS = {
    # Provider utilisé quand l'appelant n'en précise pas (vide = l'appelant doit toujours le préciser)
    "DEFAULT_PROVIDER": "",
    # {"nom": {"CLASS": "chemin.vers.Classe", ...config propre au provider}}
    "PROVIDERS": {},
    "DEFAULT_CURRENCY": "XOF",
    # Durée de validité d'un paiement avant passage en EXPIRED (si l'appelant n'en précise pas)
    "DEFAULT_TTL_MINUTES": 30,
    # Plafond de la durée demandée par l'appelant
    "MAX_TTL_MINUTES": 1440,
    # Jeton que l'app métier envoie (Authorization: Bearer ...) pour appeler l'API
    "API_TOKEN": "",
    # Domaines autorisés pour metadata["return_url"] (le domaine exact ou ses sous-domaines)
    "ALLOWED_RETURN_DOMAINS": [],
    # Taille maximale d'un webhook accepté (protège la base contre le remplissage)
    "MAX_WEBHOOK_BYTES": 65536,
    # Délai avant la première ré-tentative d'une annonce non livrée (évite de doubler l'annonce
    # immédiate). Il double ensuite à chaque échec, jusqu'au plafond ci-dessous.
    "ANNOUNCE_RETRY_DELAY_SECONDS": 30,
    # Plafond du délai entre deux tentatives (secondes) : 1 heure
    "ANNOUNCE_MAX_RETRY_DELAY_SECONDS": 3600,
    # Après ce nombre d'échecs d'annonce, une anomalie est levée pour alerter
    "ANNOUNCE_ALERT_AFTER_ATTEMPTS": 5,
    # Un paiement « inconnu » depuis plus longtemps que ça lève une anomalie
    "UNKNOWN_ALERT_HOURS": 24,
}


def get(key):
    return {**DEFAULTS, **getattr(settings, "PAYMENTS", {})}[key]
