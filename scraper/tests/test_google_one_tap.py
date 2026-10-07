"""Google One Tap: offered once per tab to a signed-out visitor, never force-shown repeatedly,
and wired to reload on a successful sign-in. Source-level checks, consistent with the other
template behaviour tests (e.g. test_logo_nav.py) — there is no JS harness in this repo."""
import pathlib
import unittest

TPL = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class GoogleOneTap(unittest.TestCase):
    def test_offer_function_exists_and_guards_missing_clerk(self):
        self.assertIn("function offerGoogleOneTap(){", TPL)
        self.assertIn('typeof Clerk.openGoogleOneTap !== "function"', TPL)

    def test_shown_at_most_once_per_tab(self):
        self.assertIn('sessionStorage.getItem("guaq.oneTapOffered")', TPL)
        self.assertIn('sessionStorage.setItem("guaq.oneTapOffered", "1")', TPL)

    def test_called_from_the_signed_out_branch(self):
        signed_out = TPL.index("// Unauthenticated -> Show Landing Page Only")
        # The call sits in this same branch's closing block, a few lines down.
        self.assertIn("offerGoogleOneTap();", TPL[signed_out:signed_out + 400])

    def test_reloads_on_a_successful_one_tap_sign_in(self):
        start = TPL.index("function offerGoogleOneTap(){")
        end = TPL.index("function clerkUnavailable(why){")
        block = TPL[start:end]
        self.assertIn("Clerk.openGoogleOneTap(", block)
        self.assertIn("Clerk.addListener(function(ev){ if (ev && ev.user) { window.location.reload(); } });", block)

    def test_a_thrown_error_is_caught_not_fatal(self):
        start = TPL.index("function offerGoogleOneTap(){")
        end = TPL.index("function clerkUnavailable(why){")
        self.assertIn("} catch (e) {\n    console.warn(\"Google One Tap unavailable:\", e);", TPL[start:end])

    def test_signing_out_clears_the_once_per_tab_flag(self):
        # Otherwise sessionStorage outlives the sign-out (it survives the reload sign-out
        # triggers), and a visitor who signs out never sees One Tap offered again in that tab.
        start = TPL.index("function setHadSession(on){")
        end = TPL.index("function showAppNotice(")
        block = TPL[start:end]
        self.assertIn('sessionStorage.removeItem("guaq.oneTapOffered")', block)


if __name__ == "__main__":
    unittest.main()
