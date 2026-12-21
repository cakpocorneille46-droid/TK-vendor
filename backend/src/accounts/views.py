import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from .serializers import (
    ChangeEmailSerializer,
    ChangePasswordSerializer,
    ConfirmEmailSerializer,
    ForgotPasswordSerializer,
    LoginSerializer,
    LogoutSerializer,
    RegisterSerializer,
    ResendCodeSerializer,
    ResetPasswordSerializer,
    UserProfileSerializer,
    VerifyCodeSerializer,
)
from .services import (
    TooManyRequests,
    change_password,
    check_profile_completion,
    confirm_email_change,
    resend_verification_code,
    reset_password_with_code,
    send_change_email_code,
    send_password_reset_code,
    send_verification_code,
    verify_code,
)

User = get_user_model()
logger = logging.getLogger(__name__)

REDIRECT_PROFILE = "/profile/setup"
REDIRECT_DASHBOARD = "/dashboard"


def get_tokens_for_user(user):
    """Génère les tokens JWT pour un utilisateur."""
    refresh = RefreshToken.for_user(user)
    return {
        "refresh": str(refresh),
        "access": str(refresh.access_token),
    }


def _user_data(user):
    return {
        "id": user.id,
        "email": user.email,
        "is_verify": user.is_verify,
        "is_superuser": user.is_superuser,
        "country": user.profile.country_id,
    }


def _redirect_for(user, profile_status):
    """Un profil incomplet mène toujours à l'écran de profil, jamais au tableau de bord."""
    if user.is_staff or profile_status["is_complete"]:
        return REDIRECT_DASHBOARD
    return REDIRECT_PROFILE


def _auth_response(user, status_code=status.HTTP_200_OK):
    """Réponse standard après authentification : tokens, utilisateur, état du profil, redirection."""
    update_last_login(None, user)
    tokens = get_tokens_for_user(user)
    profile_status = check_profile_completion(user)
    return Response(
        {
            "ok": True,
            "access": tokens["access"],
            "refresh": tokens["refresh"],
            "user": _user_data(user),
            "profile_status": profile_status,
            "redirect": _redirect_for(user, profile_status),
        },
        status=status_code,
    )


