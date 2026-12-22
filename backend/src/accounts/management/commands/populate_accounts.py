"""
Crée des comptes de test complets pour se connecter pendant le développement.

    python manage.py populate_accounts            # 5 comptes
    python manage.py populate_accounts --count 20 # 20 comptes

Les comptes sont test1@example.com, test2@example.com... Tous sont actifs, avec
l'email vérifié et le profil complet (nom, prénom, téléphone, pays) : ils se
connectent directement et arrivent sur le tableau de bord. Ils ont le même mot
de passe (affiché à la fin).

Le pays est le premier pays actif (à défaut, le premier pays existant). S'il
n'y en a aucun, créez-en un dans l'administration, puis relancez.

On peut relancer la commande : « --count 20 » après « --count 5 » ajoute les
comptes 6 à 20. Pour un compte qui existe déjà, seuls les champs du profil
encore vides sont remplis : rien de ce qui est renseigné n'est écrasé, et le
mot de passe n'est pas changé.

Le mot de passe étant public, la commande ne tourne qu'en développement
(DEBUG), jamais en production.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Country

TEST_PASSWORD = "Test!Passw0rd2026"
EMAIL_PATTERN = "test{n}@example.com"
DEFAULT_COUNT = 5


class Command(BaseCommand):
    help = "Crée des comptes de test complets (développement uniquement)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--count",
            type=int,
            default=DEFAULT_COUNT,
            help=f"Nombre de comptes de test (défaut : {DEFAULT_COUNT}).",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError(
                "Cette commande crée des comptes au mot de passe public : "
                "elle ne tourne qu'avec DEBUG=True (développement)."
            )

        count = options["count"]
        if count < 1:
            raise CommandError("--count doit être au moins 1.")

        country = Country.objects.active().first() or Country.objects.first()
        if country is None:
            raise CommandError(
                "Aucun pays n'existe : un profil complet en demande un. "
                "Créez un pays dans l'administration (passerelle, puis pays), "
                "puis relancez."
            )

        User = get_user_model()
        created = completed = 0

        # Tout ou rien : une erreur en cours de route ne laisse pas la moitié
        # des comptes.
        with transaction.atomic():
            for n in range(1, count + 1):
                email = EMAIL_PATTERN.format(n=n)
                user = User.objects.filter(email__iexact=email).first()
                if user is None:
                    user = User.objects.create_user(
                        email=email, password=TEST_PASSWORD, is_verify=True
                    )
                    created += 1
                    is_new = True
                else:
                    is_new = False

                if self._complete_profile(user.profile, n, country) and not is_new:
                    completed += 1

        existing = count - created
        self.stdout.write(
            self.style.SUCCESS(
                f"{created} compte(s) créé(s) ; {existing} déjà existant(s) "
                f"dont {completed} dont le profil a été complété."
            )
        )
        self.stdout.write(
            f"Connexion : {EMAIL_PATTERN.format(n=1)} … "
            f"{EMAIL_PATTERN.format(n=count)} / mot de passe : {TEST_PASSWORD}"
        )

    def _complete_profile(self, profile, n, country):
        """Remplit les champs vides du profil. Retourne True s'il a changé."""
        defaults = {
            "last_name": "Test",
            "first_name": f"Compte {n}",
            "phone": f"+229010{n:07d}",
        }
        changed = []
        for field, value in defaults.items():
            if not getattr(profile, field):
                setattr(profile, field, value)
                changed.append(field)
        if profile.country_id is None:
            profile.country = country
            changed.append("country")
        if changed:
            profile.save(update_fields=changed)
        return bool(changed)
