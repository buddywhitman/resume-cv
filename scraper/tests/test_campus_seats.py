"""Campus pilot seats (BL-22 slice 2, part A): tiers, tokens, the join page, and that every paywall
honours a running seat. The join/limit/revoke/expiry logic was exercised on Postgres (PR body)."""
import datetime
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import campus_seats as cs  # noqa: E402

SRC = open(os.path.join(os.path.dirname(__file__), "..", "dashboard.py"), encoding="utf-8").read()
APP = open(os.path.join(os.path.dirname(__file__), "..", "src", "app.js"), encoding="utf-8").read()
COHORT = {"id": 7, "name": "Example <College>", "token": "a" * 24, "batch_year": 2027,
          "degrees": ["btech"], "branches": ["CSE", "ECE"], "seat_limit": 300,
          "starts_on": datetime.date(2026, 12, 1), "ends_on": datetime.date(2027, 3, 1), "is_active": True}


class Tiers(unittest.TestCase):
    def test_a_seat_is_pro_and_never_lowers_or_raises_past_pro(self):
        seat = {"cohort_id": 1, "name": "X", "ends_on": "2027-03-01"}
        self.assertEqual(cs.effective_tier("free", seat), "pro")
        self.assertEqual(cs.effective_tier("free", None), "free")
        self.assertEqual(cs.effective_tier("ultimate", seat), "ultimate")
        self.assertEqual(cs.effective_tier(None, seat), "pro")


class Tokens(unittest.TestCase):
    def test_malformed_tokens_never_reach_the_database(self):
        class Boom:
            def execute(self, *a):
                raise AssertionError("queried")
        for t in ("", "short", "x" * 80, "has space aaaaaaaaaaaaaaa", "../../etc/passwd/aaaaaaa"):
            self.assertIsNone(cs.by_token(Boom(), t))

    def test_join_needs_a_signed_in_person(self):
        self.assertEqual(cs.join(None, COHORT["token"], "")[0], False)


class BranchKeys(unittest.TestCase):
    def test_labels_and_keys_in_any_case_become_keys(self):
        import campus
        for v in ("cse", "CSE", "Computer science", " computer  SCIENCE "):
            self.assertEqual(cs.canon(v, campus.BRANCHES), "cse")
        self.assertEqual(cs.canon("B.Tech / B.E.", campus.DEGREES), "btech")
        self.assertIsNone(cs.canon("Underwater basket weaving", campus.BRANCHES))
        self.assertIsNone(cs.canon("", campus.BRANCHES))

    def test_an_unknown_branch_or_degree_is_refused_with_the_allowed_values(self):
        class NoCursor:
            def execute(self, *a):
                raise AssertionError("queried")
        with self.assertRaises(ValueError) as e:
            cs.create_cohort(NoCursor(), "X", branches=["cse", "Astrology"])
        self.assertIn("Astrology", str(e.exception))
        self.assertIn("mech (Mechanical)", str(e.exception))
        with self.assertRaises(ValueError) as e:
            cs.create_cohort(NoCursor(), "X", degrees=["BFA"])
        self.assertIn("btech (B.Tech / B.E.)", str(e.exception))
        block = SRC[SRC.index("c = campus_seats.create_cohort("):][:900]
        self.assertRegex(block, r"except ValueError as e:\s+conn.rollback\(\)\s+self.send_json\(\{\"error\": str\(e\)\}, 400\)")


class JoinPage(unittest.TestCase):
    def test_choices_come_from_the_cohort_and_text_is_escaped(self):
        page = cs.render_join(COHORT)
        self.assertTrue(page["found"])
        self.assertIn("Example &lt;College&gt;", page["body"])
        self.assertNotIn("<College>", page["body"])
        # An older cohort holds labels; the form still shows labels and submits keys.
        for key, text in (("btech", "B.Tech"), ("cse", "Computer science"),
                          ("ece", "Electronics and communication"), ("2027", "2027")):
            self.assertIn(f'<option value="{key}">{text}', page["body"])
        self.assertNotRegex(page["body"].lower(), r"cgpa\s*<|backlog")   # never asked
        self.assertIn("guaq.campusJoin", page["body"])

    def test_an_ended_link_says_so(self):
        page = cs.render_join(None)
        self.assertFalse(page["found"])
        self.assertIn("ended", page["body"])


class Wiring(unittest.TestCase):
    def test_every_paywall_reads_the_seat(self):
        # plan_tier_for (alerts), the map's limit, the profile the app gates on, the feed.
        self.assertIn("return campus_seats.effective_tier(tier or \"free\", seat)", SRC)
        self.assertIn("campus_seats.effective_tier(row[0], seat) in (\"pro\", \"ultimate\")", SRC)
        self.assertIn("plan_tier = campus_seats.effective_tier(plan_tier, _seat)", SRC)
        self.assertIn("elif campus_seat_for(cur, user_clerk_id):", SRC)

    def test_join_page_is_not_indexed_and_claim_needs_sign_in(self):
        block = SRC[SRC.index('path.startswith("/campus/join/")'):][:900]
        self.assertIn("self._noindex = True", block)
        claim = SRC[SRC.index('if path == "/api/campus/join":'):][:600]
        self.assertIn("refuse_anonymous_write", claim)
        admin = SRC[SRC.index('if path == "/api/admin/campus/cohorts":'):][:400]
        self.assertIn("require_admin_auth", admin)

    def test_the_app_claims_after_sign_in(self):
        self.assertIn("claimCampusSeat();", APP)
        self.assertRegex(APP, re.compile(r'authFetch\("/api/campus/join"'))


if __name__ == "__main__":
    unittest.main()
