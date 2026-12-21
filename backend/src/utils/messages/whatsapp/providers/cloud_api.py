import logging

import requests

from .base import WhatsAppProvider

logger = logging.getLogger(__name__)


class WhatsAppCloudAPIProvider(WhatsAppProvider):
    """
    Meta WhatsApp Business Platform — Cloud API.
    https://developers.facebook.com/docs/whatsapp/cloud-api
    CONFIG : ACCESS_TOKEN, PHONE_NUMBER_ID, API_VERSION (optionnel).
    """

    GRAPH_BASE = "https://graph.facebook.com"

    def __init__(self, config):
        super().__init__(config)
        self.access_token = self.config.get("ACCESS_TOKEN", "")
        self.phone_number_id = self.config.get("PHONE_NUMBER_ID", "")
        self.api_version = self.config.get("API_VERSION", "v19.0")

    @property
    def _endpoint(self):
        return f"{self.GRAPH_BASE}/{self.api_version}/{self.phone_number_id}/messages"

    def _post(self, payload):
        """Envoie à l'API Graph. True si Meta a accepté le message."""
        if not (self.access_token and self.phone_number_id):
            logger.error("[WhatsApp Cloud API] Non configuré : ACCESS_TOKEN ou PHONE_NUMBER_ID manquant.")
            return False

        to = payload.get("to", "?")
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        try:
            response = requests.post(self._endpoint, json=payload, headers=headers, timeout=10)
            data = response.json()

            if response.status_code == 200 and data.get("messages"):
                msg_id = data["messages"][0].get("id", "?")
                logger.info(f"[WhatsApp Cloud API] Envoi OK → {to} (type={payload.get('type')}, id={msg_id})")
                return True

            error = data.get("error", {})
            logger.error(
                f"[WhatsApp Cloud API] Échec HTTP {response.status_code} → {to} | "
                f"code={error.get('code')} subcode={error.get('error_subcode')} "
                f"msg={error.get('message')}"
            )
            return False

        except requests.Timeout:
            logger.error(f"[WhatsApp Cloud API] Délai dépassé (10 s) → {to}")
            return False
        except Exception as e:
            logger.error(f"[WhatsApp Cloud API] Erreur → {to} : {e}")
            return False

    def send(self, phone, message):
        return self._post({
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": phone,
            "type": "text",
            "text": {"preview_url": False, "body": message},
        })

    def send_template(self, phone, template_name, language_code="fr", components=None):
        """
        `components` porte les variables du template, par exemple :
            [{"type": "body", "parameters": [{"type": "text", "text": "Kokou"}]}]
        """
        template = {"name": template_name, "language": {"code": language_code}}
        if components:
            template["components"] = components
        return self._post({
            "messaging_product": "whatsapp",
            "to": phone,
            "type": "template",
            "template": template,
        })
