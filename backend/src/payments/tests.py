import hashlib
import hmac
import json
import uuid
from datetime import timedelta
from unittest import mock

from django.contrib.admin.sites import site
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from payments import services, signals
from payments.exceptions import (
    AmountMismatch,
    IdempotencyConflict,
    InvalidPayment,
    PayoutNotSupported,
    ProviderRejected,
    ProviderUnavailable,
    UnknownProvider,
)
from payments.models import Announcement, Anomaly, Payment, PaymentEvent, WebhookEvent
from payments.providers.base import BaseProvider, StatusResult
from payments.providers.fake import FakeProvider
from payments.tasks import deliver_due_announcements, reconcile_payments

# Noms d'URL générés par le routeur DRF : <basename>-list et <basename>-detail.
# À ADAPTER si votre routeur est monté sous un namespace (ex. "v1:payment-list").
URL_PAYMENTS = "payment-list"
URL_PAYMENT = "payment-detail"
URL_WEBHOOK = "payment-webhook-list"

CONF = {
    "API_TOKEN": "test-token",
    "DEFAULT_PROVIDER": "fake",
    "ALLOWED_RETURN_DOMAINS": ["shop.example.com"],
    "PROVIDERS": {
        "fake": {
            "CLASS": "payments.providers.fake.FakeProvider",
            "SECRET": "s3cret",
            "ALLOW_WITHOUT_DEBUG": True,
        }
    },
}

PHONE_METADATA = {"phone_number": "22997000000", "operator": "MTN"}


def age(payment, **delta):
    """Vieillit un paiement en base pour simuler le passage du temps."""
    Payment.objects.filter(pk=payment.pk).update(created_at=timezone.now() - timedelta(**delta))


def set_fake_status(payment, status):
    """Règle le « résultat du prestataire » dans les données privées du faux provider."""
    Payment.objects.filter(pk=payment.pk).update(provider_data={"fake_status": status})


def make_due():
    """Simule le passage du temps : toutes les annonces deviennent échues pour la tâche périodique."""
    Announcement.objects.update(next_attempt_at=timezone.now() - timedelta(seconds=1))


@override_settings(PAYMENTS=CONF)
class BaseTestCase(TestCase):
    def setUp(self):
        self.announced = []   # (nom du signal, référence)
        self.receiver_error = None  # mettre une exception pour faire échouer les récepteurs

        def make_receiver(name):
            def receiver(sender, payment, **kwargs):
                if self.receiver_error:
                    raise self.receiver_error
                self.announced.append((name, payment.reference))
            return receiver

        for name in ("confirmed", "failed", "expired", "refunded"):
            receiver = make_receiver(name)
            signal = getattr(signals, f"payment_{name}")
            signal.connect(receiver, weak=False)
            self.addCleanup(signal.disconnect, receiver)

    def create(self, **kw):
        kw.setdefault("amount", 5000)
        kw.setdefault("method", "MOBILE_MONEY")
        kw.setdefault("caller_reference", "order-1")
        kw.setdefault("idempotency_key", f"key-{uuid.uuid4()}")
        kw.setdefault("metadata", dict(PHONE_METADATA))
        return services.create_payment(**kw)[0]

    def webhook(self, payment, status="success", amount="same", event_id="evt_1", secret="s3cret", raw=None):
        if raw is None:
            raw = json.dumps({
                "event_id": event_id, "reference": str(payment.reference), "status": status,
                "amount": payment.amount if amount == "same" else amount,
                "currency": payment.currency,
            }).encode()
        signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse(URL_WEBHOOK, kwargs={"provider": "fake"}),
                data=raw, content_type="application/json", HTTP_X_SIGNATURE=signature,
            )

    def reconcile(self):
        with self.captureOnCommitCallbacks(execute=True):
            return reconcile_payments()

    def post_create(self, payload, headers=None):
        return self.client.post(
            reverse(URL_PAYMENTS), data=json.dumps(payload), content_type="application/json",
            HTTP_AUTHORIZATION="Bearer test-token", **(headers or {}),
        )


