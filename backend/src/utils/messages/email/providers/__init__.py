from .django_backend import DjangoBackendEmailProvider

# Un fournisseur supporté par Anymail (brevo, resend, mailgun...) ou par un
# backend Django (smtp, console) n'a pas besoin de fichier : le nom choisi
# désigne un bloc de settings.MESSAGING["email"]["PROVIDERS"], géré par ce
# provider générique.
GENERIC_PROVIDER = DjangoBackendEmailProvider

# Fournisseur NON supporté par Anymail = un fichier dans ce dossier + une ligne ici :
#     REGISTRY = {"monfournisseur": MonFournisseurEmailProvider}
# Une entrée du REGISTRY est prioritaire sur le provider générique.
REGISTRY = {}
