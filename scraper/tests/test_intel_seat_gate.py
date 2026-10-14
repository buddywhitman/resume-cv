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
