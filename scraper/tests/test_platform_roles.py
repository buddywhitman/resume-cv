"""Platform RBAC: the first real role model, and the bug that motivated it.

Reported: "I just signed in with guaqai@gmail.com but I was redirected to onboarding
instead of rendering the admin view."

Cause: ADMIN_EMAIL was consulted in exactly one place — HTTP Basic Auth on /admin — and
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
    """Minimal cursor stand-in: one users row, and it records UPDATEs."""

    def __init__(self, email, role="member"):
        self.email, self.role, self.updates = email, role, []

    def execute(self, sql, params=()):
        self._sql = sql
        if sql.strip().upper().startswith("UPDATE"):
            self.updates.append(params)
            self.role = "admin"

    def fetchone(self):
        if "SELECT COALESCE(platform_role" in self._sql and ", email" in self._sql:
            return (self.role, self.email)
        return (self.role,)


def role_for(email, admin_email="owner@example.com", stored="member"):
    import dashboard as D
    orig = D.ADMIN_EMAIL
    D.ADMIN_EMAIL = admin_email
    try:
        h = type("H", (), {"platform_role": D.DashboardHandler.platform_role})()
        return h.platform_role(_Cur(email, stored), "user_x"), _Cur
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


class TestRoleIsEnforcedServerSide(unittest.TestCase):
    def test_intel_endpoints_check_the_role_on_the_server(self):
        """The browser's copy of the role is a routing hint. If the endpoint trusted it,
        anyone could read the intelligence product by editing a variable."""
        i = DASH.index('path.startswith("/api/intel/")')
        block = DASH[i:i + 1600]
        self.assertIn("self.platform_role(cur, clerk_id)", block)
        self.assertIn("403", block)

    def test_intel_endpoints_resolve_identity_before_trusting_it(self):
        i = DASH.index('path.startswith("/api/intel/")')
        self.assertIn("self.resolve_clerk_id(", DASH[i:i + 400])

    def test_the_role_column_is_an_alter_not_only_a_create(self):
        """CREATE TABLE IF NOT EXISTS is a no-op on an existing table, so a column added
        only there never lands on any database that already exists — the exact trap that
        left the telegram_* columns declared and absent everywhere."""
        self.assertIn("ALTER TABLE users ADD COLUMN IF NOT EXISTS platform_role", DASH)

    def test_role_failure_fails_closed(self):
        """A lookup error must lose a privilege, never grant one."""
        i = DASH.index("def platform_role(")
        self.assertIn('return "member"', DASH[i:i + 2000])


class TestStaffRoutingInTheClient(unittest.TestCase):
    def test_staff_skip_the_consumer_onboarding_wizard(self):
        """Staff have no consumer job-seeking profile and must never be asked to build
        one. Admin and analyst go to different places — the ops console and the analyst
        workspace are different products for different people, and conflating them is
        what sent the platform owner to an empty hiring-intelligence dashboard."""
        self.assertIn('state.role === "admin"', TPL)
        admin_branch = TPL[TPL.index('if (state.role === "admin")'):][:700]
        self.assertIn('window.location.href = "/admin"', admin_branch)
        analyst_branch = TPL[TPL.index('} else if (state.role === "analyst")'):][:400]
        self.assertIn("enterIntel()", analyst_branch)

    def test_the_staff_check_runs_before_the_onboarding_branch(self):
        """Ordering is the whole fix: onboarding is checked first for everyone else, and
        staff have no consumer profile to complete."""
        self.assertLess(TPL.index('if (state.role === "admin")'),
                        TPL.index("if (!prof.onboarding_completed)"))

    def test_entitlements_are_applied_after_the_preferences_load(self):
        """Applied earlier, the preferences row overwrites onboarding_completed and the
        owner lands back in the wizard — which is how the reported bug survived a first
        attempt at fixing it."""
        i = DASH.index('user_info.get("platform_role") in ("admin", "analyst")')
        j = DASH.index('user_info["onboarding_completed"] = bool(ob_done)')
        self.assertGreater(i, j)


if __name__ == "__main__":
    unittest.main()
