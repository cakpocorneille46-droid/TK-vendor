from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from catalog.models import Plan, Ticket, WiFiZone
from core.models import Country, CountryGateway, PaymentGateway
from payments import services as payments_services
from payments.exceptions import ProviderRejected
from payments.models import Announcement, Payment
from payments.providers.fake import FakeProvider
from payments.signals import payment_confirmed, payment_expired, payment_failed

from . import services
from .models import Ledger, Notification, Order, OrderTicket


def make_zone(name="Zone A", email="exploitant@example.com", with_country=True):
    user = User.objects.create_user(email, "motdepasse-solide-1")
    if with_country:
        country, _ = Country.objects.get_or_create(
            code="BJ",
            defaults=dict(
                name="Bénin", currency="XOF", commission_rate=12, minimum_payout=1000,
                networks=["MTN", "MOOV", "CELTIIS"],
            ),
        )
        gateway, _ = PaymentGateway.objects.get_or_create(
            provider="fake", defaults=dict(name="Fake", is_active=True)
        )
        CountryGateway.objects.get_or_create(
            country=country, gateway=gateway, defaults=dict(networks=["MTN", "MOOV"])
        )
        user.profile.country = country
        user.profile.save()
    zone = WiFiZone.objects.create(owner=user, name=name, city="Cotonou", area="Akpakpa")
    Plan.objects.create(zone=zone, name="1 heure", duration=60, price=200)
    return zone


def add_tickets(zone, n, duration=60, prefix="T"):
    return [
        Ticket.objects.create(zone=zone, code=f"{prefix}{i}", username=f"{prefix}{i}", duration=duration)
        for i in range(n)
    ]


def order_for(zone, phone="+22960000001", **kw):
    return services.create_order(
        zone_public_id=zone.public_id, duration_minutes=60, customer_phone=phone, **kw
    )


class CreateOrderTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        self.tickets = add_tickets(self.zone, 2)
        self.now = timezone.now()

    def test_reserve_un_ticket_et_fige_les_donnees(self):
        order = order_for(self.zone, now=self.now)
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual((order.price, order.currency, order.plan_name), (200, "XOF", "1 heure"))
        self.assertEqual(order.zone_public_id, str(self.zone.public_id))
        self.assertEqual(order.expires_at, self.now + services.ORDER_TTL)
        link = order.ticket_links.get()
        self.assertIsNone(link.released_at)
        link.ticket.refresh_from_db()
        self.assertEqual(link.ticket.status, Ticket.Status.RESERVED)
        self.assertEqual(link.ticket.reserved_at, self.now)

    def test_le_prix_copie_ne_suit_pas_les_changements_de_tarif(self):
        order = order_for(self.zone)
        Plan.objects.filter(zone=self.zone).update(price=999)
        order.refresh_from_db()
        self.assertEqual(order.price, 200)

    def test_deux_commandes_ont_deux_tickets_differents(self):
        a = order_for(self.zone, phone="+22960000001")
        b = order_for(self.zone, phone="+22960000002")
        self.assertNotEqual(a.ticket_links.get().ticket_id, b.ticket_links.get().ticket_id)

    def test_plus_de_stock_ne_cree_rien(self):
        order_for(self.zone, phone="+22960000001")
        order_for(self.zone, phone="+22960000002")
        with self.assertRaises(services.OutOfStock):
            order_for(self.zone, phone="+22960000003")
        self.assertEqual(Order.objects.count(), 2)

    def test_ne_prend_ni_autre_duree_ni_autre_zone_ni_ticket_inactif(self):
        Ticket.objects.filter(pk=self.tickets[0].pk).update(is_active=False)
        Ticket.objects.filter(pk=self.tickets[1].pk).update(duration=120)
        autre = make_zone(name="Zone B", email="autre@example.com")
        add_tickets(autre, 3, prefix="B")
        with self.assertRaises(services.OutOfStock):
            order_for(self.zone)

    def test_zone_inconnue_ou_inactive(self):
        with self.assertRaises(services.ZoneUnavailable):
            services.create_order(zone_public_id="ZZZZZZZZ", duration_minutes=60, customer_phone="+229600")
        WiFiZone.objects.filter(pk=self.zone.pk).update(is_active=False)
        with self.assertRaises(services.ZoneUnavailable):
            order_for(self.zone)

    def test_offre_inactive_ou_inexistante(self):
        with self.assertRaises(services.PlanUnavailable):
            services.create_order(zone_public_id=self.zone.public_id, duration_minutes=30, customer_phone="+229600")
        Plan.objects.filter(zone=self.zone).update(is_active=False)
        with self.assertRaises(services.PlanUnavailable):
            order_for(self.zone)

    def test_exploitant_sans_pays(self):
        zone = make_zone(name="Zone C", email="sanspays@example.com", with_country=False)
        add_tickets(zone, 1, prefix="C")
        with self.assertRaises(services.CountryMissing):
            order_for(zone)
        self.assertEqual(Ticket.objects.filter(zone=zone, status=Ticket.Status.RESERVED).count(), 0)

    def test_limite_de_commandes_en_attente_par_telephone(self):
        add_tickets(self.zone, 5, prefix="X")
        for _ in range(services.MAX_PENDING_PER_PHONE):
            order_for(self.zone, phone="+22960000009")
        with self.assertRaises(services.TooManyPendingOrders):
            order_for(self.zone, phone="+22960000009")
        order_for(self.zone, phone="+22960000010")  # un autre numéro reste libre

    def test_telephone_obligatoire(self):
        with self.assertRaises(services.OrderError):
            order_for(self.zone, phone="  ")


class ReleaseExpiredTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        add_tickets(self.zone, 1)
        self.t0 = timezone.now()

    def test_commande_expiree_liberee_et_ticket_remis_en_vente(self):
        order = order_for(self.zone, now=self.t0)
        ticket = order.ticket_links.get().ticket
        later = self.t0 + services.ORDER_TTL + timedelta(seconds=1)
        self.assertEqual(services.release_expired_orders(now=later), 1)
        order.refresh_from_db(); ticket.refresh_from_db()
        self.assertEqual(order.status, Order.Status.FAILED)
        self.assertEqual(ticket.status, Ticket.Status.AVAILABLE)
        self.assertIsNone(ticket.reserved_at)
        link = order.ticket_links.get()
        self.assertEqual(link.released_at, later)

    def test_commande_non_expiree_intacte(self):
        order = order_for(self.zone, now=self.t0)
        self.assertEqual(services.release_expired_orders(now=self.t0 + timedelta(minutes=1)), 0)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PENDING)

    def test_commande_deja_payee_jamais_liberee(self):
        order = order_for(self.zone, now=self.t0)
        Order.objects.filter(pk=order.pk).update(
            status=Order.Status.AWAITING_TICKET, paid_at=self.t0
        )
        later = self.t0 + services.ORDER_TTL + timedelta(hours=1)
        self.assertEqual(services.release_expired_orders(now=later), 0)
        ticket = order.ticket_links.get().ticket
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.RESERVED)

    def test_ticket_libere_peut_etre_reserve_par_une_autre_commande(self):
        first = order_for(self.zone, phone="+22960000001", now=self.t0)
        later = self.t0 + services.ORDER_TTL + timedelta(seconds=1)
        services.release_expired_orders(now=later)
        second = order_for(self.zone, phone="+22960000002", now=later)
        self.assertEqual(
            first.ticket_links.get().ticket_id, second.ticket_links.get().ticket_id
        )
        self.assertEqual(OrderTicket.objects.filter(released_at__isnull=True).count(), 1)

    def test_ne_touche_pas_un_ticket_deja_vendu(self):
        order = order_for(self.zone, now=self.t0)
        ticket = order.ticket_links.get().ticket
        Ticket.objects.filter(pk=ticket.pk).update(status=Ticket.Status.SOLD, delivered_at=self.t0)
        services.release_expired_orders(now=self.t0 + services.ORDER_TTL + timedelta(seconds=1))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, Ticket.Status.SOLD)


