import logging

from django.conf import settings
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .models import UserProfile

logger = logging.getLogger(__name__)


def _delete_stored_file(name, storage):
    """
    Supprime un fichier via le storage Django (local, S3, GCS...), une fois la
    transaction validée, pour ne jamais perdre un fichier si elle est annulée.
    """
    if not name:
        return

    def _delete():
        try:
            storage.delete(name)
            logger.info("Photo de profil supprimée : %s", name)
        except Exception as e:
            logger.warning("Impossible de supprimer la photo %s : %s", name, e)

    transaction.on_commit(_delete)


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_user_profile(sender, instance, created, **kwargs):
    """
    Crée le UserProfile en même temps que l'utilisateur.

    Aucune erreur n'est avalée : si la création échoue, l'enregistrement de
    l'utilisateur est annulé avec elle (voir UserManager.create_user), et un
    exploitant n'existe jamais sans profil.

    `raw` est vrai quand Django charge une sauvegarde (loaddata) : le profil y
    figure déjà, le recréer provoquerait un conflit.
    """
    if created and not kwargs.get("raw"):
        UserProfile.objects.get_or_create(user=instance)


@receiver(pre_save, sender=UserProfile)
def delete_old_photo_on_update(sender, instance, **kwargs):
    """Supprime l'ancienne photo quand elle est remplacée ou retirée."""
    if not instance.pk:
        return

    old_name = (
        UserProfile.objects.filter(pk=instance.pk)
        .values_list("photo", flat=True)
        .first()
    )
    new_name = instance.photo.name if instance.photo else ""

    if old_name and old_name != new_name:
        _delete_stored_file(old_name, instance.photo.storage)


@receiver(post_delete, sender=UserProfile)
def delete_photo_on_profile_delete(sender, instance, **kwargs):
    """Supprime la photo quand le profil est supprimé."""
    if instance.photo and instance.photo.name:
        _delete_stored_file(instance.photo.name, instance.photo.storage)
