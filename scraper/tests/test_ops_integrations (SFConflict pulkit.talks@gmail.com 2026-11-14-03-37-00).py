"""Ops console integrations: parsing, degradation, diagnose_role_telemetry and the referral payout section."""
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import ops_integrations as oi
import referral_payouts as rp

DASH = (Path(__file__).resolve().parent.parent / "dashboard.py").read_text(encoding="utf-8")


class Integrations(unittest.TestCase):
    def test_axiom_tabular_is_turned_into_rows(self):
        res = {"tables": [{"fields": [{"name": "event"}, {"name": "count"}],
                           "columns": [["a", "b"], [3, 1]]}]}
        self.assertEqual(oi.axiom_rows(res), (["event", "count"], [["a", 3], ["b", 1]]))
        self.assertEqual(oi.axiom_rows({"tables": [{"fields": [], "columns": []}]}), ([], []))

    def test_unconfigured_sources_say_so_and_never_raise(self):
        with mock.patch.dict(os.environ, {k: "" for k in (
                "AXIOM_TOKEN", "SENTRY_AUTH_TOKEN", "POSTHOG_PERSONAL_API_KEY")}):
            for fn in (oi.axiom_sections, oi.sentry_sections, oi.posthog_sections):
                self.assertEqual(fn()[0]["state"], "not_configured")

    def test_a_failing_provider_is_reported_not_raised(self):
        def boom(*a, **k):
            raise urllib.error.HTTPError("u", 403, "no", {}, None)
        with mock.patch.dict(os.environ, {"AXIOM_TOKEN": "t", "AXIOM_DATASET": "d"}):
            secs = oi.axiom_sections(http=boom)
        self.assertTrue(all(s["state"] == "failed" for s in secs))
        self.assertIn("403", secs[0]["detail"])

    def test_sentry_rows(self):
        issues = [{"shortId": "A-1", "title": "boom", "count": "5", "userCount": 2, "level": "error",
                   "lastSeen": "2026-10-07T10:00:00Z", "permalink": "https://sentry.io/x"}]
        env = {"SENTRY_AUTH_TOKEN": "t", "SENTRY_ORG": "o", "SENTRY_PROJECT": "p"}
        with mock.patch.dict(os.environ, env):
            sec = oi.sentry_sections(http=lambda *a, **k: issues)[0]
        self.assertEqual(sec["rows"][0][0], "A-1")

    def test_diagnose_role_telemetry_graceful_fallback(self):
        with mock.patch.dict(os.environ, {k: "" for k in (
                "AXIOM_TOKEN", "SENTRY_AUTH_TOKEN", "POSTHOG_PERSONAL_API_KEY")}):
            diag = oi.diagnose_role_telemetry({"id": 123, "company": "Acme", "target_id": "tgt"})
            self.assertEqual(diag["company"], "Acme")
            self.assertEqual(diag["target_id"], "tgt")
            self.assertIn("sources", diag)
            for src in ("axiom", "sentry", "posthog"):
                self.assertIn(src, diag["sources"])
                self.assertEqual(diag["sources"][src]["status"], "not_configured")


class Referrals(unittest.TestCase):
    def test_code_validation(self):
        self.assertEqual(rp.validate_code(" Ref_Chengs-26 "), ("ref_chengs-26", None))
        for bad in ("", "abc", "has space", "x" * 25, "-lead", "admin", "a/b"):
            self.assertIsNone(rp.validate_code(bad)[0], bad)

    def test_ops_console_shows_cash_payouts_not_coins(self):
        self.assertIn('panel("referrals", "Referral payouts"', DASH)
        self.assertNotIn('"Referral coins"', DASH)
        self.assertNotIn("refEdit", DASH)
        self.assertIn("Mark paid", DASH)
        self.assertIn("payeeCell", DASH)

    def test_code_edit_moves_referred_users_and_rewards(self):
        self.assertIn('UPDATE users SET referred_by_code = %s WHERE referred_by_code = %s', DASH)
        self.assertIn('UPDATE referral_rewards SET referral_code = %s WHERE referral_code = %s', DASH)

    def test_feed_widening_covers_explicit_chips_when_empty(self):
        self.assertIn('scored_jobs = build_feed_relaxed(', DASH)
        self.assertIn('"widened": bool(', DASH)


if __name__ == "__main__":
    unittest.main()
