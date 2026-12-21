"""
Cycle de vie d'une commande :

1. create_order    : réserve un ticket et crée la commande (en attente).
2. start_payment   : lance le paiement Mobile Money chez un prestataire.
3. confirm_order_payment (signal « paiement reçu ») : commande payée, ticket
   livré, écriture dans le cahier de compte (Ledger).
4. Si le paiement échoue, ou si le délai passe : la commande est annulée et
   le ticket est remis en vente.

Les récepteurs de signaux de payments peuvent être appelés plusieurs fois
pour le même paiement : tout ce qui est ici est idempotent.
"""
import logging
from datetime import timedelta
from decimal import Decimal
from math import ceil

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import UserProfile
from accounts.services import get_user_country
from catalog.models import Plan, Ticket, WifiZone
from payments.exceptions import InvalidPayment, UnknownProvider
from payments.models import Payment
from payments.services import create_payment

from .models import Ledger, Notification, Order, OrderTicket

logger = logging.getLogger(__name__)

# Les validations Mobile Money prennent du temps sur le téléphone : on laisse
# une durée généreuse.
ORDER_TTL = timedelta(minutes=getattr(settings, "ORDER_TTL_MINUTES", 15))
# Limite de commandes en attente par numéro : évite de bloquer tout le stock.
MAX_PENDING_PER_PHONE = getattr(settings, "ORDER_MAX_PENDING_PER_PHONE", 3)

# Combien de tickets on essaie avant de conclure « plus de stock ».
_RESERVE_ATTEMPTS = 5

# Paiements qui comptent comme « en cours ou réussis » pour une commande.
_LIVE_PAYMENT_STATUSES = [
    Payment.Status.PENDING,
    Payment.Status.UNKNOWN,
    Payment.Status.SUCCESS,
]


class OrderError(Exception):
    """Une commande ne peut pas avancer. Le message est destiné au client."""


class ZoneUnavailable(OrderError):
    pass


class PlanUnavailable(OrderError):
    pass


class CountryMissing(OrderError):
    pass


class OutOfStock(OrderError):
    pass


class TooManyPendingOrders(OrderError):
    pass


class OrderNotPayable(OrderError):
    pass


class NetworkUnavailable(OrderError):
    pass


class PaymentRefused(OrderError):
    pass


class PaymentMismatch(Exception):
    """Le paiement confirmé ne correspond pas à la commande. Volontairement
    pas une OrderError : l'annonce doit échouer et être signalée, pas être
    avalée."""


class TicketInconsistency(Exception):
    """Le ticket lié à une commande payée est déjà vendu : intervention humaine."""


# --------------------------------------------------------------------------
# Calcul de la commission
# --------------------------------------------------------------------------
def commission_bp(country):
    """Taux de commission du pays en points de base : 12.00 % -> 1200."""
    return int((Decimal(country.taux_commission) * 100).to_integral_value())


def split_price(price, commission_rate):
    """
    Sépare un prix entre la plateforme et l'exploitant. La part de la
    plateforme est arrondie à l'entier le plus proche (0,5 vers le haut) ;
    l'exploitant reçoit le reste, donc la somme fait toujours exactement le prix.
    """
    platform_share = (price * commission_rate + 5000) // 10000
    return platform_share, price - platform_share


def _country_of(order):
    """Le pays de l'exploitant de la commande (None s'il est introuvable)."""
    profile = (
        UserProfile.objects.select_related("user")
        .filter(profile_id=order.owner_profile)
        .first()
    )
    return get_user_country(profile.user) if profile else None


# --------------------------------------------------------------------------
# 1. Création de la commande et réservation du ticket
# --------------------------------------------------------------------------
def _reserve_ticket(zone, duree_minutes, now):
    """
    Réserve le plus ancien ticket vendable de la zone et de la durée voulues.

    Le verrou (skip_locked sur PostgreSQL) évite que deux commandes simultanées
    visent le même ticket. Le UPDATE conditionnel est le filet de sécurité :
    il ne réussit que si le ticket est encore disponible.
    """
    candidates = (
        Ticket.objects.sellable()
        .filter(zone=zone, duree_minutes=duree_minutes)
        .select_for_update(skip_locked=True)
        .order_by("created_at", "id")[:_RESERVE_ATTEMPTS]
    )
    for ticket in candidates:
        updated = Ticket.objects.filter(
            pk=ticket.pk, statut=Ticket.Statut.DISPONIBLE, is_active=True
        ).update(statut=Ticket.Statut.RESERVE, reserved_at=now)
        if updated:
            ticket.statut = Ticket.Statut.RESERVE
            ticket.reserved_at = now
            return ticket
    raise OutOfStock("Cette offre n'est plus disponible pour le moment.")


