import logging

from .base import WhatsAppProvider

logger = logging.getLogger(__name__)


class ConsoleWhatsAppProvider(WhatsAppProvider):
    """Dev : affiche le message dans le terminal, aucun appel réseau."""

    def send(self, phone, message):
        self._print("TEXT", phone, message)
        return True

    def send_template(self, phone, template_name, language_code="fr", components=None):
        content = f"template={template_name} lang={language_code} components={components}"
        self._print("TEMPLATE", phone, content)
        return True

    @staticmethod
    def _print(msg_type, phone, content):
        logger.info(f"[WhatsApp Console] [{msg_type}] → {phone}")
        print(
            f"\n{'─' * 60}\n"
            f"  WHATSAPP [{msg_type}]  to: {phone}\n"
            f"{'─' * 60}\n"
            f"{content}\n"
            f"{'─' * 60}\n"
        )
