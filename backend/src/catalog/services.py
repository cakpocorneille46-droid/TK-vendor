"""
Règles métier du catalogue : WiFi zones, tarifs et tickets.

Pourquoi une couche « services » : ces règles seront réutilisées hors HTTP
(import de fichiers, commandes de la phase 4). Écrites dans les vues, elles
ne le seraient pas. Les vues et les serializers appellent ces fonctions ; ils
n'écrivent jamais eux-mêmes en base.

Les erreurs métier sont des exceptions (CatalogError et ses filles) : la vue
décide du code HTTP, les services ne connaissent pas HTTP.

La vraie garantie d'unicité reste celle de la base (contraintes de models.py).
Les vérifications faites avant écriture servent à donner un message clair ;
si deux requêtes simultanées passent quand même, la base départage et
_duplicates_as_error transforme son refus en erreur lisible (pas un 500).
"""
import csv
import io
import re
from collections import Counter, namedtuple
from contextlib import contextmanager

from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models import Count, IntegerField, OuterRef, Subquery
from django.db.models.functions import Coalesce

from .models import Plan, Ticket, WiFiZone

# Plus grand entier accepté par une colonne PositiveIntegerField sous PostgreSQL.
# SQLite (développement) accepte bien plus : sans cette borne explicite, une
# valeur démesurée passerait en développement puis ferait une erreur 500 en
# production.
MAX_INTEGER = 2_147_483_647


# ─── Erreurs métier ───────────────────────────────────────────────────────

class CatalogError(Exception):
    """
    Erreur métier du catalogue, avec un message destiné à l'exploitant.

    `extra` permet de joindre des détails à la réponse (par exemple la liste des
    lignes en erreur d'un import) sans que le service connaisse HTTP.
    """

    def __init__(self, message, extra=None):
        super().__init__(message)
        self.message = message
        self.extra = extra or {}


class DuplicateError(CatalogError):
    """L'élément existe déjà (nom, durée, code ou identifiant déjà pris)."""


class NotEditableError(CatalogError):
    """L'état actuel de l'élément interdit l'opération demandée."""


@contextmanager
def _duplicates_as_error(message):
    """
    Exécute une écriture dans un point de sauvegarde : si la base refuse pour
    cause de doublon, l'écriture est annulée proprement (même sous PostgreSQL,
    où une erreur casserait sinon toute la transaction) et on lève DuplicateError.
    """
    try:
        with transaction.atomic():
            yield
    except IntegrityError:
        raise DuplicateError(message)


def _apply(instance, fields, duplicate_message):
    """Applique des champs à une instance et l'enregistre, sans toucher aux autres."""
    for name, value in fields.items():
        setattr(instance, name, value)
    if fields:
        with _duplicates_as_error(duplicate_message):
            instance.save(update_fields=list(fields))
    return instance


# ─── Lectures (avec compteurs calculés par la base) ───────────────────────

def _count_subquery(queryset):
    """
    Compte les lignes d'un queryset sous forme de sous-requête (0 s'il n'y en a pas).

    Pourquoi une sous-requête et non un Count() avec jointures : joindre à la
    fois les tarifs et les tickets multiplierait les lignes (5 tarifs x 5 000
    tickets = 25 000 lignes par zone). Ici, chaque compteur est indépendant.
    """
    counted = queryset.order_by().values("zone").annotate(n=Count("pk")).values("n")
    return Coalesce(Subquery(counted, output_field=IntegerField()), 0)


def zones_for(owner):
    """Les WiFi zones d'un exploitant, avec leur nombre de tarifs et de tickets vendables."""
    return WiFiZone.objects.filter(owner=owner).annotate(
        plans_count=_count_subquery(Plan.objects.filter(zone=OuterRef("pk"))),
        sellable_tickets=_count_subquery(
            Ticket.objects.sellable().filter(zone=OuterRef("pk"))
        ),
    )


def plans_for(zone):
    """Les tarifs d'une zone, avec le stock de tickets vendables de la même durée."""
    return Plan.objects.filter(zone=zone).annotate(
        stock=_count_subquery(
            Ticket.objects.sellable().filter(
                zone=OuterRef("zone"), duration=OuterRef("duration")
            )
        ),
    )


