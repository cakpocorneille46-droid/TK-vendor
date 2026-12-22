"""Connecteur FedaPay, avec des réponses HTTP simulées (aucun appel réel)."""
import hashlib
import hmac
import json
import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import requests
from django.test import SimpleTestCase

from .exceptions import InvalidPayment, InvalidWebhook, ProviderRejected, ProviderUnavailable
from .providers.fedapay import FedaPayProvider

SECRET = "wh_test"


def reply(status=200, body=None):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body if body is not None else {}).encode()
    return response


CREATED = reply(200, {"v1/transaction": {"id": 42, "status": "pending"}})
TOKEN = reply(200, {"token": "tok", "url": "https://x"})
DESTINATION = {"phone": "+2290197000001", "network": "MTN", "country": "BJ",
               "first_name": "Ada", "last_name": "K", "email": "a@example.com"}


class FedaPayTests(SimpleTestCase):
    def setUp(self):
        self.provider = FedaPayProvider("fedapay", {"SECRET_KEY": "sk", "WEBHOOK_SECRET": SECRET, "ENVIRONMENT": "sandbox"})
        self.payment = SimpleNamespace(
            reference=uuid.uuid4(), amount=200, currency="XOF", label="Ticket", provider_payment_id="",
            metadata={"phone_number": "+2290197000001", "operator": "MTN", "country": "BJ"},
        )

    def http(self, *replies):
        patcher = patch("payments.providers.fedapay.requests.request", side_effect=replies)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_initiate(self):
        http = self.http(CREATED, TOKEN, reply())
        self.assertEqual(self.provider.initiate(self.payment).provider_payment_id, "42")
        urls = [call.args[1].removeprefix("https://sandbox-api.fedapay.com/v1") for call in http.call_args_list]
        self.assertEqual(urls, ["/transactions", "/transactions/42/token", "/mtn_open"])
        self.assertEqual(http.call_args.kwargs["json"], {
            "token": "tok", "phone_number": {"number": "+2290197000001", "country": "bj"}})

    def test_failure_before_the_debit_is_certain(self):
        for replies in ([requests.Timeout()], [reply(500)], [CREATED, requests.ConnectionError()], [CREATED, reply(200)]):
            with self.subTest(replies), self.assertRaises(ProviderRejected):
                self.http(*replies)
                self.provider.initiate(self.payment)

    def test_failure_during_the_debit_is_ambiguous(self):
        for last in (requests.Timeout(), reply(502)):
            with self.subTest(last), self.assertRaises(ProviderUnavailable):
                self.http(CREATED, TOKEN, last)
                self.provider.initiate(self.payment)

    def test_missing_key_or_network(self):
        with self.assertRaises(ProviderRejected):
            FedaPayProvider("fedapay", {}).initiate(self.payment)
        with self.assertRaises(InvalidPayment):
            self.provider.validate_metadata("MOBILE_MONEY", {**self.payment.metadata, "operator": "ORANGE"})

    def test_statuses(self):
        for theirs, ours in {"pending": "PENDING", "approved": "SUCCESS", "transferred": "SUCCESS",
                             "declined": "FAILED", "canceled": "FAILED", "refunded": "REFUNDED",
                             "nouveau": "UNKNOWN"}.items():
            with self.subTest(theirs):
                self.http(reply(200, {"v1/transaction": {"id": 1, "status": theirs, "amount": 200.0, "currency_id": 1}}))
                result = self.provider.fetch_status(self.payment)
                self.assertEqual((result.status, result.amount, result.currency), (ours, 200, "XOF"))

    def test_status_is_found_by_our_reference(self):
        http = self.http(reply(404))
        self.assertEqual(self.provider.fetch_status(self.payment).status, "UNKNOWN")
        self.assertTrue(http.call_args.args[1].endswith(f"/transactions/merchant/{self.payment.reference}"))

    def sign(self, body, age=0, secret=SECRET):
        stamp = str(int(time.time()) - age)
        digest = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
        return {"X-Fedapay-Signature": f"t={stamp},s={digest}"}

    def test_signature(self):
        body = b'{"a":1}'
        self.assertTrue(self.provider.verify_signature(body, self.sign(body)))
        for headers in ({}, self.sign(b"autre"), self.sign(body, age=600), self.sign(body, secret="faux"),
                        {"X-Fedapay-Signature": "t=é,s=é"}):
            with self.subTest(headers):
                self.assertFalse(self.provider.verify_signature(body, headers))
        self.assertFalse(FedaPayProvider("fedapay", {}).verify_signature(body, self.sign(body, secret="")))

    def test_webhook(self):
        entity = {"id": 42, "status": "approved", "merchant_reference": "ref"}
        for form in (entity, json.dumps(entity)):
            notice = self.provider.parse_webhook(json.dumps({"id": 7, "name": "transaction.approved", "entity": form}).encode())
            self.assertEqual((notice.event_id, notice.provider_payment_id, notice.reference, notice.status),
                             ("7", "42", "ref", "SUCCESS"))
        for body in (b"x", b"[]", b'{"name":"payout.sent","entity":{"id":1}}'):
            with self.subTest(body), self.assertRaises(InvalidWebhook):
                self.provider.parse_webhook(body)

    def send(self):
        return self.provider.send_payout(amount=1000, currency="XOF", destination=DESTINATION,
                                         reference="R", idempotency_key="k")

    def test_payout(self):
        self.http(reply(200, {"v1/payout": {"id": 9}}), reply(200, {"payouts": [{"id": 9, "status": "started"}]}))
        result = self.send()
        self.assertEqual((result.provider_payout_id, result.status), ("9", "PENDING"))
        self.http(reply(200, {"v1/payout": {"id": 9, "status": "sent"}}))
        self.assertEqual(self.provider.fetch_payout(provider_payout_id="9", reference="R").status, "SUCCESS")

    def test_payout_errors(self):
        self.http(requests.Timeout())
        with self.assertRaises(ProviderRejected):
            self.send()
        self.http(reply(200, {"v1/payout": {"id": 9}}), requests.Timeout())
        with self.assertRaises(ProviderUnavailable) as caught:
            self.send()
        self.assertEqual(caught.exception.provider_payout_id, "9")
