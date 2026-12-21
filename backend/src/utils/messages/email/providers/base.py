from abc import ABC, abstractmethod


class EmailProvider(ABC):
    def __init__(self, config):
        self.config = config or {}

    def resolve_from(self, from_email):
        """Expéditeur : celui passé à send(), sinon DEFAULT_FROM_EMAIL de la configuration."""
        return from_email or self.config.get("DEFAULT_FROM_EMAIL")

    @abstractmethod
    def send(self, subject, message, recipient_list, from_email=None, html_message=None) -> bool:
        """Envoie un email. True si accepté ; peut lever une exception en cas d'erreur."""
