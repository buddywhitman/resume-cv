"""analytics.capture() and identify() must accept any property name.

The Dodo webhook passed event=<dodo event type> as a property, which collided with
capture()'s own `event` parameter: every payment.failed delivery raised
"capture() got multiple values for argument 'event'" (Sentry PYTHON-5J).
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, str(Path(__file__).parent.parent))
import analytics  # noqa: E402


class CaptureSignature(unittest.TestCase):
    def test_property_named_event_does_not_raise(self):
        client = mock.Mock()
        with mock.patch.object(analytics, "_initialised", True), \
                mock.patch.object(analytics, "_client", client):
            analytics.capture("payment_failed", "user_1", event="payment.failed",
                              distinct_id="ignored-property")
        client.capture.assert_called_once()
        args, kwargs = client.capture.call_args
        # Keywords only: posthog 3.x is capture(distinct_id, event, ...), 4+ capture(event, ...).
        self.assertEqual(args, ())
        self.assertEqual(kwargs["event"], "payment_failed")
        self.assertEqual(kwargs["properties"]["event"], "payment.failed")
        self.assertEqual(kwargs["distinct_id"], "user_1")

    def test_work_permission_goes_to_analytics_and_not_to_the_server_logs(self):
        logs, client = mock.Mock(), mock.Mock()
        with mock.patch.dict(sys.modules, {"axiom_sink": logs}), mock.patch.object(analytics, "_initialised", True), \
                mock.patch.object(analytics, "_client", client), mock.patch.object(analytics, "_send") as sent:
            analytics.identify("user_1", plan_tier="pro", us_work_status="opt", permission_end="2027-06", permission_months_left=6)
        self.assertEqual(logs.send_event.call_args[0][1]["set"], {"plan_tier": "pro"})
        self.assertEqual(sent.call_args[0][2]["$set"]["us_work_status"], "opt")

    def test_axiom_mirror_keeps_the_event_name(self):
        sent = {}
        fake = mock.Mock(send_event=lambda kind, payload: sent.update(payload))
        with mock.patch.dict(sys.modules, {"axiom_sink": fake}), \
                mock.patch.object(analytics, "_initialised", False):
            analytics.capture("payment_failed", "user_1", event="payment.failed")
        self.assertEqual(sent["event"], "payment_failed")
        self.assertEqual(sent["distinct_id"], "user_1")

    def test_identify_accepts_distinct_id_property(self):
        client = mock.Mock()
        with mock.patch.object(analytics, "_initialised", True), \
                mock.patch.object(analytics, "_client", client):
            analytics.identify("user_1", distinct_id="x", plan_tier="pro")
        client.capture.assert_called_once()

    def test_dodo_webhook_does_not_pass_event_kwarg(self):
        """The webhook's billing events go through billing_events, whose properties are
        named dodo_event, never event."""
        import billing_events
        bill = billing_events.analytics_for(
            {"data": {"error_code": "x"}}, {"type": "payment.failed", "clerk_id": "u"})
        self.assertNotIn("event", bill["properties"])
        self.assertEqual(bill["properties"]["dodo_event"], "payment.failed")


if __name__ == "__main__":
    unittest.main()
