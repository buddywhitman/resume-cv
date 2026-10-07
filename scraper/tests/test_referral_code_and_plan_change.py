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

    def test_billing_button_lives_with_account_controls_not_pricing_modal(self):
        acct = TPL[TPL.index('id="accountPanel"'):TPL.index('<!-- PAYWALL SHEET')]
        self.assertIn('id="pfBilling"', acct)
        self.assertEqual(TPL.count('id="pfBilling"'), 1)
        self.assertNotIn('data-billing-portal="1" style="margin-top:8px"', TPL)
        self.assertIn('class="danger-zone"', acct)
        self.assertNotIn("background:#b42318", acct.split('id="btnExportData"')[1].split("</button>")[0])

    def test_pricing_marks_current_tier_active(self):
        self.assertIn('(isCurrent ? "Active" : "Included")', TPL)
        self.assertIn("if (typeof PRICING", TPL)

    def test_payout_form_offers_upi_and_reads_lowercase_country(self):
        self.assertIn('opt("upi", "UPI (India)"', TPL)
        self.assertIn("String(c).toUpperCase()", TPL)
        self.assertNotIn('class="field"', TPL[TPL.index("function renderPayoutCard"):TPL.index("function savePayout")])


if __name__ == "__main__":
    unittest.main()
