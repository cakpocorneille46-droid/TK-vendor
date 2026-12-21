"""
Envoi d'un message sur un canal donné (email, sms, whatsapp).
"""
import logging

from utils.messages.sender import send_email, send_message_whatsapp, send_sms

logger = logging.getLogger(__name__)


def notify(channel, destination, message, **extra):
    """
    Envoie `message` à `destination` via `channel`.

    Args:
        channel (str): 'email' | 'sms' | 'whatsapp'
        destination (str): adresse email ou numéro de téléphone
        message (str): corps du message (texte brut)
        **extra: paramètres propres au canal :
            - subject (str): sujet de l'email (canal 'email' uniquement)
            - html_message (str): version HTML (canal 'email' uniquement)
            - context (str): libellé pour les journaux

    Returns:
        bool: True si l'envoi a réussi, False sinon (l'erreur est journalisée).
    """
    context = extra.get("context", channel)

    if not destination:
        logger.warning(f"[{context}] Aucune destination fournie pour le canal '{channel}'.")
        return False

    try:
        if channel == "email":
            result = send_email(
                extra.get("subject", ""),
                message,
                [destination],
                html_message=extra.get("html_message"),
            )
        elif channel == "sms":
            result = send_sms(destination, message)
        elif channel == "whatsapp":
            result = send_message_whatsapp(destination, message)
        else:
            logger.error(f"[{context}] Canal inconnu : '{channel}'.")
            return False

        if result is False:
            logger.error(f"[{context}] Échec de l'envoi ({channel}) à {destination}.")
            return False

        return True

    except Exception as e:
        logger.error(f"[{context}] Erreur lors de l'envoi ({channel}) à {destination} : {e}")
        return False
