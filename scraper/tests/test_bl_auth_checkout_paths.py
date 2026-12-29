"""BL-08 and BL-09, pinned against the built template (what is served, not src/ alone).

BL-08: inside Instagram/LinkedIn/Facebook webviews Google refuses OAuth, so sign-in ended
in an error; and a Clerk UI chunk that failed to load rejected outside openClerkAuth's
try/catch, leaving a dead button.
BL-09: a signed-out visitor who picked a plan was sent to /api/billing/checkout, got a 401
and was told their session had expired. The plan is now kept and checkout resumes after
sign-up."""
import os
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tpl():
    with open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8") as f:
        return f.read()


def body_of(src, head):
    i = src.index(head)
    depth, j = 0, src.index("{", i)
    for k in range(j, len(src)):
        depth += {"{": 1, "}": -1}.get(src[k], 0)
        if depth == 0:
            return src[i:k + 1]
    raise AssertionError(head)


class InAppBrowser(unittest.TestCase):
    def test_webviews_are_detected(self):
        src = tpl()
        block = src[src.index("var IN_APP = (function(){"):][:1200]
        for app in ("Instagram", "FBAN", "LinkedInApp"):
            self.assertIn(app, block)

    def test_sign_in_shows_the_notice_once_then_continues(self):
        fn = body_of(tpl(), "window.openClerkAuth = function(mode, _t0)")
        self.assertIn("IN_APP && !_inAppAck && !_t0 && showInAppAuth(mode)", fn)

    def test_old_ios_has_no_open_button_and_the_handover_lands_on_the_form(self):
        fn = body_of(tpl(), "function showInAppAuth(mode)")
        self.assertIn('open.style.display = ios && !safari ? "none" : ""', fn)
        self.assertIn('to.searchParams.set("auth"', fn)
        self.assertIn('"x-safari-" + url', fn)
        self.assertIn("intent://", fn)
        self.assertIn("browser_fallback_url", fn)

    def test_chunk_retry_is_wired_at_boot(self):
        src = tpl()
        self.assertIn("wireClerkChunkRetry();", body_of(src, "async function bootApp()"))
        fn = body_of(src, "function wireClerkChunkRetry()")
        self.assertIn("ChunkLoadError", fn)
        self.assertIn("_authAsk.tries > 3", fn)


class SignedOutCheckout(unittest.TestCase):
    def test_signed_out_choice_is_kept_and_sign_up_opens(self):
        fn = body_of(tpl(), "function startCheckout(tier, interval, surface)")
        gate = fn.index("if (!state.user")
        self.assertLess(gate, fn.index("postCheckout("), "the gate must run before the request")
        self.assertLess(gate, fn.index("_checkoutBusy = true"), "a kept choice must not lock checkout")
        self.assertIn('sessionStorage.setItem("guaq.pendingBuy"', fn)
        self.assertIn('openClerkAuth("sign-up")', fn)
        self.assertIn('track("checkout_auth_required"', fn)

    def test_checkout_resumes_after_sign_in_and_expires(self):
        src = tpl()
        fn = body_of(src, "function resumePendingCheckout()")
        self.assertIn('removeItem("guaq.pendingBuy")', fn)
        self.assertIn("30 * 60 * 1000", fn)
        self.assertIn('startCheckout(p.tier, p.interval, "after_signup")', fn)
        signed_in = src[src.index("if (Clerk.isSignedIn) {"):]
        self.assertIn("resumePendingCheckout();", signed_in[:4000])


class PaywallOnlyAtTheApplyLimit(unittest.TestCase):
    """The plans sheet never interrupts an allowed Apply; it opens on the eleventh of the day."""

    def test_an_allowed_apply_opens_no_paywall(self):
        self.assertNotIn("openPaywall(", body_of(tpl(), "function doApply(id, opts)"))

    def test_nothing_opens_it_after_a_confirmed_application(self):
        self.assertNotIn("offerAfterFirstApply", tpl())

    def test_the_limit_opens_it_and_stops_the_tab(self):
        src = tpl()
        allowed = body_of(src, "function applyAllowed(id, surface)")
        self.assertIn('openPaywall("apply_limit")', allowed)
        self.assertIn("return false", allowed)
        apply = body_of(src, "function doApply(id, opts)")
        self.assertLess(apply.index("applyAllowed(id, surface)"), apply.index("openApplication("))

    def test_the_click_itself_opens_the_page_with_no_second_button(self):
        src = tpl()
        body = body_of(src, "function openApplication(id, surface, record)")
        self.assertIn('window.open(url, "_blank")', body)
        self.assertIn("location.assign(url)", body)         # the browser refused a tab: this one goes there
        self.assertNotIn('"noopener")', src)                # Safari: a pop-up window, and no way to know it was blocked
        self.assertNotIn("toastOpen", src)


if __name__ == "__main__":
    unittest.main()
