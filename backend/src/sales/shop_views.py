"""
La page d'achat publique, ouverte depuis le portail captif d'une WiFi zone.

Pourquoi du HTML produit par Django et non une page Next.js : le client est sur
un réseau lent, souvent dans le mini-navigateur du portail captif. Ici, une page
pèse quelques kilo-octets, sans JavaScript ni fichier externe à autoriser.

Pas de compte client : la référence de commande (12 caractères aléatoires) fait
office de preuve d'achat. Qui a la référence voit le ticket.

Les formulaires n'utilisent pas le jeton CSRF : il n'y a aucune session à
détourner ici, et certains mini-navigateurs perdent les cookies.
"""
import re
import uuid

from django.conf import settings
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from rest_framework.throttling import SimpleRateThrottle

from accounts.services import get_user_country
from catalog.models import WiFiZone
from catalog.services import plans_for
from core.phones import normalize_phone
from payments.models import Payment
from payments.services import apply_status

from . import services
from .models import PUBLIC_REF_ALPHABET, PUBLIC_REF_LENGTH, Ledger, Order

LAST_ORDER_COOKIE = "derniere_commande"
FORM_TOKEN_TTL = 60 * 60
IN_PROGRESS = "en-cours"
_REF = re.compile(rf"[{PUBLIC_REF_ALPHABET}]{{{PUBLIC_REF_LENGTH}}}")


class _ShopThrottle(SimpleRateThrottle):
    """
    Limite par adresse IP. Elle est large : tous les clients d'une même WiFi zone
    partagent souvent la même adresse publique.
    """

    def get_cache_key(self, request, view):
        return f"throttle_{self.scope}_{self.get_ident(request)}"


class OrderThrottle(_ShopThrottle):
    scope, rate = "shop_order", "60/min"


class LookupThrottle(_ShopThrottle):
    """Empêche de deviner des références de commande à grande vitesse."""

    scope, rate = "shop_lookup", "600/min"


def _render(request, template, context, status=200):
    response = render(request, f"shop/{template}.html", {
        "platform": settings.PLATFORM_NAME, "support": settings.SUPPORT_CONTACT, **context,
    }, status=status)
    response["Cache-Control"] = "no-store"
    # L'adresse contient la référence de commande : on ne la transmet à aucun autre site.
    response["Referrer-Policy"] = "no-referrer"
    return response


def _message(request, title, text, status):
    return _render(request, "message", {"title": title, "text": text}, status)


def _too_many(request):
    return _message(
        request, "Trop de demandes", "Patientez une minute, puis réessayez.", 429
    )


def _open_networks(country):
    closed = set(country.uncovered_networks())
    return [network for network in country.networks if network not in closed]


@csrf_exempt
@require_http_methods(["GET", "HEAD", "POST"])
def zone_page(request, zone_id):
    """Les offres d'une zone, et la commande."""
    zone = (
        WiFiZone.objects.select_related("owner__profile__country")
        .filter(public_id=zone_id, is_active=True, owner__is_active=True)
        .first()
    )
    country = get_user_country(zone.owner) if zone else None
    if country is None:
        return _message(
            request,
            "WiFi zone introuvable",
            "Cette page de vente n'existe pas ou n'est plus ouverte. "
            "Reconnectez-vous au WiFi, puis cliquez à nouveau sur « Acheter un ticket ».",
            404,
        )

    form = {"error": "", "phone": "", "plan": "", "network": ""}
    if request.method == "POST":
        if not OrderThrottle().allow_request(request, None):
            return _too_many(request)
        order, form = _submit(request.POST, zone, country)
        if order is not None:
            response = redirect("shop:order", ref=order)
            response.set_cookie(
                LAST_ORDER_COOKIE, order, max_age=7 * 24 * 3600,
                httponly=True, samesite="Lax", secure=not settings.DEBUG,
            )
            return response

    plans = list(plans_for(zone).filter(is_active=True))
    return _render(request, "zone", {
        "zone": zone,
        "plans": plans,
        "in_stock": any(plan.stock for plan in plans),
        "networks": _open_networks(country),
        "currency": country.currency,
        "form": form,
        # Un même formulaire envoyé deux fois (double appui) ne crée qu'une commande.
        "token": uuid.uuid4().hex,
        "last_order": _valid_ref(request.COOKIES.get(LAST_ORDER_COOKIE)),
    }, status=400 if form["error"] else 200)


