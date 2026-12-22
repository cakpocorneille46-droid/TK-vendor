"""
Les retraits des exploitants.

    demandé ──> en cours d'envoi ──> versé
       │               └───────────> échoué   (l'argent revient au solde)
       └───────────────────────────> échoué   (refusé par un administrateur)

Règle la plus importante : un retrait n'est JAMAIS envoyé deux fois. Il passe
« en cours » en base avant l'appel au prestataire ; si la réponse se perd, on
interroge le prestataire ou un administrateur tranche, mais on ne renvoie pas.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from accounts.models import UserProfile
from accounts.services import get_user_country
from core.models import Country
from core.phones import normalize_phone
from payments.exceptions import PaymentsError, PayoutNotSupported, ProviderRejected
from payments.providers import get_provider
from sales.models import Ledger, Notification

from .models import Payout, PayoutDestination, PayoutEvent

logger = logging.getLogger(__name__)

Status = Payout.Status
STUCK_AFTER = timedelta(hours=24)


class PayoutError(Exception):
    """Le retrait est refusé. Le message est destiné à l'exploitant."""


class DuplicateRequest(PayoutError):
    pass


# ─── Solde ────────────────────────────────────────────────────────────────

def _sum(queryset, field):
    return queryset.order_by().aggregate(total=Sum(field))["total"] or 0


def balance(user, currency):
    """
    Solde d'un exploitant, recalculé à chaque fois depuis le cahier de compte :
    sa part de toutes les ventes, moins ses retraits versés ou en cours.
    """
    earned = _sum(
        Ledger.objects.filter(owner_profile=user.profile.profile_id, currency=currency),
        "owner_share",
    )
    payouts = Payout.objects.filter(owner=user, currency=currency)
    pending = _sum(payouts.filter(status__in=Payout.OPEN_STATUSES), "amount")
    paid = _sum(payouts.filter(status=Status.PAID), "amount")
    return {
        "earned": earned,
        "pending": pending,
        "paid": paid,
        "available": earned - pending - paid,
    }


# ─── Compte de retrait ────────────────────────────────────────────────────

def set_destination(user, *, network, phone):
    country = get_user_country(user)
    if country is None:
        raise PayoutError("Complétez d'abord votre profil.")
    network = (network or "").strip().upper()
    if network not in country.networks:
        raise PayoutError("Ce réseau Mobile Money n'est pas disponible dans votre pays.")
    try:
        phone = normalize_phone(phone, country.code)
    except ValueError as exc:
        raise PayoutError(str(exc)) from None
    destination, _ = PayoutDestination.objects.update_or_create(
        owner=user, defaults={"network": network, "phone": phone}
    )
    return destination


# ─── Demande ──────────────────────────────────────────────────────────────

def request_payout(user, *, amount, idempotency_key):
    """
    Enregistre une demande de retrait. Renvoie (retrait, créé ou non).

    La fiche de l'exploitant est verrouillée pendant le contrôle du solde : deux
    demandes simultanées passent l'une après l'autre, jamais ensemble.
    """
    country = get_user_country(user)
    if country is None:
        raise PayoutError("Complétez d'abord votre profil.")

    with transaction.atomic():
        UserProfile.objects.select_for_update().get(user=user)

        existing = Payout.objects.filter(owner=user, idempotency_key=idempotency_key).first()
        if existing is not None:
            if existing.amount != amount:
                raise DuplicateRequest("Cette demande a déjà été envoyée avec un autre montant.")
            return existing, False

        destination = PayoutDestination.objects.filter(owner=user).first()
        if destination is None:
            raise PayoutError("Indiquez d'abord le numéro Mobile Money qui recevra l'argent.")
        if Payout.objects.filter(owner=user, status__in=Payout.OPEN_STATUSES).exists():
            raise PayoutError("Un retrait est déjà en cours. Attendez qu'il soit terminé.")
        if amount < country.minimum_payout:
            raise PayoutError(
                f"Le retrait minimum est de {country.minimum_payout} {country.currency}."
            )
        if amount > balance(user, country.currency)["available"]:
            raise PayoutError("Ce montant dépasse votre solde disponible.")

        payout = Payout.objects.create(
            owner=user,
            idempotency_key=idempotency_key,
            amount=amount,
            currency=country.currency,
            country_code=country.code,
            network=destination.network,
            phone=destination.phone,
        )
        _log(payout, source=user.email)
        if settings.PAYOUTS_AUTO_SEND:
            transaction.on_commit(lambda: send_payout(payout.pk))
    return payout, True


# ─── Envoi ────────────────────────────────────────────────────────────────

def _provider_for(payout):
    """Le premier prestataire actif du pays qui sert ce réseau et sait verser."""
    country = Country.objects.filter(code=payout.country_code).first()
    for gateway in country.gateways_for(payout.network) if country else []:
        try:
            provider = get_provider(gateway.provider)
        except PaymentsError:
            logger.warning("Prestataire %s mal configuré.", gateway.provider)
            continue
        if provider.supports_payouts:
            return provider
    return None


