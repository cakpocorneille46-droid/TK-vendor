from .brevo import BrevoSMSProvider
from .console import ConsoleSMSProvider

# Nouveau provider (ex. twilio) = un fichier + une ligne ici.
REGISTRY = {
    "console": ConsoleSMSProvider,
    "brevo": BrevoSMSProvider,
}
