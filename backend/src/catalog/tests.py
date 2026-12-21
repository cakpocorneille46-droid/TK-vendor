from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.forms import modelform_factory
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from accounts.tests import BaseAPITestCase
from catalog import services
from catalog.models import Plan, Ticket, WifiZone

ZONES = "/api/v1/catalog/zones/"


def zone_url(zone, suffix=""):
    return f"{ZONES}{zone.public_id}/{suffix}"


def make_ticket(zone, code="CODE1", duree=60, **extra):
    # Un ticket a toujours un identifiant : par défaut, le même que le code (mode
    # « voucher »). Passer username=... pour un autre identifiant, ou
    # username=None pour tester le refus d'un ticket incomplet.
    extra.setdefault("username", code)
    return Ticket.objects.create(zone=zone, code=code, duree_minutes=duree, **extra)


class CatalogTestCase(BaseAPITestCase):
    """Deux exploitants au profil complet ; le premier est connecté."""

    def setUp(self):
        super().setUp()
        self.owner = self.make_user("owner@test.com", complete=True)
        self.other = self.make_user("other@test.com", complete=True)
        self.authenticate(self.owner)
        self.zone = WifiZone.objects.create(owner=self.owner, nom="Maquis du coin")
        self.other_zone = WifiZone.objects.create(owner=self.other, nom="Cyber Plus")


# ─── Contraintes de la base ──────────────────────────────────────────────