def _submit(data, zone, country):
    """Traite le formulaire. Renvoie (référence de commande ou None, état du formulaire)."""
    form = {
        "error": "",
        "phone": data.get("phone", "")[:30],
        "plan": data.get("plan", ""),
        "network": data.get("network", ""),
    }

    def refuse(message):
        return None, {**form, "error": message}

    if not re.fullmatch(r"\d{1,9}", form["plan"]):
        return refuse("Choisissez une offre.")
    if form["network"] not in _open_networks(country):
        return refuse("Choisissez votre réseau Mobile Money.")
    try:
        phone = normalize_phone(form["phone"], country.code)
    except ValueError as exc:
        return refuse(str(exc))

    token = data.get("token", "")
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        return refuse("Le formulaire a expiré. Vérifiez vos choix et validez à nouveau.")
    key = f"shop:form:{token}"
    if not cache.add(key, IN_PROGRESS, FORM_TOKEN_TTL):
        previous = cache.get(key)
        if previous and previous != IN_PROGRESS:
            return previous, form
        return refuse(
            "Votre demande est déjà en cours. Regardez votre téléphone avant de réessayer."
        )

    order = None
    try:
        order = services.create_order(
            zone_public_id=zone.public_id,
            duration_minutes=int(form["plan"]),
            customer_phone=phone,
        )
        services.start_payment(order, network=form["network"])
    except services.OrderError as exc:
        if order is not None:
            services.cancel_unpaid_order(order)
        cache.delete(key)
        return refuse(str(exc))
    cache.set(key, order.public_ref, FORM_TOKEN_TTL)
    return order.public_ref, form


def _valid_ref(value):
    ref = (value or "").strip().upper()
    return ref if _REF.fullmatch(ref) else ""


@require_safe
def find_order(request):
    """Retrouver son ticket avec la référence de commande."""
    typed = request.GET.get("ref", "")
    ref = _valid_ref(re.sub(r"[\s-]", "", typed))
    if ref:
        return redirect("shop:order", ref=ref)
    return _render(request, "find", {"typed": typed[:30], "error": bool(typed)})


def _get_order(ref):
    order = Order.objects.filter(public_ref=_valid_ref(ref)).first()
    if order is None:
        raise Http404
    return order


@require_safe
def order_page(request, ref):
    """L'état d'une commande, puis le ticket. La page se recharge seule tant qu'il faut attendre."""
    if not LookupThrottle().allow_request(request, None):
        return _too_many(request)
    try:
        order = _get_order(ref)
    except Http404:
        return _message(
            request, "Commande introuvable",
            "Vérifiez la référence : elle contient 12 lettres et chiffres.", 404,
        )

    payment = (
        Payment.objects.filter(caller_reference=order.public_ref).order_by("-created_at").first()
    )
    context = {
        "order": order,
        "refresh": {Order.Status.PENDING: 5, Order.Status.AWAITING_TICKET: 30}.get(order.status),
        "simulation": _can_simulate(order, payment),
        "payment_url": "",
    }
    if order.status == Order.Status.DELIVERED:
        # Le cahier de compte garde le code même si la zone est supprimée plus tard.
        context["ticket"] = Ledger.objects.get(order_ref=order.public_ref)
    elif order.status == Order.Status.PENDING and payment and payment.provider != "fake":
        context["payment_url"] = payment.payment_url
    return _render(request, "order", context)


# ─── Simulation (développement) ───────────────────────────────────────────

def _can_simulate(order, payment):
    return bool(
        settings.DEBUG
        and payment is not None
        and payment.provider == "fake"
        and order.status == Order.Status.PENDING
        and payment.status in (Payment.Status.PENDING, Payment.Status.UNKNOWN)
    )


@csrf_exempt
@require_POST
def simulate_payment(request, ref):
    """
    Joue le rôle du client qui valide ou refuse sur son téléphone. N'existe que
    pour le prestataire de simulation, et seulement en développement (DEBUG).
    """
    order = _get_order(ref)
    payment = Payment.objects.filter(caller_reference=order.public_ref).order_by("-created_at").first()
    if not _can_simulate(order, payment):
        raise Http404
    paid = request.POST.get("outcome") == "success"
    apply_status(
        payment.reference,
        Payment.Status.SUCCESS if paid else Payment.Status.FAILED,
        amount=payment.amount, currency=payment.currency, source="simulation",
    )
    return redirect("shop:order", ref=order.public_ref)
