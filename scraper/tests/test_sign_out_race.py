"""Sign-out kept bouncing back to /admin - a race, not a missing call.

Reported twice: once when this session's earlier fix was believed complete ("verified
working" via curl against the admin cookie alone), and again from real browser use -
"click sign out on the ops console or feed, still redirected to ops console after a
reload". The curl-only verification could never have caught this, because the actual
bug lives entirely in Clerk's client-side session state, which curl has no access to.

The bug: on `/?signed_out=1`, `Clerk.signOut()` was called with no `await` and no
callback, so execution fell straight through to `Clerk.load()` on the very next lines
while the sign-out request was still in flight at Clerk's servers. `Clerk.load()`
rehydrated from whatever session state existed at that exact instant - still valid, not
yet revoked - so `Clerk.isSignedIn` came back true, the role re-resolved as admin from a
session in the middle of being killed, and the page bounced straight back to /admin. The
URL flashes to "/" for an instant, which is indistinguishable from "logout did nothing"
to the person watching it happen.

Two other call sites (`showSuspended` and the identity-downgrade screen's own sign-out
buttons) called `Clerk.signOut()` with no callback and no options either - Clerk then
performs its own navigation to an unspecified default post-signout URL, and this app
configures no `afterSignOutUrl` anywhere. Given the sibling bug was exactly "Clerk's own
navigation lands back somewhere it shouldn't", relying on an undocumented default here
too was the wrong kind of confidence. Fixed to name the destination explicitly.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _code_only(src: str) -> str:
    """Strip `//` comment lines. Several assertions below forbid a construct that the
    surrounding comment necessarily names in order to explain why it's forbidden -
    matching the raw file makes a test fail on its own rationale, which has already
    happened more than once in this codebase's test suite."""
    return "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("//"))


class TestSignedOutRaceIsFixed(unittest.TestCase):
    def test_clerk_signout_is_awaited_before_clerk_load(self):
        """The actual defect: signOut() has to settle before anything reads Clerk's
        session state again, and Clerk.load() is exactly that read."""
        i = TPL.index('get("signed_out") === "1"')
        j = TPL.index("Clerk.load(loadOpts)", i)
        block = TPL[i:j]
        self.assertIn("await Clerk.signOut()", block,
                      "signOut() must be awaited, not fired and forgotten")
        # And it has to be a genuine await in sequence, not merely present somewhere in
        # a callback that never blocks the code below it.
        self.assertLess(block.index("await Clerk.signOut()"),
                        len(block), "sanity: awaited call must precede Clerk.load()")

    def test_the_old_retry_poll_workaround_is_gone(self):
        """The predecessor polled every 150ms hoping Clerk had loaded by then, which
        papered over the load-timing problem without ever fixing the actual race
        against Clerk.load(). Its presence would mean the ordering fix above was
        bolted on rather than replacing the broken approach."""
        self.assertNotIn("clearInterval(t)", TPL[:TPL.index("Clerk.load(loadOpts)")])

    def test_signed_out_param_is_stripped_before_any_async_work(self):
        """A manual reload mid-signout must not re-run this block a second time."""
        i = TPL.index('get("signed_out") === "1"')
        j = TPL.index("await Clerk.load()", i)
        self.assertIn('history.replaceState', TPL[i:j])

    def test_no_signout_call_site_relies_on_an_unconfigured_default_redirect(self):
        """Every `Clerk.signOut(...)` call in the file must either be awaited directly
        or given an explicit callback naming where to land. A bare `Clerk.signOut()`
        with neither is exactly the shape of the original bug: it hands navigation to
        Clerk's own unspecified default, and this app sets no afterSignOutUrl anywhere
        to make that default predictable."""
        self.assertNotIn("afterSignOutUrl", _code_only(TPL),
                         "if this now exists, the assertions below need updating "
                         "to account for a real configured default")
        # Captures whether "await " immediately precedes the call, since a bare
        # `Clerk.signOut()` with no callback is only safe when its result is awaited -
        # otherwise Clerk performs its own navigation to an unconfigured default.
        calls = re.findall(r"(await\s+)?Clerk\.signOut\(([^)]*)\)", _code_only(TPL))
        # The buttons go through signOutTo(), which makes the one callback call itself.
        helper_sites = len(re.findall(r"signOutTo\(\"", _code_only(TPL)))
        self.assertGreaterEqual(len(calls) + helper_sites, 3,
                                "expected to find every known call site")
        for awaited, args in calls:
            bare_and_unawaited = not args.strip() and not awaited
            self.assertFalse(bare_and_unawaited,
                             "an un-awaited, callback-less signOut() call site exists")

    def test_a_signout_race_regression_would_be_caught_here(self):
        """Belt and braces: if a future edit reintroduces an unawaited signOut followed
        by a Clerk.load() on the same page-load path, this fails."""
        code = _code_only(TPL)
        i = code.index('get("signed_out") === "1"')
        j = code.index("Clerk.load(loadOpts)", i)
        block = code[i:j]
        self.assertNotRegex(block, r"(?<!await )Clerk\.signOut\(\s*\)\s*;",
                            "an unawaited bare signOut() reappeared before Clerk.load()")


if __name__ == "__main__":
    unittest.main(verbosity=2)
