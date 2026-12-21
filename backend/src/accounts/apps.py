from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "accounts"

    def ready(self):
        # Enregistre les signaux (création du profil, nettoyage des photos)
        from . import signals  # noqa: F401

        # Les jetons JWT n'ont rien à faire dans l'admin : seules les actions
        # de l'application (déconnexion, révocation) doivent les gérer.
        from django.contrib import admin
        from rest_framework_simplejwt.token_blacklist.models import (
            BlacklistedToken,
            OutstandingToken,
        )

        for model in (BlacklistedToken, OutstandingToken):
            if admin.site.is_registered(model):
                admin.site.unregister(model)
