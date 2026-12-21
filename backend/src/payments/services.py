"""Logique métier de l'encaissement. Les vues et tâches n'ont qu'à appeler ces fonctions.

Le module ne manipule jamais d'argent, seulement des informations sur l'argent.
Il ne livre pas de ticket et ne calcule aucune part : il annonce qu'un paiement
est confirmé, et l'application métier fait le reste.
"""
import json
import logging
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from . import conf, signals
from .exceptions import (
    AmountMismatch,
    IdempotencyConflict,
    InvalidPayment,
    InvalidSignature,
    InvalidWebhook,
    ProviderError,
    ProviderRejected,
)
from .models import Announcement, Anomaly, Payment, PaymentEvent, WebhookEvent
from .providers import get_provider
from .utils import find_card_data, is_allowed_return_url, parse_integer_amount

logger = logging.getLogger(__name__)

Status = Payment.Status
Kind = PaymentEvent.Kind
AnomalyKind = Anomaly.Kind

_SENSITIVE_HEADERS = {"cookie", "authorization"}


# --------------------------------------------------------------------------
# Validation de la demande
# --------------------------------------------------------------------------
def _clean_text(value, name, max_length, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise InvalidPayment(f"Le champ '{name}' doit être un texte.")
    value = value.strip()
    if required and not value:
        raise InvalidPayment(f"Le champ '{name}' est obligatoire.")
    if len(value) > max_length:
        raise InvalidPayment(f"Le champ '{name}' dépasse {max_length} caractères.")
    return value


def _clean_metadata(metadata, provider, method):
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, dict):
        raise InvalidPayment("Le champ 'metadata' doit être un objet.")
    for key in metadata:
        if not isinstance(key, str):
            raise InvalidPayment("Les clés de metadata doivent être des textes.")
        if key.startswith("_"):
            # Les clés commençant par « _ » sont réservées : l'appelant ne doit pas
            # pouvoir piloter le comportement interne d'un connecteur.
            raise InvalidPayment("Les clés de metadata ne peuvent pas commencer par '_' (réservé).")
    try:
        json.dumps(metadata)
    except (TypeError, ValueError) as exc:
        raise InvalidPayment("metadata doit être sérialisable en JSON.") from exc

    fault = find_card_data(metadata)
    if fault:
        raise InvalidPayment(
            f"metadata ne doit jamais contenir de données de carte bancaire (champ '{fault}')."
        )

    if "return_url" in metadata and not is_allowed_return_url(
        metadata["return_url"], conf.get("ALLOWED_RETURN_DOMAINS")
    ):
        raise InvalidPayment("L'adresse de retour n'est pas autorisée (https et domaine autorisé requis).")

    provider.validate_metadata(method, metadata)
    return metadata


def _validate_request(*, amount, method, caller_reference, idempotency_key, label,
                      currency, provider, ttl_minutes, metadata):
    """Contrôle le noyau de la demande. Retourne (champs nettoyés, instance du provider)."""
    try:
        amount = parse_integer_amount(amount)
    except ValueError as exc:
        raise InvalidPayment("Le montant doit être un entier strictement positif (sans centimes).") from exc

    currency = (currency or conf.get("DEFAULT_CURRENCY"))
    if not isinstance(currency, str) or len(currency) != 3 or not currency.isalpha():
        raise InvalidPayment("Devise invalide (code à 3 lettres attendu).")
    currency = currency.upper()

    provider_name = provider or conf.get("DEFAULT_PROVIDER")
    if not provider_name:
        raise InvalidPayment("Aucun provider précisé.")
    prov = get_provider(provider_name)  # lève UnknownProvider

    method = _clean_text(method, "method", 30, required=True)
    if method not in prov.supported_methods:
        raise InvalidPayment(f"Le provider '{provider_name}' ne supporte pas le moyen '{method}'.")

    caller_reference = _clean_text(caller_reference, "caller_reference", 100, required=True)
    idempotency_key = _clean_text(idempotency_key, "idempotency_key", 100, required=True)
    label = _clean_text(label, "label", 255)

    if ttl_minutes is None:
        ttl_minutes = conf.get("DEFAULT_TTL_MINUTES")
    if isinstance(ttl_minutes, bool) or not isinstance(ttl_minutes, int) \
            or not 1 <= ttl_minutes <= conf.get("MAX_TTL_MINUTES"):
        raise InvalidPayment(
            f"La durée de validité doit être un entier entre 1 et {conf.get('MAX_TTL_MINUTES')} minutes."
        )

    metadata = _clean_metadata(metadata, prov, method)

    fields = {
        "amount": amount, "currency": currency, "provider": provider_name, "method": method,
        "caller_reference": caller_reference, "idempotency_key": idempotency_key,
        "label": label, "metadata": metadata, "ttl_minutes": ttl_minutes,
    }
    return fields, prov


