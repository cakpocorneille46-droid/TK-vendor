"""
Tâches Celery d'envoi de messages.

Le choix du provider et le secours (brevo, puis DEFAULT_PROVIDER) sont gérés
par `router.deliver`. Si tous les providers échouent, la tâche lève
DeliveryError : en asynchrone l'échec est visible dans Celery, en synchrone
c'est `notifications.notify` qui l'attrape et le journalise.
"""
from celery import shared_task

from .router import DeliveryError, deliver


@shared_task(name="utils.messages.send_email_task")
def send_email_task(subject, message, recipient_list, from_email=None, fail_silently=False, html_message=None):
    try:
        return deliver(
            "email", "send", subject, message, recipient_list,
            from_email=from_email, html_message=html_message,
        )
    except DeliveryError:
        if not fail_silently:
            raise
        return False


@shared_task(name="utils.messages.send_sms_task")
def send_sms_task(phone, message):
    return deliver("sms", "send", phone, message)


@shared_task(name="utils.messages.send_whatsapp_task")
def send_whatsapp_task(phone, message):
    return deliver("whatsapp", "send", phone, message)
