"""
Gestion générique des codes OTP (One-Time Password).

Ce module centralise tout le cycle de vie d'un code : génération, envoi
(délégué à `notifications.notify`), stockage en cache, vérification et
protection contre les essais répétés.

La clé de cache est dérivée automatiquement de (channel, destination), donc
l'appelant n'a jamais à gérer de clé lui-même :

    send_otp('email', user.email)
    verify_otp('email', user.email, code_saisi)
"""
import logging
import secrets
import string

from django.conf import settings
from django.core.cache import cache

from utils.messages.notifications import notify

logger = logging.getLogger(__name__)

OTP_MAX_FAILS = 5


def _generate_code(length=6):
    return "".join(secrets.choice(string.digits) for _ in range(length))


def _cache_key(channel, destination):
    return f"otp:{channel}:{destination}"


def _fails_key(channel, destination):
    return f"{_cache_key(channel, destination)}:fails"


def send_otp(channel, destination, **extra):
    """
    Génère un code OTP, l'envoie via `notify`, et le stocke en cache
    UNIQUEMENT si l'envoi a réussi.

    Args:
        channel (str): 'email' | 'sms' | 'whatsapp'
        destination (str): adresse email ou numéro de téléphone
        **extra: paramètres optionnels
            - length (int): nombre de chiffres du code (défaut 6)
            - ttl (int): durée de vie en secondes (défaut settings.OTP_TTL)
            - message (str): message personnalisé (sinon message par défaut)
            - message_builder (callable): fonction `code -> dict` retournant
              tout ou partie de {'message', 'subject', 'html_message'}. Utile
              quand le contenu (ex : modèle HTML) a besoin du code généré.
            - subject (str): sujet de l'email (canal 'email')
            - html_message (str): corps HTML (canal 'email')
            - context (str): libellé pour les journaux

    Returns:
        str | None: le code généré si l'envoi a réussi, None sinon.
    """
    length = extra.pop("length", 6)
    ttl = extra.pop("ttl", settings.OTP_TTL)
    context = extra.setdefault("context", "otp")
    message_builder = extra.pop("message_builder", None)

    code = _generate_code(length)

    if message_builder:
        extra.update(message_builder(code) or {})

    message = extra.pop("message", None) or f"Votre code de vérification est : {code}"

    sent = notify(channel, destination, message, **extra)
    if not sent:
        logger.error(f"[{context}] OTP non envoyé, code non stocké ({channel}:{destination}).")
        return None

    cache.set(_cache_key(channel, destination), code, timeout=ttl)
    # Le compteur d'essais appartient à un code : un nouveau code repart de zéro.
    cache.delete(_fails_key(channel, destination))
    return code


def verify_otp(channel, destination, code, **extra):
    """
    Vérifie le code saisi pour (channel, destination).

    Limite le nombre d'essais : après `max_fails` codes faux, le code est
    détruit et il faut en demander un nouveau.

    Args:
        channel (str): 'email' | 'sms' | 'whatsapp'
        destination (str): adresse email ou numéro de téléphone
        code (str): code saisi par l'utilisateur
        **extra: paramètres optionnels
            - max_fails (int): nombre d'essais autorisés (défaut 5)
            - ttl (int): durée de vie du compteur d'essais (défaut settings.OTP_TTL)

    Returns:
        tuple: (success: bool, error_message: str)
    """
    max_fails = extra.get("max_fails", OTP_MAX_FAILS)
    ttl = extra.get("ttl", settings.OTP_TTL)

    key = _cache_key(channel, destination)
    fkey = _fails_key(channel, destination)

    stored_code = cache.get(key)
    if not stored_code:
        return False, "Code expiré ou invalide. Demandez un nouveau code."

    # On compte l'essai AVANT de comparer, et de façon atomique : si plusieurs
    # requêtes arrivent en même temps, chacune obtient un numéro d'essai
    # distinct, donc personne ne peut dépasser la limite en jouant sur la
    # simultanéité.
    cache.add(fkey, 0, timeout=ttl)
    try:
        attempts = cache.incr(fkey)
    except ValueError:  # le compteur a expiré entre-temps
        cache.set(fkey, 1, timeout=ttl)
        attempts = 1

    if attempts > max_fails:
        cache.delete(key)
        cache.delete(fkey)
        return False, "Trop de tentatives. Veuillez demander un nouveau code."

    # Comparaison sur des octets : compare_digest refuse un texte contenant des
    # caractères non ASCII (par exemple des chiffres arabes), ce qui ferait
    # planter la vérification au lieu de la refuser proprement.
    if not secrets.compare_digest(str(stored_code).encode(), str(code).encode()):
        remaining = max_fails - attempts
        return False, f"Code incorrect. {remaining} tentative(s) restante(s)."

    cache.delete(key)
    cache.delete(fkey)
    return True, ""


def check_resend_rate_limit(channel, destination, cooldown=60):
    """
    Anti-spam sur le renvoi de code : True si un renvoi est autorisé (et
    déclenche aussitôt le délai d'attente), False si c'est trop tôt.
    """
    key = f"{_cache_key(channel, destination)}:resend_rate_limit"
    # add() n'écrit que si la clé n'existe pas, en une seule opération : deux
    # demandes simultanées ne peuvent pas passer toutes les deux.
    return cache.add(key, True, timeout=cooldown)