class ModelConstraintTests(CatalogTestCase):
    def assert_db_refuses(self, func):
        with self.assertRaises(IntegrityError), transaction.atomic():
            func()

    def test_zone_public_id_is_generated_and_unique(self):
        self.assertEqual(len(self.zone.public_id), 8)
        self.assertNotEqual(self.zone.public_id, self.other_zone.public_id)

    def test_zone_name_unique_per_owner_case_insensitive(self):
        self.assert_db_refuses(lambda: WifiZone.objects.create(owner=self.owner, nom="MAQUIS DU COIN"))

    def test_zone_name_can_repeat_across_owners(self):
        WifiZone.objects.create(owner=self.other, nom="Maquis du coin")

    def test_plan_duration_unique_per_zone(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        self.assert_db_refuses(
            lambda: Plan.objects.create(zone=self.zone, nom="Une heure", duree_minutes=60, prix=200)
        )

    def test_plan_name_unique_per_zone_case_insensitive(self):
        Plan.objects.create(zone=self.zone, nom="Pass", duree_minutes=60, prix=100)
        self.assert_db_refuses(
            lambda: Plan.objects.create(zone=self.zone, nom="PASS", duree_minutes=120, prix=200)
        )

    def test_plan_same_duration_allowed_in_other_zone(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        Plan.objects.create(zone=self.other_zone, nom="1 heure", duree_minutes=60, prix=100)

    def test_plan_price_and_duration_must_be_positive(self):
        self.assert_db_refuses(lambda: Plan.objects.create(zone=self.zone, nom="a", duree_minutes=0, prix=100))
        self.assert_db_refuses(lambda: Plan.objects.create(zone=self.zone, nom="b", duree_minutes=60, prix=0))

    def test_voucher_ticket_is_unique_per_zone(self):
        make_ticket(self.zone, "ABC")
        self.assert_db_refuses(lambda: make_ticket(self.zone, "ABC", duree=120))

    def test_ticket_code_is_case_sensitive(self):
        make_ticket(self.zone, "abc")
        make_ticket(self.zone, "ABC")

    def test_ticket_username_unique_per_zone(self):
        make_ticket(self.zone, "pw1", username="user1")
        self.assert_db_refuses(lambda: make_ticket(self.zone, "pw2", username="user1"))

    def test_same_code_allowed_with_different_usernames(self):
        make_ticket(self.zone, "pw", username="user1")
        make_ticket(self.zone, "pw", username="user2")

    def test_same_code_allowed_in_other_zone(self):
        make_ticket(self.zone, "ABC")
        make_ticket(self.other_zone, "ABC")

    def test_ticket_without_username_is_refused(self):
        for username in (None, "", "   "):
            self.assert_db_refuses(lambda: make_ticket(self.zone, "A", username=username))

    def test_ticket_without_code_is_refused(self):
        for code in ("", "   "):
            self.assert_db_refuses(lambda: make_ticket(self.zone, code, username="A"))

    def test_empty_values_are_refused_even_when_save_is_bypassed(self):
        for values in (
            {"code": "A", "username": ""},
            {"code": "", "username": "A"},
        ):
            self.assert_db_refuses(
                lambda: Ticket.objects.bulk_create(
                    [Ticket(zone=self.zone, duree_minutes=60, **values)]
                )
            )

    def test_code_and_username_are_stripped_on_save(self):
        ticket = make_ticket(self.zone, "  ABC  ", username="  user  ")
        self.assertEqual((ticket.code, ticket.username), ("ABC", "user"))

    def test_sold_ticket_requires_delivery_date(self):
        self.assert_db_refuses(lambda: make_ticket(self.zone, "S1", statut=Ticket.Statut.VENDU))

    def test_unsold_ticket_cannot_have_delivery_date(self):
        self.assert_db_refuses(lambda: make_ticket(self.zone, "S2", delivered_at=timezone.now()))
        self.assert_db_refuses(
            lambda: make_ticket(self.zone, "S3", statut=Ticket.Statut.RESERVE, delivered_at=timezone.now())
        )

    def test_sold_ticket_with_delivery_date_is_valid(self):
        make_ticket(self.zone, "S4", statut=Ticket.Statut.VENDU, delivered_at=timezone.now())

    def test_ticket_duration_must_be_positive(self):
        self.assert_db_refuses(lambda: make_ticket(self.zone, "Z", duree=0))

    def test_deleting_zone_deletes_plans_and_tickets(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        make_ticket(self.zone, "A")
        self.zone.delete()
        self.assertFalse(Plan.objects.filter(nom="1 heure").exists())
        self.assertFalse(Ticket.objects.filter(code="A").exists())

    def test_sellable_means_active_and_available(self):
        ok = make_ticket(self.zone, "OK")
        make_ticket(self.zone, "INACTIF", is_active=False)
        make_ticket(self.zone, "RESERVE", statut=Ticket.Statut.RESERVE)
        make_ticket(self.zone, "VENDU", statut=Ticket.Statut.VENDU, delivered_at=timezone.now())
        self.assertEqual(list(Ticket.objects.sellable()), [ok])


# ─── Services (appelés sans HTTP, comme le feront l'import et les commandes) ─

class ServiceTests(CatalogTestCase):
    def test_create_ticket_duplicate_raises_duplicate_error(self):
        services.create_ticket(self.zone, code="A", duree_minutes=60, username="A")
        with self.assertRaises(services.DuplicateError):
            services.create_ticket(self.zone, code="A", duree_minutes=60, username="A")

    def test_create_ticket_requires_both_username_and_code(self):
        for code, username in (
            ("A", None), ("A", ""), ("A", "   "),
            (None, "A"), ("", "A"), ("   ", "A"),
        ):
            with self.assertRaises(services.CatalogError, msg=(code, username)):
                services.create_ticket(self.zone, code=code, duree_minutes=60, username=username)
        self.assertFalse(Ticket.objects.filter(zone=self.zone).exists())

    def test_create_ticket_strips_both_fields(self):
        ticket = services.create_ticket(self.zone, code="  pw ", duree_minutes=60, username=" user ")
        self.assertEqual((ticket.username, ticket.code), ("user", "pw"))

    def test_create_ticket_refuses_values_longer_than_the_columns(self):
        for code, username in (("A" * 65, "A"), ("A", "A" * 65)):
            with self.assertRaises(services.CatalogError):
                services.create_ticket(self.zone, code=code, duree_minutes=60, username=username)

    def test_update_ticket_cannot_remove_the_username(self):
        ticket = services.create_ticket(self.zone, code="A", duree_minutes=60, username="A")
        for blank in (None, "", "   "):
            with self.assertRaises(services.CatalogError):
                services.update_ticket(ticket, username=blank)
        ticket.refresh_from_db()
        self.assertEqual(ticket.username, "A")

    def test_update_ticket_code_alone_keeps_the_username(self):
        ticket = services.create_ticket(self.zone, code="A", duree_minutes=60, username="U")
        services.update_ticket(ticket, code="B")
        ticket.refresh_from_db()
        self.assertEqual((ticket.username, ticket.code), ("U", "B"))

    def test_duplicate_error_leaves_transaction_usable(self):
        services.create_zone(self.owner, "Zone 2", "Cotonou", "Akpakpa")
        with transaction.atomic():
            with self.assertRaises(services.DuplicateError):
                services.create_zone(self.owner, "zone 2", "Cotonou", "Akpakpa")
            # Sans point de sauvegarde, cette requête échouerait sous PostgreSQL.
            self.assertEqual(WifiZone.objects.filter(owner=self.owner).count(), 2)

    def test_delete_zone_reports_what_was_deleted(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        make_ticket(self.zone, "A")
        make_ticket(self.zone, "B")
        self.assertEqual(services.delete_zone(self.zone), {"plans": 1, "tickets": 2})

    def test_update_locked_ticket_changes_nothing(self):
        ticket = make_ticket(self.zone, "A", statut=Ticket.Statut.RESERVE, reserved_at=timezone.now())
        with self.assertRaises(services.NotEditableError):
            services.update_ticket(ticket, code="B")
        ticket.refresh_from_db()
        self.assertEqual(ticket.code, "A")

    def test_update_locked_ticket_can_be_deactivated(self):
        ticket = make_ticket(self.zone, "A", statut=Ticket.Statut.RESERVE, reserved_at=timezone.now())
        services.update_ticket(ticket, is_active=False)
        ticket.refresh_from_db()
        self.assertFalse(ticket.is_active)

    def test_update_checks_the_state_in_database_not_the_stale_object(self):
        # Le ticket est lu disponible, puis réservé par ailleurs avant l'écriture.
        stale = make_ticket(self.zone, "A")
        Ticket.objects.filter(pk=stale.pk).update(
            statut=Ticket.Statut.RESERVE, reserved_at=timezone.now()
        )
        with self.assertRaises(services.NotEditableError):
            services.update_ticket(stale, code="B")

    def test_delete_ticket_checks_the_state_in_database(self):
        stale = make_ticket(self.zone, "A")
        Ticket.objects.filter(pk=stale.pk).update(
            statut=Ticket.Statut.RESERVE, reserved_at=timezone.now()
        )
        with self.assertRaises(services.NotEditableError):
            services.delete_ticket(stale)
        self.assertTrue(Ticket.objects.filter(pk=stale.pk).exists())

    def test_zone_stock_breakdown_and_tickets_without_plan(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        Plan.objects.create(zone=self.zone, nom="Inactif", duree_minutes=120, prix=200, is_active=False)
        make_ticket(self.zone, "A", duree=60)
        make_ticket(self.zone, "B", duree=60)
        make_ticket(self.zone, "C", duree=60, is_active=False)
        make_ticket(self.zone, "D", duree=60, statut=Ticket.Statut.RESERVE, reserved_at=timezone.now())
        make_ticket(self.zone, "E", duree=60, statut=Ticket.Statut.VENDU, delivered_at=timezone.now())
        make_ticket(self.zone, "F", duree=120)
        make_ticket(self.zone, "G", duree=1440)  # aucun tarif de 1 jour

        by_duree = {line["duree_minutes"]: line for line in services.zone_stock(self.zone)}
        self.assertEqual(sorted(by_duree), [60, 120, 1440])

        heure = by_duree[60]
        self.assertEqual(
            (heure["disponibles"], heure["inactifs"], heure["reserves"], heure["vendus"], heure["en_vente"]),
            (2, 1, 1, 1, 2),
        )
        self.assertFalse(heure["sans_tarif"])
        self.assertEqual(heure["tarif"]["prix"], 100)

        # Tarif inactif : des tickets disponibles, mais rien n'est proposé à l'achat.
        self.assertEqual((by_duree[120]["disponibles"], by_duree[120]["en_vente"]), (1, 0))

        sans_tarif = by_duree[1440]
        self.assertTrue(sans_tarif["sans_tarif"])
        self.assertIsNone(sans_tarif["tarif"])
        self.assertEqual(sans_tarif["en_vente"], 0)

    def test_zone_stock_lists_plans_without_tickets(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        line = services.zone_stock(self.zone)[0]
        self.assertEqual((line["disponibles"], line["en_vente"]), (0, 0))


# ─── Accès ───────────────────────────────────────────────────────────────

class AccessTests(CatalogTestCase):
    def test_anonymous_is_refused_everywhere(self):
        self.client.credentials()
        for url in (ZONES, zone_url(self.zone), zone_url(self.zone, "plans/"), zone_url(self.zone, "tickets/")):
            self.assertEqual(self.client.get(url).status_code, 401, url)

    def test_unverified_email_is_refused(self):
        self.authenticate(self.make_user("nv@test.com", verified=False))
        response = self.client.get(ZONES)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["detail"].code, "email_not_verified")

    def test_incomplete_profile_is_refused(self):
        self.authenticate(self.make_user("inc@test.com", verified=True, complete=False))
        response = self.client.get(ZONES)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["detail"].code, "profile_incomplete")


# ─── WiFi zones ──────────────────────────────────────────────────────────

class ZoneAPITests(CatalogTestCase):
    def test_list_returns_only_own_zones(self):
        response = self.client.get(ZONES)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([z["nom"] for z in response.data], ["Maquis du coin"])

    def test_create_zone(self):
        response = self.client.post(ZONES, {"nom": "  Ma zone  ", "city": "Cotonou", "area": "Akpakpa"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["nom"], "Ma zone")
        self.assertTrue(response.data["is_active"])
        self.assertEqual(response.data["devise"], "XOF")
        self.assertEqual((response.data["plans_count"], response.data["tickets_vendables"]), (0, 0))
        zone = WifiZone.objects.get(public_id=response.data["public_id"])
        self.assertEqual(zone.owner, self.owner)

    def test_create_zone_with_city_and_area(self):
        response = self.client.post(
            ZONES,
            {"nom": "Ma zone", "city": "  Cotonou ", "area": "Akpakpa"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.data["city"], response.data["area"]), ("Cotonou", "Akpakpa"))

    def test_city_and_area_are_required(self):
        for payload in (
            {"nom": "Sans lieu"},
            {"nom": "Sans ville", "area": "Akpakpa"},
            {"nom": "Sans quartier", "city": "Cotonou"},
            {"nom": "Vides", "city": "   ", "area": "   "},
        ):
            response = self.client.post(ZONES, payload, format="json")
            self.assertEqual(response.status_code, 400, payload)
        self.assertEqual(WifiZone.objects.filter(owner=self.owner).count(), 1)

    def test_city_and_area_cannot_be_emptied_by_update(self):
        url = f"{ZONES}{self.zone.public_id}/"
        self.assertEqual(self.client.patch(url, {"city": ""}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(url, {"area": "  "}, format="json").status_code, 400)

    def test_city_and_area_can_be_updated(self):
        url = f"{ZONES}{self.zone.public_id}/"
        response = self.client.patch(url, {"city": "Porto-Novo", "area": "Ouando"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.zone.refresh_from_db()
        self.assertEqual((self.zone.city, self.zone.area), ("Porto-Novo", "Ouando"))

    def test_create_requires_name(self):
        self.assertEqual(self.client.post(ZONES, {}, format="json").status_code, 400)
        self.assertEqual(self.client.post(ZONES, {"nom": "   "}, format="json").status_code, 400)

    def test_duplicate_name_is_refused_case_insensitive(self):
        response = self.client.post(ZONES, {"nom": "maquis DU coin", "city": "Cotonou", "area": "Akpakpa"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("nom", response.data)

    def test_same_name_as_another_owner_is_allowed(self):
        response = self.client.post(ZONES, {"nom": "Cyber Plus", "city": "Cotonou", "area": "Akpakpa"}, format="json")
        self.assertEqual(response.status_code, 201)

    def test_owner_and_public_id_cannot_be_set_by_client(self):
        response = self.client.post(
            ZONES,
            {"nom": "Piratage", "city": "Cotonou", "area": "Akpakpa", "public_id": "AAAAAAAA", "owner": self.other.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotEqual(response.data["public_id"], "AAAAAAAA")
        self.assertEqual(WifiZone.objects.get(public_id=response.data["public_id"]).owner, self.owner)

    def test_rename_and_deactivate(self):
        response = self.client.patch(zone_url(self.zone), {"nom": "Nouveau nom", "is_active": False}, format="json")
        self.assertEqual(response.status_code, 200)
        self.zone.refresh_from_db()
        self.assertEqual((self.zone.nom, self.zone.is_active), ("Nouveau nom", False))

    def test_rename_to_own_current_name_is_allowed(self):
        response = self.client.put(zone_url(self.zone), {"nom": "Maquis du coin", "is_active": True}, format="json")
        self.assertEqual(response.status_code, 200)

    def test_public_id_cannot_be_changed(self):
        before = self.zone.public_id
        self.client.patch(zone_url(self.zone), {"public_id": "AAAAAAAA"}, format="json")
        self.zone.refresh_from_db()
        self.assertEqual(self.zone.public_id, before)

    def test_other_owners_zone_is_not_found(self):
        url = zone_url(self.other_zone)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.patch(url, {"nom": "X"}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(url + "?confirm=true").status_code, 404)
        self.assertEqual(self.client.get(zone_url(self.other_zone, "stock/")).status_code, 404)
        self.assertTrue(WifiZone.objects.filter(pk=self.other_zone.pk).exists())

    def test_unknown_or_malformed_identifier_is_not_found(self):
        self.assertEqual(self.client.get(ZONES + "AAAAAAAA/").status_code, 404)
        self.assertEqual(self.client.get(ZONES + "abc/").status_code, 404)

    def test_counters(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        Plan.objects.create(zone=self.zone, nom="2 heures", duree_minutes=120, prix=200)
        make_ticket(self.zone, "A")
        make_ticket(self.zone, "B")
        make_ticket(self.zone, "C", is_active=False)
        make_ticket(self.zone, "D", statut=Ticket.Statut.RESERVE, reserved_at=timezone.now())
        make_ticket(self.other_zone, "Z")
        data = self.client.get(zone_url(self.zone)).data
        self.assertEqual((data["plans_count"], data["tickets_vendables"]), (2, 2))

    def test_list_query_count_does_not_grow_with_the_number_of_zones(self):
        def count_queries():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get(ZONES).status_code, 200)
            return len(ctx)

        baseline = count_queries()
        for i in range(5):
            zone = WifiZone.objects.create(owner=self.owner, nom=f"Zone {i}")
            Plan.objects.create(zone=zone, nom="1 heure", duree_minutes=60, prix=100)
            make_ticket(zone, f"T{i}")
        self.assertEqual(count_queries(), baseline)

    def test_delete_requires_confirmation(self):
        make_ticket(self.zone, "A")
        response = self.client.delete(zone_url(self.zone))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["code"], "confirmation_required")
        self.assertTrue(WifiZone.objects.filter(pk=self.zone.pk).exists())
        self.assertEqual(self.client.delete(zone_url(self.zone) + "?confirm=oui").status_code, 400)

    def test_delete_with_confirmation_cascades_and_reports(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        make_ticket(self.zone, "A")
        make_ticket(self.zone, "B", statut=Ticket.Statut.VENDU, delivered_at=timezone.now())
        response = self.client.delete(zone_url(self.zone) + "?confirm=true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["deleted"], {"plans": 1, "tickets": 2})
        self.assertFalse(WifiZone.objects.filter(pk=self.zone.pk).exists())
        self.assertTrue(WifiZone.objects.filter(pk=self.other_zone.pk).exists())

    def test_stock_endpoint(self):
        Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        make_ticket(self.zone, "A", duree=60)
        make_ticket(self.zone, "B", duree=1440)
        response = self.client.get(zone_url(self.zone, "stock/"))
        self.assertEqual(response.status_code, 200)
        by_duree = {line["duree_minutes"]: line for line in response.data}
        self.assertEqual(by_duree[60]["en_vente"], 1)
        self.assertTrue(by_duree[1440]["sans_tarif"])


# ─── Tarifs ──────────────────────────────────────────────────────────────

class PlanAPITests(CatalogTestCase):
    def setUp(self):
        super().setUp()
        self.plans = zone_url(self.zone, "plans/")

    def create_plan(self, **overrides):
        payload = {"nom": "1 heure", "duree_minutes": 60, "prix": 200}
        payload.update(overrides)
        return self.client.post(self.plans, payload, format="json")

    def test_create_plan(self):
        response = self.create_plan()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["prix"], 200)
        self.assertEqual(response.data["stock"], 0)
        self.assertTrue(response.data["is_active"])

    def test_list_is_ordered_by_duration_and_has_stock(self):
        self.create_plan(nom="1 jour", duree_minutes=1440, prix=1000)
        self.create_plan()
        make_ticket(self.zone, "A", duree=60)
        make_ticket(self.zone, "B", duree=60)
        make_ticket(self.zone, "C", duree=60, is_active=False)
        make_ticket(self.zone, "D", duree=1440)
        data = self.client.get(self.plans).data
        self.assertEqual([p["duree_minutes"] for p in data], [60, 1440])
        self.assertEqual([p["stock"] for p in data], [2, 1])

    def test_duplicate_duration_is_refused(self):
        self.create_plan()
        response = self.create_plan(nom="Une heure")
        self.assertEqual(response.status_code, 400)
        self.assertIn("duree_minutes", response.data)

    def test_duplicate_name_is_refused_case_insensitive(self):
        self.create_plan()
        response = self.create_plan(nom="1 HEURE", duree_minutes=120)
        self.assertEqual(response.status_code, 400)
        self.assertIn("nom", response.data)

    def test_same_duration_in_another_zone_is_allowed(self):
        self.create_plan()
        other = WifiZone.objects.create(owner=self.owner, nom="Autre zone")
        response = self.client.post(
            zone_url(other, "plans/"), {"nom": "1 heure", "duree_minutes": 60, "prix": 200}, format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_invalid_values_are_refused(self):
        for overrides in (
            {"prix": 0},
            {"prix": -5},
            {"duree_minutes": 0},
            {"prix": 2.5},
            {"nom": ""},
            {"prix": 10**12},
            {"duree_minutes": 10**12},
        ):
            self.assertEqual(self.create_plan(**overrides).status_code, 400, overrides)

    def test_missing_fields_are_refused(self):
        self.assertEqual(self.client.post(self.plans, {"nom": "x"}, format="json").status_code, 400)

    def test_update_price_and_deactivate(self):
        plan_id = self.create_plan().data["id"]
        response = self.client.patch(self.plans + f"{plan_id}/", {"prix": 300, "is_active": False}, format="json")
        self.assertEqual(response.status_code, 200)
        plan = Plan.objects.get(pk=plan_id)
        self.assertEqual((plan.prix, plan.is_active), (300, False))

    def test_update_to_own_values_is_allowed(self):
        plan_id = self.create_plan().data["id"]
        response = self.client.put(
            self.plans + f"{plan_id}/", {"nom": "1 heure", "duree_minutes": 60, "prix": 250}, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_update_duration_to_an_existing_one_is_refused(self):
        self.create_plan()
        other_id = self.create_plan(nom="2 heures", duree_minutes=120).data["id"]
        response = self.client.patch(self.plans + f"{other_id}/", {"duree_minutes": 60}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_zone_cannot_be_changed_through_a_plan(self):
        plan_id = self.create_plan().data["id"]
        self.client.patch(self.plans + f"{plan_id}/", {"zone": self.other_zone.pk}, format="json")
        self.assertEqual(Plan.objects.get(pk=plan_id).zone, self.zone)

    def test_delete_plan_keeps_tickets_which_become_unsellable(self):
        plan_id = self.create_plan().data["id"]
        make_ticket(self.zone, "A", duree=60)
        self.assertEqual(self.client.delete(self.plans + f"{plan_id}/").status_code, 204)
        self.assertEqual(Ticket.objects.filter(zone=self.zone).count(), 1)
        line = self.client.get(zone_url(self.zone, "stock/")).data[0]
        self.assertTrue(line["sans_tarif"])
        self.assertEqual(line["en_vente"], 0)

    def test_other_owners_zone_and_plans_are_not_reachable(self):
        foreign = Plan.objects.create(zone=self.other_zone, nom="1 heure", duree_minutes=60, prix=100)
        foreign_plans = zone_url(self.other_zone, "plans/")
        self.assertEqual(self.client.get(foreign_plans).status_code, 404)
        self.assertEqual(self.client.post(foreign_plans, {"nom": "x", "duree_minutes": 5, "prix": 5}, format="json").status_code, 404)
        self.assertEqual(self.client.delete(foreign_plans + f"{foreign.pk}/").status_code, 404)
        self.assertTrue(Plan.objects.filter(pk=foreign.pk).exists())

    def test_plan_of_another_zone_is_not_reachable_through_my_zone(self):
        mine = Plan.objects.create(zone=self.zone, nom="1 heure", duree_minutes=60, prix=100)
        other_mine = WifiZone.objects.create(owner=self.owner, nom="Autre zone")
        self.assertEqual(self.client.get(zone_url(other_mine, f"plans/{mine.pk}/")).status_code, 404)


# ─── Tickets ─────────────────────────────────────────────────────────────

class TicketAPITests(CatalogTestCase):
    def setUp(self):
        super().setUp()
        self.tickets = zone_url(self.zone, "tickets/")

    def create_ticket(self, **overrides):
        payload = {"code": "ABC123", "username": "ABC123", "duree_minutes": 60}
        payload.update(overrides)
        return self.client.post(self.tickets, payload, format="json")

    def test_create_ticket(self):
        response = self.create_ticket()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["statut"], "disponible")
        self.assertTrue(response.data["is_active"])
        self.assertEqual(response.data["username"], "ABC123")
        self.assertIsNone(response.data["delivered_at"])

    def test_code_and_duration_are_required(self):
        self.assertEqual(self.client.post(self.tickets, {"duree_minutes": 60}, format="json").status_code, 400)
        self.assertEqual(self.client.post(self.tickets, {"code": "A"}, format="json").status_code, 400)
        self.assertEqual(self.create_ticket(code="   ").status_code, 400)
        self.assertEqual(self.create_ticket(code="A", duree_minutes=0).status_code, 400)
        self.assertEqual(self.create_ticket(code="A", duree_minutes=10**12).status_code, 400)

    def test_username_is_required(self):
        missing = self.client.post(self.tickets, {"code": "A", "duree_minutes": 60}, format="json")
        self.assertEqual(missing.status_code, 400)
        self.assertIn("username", missing.data)
        for blank in ("", "   ", None):
            response = self.create_ticket(code="A", username=blank)
            self.assertEqual(response.status_code, 400, blank)
            self.assertIn("username", response.data)
        self.assertFalse(Ticket.objects.filter(zone=self.zone).exists())

    def test_username_and_code_are_stripped(self):
        response = self.create_ticket(code="  pw ", username="  user ")
        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.data["username"], response.data["code"]), ("user", "pw"))

    def test_too_long_username_or_code_is_refused(self):
        self.assertEqual(self.create_ticket(code="A", username="U" * 65).status_code, 400)
        self.assertEqual(self.create_ticket(code="C" * 65, username="U").status_code, 400)

    def test_duplicate_username_with_same_code_is_refused(self):
        self.create_ticket()
        response = self.create_ticket(duree_minutes=120)
        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.data)

    def test_duplicate_username_is_refused(self):
        self.create_ticket(code="pw1", username="user1")
        response = self.create_ticket(code="pw2", username="user1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.data)

    def test_same_code_with_different_usernames_is_allowed(self):
        self.assertEqual(self.create_ticket(code="pw", username="user1").status_code, 201)
        self.assertEqual(self.create_ticket(code="pw", username="user2").status_code, 201)

    def test_same_code_in_another_zone_is_allowed(self):
        make_ticket(self.other_zone, "ABC123")
        self.assertEqual(self.create_ticket().status_code, 201)

    def test_status_and_dates_cannot_be_set_by_client(self):
        response = self.create_ticket(
            statut="vendu", delivered_at="2026-01-01T00:00:00Z", reserved_at="2026-01-01T00:00:00Z"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["statut"], "disponible")
        self.assertIsNone(response.data["delivered_at"])
        self.assertIsNone(response.data["reserved_at"])

    def test_zone_cannot_be_chosen_by_client(self):
        response = self.create_ticket(zone=self.other_zone.pk)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Ticket.objects.get(pk=response.data["id"]).zone, self.zone)

    def test_update_available_ticket(self):
        ticket_id = self.create_ticket().data["id"]
        response = self.client.patch(
            self.tickets + f"{ticket_id}/", {"code": "NEW", "duree_minutes": 120, "is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        ticket = Ticket.objects.get(pk=ticket_id)
        self.assertEqual((ticket.code, ticket.duree_minutes, ticket.is_active), ("NEW", 120, False))

    def test_update_to_a_taken_username_is_refused(self):
        self.create_ticket(code="A", username="A")
        other_id = self.create_ticket(code="B", username="B").data["id"]
        response = self.client.patch(self.tickets + f"{other_id}/", {"username": "A"}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.data)

    def test_username_cannot_be_emptied_by_update(self):
        ticket_id = self.create_ticket(code="A", username="A").data["id"]
        url = self.tickets + f"{ticket_id}/"
        for blank in ("", "   ", None):
            self.assertEqual(self.client.patch(url, {"username": blank}, format="json").status_code, 400, blank)
        # Un PUT complet doit lui aussi renvoyer l'identifiant.
        put = self.client.put(url, {"code": "A", "duree_minutes": 60}, format="json")
        self.assertEqual(put.status_code, 400)
        self.assertEqual(Ticket.objects.get(pk=ticket_id).username, "A")

    def test_status_cannot_be_changed_through_update(self):
        ticket_id = self.create_ticket().data["id"]
        self.client.patch(self.tickets + f"{ticket_id}/", {"statut": "vendu"}, format="json")
        self.assertEqual(Ticket.objects.get(pk=ticket_id).statut, "disponible")

    def test_reserved_ticket_is_frozen_except_is_active(self):
        ticket = make_ticket(self.zone, "R", statut=Ticket.Statut.RESERVE, reserved_at=timezone.now())
        url = self.tickets + f"{ticket.pk}/"
        for payload in ({"code": "X"}, {"duree_minutes": 5}, {"username": "u"}):
            self.assertEqual(self.client.patch(url, payload, format="json").status_code, 409, payload)
        ticket.refresh_from_db()
        self.assertEqual((ticket.code, ticket.duree_minutes, ticket.username), ("R", 60, "R"))
        self.assertEqual(self.client.patch(url, {"is_active": False}, format="json").status_code, 200)

    def test_sold_ticket_is_frozen_except_is_active(self):
        ticket = make_ticket(self.zone, "S", statut=Ticket.Statut.VENDU, delivered_at=timezone.now())
        url = self.tickets + f"{ticket.pk}/"
        self.assertEqual(self.client.patch(url, {"code": "X"}, format="json").status_code, 409)
        self.assertEqual(self.client.patch(url, {"is_active": False}, format="json").status_code, 200)

    def test_full_put_with_unchanged_values_on_a_locked_ticket_is_accepted(self):
        ticket = make_ticket(self.zone, "S", username="S", statut=Ticket.Statut.VENDU, delivered_at=timezone.now())
        response = self.client.put(
            self.tickets + f"{ticket.pk}/",
            {"code": "S", "username": "S", "duree_minutes": 60, "is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

    def test_delete_available_ticket(self):
        ticket_id = self.create_ticket().data["id"]
        self.assertEqual(self.client.delete(self.tickets + f"{ticket_id}/").status_code, 204)
        self.assertFalse(Ticket.objects.filter(pk=ticket_id).exists())

    def test_delete_reserved_or_sold_ticket_is_refused(self):
        reserved = make_ticket(self.zone, "R", statut=Ticket.Statut.RESERVE, reserved_at=timezone.now())
        sold = make_ticket(self.zone, "S", statut=Ticket.Statut.VENDU, delivered_at=timezone.now())
        for ticket in (reserved, sold):
            self.assertEqual(self.client.delete(self.tickets + f"{ticket.pk}/").status_code, 409)
            self.assertTrue(Ticket.objects.filter(pk=ticket.pk).exists())

    def test_other_owners_tickets_are_not_reachable(self):
        foreign = make_ticket(self.other_zone, "F")
        foreign_tickets = zone_url(self.other_zone, "tickets/")
        self.assertEqual(self.client.get(foreign_tickets).status_code, 404)
        self.assertEqual(self.client.post(foreign_tickets, {"code": "x", "duree_minutes": 5}, format="json").status_code, 404)
        self.assertEqual(self.client.get(foreign_tickets + f"{foreign.pk}/").status_code, 404)
        self.assertEqual(self.client.delete(foreign_tickets + f"{foreign.pk}/").status_code, 404)
        self.assertTrue(Ticket.objects.filter(pk=foreign.pk).exists())

    def test_ticket_of_another_zone_is_not_reachable_through_my_zone(self):
        foreign = make_ticket(self.other_zone, "F")
        self.assertEqual(self.client.get(self.tickets + f"{foreign.pk}/").status_code, 404)

    # Liste : pagination, filtres, recherche, tri

    def fill(self, count):
        Ticket.objects.bulk_create(
            [
                Ticket(zone=self.zone, code=f"T{i:04d}", username=f"T{i:04d}", duree_minutes=60)
                for i in range(count)
            ]
        )

    def test_list_is_paginated(self):
        self.fill(120)
        data = self.client.get(self.tickets).data
        self.assertEqual((data["count"], len(data["results"])), (120, 50))
        self.assertIsNotNone(data["next"])
        data = self.client.get(self.tickets + "?page_size=500").data
        self.assertEqual(len(data["results"]), 120)  # 500 est plafonné à 200, tout tient
        data = self.client.get(self.tickets + "?page_size=10").data
        self.assertEqual(len(data["results"]), 10)

    def test_page_size_is_capped(self):
        self.fill(250)
        self.assertEqual(len(self.client.get(self.tickets + "?page_size=1000").data["results"]), 200)

    def test_list_only_contains_this_zones_tickets(self):
        make_ticket(self.zone, "MINE")
        make_ticket(self.other_zone, "THEIRS")
        codes = [t["code"] for t in self.client.get(self.tickets).data["results"]]
        self.assertEqual(codes, ["MINE"])

    def test_filters(self):
        make_ticket(self.zone, "A", duree=60)
        make_ticket(self.zone, "B", duree=120)
        make_ticket(self.zone, "C", duree=60, is_active=False)
        make_ticket(self.zone, "D", duree=60, statut=Ticket.Statut.RESERVE, reserved_at=timezone.now())

        def codes(query):
            results = self.client.get(self.tickets + query).data["results"]
            return sorted(t["code"] for t in results)

        self.assertEqual(codes("?duree_minutes=60"), ["A", "C", "D"])
        self.assertEqual(codes("?statut=reserve"), ["D"])
        self.assertEqual(codes("?is_active=false"), ["C"])
        self.assertEqual(codes("?duree_minutes=60&is_active=true&statut=disponible"), ["A"])

    def test_invalid_filter_value_is_refused(self):
        self.assertEqual(self.client.get(self.tickets + "?statut=nimporte").status_code, 400)
        self.assertEqual(self.client.get(self.tickets + "?duree_minutes=abc").status_code, 400)

    def test_search_on_code_and_username(self):
        make_ticket(self.zone, "ALPHA1")
        make_ticket(self.zone, "pw", username="bravo")
        make_ticket(self.zone, "CHARLIE")
        self.assertEqual([t["code"] for t in self.client.get(self.tickets + "?search=alph").data["results"]], ["ALPHA1"])
        self.assertEqual([t["code"] for t in self.client.get(self.tickets + "?search=brav").data["results"]], ["pw"])

    def test_ordering(self):
        make_ticket(self.zone, "A", duree=120)
        make_ticket(self.zone, "B", duree=60)
        asc = [t["code"] for t in self.client.get(self.tickets + "?ordering=duree_minutes").data["results"]]
        desc = [t["code"] for t in self.client.get(self.tickets + "?ordering=-duree_minutes").data["results"]]
        self.assertEqual((asc, desc), (["B", "A"], ["A", "B"]))


# ─── Formulaire de ticket (celui de l'administration) ────────────────────

class TicketFormTests(CatalogTestCase):
    """L'administration utilise le formulaire du model : il doit exiger les deux champs."""

    def form(self, **overrides):
        data = {
            "zone": self.zone.pk,
            "code": "A",
            "username": "A",
            "duree_minutes": 60,
            "statut": "disponible",
            "is_active": True,
        }
        data.update(overrides)
        form_class = modelform_factory(Ticket, fields=list(data))
        return form_class(data=data)

    def test_username_is_required(self):
        for blank in ("", "   "):
            form = self.form(username=blank)
            self.assertFalse(form.is_valid(), blank)
            self.assertIn("username", form.errors)

    def test_code_is_required(self):
        form = self.form(code="")
        self.assertFalse(form.is_valid())
        self.assertIn("code", form.errors)

    def test_complete_ticket_is_valid(self):
        self.assertTrue(self.form().is_valid())


# ─── Import : lecture des durées et du fichier (sans base de données) ────

class ParseDurationTests(SimpleTestCase):
    def test_valid_durations(self):
        expected = {
            "30m": 30, "1h": 60, "12h": 720, "1d": 1440, "1w": 10080,
            "1d12h": 2160, "1h30m": 90, "2H": 120, "  12h  ": 720,
        }
        for text, minutes in expected.items():
            self.assertEqual(services.parse_duration_minutes(text), minutes, text)

    def test_invalid_durations_are_refused_not_guessed(self):
        for text in (
            "", "   ", "abc", "12", "0h", "0m", "1h1h", "1.5h", "-1h",
            "10s", "00:30:00", "h", "1 h", "99999999999w", None,
        ):
            with self.assertRaises(services.CatalogError, msg=text):
                services.parse_duration_minutes(text)


class ParseMikhmonExportTests(SimpleTestCase):
    def test_real_export_format_without_final_newline(self):
        content = (
            "Username,Password,Profile,Time Limit,Data Limit,Comment\n"
            "A0vd79,A0vd79,12-Heures-ONLINE,12h,,vc-166-10.11.26-12-Heures-ONLINE\n"
            "A0zg74,A0zg74,12-Heures-ONLINE,12h,,vc-166-10.11.26-12-Heures-ONLINE"
        ).encode()
        self.assertEqual(
            services.parse_mikhmon_export(content),
            [
                services.TicketRow(2, "A0vd79", "A0vd79", 720),
                services.TicketRow(3, "A0zg74", "A0zg74", 720),
            ],
        )

    def test_excel_style_file_semicolons_bom_and_windows_line_endings(self):
        content = "\ufeffUsername;Password;Time Limit\r\nA1;pw1;1h\r\nB1;B1;1d\r\n".encode("utf-8")
        rows = services.parse_mikhmon_export(content)
        self.assertEqual(
            [(r.username, r.code, r.duree_minutes) for r in rows],
            [("A1", "pw1", 60), ("B1", "B1", 1440)],
        )


# ─── Import : API ────────────────────────────────────────────────────────

HEADER = "Username,Password,Profile,Time Limit,Data Limit,Comment"


def csv_line(username, password=None, time_limit="12h", data_limit=""):
    password = username if password is None else password
    return f"{username},{password},12-Heures-ONLINE,{time_limit},{data_limit},vc-166-10.11.26-12-Heures-ONLINE"


def csv_file(*lines, header=HEADER, name="export.csv", encoding="utf-8"):
    text = "\n".join([header, *lines])
    return SimpleUploadedFile(name, text.encode(encoding), content_type="text/csv")


class TicketImportTests(CatalogTestCase):
    def setUp(self):
        super().setUp()
        self.url = zone_url(self.zone, "tickets/import/")

    def upload(self, upload, url=None):
        return self.client.post(url or self.url, {"file": upload}, format="multipart")

    def tickets_in_zone(self):
        return Ticket.objects.filter(zone=self.zone)

    # Ce que l'import crée

    def test_import_creates_tickets_with_username_and_code(self):
        response = self.upload(csv_file(csv_line("A0vd79"), csv_line("A0zg74"), csv_line("A0ci33")))
        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.data["total"], response.data["imported"]), (3, 3))
        self.assertEqual(response.data["duplicates"], {"already_in_zone": 0, "repeated_in_file": 0})
        ticket = Ticket.objects.get(zone=self.zone, username="A0vd79")
        self.assertEqual(
            (ticket.code, ticket.duree_minutes, ticket.statut, ticket.is_active),
            ("A0vd79", 720, "disponible", True),
        )
        self.assertIsNotNone(ticket.created_at)
        self.assertFalse(self.tickets_in_zone().filter(username__isnull=True).exists())

    def test_import_keeps_a_username_different_from_the_password(self):
        self.upload(csv_file(csv_line("user1", "pw1")))
        ticket = self.tickets_in_zone().get()
        self.assertEqual((ticket.username, ticket.code), ("user1", "pw1"))

    def test_import_strips_spaces(self):
        self.upload(csv_file(csv_line(" A1 ", " pw ")))
        ticket = self.tickets_in_zone().get()
        self.assertEqual((ticket.username, ticket.code), ("A1", "pw"))

    def test_import_converts_each_duration(self):
        lines = [csv_line("A", time_limit="30m"), csv_line("B", time_limit="1d"), csv_line("C", time_limit="1d12h")]
        self.upload(csv_file(*lines))
        durations = {t.username: t.duree_minutes for t in self.tickets_in_zone()}
        self.assertEqual(durations, {"A": 30, "B": 1440, "C": 2160})

    def test_report_flags_durations_without_a_plan(self):
        Plan.objects.create(zone=self.zone, nom="12 heures", duree_minutes=720, prix=500)
        response = self.upload(csv_file(csv_line("A1"), csv_line("A2"), csv_line("B1", time_limit="1h")))
        by_duration = {line["duree_minutes"]: line for line in response.data["by_duration"]}
        self.assertEqual((by_duration[720]["count"], by_duration[720]["sans_tarif"]), (2, False))
        self.assertEqual((by_duration[60]["count"], by_duration[60]["sans_tarif"]), (1, True))

    def test_imported_tickets_are_sellable_and_counted_in_stock(self):
        Plan.objects.create(zone=self.zone, nom="12 heures", duree_minutes=720, prix=500)
        self.upload(csv_file(csv_line("A1"), csv_line("A2"), csv_line("A3")))
        self.assertEqual(Ticket.objects.sellable().filter(zone=self.zone).count(), 3)
        stock = {line["duree_minutes"]: line for line in self.client.get(zone_url(self.zone, "stock/")).data}
        self.assertEqual(stock[720]["en_vente"], 3)

    # Doublons

    def test_import_never_touches_an_existing_ticket(self):
        sold = make_ticket(self.zone, "SOLD", username="SOLD", statut=Ticket.Statut.VENDU, delivered_at=timezone.now())
        off = make_ticket(self.zone, "OFF", username="OFF", is_active=False)
        response = self.upload(csv_file(csv_line("SOLD"), csv_line("OFF"), csv_line("NEW1")))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["imported"], 1)
        self.assertEqual(response.data["duplicates"]["already_in_zone"], 2)
        sold.refresh_from_db()
        off.refresh_from_db()
        self.assertEqual(sold.statut, Ticket.Statut.VENDU)
        self.assertIsNotNone(sold.delivered_at)
        self.assertFalse(off.is_active)
        self.assertEqual(self.tickets_in_zone().count(), 3)

    def test_repeated_lines_inside_the_file_are_imported_once(self):
        response = self.upload(csv_file(csv_line("A1"), csv_line("B1"), csv_line("A1"), csv_line("A1")))
        self.assertEqual(response.data["imported"], 2)
        self.assertEqual(response.data["duplicates"]["repeated_in_file"], 2)
        self.assertEqual(self.tickets_in_zone().count(), 2)

    def test_importing_the_same_file_twice_adds_nothing(self):
        lines = [csv_line("A1"), csv_line("A2"), csv_line("A3")]
        self.assertEqual(self.upload(csv_file(*lines)).status_code, 201)
        second = self.upload(csv_file(*lines))
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["imported"], 0)
        self.assertEqual(second.data["duplicates"]["already_in_zone"], 3)
        self.assertEqual(self.tickets_in_zone().count(), 3)

    def test_same_username_in_another_zone_is_not_a_duplicate(self):
        make_ticket(self.other_zone, "A1", username="A1")
        self.assertEqual(self.upload(csv_file(csv_line("A1"))).status_code, 201)

    def test_a_conflict_at_insertion_cancels_the_whole_import(self):
        make_ticket(self.zone, "A2", username="A2")
        # La vérification préalable ne voit pas le conflit (ajout concurrent
        # simulé) : c'est alors la base qui tranche, et tout est annulé.
        with mock.patch.object(services, "_existing_usernames", return_value=set()):
            response = self.upload(csv_file(csv_line("A1"), csv_line("A2"), csv_line("A3")))
        self.assertEqual(response.status_code, 409)
        self.assertIn("error", response.data)
        self.assertEqual(list(self.tickets_in_zone().values_list("username", flat=True)), ["A2"])

    # Erreurs : tout ou rien

    def test_one_bad_line_cancels_everything_and_all_bad_lines_are_listed(self):
        response = self.upload(csv_file(
            csv_line("OK1"),
            csv_line("BAD1", time_limit="10s"),
            csv_line("OK2"),
            csv_line("BAD2", time_limit=""),
            csv_line("BAD3", data_limit="1G"),
        ))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["errors_count"], 3)
        self.assertEqual([e["line"] for e in response.data["errors"]], [3, 5, 6])
        self.assertTrue(all(e["message"] for e in response.data["errors"]))
        self.assertFalse(self.tickets_in_zone().exists())

    def test_missing_username_or_password_is_an_error(self):
        response = self.upload(csv_file(
            ",pw1,12-Heures,12h,,c",
            "u2,,12-Heures,12h,,c",
            " , ,12-Heures,12h,,c",
        ))
        self.assertEqual(response.status_code, 400)
        self.assertEqual([e["line"] for e in response.data["errors"]], [2, 3, 4])
        self.assertFalse(self.tickets_in_zone().exists())

    def test_too_long_values_are_an_error(self):
        for username, password in (("A" * 65, "A" * 65), ("A", "B" * 65)):
            response = self.upload(csv_file(csv_line(username, password)))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["errors_count"], 1)

    def test_incomplete_line_is_an_error(self):
        response = self.upload(csv_file("onlyone"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["errors"][0]["line"], 2)

    def test_blank_lines_are_skipped_and_line_numbers_stay_physical(self):
        response = self.upload(csv_file(csv_line("A1"), "", csv_line("B1", time_limit="zz")))
        self.assertEqual(response.status_code, 400)
        self.assertEqual([e["line"] for e in response.data["errors"]], [4])

    # Erreurs : le fichier lui-même

    def test_missing_columns_are_reported(self):
        response = self.upload(csv_file("A1,A1", header="Username,Password"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("Time Limit", response.data["error"])

    def test_header_names_are_case_insensitive_and_other_columns_ignored(self):
        response = self.upload(csv_file("A1,A1,1h,bar", header="username,PASSWORD,time limit,foo"))
        self.assertEqual(response.status_code, 201)

    def test_file_that_is_not_utf8_is_refused(self):
        response = self.upload(csv_file(csv_line("é"), encoding="latin-1"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("UTF-8", response.data["error"])

    def test_header_only_file_is_refused(self):
        response = self.upload(csv_file())
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.tickets_in_zone().exists())

    def test_wrong_extension_no_file_and_empty_file_are_refused(self):
        wrong = self.upload(csv_file(csv_line("A1"), name="export.xlsx"))
        self.assertEqual(wrong.status_code, 400)
        self.assertIn("file", wrong.data)
        self.assertEqual(self.client.post(self.url, {}, format="multipart").status_code, 400)
        self.assertEqual(self.upload(SimpleUploadedFile("vide.csv", b"")).status_code, 400)
        self.assertFalse(self.tickets_in_zone().exists())

    def test_too_big_file_is_refused(self):
        with mock.patch.object(services, "IMPORT_MAX_BYTES", 50):
            response = self.upload(csv_file(csv_line("A1"), csv_line("A2")))
        self.assertEqual(response.status_code, 400)
        self.assertIn("file", response.data)

    def test_too_many_rows_are_refused(self):
        with mock.patch.object(services, "IMPORT_MAX_ROWS", 2):
            response = self.upload(csv_file(csv_line("A1"), csv_line("A2"), csv_line("A3")))
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.tickets_in_zone().exists())

    # Accès

    def test_other_owners_zone_is_not_found(self):
        response = self.upload(csv_file(csv_line("A1")), url=zone_url(self.other_zone, "tickets/import/"))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Ticket.objects.filter(zone=self.other_zone).exists())

    def test_anonymous_is_refused_and_get_is_not_allowed(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.credentials()
        self.assertEqual(self.upload(csv_file(csv_line("A1"))).status_code, 401)

    # Performance

    def test_import_uses_few_queries_whatever_the_size(self):
        lines = [csv_line(f"T{i:04d}") for i in range(400)]
        with CaptureQueriesContext(connection) as queries:
            response = self.upload(csv_file(*lines))
        self.assertEqual(response.data["imported"], 400)
        # Une requête par ticket en demanderait plus de 400.
        self.assertLess(len(queries), 30)