# --------------------------------------------------------------------------
# Validation de la demande
# --------------------------------------------------------------------------
class RequestValidationTests(BaseTestCase):
    def test_invalid_amounts_are_refused(self):
        for bad in (0, -5, "abc", "5000.50", 5000.5, 5000.0, True, None, "", 10**13):
            with self.subTest(amount=bad), self.assertRaises(InvalidPayment):
                self.create(amount=bad)

    def test_amount_as_digit_string_is_accepted(self):
        self.assertEqual(self.create(amount="5000").amount, 5000)

    def test_invalid_currency(self):
        with self.assertRaises(InvalidPayment):
            self.create(currency="FRANC")

    def test_core_fields_are_required(self):
        for field in ("caller_reference", "idempotency_key", "method"):
            with self.subTest(field=field), self.assertRaises(InvalidPayment):
                self.create(**{field: ""})

    def test_unknown_provider(self):
        with self.assertRaises(UnknownProvider):
            self.create(provider="nope")

    def test_unsupported_method_is_refused(self):
        with self.assertRaises(InvalidPayment) as ctx:
            self.create(method="CRYPTO")
        self.assertIn("CRYPTO", str(ctx.exception))

    def test_missing_required_metadata_gives_clear_message(self):
        with self.assertRaises(InvalidPayment) as ctx:
            self.create(metadata={"operator": "MTN"})
        self.assertIn("phone_number", str(ctx.exception))

    def test_reserved_metadata_keys_are_refused(self):
        with self.assertRaises(InvalidPayment):
            self.create(metadata={**PHONE_METADATA, "_fake_status": "SUCCESS"})

    def test_card_data_in_metadata_is_refused(self):
        with self.assertRaises(InvalidPayment):
            self.create(method="CARD", metadata={"card_number": "4111111111111111"})
        with self.assertRaises(InvalidPayment):
            self.create(method="CARD", metadata={"note": "ma carte 4111 1111 1111 1111"})

    def test_long_phone_number_is_not_mistaken_for_a_card(self):
        # 13 chiffres validant Luhn par hasard : ne doit pas être refusé comme numéro de téléphone
        number = next(
            f"229{n:010d}" for n in range(10**9, 10**9 + 100)
            if services.find_card_data({"x": f"229{n:010d}"})
        )
        self.create(metadata={"phone_number": number, "operator": "MTN"})

    def test_return_url_must_be_allowed(self):
        allowed = ["https://shop.example.com/done", "https://a.shop.example.com/x"]
        refused = [
            "https://evil.com/", "http://shop.example.com/", "https://shop.example.com@evil.com/",
            "https://notshop.example.com/", "https://shop.example.com.evil.com/", "javascript:alert(1)",
        ]
        for url in allowed:
            with self.subTest(url=url):
                self.create(metadata={**PHONE_METADATA, "return_url": url})
        for url in refused:
            with self.subTest(url=url), self.assertRaises(InvalidPayment):
                self.create(metadata={**PHONE_METADATA, "return_url": url})

    def test_ttl_per_request(self):
        payment = self.create(ttl_minutes=5)
        delta = payment.expires_at - payment.created_at
        self.assertAlmostEqual(delta.total_seconds(), 300, delta=5)
        for bad in (0, 100000, "10", True):
            with self.subTest(ttl=bad), self.assertRaises(InvalidPayment):
                self.create(ttl_minutes=bad)


# --------------------------------------------------------------------------
# API (ViewSets DRF)
# --------------------------------------------------------------------------
class ApiTests(BaseTestCase):
    payload = {
        "amount": 5000, "method": "MOBILE_MONEY", "caller_reference": "order-1",
        "idempotency_key": "k-api", "metadata": PHONE_METADATA,
    }

    def test_creation(self):
        r = self.post_create(self.payload)
        self.assertEqual(r.status_code, 201)
        body = r.json()
        self.assertEqual(body["status"], "PENDING")
        self.assertEqual(body["amount"], 5000)
        self.assertTrue(body["payment_url"])
        # Ce qui ne doit jamais sortir : données privées, anomalies et état des annonces.
        for hidden in ("metadata", "provider_data", "has_anomaly", "announced"):
            self.assertNotIn(hidden, body)

    def test_replay_returns_200_and_same_payment(self):
        first = self.post_create(self.payload).json()
        second = self.post_create(self.payload)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["reference"], first["reference"])

    def test_idempotency_key_from_header(self):
        payload = {k: v for k, v in self.payload.items() if k != "idempotency_key"}
        r = self.post_create(payload, headers={"HTTP_IDEMPOTENCY_KEY": "k-header"})
        self.assertEqual(r.status_code, 201)

    def test_idempotency_key_is_required_somewhere(self):
        payload = {k: v for k, v in self.payload.items() if k != "idempotency_key"}
        self.assertEqual(self.post_create(payload).status_code, 400)

    def test_same_key_different_amount_is_a_conflict(self):
        self.post_create(self.payload)
        r = self.post_create({**self.payload, "amount": 9999})
        self.assertEqual(r.status_code, 409)

    def test_validation_error_is_400(self):
        self.assertEqual(self.post_create({**self.payload, "amount": "5000.50"}).status_code, 400)

    def test_missing_field_is_400(self):
        payload = {k: v for k, v in self.payload.items() if k != "method"}
        self.assertEqual(self.post_create(payload).status_code, 400)

    def test_non_json_body_is_415(self):
        r = self.client.post(
            reverse(URL_PAYMENTS), data="a=1", content_type="application/x-www-form-urlencoded",
            HTTP_AUTHORIZATION="Bearer test-token",
        )
        self.assertEqual(r.status_code, 415)

    def test_requires_token(self):
        r = self.client.post(reverse(URL_PAYMENTS), data="{}", content_type="application/json")
        self.assertEqual(r.status_code, 401)

    def test_wrong_token_is_401(self):
        r = self.client.post(
            reverse(URL_PAYMENTS), data=json.dumps(self.payload), content_type="application/json",
            HTTP_AUTHORIZATION="Bearer mauvais",
        )
        self.assertEqual(r.status_code, 401)

    def test_token_without_bearer_keyword_is_refused(self):
        r = self.client.post(
            reverse(URL_PAYMENTS), data=json.dumps(self.payload), content_type="application/json",
            HTTP_AUTHORIZATION="test-token",
        )
        self.assertEqual(r.status_code, 401)

    @override_settings(PAYMENTS={**CONF, "API_TOKEN": ""})
    def test_closed_when_no_token_configured(self):
        self.assertEqual(self.post_create(self.payload).status_code, 503)

    def test_unknown_status_is_202(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderUnavailable("timeout")):
            r = self.post_create(self.payload)
        self.assertEqual(r.status_code, 202)
        self.assertEqual(r.json()["status"], "UNKNOWN")

    def test_rejected_is_422(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderRejected("refus")):
            r = self.post_create(self.payload)
        self.assertEqual(r.status_code, 422)

    def test_detail(self):
        reference = self.post_create(self.payload).json()["reference"]
        r = self.client.get(
            reverse(URL_PAYMENT, kwargs={"reference": reference}), HTTP_AUTHORIZATION="Bearer test-token"
        )
        self.assertEqual(r.json()["reference"], reference)

    def test_detail_requires_token(self):
        reference = self.post_create(self.payload).json()["reference"]
        r = self.client.get(reverse(URL_PAYMENT, kwargs={"reference": reference}))
        self.assertEqual(r.status_code, 401)


