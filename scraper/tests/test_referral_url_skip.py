"""A referral link is "/?r=<code>" (see genLink in dashboard_template.html). Someone who
clicked one has already supplied the code by that click; showing them an empty referral
step and asking them to find and re-type it is asking them to redo what the link just
did. The code is captured from the URL at parse time and saved with the onboarding answers;
there is no referral step, and a code typed later goes in the card on the profile.

Static/structural checks on the template rather than a full node harness (see
tests/js/i18n_detection.test.js for that pattern) - steps() pulls in enough surrounding
state (abroadIsAmbiguous, the whole profile shape) that stubbing it faithfully would test
the stub more than the logic. What matters here is narrow enough to pin by shape:
the capture runs before other query-string consumers, it only touches its own param, and
the skip is conditioned on the field it captures.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _capture_block():
    """The whole ?r= IIFE. A fixed character window used to do this, and adding one
    statement to the block pushed the last assertion out of it - the test failed on a
    change it was never meant to be sensitive to."""
    i = TPL.index('var params = new URLSearchParams(location.search)')
    return TPL[i:TPL.index("})();", i)]


class TestReferralCodeCapturedFromUrl(unittest.TestCase):
    def test_r_param_is_read_into_referred_by_code(self):
        self.assertIn('var params = new URLSearchParams(location.search)', TPL)
        block = _capture_block()
        self.assertIn('params.get("r")', block)
        self.assertIn("state.profile.referred_by_code = code", block)

    def test_capture_runs_before_the_load_handler(self):
        """Must be at parse time, not inside `load` - steps()/onboarding can render
        before `load`'s async work finishes, and a profile fetch that lands afterward
        must not stomp this (referred_by_code is never in the server's preferences
        payload - see dashboard.py, COALESCE-protected and set-once)."""
        capture_at = TPL.index('var params = new URLSearchParams(location.search)')
        # The bootstrap is bootApp() (run on DOMContentLoaded) since the `load` wait went.
        load_handler_at = TPL.index("async function bootApp(){")
        self.assertLess(capture_at, load_handler_at,
                        "the ?r= capture must run before the load handler, at parse time")

    def test_only_the_r_param_is_removed_from_the_url(self):
        """Other query-string consumers (e2e_bypass, signed_out, view) run later, inside
        the load handler, and must still see their own params."""
        block = _capture_block()
        self.assertIn('params.delete("r")', block)
        self.assertNotIn("location.pathname + location.hash)", block,
                         "must not replace the URL with the whole search string dropped")


class TestReferredVisitorIsToldTheyWereInvited(unittest.TestCase):
    """The link used to land on the ordinary hero: its only visible effect was the code
    disappearing from the address bar. Nothing said a friend had invited them, and the
    nearest thing to a signup was a header button labelled "Sign in"."""

    def test_the_capture_unhides_the_invite_bar(self):
        self.assertIn("inviteBar", _capture_block())

    def test_the_bar_exists_and_is_hidden_by_default(self):
        i = TPL.index('id="inviteBar"')
        self.assertIn("hidden", TPL[i:i + 60])
        self.assertIn(".invite[hidden]{display:none}", TPL)

    def test_it_offers_sign_up_not_sign_in(self):
        i = TPL.index('<div class="invite"')
        bar = TPL[i:TPL.index("</div>", i)]
        self.assertIn("openClerkAuth('sign-up')", bar)


class TestNoReferralStep(unittest.TestCase):
    def test_onboarding_has_no_referral_step(self):
        """The code is entered on the profile; a link's code is saved with the answers."""
        self.assertNotIn('st.push({ k: "referral" })', TPL)
        self.assertIn('id="pfRefForm"', TPL)
        self.assertIn('"/api/referrals/redeem"', TPL)

if __name__ == "__main__":
    unittest.main(verbosity=2)