# --------------------------------------------------------------------------
# Création
# --------------------------------------------------------------------------
def create_payment(*, amount, method, caller_reference, idempotency_key, label="",
                   currency=None, provider=None, ttl_minutes=None, metadata=None):
    """Crée une demande de paiement et la lance chez le prestataire.

    Retourne (payment, created). Ne lève pas d'erreur si le prestataire échoue :
    le résultat est dans payment.status.
      - PENDING : le client peut payer ;
      - FAILED  : le prestataire a refusé avec certitude ;
      - UNKNOWN : on ne sait pas si la demande est passée (rattrapé par la réconciliation).

    Idempotence : la même clé avec la même demande renvoie le même paiement (created=False).
    La même clé avec une demande différente lève IdempotencyConflict. Une clé dont le
    paiement a ÉCHOUÉ peut être rejouée : l'ancien paiement garde sa trace, la clé passe au nouveau.
    """
    fields, prov = _validate_request(
        amount=amount, method=method, caller_reference=caller_reference,
        idempotency_key=idempotency_key, label=label, currency=currency,
        provider=provider, ttl_minutes=ttl_minutes, metadata=metadata,
    )
    existing = Payment.objects.filter(idempotency_key=fields["idempotency_key"]).first()
    if existing:
        return _replay(existing, fields, prov)
    return _insert_and_initiate(fields, prov)


def _same_request(payment, fields):
    return (
        payment.amount == fields["amount"]
        and payment.currency == fields["currency"]
        and payment.provider == fields["provider"]
        and payment.method == fields["method"]
        and payment.caller_reference == fields["caller_reference"]
    )


def _replay(existing, fields, prov):
    """Gère une clé d'idempotence déjà connue."""
    if not _same_request(existing, fields):
        raise IdempotencyConflict(
            "Cette clé d'idempotence a déjà servi pour une demande différente (montant, moyen ou référence)."
        )
    if existing.status != Status.FAILED:
        return existing, False

    # Le paiement a échoué avec certitude : la clé peut servir à une nouvelle tentative.
    with transaction.atomic():
        locked = Payment.objects.select_for_update().get(pk=existing.pk)
        if locked.idempotency_key == fields["idempotency_key"]:
            locked.idempotency_key = f"{fields['idempotency_key']}:retired:{locked.reference}"
            locked.save(update_fields=["idempotency_key", "updated_at"])
            PaymentEvent.objects.create(
                payment=locked, kind=Kind.STATUS_CHANGE, source="creation",
                note="Clé d'idempotence libérée pour une nouvelle tentative.",
            )
    return _insert_and_initiate(fields, prov)


def _insert_and_initiate(fields, prov):
    ttl_minutes = fields["ttl_minutes"]
    payment = Payment(
        **{k: v for k, v in fields.items() if k != "ttl_minutes"},
        expires_at=timezone.now() + timedelta(minutes=ttl_minutes),
    )
    try:
        with transaction.atomic():
            payment.save()
            PaymentEvent.objects.create(
                payment=payment, kind=Kind.CREATED, to_status=Status.PENDING, source="creation"
            )
    except IntegrityError:
        # Deux requêtes simultanées avec la même clé : la base a tranché, on renvoie la gagnante.
        existing = Payment.objects.filter(idempotency_key=fields["idempotency_key"]).first()
        if existing is None:
            raise
        return _replay(existing, fields, prov)

    _initiate(payment, prov)
    payment.refresh_from_db()
    return payment, True


