import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()


class TestIntelGateHonoursSeats(unittest.TestCase):
    """A seat holder was shown the org workspace by /api/user/profile and then refused every
    /api/intel call, because that gate read the stored platform role alone."""

    def test_intel_gate_grants_org_admin_and_analyst_seats(self):
        block = SRC.split('elif path.startswith("/api/intel/"):')[1].split("payload[\"_role\"]")[0]
        self.assertIn("org_membership(conn, clerk_id)", block)
        self.assertRegex(block, r'in \("org_admin", "analyst"\)')
        self.assertIn('sub == "flow"', block)

    def test_every_intel_card_has_a_failure_state(self):
        for fn in ("loadIntelOverview", "loadVendors", "loadTech", "loadIntelFlow"):
            body = TPL.split("function " + fn + "(")[1].split("\nfunction ")[0]
            self.assertIn("intelNote(", body, fn)


if __name__ == "__main__":
    unittest.main()


class TestIntelCachingAndWholeWeeks(unittest.TestCase):
    def test_intel_answers_are_cached_per_query(self):
        block = SRC.split('elif path.startswith("/api/intel/"):')[1].split("except Exception as e:")[0]
        self.assertIn("get_cached_response(_ikey)", block)
        self.assertIn("set_cached_response(_ikey", block)
        # The role is per caller, so it must be added after the cache, never stored in it.
        self.assertLess(block.index("set_cached_response(_ikey"), block.index('payload["_role"] = role'))

    def test_flow_window_starts_on_a_week_boundary(self):
        sig = open(os.path.join(HERE, "..", "signals.py"), encoding="utf-8").read()
        self.assertIn("date_trunc('week', NOW() - (%(days)s", sig)
