from rest_framework.permissions import BasePermission

from .services import check_profile_completion


class IsProfileComplete(BasePermission):
    """
    Autorise uniquement un exploitant authentifié, dont l'email est vérifié
    et le profil complet. Les administrateurs (is_staff) sont exemptés.

    C'est la permission par défaut de l'API (voir REST_FRAMEWORK dans
    config/base.py), pour que chaque nouvelle app (zones, tarifs, tickets,
    retraits...) soit protégée sans y penser :

        "DEFAULT_PERMISSION_CLASSES": [
            "rest_framework.permissions.IsAuthenticated",
            "accounts.permissions.IsProfileComplete",
        ]

    Les endpoints d'authentification et de profil la remplacent par
    IsAuthenticated, puisqu'ils doivent rester accessibles avant la
    complétion.

    Le refus porte un message et un code distincts selon la cause, pour que
    l'application cliente sache quel écran afficher : « email_not_verified »
    (saisie du code) ou « profile_incomplete » (formulaire de profil).
    DRF crée une instance par requête : changer `self.message` ici est sûr.
    """

    message = "Profil incomplet : complétez votre profil pour continuer."
    code = "profile_incomplete"

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if user.is_staff:
            return True
        if not user.is_verify:
            self.message = "Email non vérifié : saisissez le code reçu par email."
            self.code = "email_not_verified"
            return False
        return check_profile_completion(user)["is_complete"]