# --------------------------------------------------------------------------
# Idempotence
# --------------------------------------------------------------------------
class IdempotencyTests(BaseTestCase):
    def test_same_request_returns_same_payment(self):
        p1, c1 = services.create_payment(amount=100, method="CARD", caller_reference="o", idempotency_key="k1")
        p2, c2 = services.create_payment(amount=100, method="CARD", caller_reference="o", idempotency_key="k1")
        self.assertEqual(p1.pk, p2.pk)
        self.assertTrue(c1)
        self.assertFalse(c2)

    def test_same_key_different_request_is_explicit_conflict(self):
        services.create_payment(amount=100, method="CARD", caller_reference="o", idempotency_key="k1")
        with self.assertRaises(IdempotencyConflict):
            services.create_payment(amount=200, method="CARD", caller_reference="o", idempotency_key="k1")
        with self.assertRaises(IdempotencyConflict):
            services.create_payment(amount=100, method="CARD", caller_reference="autre", idempotency_key="k1")

    def test_failed_payment_does_not_block_the_key_forever(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderRejected("refus")):
            failed, created = services.create_payment(
                amount=100, method="CARD", caller_reference="o", idempotency_key="k1"
            )
        self.assertTrue(created)
        self.assertEqual(failed.status, "FAILED")

        retry, created = services.create_payment(
            amount=100, method="CARD", caller_reference="o", idempotency_key="k1"
        )
        self.assertTrue(created)
        self.assertNotEqual(retry.pk, failed.pk)
        self.assertEqual(retry.status, "PENDING")
        failed.refresh_from_db()
        self.assertTrue(failed.idempotency_key.startswith("k1:retired:"))

    def test_pending_payment_is_not_recreated_on_replay(self):
        p1, _ = services.create_payment(amount=100, method="CARD", caller_reference="o", idempotency_key="k1")
        p2, created = services.create_payment(amount=100, method="CARD", caller_reference="o", idempotency_key="k1")
        self.assertEqual(p1.pk, p2.pk)
        self.assertFalse(created)

    def test_database_rejects_duplicate_keys(self):
        p = self.create(idempotency_key="dup")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Payment.objects.create(
                idempotency_key="dup", caller_reference="x", amount=1, currency="XOF",
                method="CARD", provider="fake",
            )
        self.assertEqual(Payment.objects.filter(idempotency_key="dup").count(), 1)
        self.assertIsNotNone(p)


