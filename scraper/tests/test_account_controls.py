"""Sign-out, admin routing, and the device list.

Three reported problems, all of them real:

  * "guaqai@gmail.com was supposed to be admin not B2B hiring intelligence" — the owner
    was routed to the analyst workspace instead of the ops console they run the system
    from. Two different products for two different people, conflated.
  * "there's no logout button in profile section anymore" — there was none anywhere. The
    header avatar was repurposed to open our own profile screen, and Clerk's UserButton
    (which carries Manage account and Sign out) was left mounted inside a display:none
    div. The code comment claimed sign-out "stays reachable"; a hidden button is not
    clickable, so a signed-in user had no way out of their account.
  * device visibility — see TestDeviceList for what is and is not true about the
    "2 device limit".
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

ROOT = Path(__file__).parent.parent
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


class TestAdminRouting(unittest.TestCase):
    def test_admin_goes_to_the_ops_console_not_the_analyst_workspace(self):
        i = TPL.index('if (state.role === "admin")')
        branch = TPL[i:i + 700]
        self.assertIn('window.location.href = "/admin"', branch)
        self.assertNotIn("enterIntel()", branch)

    def test_analyst_still_gets_hiring_intelligence(self):
        i = TPL.index('} else if (state.role === "analyst")')
        self.assertIn("enterIntel()", TPL[i:i + 400])

    def test_admin_reaches_the_console_without_a_second_password(self):
        """An owner who just signed in with Clerk should not then be asked for a separate
        Basic-Auth password for their own console — two credentials for one identity."""
        i = DASH.index("def require_admin_auth")
        block = DASH[i:DASH.index("\n    def ", i + 10)]
        self.assertIn("Bearer ", block)
        self.assertIn("self.platform_role(cur, clerk_id)", block)

    def test_the_clerk_admin_door_still_verifies_the_token(self):
        """It must not be a weaker door. resolve_clerk_id verifies the JWT against
        Clerk's JWKS; a claimed id with no valid token falls back to dev_admin, which is
        explicitly rejected here."""
        i = DASH.index("def require_admin_auth")
        block = DASH[i:i + 2600]
        self.assertIn("self.resolve_clerk_id(", block)
        self.assertIn('clerk_id != "dev_admin"', block)

    def test_basic_auth_is_still_accepted(self):
        """Removing it would lock out recovery when Clerk itself is the thing that's
        broken."""
        i = DASH.index("def require_admin_auth")
        self.assertIn("ADMIN_PASSWORD_HASH", DASH[i:i + 2600])


class TestSignOutExists(unittest.TestCase):
    def test_there_is_a_sign_out_control(self):
        self.assertIn('id="btnSignOut"', TPL)
        self.assertIn("Clerk.signOut(", TPL)

    def test_manage_account_is_reachable(self):
        """The hidden UserButton was the only route to Clerk's account modal and could
        not be clicked. openUserProfile() opens it directly."""
        self.assertIn("Clerk.openUserProfile()", TPL)

    def test_the_panel_hides_itself_when_there_is_no_clerk_user(self):
        """On the E2E bypass path there is no Clerk user; dead buttons are worse than
        no buttons."""
        i = TPL.index("function renderAccountPanel(")
        self.assertIn('panel.style.display = signedIn ? "block" : "none"', TPL[i:i + 1800])

    def test_it_renders_whenever_the_profile_screen_does(self):
        i = TPL.index("function renderProfile(){")
        self.assertIn("renderAccountPanel();", TPL[i:i + 200])


class TestDeviceList(unittest.TestCase):
    def test_sessions_come_from_clerk_not_our_own_tracking_table(self):
        """active_sessions is our record of a device; Clerk is what actually authorises a
        request. Revoking in Clerk ends the session — deleting one of our rows would only
        lose our record while the browser stayed signed in."""
        i = TPL.index("function loadDevices(")
        self.assertIn("Clerk.user.getSessions()", TPL[i:i + 1200])

    def test_sign_out_others_revokes_and_keeps_the_current_session(self):
        i = TPL.index('others.onclick')
        block = TPL[i:i + 1200]
        self.assertIn("s.revoke()", block)
        self.assertIn("s.id !== current", block)

    def test_no_hard_device_limit_is_enforced_anywhere(self):
        """IMPORTANT, and contrary to how the product is sometimes described: there is no
        2-device restriction in this codebase. `enforce_device_session_limit` was removed
        deliberately (see risk_engine's module docstring) because it was both too harsh —
        a third device permanently suspended a paying customer with no recourse — and too
        weak, since changing a User-Agent minted a brand-new fingerprint. risk_engine
        replaced that binary with a graded score.

        This test exists so that reinstating a hard limit has to be a deliberate act with
        this history in front of whoever does it, rather than something that quietly
        reappears and starts suspending real customers.
        """
        for module in ("security_engine.py", "risk_engine.py", "dashboard.py"):
            src = (ROOT / module).read_text(encoding="utf-8")
            code = "\n".join(l for l in src.splitlines()
                             if not l.strip().startswith("#") and not l.strip().startswith("*"))
            self.assertNotIn("def enforce_device_session_limit", code, module)


if __name__ == "__main__":
    unittest.main()