def send_payout(payout_id, *, source="automatique"):
    """
    Envoie un retrait demandé. Renvoie le retrait à jour.

    Sans prestataire capable de verser, le retrait reste « demandé » : un
    administrateur fait le transfert à la main puis le marque « versé ».
    """
    payout = Payout.objects.get(pk=payout_id)
    provider = _provider_for(payout)
    if provider is None:
        logger.warning("Retrait %s : aucun prestataire ne sait verser, à traiter à la main.", payout.public_ref)
        return payout

    # Réservation atomique : un seul appelant peut faire passer « demandé » à « en cours ».
    with transaction.atomic():
        claimed = Payout.objects.filter(pk=payout_id, status=Status.REQUESTED).update(
            status=Status.PROCESSING, provider=provider.name, sent_at=timezone.now()
        )
        payout.refresh_from_db()
        if not claimed:
            return payout
        _log(payout, source=source, note=f"Envoi par {provider.name}")

    profile = payout.owner.profile
    try:
        result = provider.send_payout(
            amount=payout.amount,
            currency=payout.currency,
            destination={
                "phone": payout.phone,
                "network": payout.network,
                "country": payout.country_code,
                "first_name": profile.first_name,
                "last_name": profile.last_name,
                "email": payout.owner.email,
            },
            reference=payout.public_ref,
            idempotency_key=f"payout-{payout.public_ref}",
        )
    except (ProviderRejected, PayoutNotSupported) as exc:
        # Refus certain : aucun argent n'est parti.
        logger.warning("Retrait %s refusé : %s", payout.public_ref, exc)
        return finish_payout(payout.pk, paid=False, source=provider.name, note=str(exc))
    except Exception as exc:  # noqa: BLE001 - toute autre issue est ambiguë
        logger.exception("Envoi incertain du retrait %s", payout.public_ref)
        _remember_provider_id(payout, getattr(exc, "provider_payout_id", ""))
        _log(payout, source=provider.name, note=f"Résultat incertain, à vérifier : {exc!r}")
        payout.refresh_from_db()
        return payout

    _remember_provider_id(payout, result.provider_payout_id)
    return _apply_result(payout, result.status, provider.name)


def _remember_provider_id(payout, provider_payout_id):
    if provider_payout_id:
        Payout.objects.filter(pk=payout.pk).update(provider_payout_id=str(provider_payout_id))


def _apply_result(payout, status, source):
    if status == "SUCCESS":
        return finish_payout(payout.pk, paid=True, source=source)
    if status == "FAILED":
        return finish_payout(payout.pk, paid=False, source=source, note="Refusé par le prestataire")
    payout.refresh_from_db()
    return payout


def finish_payout(payout_id, *, paid, source, note=""):
    """Termine un retrait ouvert. Sans effet s'il est déjà terminé."""
    with transaction.atomic():
        payout = Payout.objects.select_for_update().get(pk=payout_id)
        if payout.status not in Payout.OPEN_STATUSES:
            return payout
        payout.status = Status.PAID if paid else Status.FAILED
        payout.finished_at = timezone.now()
        payout.failure_reason = "" if paid else (note or "Refusé")[:255]
        payout.save(update_fields=["status", "finished_at", "failure_reason"])
        _log(payout, source=source, note=note)
        amount = f"{payout.amount} {payout.currency}"
        Notification.objects.create(
            owner=payout.owner,
            type=Notification.Type.PAYOUT_PAID if paid else Notification.Type.PAYOUT_FAILED,
            message=(
                f"Votre retrait de {amount} a été versé sur votre compte {payout.network}. "
                f"Référence : {payout.public_ref}."
                if paid else
                f"Votre retrait de {amount} n'a pas abouti : la somme est revenue dans votre "
                f"solde. Vérifiez votre numéro de retrait. Référence : {payout.public_ref}."
            ),
        )
    return payout


def _log(payout, *, source, note=""):
    PayoutEvent.objects.create(
        payout=payout, status=payout.status, source=source[:150], note=note
    )


# ─── Suivi ────────────────────────────────────────────────────────────────

def reconcile_payouts(limit=200):
    """
    Envoie les demandes restées en attente (si l'envoi est automatique) et
    demande au prestataire l'état des retraits en cours. À lancer régulièrement.
    """
    if settings.PAYOUTS_AUTO_SEND:
        late = timezone.now() - timedelta(minutes=2)
        for pk in list(
            Payout.objects.filter(status=Status.REQUESTED, created_at__lte=late)
            .order_by("created_at").values_list("pk", flat=True)[:limit]
        ):
            send_payout(pk)

    finished = 0
    for payout in Payout.objects.filter(status=Status.PROCESSING).order_by("sent_at")[:limit]:
        try:
            result = get_provider(payout.provider).fetch_payout(
                provider_payout_id=payout.provider_payout_id, reference=payout.public_ref
            )
        except PaymentsError as exc:
            logger.warning("Retrait %s : état inconnu (%s)", payout.public_ref, exc)
        else:
            _remember_provider_id(payout, result.provider_payout_id)
            if _apply_result(payout, result.status, payout.provider).status != Status.PROCESSING:
                finished += 1
                continue
        if payout.sent_at and payout.sent_at < timezone.now() - STUCK_AFTER:
            logger.error(
                "Retrait %s en cours depuis plus de 24 h : à vérifier chez %s, puis à "
                "terminer dans l'administration.", payout.public_ref, payout.provider,
            )
    return finished


def create_or_conflict(user, **kwargs):
    """request_payout, en traduisant le refus de la base en message clair."""
    try:
        return request_payout(user, **kwargs)
    except IntegrityError:
        raise DuplicateRequest("Un retrait est déjà en cours.") from None