# --------------------------------------------------------------------------
# Échecs du prestataire à la création : l'état « inconnu »
# --------------------------------------------------------------------------
class InitiationFailureTests(BaseTestCase):
    def test_certain_refusal_is_failed_and_announced(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderRejected("refus")):
            with self.captureOnCommitCallbacks(execute=True):
                payment = self.create()
        self.assertEqual(payment.status, "FAILED")
        self.assertEqual(self.announced, [("failed", payment.reference)])

    def test_timeout_is_unknown_never_failed(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderUnavailable("timeout")):
            payment = self.create()
        self.assertEqual(payment.status, "UNKNOWN")
        self.assertEqual(self.announced, [])

    def test_unexpected_error_is_also_unknown(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=RuntimeError("bug")):
            payment = self.create()
        self.assertEqual(payment.status, "UNKNOWN")

    def test_unknown_is_resolved_by_reconciliation(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderUnavailable("timeout")):
            payment = self.create()
        set_fake_status(payment, "SUCCESS")
        age(payment, minutes=10)
        report = self.reconcile()
        payment.refresh_from_db()
        self.assertEqual(payment.status, "SUCCESS")
        self.assertEqual(report["success"], 1)
        self.assertEqual(self.announced, [("confirmed", payment.reference)])

    def test_pending_without_provider_id_becomes_unknown_then_resolved(self):
        payment = self.create()
        Payment.objects.filter(pk=payment.pk).update(provider_payment_id="")  # plantage en pleine initiation
        set_fake_status(payment, "PENDING")
        age(payment, minutes=10)
        self.reconcile()
        payment.refresh_from_db()
        self.assertEqual(payment.status, "PENDING")  # le prestataire connaît le paiement
        steps = [(e.from_status, e.to_status) for e in payment.events.filter(kind="STATUS_CHANGE")]
        self.assertEqual(steps, [("PENDING", "UNKNOWN"), ("UNKNOWN", "PENDING")])

    def test_unknown_for_too_long_raises_one_anomaly_even_after_several_passes(self):
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderUnavailable("timeout")):
            payment = self.create()
        set_fake_status(payment, "UNKNOWN")
        age(payment, hours=30)
        with self.captureOnCommitCallbacks(execute=True):
            reconcile_payments()
            reconcile_payments()
        payment.refresh_from_db()
        self.assertEqual(payment.status, "UNKNOWN")
        anomaly = Anomaly.objects.get()  # une seule ligne malgré deux passages
        self.assertEqual(anomaly.kind, "STUCK_UNKNOWN")
        self.assertEqual(anomaly.payment_id, payment.pk)
        self.assertEqual(anomaly.state, "OPEN")
        self.assertEqual(anomaly.occurrences, 2)
        self.assertEqual(payment.events.filter(kind="ANOMALY").count(), 1)


