import socket

from decouple import config

from .base import *  # noqa: F401,F403

# ─── Sécurité ─────────────────────────────────────────────────────────────



def _get_network_ip():
    """Retourne l'IP de la machine sur le réseau local, ou None.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return None


NETWORK_IP = _get_network_ip()
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"] + ([NETWORK_IP] if NETWORK_IP else [])

# ─── Adresse publique du site ─────────────────────────────────────────────
SITE_BASE_URL = config(
    "SITE_BASE_URL",
    default=f"http://{NETWORK_IP or 'localhost'}:8000",
)

# ─── Documentation Swagger─────────────────────
INSTALLED_APPS += ["drf_yasg"]  # noqa: F405

# ─── Base de données ──────────────────────────────────────────────────────


# ─── Messages (email, SMS, WhatsApp) ──────────────────────────────────────
MESSAGING["email"]["PRIMARY_PROVIDER"] = "console"
MESSAGING["sms"]["PRIMARY_PROVIDER"] = "console"
MESSAGING["whatsapp"]["PRIMARY_PROVIDER"] = "console"

# ─── Retraits ─────────────────────────────────────────────────────────────
# Le prestataire de simulation verse aussitôt.
PAYOUTS_AUTO_SEND = True

# ─── Cache ────────────────────────────────────────────────────────────────
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}

# ─── Celery ───────────────────────────────────────────────────────────────
CELERY_BROKER_URL = "memory://"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True


# ─── Journaux ─────────────────────────────────────────────────────────────
LOGGING["root"]["level"] = "INFO"  # noqa: F405