def _initiate(payment, prov):
    """Lance le paiement chez le prestataire (appel réseau, hors transaction)."""
    try:
        result = prov.initiate(payment)
    except ProviderRejected as exc:
        # Refus certain : le client ne peut pas payer, FAILED est correct.
        logger.warning("Paiement %s refusé par %s : %s", payment.reference, payment.provider, exc)
        apply_status(payment.reference, Status.FAILED, source="creation", note=str(exc))
        return
    except Exception as exc:  # noqa: BLE001 - toute autre issue est ambiguë
        # Délai dépassé, réponse perdue, bug du connecteur : la demande est peut-être passée
        # et le client peut payer. On ne conclut PAS à un échec.
        logger.exception("Initiation incertaine pour le paiement %s", payment.reference)
        apply_status(
            payment.reference, Status.UNKNOWN, source="creation",
            note=f"Initiation incertaine : {exc!r}",
        )
        return

    # Mise à jour ciblée : ne touche pas au statut, qu'un webhook rapide a pu déjà changer.
    Payment.objects.filter(pk=payment.pk).update(
        provider_payment_id=result.provider_payment_id,
        payment_url=result.payment_url,
        updated_at=timezone.now(),
    )
    if Payment.objects.filter(pk=payment.pk, status=Status.UNKNOWN).exists():
        apply_status(
            payment.reference, Status.PENDING, source="creation",
            note="Initiation finalement confirmée par le prestataire.",
        )


# --------------------------------------------------------------------------
# Changement d'état (point de passage UNIQUE)
# --------------------------------------------------------------------------
def apply_status(reference, new_status, *, amount=None, currency=None, source="system", note=""):
    """Applique un nouveau statut en respectant la machine à états.

    - idempotent : réappliquer le statut courant ne change rien ;
    - une transition interdite est ignorée et journalisée ; si elle CONTREDIT un état
      final (ex. « échoué » reçu sur un paiement déjà reçu), une anomalie est levée ;
    - SUCCESS exige un montant et une devise conformes : sinon une anomalie est
      enregistrée (et conservée, car AmountMismatch n'est levée qu'APRÈS la fin de la
      transaction) sans aucune annonce ;
    - toute transition vers un résultat annonçable crée une ligne Announcement dans la
      MÊME transaction : il ne peut pas exister de résultat sans annonce à livrer.
    """
    if new_status not in Status.values:
        raise ValueError(f"Statut inconnu : {new_status!r}")

    mismatch = None
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(reference=reference)

        if payment.status == new_status:
            return payment

        if new_status == Status.SUCCESS:
            problem = _amount_problem(payment, amount, currency)
            if problem:
                anomaly_kind, mismatch = problem
                flag_anomaly(anomaly_kind, mismatch, payment=payment, source=source)

        if mismatch is None:
            if not payment.can_transition_to(new_status):
                if _contradicts_final_state(payment.status, new_status):
                    # L'argent est peut-être arrivé alors qu'on avait conclu à un échec
                    # (ou l'inverse) : intervention humaine.
                    flag_anomaly(
                        AnomalyKind.IMPOSSIBLE_TRANSITION,
                        f"Le prestataire annonce {new_status} alors que le paiement est déjà "
                        f"{payment.status} (état final).",
                        payment=payment, subject=f"{payment.status}->{new_status}", source=source,
                    )
                else:
                    logger.warning(
                        "Transition ignorée pour %s : %s -> %s", payment.reference, payment.status, new_status
                    )
                return payment
            _transition(payment, new_status, source=source, note=note)

    if mismatch:
        raise AmountMismatch(mismatch)
    return payment


def _amount_problem(payment, amount, currency):
    """Si montant ou devise confirmés ne correspondent pas, retourne (type d'anomalie, description), sinon None."""
    if amount is None or currency is None:
        return (
            AnomalyKind.AMOUNT_MISMATCH,
            "Confirmation reçue sans montant ni devise : impossible de la valider.",
        )
    if currency.upper() != payment.currency:
        return (
            AnomalyKind.CURRENCY_MISMATCH,
            f"Devise incorrecte : attendu {payment.currency}, reçu {currency.upper()}.",
        )
    if amount != payment.amount:
        return (
            AnomalyKind.AMOUNT_MISMATCH,
            f"Montant incorrect : attendu {payment.amount} {payment.currency}, "
            f"reçu {amount} {currency.upper()}.",
        )
    return None


