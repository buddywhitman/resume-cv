"""B2B tier enforcement: the pilot clock, the research tier, and the history cap
on the web workspace's trial seats (the /v1 API cap is covered in test_v1_intel_api)."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import api_keys  # noqa: E402
import organizations as O  # noqa: E402

UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 11, 16, 12, 0, tzinfo=UTC)
SRC = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dashboard.py"),
           encoding="utf-8").read()


class TestTrialClock(unittest.TestCase):
    def test_trial_runs_thirty_days_from_creation(self):
        made = NOW - datetime.timedelta(days=29, hours=23)
        self.assertFalse(O.trial_state("trial", made, None, NOW)["trial_expired"])
        made = NOW - datetime.timedelta(days=30, minutes=1)
        self.assertTrue(O.trial_state("trial", made, None, NOW)["trial_expired"])

    def test_explicit_extension_wins_over_created_at(self):
        made = NOW - datetime.timedelta(days=90)
        later = NOW + datetime.timedelta(days=5)
        st = O.trial_state("trial", made, later, NOW)
        self.assertFalse(st["trial_expired"])
        self.assertEqual(st["trial_ends_at"], later)

    def test_paid_tiers_have_no_clock(self):
        old = NOW - datetime.timedelta(days=900)
        for tier in ("research", "team", "enterprise"):
            st = O.trial_state(tier, old, None, NOW)
            self.assertFalse(st["trial"])
            self.assertFalse(st["trial_expired"])

    def test_naive_timestamps_are_treated_as_utc(self):
        made = datetime.datetime(2026, 10, 1)
        self.assertTrue(O.trial_state("trial", made, None, NOW)["trial_expired"])

    def test_expired_trial_is_refused_with_its_own_message(self):
        with self.assertRaises(api_keys.AuthError) as cm:
            api_keys._refuse_expired_trial({"trial_expired": True, "tier": "trial"})
        self.assertEqual(cm.exception.status, 403)
        self.assertTrue(cm.exception.extra.get("trial_ended"))
        self.assertIn("pilot has ended", str(cm.exception))
        api_keys._refuse_expired_trial({"trial_expired": False, "tier": "trial"})
        api_keys._refuse_expired_trial(None)


class TestTierTable(unittest.TestCase):
    def test_research_matches_team_entitlements(self):
        self.assertEqual(O.TIERS["research"], O.TIERS["team"])

    def test_approved_ladder_entitlements(self):
        t = O.TIERS
        self.assertEqual((t["trial"]["seats"], t["trial"]["api_calls_per_day"]), (2, 500))
        self.assertIsNone(t["trial"]["intel_history_days"])       # pilots see the whole panel
        self.assertFalse(t["trial"]["datasets"])
        self.assertFalse(t["trial"]["bulk_export"])
        for tier in ("research", "team"):
            self.assertEqual((t[tier]["seats"], t[tier]["api_calls_per_day"]), (5, 20000))
            self.assertIsNone(t[tier]["intel_history_days"])
            self.assertTrue(t[tier]["datasets"])
        self.assertEqual(t["enterprise"]["seats"], 25)
        self.assertIsNone(t["enterprise"]["api_calls_per_day"])

    def test_clamp_days(self):
        trial, team = {"intel_history_days": 30}, O.TIERS["team"]        # a tier that carries a cap
        self.assertEqual(O.clamp_days("180", trial), "30")
        self.assertEqual(O.clamp_days("", trial), "30")
        self.assertEqual(O.clamp_days("abc", trial), "30")
        self.assertEqual(O.clamp_days("7", trial), "7")
        self.assertEqual(O.clamp_days("180", team), "180")


class TestCapIntelQuery(unittest.TestCase):
    def setUp(self):
        import dashboard
        self.d, self.trial, self.team = dashboard, {"intel_history_days": 30}, O.TIERS["team"]

    def test_trial_windows_are_all_clamped(self):
        q = self.d.cap_intel_query("flow", {"days": ["0"], "weeks": ["12"]}, self.trial)
        self.assertEqual((q["days"], q["weeks"], q["_hist"]), (["1"], ["5"], ["30"]))
        q = self.d.cap_intel_query("company", {"name": ["X"], "_hist": ["999"]}, self.trial)
        self.assertEqual(q["_hist"], ["30"])

    def test_earnings_refused_for_trial_but_not_paid(self):
        self.assertIsNone(self.d.cap_intel_query("earnings", {}, self.trial))
        self.assertEqual(self.d.cap_intel_query("earnings", {"a": ["1"]}, self.team), {"a": ["1"]})


class TestWorkspaceGateWiring(unittest.TestCase):
    def test_workspace_clamps_trial_seats_and_reports_ended_trials(self):
        handler = SRC.split('elif path.startswith("/api/intel/"):')[1].split("elif path ==")[0]
        # the trial cap lives in intel_seat_checks, shared with the POST portfolio route
        self.assertIn("self.intel_seat_checks(seat_ent, sub, query)", handler)
        checks = SRC.split("def intel_seat_checks(")[1].split("\n    def ")[0]
        self.assertIn("cap_intel_query(sub, query, seat_ent)", checks)
        self.assertIn("trial_ended", handler)
        gate = SRC.split("def intel_gate(self, conn, clerk_id")[1].split("\n    def ")[0]
        self.assertIn('seat.get("trial_expired")', gate)

    def test_membership_and_entitlements_both_compute_the_clock(self):
        self.assertIn("trial_state(", open(O.__file__, encoding="utf-8").read())
        self.assertIn("_refuse_expired_trial(ent)", open(api_keys.__file__, encoding="utf-8").read())

    def test_admin_can_extend_a_trial(self):
        self.assertIn('action == "extend-trial"', SRC)



class NewPilotsAreFifteenDays(unittest.TestCase):
    """Owner, 25 Dec 2026. An organisation promised 30 days before that keeps them."""

    def test_a_new_trial_stores_its_own_end_date(self):
        src = open(O.__file__, encoding="utf-8").read()
        self.assertEqual(O.PILOT_DAYS, 15)
        self.assertIn("CASE WHEN %s = 'trial' THEN NOW() + make_interval(days => %s) END", src)

    def test_an_older_organisation_keeps_its_thirty_days(self):
        made = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
        st = O.trial_state("trial", made, None, now=made + datetime.timedelta(days=20))
        self.assertFalse(st["trial_expired"])

    def test_no_public_page_promises_another_length(self):
        import b2b_pages
        import campus
        import re
        here = os.path.dirname(os.path.abspath(b2b_pages.__file__))
        for name in ("b2b_pages.py", "campus.py", "demo_videos.py", "help_content.py"):
            text = open(os.path.join(here, name), encoding="utf-8").read()
            self.assertEqual(re.findall(r"(?:30|60|90)[- ]days? (?:free|trial|pilot)|day 60", text), [], name)
        self.assertEqual(campus.PILOT_DAYS, 15)


if __name__ == "__main__":
    unittest.main()
