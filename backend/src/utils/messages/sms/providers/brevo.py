import logging

import requests

from .base import SMSProvider

logger = logging.getLogger(__name__)


class BrevoSMSProvider(SMSProvider):
    """
    Brevo Transactional SMS.
    CONFIG : API_KEY, SENDER_ID, API_URL (optionnel).
    """

    DEFAULT_URL = "https://api.brevo.com/v3/transactionalSMS/sms"

    def send(self, phone, message):
        api_key = self.config.get("API_KEY")
        sender_id = self.config.get("SENDER_ID")
        url = self.config.get("API_URL") or self.DEFAULT_URL

        if not (api_key and sender_id):
            logger.error("[Brevo SMS] Non configuré — API_KEY ou SENDER_ID manquant.")
            return False

        headers = {"accept": "application/json", "api-key": api_key, "content-type": "application/json"}
        payload = {
            "sender": sender_id,
            "recipient": phone.replace("+", ""),
            "content": message,
            "type": "transactional",
        }
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=10)
        except Exception as e:
            logger.error(f"[Brevo SMS] Erreur connexion : {e}")
            return False

        if response.status_code == 201:
            logger.info(f"[Brevo SMS] Envoyé à {phone}")
            return True
        logger.error(f"[Brevo SMS] Erreur : {response.text}")
        return False
