"""BL-02: Dodo webhooks become PostHog billing events keyed by the Clerk id.

Covers the pure mapping (billing_events.analytics_for) and the wiring in the webhook:
payments and subscriptions are recorded as soon as they verify, refunds and disputes only
once apply_dodo_event has resolved whose payment it was, and every event carries the
webhook-id as its insert id so Dodo's retries are one event, not two payments.
"""
import datetime
import io
import json
import os
import sys
import unittest
from email.message import Message
from unittest import mock

os.environ.setdefault("SKIP_DB_POOL", "true")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import billing_events as B  # noqa: E402


def ident(type_, clerk="user_1", tier="pro", **kw):
    base = {"type": type_, "clerk_id": clerk, "customer_id": "cus_1", "subscription_id": "sub_1",
            "payment_id": "pay_1", "is_partial": False, "tier": tier, "coin_redemption": ""}
    base.update(kw)
    return base


class Mapping(unittest.TestCase):
    def test_payment_succeeded_is_revenue_in_major_units(self):
        evt = {"timestamp": "2026-12-15T10:00:00Z",
               "data": {"total_amount": 49900, "currency": "inr", "payment_method": "upi",
                        "metadata": {"tier": "pro", "interval": "yearly", "clerk_id": "user_1"}}}
        b = B.analytics_for(evt, ident("payment.succeeded"))
        self.assertEqual(b["event"], "payment_succeeded")
        self.assertEqual(b["distinct_id"], "user_1")
        p = b["properties"]
        self.assertEqual((p["revenue"], p["currency"], p["amount_minor"]), (499.0, "INR", 49900))
        self.assertEqual(p["billing_interval"], "yearly")
        self.assertEqual(b["set"]["plan_tier"], "pro")
        self.assertEqual(b["set"]["paid_at"], "2026-12-15")
        self.assertEqual(b["set_once"], {"first_paid_at": "2026-12-15"})
        self.assertEqual(b["timestamp"], datetime.datetime(2026, 12, 15, 10, tzinfo=datetime.timezone.utc))

    def test_zero_decimal_currency(self):
        self.assertEqual(B.major_units(1200, "JPY"), 1200.0)
        self.assertEqual(B.major_units(1299, "USD"), 12.99)
        self.assertIsNone(B.major_units(None, "USD"))

    def test_refund_and_dispute_are_negative_revenue(self):
        for t, name in (("refund.succeeded", "refund_issued"), ("dispute.lost", "dispute_lost")):
            b = B.analytics_for({"data": {"amount": 1000, "currency": "USD"}}, ident(t, clerk=""))
            self.assertEqual(b["event"], name)
            self.assertEqual(b["properties"]["revenue"], -10.0)
            self.assertIn("refunded_at", b["set"])
            self.assertNotIn("plan_tier", b["set"])

    def test_cancellations_keep_the_reason(self):
        for t in ("subscription.cancelled", "subscription.canceled", "subscription.expired"):
            b = B.analytics_for({"data": {}}, ident(t))
            self.assertEqual(b["event"], "subscription_cancelled")
            self.assertEqual(b["properties"]["reason"], t)
            self.assertNotIn("revenue", b["properties"])

    def test_failures_carry_the_error(self):
        b = B.analytics_for({"data": {"error_code": "card_declined", "charge_type": "renewal"}},
                            ident("subscription.on_hold"))
        self.assertEqual(b["event"], "payment_failed")
        self.assertEqual(b["properties"]["error_code"], "card_declined")
        self.assertIn("last_payment_failed_at", b["set"])

    def test_ignored_types(self):
        for t in ("subscription.past_due", "customer.created", ""):
            self.assertIsNone(B.analytics_for({"data": {}}, ident(t)))

    def test_no_property_collides_with_the_sdk(self):
        b = B.analytics_for({"data": {"total_amount": 1}}, ident("payment.succeeded"))
        for reserved in ("event", "distinct_id", "timestamp", "insert_id", "uuid"):
            self.assertNotIn(reserved, b["properties"])

    def test_distinct_id_falls_back_to_the_customer(self):
        b = B.analytics_for({"data": {}}, ident("payment.failed", clerk=""))
        self.assertEqual(b["distinct_id"], "cus_1")
        b = B.analytics_for({"data": {}}, ident("refund.succeeded", clerk=""), clerk_id="user_9")
        self.assertEqual(b["distinct_id"], "user_9")


