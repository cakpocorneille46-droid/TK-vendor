from .cloud_api import WhatsAppCloudAPIProvider
from .console import ConsoleWhatsAppProvider

# Nouveau provider = un fichier + une ligne ici.
REGISTRY = {
    "console": ConsoleWhatsAppProvider,
    "cloud_api": WhatsAppCloudAPIProvider,
}
