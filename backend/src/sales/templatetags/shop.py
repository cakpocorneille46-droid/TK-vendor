from django import template

register = template.Library()

_UNITS = ((7 * 24 * 60, "semaine"), (24 * 60, "jour"), (60, "heure"), (1, "minute"))


@register.filter
def duration_label(minutes):
    """90 -> « 1 heure 30 minutes »."""
    parts, rest = [], int(minutes)
    for size, name in _UNITS:
        count, rest = divmod(rest, size)
        if count:
            parts.append(f"{count} {name}{'s' if count > 1 else ''}")
    return " ".join(parts)


@register.filter
def money(amount):
    """12500 -> « 12 500 » (espace insécable)."""
    return f"{int(amount):,}".replace(",", "\u00a0")


@register.filter
def currency_label(code):
    return "FCFA" if code in ("XOF", "XAF") else code
