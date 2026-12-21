# Charge l'application Celery dès le démarrage de Django. Sans cette ligne,
# les tâches d'envoi de messages utiliseraient une configuration Celery par
# défaut, qui ignorerait CELERY_BROKER_URL défini dans les réglages.
from .celery import app as celery_app

__all__ = ("celery_app",)
