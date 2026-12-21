"""
Services pour la gestion de l'authentification et de la vérification email.
"""
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.template.loader import render_to_string

from utils.messages.otp import send_otp, verify_otp, check_resend_rate_limit

logger = logging.getLogger(__name__)

User = get_user_model()


class TooManyRequests(Exception):
    """Un code vient d'être envoyé à cette adresse : il faut patienter."""


def _platform_name():
    return getattr(settings, "PLATFORM_NAME", "la plateforme")


def _ttl_minutes():
    return settings.OTP_TTL // 60


# ─── Sessions ─────────────────────────────────────────────────────────────

def revoke_all_sessions(user):
    """
    Blackliste tous les refresh tokens actifs de l'utilisateur.

    À appeler après tout changement sensible (mot de passe, email,
    vérification), DANS la même transaction que ce changement : si la
    révocation échoue, le changement est annulé avec elle, au lieu de laisser
    des sessions ouvertes sur un compte dont le mot de passe vient de changer.
    L'appelant doit ensuite émettre de nouveaux tokens s'il veut garder la
    session courante ouverte.

    Seuls les refresh tokens sont révoqués : un access token déjà émis reste
    valable jusqu'à son expiration (15 minutes, voir SIMPLE_JWT).
    """
    from rest_framework_simplejwt.token_blacklist.models import (
        BlacklistedToken,
        OutstandingToken,
    )

    tokens = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True)
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=t) for t in tokens],
        ignore_conflicts=True,
    )


# ─── Vérification email (inscription) ────────────────────────────────────

def _verification_email_builder(code):
    ttl_minutes = _ttl_minutes()
    platform = _platform_name()
    subject = f"Code de vérification - {platform}"
    message = f"""
Bonjour,

Merci de vous être inscrit sur {platform} !

Votre code de vérification est : {code}

Ce code est valide pendant {ttl_minutes} minutes.

Si vous n'avez pas créé de compte, ignorez cet email.

Cordialement,
L'équipe {platform}
    """.strip()
    html_message = render_to_string('emails/auth/verification_code.html', {
        'code': code, 'ttl_minutes': ttl_minutes, 'subject': subject,
        'platform': platform,
    })
    return {'subject': subject, 'message': message, 'html_message': html_message}


def send_verification_code(user):
    """Génère et envoie un code de vérification par email. Retourne le code (ou None si échec)."""
    return send_otp(
        'email', user.email,
        message_builder=_verification_email_builder,
        context='email_verification',
    )


def verify_code(user, code):
    """Vérifie le code saisi. Révoque les sessions existantes et marque l'utilisateur comme vérifié."""
    ok, err = verify_otp('email', user.email, code)
    if ok:
        with transaction.atomic():
            revoke_all_sessions(user)
            user.is_verify = True
            user.save(update_fields=['is_verify'])
    return ok, err


def resend_verification_code(user):
    """Renvoie un code de vérification. Limite : 1 code toutes les 60 secondes."""
    if not check_resend_rate_limit('email', user.email):
        return False, "Veuillez attendre 60 secondes avant de demander un nouveau code."

    if not send_verification_code(user):
        return False, "Erreur lors de l'envoi du code."

    return True, "Nouveau code envoyé avec succès."


# ─── Changement d'email ───────────────────────────────────────────────────
#
# `send_otp` ne connaît qu'un code, pas de payload composite. Le lien entre
# "l'utilisateur X a demandé ce changement" et "vers quel new_email" reste
# une donnée métier propre à cette app : on la stocke nous-mêmes, à côté,
# sous une clé distincte de celle gérée par otp.py.

def _change_email_builder(code):
    ttl_minutes = _ttl_minutes()
    platform = _platform_name()
    subject = f"Confirmation de changement d'email - {platform}"
    message = f"""
Bonjour,

Vous avez demandé à changer votre adresse email sur {platform}.

Votre code de confirmation est : {code}

Ce code est valide pendant {ttl_minutes} minutes.

Si vous n'êtes pas à l'origine de cette demande, vous pouvez ignorer cet email.

Cordialement,
L'équipe {platform}
    """.strip()
    html_message = render_to_string('emails/auth/change_email_code.html', {
        'code': code, 'ttl_minutes': ttl_minutes, 'subject': subject,
        'platform': platform,
    })
    return {'subject': subject, 'message': message, 'html_message': html_message}


def send_change_email_code(user, new_email):
    """
    Génère et envoie un code vers la NOUVELLE adresse email.
    Retourne le code (ou None si l'envoi a échoué : l'appelant doit le vérifier).
    Lève TooManyRequests si un code vient déjà d'être envoyé à cette adresse :
    sans ce délai, un exploitant connecté pourrait inonder la boîte d'un tiers.
    """
    new_email = new_email.lower().strip()
    if not check_resend_rate_limit('email', new_email):
        raise TooManyRequests()
    code = send_otp(
        'email', new_email,
        message_builder=_change_email_builder,
        context='change_email',
    )
    if code:
        cache.set(f'change_email_pending_{user.id}', new_email, timeout=settings.OTP_TTL)
    return code


