"""
Choix du provider d'un canal, et envoi avec secours (fallback).

Pour chaque canal (email, sms, whatsapp), l'ordre d'essai est :

    1. PRIMARY_PROVIDER   : le fournisseur utilisé en temps normal ;
    2. DEFAULT_PROVIDER   : le dernier recours, essayé seulement si le premier échoue.

Si les deux noms sont identiques, il n'est essayé qu'une fois.

Réglage attendu (voir base.py) :

    MESSAGING = {
        "email": {
            "PRIMARY_PROVIDER": "brevo",
            "DEFAULT_PROVIDER": "smtp",
            "DEFAULT_FROM_EMAIL": "...",           # option commune au canal
            "PROVIDERS": {"brevo": {...}, "smtp": {...}},
        },
        ...
    }

Les options communes du canal (tout ce qui n'est ni PRIMARY_PROVIDER, ni
DEFAULT_PROVIDER, ni PROVIDERS) sont transmises à chaque provider, avec sa
propre configuration par-dessus : en cas de conflit, c'est celle du provider
qui l'emporte.

Ajouter un provider : voir le REGISTRY de chaque canal (messages/<canal>/providers/).

Extension future : `deliver(..., providers=[...])` permet déjà d'imposer
une liste de fournisseurs pour un envoi précis. Le routage par pays ou par
type de message s'ajoutera dans `get_provider_chain`, sans changer les appelants.
"""
import logging
from importlib import import_module

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

logger = logging.getLogger(__name__)

CHANNELS = ("email", "sms", "whatsapp")

# Clés du dictionnaire d'un canal qui ne sont pas des options communes.
_ROUTING_KEYS = {"PRIMARY_PROVIDER", "DEFAULT_PROVIDER", "PROVIDERS"}


class DeliveryError(Exception):
    """Tous les providers essayés ont échoué."""


# ─── Construction de la chaîne de providers ───────────────────────────────

def _channel_conf(channel):
    if channel not in CHANNELS:
        raise ValueError(f"Canal inconnu : '{channel}' (attendu : {', '.join(CHANNELS)}).")
    try:
        return settings.MESSAGING[channel]
    except (AttributeError, KeyError):
        raise ImproperlyConfigured(f"settings.MESSAGING['{channel}'] n'est pas défini.")


def _provider_names(channel, conf, providers=None):
    """Noms à essayer, dans l'ordre, sans doublon."""
    if providers:
        names = list(providers)
        default = conf.get("DEFAULT_PROVIDER")
        if default:
            names.append(default)  # le dernier recours reste toujours en fin de liste
    else:
        names = [conf.get("PRIMARY_PROVIDER"), conf.get("DEFAULT_PROVIDER")]

    ordered = []
    for name in names:
        if name and name not in ordered:
            ordered.append(name)

    if not ordered:
        raise ImproperlyConfigured(
            f"settings.MESSAGING['{channel}'] : PRIMARY_PROVIDER et DEFAULT_PROVIDER sont absents."
        )
    return ordered


def _provider_class(channel, name):
    """
    Classe du provider. Ordre de recherche :
      1. une classe dédiée déclarée dans le REGISTRY du canal ;
      2. sinon le provider générique du canal (email : backends Django / Anymail).
    """
    module = import_module(f"{__package__}.{channel}.providers")

    registry = getattr(module, "REGISTRY", {})
    if name in registry:
        return registry[name]

    generic = getattr(module, "GENERIC_PROVIDER", None)
    if generic is not None:
        return generic

    raise ImproperlyConfigured(
        f"Provider {channel} inconnu : « {name} » (attendu : {', '.join(registry)})."
    )


def _build_provider(channel, conf, name):
    # Garde-fou : le provider « console » affiche les messages (donc les codes OTP).
    if name == "console" and not settings.DEBUG:
        raise ImproperlyConfigured(
            f"Le provider {channel} « console » est interdit hors DEBUG : "
            "il afficherait les messages (codes OTP compris) dans les journaux."
        )

    provider_conf = conf.get("PROVIDERS", {}).get(name)
    if provider_conf is None:
        raise ImproperlyConfigured(
            f"settings.MESSAGING['{channel}']['PROVIDERS'] ne contient pas « {name} »."
        )

    common = {k: v for k, v in conf.items() if k not in _ROUTING_KEYS}
    return _provider_class(channel, name)({**common, **provider_conf})


def get_provider_chain(channel, providers=None):
    """
    Retourne la liste [(nom, instance), ...] dans l'ordre d'essai.
    Lève ImproperlyConfigured si la configuration est invalide : une erreur
    de configuration n'est jamais « absorbée » par le secours.
    """
    conf = _channel_conf(channel)
    return [
        (name, _build_provider(channel, conf, name))
        for name in _provider_names(channel, conf, providers)
    ]


# ─── Envoi avec secours ───────────────────────────────────────────────────

def deliver(channel, method, *args, providers=None, **kwargs):
    """
    Appelle `provider.<method>(*args, **kwargs)` sur chaque provider de la
    chaîne, jusqu'au premier qui accepte (retourne True).

    Un provider qui retourne False ou lève une exception est journalisé,
    puis on passe au suivant. Si tous échouent, lève DeliveryError.

    Args:
        channel (str): 'email' | 'sms' | 'whatsapp'
        method (str): méthode du provider ('send', 'send_template'...)
        providers (list[str] | None): noms imposés pour cet envoi (optionnel).
    """
    chain = get_provider_chain(channel, providers)
    failures = []

    for name, provider in chain:
        try:
            if getattr(provider, method)(*args, **kwargs):
                if failures:
                    logger.warning(
                        f"[{channel}] Envoyé via « {name} » après échec de : "
                        f"{', '.join(n for n, _ in failures)}."
                    )
                return True
            failures.append((name, "refusé par le provider"))
            logger.error(f"[{channel}] « {name} » a refusé l'envoi.")
        except Exception as e:
            failures.append((name, repr(e)))
            logger.exception(f"[{channel}] Erreur avec « {name} » : {e}")

    detail = "; ".join(f"{name}: {reason}" for name, reason in failures)
    raise DeliveryError(f"Échec de l'envoi ({channel}) sur tous les providers — {detail}")