def create_order(*, zone_public_id, duration_minutes, customer_phone, now=None):
    """
    Crée une commande en attente de paiement et lui réserve un ticket.

    Tout se passe dans une seule transaction : s'il n'y a plus de ticket, rien
    n'est créé et le client le sait avant de payer. Le prix, le nom de l'offre
    et la devise sont copiés dans la commande : ils ne changeront plus.
    """
    now = now or timezone.now()
    customer_phone = (customer_phone or "").strip()
    if not customer_phone:
        raise OrderError("Le numéro de téléphone est obligatoire.")

    try:
        zone = WifiZone.objects.select_related("owner__profile").get(
            public_id=zone_public_id, is_active=True
        )
    except WifiZone.DoesNotExist:
        raise ZoneUnavailable("Cette WiFi zone n'est pas disponible.") from None

    plan = Plan.objects.filter(
        zone=zone, duree_minutes=duration_minutes, is_active=True
    ).first()
    if plan is None:
        raise PlanUnavailable("Cette offre n'est pas disponible.")

    country = get_user_country(zone.owner)
    if country is None:
        raise CountryMissing("Cette WiFi zone n'est pas encore prête à vendre.")

    with transaction.atomic():
        # Limite « souple » : deux demandes exactement simultanées peuvent
        # toutes deux passer. L'expiration courte borne de toute façon l'abus.
        pending = Order.objects.filter(
            customer_phone=customer_phone,
            status=Order.Status.PENDING,
            expires_at__gt=now,
        ).count()
        if pending >= MAX_PENDING_PER_PHONE:
            raise TooManyPendingOrders(
                "Vous avez déjà des commandes en attente de paiement."
            )

        ticket = _reserve_ticket(zone, plan.duree_minutes, now)
        order = Order.objects.create(
            owner_profile=zone.owner.profile.profile_id,
            owner_email=zone.owner.email,
            zone_public_id=zone.public_id,
            zone_name=zone.nom,
            plan_name=plan.nom,
            duration_minutes=plan.duree_minutes,
            price=plan.prix,
            currency=country.devise,
            customer_phone=customer_phone,
            expires_at=now + ORDER_TTL,
        )
        OrderTicket.objects.create(order=order, ticket=ticket)
    return order


# --------------------------------------------------------------------------
# Libération des tickets
# --------------------------------------------------------------------------
def _release_order(order, now):
    """
    Annule une commande en attente (déjà verrouillée) et remet son ticket en
    vente, sauf s'il est déjà vendu.
    """
    order.status = Order.Status.FAILED
    order.save(update_fields=["status"])
    links = order.ticket_links.select_for_update().filter(released_at__isnull=True)
    for link in links:
        link.released_at = now
        link.save(update_fields=["released_at"])
        Ticket.objects.filter(
            pk=link.ticket_id, statut=Ticket.Statut.RESERVE
        ).update(statut=Ticket.Statut.DISPONIBLE, reserved_at=None)


def release_expired_orders(*, now=None, batch_size=200):
    """
    Annule les commandes en attente dont le délai est passé et libère leur
    ticket. Renvoie le nombre de commandes annulées. À lancer régulièrement.

    Chaque commande est verrouillée puis revérifiée : si un paiement vient
    d'être confirmé au même instant, l'une des deux opérations attend l'autre
    et voit son résultat, au lieu d'écraser son travail.
    """
    now = now or timezone.now()
    ids = list(
        Order.objects.filter(status=Order.Status.PENDING, expires_at__lte=now)
        .order_by("expires_at")
        .values_list("pk", flat=True)[:batch_size]
    )
    released = 0
    for pk in ids:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=pk)
            if order.status != Order.Status.PENDING or order.expires_at > now:
                continue  # payée ou déjà traitée entre-temps
            _release_order(order, now)
            released += 1
    return released


