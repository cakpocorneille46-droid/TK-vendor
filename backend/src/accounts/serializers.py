import re

from django.apps import apps
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from rest_framework import serializers

from .models import UserProfile
from .services import country_is_locked
from .validators import PASSWORD_MAX_LENGTH, validate_password_strength

User = get_user_model()

PHONE_PATTERN = re.compile(r"^\+?[0-9]{8,15}$")


def validate_phone_number(value):
    """Accepte un numéro avec ou sans indicatif, espaces et tirets tolérés."""
    cleaned = re.sub(r"[\s\-.]", "", value or "")
    if cleaned and not PHONE_PATTERN.match(cleaned):
        raise serializers.ValidationError(
            "Numéro de téléphone invalide (8 à 15 chiffres, indicatif facultatif)."
        )
    return cleaned


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "email", "is_verify", "is_superuser")
        read_only_fields = fields


class RegisterSerializer(serializers.Serializer):
    """
    Serializer pour l'inscription d'un exploitant (email et mot de passe).
    """

    email = serializers.EmailField()
    password = serializers.CharField(
        write_only=True, min_length=8, max_length=PASSWORD_MAX_LENGTH
    )

    def validate_email(self, value):
        """Vérifier l'unicité de l'email, sans tenir compte de la casse."""
        email = value.lower().strip()

        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Cet email est déjà utilisé.")

        return email

    def validate_password(self, value):
        """Valider la force du mot de passe."""
        return validate_password_strength(value)

    def create(self, validated_data):
        """
        Créer l'utilisateur (le signal post_save crée son profil).
        """
        try:
            with transaction.atomic():
                return User.objects.create_user(
                    email=validated_data["email"],
                    password=validated_data["password"],
                )
        except IntegrityError:
            raise serializers.ValidationError(
                {"email": ["Cet email est déjà utilisé."]}
            )


class VerifyCodeSerializer(serializers.Serializer):
    """Serializer pour la vérification du code à 6 chiffres."""

    email = serializers.EmailField()
    code = serializers.CharField(min_length=6, max_length=6)

    def validate_code(self, value):
        """Vérifier que le code ne contient que des chiffres."""
        if not value.isdigit():
            raise serializers.ValidationError(
                "Le code doit contenir uniquement des chiffres."
            )

        return value


class ResendCodeSerializer(serializers.Serializer):
    """Serializer pour renvoyer le code de vérification."""

    email = serializers.EmailField()


class LoginSerializer(serializers.Serializer):
    """Serializer pour la connexion."""

    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, max_length=PASSWORD_MAX_LENGTH)

    def validate(self, attrs):
        """
        Valider les identifiants.
        """
        user = authenticate(
            request=self.context.get("request"),
            username=attrs["email"],
            password=attrs["password"],
        )
        if user is None:
            raise serializers.ValidationError("Email ou mot de passe incorrect.")

        attrs["user"] = user
        return attrs


class ForgotPasswordSerializer(serializers.Serializer):
    """Serializer pour demander un code de réinitialisation."""

    email = serializers.EmailField()


class ResetPasswordSerializer(serializers.Serializer):
    """Serializer pour réinitialiser le mot de passe."""

    email = serializers.EmailField()
    code = serializers.CharField(min_length=6, max_length=6)
    new_password = serializers.CharField(
        write_only=True, min_length=8, max_length=PASSWORD_MAX_LENGTH
    )

    def validate_code(self, value):
        if not value.isdigit():
            raise serializers.ValidationError(
                "Le code doit contenir uniquement des chiffres."
            )
        return value

    def validate_new_password(self, value):
        return validate_password_strength(value)