def _contradicts_final_state(current, incoming):
    """Vrai si le statut reçu contredit un état final (un « en attente » tardif, lui, est inoffensif)."""
    return (
        (incoming == Status.FAILED and current in (Status.SUCCESS, Status.REFUNDED))
        or (incoming == Status.SUCCESS and current in (Status.FAILED, Status.REFUNDED))
    )


def _announcement_payload(payment, kind):
    """Copie des données à l'instant de l'événement (le paiement peut changer ensuite)."""
    return {
        "reference": str(payment.reference),
        "caller_reference": payment.caller_reference,
        "status": str(kind),
        "amount": payment.amount,
        "currency": payment.currency,
        "method": payment.method,
        "provider": payment.provider,
        "confirmed_at": payment.confirmed_at.isoformat() if payment.confirmed_at else None,
        "occurred_at": timezone.now().isoformat(),
    }


def _transition(payment, new_status, *, source, note):
    """Effectue la transition (le paiement est déjà verrouillé) et crée l'annonce correspondante."""
    old_status = payment.status
    payment.status = new_status
    fields = ["status", "updated_at"]
    if new_status == Status.SUCCESS:
        payment.confirmed_at = timezone.now()
        fields.append("confirmed_at")
    payment.save(update_fields=fields)
    PaymentEvent.objects.create(
        payment=payment, kind=Kind.STATUS_CHANGE, from_status=old_status, to_status=new_status,
        source=source, note=note,
    )
    if new_status in Payment.ANNOUNCEABLE_STATUSES:
        # Une ligne par résultat : « expiré » puis « reçu » tardif sont deux annonces distinctes.
        # La première échéance est repoussée du délai de réessai, pour que la tâche périodique
        # ne double pas la tentative immédiate faite juste après le commit.
        announcement, _created = Announcement.objects.get_or_create(
            payment=payment, kind=new_status,
            defaults={
                "payload": _announcement_payload(payment, new_status),
                "next_attempt_at": timezone.now()
                + timedelta(seconds=conf.get("ANNOUNCE_RETRY_DELAY_SECONDS")),
            },
        )
        announcement_id = announcement.pk
        # robust=True : une erreur ici ne casse pas l'appelant. Le filet de sécurité est la
        # tâche périodique deliver_due_announcements.
        transaction.on_commit(lambda: deliver_announcement(announcement_id), robust=True)


# --------------------------------------------------------------------------
# Anomalies
# --------------------------------------------------------------------------
def flag_anomaly(kind, detail, *, payment=None, subject="", source="system"):
    """Lève une anomalie, ou met à jour celle qui est déjà ouverte pour le même problème.

    Retourne True si l'anomalie vient d'être ouverte.

    « Le même problème » = même type, même paiement et même `subject`. La réconciliation
    repasse sur les mêmes paiements à chaque cycle : au lieu de créer une ligne à chaque
    passage, on incrémente `occurrences`. Une fois résolue, une récidive ouvre une nouvelle ligne.
    Sans paiement (webhook pour une référence inconnue), `subject` est obligatoire.
    """
    if payment is None and not subject:
        raise ValueError("Une anomalie sans paiement doit préciser un 'subject'.")
    fingerprint = ":".join([str(kind), str(payment.reference) if payment else "", subject[:100]])
    now = timezone.now()

    anomaly, created = Anomaly.objects.get_or_create(
        fingerprint=fingerprint, state=Anomaly.State.OPEN,
        defaults={
            "kind": kind, "payment": payment, "detail": detail,
            "source": source, "last_seen_at": now,
        },
    )
    if not created:
        Anomaly.objects.filter(pk=anomaly.pk).update(
            occurrences=F("occurrences") + 1, last_seen_at=now, detail=detail
        )
        return False

    if payment is not None:
        PaymentEvent.objects.create(payment=payment, kind=Kind.ANOMALY, source=source, note=detail)
    logger.error(
        "ANOMALIE [%s] paiement %s : %s", kind, payment.reference if payment else "-", detail
    )
    return True