# --------------------------------------------------------------------------
# Webhooks
# --------------------------------------------------------------------------
class WebhookTests(BaseTestCase):
    def test_confirms_once_even_if_replayed(self):
        p = self.create()
        self.assertEqual(self.webhook(p).status_code, 200)
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCESS")
        self.assertIsNotNone(p.confirmed_at)
        self.webhook(p)                     # même événement rejoué
        self.webhook(p, event_id="evt_2")   # autre événement, même résultat
        self.assertEqual(self.announced, [("confirmed", p.reference)])
        self.assertEqual(Announcement.objects.count(), 1)

    def test_invalid_signature_changes_nothing(self):
        p = self.create()
        r = self.webhook(p, secret="mauvais")
        self.assertEqual(r.status_code, 401)
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        self.assertFalse(WebhookEvent.objects.get().signature_valid)

    def test_oversized_body_is_refused(self):
        p = self.create()
        r = self.webhook(p, raw=b"x" * 70000)
        self.assertEqual(r.status_code, 413)
        self.assertEqual(WebhookEvent.objects.count(), 0)

    def test_unknown_provider_is_404(self):
        r = self.client.post(
            reverse(URL_WEBHOOK, kwargs={"provider": "nope"}), data=b"{}", content_type="application/json"
        )
        self.assertEqual(r.status_code, 404)

    def test_provider_unavailable_asks_the_provider_to_retry(self):
        p = self.create()
        with mock.patch.object(services, "process_webhook", side_effect=ProviderUnavailable("down")):
            r = self.webhook(p)
        self.assertEqual(r.status_code, 503)

    def test_decimal_amount_is_refused(self):
        p = self.create()
        self.assertEqual(self.webhook(p, amount=5000.5).status_code, 400)
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")

    def test_wrong_amount_is_an_anomaly_and_never_delivers(self):
        p = self.create()
        r = self.webhook(p, amount=1)
        self.assertEqual(r.status_code, 200)  # inutile que le prestataire réessaie
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        anomaly = Anomaly.objects.get()
        self.assertEqual(anomaly.kind, "AMOUNT_MISMATCH")
        self.assertEqual(anomaly.payment_id, p.pk)
        self.assertEqual(anomaly.state, "OPEN")
        self.assertEqual(anomaly.occurrences, 1)
        self.assertEqual(anomaly.source, "webhook")
        self.assertIn("Montant incorrect", anomaly.detail)
        self.assertEqual(Announcement.objects.count(), 0)
        self.assertEqual(self.announced, [])
        self.assertTrue(p.events.filter(kind="ANOMALY").exists())
        self.assertTrue(WebhookEvent.objects.get().processed)

    def test_wrong_currency_is_its_own_kind_of_anomaly(self):
        p = self.create()
        with self.assertRaises(AmountMismatch):
            services.apply_status(p.reference, "SUCCESS", amount=p.amount, currency="EUR")
        self.assertEqual(Anomaly.objects.get().kind, "CURRENCY_MISMATCH")

    def test_wrong_amount_does_not_create_a_new_anomaly_on_each_reconciliation(self):
        p = self.create()
        self.webhook(p, amount=1)
        age(p, minutes=10)
        wrong = StatusResult("SUCCESS", 1, "XOF")
        with mock.patch.object(FakeProvider, "fetch_status", return_value=wrong):
            first = self.reconcile()
            second = self.reconcile()
        self.assertEqual(first["anomalies"], 1)
        self.assertEqual(second["anomalies"], 1)
        anomaly = Anomaly.objects.get()  # une seule ligne malgré trois constats
        self.assertEqual(anomaly.occurrences, 3)
        self.assertEqual(p.events.filter(kind="ANOMALY").count(), 1)

    def test_success_without_amount_is_not_trusted(self):
        p = self.create()
        self.webhook(p, amount=None)
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        self.assertTrue(Anomaly.objects.filter(payment=p, kind="AMOUNT_MISMATCH", state="OPEN").exists())

    def test_success_never_becomes_failed_and_the_contradiction_is_flagged(self):
        p = self.create()
        self.webhook(p, "success", event_id="a")
        self.webhook(p, "failed", event_id="b")
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCESS")
        self.assertTrue(
            Anomaly.objects.filter(payment=p, kind="IMPOSSIBLE_TRANSITION", state="OPEN").exists()
        )

    def test_late_pending_notification_is_harmless_and_not_an_anomaly(self):
        p = self.create()
        self.webhook(p, "success", event_id="a")
        self.webhook(p, "pending", event_id="b")
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCESS")
        self.assertEqual(Anomaly.objects.count(), 0)

    def test_success_on_failed_payment_raises_an_anomaly(self):
        p = self.create()
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_status(p.reference, "FAILED")
        self.webhook(p, "success")
        p.refresh_from_db()
        self.assertEqual(p.status, "FAILED")  # état final respecté
        anomaly = Anomaly.objects.get()
        self.assertEqual(anomaly.kind, "IMPOSSIBLE_TRANSITION")
        self.assertIn("FAILED", anomaly.detail)
        self.assertEqual([n for n, _ in self.announced], ["failed"])
        self.assertFalse(Announcement.objects.filter(kind="SUCCESS").exists())

    def test_expired_then_paid_is_confirmed_and_announced_again(self):
        p = self.create()
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_status(p.reference, "EXPIRED")
        self.webhook(p)
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCESS")
        self.assertEqual([n for n, _ in self.announced], ["expired", "confirmed"])
        # Deux annonces distinctes, chacune livrée : « expiré » n'écrase pas « reçu ».
        rows = sorted(Announcement.objects.filter(payment=p).values_list("kind", "status"))
        self.assertEqual(rows, [("EXPIRED", "DELIVERED"), ("SUCCESS", "DELIVERED")])

    def test_duplicate_event_is_blocked_by_the_database(self):
        WebhookEvent.objects.create(provider="fake", event_id="e1", body="{}")
        with self.assertRaises(IntegrityError), transaction.atomic():
            WebhookEvent.objects.create(provider="fake", event_id="e1", body="{}")
        # les événements sans identifiant ne sont pas concernés par la contrainte
        WebhookEvent.objects.create(provider="fake", event_id="", body="{}")
        WebhookEvent.objects.create(provider="fake", event_id="", body="{}")

    def test_unprocessed_event_is_retried(self):
        p = self.create()
        WebhookEvent.objects.create(provider="fake", event_id="evt_1", body="{}", processed=False)
        self.webhook(p, event_id="evt_1")
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCESS")
        self.assertEqual(WebhookEvent.objects.count(), 1)

    def test_unknown_payment_is_logged_and_flagged_without_crashing(self):
        p = self.create()
        raw = json.dumps({
            "event_id": "e9", "reference": str(uuid.uuid4()), "status": "success",
            "amount": 5000, "currency": "XOF",
        }).encode()
        self.assertEqual(self.webhook(p, raw=raw).status_code, 200)
        self.assertEqual(WebhookEvent.objects.get().error, "Paiement introuvable")
        anomaly = Anomaly.objects.get()
        self.assertEqual(anomaly.kind, "UNKNOWN_REFERENCE")
        self.assertIsNone(anomaly.payment)  # une anomalie peut exister sans paiement

    def test_unknown_reference_raises_one_deduplicated_anomaly(self):
        p = self.create()
        unknown = str(uuid.uuid4())
        for i in range(2):
            raw = json.dumps({
                "event_id": f"e{i}", "reference": unknown, "status": "success",
                "amount": 5000, "currency": "XOF",
            }).encode()
            self.assertEqual(self.webhook(p, raw=raw).status_code, 200)
        anomaly = Anomaly.objects.get()
        self.assertEqual(anomaly.occurrences, 2)
        self.assertEqual(anomaly.state, "OPEN")

    def test_sensitive_headers_are_not_stored(self):
        p = self.create()
        raw = json.dumps({"event_id": "e1", "reference": str(p.reference), "status": "pending",
                          "amount": 5000, "currency": "XOF"}).encode()
        signature = hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
        self.client.post(
            reverse(URL_WEBHOOK, kwargs={"provider": "fake"}), data=raw, content_type="application/json",
            HTTP_X_SIGNATURE=signature, HTTP_AUTHORIZATION="Bearer secret", HTTP_COOKIE="a=b",
        )
        headers = {k.lower() for k in WebhookEvent.objects.get().headers}
        self.assertNotIn("authorization", headers)
        self.assertNotIn("cookie", headers)


