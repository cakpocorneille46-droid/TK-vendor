import os
import secrets
import uuid

from django.conf import settings
from django.contrib.auth.models import (
    AbstractBaseUser,
    BaseUserManager,
    PermissionsMixin,
)
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone

from core.constants import PUBLIC_ID_ALPHABET, PUBLIC_ID_LENGTH

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def generate_public_id():
    """
    Génère un identifiant public lisible, au format XXXXXXXX.
    """
    while True:
        public_id = "".join(
            secrets.choice(PUBLIC_ID_ALPHABET) for _ in range(PUBLIC_ID_LENGTH)
        )
        if not UserProfile.objects.filter(profile_id=public_id).exists():
            return public_id


def profile_photo_path(instance, filename):
    """
    Chemin de stockage d'une photo de profil.
    """
    extension = os.path.splitext(filename)[1].lower()
    if extension not in IMAGE_EXTENSIONS:
        extension = ".jpg"
    return f"images/profile/{uuid.uuid4().hex}{extension}"


class UserManager(BaseUserManager):
    def get_by_natural_key(self, username):
        #  Les emails sont toujours stockés en minuscules : on met la saisie en minuscules aussi,
        # pour que « Bob@x.com » puisse se connecter à « bob@x.com ».
        return self.get(email=username.strip().lower())

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Email must be set")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        with transaction.atomic(using=self._db):
            user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_verify", True)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True")
        return self.create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """
    L'exploitant : celui qui se connecte, possède des WiFi zones et vend.
    """

    email = models.EmailField(unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    is_verify = models.BooleanField(default=False, help_text="Email vérifié par OTP")
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [
            # Garantie au niveau de la base : deux comptes ne peuvent pas avoir
            # le même email à la casse près.
            models.UniqueConstraint(Lower("email"), name="user_email_ci_unique"),
        ]

    def __str__(self):
        return self.email


class UserProfile(models.Model):
    """La fiche d'informations de l'exploitant : pays, photo et coordonnées."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    profile_id = models.CharField(
        max_length=PUBLIC_ID_LENGTH,
        unique=True,
        editable=False,
        default=generate_public_id,
    )
    country = models.ForeignKey(
        "core.Country",
        on_delete=models.PROTECT,
        related_name="profiles",
        null=True,
        blank=True,
    )
    photo = models.ImageField(upload_to=profile_photo_path, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    first_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=20, blank=True)

    def __str__(self):
        return self.first_name or self.last_name or f"profil {self.id}"
