"""How many letters may go out, through whom: the reserves, the brake, and the switch between providers."""
import os
import sys
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import mail_budget as M

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def resend(n, day="2026-12-06"):
    return lambda: {"data": [{"created_at": f"{day} 08:00:00+00"}] * n}


def brevo(today=0, credits=None, week=None):
    def fetch(path):
        if "days=1" in path:
            return {"requests": today}
        if "days=7" in path:
            return week or {}
        return {"plan": [{"creditsType": "sendLimit", "credits": credits}] if credits is not None else []}
    return fetch


def down(*_):
    raise OSError("down")


class Room(unittest.TestCase):
    def test_outreach_and_account_mail_keep_their_share(self):
        self.assertEqual(M.brevo_left(brevo(0)), 200)              # 300 less 100 for outreach
        self.assertEqual(M.brevo_left(brevo(150, credits=120)), 20)
        self.assertEqual(M.brevo_left(brevo(290)), 0)
        self.assertEqual(M.resend_left(NOW, resend(10)), 55)       # 100 less 35 less 10
        self.assertEqual(M.resend_left(NOW, resend(80)), 0)
        self.assertEqual(M.resend_left(NOW, resend(99, "2026-12-05")), 65)

    def test_a_provider_that_cannot_be_read_is_full(self):
        self.assertEqual((M.brevo_left(down), M.resend_left(NOW, down)), (0, 0))

    def test_complaints_and_dead_addresses_stop_everything(self):
        self.assertEqual(M.unhealthy(brevo(week={"requests": 400, "spamReports": 1, "hardBounces": 5})), "")
        self.assertEqual(M.unhealthy(brevo(week={"requests": 1000, "spamReports": 2})), "")
        self.assertIn("complaints", M.unhealthy(brevo(week={"requests": 400, "spamReports": 2})))
        self.assertIn("dead", M.unhealthy(brevo(week={"requests": 100, "hardBounces": 6})))
        self.assertEqual(M.unhealthy(brevo(week={"requests": 10, "hardBounces": 2})), "")


class Send(unittest.TestCase):
    def _send(self, pool, marketing, campaign="r1"):
        with mock.patch.object(M.email_alerts, "send_marketing", side_effect=marketing) as b, \
                mock.patch.object(M.email_alerts, "send_campaign", return_value=campaign) as r:
            try:
                return pool.send("a@example.com", "s", "t", "h")[0], b, r
            except urllib.error.HTTPError:
                return "raised", b, r

    def test_brevo_first_then_resend_and_never_past_the_cap(self):
        pool = M.Pool(1, 5, 2)
        self.assertEqual(self._send(pool, ["b1"])[0], "brevo")
        self.assertEqual(self._send(pool, ["b2"])[0], "resend")
        self.assertEqual(pool.left, 0)
        with self.assertRaises(RuntimeError):
            self._send(pool, ["b3"])

    def test_only_a_clean_refusal_moves_to_the_other_provider(self):
        err = lambda code: urllib.error.HTTPError("u", code, "x", {}, None)  # noqa: E731
        pool = M.Pool(9, 5, 9)
        self.assertEqual(self._send(pool, err(500))[0], "raised")      # Brevo may have sent it
        self.assertEqual((pool.brevo, pool.resend), (9, 5))
        self.assertEqual(self._send(pool, err(402))[0], "resend")
        self.assertEqual((pool.brevo, pool.resend), (0, 4))


if __name__ == "__main__":
    unittest.main()
