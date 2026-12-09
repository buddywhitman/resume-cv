"""The free tier is exactly 10 roles, enforced server-side whatever the filters or page."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
DASH = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()
API = open(os.path.join(HERE, "..", "api_keys.py"), encoding="utf-8").read()


class FreeTier(unittest.TestCase):
    def test_default_cap_is_ten(self):
        self.assertIn('FREE_TIER_ROWS = int(os.getenv("FREE_TIER_ROWS", "10"))', DASH)

    def test_free_never_pages_and_is_sliced_after_every_filter(self):
        self.assertIn("if not is_pro_access:\n                            page_no = 0", DASH)
        self.assertIn("jobs = jobs[:FREE_TIER_ROWS]", DASH)

    def test_free_trial_is_off_by_default(self):
        self.assertIn('"FREE_API_TRIAL_CALLS", "0"', API)

    def test_connector_profile_routes_refuse_free(self):
        self.assertEqual(API.count("    _require_paid(conn, "), 2)


if __name__ == "__main__":
    unittest.main()
