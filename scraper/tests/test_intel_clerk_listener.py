"""The Clerk organisation listener must not throw analysts out of the intel workspace.

Clerk calls the listener on every session refresh (about once a minute). Found on prod
2026-12-03 with the e2e seat accounts: a seat holder whose Clerk invitation was still
pending (no active Clerk organisation) was sent to the job feed a minute after opening the
workspace, and with an organisation active every refresh re-rendered the open tab.
"""
import re
import unittest
from pathlib import Path

TPL = (Path(__file__).parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class OrgListener(unittest.TestCase):
    def block(self):
        i = TPL.index("var _activeOrg;")
        return TPL[i:TPL.index("// Fetch User Profile", i)]

    def test_only_acts_when_the_active_organisation_changes(self):
        b = self.block()
        self.assertRegex(b, r"if \(oid === _activeOrg\) return;")
        self.assertLess(b.index("_activeOrg = oid"), b.index("if (ev.organization)"))

    def test_no_organisation_never_ejects_a_seat_holder(self):
        b = self.block()
        m = re.search(r"\} else if \(state\.role !== \"analyst\" && !\(STAFF_INTEL && \(intelWorkspaceScope\(\)\.org \|\| state\.role === \"admin\"\)\)\) \{\s*(.*?)\n\s*\}", b, re.S)
        self.assertIsNotNone(m, "the no-organisation branch must be guarded by the analyst role")
        self.assertIn('$("view-app").style.display = "block"', m.group(1))


class PlanGate(unittest.TestCase):
    """A trial seat asking for a whole-history view (earnings) gets 403 upgrade_required.
    The card must say what unlocks it, not offer a Retry that can never succeed."""

    def test_upgrade_errors_carry_the_flag(self):
        i = TPL.index("function iaFail(")      # every read path (single, batch item) builds its error here
        self.assertIn("e.upgrade = !!(d && d.upgrade_required)", TPL[i:i + 400])

    def test_plan_gate_has_no_retry(self):
        i = TPL.index("function iaErr(")
        b = TPL[i:TPL.index("function iaHref", i)]
        g = b[b.index("e.upgrade"):b.index("return;", b.index("e.upgrade"))]
        self.assertNotIn("ia-retry", g)
        self.assertIn("mailto:hello@guaqai.me", g)


class StaffView(unittest.TestCase):
    def test_view_intel_keeps_staff_in_the_workspace(self):
        self.assertIn('var STAFF_INTEL = typeof location !== "undefined" && new URLSearchParams(location.search).get("view") === "intel";', TPL)
        self.assertRegex(
            TPL,
            r'if \(!requestedScope\.org && STAFF_INTEL && '
            r'\(state\.role === "admin" \|\| state\.role === "analyst"\)\) \{\s+enterIntel\(\);',
        )

    def test_scoped_intel_requires_workspace_access_before_routing(self):
        i = TPL.index("var loadProfile = function(attempt)")
        b = TPL[i:TPL.index("loadProfile(0);", i)]
        match = re.search(
            r'if \(requestedScope\.org && await requestedWorkspace\) \{\s+'
            r'window\.ORG_AUDIENCE = requestedScope\.workspace;\s+enterIntel\(\);\s+return;',
            b,
        )
        self.assertIsNotNone(match)
        self.assertLess(b.index("if (prof.suspended)"), match.start())
        self.assertLess(match.end(), b.index('if (requestedScope.org) {'))


if __name__ == "__main__":
    unittest.main()