class OrderTicketConstraintTests(TestCase):
    """Les garanties de la base, indépendamment du code des services."""

    def setUp(self):
        self.zone = make_zone()
        add_tickets(self.zone, 2)
        self.order = order_for(self.zone, phone="+22960000001")
        self.other = order_for(self.zone, phone="+22960000002")
        self.ticket = self.order.ticket_links.get().ticket
        self.free_ticket = Ticket.objects.create(
            zone=self.zone, code="F", username="F", duration=60
        )

    def test_un_ticket_ne_peut_pas_etre_lie_a_deux_commandes(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderTicket.objects.create(order=self.other, ticket=self.ticket)

    def test_une_commande_ne_peut_pas_avoir_deux_tickets(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            OrderTicket.objects.create(order=self.order, ticket=self.free_ticket)

    def test_un_lien_libere_ne_bloque_plus(self):
        OrderTicket.objects.filter(order=self.order).update(released_at=timezone.now())
        # la commande peut recevoir un nouveau ticket, et l'ancien être relié ailleurs
        OrderTicket.objects.create(order=self.order, ticket=self.free_ticket)
        OrderTicket.objects.filter(order=self.other).update(released_at=timezone.now())
        OrderTicket.objects.create(order=self.other, ticket=self.ticket)

    def test_un_ticket_lie_ne_peut_pas_etre_supprime(self):
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            self.ticket.delete()


# ---------------------------------------------------------------------------
# Paiement et livraison, de bout en bout, avec le vrai module payments
# ---------------------------------------------------------------------------
class RejectingProvider(FakeProvider):
    """Un prestataire qui refuse toujours avec certitude."""

    def initiate(self, payment):
        raise ProviderRejected("refus de test")


TEST_PAYMENTS = {
    "API_TOKEN": "test",
    "PROVIDERS": {
        "fake": {"CLASS": "payments.providers.fake.FakeProvider", "SECRET": "s", "ALLOW_WITHOUT_DEBUG": True},
    },
}


def announce(payment, status=Payment.Status.SUCCESS):
    """Fait passer le paiement à ce statut, puis livre les annonces à sales."""
    payments_services.apply_status(
        payment.reference, status, amount=payment.amount, currency=payment.currency
    )
    for announcement in Announcement.objects.filter(
        payment=payment, status=Announcement.DeliveryStatus.PENDING
    ):
        assert payments_services.deliver_announcement(announcement.pk)
    payment.refresh_from_db()
    return payment


class SplitPriceTests(TestCase):
    def test_la_somme_fait_toujours_le_prix(self):
        for price in (1, 50, 105, 200, 1234, 99999):
            for rate in (0, 1, 1200, 1250, 10000):
                platform, owner = services.split_price(price, rate)
                self.assertEqual(platform + owner, price)

    def test_arrondi_au_plus_proche(self):
        self.assertEqual(services.split_price(200, 1200), (24, 176))
        self.assertEqual(services.split_price(105, 1200), (13, 92))  # 12,6 -> 13
        self.assertEqual(services.split_price(104, 1200), (12, 92))  # 12,48 -> 12

    def test_commission_en_points_de_base(self):
        self.assertEqual(services.commission_bp(Country(commission_rate="12.00")), 1200)
        self.assertEqual(services.commission_bp(Country(commission_rate="12.5")), 1250)

    def test_signaux_branches(self):
        for signal in (payment_confirmed, payment_failed, payment_expired):
            self.assertTrue(signal.has_listeners(Payment))


@override_settings(PAYMENTS=TEST_PAYMENTS)
class StartPaymentTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        add_tickets(self.zone, 3)
        self.now = timezone.now()
        self.order = order_for(self.zone, now=self.now)

    def test_lance_un_paiement_avec_les_bonnes_donnees(self):
        payment = services.start_payment(self.order, network="mtn", now=self.now)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual((payment.amount, payment.currency), (200, "XOF"))
        self.assertEqual(payment.caller_reference, self.order.public_ref)
        self.assertEqual(payment.provider, "fake")
        self.assertEqual(payment.metadata, {"phone_number": "+22960000001", "operator": "MTN", "country": "BJ"})
        # le paiement expire en même temps que la commande (à la minute près)
        self.assertLessEqual(abs(payment.expires_at - self.order.expires_at), timedelta(minutes=1))

    def test_pas_de_second_paiement_pour_la_meme_commande(self):
        first = services.start_payment(self.order, network="MTN", now=self.now)
        second = services.start_payment(self.order, network="MOOV", now=self.now)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Payment.objects.count(), 1)

    def test_reseau_non_servi_ou_inconnu(self):
        with self.assertRaises(services.NetworkUnavailable):
            services.start_payment(self.order, network="CELTIIS", now=self.now)  # dans le pays, sans prestataire
        with self.assertRaises(services.NetworkUnavailable):
            services.start_payment(self.order, network="ORANGE", now=self.now)
        self.assertEqual(Payment.objects.count(), 0)

    def test_commande_expiree_ou_deja_traitee(self):
        later = self.now + services.ORDER_TTL + timedelta(seconds=1)
        with self.assertRaises(services.OrderNotPayable):
            services.start_payment(self.order, network="MTN", now=later)
        Order.objects.filter(pk=self.order.pk).update(status=Order.Status.FAILED)
        self.order.refresh_from_db()
        with self.assertRaises(services.OrderNotPayable):
            services.start_payment(self.order, network="MTN", now=self.now)

    @override_settings(PAYMENTS={"API_TOKEN": "t", "PROVIDERS": {
        "bad": {"CLASS": "sales.tests.RejectingProvider", "ALLOW_WITHOUT_DEBUG": True},
        "fake": {"CLASS": "payments.providers.fake.FakeProvider", "ALLOW_WITHOUT_DEBUG": True},
    }})
    def test_bascule_sur_le_prestataire_suivant_apres_un_refus(self):
        country = Country.objects.get(code="BJ")
        bad = PaymentGateway.objects.create(provider="bad", name="Bad", is_active=True)
        CountryGateway.objects.create(country=country, gateway=bad, networks=["MTN"], priority=0)
        payment = services.start_payment(self.order, network="MTN", now=self.now)
        self.assertEqual(payment.provider, "fake")
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(Payment.objects.filter(provider="bad", status=Payment.Status.FAILED).count(), 1)

    @override_settings(PAYMENTS={"API_TOKEN": "t", "PROVIDERS": {
        "fake": {"CLASS": "sales.tests.RejectingProvider", "ALLOW_WITHOUT_DEBUG": True},
    }})
    def test_tous_les_prestataires_refusent(self):
        with self.assertRaises(services.PaymentRefused):
            services.start_payment(self.order, network="MTN", now=self.now)


@override_settings(PAYMENTS=TEST_PAYMENTS)
class ConfirmPaymentTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        self.tickets = add_tickets(self.zone, 1)
        self.now = timezone.now()
        self.order = order_for(self.zone, now=self.now)
        self.payment = services.start_payment(self.order, network="MTN", now=self.now)

    def test_paiement_recu_livre_le_ticket_et_ecrit_le_cahier(self):
        announce(self.payment)
        self.order.refresh_from_db()
        ticket = Ticket.objects.get()
        self.assertEqual(self.order.status, Order.Status.DELIVERED)
        self.assertIsNotNone(self.order.paid_at)
        self.assertIsNotNone(self.order.delivered_at)
        self.assertEqual(ticket.status, Ticket.Status.SOLD)
        self.assertIsNotNone(ticket.delivered_at)

        ledger = Ledger.objects.get()
        self.assertEqual(ledger.order_ref, self.order.public_ref)
        self.assertEqual((ledger.price, ledger.platform_share, ledger.owner_share), (200, 24, 176))
        self.assertEqual(ledger.commission_rate, 1200)
        self.assertEqual((ledger.code, ledger.username), (ticket.code, ticket.username))
        self.assertEqual(ledger.payment_ref, str(self.payment.reference))

    def test_annonce_rejouee_ne_livre_rien_de_plus(self):
        announce(self.payment)
        for _ in range(3):
            services.confirm_order_payment(self.payment)
        self.assertEqual(Ledger.objects.count(), 1)
        self.assertEqual(OrderTicket.objects.count(), 1)
        self.assertEqual(Ticket.objects.filter(status=Ticket.Status.SOLD).count(), 1)

    def test_la_commission_est_celle_du_pays_a_la_livraison_puis_figee(self):
        Country.objects.filter(code="BJ").update(commission_rate=30)
        announce(self.payment)
        ledger = Ledger.objects.get()
        self.assertEqual(
            (ledger.commission_rate, ledger.platform_share, ledger.owner_share), (3000, 60, 140)
        )
        Country.objects.filter(code="BJ").update(commission_rate=5)  # plus tard : sans effet
        self.assertEqual(Ledger.objects.get().commission_rate, 3000)

    def test_pays_introuvable_a_la_livraison_fait_echouer_l_annonce(self):
        profile = self.zone.owner.profile
        profile.country = None
        profile.save()
        with self.assertRaises(services.CountryMissing):
            services.confirm_order_payment(self.payment)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING)  # rien n'a bougé
        self.assertEqual(Ledger.objects.count(), 0)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.RESERVED)

    def test_montant_different_fait_echouer_l_annonce(self):
        Order.objects.filter(pk=self.order.pk).update(price=999)
        with self.assertRaises(services.PaymentMismatch):
            services.confirm_order_payment(self.payment)
        self.assertEqual(Ledger.objects.count(), 0)

    def test_paiement_d_une_commande_inconnue_est_ignore(self):
        Payment.objects.filter(pk=self.payment.pk).update(caller_reference="INCONNUE")
        self.payment.refresh_from_db()
        self.assertIsNone(services.confirm_order_payment(self.payment))
        self.assertEqual(Ledger.objects.count(), 0)

    def test_double_paiement_ne_livre_pas_deux_fois(self):
        announce(self.payment)
        second = Payment.objects.create(
            caller_reference=self.order.public_ref, idempotency_key="autre", amount=200,
            currency="XOF", method="MOBILE_MONEY", provider="fake", status=Payment.Status.SUCCESS,
        )
        with self.assertLogs("sales.services", level="ERROR") as logs:
            services.confirm_order_payment(second)
        self.assertIn("DOUBLE PAIEMENT", logs.output[0])
        self.assertEqual(Ledger.objects.count(), 1)


