import sys
import threading

from django.core.mail.backends.base import BaseEmailBackend

_LINE = "─" * 60


class ConsoleBackend(BaseEmailBackend):
    """
    Backend email de développement : affiche chaque message en clair dans la
    console (expéditeur, destinataires, sujet, texte). Aucun appel réseau.
    """

    def __init__(self, *args, stream=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.stream = stream or sys.stdout
        self._lock = threading.RLock()

    def send_messages(self, email_messages):
        """Affiche chaque message. Retourne le nombre de messages affichés."""
        if not email_messages:
            return 0

        sent = 0
        with self._lock:
            for message in email_messages:
                try:
                    self.stream.write(self._format(message))
                    self.stream.flush()
                except Exception:
                    if not self.fail_silently:
                        raise
                else:
                    sent += 1
        return sent

    @staticmethod
    def _format(message):
        lines = [
            "",
            _LINE,
            "  EMAIL",
            f"  De     : {message.from_email}",
            f"  À      : {', '.join(message.to)}",
        ]
        if message.cc:
            lines.append(f"  Cc     : {', '.join(message.cc)}")
        if message.bcc:
            lines.append(f"  Cci    : {', '.join(message.bcc)}")
        lines += [f"  Sujet  : {message.subject}", _LINE, message.body]

        # On garde uniquement l'avertissement pour les pièces jointes si nécessaire
        if message.attachments:
            lines.append(f"[{len(message.attachments)} pièce(s) jointe(s) (non affichée(s))]")

        lines += [_LINE, ""]
        return "\n".join(lines) + "\n"