# --------------------------------------------------------------------------
# Annonce fiable (table Announcement)
# --------------------------------------------------------------------------
class AnnouncementTests(BaseTestCase):
    def test_every_result_comes_with_an_announcement_in_the_same_transaction(self):
        p = self.create()
        services.apply_status(p.reference, "SUCCESS", amount=p.amount, currency=p.currency)
        announcement = Announcement.objects.get()
        self.assertEqual(announcement.payment_id, p.pk)
        self.assertEqual(announcement.kind, "SUCCESS")
        self.assertEqual(announcement.status, "PENDING")
        self.assertEqual(announcement.payload["reference"], str(p.reference))
        self.assertEqual(announcement.payload["amount"], 5000)

    def test_a_refused_confirmation_creates_no_announcement(self):
        p = self.create()
        with self.assertRaises(AmountMismatch):
            services.apply_status(p.reference, "SUCCESS", amount=1, currency="XOF")
        self.assertEqual(Announcement.objects.count(), 0)

    def test_server_crash_after_commit_loses_nothing(self):
        p = self.create()
        # Sans captureOnCommitCallbacks, l'envoi après commit n'a jamais lieu : c'est le plantage.
        services.apply_status(p.reference, "SUCCESS", amount=p.amount, currency=p.currency)
        announcement = Announcement.objects.get()
        self.assertEqual(announcement.status, "PENDING")
        self.assertEqual(self.announced, [])

        make_due()
        report = deliver_due_announcements()
        announcement.refresh_from_db()
        self.assertEqual(report["delivered"], 1)
        self.assertEqual(announcement.status, "DELIVERED")
        self.assertIsNotNone(announcement.delivered_at)
        self.assertEqual(self.announced, [("confirmed", p.reference)])

    def test_failing_receiver_does_not_lose_the_announcement(self):
        p = self.create()
        self.receiver_error = RuntimeError("boom")
        self.webhook(p)
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCESS")  # le paiement, lui, est bien enregistré
        announcement = Announcement.objects.get()
        self.assertEqual(announcement.status, "PENDING")
        self.assertEqual(announcement.attempts, 1)
        self.assertIn("boom", announcement.last_error)

        self.receiver_error = None  # l'app métier est réparée
        make_due()
        deliver_due_announcements()
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, "DELIVERED")
        self.assertEqual(self.announced, [("confirmed", p.reference)])

    def test_failed_receiver_writes_are_rolled_back(self):
        """Les récepteurs s'exécutent dans la transaction de livraison : un échec annule leurs écritures."""
        p = self.create()

        def writing_receiver(sender, payment, **kwargs):
            PaymentEvent.objects.create(
                payment=payment, kind=PaymentEvent.Kind.STATUS_CHANGE, note="écriture du récepteur"
            )
            raise RuntimeError("boom")

        signals.payment_confirmed.connect(writing_receiver, weak=False)
        self.addCleanup(signals.payment_confirmed.disconnect, writing_receiver)

        self.webhook(p)
        self.assertFalse(PaymentEvent.objects.filter(note="écriture du récepteur").exists())
        announcement = Announcement.objects.get()
        self.assertEqual((announcement.status, announcement.attempts), ("PENDING", 1))

    def test_replayed_webhook_after_failed_announcement_is_harmless(self):
        p = self.create()
        self.receiver_error = RuntimeError("boom")
        self.webhook(p)
        self.receiver_error = None
        self.webhook(p)  # doublon : aucun effet
        make_due()
        deliver_due_announcements()
        self.assertEqual(len(self.announced), 1)

    def test_delivered_announcement_is_never_delivered_twice(self):
        p = self.create()
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_status(p.reference, "SUCCESS", amount=p.amount, currency=p.currency)
        announcement = Announcement.objects.get()
        self.assertEqual(announcement.status, "DELIVERED")
        self.assertFalse(services.deliver_announcement(announcement.pk))
        make_due()
        self.assertEqual(deliver_due_announcements()["checked"], 0)
        self.assertEqual(len(self.announced), 1)

    @override_settings(PAYMENTS={
        **CONF, "ANNOUNCE_RETRY_DELAY_SECONDS": 10, "ANNOUNCE_MAX_RETRY_DELAY_SECONDS": 40,
        "ANNOUNCE_ALERT_AFTER_ATTEMPTS": 99,
    })
    def test_retry_delay_doubles_then_is_capped(self):
        p = self.create()
        self.receiver_error = RuntimeError("boom")
        services.apply_status(p.reference, "SUCCESS", amount=p.amount, currency=p.currency)
        announcement = Announcement.objects.get()
        for expected_seconds in (10, 20, 40, 40):
            services.deliver_announcement(announcement.pk)
            announcement.refresh_from_db()
            delay = (announcement.next_attempt_at - timezone.now()).total_seconds()
            self.assertAlmostEqual(delay, expected_seconds, delta=5)

    @override_settings(PAYMENTS={**CONF, "ANNOUNCE_ALERT_AFTER_ATTEMPTS": 2})
    def test_repeated_announcement_failures_raise_one_anomaly(self):
        p = self.create()
        self.receiver_error = RuntimeError("boom")
        with self.captureOnCommitCallbacks(execute=True):
            services.apply_status(p.reference, "SUCCESS", amount=p.amount, currency=p.currency)
        self.assertEqual(Anomaly.objects.count(), 0)  # 1 échec : pas encore d'alerte

        make_due()
        deliver_due_announcements()  # 2e échec : seuil atteint
        anomaly = Anomaly.objects.get()
        self.assertEqual(anomaly.kind, "ANNOUNCEMENT_FAILING")
        self.assertEqual(anomaly.payment_id, p.pk)

        make_due()
        deliver_due_announcements()  # 3e échec : même anomalie, compteur +1
        anomaly.refresh_from_db()
        self.assertEqual(anomaly.occurrences, 2)
        self.assertEqual(Anomaly.objects.count(), 1)

    def test_nothing_is_delivered_before_the_delay(self):
        p = self.create()
        services.apply_status(p.reference, "SUCCESS", amount=p.amount, currency=p.currency)
        self.assertEqual(deliver_due_announcements()["checked"], 0)

    def test_pending_and_unknown_are_not_announced(self):
        self.create()
        with mock.patch.object(FakeProvider, "initiate", side_effect=ProviderUnavailable("t")):
            self.create()
        make_due()
        self.assertEqual(Announcement.objects.count(), 0)
        self.assertEqual(deliver_due_announcements()["checked"], 0)

    def test_history_tells_the_whole_story(self):
        p = self.create()
        self.webhook(p)
        story = [(e.kind, e.to_status) for e in p.events.all()]
        self.assertEqual(story, [
            ("CREATED", "PENDING"), ("STATUS_CHANGE", "SUCCESS"), ("ANNOUNCED", "SUCCESS"),
        ])


