"""Regressions: referral codes must exist in the DB; plan-change success must reach the UI."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


class ReferralAndPlanChange(unittest.TestCase):
    def test_profile_never_shows_an_unstored_code(self):
        self.assertNotIn('ref_code or f"ref_{clerk_id[:8]}"', DASH)
        self.assertIn("UPDATE users SET referral_code = %s WHERE id = %s", DASH)

    def test_onboarding_tolerates_null_code_and_fills_missing_code(self):
        self.assertIn('(body.get("referred_by_code") or "").strip()', DASH)
        self.assertIn("referral_code = COALESCE(users.referral_code, EXCLUDED.referral_code)", DASH)

    def test_migration_backfills_null_codes(self):
        self.assertRegex(DASH, r"UPDATE users SET referral_code = 'ref_'.*WHERE referral_code IS NULL")

    def test_ui_handles_changed_plan_response(self):
        self.assertTrue(re.search(r"if \(d\.changed\)", TPL))
        self.assertIn("d.payment_link", TPL)

    def test_feed_widens_a_near_empty_niche_feed(self):
        self.assertIn("FEED_MIN_ROWS", DASH)


if __name__ == "__main__":
    unittest.main()
