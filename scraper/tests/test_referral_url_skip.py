"""A referral link is "/?r=<code>" (see genLink in dashboard_template.html). Someone who
clicked one has already supplied the code by that click; showing them an empty referral
step and asking them to find and re-type it is asking them to redo what the link just
did. The code is captured from the URL at parse time and the referral step is skipped
once it's on the profile.

Static/structural checks on the template rather than a full node harness (see
tests/js/i18n_detection.test.js for that pattern) — steps() pulls in enough surrounding
state (abroadIsAmbiguous, the whole profile shape) that stubbing it faithfully would test
the stub more than the logic. What matters here is narrow enough to pin by shape:
the capture runs before other query-string consumers, it only touches its own param, and
the skip is conditioned on the field it captures.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestReferralCodeCapturedFromUrl(unittest.TestCase):
    def test_r_param_is_read_into_referred_by_code(self):
        self.assertIn('var params = new URLSearchParams(location.search)', TPL)
        i = TPL.index('var params = new URLSearchParams(location.search)')
        block = TPL[i:i + 400]
        self.assertIn('params.get("r")', block)
        self.assertIn("state.profile.referred_by_code = code", block)

    def test_capture_runs_before_the_load_handler(self):
        """Must be at parse time, not inside `load` — steps()/onboarding can render
        before `load`'s async work finishes, and a profile fetch that lands afterward
        must not stomp this (referred_by_code is never in the server's preferences
        payload — see dashboard.py, COALESCE-protected and set-once)."""
        capture_at = TPL.index('var params = new URLSearchParams(location.search)')
        load_handler_at = TPL.index("window.addEventListener('load'")
        self.assertLess(capture_at, load_handler_at,
                        "the ?r= capture must run before the load handler, at parse time")

    def test_only_the_r_param_is_removed_from_the_url(self):
        """Other query-string consumers (e2e_bypass, signed_out, view) run later, inside
        the load handler, and must still see their own params."""
        i = TPL.index('var params = new URLSearchParams(location.search)')
        block = TPL[i:i + 600]
        self.assertIn('params.delete("r")', block)
        self.assertNotIn("location.pathname + location.hash)", block,
                         "must not replace the URL with the whole search string dropped")


class TestReferralStepSkippedWhenCodeIsKnown(unittest.TestCase):
    def test_referral_step_is_conditional_on_referred_by_code(self):
        i = TPL.index('function steps(){')
        steps_body = TPL[i:TPL.index("\nfunction ", i + 10)]
        self.assertIn('if (!p.referred_by_code) st.push({ k: "referral" });', steps_body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