def tickets_for(zone):
    return Ticket.objects.filter(zone=zone)


def zone_stock(zone):
    """
    Le stock d'une zone, durée par durée, en une seule requête groupée.

    C'est ce qui permet à l'exploitant de voir les tickets « sans tarif » :
    un ticket dont la durée n'a aucun tarif n'est jamais proposé à l'achat.
    `en_vente` est exactement ce que la page d'achat proposera : les tickets
    vendables, à condition que le tarif de cette durée existe et soit actif.
    """
    plans = {plan.duration: plan for plan in zone.plans.all()}

    def empty_line(duration):
        return {
            "duration": duration,
            "available": 0,
            "inactive": 0,
            "reserved": 0,
            "sold": 0,
        }

    lines = {duration: empty_line(duration) for duration in plans}

    rows = (
        Ticket.objects.filter(zone=zone)
        .order_by()
        .values("duration", "status", "is_active")
        .annotate(n=Count("pk"))
    )
    for row in rows:
        line = lines.setdefault(row["duration"], empty_line(row["duration"]))
        if row["status"] == Ticket.Status.AVAILABLE:
            key = "available" if row["is_active"] else "inactive"
        elif row["status"] == Ticket.Status.RESERVED:
            key = "reserved"
        else:
            key = "sold"
        line[key] += row["n"]

    result = []
    for duration in sorted(lines):
        line = lines[duration]
        plan = plans.get(duration)
        line["without_plan"] = plan is None
        line["plan"] = (
            None
            if plan is None
            else {
                "id": plan.pk,
                "name": plan.name,
                "price": plan.price,
                "is_active": plan.is_active,
            }
        )
        line["on_sale"] = line["available"] if plan is not None and plan.is_active else 0
        result.append(line)
    return result


# ─── WiFi zones ───────────────────────────────────────────────────────────

ZONE_DUPLICATE = "Vous avez déjà une WiFi zone de ce nom."


def create_zone(owner, name, city, area, is_active=True):
    with _duplicates_as_error(ZONE_DUPLICATE):
        return WiFiZone.objects.create(
            owner=owner, name=name, city=city, area=area, is_active=is_active
        )


def update_zone(zone, **fields):
    return _apply(zone, fields, ZONE_DUPLICATE)


def delete_zone(zone):
    """
    Supprime une zone, avec ses tarifs et ses tickets (y compris les vendus).

    Les commandes (phase 4) garderont une copie du nom de la zone, du tarif,
    du prix et du code livré : elles ne dépendent pas de cette suppression.
    Retourne ce qui a été supprimé, pour que l'exploitant voie l'ampleur.
    """
    with transaction.atomic():
        tickets = zone.tickets.select_for_update()
        if tickets.filter(status=Ticket.Status.RESERVED).exists():
            raise NotEditableError(
                "Un client est en train de payer un ticket de cette zone. "
                "Désactivez la zone, puis réessayez dans quelques minutes."
            )
        deleted = {"plans": zone.plans.count(), "tickets": zone.tickets.count()}
        _forget_order_links(zone.tickets.all())
        zone.delete()
    return deleted


def _forget_order_links(tickets):
    """
    Retire le lien technique entre des tickets et leurs anciennes commandes, qui
    empêcherait leur suppression. Le code livré reste dans le cahier de compte.
    """
    OrderTicket = apps.get_model("sales", "OrderTicket")
    OrderTicket.objects.filter(ticket__in=tickets).delete()


# ─── Tarifs ───────────────────────────────────────────────────────────────

PLAN_DUPLICATE = (
    "Un tarif de même nom ou de même durée existe déjà dans cette WiFi zone."
)


def create_plan(zone, name, duration, price, is_active=True):
    with _duplicates_as_error(PLAN_DUPLICATE):
        return Plan.objects.create(
            zone=zone,
            name=name,
            duration=duration,
            price=price,
            is_active=is_active,
        )


def update_plan(plan, **fields):
    return _apply(plan, fields, PLAN_DUPLICATE)


def delete_plan(plan):
    """
    Supprime un tarif. Les tickets de cette durée restent en base mais n'ont
    plus de prix : ils sont invendables tant qu'un tarif n'est pas recréé
    (règle acceptée, visible via zone_stock).
    """
    plan.delete()