# --------------------------------------------------------------------------
# 2. Lancer le paiement
# --------------------------------------------------------------------------
def start_payment(order, *, network, now=None):
    """
    Lance le paiement Mobile Money d'une commande sur le réseau choisi.

    Le prestataire est choisi par le pays : les prestataires qui servent ce
    réseau sont essayés dans l'ordre de priorité. On passe au suivant
    seulement si le précédent a refusé avec certitude. Si le résultat est
    incertain, on s'arrête : un second paiement risquerait de débiter le
    client deux fois.

    S'il existe déjà un paiement en cours (ou réussi) pour cette commande, on
    le renvoie au lieu d'en créer un autre : jamais deux paiements pour une
    même commande.
    """
    now = now or timezone.now()
    network = (network or "").strip().upper()

    if order.status != Order.Status.PENDING or order.expires_at <= now:
        raise OrderNotPayable("Cette commande n'est plus valable.")

    live = (
        Payment.objects.filter(
            caller_reference=order.public_ref, status__in=_LIVE_PAYMENT_STATUSES
        )
        .order_by("-created_at")
        .first()
    )
    if live is not None:
        return live

    country = _country_of(order)
    if country is None:
        raise CountryMissing("Cette WiFi zone n'est pas encore prête à vendre.")
    if network not in country.reseaux:
        raise NetworkUnavailable("Ce réseau n'est pas disponible dans ce pays.")
    gateways = country.gateways_pour(network)
    if not gateways:
        raise NetworkUnavailable("Ce réseau n'est pas disponible pour le moment.")

    # Le paiement expire en même temps que la commande.
    remaining = max(1, ceil((order.expires_at - now).total_seconds() / 60))

    for gateway in gateways:
        attempt = (
            Payment.objects.filter(
                caller_reference=order.public_ref, provider=gateway.provider
            ).count()
            + 1
        )
        try:
            payment, _created = create_payment(
                amount=order.price,
                method=Payment.Method.MOBILE_MONEY,
                caller_reference=order.public_ref,
                idempotency_key=f"order-{order.public_ref}-{gateway.provider}-{attempt}",
                label=f"Ticket WiFi {order.plan_name}"[:255],
                currency=order.currency,
                provider=gateway.provider,
                ttl_minutes=remaining,
                metadata={"phone_number": order.customer_phone, "operator": network},
            )
        except (InvalidPayment, UnknownProvider) as exc:
            # Prestataire mal configuré ou demande qu'il ne sait pas traiter :
            # on essaie le suivant.
            logger.warning("Paiement %s impossible via %s : %s", order.public_ref, gateway.provider, exc)
            continue
        if payment.status == Payment.Status.FAILED:
            continue  # refus certain : on peut essayer le prestataire suivant
        return payment

    raise PaymentRefused(
        "Le paiement n'a pas pu être lancé. Réessayez dans un instant."
    )


# --------------------------------------------------------------------------
# 3. Confirmation du paiement et livraison du ticket
# --------------------------------------------------------------------------
def _locked_order(payment):
    """La commande liée à un paiement, verrouillée (None si inconnue)."""
    try:
        return Order.objects.select_for_update().get(public_ref=payment.caller_reference)
    except Order.DoesNotExist:
        logger.warning(
            "Paiement %s pour une commande inconnue : %s",
            payment.reference, payment.caller_reference,
        )
        return None


def _deliver(order, payment, now):
    """
    Livre le ticket d'une commande payée (déjà verrouillée) : ticket vendu,
    commande livrée, écriture dans le cahier de compte.

    Renvoie False s'il n'y a plus de ticket disponible (la commande reste
    « payée, en attente de ticket »).
    """
    link = (
        order.ticket_links.select_for_update()
        .filter(released_at__isnull=True)
        .first()
    )
    if link is None:
        # Paiement tardif : notre réservation a expiré et a été libérée.
        zone = WifiZone.objects.filter(public_id=order.zone_public_id).first()
        if zone is None:
            return False
        try:
            ticket = _reserve_ticket(zone, order.duration_minutes, now)
        except OutOfStock:
            return False
        OrderTicket.objects.create(order=order, ticket=ticket)
    else:
        ticket = Ticket.objects.select_for_update().get(pk=link.ticket_id)
        if ticket.statut == Ticket.Statut.VENDU:
            raise TicketInconsistency(
                f"Le ticket {ticket.pk} de la commande {order.public_ref} est déjà vendu."
            )

    # La commission est celle du pays de l'exploitant au moment de la livraison ;
    # elle est ensuite figée dans le cahier de compte. Sans pays, on échoue
    # (l'annonce sera refaite et signalée) plutôt que de deviner un taux.
    country = _country_of(order)
    if country is None:
        raise CountryMissing(
            f"Pays de l'exploitant introuvable pour la commande {order.public_ref}."
        )
    commission_rate = commission_bp(country)

    Ticket.objects.filter(pk=ticket.pk).update(
        statut=Ticket.Statut.VENDU, delivered_at=now
    )
    order.status = Order.Status.DELIVERED
    order.delivered_at = now
    order.save(update_fields=["status", "delivered_at"])

    platform_share, owner_share = split_price(order.price, commission_rate)
    Ledger.objects.create(
        owner_profile=order.owner_profile,
        owner_email=order.owner_email,
        order_ref=order.public_ref,
        zone_public_id=order.zone_public_id,
        zone_name=order.zone_name,
        plan_name=order.plan_name,
        duration_minutes=order.duration_minutes,
        code=ticket.code,
        username=ticket.username,
        price=order.price,
        currency=order.currency,
        commission_rate=commission_rate,
        platform_share=platform_share,
        owner_share=owner_share,
        payment_ref=str(payment.reference),
    )
    return True