def resolve_anomaly(anomaly_id, note, *, source="support"):
    """Clôt une anomalie après vérification humaine. La ligne et l'historique restent."""
    with transaction.atomic():
        anomaly = Anomaly.objects.select_for_update().filter(
            pk=anomaly_id, state=Anomaly.State.OPEN
        ).first()
        if anomaly is None:
            return False
        anomaly.state = Anomaly.State.RESOLVED
        anomaly.resolved_at = timezone.now()
        anomaly.resolution_note = note
        anomaly.save(update_fields=["state", "resolved_at", "resolution_note"])
        if anomaly.payment_id:
            PaymentEvent.objects.create(
                payment_id=anomaly.payment_id, kind=Kind.ANOMALY_RESOLVED, source=source, note=note
            )
        return True


# --------------------------------------------------------------------------
# Annonce fiable du résultat
# --------------------------------------------------------------------------
def _retry_delay(attempts):
    """Délai avant le prochain essai : double à chaque échec, plafonné."""
    base = conf.get("ANNOUNCE_RETRY_DELAY_SECONDS")
    cap = conf.get("ANNOUNCE_MAX_RETRY_DELAY_SECONDS")
    return timedelta(seconds=min(base * 2 ** min(attempts - 1, 20), cap))


def deliver_announcement(announcement_id):
    """Livre une annonce à l'app métier. Retourne True si elle a été livrée.

    Les récepteurs s'exécutent DANS la même transaction que le passage de la ligne à
    « livré » : si l'un lève une exception, tout ce qu'ils ont écrit en base est annulé et
    l'annonce reste due. Les deux réussissent ou échouent ensemble. Les effets hors base
    (e-mail, appel externe) ne s'annulent pas : les récepteurs doivent rester idempotents.

    Le verrou (skip_locked) empêche deux workers de livrer la même annonce en même temps.
    """
    alert = None
    with transaction.atomic():
        announcement = (
            Announcement.objects.select_for_update(skip_locked=True, of=("self",))
            .filter(pk=announcement_id, status=Announcement.DeliveryStatus.PENDING)
            .first()
        )
        if announcement is None:  # déjà livrée, ou en cours de livraison ailleurs
            return False

        payment = announcement.payment
        signal = signals.STATUS_SIGNALS.get(announcement.kind)
        error = None
        if signal is None:
            error = f"Aucun signal défini pour le résultat {announcement.kind}."
        elif not signal.has_listeners(Payment):
            # Personne n'écoute (app métier absente ou mal branchée) : surtout ne pas marquer « livré ».
            error = "Aucun récepteur branché sur ce résultat."
        else:
            try:
                with transaction.atomic():  # point de sauvegarde : annule les écritures des récepteurs
                    signal.send(sender=Payment, payment=payment, announcement=announcement)
            except Exception as exc:  # noqa: BLE001 - tout échec de récepteur = annonce à refaire
                logger.exception("Annonce %s échouée pour le paiement %s", announcement.pk, payment.reference)
                error = repr(exc)[:1000]

        announcement.attempts += 1
        if error is None:
            announcement.status = Announcement.DeliveryStatus.DELIVERED
            announcement.delivered_at = timezone.now()
            announcement.save(update_fields=["status", "delivered_at", "attempts"])
            PaymentEvent.objects.create(
                payment=payment, kind=Kind.ANNOUNCED, to_status=announcement.kind, source="announcement"
            )
            return True

        announcement.last_error = error
        announcement.next_attempt_at = timezone.now() + _retry_delay(announcement.attempts)
        announcement.save(update_fields=["attempts", "last_error", "next_attempt_at"])
        if announcement.attempts >= conf.get("ANNOUNCE_ALERT_AFTER_ATTEMPTS"):
            alert = (payment, announcement.kind, announcement.attempts, error)

    if alert:
        payment, kind, attempts, error = alert
        flag_anomaly(
            AnomalyKind.ANNOUNCEMENT_FAILING,
            f"L'annonce du résultat {kind} échoue depuis {attempts} tentatives : {error}",
            payment=payment, subject=str(kind), source="announcement",
        )
    return False


