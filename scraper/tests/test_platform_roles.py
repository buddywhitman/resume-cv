"""Platform RBAC: the first real role model, and the bug that motivated it.

Reported: "I just signed in with guaqai@gmail.com but I was redirected to onboarding
instead of rendering the admin view."

Cause: ADMIN_EMAIL was consulted in exactly one place - HTTP Basic Auth on /admin - and
nowhere in the Clerk-authenticated app. So the platform owner signing in got an ordinary
free consumer account, and the onboarding wizard, because a brand-new account genuinely
has no profile. The wizard was working correctly; nothing had ever connected the two
identities.
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

DASH = (Path(__file__).parent.parent / "dashboard.py").read_text(encoding="utf-8")
TPL = (Path(__file__).parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class _Cur:
    """Minimal cursor stand-in: one users row, and it records UPDATEs.

    `verified` is the Clerk-verified address (users.verified_email); `claimed` is the
    browser-supplied users.email, which must never grant anything."""

    def __init__(self, verified, role="member", claimed=""):
        self.verified, self.claimed, self.role, self.updates = verified, claimed, role, []

    def execute(self, sql, params=()):
        self._sql = sql
        if sql.strip().upper().startswith("UPDATE"):
            self.updates.append(params)
            if "platform_role" in sql:
                self.role = "admin"

    def fetchone(self):
        if "SELECT verified_email" in self._sql:
            return (self.verified or None,)
        return (self.role,)


def role_for(verified, admin_email="owner@example.com", stored="member", claimed=""):
    import dashboard as D
    orig = D.ADMIN_EMAIL
    D.ADMIN_EMAIL = admin_email
    try:
        h = type("H", (), {"platform_role": D.DashboardHandler.platform_role})()
        return h.platform_role(_Cur(verified, stored, claimed), "user_x"), _Cur
    finally:
        D.ADMIN_EMAIL = orig


class TestRoleResolution(unittest.TestCase):
    def test_admin_email_is_recognised(self):
        self.assertEqual(role_for("owner@example.com")[0], "admin")

    def test_match_is_case_and_whitespace_insensitive(self):
        """Clerk hands back whatever the user typed; an env var often has a stray space.
        Neither should cost the owner their access."""
        self.assertEqual(role_for("  Owner@Example.COM ")[0], "admin")

    def test_an_ordinary_user_is_not_promoted(self):
        self.assertEqual(role_for("someone@else.com")[0], "member")

    def test_a_lookalike_address_is_not_promoted(self):
        """Substring matching here would hand admin to anyone who could register a
        similar address."""
        for impostor in ("owner@example.com.attacker.io", "notowner@example.com",
                         "owner@example.co"):
            self.assertEqual(role_for(impostor)[0], "member", impostor)

    def test_a_browser_supplied_email_never_grants_admin(self):
        """The exploit this closes: POST /api/user/profile {"email": ADMIN_EMAIL} wrote
        users.email, which platform_role then matched. Only the Clerk-verified address
        counts now - an unverified claim of the owner's address is just a string."""
        self.assertEqual(role_for("", claimed="owner@example.com")[0], "member")
        self.assertEqual(role_for("attacker@x.io", claimed="owner@example.com")[0], "member")

    def test_platform_role_takes_no_email_from_the_request(self):
        """The old signature accepted an `email` argument that call sites filled from
        `?email=`. It must not be possible to pass one in again."""
        import inspect
        import dashboard as D
        params = inspect.signature(D.DashboardHandler.platform_role).parameters
        self.assertNotIn("email", params)
        # Org seats bind by email too, so the same rule applies to every membership
        # lookup: only org_membership() (which uses the verified address) may call it.
        for call in re.findall(r"membership_for\([^)]*\)", DASH):
            self.assertNotIn("query", call, call)
            self.assertNotIn("body", call, call)


class TestRoleIsEnforcedServerSide(unittest.TestCase):
    def test_intel_endpoints_check_the_role_on_the_server(self):
        """The browser's copy of the role is a routing hint. If the endpoint trusted it,
        anyone could read the intelligence product by editing a variable."""
        i = DASH.index('path.startswith("/api/intel/")')
        block = DASH[i:i + 1600]
        self.assertRegex(block, r"self\.intel_gate\(\s*conn, clerk_id,")
        self.assertIn("403", block)
        gate = DASH.split("def intel_gate(self, conn, clerk_id")[1].split("\n    def ")[0]
        self.assertIn("self.platform_role(cur, clerk_id)", gate)

    def test_intel_endpoints_resolve_identity_before_trusting_it(self):
        i = DASH.index('path.startswith("/api/intel/")')
        self.assertIn("self.resolve_clerk_id(", DASH[i:i + 400])

    def test_the_role_column_is_an_alter_not_only_a_create(self):
        """CREATE TABLE IF NOT EXISTS is a no-op on an existing table, so a column added
        only there never lands on any database that already exists - the exact trap that
        left the telegram_* columns declared and absent everywhere."""
        self.assertIn("ALTER TABLE users ADD COLUMN IF NOT EXISTS platform_role", DASH)

    def test_role_failure_fails_closed(self):
        """A lookup error must lose a privilege, never grant one."""
        i = DASH.index("def platform_role(")
        self.assertIn('return "member"', DASH[i:i + 2000])


class TestStaffRoutingInTheClient(unittest.TestCase):
    def test_staff_skip_the_consumer_onboarding_wizard(self):
        """Staff have no consumer job-seeking profile and must never be asked to build
        one. Admin and analyst go to different places - the ops console and the analyst
        workspace are different products for different people, and conflating them is
        what sent the platform owner to an empty hiring-intelligence dashboard."""
        self.assertIn('state.role === "admin"', TPL)
        admin_branch = TPL[TPL.index('if (state.role === "admin")'):][:700]
        self.assertIn('window.location.href = "/admin"', admin_branch)
        # Analysts, and any seat of an organisation, reach the workspace (test_org_audience).
        analyst_branch = TPL[TPL.index('} else if (state.role === "analyst"'):][:600]
        self.assertIn("enterIntel()", analyst_branch)

    def test_the_staff_check_runs_before_the_onboarding_branch(self):
        """Ordering is the whole fix: onboarding is checked first for everyone else, and
        staff have no consumer profile to complete."""
        self.assertLess(TPL.index('if (state.role === "admin")'),
                        TPL.index("if (!prof.onboarding_completed)"))

    def test_entitlements_are_applied_after_the_preferences_load(self):
        """Applied earlier, the preferences row overwrites onboarding_completed and the
        owner lands back in the wizard - which is how the reported bug survived a first
        attempt at fixing it."""
        i = DASH.index('user_info.get("platform_role") in ("admin", "analyst")')
        # The preferences load now lives in load_profile_preferences and the route assigns its result.
        j = DASH.index('user_info["onboarding_completed"] = loaded["onboarding_completed"]')
        self.assertGreater(i, j)


if __name__ == "__main__":
    unittest.main()
