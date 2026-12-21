from abc import ABC, abstractmethod


class SMSProvider(ABC):
    def __init__(self, config):
        self.config = config or {}

    @abstractmethod
    def send(self, phone: str, message: str) -> bool:
        """Envoie un SMS. True si accepté par le provider."""
