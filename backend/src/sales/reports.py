"""
Lecture des ventes d'un exploitant, toujours à partir du cahier de compte (Ledger).

Le cahier est la seule vérité sur l'argent : aucun total n'est stocké ailleurs.
"""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import Ledger, Order

# Une « journée » de ventes est celle vécue au Bénin, quel que soit le fuseau du serveur.
LOCAL_TZ = ZoneInfo("Africa/Porto-Novo")


def sales_for(user, zone=None):
    """Les ventes de l'exploitant, éventuellement limitées à une zone."""
    sales = Ledger.objects.filter(owner_profile=user.profile.profile_id)
    return sales.filter(zone_public_id=str(zone)) if zone else sales


def _day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min), LOCAL_TZ)


def between(sales, start, end):
    """Ventes du jour `start` au jour `end` inclus (heure locale)."""
    return sales.filter(
        created_at__gte=_day_start(start),
        created_at__lt=_day_start(end + timedelta(days=1)),
    )


def _totals(sales):
    row = sales.order_by().aggregate(
        count=Count("pk"),
        gross=Sum("price"),
        owner_share=Sum("owner_share"),
        platform_share=Sum("platform_share"),
    )
    return {key: value or 0 for key, value in row.items()}


def _grouped(sales, *fields):
    return list(
        sales.order_by()
        .values(*fields)
        .annotate(count=Count("pk"), gross=Sum("price"), owner_share=Sum("owner_share"))
        .order_by("-gross")
    )


def summary(user, days=7, zone=None):
    """Totaux des `days` derniers jours, comparés à la période précédente."""
    end = timezone.localdate(timezone=LOCAL_TZ)
    start = end - timedelta(days=days - 1)
    everything = sales_for(user, zone)
    current = between(everything, start, end)
    previous = between(everything, start - timedelta(days=days), start - timedelta(days=1))

    by_day = {
        row["day"]: row
        for row in current.order_by()
        .annotate(day=TruncDate("created_at", tzinfo=LOCAL_TZ))
        .values("day")
        .annotate(count=Count("pk"), gross=Sum("price"))
    }
    series = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        row = by_day.get(day, {})
        series.append(
            {"date": day, "count": row.get("count", 0), "gross": row.get("gross", 0)}
        )

    waiting = Order.objects.filter(
        owner_profile=user.profile.profile_id, status=Order.Status.AWAITING_TICKET
    )
    if zone:
        waiting = waiting.filter(zone_public_id=str(zone))

    return {
        "start": start,
        "end": end,
        "totals": _totals(current),
        "previous": _totals(previous),
        "by_day": series,
        "by_network": _grouped(current, "network"),
        "by_plan": _grouped(current, "plan_name", "duration_minutes"),
        "awaiting_ticket": waiting.count(),
    }