class AnnouncementWithoutListenerTests(TestCase):
    @override_settings(PAYMENTS=CONF)
    def test_without_receiver_the_result_stays_due_and_the_failure_is_visible(self):
        payment, _ = services.create_payment(
            amount=100, method="CARD", caller_reference="o", idempotency_key="k"
        )
        # L'app sales écoute ce signal : on la débranche le temps du test.
        with mock.patch.object(signals.payment_confirmed, "receivers", []), \
                self.captureOnCommitCallbacks(execute=True):
            services.apply_status(payment.reference, "SUCCESS", amount=100, currency="XOF")
        announcement = Announcement.objects.get()
        # Personne n'écoutait : surtout pas « livré », et l'échec est compté et expliqué.
        self.assertEqual(announcement.status, "PENDING")
        self.assertEqual(announcement.attempts, 1)
        self.assertIn("récepteur", announcement.last_error)


# --------------------------------------------------------------------------
# Réconciliation
# --------------------------------------------------------------------------
class ReconciliationTests(BaseTestCase):
    def test_catches_a_lost_webhook(self):
        p = self.create()
        set_fake_status(p, "SUCCESS")
        age(p, minutes=10)
        report = self.reconcile()
        p.refresh_from_db()
        self.assertEqual(p.status, "SUCCESS")
        self.assertEqual(report["success"], 1)
        self.assertEqual(len(self.announced), 1)

    def test_expires_old_pending_payments(self):
        p = self.create()
        Payment.objects.filter(pk=p.pk).update(
            created_at=timezone.now() - timedelta(hours=1),
            expires_at=timezone.now() - timedelta(minutes=30),
        )
        self.reconcile()
        p.refresh_from_db()
        self.assertEqual(p.status, "EXPIRED")

    def test_young_payments_are_left_alone(self):
        p = self.create()
        set_fake_status(p, "SUCCESS")
        self.assertEqual(self.reconcile()["checked"], 0)
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")

    def test_unreachable_provider_keeps_status_and_counts_an_error(self):
        p = self.create()
        age(p, minutes=10)
        with mock.patch.object(FakeProvider, "fetch_status", side_effect=ProviderUnavailable("down")):
            report = self.reconcile()
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        self.assertEqual(report["errors"], 1)


