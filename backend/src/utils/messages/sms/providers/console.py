import logging

from .base import SMSProvider

logger = logging.getLogger(__name__)


class ConsoleSMSProvider(SMSProvider):
    """Dev : affiche le SMS dans la console, aucun appel réseau."""

    def send(self, phone, message):
        print(f"--- SMS [to:{phone}] ---")
        print(message)
        print("------------------------")
        logger.info(f"[Console SMS] Envoyé à {phone}")
        return True