@override_settings(PAYMENTS=TEST_PAYMENTS)
class LatePaymentTests(TestCase):
    """Awa paie après l'expiration de sa commande."""

    def setUp(self):
        self.zone = make_zone()
        add_tickets(self.zone, 1)
        self.t0 = timezone.now()
        self.order = order_for(self.zone, phone="+22960000001", now=self.t0)
        self.payment = services.start_payment(self.order, network="MTN", now=self.t0)
        self.later = self.t0 + services.ORDER_TTL + timedelta(seconds=1)
        services.release_expired_orders(now=self.later)  # la commande expire, le ticket est libéré
        self.order.refresh_from_db()

    def test_la_commande_etait_bien_expiree(self):
        self.assertEqual(self.order.status, Order.Status.FAILED)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.AVAILABLE)

    def test_paiement_tardif_avec_un_autre_ticket_disponible(self):
        add_tickets(self.zone, 1, prefix="N")  # un second ticket existe
        announce(self.payment)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELIVERED)
        self.assertEqual(Ledger.objects.count(), 1)
        self.assertEqual(self.order.ticket_links.filter(released_at__isnull=True).count(), 1)
        self.assertEqual(Ticket.objects.filter(status=Ticket.Status.SOLD).count(), 1)

    def test_paiement_tardif_quand_un_autre_client_a_pris_le_ticket(self):
        # Koffi prend le seul ticket pendant qu'Awa n'a pas encore validé.
        koffi = order_for(self.zone, phone="+22960000002", now=self.later)
        announce(self.payment)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.AWAITING_TICKET)
        self.assertIsNotNone(self.order.paid_at)
        self.assertEqual(Ledger.objects.count(), 0)
        koffi.refresh_from_db()
        self.assertEqual(koffi.status, Order.Status.PENDING)  # Koffi garde son ticket
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.RESERVED)
        note = Notification.objects.get()
        self.assertEqual(note.type, Notification.Type.AWAITING_TICKET)
        self.assertIn(self.order.public_ref, note.message)

    def test_annonce_rejouee_ne_previent_pas_deux_fois(self):
        order_for(self.zone, phone="+22960000002", now=self.later)
        announce(self.payment)
        services.confirm_order_payment(self.payment)
        services.confirm_order_payment(self.payment)
        self.assertEqual(Notification.objects.count(), 1)

    def test_livraison_des_que_des_tickets_reviennent(self):
        order_for(self.zone, phone="+22960000002", now=self.later)
        announce(self.payment)
        self.assertEqual(services.deliver_waiting_orders(now=self.later), 0)  # toujours rien
        add_tickets(self.zone, 1, prefix="Z")
        self.assertEqual(services.deliver_waiting_orders(now=self.later), 1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELIVERED)
        self.assertEqual(Ledger.objects.get().order_ref, self.order.public_ref)
        self.assertEqual(services.deliver_waiting_orders(now=self.later), 0)  # rien de plus


