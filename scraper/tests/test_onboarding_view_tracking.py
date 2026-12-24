"""A closed wizard is not a screen someone saw.

The page rendered the wizard once at boot, behind `display:none`, and that render fired
`onboarding_step_viewed` for the resume step: every landing visitor was counted as having
seen, and left at, a screen they never saw (2,535 of 3,272 in the fortnight to 2026-12-24).
"""
import pathlib
import re
import unittest

JS = (pathlib.Path(__file__).resolve().parent.parent / "src" / "app.js").read_text(encoding="utf-8")


class TestOnboardingViewTracking(unittest.TestCase):
    def test_no_render_at_boot(self):
        """Top-level calls start in column 0; every real open path renders from inside a function."""
        self.assertIsNone(re.search(r"(?m)^renderOnboard\(\);", JS))

    def test_a_hidden_wizard_records_nothing(self):
        body = JS[JS.index("function obTrackStep("):]
        body = body[:body.index("\n}")]
        self.assertLess(body.index('classList.contains("on")'), body.index('track("onboarding_step_viewed"'))
        self.assertLess(body.index('classList.contains("on")'), body.index("_obSeen[k] = true"))


if __name__ == "__main__":
    unittest.main()