class Webhook(unittest.TestCase):
    """Drives the real POST handler with the signature check and the database stubbed."""

    @classmethod
    def setUpClass(cls):
        import dashboard
        cls.D = dashboard

    def post(self, evt, wid="wh_1", db=True, apply=None):
        D = self.D
        h = object.__new__(D.DashboardHandler)
        raw = json.dumps(evt).encode()
        h.rfile, h.wfile = io.BytesIO(raw), io.BytesIO()
        h.path, h.command = "/webhook/dodo", "POST"
        h.request_version, h.requestline = "HTTP/1.1", "POST /webhook/dodo HTTP/1.1"
        h.client_address = ("127.0.0.1", 0)
        h.headers = Message()
        for k, v in {"Accept-Encoding": "identity", "Content-Type": "application/json",
                     "Content-Length": str(len(raw)), "webhook-id": wid}.items():
            h.headers[k] = v
        h.log_message = lambda *a, **k: None
        captured, identified = [], []
        pool = mock.Mock() if db else None
        with mock.patch.object(D, "verify_dodo_webhook", lambda body, headers: evt), \
             mock.patch.object(D, "db_pool", pool), \
             mock.patch.object(D.webhook_handlers, "record_event", lambda *a: True), \
             mock.patch.object(D.dunning, "notify", lambda *a: None), \
             mock.patch.object(D, "apply_dodo_event", lambda i: apply), \
             mock.patch.object(D.analytics, "capture",
                               lambda e, who, **kw: captured.append((e, who, kw))), \
             mock.patch.object(D.analytics, "identify",
                               lambda who, **kw: identified.append((who, kw))):
            h._do_POST()
        status = int(h.wfile.getvalue().decode("latin-1").split()[1])
        return status, captured, identified

    def test_payment_succeeded_is_sent_once_with_the_webhook_id(self):
        evt = {"type": "payment.succeeded", "timestamp": "2026-12-15T10:00:00Z",
               "data": {"total_amount": 900, "currency": "USD",
                        "metadata": {"clerk_id": "user_1", "tier": "pro"}}}
        status, cap, ids = self.post(evt)
        self.assertEqual(status, 200)
        names = [c[0] for c in cap]
        self.assertEqual(names.count("payment_succeeded"), 1)
        e, who, kw = next(c for c in cap if c[0] == "payment_succeeded")
        self.assertEqual(who, "user_1")
        self.assertEqual(kw["insert_id"], "dodo:wh_1")
        self.assertEqual(kw["revenue"], 9.0)
        self.assertEqual(ids[0][0], "user_1")
        self.assertEqual(ids[0][1]["set_once"], {"first_paid_at": "2026-12-15"})

    def test_refund_waits_for_the_resolved_account(self):
        evt = {"type": "refund.succeeded", "data": {"amount": 500, "currency": "USD",
                                                     "payment_id": "pay_1"}}
        status, cap, _ = self.post(evt, apply=("user_7", "free", "down"))
        self.assertEqual(status, 200)
        refunds = [c for c in cap if c[0] == "refund_issued"]
        self.assertEqual(len(refunds), 1)
        self.assertEqual(refunds[0][1], "user_7")
        self.assertEqual(refunds[0][2]["revenue"], -5.0)

    def test_refund_without_a_database_is_not_recorded_before_the_retry(self):
        evt = {"type": "refund.succeeded", "data": {"amount": 500, "payment_id": "pay_1"}}
        status, cap, _ = self.post(evt, db=False)
        self.assertEqual(status, 503)
        self.assertFalse([c for c in cap if c[0] == "refund_issued"])

    def test_payment_failed_still_recorded(self):
        evt = {"type": "payment.failed", "data": {"error_code": "card_declined",
                                                   "metadata": {"clerk_id": "user_2"}}}
        status, cap, _ = self.post(evt)
        self.assertEqual(status, 200)
        self.assertEqual([c[1] for c in cap if c[0] == "payment_failed"], ["user_2"])


if __name__ == "__main__":
    unittest.main()
