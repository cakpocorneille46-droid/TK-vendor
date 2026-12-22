from decouple import Csv, UndefinedValueError, config
from django.core.exceptions import ImproperlyConfigured
import dj_database_url

from .base import *  # noqa: F401,F403


SITE_BASE_URL = config("SITE_BASE_URL",default="")

# ─── Sécurité de base ─────────────────────────────────────────────────────

DEBUG = False

SECRET_KEY = config("SECRET_KEY", default="")

ALLOWED_HOSTS = config("ALLOWED_HOSTS", cast=Csv())

CSRF_TRUSTED_ORIGINS = config("CSRF_TRUSTED_ORIGINS", default="", cast=Csv())

#────────────────── Base de donnée ─────────────────────────────────────────

DATABASES = {
    "default": {
        **dj_database_url.parse(config("DATABASE_URL"), conn_max_age=60),
        "OPTIONS": {"sslmode": config("DB_SSLMODE", default="require")},
    }
}

# ─── HTTPS, cookies et en-têtes de sécurité ───────────────────────────────

SESSION_COOKIE_SECURE = True

CSRF_COOKIE_SECURE = True

SESSION_COOKIE_SAMESITE = "Lax"

CSRF_COOKIE_SAMESITE = "Lax"

X_FRAME_OPTIONS = "DENY"

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=True, cast=bool)
SECURE_HSTS_SECONDS = config("SECURE_HSTS_SECONDS", default=3600, cast=int)
SECURE_HSTS_INCLUDE_SUBDOMAINS = config("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False, cast=bool)
SECURE_HSTS_PRELOAD = config("SECURE_HSTS_PRELOAD", default=False, cast=bool)

# ─── Fichiers statiques──────────────────────────────────────
MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")  # noqa: F405

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}


# Utilisé par Celery et par le cache.
REDIS_URL = config("REDIS_URL", default="")

# ─── Celery ───────────────────────────────────────────────────────────────

CELERY_BROKER_URL = config("CELERY_BROKER_URL", default=REDIS_URL)
CELERY_RESULT_BACKEND = config("CELERY_RESULT_BACKEND", default=CELERY_BROKER_URL)
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_ALWAYS_EAGER = config("CELERY_TASK_ALWAYS_EAGER", default=False, cast=bool)

# ─── Redis : cache et broker Celery ───────────────────────────────────────

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_URL,
    },
}

# ─── Adresse des visiteurs (limites d'essais) ─────────────────────────────
# Nombre de proxys de confiance devant Django.
REST_FRAMEWORK["NUM_PROXIES"] = config("TRUSTED_PROXY_COUNT", default=1, cast=int)  # noqa: F405

# ─── Suivi des erreurs ───────────────────────────────

SENTRY_DSN = config("SENTRY_DSN", default="")
if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration
    from sentry_sdk.integrations.celery import CeleryIntegration

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration(), CeleryIntegration()],
        traces_sample_rate=0.1,
        environment="production",
        send_default_pii=False,
    )


# ─── Journaux ─────────────────────────────────────────────────────────────
LOG_LEVEL = config("LOG_LEVEL", default="INFO").upper()
LOGGING["root"]["level"] = LOG_LEVEL  # noqa: F405
