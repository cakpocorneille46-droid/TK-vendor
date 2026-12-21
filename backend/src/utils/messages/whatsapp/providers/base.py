from abc import ABC, abstractmethod


class WhatsAppProvider(ABC):
    def __init__(self, config):
        self.config = config or {}

    @abstractmethod
    def send(self, phone: str, message: str) -> bool:
        """
        Envoie un texte libre. Avec la Cloud API de Meta, il n'est accepté que
        dans les 24 h suivant le dernier message du client ; sinon, utiliser
        send_template.
        """

    @abstractmethod
    def send_template(
        self,
        phone: str,
        template_name: str,
        language_code: str = "fr",
        components: list | None = None,
    ) -> bool:
        """Envoie un message template approuvé."""
