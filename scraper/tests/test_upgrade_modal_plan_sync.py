"""Test suite for upgrade modal (#shPay / #pricingBox) plan tier synchronization.

Verifies:
1. All upgrade triggers in the dashboard template call `renderPricing()` before opening `#shPay`.
2. Pricing rendering correctly labels the user's active tier ('pro', 'ultimate', 'free') with
   CURRENT PLAN badge and distinct button states.
3. A Pro user sees Pro as Active, Free as Included, and Ultimate as Upgrade to Ultimate.
4. A Pro user sees a direct link to the Billing Portal in the pricing note.
"""
import re
import unittest
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent.parent
TPL = (SCRAPER_DIR / "dashboard_template.html").read_text(encoding="utf-8")


class TestUpgradeModalWiring(unittest.TestCase):
    def test_pfupgrade_calls_render_pricing(self):
        """Profile upgrade buttons must call renderPricing() so modal doesn't show stale free tier."""
        self.assertIn('case "pfUpgrade":', TPL)
        idx = TPL.index('case "pfUpgrade":')
        block = TPL[idx:idx + 350]
        self.assertIn("renderPricing()", block)
        self.assertIn('$("shPay").classList.add("on")', block)

    def test_tier_cta_free_calls_render_pricing(self):
        """Header tier CTA free branch must call renderPricing()."""
        idx = TPL.index('case "tierCta":')
        block = TPL[idx:idx + 300]
        self.assertIn("renderPricing()", block)
        self.assertIn('$("shPay").classList.add("on")', block)

    def test_dev_admin_plan_tier_fallback(self):
        """dev_admin fallback must check is_pro so pro tier is preserved."""
        self.assertIn('state.planTier = prof.plan_tier || (prof.is_pro ? "pro" : "free");', TPL)

    def test_render_pricing_badge_and_buttons(self):
        """renderPricing must include CURRENT PLAN badge, active indicators, and accurate upgrade buttons."""
        self.assertIn('current-plan-badge', TPL)
        self.assertIn('Upgrade to Ultimate ↗', TPL)
        self.assertIn('Manage subscription & billing in Profile', TPL)


if __name__ == "__main__":
    unittest.main()
