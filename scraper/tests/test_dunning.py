"""Dunning email: wording, who gets it, and that a failure never escapes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dunning  # noqa: E402


def ident(t="subscription.past_due"):
    return {"type": t, "customer_id": "cus_1", "subscription_id": "sub_1"}


def evt(email="a@example.com", ends="2026-12-20T10:00:00Z"):
    return {"data": {"customer": {"email": email}, "past_due_ends_at": ends}}


class Message(unittest.TestCase):
    def test_past_due_names_the_deadline_and_keeps_access(self):
        title, body = dunning.message("subscription.past_due", evt()["data"], "https://p/x")
        self.assertIn("did not go through", title)
        self.assertIn("until 20 Dec 2026", body)
        self.assertIn("https://p/x", body)

    def test_past_due_without_a_deadline_still_reads_well(self):
        _, body = dunning.message("subscription.past_due", {}, "")
        self.assertIn("for now", body)
        self.assertIn("Plan settings", body)          # no portal link: points at the app

    def test_on_hold_says_access_is_paused(self):
        title, body = dunning.message("subscription.on_hold", {}, "https://p/x")
        self.assertIn("on hold", title)
        self.assertIn("paused", body)

    def test_other_events_have_no_message(self):
        self.assertIsNone(dunning.message("subscription.active", {}, ""))


class Notify(unittest.TestCase):
    def run_it(self, i, e, portal=lambda c: "https://p/" + c):
        sent = []
        out = dunning.notify(i, e, portal=portal, send=lambda *a: sent.append(a))
        return out, sent

    def test_sends_one_email_with_the_portal_link(self):
        out, sent = self.run_it(ident(), evt())
        self.assertEqual(out, "sent")
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][0], "a@example.com")
        self.assertIn("https://p/cus_1", sent[0][2])

    def test_no_address_sends_nothing(self):
        out, sent = self.run_it(ident(), evt(email=""))
        self.assertTrue(out.startswith("skipped"))
        self.assertEqual(sent, [])

    def test_other_event_sends_nothing(self):
        out, sent = self.run_it(ident("payment.failed"), evt())
        self.assertTrue(out.startswith("skipped"))
        self.assertEqual(sent, [])

    def test_a_dead_portal_still_sends_without_the_link(self):
        def boom(_):
            raise RuntimeError("dodo down")
        out, sent = self.run_it(ident("subscription.on_hold"), evt(), portal=boom)
        self.assertEqual(out, "sent")
        self.assertIn("Plan settings", sent[0][2])

    def test_a_dead_mail_provider_is_reported_not_raised(self):
        def boom(*a):
            raise RuntimeError("resend down")
        out = dunning.notify(ident(), evt(), portal=lambda c: "", send=boom)
        self.assertEqual(out, "failed")


if __name__ == "__main__":
    unittest.main()