class AuthViewSet(viewsets.ViewSet):
    """ViewSet pour l'authentification (register, login, verify, logout...)."""

    permission_classes = [AllowAny]

    # Actions sensibles soumises à un throttle plus strict (5/min) : celles qui
    # envoient un code, vérifient un code, ou vérifient l'ancien mot de passe
    # (un jeton volé ne doit pas permettre de le deviner à 20 essais par minute).
    _SENSITIVE_ACTIONS = frozenset(
        [
            "verify",
            "resend_code",
            "forgot_password",
            "reset_password",
            "confirm_email",
            "change_password",
            "change_email",
        ]
    )

    def get_throttles(self):
        """Applique un throttle différencié selon la sensibilité de l'action."""
        self.throttle_scope = (
            "auth_sensitive" if self.action in self._SENSITIVE_ACTIONS else "auth"
        )
        return [ScopedRateThrottle()]

    @action(detail=False, methods=["post"])
    def register(self, request):
        """
        Inscription d'un exploitant (email, mot de passe).

        Envoie un code de vérification par email. Si l'envoi échoue, le compte
        est conservé : l'exploitant peut demander un nouveau code, ou se
        connecter, ce qui en renvoie un.
        """
        serializer = RegisterSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.save()

        try:
            email_sent = bool(send_verification_code(user))
        except Exception as e:
            logger.error(f"Email send failed for user {user.id}: {e}")
            email_sent = False

        message = (
            "Compte créé. Un code de vérification a été envoyé à votre email."
            if email_sent
            else "Compte créé, mais l'envoi du code a échoué. Demandez un nouveau code."
        )
        return Response(
            {
                "ok": True,
                "message": message,
                "email": user.email,
                "email_sent": email_sent,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=["post"])
    def verify(self, request):
        """
        Vérification du code à 6 chiffres.

        Si le code est valide, retourne les tokens JWT et la redirection
        (profil à compléter, ou tableau de bord).
        """
        serializer = VerifyCodeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data["email"].lower().strip()
        code = serializer.validated_data["code"]

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is None:
            return Response(
                {"error": "Code invalide ou expiré."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        success, error_message = verify_code(user, code)
        if not success:
            return Response({"error": error_message}, status=status.HTTP_400_BAD_REQUEST)

        return _auth_response(user)

    @action(detail=False, methods=["post"])
    def resend_code(self, request):
        """
        Renvoie un nouveau code de vérification (1 code par minute).
        La réponse est identique que le compte existe ou non.
        """
        serializer = ResendCodeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        email = serializer.validated_data["email"].lower().strip()
        user = User.objects.filter(
            email__iexact=email, is_active=True, is_verify=False
        ).first()

        if user is not None:
            success, message = resend_verification_code(user)
            if not success:
                return Response({"error": message}, status=status.HTTP_429_TOO_MANY_REQUESTS)

        return Response(
            {"ok": True, "message": "Si ce compte existe, un nouveau code a été envoyé."},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"])
    def login(self, request):
        """
        Connexion d'un exploitant existant.

        Bloque si l'email n'est pas vérifié (et renvoie alors un code).
        Sinon retourne les tokens et la redirection : profil incomplet
        → /profile/setup, profil complet → /dashboard.
        """
        serializer = LoginSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.validated_data["user"]

        if not user.is_verify:
            try:
                # Avec le délai d'1 minute : se reconnecter en boucle ne doit
                # pas inonder la boîte mail.
                resend_verification_code(user)
            except Exception as e:
                logger.error(f"Email send failed for user {user.id}: {e}")

            return Response(
                {
                    "ok": False,
                    "error": "Email non vérifié. Veuillez vérifier votre boîte mail.",
                    "redirect": "/verify-email",
                    "email": user.email,
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        return _auth_response(user)

    @action(detail=False, methods=["post"])
    def forgot_password(self, request):
        """
        Demande de réinitialisation de mot de passe : envoie un code par email.
        La réponse est identique que le compte existe ou non.
        """
        serializer = ForgotPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        success, result = send_password_reset_code(serializer.validated_data["email"])
        if not success:
            logger.info(f"Password reset not sent: {result}")

        return Response(
            {
                "ok": True,
                "message": "Si ce compte existe, un code de réinitialisation a été envoyé.",
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"])
    def reset_password(self, request):
        """Réinitialise le mot de passe avec le code reçu."""
        serializer = ResetPasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        success, error_message = reset_password_with_code(
            serializer.validated_data["email"],
            serializer.validated_data["code"],
            serializer.validated_data["new_password"],
        )
        if not success:
            return Response({"error": error_message}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {"ok": True, "message": "Mot de passe réinitialisé avec succès."},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def logout(self, request):
        """
        Révoque le refresh token (blacklist JWT) et déconnecte l'utilisateur.
        Le client doit fournir le refresh token dans le body.
        """
        serializer = LogoutSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        try:
            token = RefreshToken(serializer.validated_data["refresh"])
            # On ne révoque que ses propres jetons.
            if str(token.get("user_id")) != str(request.user.pk):
                raise TokenError("Jeton d'un autre utilisateur.")
            token.blacklist()
        except TokenError:
            return Response(
                {"error": "Token invalide ou déjà révoqué."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response({"ok": True, "message": "Déconnexion réussie."}, status=status.HTTP_200_OK)

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def change_password(self, request):
        """
        Change le mot de passe de l'utilisateur connecté.
        Les autres sessions sont révoquées : de nouveaux tokens sont renvoyés.
        """
        serializer = ChangePasswordSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        success, error_message = change_password(
            request.user,
            serializer.validated_data["old_password"],
            serializer.validated_data["new_password"],
        )
        if not success:
            return Response({"error": error_message}, status=status.HTTP_400_BAD_REQUEST)

        tokens = get_tokens_for_user(request.user)
        return Response(
            {
                "ok": True,
                "message": "Mot de passe modifié avec succès.",
                "access": tokens["access"],
                "refresh": tokens["refresh"],
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def change_email(self, request):
        """
        Étape 1 — Initie un changement d'email (mot de passe actuel requis).
        Envoie un code OTP à la NOUVELLE adresse email.
        """
        serializer = ChangeEmailSerializer(data=request.data, context={"request": request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        new_email = serializer.validated_data["new_email"]
        try:
            code = send_change_email_code(request.user, new_email)
        except TooManyRequests:
            return Response(
                {"error": "Un code vient d'être envoyé à cette adresse. Patientez une minute."},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        except Exception as e:
            logger.error(f"Change email send failed for user {request.user.id}: {e}")
            code = None

        if not code:
            return Response(
                {"error": "Erreur lors de l'envoi du code. Réessayez."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {"ok": True, "message": f"Un code de confirmation a été envoyé à {new_email}."},
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def confirm_email(self, request):
        """
        Étape 2 — Valide le code OTP et applique le changement d'email.
        Body attendu : { "code": "123456" }
        Les sessions sont révoquées : de nouveaux tokens sont renvoyés.
        """
        serializer = ConfirmEmailSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        success, result = confirm_email_change(
            request.user, serializer.validated_data["code"]
        )
        if not success:
            return Response({"error": result}, status=status.HTTP_400_BAD_REQUEST)

        tokens = get_tokens_for_user(request.user)
        return Response(
            {
                "ok": True,
                "message": f"Email mis à jour avec succès : {result}",
                "new_email": result,
                "access": tokens["access"],
                "refresh": tokens["refresh"],
            },
            status=status.HTTP_200_OK,
        )


class ProfileViewSet(viewsets.ViewSet):
    """
    Gestion du profil de l'exploitant.

    Volontairement limité à IsAuthenticated : c'est l'écran à travers lequel
    un profil incomplet se complète. Tout le reste de l'API exige IsProfileComplete.
    """

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    @action(detail=False, methods=["get", "put", "patch"])
    def me(self, request):
        """
        GET: récupérer le profil de l'utilisateur connecté.
        PUT/PATCH: mettre à jour le profil.
        """
        user = request.user
        profile = user.profile

        if request.method == "GET":
            serializer = UserProfileSerializer(profile, context={"request": request})
            profile_status = check_profile_completion(user)
            return Response(
                {
                    "user": _user_data(user),
                    "profile": serializer.data,
                    "profile_status": profile_status,
                    "redirect": _redirect_for(user, profile_status),
                }
            )

        serializer = UserProfileSerializer(
            profile,
            data=request.data,
            partial=request.method == "PATCH",
            context={"request": request},
        )
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer.save()

        profile_status = check_profile_completion(user)
        return Response(
            {
                "ok": True,
                "profile": serializer.data,
                "profile_status": profile_status,
                "redirect": _redirect_for(user, profile_status),
            }
        )

    @action(detail=False, methods=["get"])
    def status(self, request):
        """
        Retourne l'état de complétion du profil.
        Le frontend l'utilise pour décider s'il doit forcer l'écran de profil.
        """
        return Response(check_profile_completion(request.user))