# ─── Tickets ──────────────────────────────────────────────────────────────

TICKET_LOCKED = (
    "Un ticket réservé ou vendu est figé : il peut seulement être retiré de la vente."
)


def find_ticket_duplicate(zone, username, exclude_pk=None):
    """
    Dit si un autre ticket de la zone porte déjà cet identifiant, selon la règle
    de la base : (zone, identifiant) est unique.
    """
    found = Ticket.objects.filter(zone=zone, username=username)
    if exclude_pk is not None:
        found = found.exclude(pk=exclude_pk)
    return found.exists()


def check_ticket_editable(ticket, fields):
    """
    Un ticket disponible est librement modifiable. Un ticket réservé ou vendu
    est lié à un paiement, en cours ou passé : seul `is_active` peut changer.
    Un champ renvoyé avec sa valeur actuelle n'est pas une modification (un PUT
    complet doit passer).
    """
    if ticket.status == Ticket.Status.AVAILABLE:
        return
    changed = {
        name for name, value in fields.items() if getattr(ticket, name) != value
    }
    if changed - {"is_active"}:
        raise NotEditableError(TICKET_LOCKED)


TICKET_USERNAME_REQUIRED = "L'identifiant du ticket est obligatoire."
TICKET_CODE_REQUIRED = "Le code du ticket est obligatoire."

# Longueurs lues sur le model : PostgreSQL refuse un texte trop long (SQLite non),
# et son refus n'est pas un doublon mais une autre erreur, qui ferait un 500.
TICKET_USERNAME_MAX = Ticket._meta.get_field("username").max_length
TICKET_CODE_MAX = Ticket._meta.get_field("code").max_length


def clean_ticket_identity(code, username):
    """
    La règle d'identité d'un ticket, définie ici une seule fois : un ticket a
    toujours un identifiant ET un code, jamais l'un sans l'autre.

    La base refuse déjà un ticket incomplet (colonne obligatoire et contraintes
    ticket_username_not_blank / ticket_code_not_blank). Cette fonction sert à
    refuser AVANT, avec un message clair pour l'exploitant, et à contrôler les
    longueurs (PostgreSQL refuse un texte trop long par une autre erreur que
    les doublons). Pour un ticket où identifiant et mot de passe sont
    identiques, on renseigne simplement la même valeur dans les deux champs.

    Retourne (code, identifiant) nettoyés, ou lève CatalogError.
    """
    username = (username or "").strip()
    code = (code or "").strip()
    if not username:
        raise CatalogError(TICKET_USERNAME_REQUIRED)
    if not code:
        raise CatalogError(TICKET_CODE_REQUIRED)
    if len(username) > TICKET_USERNAME_MAX:
        raise CatalogError(
            f"L'identifiant du ticket est trop long ({TICKET_USERNAME_MAX} caractères au maximum)."
        )
    if len(code) > TICKET_CODE_MAX:
        raise CatalogError(
            f"Le code du ticket est trop long ({TICKET_CODE_MAX} caractères au maximum)."
        )
    return code, username


def create_ticket(zone, code, duration, username, is_active=True):
    code, username = clean_ticket_identity(code, username)
    with _duplicates_as_error("Ce ticket existe déjà dans cette WiFi zone."):
        return Ticket.objects.create(
            zone=zone,
            code=code,
            username=username,
            duration=duration,
            is_active=is_active,
        )


def update_ticket(ticket, **fields):
    """
    Modifie un ticket, en reverrouillant la ligne avant de décider.

    Pourquoi : entre le moment où la vue lit le ticket et celui où on écrit,
    un client a pu le réserver (phase 4). Sans verrou, on modifierait un
    ticket devenu intouchable.
    """
    with transaction.atomic():
        locked = Ticket.objects.select_for_update().get(pk=ticket.pk)
        check_ticket_editable(locked, fields)
        if "code" in fields or "username" in fields:
            # On contrôle le résultat final, même si un seul des deux champs
            # est modifié, et on le nettoie (espaces).
            code, username = clean_ticket_identity(
                fields.get("code", locked.code),
                fields.get("username", locked.username),
            )
            fields = {**fields, "code": code, "username": username}
        return _apply(locked, fields, "Ce ticket existe déjà dans cette WiFi zone.")