class ChangePasswordSerializer(serializers.Serializer):
    """Serializer pour changer le mot de passe."""

    old_password = serializers.CharField(write_only=True, max_length=PASSWORD_MAX_LENGTH)
    new_password = serializers.CharField(
        write_only=True, min_length=8, max_length=PASSWORD_MAX_LENGTH
    )

    def validate_new_password(self, value):
        return validate_password_strength(value)

    def validate(self, attrs):
        if attrs["old_password"] == attrs["new_password"]:
            raise serializers.ValidationError(
                {"new_password": ["Le nouveau mot de passe doit être différent de l'ancien."]}
            )
        return attrs


class UserProfileSerializer(serializers.ModelSerializer):
    """Serializer pour le profil de l'exploitant."""

    user = UserSerializer(read_only=True)
    photo_url = serializers.SerializerMethodField(read_only=True)
    telephone = serializers.CharField(required=False, allow_blank=True, max_length=20)

    class Meta:
        model = UserProfile
        fields = (
            "user",
            "profile_id",
            "country",
            "photo",
            "photo_url",
            "nom",
            "prenom",
            "telephone",
        )
        read_only_fields = ("user", "profile_id")
        extra_kwargs = {
            "photo": {"required": False, "allow_null": True, "write_only": True},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Seuls les pays actifs sont acceptés. On y ajoute le pays que
        # l'exploitant a déjà : s'il a été désactivé depuis, renvoyer le même
        # pays ne doit pas devenir une erreur.
        Country = apps.get_model("core", "Country")
        allowed = Q(is_active=True)
        if self.instance is not None and getattr(self.instance, "country_id", None):
            allowed |= Q(pk=self.instance.country_id)
        field = self.fields["country"]
        field.queryset = Country.objects.filter(allowed)
        field.error_messages["does_not_exist"] = "Ce pays n'est pas disponible."

    def get_photo_url(self, obj):
        """Retourner l'URL de la photo, ou None s'il n'y en a pas."""
        if obj.photo:
            return obj.photo.url
        return None

    def validate_telephone(self, value):
        return validate_phone_number(value)

    def validate_country(self, value):
        """
        Le pays ne peut pas être retiré, et ne peut plus être changé par
        l'exploitant une fois verrouillé .
        """
        if value is None:
            raise serializers.ValidationError("Le pays est obligatoire.")

        profile = self.instance
        if (
            profile is not None
            and profile.country_id is not None
            and profile.country_id != value.pk
            and country_is_locked(profile.user)
        ):
            raise serializers.ValidationError(
                "Votre pays ne peut plus être modifié. Contactez le support."
            )
        return value

    def validate_photo(self, value):
        """Valider la photo uploadée."""
        if value:
            # Taille maximale : 5MB
            if value.size > 5 * 1024 * 1024:
                raise serializers.ValidationError(
                    "La photo ne doit pas dépasser 5MB."
                )

            # Formats autorisés
            allowed_types = ["image/jpeg", "image/png", "image/jpg", "image/webp"]
            if value.content_type not in allowed_types:
                raise serializers.ValidationError(
                    "Format non supporté. Utilisez JPEG, PNG ou WebP."
                )

        return value


class ChangeEmailSerializer(serializers.Serializer):
    """Serializer pour initier un changement d'email."""

    new_email = serializers.EmailField()
    password = serializers.CharField(write_only=True, max_length=PASSWORD_MAX_LENGTH)

    def validate_new_email(self, value):
        email = value.lower().strip()
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("Cet email est déjà utilisé.")
        return email

    def validate_password(self, value):
        """Le changement d'email exige le mot de passe actuel."""
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Mot de passe incorrect.")
        return value


class ConfirmEmailSerializer(serializers.Serializer):
    """Serializer pour confirmer un changement d'email avec le code reçu."""

    code = serializers.CharField(min_length=6, max_length=6)

    def validate_code(self, value):
        if not value.isdigit():
            raise serializers.ValidationError(
                "Le code doit contenir uniquement des chiffres."
            )
        return value


class LogoutSerializer(serializers.Serializer):
    """Serializer pour la déconnexion : le refresh token à révoquer."""

    refresh = serializers.CharField()