# --------------------------------------------------------------------------
# Sécurité du faux provider, connecteurs, recherche, anomalies
# --------------------------------------------------------------------------
class SecurityAndConnectorTests(BaseTestCase):
    def test_caller_cannot_force_success_through_metadata(self):
        for key in ("_fake_status", "fake_status"):
            with self.subTest(key=key):
                try:
                    p = self.create(metadata={**PHONE_METADATA, key: "SUCCESS"}, idempotency_key=f"k-{key}")
                except InvalidPayment:
                    continue  # refusé d'emblée : parfait
                age(p, minutes=10)
                self.reconcile()
                p.refresh_from_db()
                self.assertEqual(p.status, "PENDING")  # metadata n'est jamais lu par le faux provider

    def test_fake_provider_refuses_to_start_outside_debug(self):
        with self.assertRaises(ImproperlyConfigured):
            FakeProvider("fake", {"SECRET": "x"})
        with override_settings(DEBUG=True):
            FakeProvider("fake", {"SECRET": "x"})

    def test_payout_is_declared_on_the_connector(self):
        result = FakeProvider("fake", CONF["PROVIDERS"]["fake"]).send_payout(
            amount=4400, currency="XOF", destination="22997000000", reference="w1", idempotency_key="w1"
        )
        self.assertEqual(result.status, "SUCCESS")

    def test_connector_without_payout_support_says_so(self):
        class Minimal(BaseProvider):
            def initiate(self, payment): ...
            def verify_signature(self, body, headers): ...
            def parse_webhook(self, body): ...
            def fetch_status(self, payment): ...

        with self.assertRaises(PayoutNotSupported):
            Minimal("m", {}).send_payout(
                amount=1, currency="XOF", destination="x", reference="r", idempotency_key="k"
            )

    def test_find_payment_by_phone_number(self):
        p = self.create()
        self.assertEqual(list(services.find_payments_by_phone("97000000")), [p])
        self.assertEqual(list(services.find_payments_by_phone("99999999")), [])
        self.assertEqual(list(services.find_payments_by_phone("")), [])

    def test_amount_mismatch_is_raised_by_apply_status_and_the_anomaly_survives(self):
        p = self.create()
        with self.assertRaises(AmountMismatch):
            services.apply_status(p.reference, "SUCCESS", amount=1, currency="XOF")
        p.refresh_from_db()
        self.assertEqual(p.status, "PENDING")
        # L'exception est levée APRÈS la fin de la transaction : l'anomalie est bien enregistrée.
        self.assertTrue(Anomaly.objects.filter(payment=p, state="OPEN").exists())

    def test_anomaly_without_payment_requires_a_subject(self):
        with self.assertRaises(ValueError):
            services.flag_anomaly(Anomaly.Kind.UNKNOWN_REFERENCE, "détail")

    def test_resolve_anomaly_keeps_a_trace_and_a_recurrence_opens_a_new_one(self):
        p = self.create()
        self.webhook(p, amount=1, event_id="e1")
        anomaly = Anomaly.objects.get()

        self.assertTrue(services.resolve_anomaly(anomaly.pk, "Vérifié avec le prestataire"))
        anomaly.refresh_from_db()
        self.assertEqual(anomaly.state, "RESOLVED")
        self.assertEqual(anomaly.resolution_note, "Vérifié avec le prestataire")
        self.assertIsNotNone(anomaly.resolved_at)
        self.assertTrue(p.events.filter(kind="ANOMALY_RESOLVED").exists())
        self.assertTrue(p.events.filter(kind="ANOMALY").exists())
        self.assertFalse(services.resolve_anomaly(anomaly.pk, "déjà fait"))  # déjà résolue

        self.webhook(p, amount=1, event_id="e2")  # le problème se reproduit
        self.assertEqual(Anomaly.objects.count(), 2)
        self.assertEqual(Anomaly.objects.filter(state="OPEN").count(), 1)

    def test_database_allows_only_one_open_anomaly_per_problem(self):
        services.flag_anomaly(Anomaly.Kind.UNKNOWN_REFERENCE, "x", subject="fake:abc")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Anomaly.objects.create(
                kind="UNKNOWN_REFERENCE", fingerprint="UNKNOWN_REFERENCE::fake:abc", state="OPEN"
            )


# --------------------------------------------------------------------------
# Administration
# --------------------------------------------------------------------------
class AdminTests(BaseTestCase):
    def test_phone_search(self):
        p = self.create()
        admin_obj = site._registry[Payment]
        results, _ = admin_obj.get_search_results(RequestFactory().get("/"), Payment.objects.all(), "97000000")
        self.assertEqual(list(results), [p])

    def test_changelist_flags_open_anomalies_and_pending_announcements(self):
        clean = self.create(caller_reference="a")
        flagged = self.create(caller_reference="b")
        self.webhook(flagged, amount=1)  # anomalie ouverte
        waiting = self.create(caller_reference="c")
        # Sans envoi après commit : l'annonce reste à livrer.
        services.apply_status(waiting.reference, "SUCCESS", amount=waiting.amount, currency=waiting.currency)

        queryset = site._registry[Payment].get_queryset(RequestFactory().get("/"))
        rows = {payment.pk: payment for payment in queryset}
        self.assertFalse(rows[clean.pk].has_open_anomaly)
        self.assertFalse(rows[clean.pk].has_pending_announcement)
        self.assertTrue(rows[flagged.pk].has_open_anomaly)
        self.assertTrue(rows[waiting.pk].has_pending_announcement)

    def test_saving_a_resolution_note_resolves_through_the_service(self):
        p = self.create()
        self.webhook(p, amount=1)
        anomaly = Anomaly.objects.get()

        admin_obj = site._registry[Anomaly]
        request = RequestFactory().post("/")
        request.user = mock.Mock()
        request.user.get_username.return_value = "ops"
        form = mock.Mock()
        form.cleaned_data = {"resolution_note": "  Vérifié, remboursé  "}
        with mock.patch.object(admin_obj, "message_user"):
            admin_obj.save_model(request, anomaly, form, change=True)

        anomaly.refresh_from_db()
        self.assertEqual(anomaly.state, "RESOLVED")
        self.assertEqual(anomaly.resolution_note, "Vérifié, remboursé")
        self.assertEqual(p.events.get(kind="ANOMALY_RESOLVED").source, "admin:ops")
