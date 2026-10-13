"""Two refusals that never reached the person they were refusing.

1. **The ops console could not be logged out of.** `/admin` was gated by HTTP Basic
   Auth, and Basic Auth has no logout: once the browser has cached a credential for an
   origin+realm it re-sends it on every request before any server code runs. The Log out
   button navigated to `https://logout:<ts>@host/admin` - a trick browsers stopped
   honouring when Chrome began stripping the userinfo component from top-level
   navigations - so it landed back on the console, still signed in. Reported exactly so.

   The fix is not a better trick. It is to stop sending `WWW-Authenticate`, which is the
   only thing that makes the native password box appear AND the only thing that teaches
   the browser to cache the credential. A signed cookie replaces it on the browser path.

2. **A suspended user was told nothing.** The server has always enforced it (403 from
   /api/jobs, a `suspended` object on /api/user/profile) and the frontend read neither,
   so the account kept every tab and simply had no roles in it. "A refusal must never
   render as an absence" is already a rule in this codebase; this is the same bug one
   layer up, and the reason it survived is that nothing pinned the *caller* side.
"""
import os
import re
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")
os.environ.setdefault("ADMIN_EMAIL", "ops@example.test")

import dashboard as D  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE = open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8").read()
DASH_SRC = open(os.path.join(HERE, "dashboard.py"), encoding="utf-8").read()


def _code_only(src: str) -> str:
    """Strip comment lines. Several of these assertions forbid a construct that the
    surrounding comment necessarily names in order to explain why it is forbidden -
    matching the raw file makes the test fail on its own rationale."""
    return "\n".join(ln for ln in src.splitlines()
                     if not ln.lstrip().startswith(("#", "//", "*", "/*")))


class TestAdminSessionToken(unittest.TestCase):
    def test_round_trip(self):
        self.assertTrue(D.verify_admin_session(D.issue_admin_session()))

    def test_expires(self):
        stale = D.issue_admin_session(now=time.time() - D.ADMIN_SESSION_TTL - 10)
        self.assertFalse(D.verify_admin_session(stale))

    def test_signature_is_required(self):
        """The expiry travels in the clear, so extending it must invalidate the token -
        otherwise the cookie is a self-service permanent grant."""
        tok = D.issue_admin_session()
        exp, _, mac = tok.partition(".")
        forged = f"{int(exp) + 86400}.{mac}"
        self.assertFalse(D.verify_admin_session(forged))

    def test_garbage_is_not_a_session(self):
        for bad in ("", None, "x", "....", "abc.def", "9999999999", "9999999999."):
            self.assertFalse(D.verify_admin_session(bad), repr(bad))

    def test_rotating_the_password_revokes_outstanding_sessions(self):
        """An operator who rotates a leaked ADMIN_PASSWORD expects the sessions opened
        with the old one to die. They do, because the signing key is derived from the
        password hash rather than stored separately."""
        tok = D.issue_admin_session()
        original = D._ADMIN_SIGNING_KEY
        try:
            import hashlib
            D._ADMIN_SIGNING_KEY = hashlib.sha256(b"a-different-password").digest()
            self.assertFalse(D.verify_admin_session(tok))
        finally:
            D._ADMIN_SIGNING_KEY = original
        self.assertTrue(D.verify_admin_session(tok), "restoring the key must restore it")


class TestTheBasicAuthChallengeIsGone(unittest.TestCase):
    """The regression that matters: re-adding this header silently makes logout
    impossible again, and it would look like a harmless one-line hardening."""

    def test_no_basic_challenge_anywhere(self):
        """No Basic challenge: it re-caches the credential and un-fixes logout. The one
        WWW-Authenticate left is the MCP connector's Bearer challenge (RFC 9728, required by
        the MCP authorization spec), which a browser never turns into a password prompt."""
        code = _code_only(DASH_SRC)
        self.assertNotRegex(code, r"WWW-Authenticate['\"]\s*,\s*f?['\"]Basic",
                            "a Basic challenge re-caches the credential and un-fixes logout")
        self.assertNotIn("realm=", code)
        sent = re.findall(r'send_header\("WWW-Authenticate",\s*(\w+)\)', code)
        self.assertEqual(set(sent), {"challenge"})
        self.assertIn("challenge = f'Bearer resource_metadata=", code)

    def test_the_userinfo_logout_trick_is_gone(self):
        self.assertNotIn("location.host +", _code_only(DASH_SRC))

    def test_logout_route_clears_the_cookie(self):
        self.assertIn('path == "/admin/logout"', DASH_SRC)
        self.assertIn("Max-Age=0", DASH_SRC)

    def test_basic_auth_still_accepted_for_scripts(self):
        """Not advertising it is not the same as removing it - curl -u and the CI
        scripts send it preemptively and must keep working."""
        self.assertIn('auth_header.startswith("Basic ")', DASH_SRC)