def confirm_email_change(user, code):
    """Valide le code OTP et applique le changement d'email."""
    new_email = cache.get(f'change_email_pending_{user.id}')
    if not new_email:
        return False, "Aucune demande de changement d'email en cours. Relancez la demande."

    ok, err = verify_otp('email', new_email, code)
    if not ok:
        return False, err

    # L'adresse a pu être prise par quelqu'un d'autre entre-temps.
    if User.objects.filter(email__iexact=new_email).exclude(pk=user.pk).exists():
        cache.delete(f'change_email_pending_{user.id}')
        return False, "Cet email est déjà utilisé."

    try:
        with transaction.atomic():
            user.email = new_email
            user.save(update_fields=['email'])
            revoke_all_sessions(user)
    except IntegrityError:
        # Deux demandes simultanées vers la même adresse : la contrainte de la
        # base a départagé, la seconde échoue proprement.
        cache.delete(f'change_email_pending_{user.id}')
        return False, "Cet email est déjà utilisé."
    cache.delete(f'change_email_pending_{user.id}')
    return True, new_email


# ─── Réinitialisation de mot de passe ──────────────────────────────────────

def _password_reset_builder(code):
    ttl_minutes = _ttl_minutes()
    platform = _platform_name()
    subject = f"Réinitialisation de mot de passe - {platform}"
    message = f"""
Bonjour,

Vous avez demandé la réinitialisation de votre mot de passe.

Votre code de vérification est : {code}

Ce code est valide pendant {ttl_minutes} minutes.

Si vous n'avez pas demandé cette réinitialisation, ignorez cet email.

Cordialement,
L'équipe {platform}
    """.strip()
    html_message = render_to_string('emails/auth/password_reset_code.html', {
        'code': code, 'ttl_minutes': ttl_minutes, 'subject': subject,
        'platform': platform,
    })
    return {'subject': subject, 'message': message, 'html_message': html_message}


def send_password_reset_code(email):
    """
    Génère et envoie un code de réinitialisation par email.

    Returns:
        tuple: (success: bool, user_or_message: User|str)
    """
    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user is None:
        return False, "Aucun compte associé à cet email."

    # Anti-spam : sans délai, n'importe qui pourrait inonder la boîte d'un
    # tiers (et invalider sans cesse ses codes en cours).
    if not check_resend_rate_limit('email', user.email):
        return False, "Un code vient déjà d'être envoyé."

    code = send_otp(
        'email', user.email,
        message_builder=_password_reset_builder,
        context='password_reset',
    )
    if not code:
        return False, "Erreur lors de l'envoi du code."

    return True, user


def reset_password_with_code(email, code, new_password):
    """
    Réinitialise le mot de passe après vérification du code.
    Le code prouve la possession de l'email : le compte est donc marqué
    comme vérifié, et toutes les sessions existantes sont révoquées.

    Returns:
        tuple: (success: bool, error_message: str)
    """
    user = User.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if user is None:
        return False, "Code invalide ou expiré."

    ok, err = verify_otp('email', user.email, code)
    if not ok:
        return False, err

    with transaction.atomic():
        user.set_password(new_password)
        user.is_verify = True
        user.save(update_fields=['password', 'is_verify'])
        revoke_all_sessions(user)
    return True, ""


def change_password(user, old_password, new_password):
    """
    Change le mot de passe d'un utilisateur authentifié et révoque ses sessions.
    L'appelant doit émettre de nouveaux tokens pour la session courante.
    """
    if not user.check_password(old_password):
        return False, "Ancien mot de passe incorrect."

    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=['password'])
        revoke_all_sessions(user)
    return True, ""


# ─── Complétion du profil ─────────────────────────────────────────────────
#
# Le profil est obligatoire : tant qu'il est incomplet, l'exploitant ne peut
# accéder qu'à l'écran de profil (voir permissions.IsProfileComplete).
# La photo reste facultative.

REQUIRED_PROFILE_FIELDS = ("nom", "prenom", "telephone", "country")


def get_user_country(user):
    """
    Point d'accès unique au pays d'un exploitant (None pour un administrateur
    ou tant que l'exploitant n'a pas choisi son pays).

    Tout le code qui dépend du pays (commission, devise, opérateurs, retrait
    minimum...) doit passer par cette fonction, jamais lire user.profile.country
    directement : si le stockage du pays change un jour, un seul endroit est
    à modifier.
    """
    return user.profile.country


def country_is_locked(user):
    """
    Dit si le pays de l'exploitant n'est plus modifiable par lui-même.

    Le pays détermine la devise, la commission et les retraits : le changer
    après des ventes rendrait le solde incohérent. Règle cible : modifiable
    tant que l'exploitant n'a aucune commande, ensuite seul un administrateur
    peut le changer (depuis l'admin, qui n'est pas soumis à cette règle).

    Les commandes n'existent pas encore : rien ne verrouille pour l'instant.
    En phase 4, remplacer le retour par une vérification de l'existence d'une
    commande pour cet exploitant. Les appelants n'ont pas à changer.
    """
    return False


def check_profile_completion(user):
    """
    Retourne l'état de complétion du profil, calculé à la volée
    (rien n'est stocké : une seule source de vérité, les champs eux-mêmes).
    """
    profile = user.profile
    # attname : « country_id » pour une clé étrangère, le nom du champ sinon.
    # Évite de charger l'objet Country juste pour savoir s'il est renseigné.
    missing = [
        f
        for f in REQUIRED_PROFILE_FIELDS
        if not getattr(profile, profile._meta.get_field(f).attname)
    ]
    done = len(REQUIRED_PROFILE_FIELDS) - len(missing)
    return {
        'is_complete': not missing,
        'missing_fields': missing,
        'completion_percentage': int(done / len(REQUIRED_PROFILE_FIELDS) * 100),
    }
