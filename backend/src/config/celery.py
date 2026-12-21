import os
from celery import Celery

# Réglages Django à utiliser quand Celery est lancé seul (le worker).
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("config")

# Lit les réglages Django préfixés par CELERY_ (par exemple CELERY_BROKER_URL).
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.autodiscover_tasks(["utils.messages"])

app.conf.timezone = "Africa/Porto-Novo"
app.conf.enable_utc = True
