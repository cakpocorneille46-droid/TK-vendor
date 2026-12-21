import logging

from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMultiAlternatives, get_connection

from .base import EmailProvider

logger = logging.getLogger(__name__)


class DjangoBackendEmailProvider(EmailProvider):
    """
    Provider email générique : il s'appuie sur un backend Django, donc sur
    Anymail pour tous les fournisseurs qu'il supporte (Brevo, Resend, Mailgun,
    SendGrid...), ainsi que sur les backends SMTP et console de Django.

    Le fournisseur est entièrement décrit par son bloc de réglages :

        "brevo": {
            "EMAIL_BACKEND": "anymail.backends.brevo.EmailBackend",
            "API_KEY": "...",
        }

    - EMAIL_BACKEND désigne le backend à utiliser (obligatoire) ;
    - les autres clés deviennent les arguments de `get_connection`, en
      minuscules (API_KEY -> api_key, HOST -> host, PORT -> port...).
      Exception : USER devient `username`, le nom attendu par le backend SMTP ;
    - les valeurs vides sont ignorées, pour laisser le backend signaler
      lui-même ce qui manque (par exemple une clé API absente).

    Ajouter un fournisseur supporté par Anymail = un bloc dans les réglages,
    sans toucher à ce fichier.
    """

    # Clés du canal qui ne sont pas des arguments de connexion.
    NON_CONNECTION_KEYS = {"EMAIL_BACKEND", "DEFAULT_FROM_EMAIL", "EMAIL_CHECK_DELIVERABILITY"}
    # Clés dont le nom de réglage diffère de l'argument du backend.
    KWARG_ALIASES = {"USER": "username"}

    def _connection_kwargs(self):
        kwargs = {}
        for key, value in self.config.items():
            if key in self.NON_CONNECTION_KEYS or value in ("", None):
                continue
            kwargs[self.KWARG_ALIASES.get(key, key.lower())] = value
        return kwargs

    def send(self, subject, message, recipient_list, from_email=None, html_message=None):
        backend = self.config.get("EMAIL_BACKEND")
        if not backend:
            raise ImproperlyConfigured("Provider email : EMAIL_BACKEND manquant dans sa configuration.")

        # fail_silently=False : les erreurs remontent, c'est le routage qui décide du secours.
        connection = get_connection(backend, fail_silently=False, **self._connection_kwargs())
        email = EmailMultiAlternatives(
            subject, message, self.resolve_from(from_email), recipient_list, connection=connection
        )
        if html_message:
            email.attach_alternative(html_message, "text/html")

        sent = email.send()
        if sent:
            logger.info(f"[Email] Accepté par {backend} pour {recipient_list} (Sujet: {subject})")
            return True
        logger.warning(f"[Email] Aucun email envoyé par {backend} à {recipient_list} (Sujet: {subject})")
        return False