class TestAdminCookieFlags(unittest.TestCase):
    def _header(self, secure: bool, token):
        h = D.DashboardHandler.__new__(D.DashboardHandler)
        h.is_secure_request = lambda: secure
        return D.DashboardHandler.admin_cookie_header(h, token)

    def test_httponly_and_samesite_always(self):
        for secure in (True, False):
            got = self._header(secure, "t")
            self.assertIn("HttpOnly", got)
            self.assertIn("SameSite=Lax", got)

    def test_secure_follows_the_forwarded_scheme(self):
        """Cloudflare terminates TLS, so the origin connection is plain HTTP. Deciding
        `Secure` from the socket would drop the cookie in production and set it in dev."""
        self.assertIn("; Secure", self._header(True, "t"))
        self.assertNotIn("; Secure", self._header(False, "t"))

    def test_clearing_uses_max_age_zero(self):
        self.assertIn("Max-Age=0", self._header(True, None))


class TestCookieParsingIsForgiving(unittest.TestCase):
    def _parse(self, header):
        h = D.DashboardHandler.__new__(D.DashboardHandler)
        h.headers = {"Cookie": header}
        return D.DashboardHandler.cookies(h)

    def test_normal(self):
        self.assertEqual(self._parse("a=1; adm_session=xyz").get("adm_session"), "xyz")

    def test_malformed_does_not_lock_the_admin_out(self):
        """`http.cookies` raises on some real-world cookie headers. A parse error must
        never be the reason the ops console is unreachable."""
        for junk in ("", "=;;", "a", "a=1;;;b=2", "  ; ; "):
            self.assertIsInstance(self._parse(junk), dict, repr(junk))


class TestTheSuspensionScreenExists(unittest.TestCase):
    def test_the_view_is_in_the_template(self):
        self.assertIn('id="view-suspended"', TEMPLATE)

    def test_the_profile_response_is_actually_read(self):
        """The whole bug was a server field with no caller."""
        self.assertIn("prof.suspended", TEMPLATE)
        self.assertIn("showSuspended", TEMPLATE)

    def test_it_gates_before_routing(self):
        """Routing first and blocking second is what let a suspended admin reach the ops
        console and a suspended member reach the wizard."""
        gate = TEMPLATE.index("if (prof.suspended)")
        admin_route = TEMPLATE.index('if (state.role === "admin")', gate - 4000)
        self.assertLess(gate, admin_route)

    def test_the_feed_refusal_is_read_too(self):
        """/api/jobs answers 403 with `suspended`; the client used to render that as an
        empty list, which reads as 'no matches'."""
        self.assertIn("data.suspended", TEMPLATE)

    def test_every_other_view_is_hidden_not_just_navigated_from(self):
        block = TEMPLATE[TEMPLATE.index("window.showSuspended"):]
        block = block[:block.index("window.enterIntel")]
        for view in ("view-landing", "view-app", "view-org"):
            self.assertIn(view, block, f"{view} is left visible behind the block screen")

    def test_the_reason_is_shown_verbatim(self):
        """An admin is *required* to state a reason precisely so this screen can show it.
        Replacing it with generic copy would throw that away."""
        self.assertIn('$("suspReason").textContent = susp.reason', TEMPLATE)

    def test_there_is_a_way_back(self):
        self.assertIn("/api/user/appeal", TEMPLATE)
        self.assertIn("suspMailto", TEMPLATE)


class TestSuspensionResolvesMergedIdentities(unittest.TestCase):
    def test_the_feed_lookup_goes_through_merged_into(self):
        """One person with two Clerk identities is one account. Blocking only the row
        that happens to carry the clerk_id leaves the other one's feed working."""
        self.assertIn("SELECT merged_into FROM users WHERE clerk_id = %s", DASH_SRC)


if __name__ == "__main__":
    unittest.main()