def delete_ticket(ticket):
    """
    Supprime un ticket disponible. Un ticket réservé ou vendu est refusé.
    """
    with transaction.atomic():
        # Verrou : aucune commande ne peut réserver ce ticket pendant la suppression.
        locked = (
            Ticket.objects.select_for_update()
            .filter(pk=ticket.pk, status=Ticket.Status.AVAILABLE)
            .first()
        )
        if locked is None:
            raise NotEditableError(
                "Un ticket réservé ou vendu ne peut pas être supprimé."
            )
        _forget_order_links([locked])
        locked.delete()


# ─── Import de tickets (export CSV de Mikhmon) ────────────────────────────
#
# Deux étapes volontairement séparées : lire le fichier (propre au format de
# Mikhmon) puis ajouter les tickets (indépendant de tout format). Un autre
# routeur n'aura qu'à fournir sa propre étape de lecture.

IMPORT_MAX_BYTES = 1_000_000
IMPORT_MAX_ROWS = 5_000
IMPORT_MAX_REPORTED_ERRORS = 100
IMPORT_RACE = (
    "Un autre ajout a modifié cette WiFi zone pendant l'import : "
    "rien n'a été importé, veuillez réessayer."
)

# Lecture en une requête par paquet : une liste IN trop longue dépasserait la
# limite de paramètres de certaines bases.
_LOOKUP_CHUNK = 500

TicketRow = namedtuple("TicketRow", "line username code duration")

_DURATION_MINUTES = {"w": 7 * 24 * 60, "d": 24 * 60, "h": 60, "m": 1}
_DURATION_FORMAT = re.compile(r"(?:\d+[wdhm])+")
_DURATION_PART = re.compile(r"(\d+)([wdhm])")


def parse_duration_minutes(value):
    """
    Convertit une durée de routeur (« 12h », « 1d », « 1d12h », « 30m ») en minutes.

    Unités acceptées : w (semaine), d (jour), h (heure), m (minute), combinables
    une fois chacune. Tout autre format est refusé plutôt que deviné : une
    durée fausse ferait vendre au client autre chose que ce qu'il a payé.
    """
    text = (value or "").strip().lower()
    if not text:
        raise CatalogError("Durée manquante.")
    if not _DURATION_FORMAT.fullmatch(text):
        raise CatalogError(
            f"Durée illisible : « {(value or '').strip()[:30]} ». "
            "Formats acceptés : 30m, 12h, 1d, 1w, 1d12h."
        )
    parts = _DURATION_PART.findall(text)
    units = [unit for _, unit in parts]
    if len(set(units)) != len(units):
        raise CatalogError(f"Durée illisible : « {text[:30]} » (une unité est répétée).")
    total = sum(int(number) * _DURATION_MINUTES[unit] for number, unit in parts)
    if total <= 0:
        raise CatalogError("La durée doit être supérieure à zéro.")
    if total > MAX_INTEGER:
        raise CatalogError("Durée trop grande.")
    return total


