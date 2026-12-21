import logging

logger = logging.getLogger(__name__)


def has_active_celery_workers(app=None):
    """
    Vérifie si au moins un worker Celery est connecté et actif.

    `app` est facultatif : sans lui, on prend l'application de config.celery.
    On l'importe au moment de l'appel (et non en haut du fichier) pour éviter
    un import circulaire.

    Retourne False au moindre doute : mieux vaut envoyer le message en
    synchrone que de laisser une tâche orpheline dans une file que personne ne
    lit.
    """
    try:
        if app is None:
            from config.celery import app as celery_app

            app = celery_app

        # inspect() envoie un ping à tous les workers via le broker. Le délai
        # court (1 s) évite de bloquer longtemps la requête quand personne ne
        # répond.
        active_workers = app.control.inspect(timeout=1.0).active()

        # Un dictionnaire {nom_du_worker: [tâches en cours]}, ou None s'il n'y
        # a aucune réponse dans le délai.
        return bool(active_workers)

    except Exception as exc:
        logger.warning(
            f"[has_active_celery_workers] Vérification impossible : {exc}. "
            f"Fallback synchrone activé."
        )
        return False