# --------------------------------------------------------------------------
# Webhooks
# --------------------------------------------------------------------------
def process_webhook(provider_name, body, headers):
    """Reçoit un webhook : authentifie, journalise, puis met à jour le paiement.

    Lève UnknownProvider, InvalidSignature, InvalidWebhook ou ProviderError
    (cette dernière => répondre 503 pour que le prestataire réessaie).
    """
    prov = get_provider(provider_name)
    clean_headers = {
        k: str(v) for k, v in headers.items() if k.lower() not in _SENSITIVE_HEADERS
    }
    text = body.decode("utf-8", errors="replace")

    # La signature est vérifiée AVANT d'écrire quoi que ce soit de volumineux en base.
    if not prov.verify_signature(body, headers):
        WebhookEvent.objects.create(
            provider=provider_name, body=text[:1000], headers=clean_headers,
            signature_valid=False, error="Signature invalide",
        )
        raise InvalidSignature("Signature invalide.")

    try:
        notification = prov.parse_webhook(body)
        if notification.status not in Status.values:
            raise InvalidWebhook(f"Statut inconnu : {notification.status!r}")
    except InvalidWebhook as exc:
        WebhookEvent.objects.create(
            provider=provider_name, body=text, headers=clean_headers,
            signature_valid=True, error=str(exc),
        )
        raise

    event, created = _register_webhook(provider_name, notification, text, clean_headers)
    if not created and event.processed:
        return event  # doublon d'un événement déjà traité : aucun effet
    # Si l'événement existe mais n'a pas été traité (plantage, 503 précédent), on le retraite.

    payment = _find_payment(provider_name, notification)
    if payment is None:
        event.error = "Paiement introuvable"
        event.save(update_fields=["error"])
        # Erreur de configuration ou tentative de fraude : on le signale, sans paiement associé.
        reference = str(notification.reference or notification.provider_payment_id or f"evenement-{event.pk}")
        flag_anomaly(
            AnomalyKind.UNKNOWN_REFERENCE,
            f"Webhook {provider_name} pour un paiement introuvable "
            f"(référence reçue : {reference}, statut annoncé : {notification.status}).",
            subject=f"{provider_name}:{reference}", source="webhook",
        )
        return event
    event.payment = payment

    result_status, result_amount, result_currency = (
        notification.status, notification.amount, notification.currency
    )
    if prov.reverify_webhook:
        try:
            result = prov.fetch_status(payment)
        except ProviderError as exc:
            event.error = f"Revérification impossible : {exc}"
            event.save(update_fields=["payment", "error"])
            raise
        result_status, result_amount, result_currency = result.status, result.amount, result.currency

    try:
        apply_status(
            payment.reference, result_status, amount=result_amount, currency=result_currency,
            source="webhook",
        )
        event.error = ""
    except AmountMismatch as exc:
        # L'anomalie est déjà enregistrée (table Anomaly). Inutile que le prestataire réessaie.
        event.error = str(exc)
    event.processed = True
    event.save(update_fields=["payment", "error", "processed"])
    return event


def _register_webhook(provider_name, notification, text, headers):
    """Enregistre l'événement. La contrainte unique (provider, event_id) départage les doublons simultanés."""
    if not notification.event_id:
        event = WebhookEvent.objects.create(
            provider=provider_name, body=text, headers=headers, signature_valid=True
        )
        return event, True
    return WebhookEvent.objects.get_or_create(
        provider=provider_name, event_id=notification.event_id,
        defaults={"body": text, "headers": headers, "signature_valid": True},
    )


def _find_payment(provider_name, notification):
    base = Payment.objects.filter(provider=provider_name)
    if notification.reference:
        try:
            found = base.filter(reference=notification.reference).first()
        except (ValidationError, ValueError):
            found = None
        if found:
            return found
    if notification.provider_payment_id:
        return base.filter(provider_payment_id=notification.provider_payment_id).first()
    return None


# --------------------------------------------------------------------------
# Recherche pour le support
# --------------------------------------------------------------------------
def find_payments_by_phone(fragment):
    """Retrouve des paiements par numéro de téléphone (stocké dans metadata, pas dans une colonne)."""
    fragment = (fragment or "").strip()
    if not fragment:
        return Payment.objects.none()
    return Payment.objects.filter(metadata__phone_number__icontains=fragment)
