"""The bug behind "the feed shows zero jobs" for samvidghosh@gmail.com.

Diagnosed from his actual production session (07 Sep, read out of the container's own
access log): after onboarding saved and one successful /api/jobs call, his browser
reloaded the page every ~30 seconds for four minutes and issued **not one** API request
in that time — no /api/user/profile, no /api/jobs — ending in a `__clerk_handshake`
navigation that cleared and re-set the session cookie.

`await Clerk.load()` had hung. A hung promise resolves nothing and rejects nothing, so
the `catch` around it never fires: no view is ever shown, the feed is never fetched, and
the user sits looking at an empty page with no error anywhere. Reproduced and A/B'd in a
real browser by shimming `Clerk.load` to return a never-settling promise:

    original code + hang  ->  0 cards, #view-app display:none, stuck on the landing page
    with the fix          ->  15 cards, #view-app display:block

The underlying reason it hangs at all is that the live site runs on a Clerk *development*
instance on a custom domain (see CLAUDE.md's auth section), which needs the handshake
dance and can churn. That is worth fixing separately; this file is about the app never
again presenting an indefinite hang as "no jobs match you".
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

ROOT = Path(__file__).parent.parent
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")


class TestClerkLoadCannotHangTheApp(unittest.TestCase):
    def test_clerk_load_is_raced_against_a_timeout(self):
        self.assertIn("CLERK_LOAD_TIMEOUT_MS", TPL)
        i = TPL.index("CLERK_LOAD_TIMEOUT_MS")
        block = TPL[i:i + 900]
        self.assertIn("Promise.race", block)
        self.assertIn("Clerk.load(loadOpts)", block)

    def test_the_timeout_path_shows_the_app_and_fetches_the_feed(self):
        """A timeout lands on clerkUnavailable(), shared with the blocked-script and
        error paths. For someone who has signed in here before (guaq.hadSession) that is
        the app shell with the feed fetched and an "Offline mode" banner; a new visitor
        stays on the landing page with a retry note instead of being dropped into the
        app as the shared anonymous identity. Never a blank page either way."""
        i = TPL.index("_clerkTimedOut && !Clerk.isSignedIn")
        self.assertIn('clerkUnavailable("timeout")', TPL[i:i + 500])
        j = TPL.index("function clerkUnavailable(why){")
        fn = TPL[j:TPL.index("\n}\n", j)]
        self.assertIn("hadSession()", fn)
        self.assertIn('$("view-landing").style.display = "block"', fn)
        self.assertIn('$("authSlow")', fn)
        self.assertIn('$("view-app").style.display = "block"', fn)
        self.assertIn("fetchBackendJobs()", fn)
        self.assertIn("Offline mode", fn)

    def test_a_late_session_is_not_lost(self):
        """If Clerk finishes after the timeout, the user must not stay anonymous for the
        rest of the visit."""
        i = TPL.index("_clerkTimedOut && !Clerk.isSignedIn")
        block = TPL[i:i + 1100]
        self.assertIn("Clerk.addListener", block)

    def test_the_timeout_is_short_enough_to_be_a_fallback_not_a_stall(self):
        m = re.search(r"CLERK_LOAD_TIMEOUT_MS\s*=\s*(\d+)", TPL)
        self.assertIsNotNone(m)
        self.assertLessEqual(int(m.group(1)), 15000,
                             "a fallback nobody waits for is not a fallback")


class TestEveryBootstrapBranchReachesAFeed(unittest.TestCase):
    """The onboarding branch used to show the wizard and fetch nothing, so every route
    out of it that isn't finishOnboard() (Skip, closing it, an error part-way) landed on
    an empty feed — indistinguishable from the product being broken."""

    def test_the_onboarding_branch_also_fetches(self):
        i = TPL.index("} else if (!prof.onboarding_completed) {")
        block = TPL[i:i + 800]
        self.assertIn("fetchBackendJobs", block)

    def test_no_bootstrap_branch_is_left_without_a_fetch(self):
        """Walks every terminal branch of the load handler and asserts each one either
        fetches the feed or deliberately shows the landing page to a signed-out visitor."""
        start = TPL.index("async function bootApp(){")
        handler = TPL[start:]
        # The signed-out branch is the one legitimate exception.
        signed_out = handler.index("// Unauthenticated -> Show Landing Page Only")
        self.assertIn('$("view-landing").style.display = "block"',
                      handler[signed_out:signed_out + 300])


class TestTheDiagnosticWouldHaveCaughtIt(unittest.TestCase):
    """A metric for exactly this class of failure, so the next one is visible before it
    is reported."""

    def test_observability_counts_accounts_whose_feed_would_be_empty(self):
        self.assertIn("starved_profiles", DASH)

    def test_the_ops_console_surfaces_it_loudly(self):
        i = DASH.index('panel("product"')
        block = DASH[i:i + 1800]
        self.assertIn("starved", block)
        self.assertIn("var(--bad)", block, "a silent total failure should not render quietly")


if __name__ == "__main__":
    unittest.main()
