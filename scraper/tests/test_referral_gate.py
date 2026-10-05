"""The referral-contacts endpoint must gate on the verified caller, not a claimed clerk_id.

Regression: the endpoint read `clerk_id` from the query string and checked that account's
plan. Anyone who knew an Ultimate user's id got the paid contacts without a session.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)


class ReferralGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(SCRAPER_DIR, "dashboard.py"), encoding="utf-8") as f:
            src = f.read()
        start = src.index('elif path.startswith("/api/job/") and path.endswith("/referral-contacts")')
        end = src.index("# 9. B2B Organization Hiring Intelligence API", start)
        cls.branch = src[start:end]

    def test_caller_is_resolved_from_the_session(self):
        self.assertIn("self.resolve_clerk_id(", self.branch)

    def test_plan_is_never_read_from_the_query_string(self):
        self.assertIsNone(re.search(r"plan_tier_for\(\s*query\.get", self.branch),
                          "the gate checks a claimed id, not the verified caller")

    def test_unauthorised_callers_get_402_not_contacts(self):
        self.assertIn('"upgrade_required": "ultimate"}, 402)', self.branch)


if __name__ == "__main__":
    unittest.main()