@override_settings(PAYMENTS=TEST_PAYMENTS)
class FailedPaymentTests(TestCase):
    def setUp(self):
        self.zone = make_zone()
        add_tickets(self.zone, 1)
        self.now = timezone.now()
        self.order = order_for(self.zone, now=self.now)
        self.payment = services.start_payment(self.order, network="MTN", now=self.now)

    def test_paiement_echoue_libere_le_ticket_tout_de_suite(self):
        announce(self.payment, Payment.Status.FAILED)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.FAILED)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.AVAILABLE)
        self.assertEqual(self.order.ticket_links.get().released_at is not None, True)

    def test_paiement_expire_libere_aussi(self):
        announce(self.payment, Payment.Status.EXPIRED)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.FAILED)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.AVAILABLE)

    def test_un_autre_paiement_en_cours_garde_la_commande(self):
        Payment.objects.create(
            caller_reference=self.order.public_ref, idempotency_key="b", amount=200,
            currency="XOF", method="MOBILE_MONEY", provider="fake", status=Payment.Status.PENDING,
        )
        announce(self.payment, Payment.Status.FAILED)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.PENDING)
        self.assertEqual(Ticket.objects.get().status, Ticket.Status.RESERVED)

    def test_echec_sur_commande_deja_livree_ne_defait_rien(self):
        Order.objects.filter(pk=self.order.pk).update(
            status=Order.Status.DELIVERED, paid_at=self.now, delivered_at=self.now
        )
        services.cancel_order_after_payment_end(self.payment)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Order.Status.DELIVERED)