def _notify_owner_awaiting_ticket(order):
    profile = (
        UserProfile.objects.select_related("user")
        .filter(profile_id=order.owner_profile)
        .first()
    )
    if profile is None:
        return
    Notification.objects.create(
        owner=profile.user,
        type=Notification.Type.AWAITING_TICKET,
        message=(
            f"Un client a payé {order.price} {order.currency} pour « {order.plan_name} » "
            f"({order.zone_name}) mais il n'y a plus de ticket disponible. "
            f"Ajoutez des tickets pour que sa commande soit livrée. "
            f"Référence : {order.public_ref}."
        ),
    )


def confirm_order_payment(payment, now=None):
    """
    Un paiement est reçu : la commande est payée et son ticket est livré.

    Idempotent : une annonce rejouée ne livre jamais un second ticket et
    n'écrit jamais une seconde fois dans le cahier de compte.

    Cas du paiement tardif : si la commande avait expiré, son ticket a été
    remis en vente. On essaie d'en attribuer un autre ; s'il n'y en a plus,
    la commande reste « payée, en attente de ticket » et l'exploitant est
    prévenu (voir deliver_waiting_orders).
    """
    now = now or timezone.now()
    with transaction.atomic():
        order = _locked_order(payment)
        if order is None:
            return None
        if payment.amount != order.price or payment.currency != order.currency:
            raise PaymentMismatch(
                f"Paiement {payment.reference} : {payment.amount} {payment.currency} "
                f"reçus pour une commande de {order.price} {order.currency}."
            )

        if order.status == Order.Status.DELIVERED:
            if not Ledger.objects.filter(
                order_ref=order.public_ref, payment_ref=str(payment.reference)
            ).exists():
                logger.error(
                    "DOUBLE PAIEMENT : la commande %s est déjà livrée, et le paiement %s "
                    "a aussi été reçu. Un remboursement est à faire.",
                    order.public_ref, payment.reference,
                )
            return order

        previous_status = order.status
        if order.paid_at is None:
            order.paid_at = payment.confirmed_at or now
        order.status = Order.Status.AWAITING_TICKET
        order.save(update_fields=["status", "paid_at"])

        if _deliver(order, payment, now):
            return order
        if previous_status != Order.Status.AWAITING_TICKET:
            _notify_owner_awaiting_ticket(order)
        return order


def deliver_waiting_orders(*, now=None, batch_size=200):
    """
    Livre les commandes « payées, en attente de ticket » dès qu'un ticket
    est de nouveau disponible (les plus anciennes d'abord). Renvoie le nombre
    de commandes livrées. À lancer régulièrement, ou après un ajout de tickets.
    """
    now = now or timezone.now()
    ids = list(
        Order.objects.filter(status=Order.Status.AWAITING_TICKET)
        .order_by("paid_at", "id")
        .values_list("pk", flat=True)[:batch_size]
    )
    delivered = 0
    for pk in ids:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=pk)
            if order.status != Order.Status.AWAITING_TICKET:
                continue
            payment = (
                Payment.objects.filter(
                    caller_reference=order.public_ref, status=Payment.Status.SUCCESS
                )
                .order_by("confirmed_at", "id")
                .first()
            )
            if payment is None:
                logger.error("Commande %s payée sans paiement reçu retrouvé.", order.public_ref)
                continue
            if _deliver(order, payment, now):
                delivered += 1
    return delivered


# --------------------------------------------------------------------------
# 4. Paiement échoué ou expiré
# --------------------------------------------------------------------------
def cancel_order_after_payment_end(payment, now=None):
    """
    Un paiement a échoué ou expiré : si la commande est encore en attente et
    qu'aucun autre paiement n'est en cours pour elle, on l'annule et on libère
    son ticket tout de suite.
    """
    now = now or timezone.now()
    with transaction.atomic():
        order = _locked_order(payment)
        if order is None or order.status != Order.Status.PENDING:
            return None
        other_live = (
            Payment.objects.filter(
                caller_reference=order.public_ref, status__in=_LIVE_PAYMENT_STATUSES
            )
            .exclude(pk=payment.pk)
            .exists()
        )
        if other_live:
            return order  # un autre paiement peut encore aboutir
        _release_order(order, now)
        return order
