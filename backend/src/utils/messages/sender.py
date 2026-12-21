import logging

from django.utils.html import strip_tags

from utils.celery_utils import has_active_celery_workers
from utils.messages.tasks import send_email_task, send_sms_task, send_whatsapp_task

logger = logging.getLogger(__name__)


def _dispatch(task, *args):
    """
    Envoie via Celery si un worker est actif, sinon exécute la même tâche
    directement, dans la requête en cours.
    """
    if has_active_celery_workers(app=task.app):
        task.delay(*args)
        logger.info(f"[{task.name}] envoyé à Celery")
        return True

    logger.warning(f"[{task.name}] Aucun worker Celery actif — envoi synchrone")
    return task(*args)


def send_email(subject, message, recipient_list, html_message=None):
    """Envoie un email. Il faut au moins `message` ou `html_message`."""
    if not message and not html_message:
        raise ValueError("send_email nécessite au moins 'message' ou 'html_message'.")

    if not message:
        message = strip_tags(html_message)

    # L'ordre suit la signature de send_email_task :
    # (subject, message, recipient_list, from_email, fail_silently, html_message)
    # from_email=None -> DEFAULT_FROM_EMAIL ; fail_silently=False -> les erreurs
    # remontent, et notify() les journalise.
    return _dispatch(send_email_task, subject, message, recipient_list, None, False, html_message)


def send_sms(phone, message):
    """Envoie un SMS."""
    return _dispatch(send_sms_task, phone, message)


def send_message_whatsapp(phone, message):
    """Envoie un message WhatsApp."""
    return _dispatch(send_whatsapp_task, phone, message)