def parse_mikhmon_export(content):
    """
    Lit le contenu (octets) d'un export CSV de Mikhmon et retourne la liste des
    tickets à créer, sans rien écrire en base.

    Colonnes exigées : Username, Password, Time Limit. Data Limit est lue pour
    refuser un ticket limité en volume (nos tarifs ne parlent que de durée) ;
    les autres colonnes (Profile, Comment) sont ignorées.

    Tout ou rien : si une seule ligne est en erreur, on lève une CatalogError
    qui les liste TOUTES (numéro de ligne et raison), pour que l'exploitant
    corrige son fichier en une seule fois.
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CatalogError("Le fichier doit être enregistré en UTF-8.")

    # Excel en français enregistre avec des points-virgules.
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)

    header = None
    for row in reader:
        if any(cell.strip() for cell in row):
            header = [cell.strip().lower() for cell in row]
            break
    if header is None:
        raise CatalogError("Le fichier est vide.")

    required = {"username": "Username", "password": "Password", "time limit": "Time Limit"}
    missing = [label for key, label in required.items() if key not in header]
    if missing:
        raise CatalogError("Colonnes manquantes : " + ", ".join(missing) + ".")
    at = {key: header.index(key) for key in required}
    data_limit_at = header.index("data limit") if "data limit" in header else None

    rows, errors, total = [], [], 0
    for raw in reader:
        if not any(cell.strip() for cell in raw):
            continue  # ligne vide (par exemple en fin de fichier)
        total += 1
        if total > IMPORT_MAX_ROWS:
            raise CatalogError(
                f"Le fichier dépasse {IMPORT_MAX_ROWS} lignes : "
                "découpez-le en plusieurs fichiers."
            )
        line = reader.line_num

        def cell(position):
            return raw[position].strip() if position < len(raw) else ""

        try:
            if len(raw) <= max(at.values()):
                raise CatalogError("Ligne incomplète.")
            code, username = clean_ticket_identity(cell(at["password"]), cell(at["username"]))
            minutes = parse_duration_minutes(cell(at["time limit"]))
            if data_limit_at is not None and cell(data_limit_at):
                raise CatalogError(
                    "Limite de volume non prise en charge : "
                    "seuls les tickets limités en durée sont acceptés."
                )
        except CatalogError as error:
            errors.append({"line": line, "message": error.message})
            continue
        rows.append(TicketRow(line, username, code, minutes))

    if errors:
        raise CatalogError(
            f"{len(errors)} ligne(s) en erreur : rien n'a été importé.",
            extra={
                "errors": errors[:IMPORT_MAX_REPORTED_ERRORS],
                "errors_count": len(errors),
            },
        )
    if not rows:
        raise CatalogError("Le fichier ne contient aucun ticket.")
    return rows


def _existing_usernames(zone, usernames):
    """Parmi ces identifiants, ceux qui existent déjà dans la zone (tout statut)."""
    usernames = list(usernames)
    found = set()
    for start in range(0, len(usernames), _LOOKUP_CHUNK):
        chunk = usernames[start:start + _LOOKUP_CHUNK]
        found.update(
            Ticket.objects.filter(zone=zone, username__in=chunk)
            .order_by()
            .values_list("username", flat=True)
        )
    return found


def add_tickets(zone, rows):
    """
    Ajoute des tickets (liste de TicketRow) à une zone, en une seule opération.

    Doublon = même identifiant dans la zone, la règle d'unicité de la base. Un
    ticket déjà présent n'est JAMAIS modifié, quel que soit son statut : un
    ticket vendu qui réapparaît dans un nouvel export ne redevient pas
    disponible. Les doublons sont ignorés et comptés, ce ne sont pas des erreurs.

    La vérification faite ici donne un compte rendu précis ; la garantie réelle
    reste celle de la base. Si un autre ajout passe entre-temps, la base refuse,
    l'insertion entière est annulée et on lève DuplicateError.

    Pourquoi bulk_create et non create_ticket en boucle : une requête par ticket
    serait lente pour des milliers de lignes. bulk_create contourne save() ; la
    normalisation (espaces, identité complète) est donc faite avant, à la lecture.
    """
    existing = _existing_usernames(zone, {row.username for row in rows})
    seen, to_create = set(), []
    already_in_zone = repeated_in_file = 0
    for row in rows:
        if row.username in existing:
            already_in_zone += 1
        elif row.username in seen:
            repeated_in_file += 1
        else:
            seen.add(row.username)
            to_create.append(row)

    if to_create:
        with _duplicates_as_error(IMPORT_RACE):
            Ticket.objects.bulk_create(
                [
                    Ticket(
                        zone=zone,
                        code=row.code,
                        username=row.username,
                        duration=row.duration,
                    )
                    for row in to_create
                ],
                batch_size=500,
            )

    plan_durations = set(zone.plans.values_list("duration", flat=True))
    counts = Counter(row.duration for row in to_create)
    return {
        "total": len(rows),
        "imported": len(to_create),
        "duplicates": {
            "already_in_zone": already_in_zone,
            "repeated_in_file": repeated_in_file,
        },
        # Un ticket dont la durée n'a pas de tarif est importé mais invendable.
        "by_duration": [
            {
                "duration": duration,
                "count": counts[duration],
                "without_plan": duration not in plan_durations,
            }
            for duration in sorted(counts)
        ],
    }


def import_tickets(zone, content):
    """Lit un export Mikhmon (octets) puis ajoute ses tickets à la zone."""
    return add_tickets(zone, parse_mikhmon_export(content))
