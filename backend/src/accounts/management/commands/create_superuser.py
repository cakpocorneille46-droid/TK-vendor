"""
Crée le superutilisateur à partir des variables d'environnement, sans question.

Pensé pour le déploiement : la commande peut être relancée à chaque démarrage
sans risque. Si le superutilisateur existe déjà, elle ne change rien.

    DJANGO_SUPERUSER_EMAIL=admin@exemple.com \
    DJANGO_SUPERUSER_PASSWORD=... \
    python manage.py create_superuser

Elle refuse de créer un compte si l'email ou le mot de passe manque : sans cela,
une variable oubliée dans le déploiement produirait un administrateur sans mot
de passe réel.
"""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError

from accounts.validators import validate_password_strength


class Command(BaseCommand):
    help = "Crée un superutilisateur non interactif à partir des variables d'environnement"

    def handle(self, *args, **options):
        User = get_user_model()
        email = os.getenv("DJANGO_SUPERUSER_EMAIL", "").strip().lower()
        password = os.getenv("DJANGO_SUPERUSER_PASSWORD", "")

        if not email or not password:
            raise CommandError(
                "DJANGO_SUPERUSER_EMAIL et DJANGO_SUPERUSER_PASSWORD doivent être définies."
            )
        try:
            validate_email(email)
        except ValidationError:
            raise CommandError(f"DJANGO_SUPERUSER_EMAIL n'est pas un email valide : {email}")

        if self._already_there(User, email):
            return

        # Mêmes règles que pour un exploitant, plus la liste des mots de passe
        # trop courants : c'est le compte le plus puissant de la plateforme.
        try:
            validate_password_strength(password)
            validate_password(password)
        except ValidationError as e:
            raise CommandError("Mot de passe refusé : " + " ".join(e.messages))

        try:
            User.objects.create_superuser(email=email, password=password)
        except IntegrityError:
            # Deux démarrages simultanés : l'autre a créé le compte entre-temps.
            if self._already_there(User, email):
                return
            raise
        self.stdout.write(self.style.SUCCESS(f"Superutilisateur '{email}' créé."))

    def _already_there(self, User, email):
        """
        Vrai si le superutilisateur existe déjà (rien à faire). Si l'email
        appartient à un compte ordinaire, on s'arrête avec une erreur plutôt
        que de lui donner des droits d'administration en silence.
        """
        existing = User.objects.filter(email__iexact=email).first()
        if existing is None:
            return False
        if not existing.is_superuser:
            raise CommandError(
                f"Un compte '{email}' existe déjà mais n'est pas superutilisateur. "
                "Rien n'a été modifié."
            )
        self.stdout.write(self.style.WARNING(f"Le superutilisateur '{email}' existe déjà."))
        return True
