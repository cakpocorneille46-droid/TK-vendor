"""
Routes de surveillance, appelées par l'hébergeur ou un outil de supervision.

Elles sont publiques (sans authentification) : elles ne doivent donc jamais
renvoyer le détail d'une erreur (adresse de la base, nom d'hôte, message de
bibliothèque), qui aiderait un attaquant. Le détail va dans les journaux, la
réponse ne dit que OK ou FAIL.
"""
import logging

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)


def _check_database():
    connection.ensure_connection()


def _check_cache():
    # Le cache stocke les codes OTP : s'il ne restitue pas ce qu'on lui confie,
    # aucune vérification d'email ne peut aboutir.
    cache.set("healthcheck_test", "ok", 5)
    if cache.get("healthcheck_test") != "ok":
        raise RuntimeError("Le cache ne restitue pas la valeur écrite.")


def _celery_workers_active():
    from celery import current_app

    return bool(current_app.control.inspect(timeout=1.0).stats())


@require_safe
def healthcheck(request):
    """Contrôle complet : base de données, cache, Celery."""
    checks = {}
    healthy = True

    for name, check in (("database", _check_database), ("cache", _check_cache)):
        try:
            check()
            checks[name] = "OK"
        except Exception:
            logger.exception("Healthcheck : échec du contrôle « %s »", name)
            checks[name] = "FAIL"
            healthy = False

    # Celery n'est jamais bloquant : sans worker, les messages partent en
    # synchrone (voir utils.messages.sender). C'est un avertissement, pas une panne.
    try:
        checks["celery"] = "OK" if _celery_workers_active() else "WARN: no active workers"
    except Exception:
        logger.warning("Healthcheck : Celery injoignable", exc_info=True)
        checks["celery"] = "WARN: unavailable"

    return JsonResponse(
        {
            "status": "healthy" if healthy else "unhealthy",
            "timestamp": timezone.now().isoformat(),
            "environment": "development" if settings.DEBUG else "production",
            "checks": checks,
        },
        status=200 if healthy else 503,
    )


@require_safe
def readiness(request):
    """L'application peut-elle recevoir du trafic ? (base de données joignable)"""
    try:
        _check_database()
    except Exception:
        logger.exception("Readiness : base de données injoignable")
        return JsonResponse({"status": "not ready"}, status=503)
    return JsonResponse({"status": "ready"}, status=200)


@require_safe
def liveness(request):
    """Le processus répond-il ? Aucun contrôle externe : s'il répond, il vit."""
    return JsonResponse({"status": "alive"}, status=200)
