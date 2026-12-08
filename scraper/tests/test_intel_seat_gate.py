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
        gate = SRC.split("def intel_gate(self, conn, clerk_id")[1].split("\n    def ")[0]
        self.assertIn("org_membership(conn, clerk_id, org_key)", gate)
        self.assertRegex(gate, r'in \("org_admin", "analyst", "viewer"\)')
        handler = SRC.split('elif path.startswith("/api/intel/"):')[1].split("elif path ==")[0]
        self.assertRegex(handler, r"self\.intel_gate\(\s*conn, clerk_id,")
        self.assertIn('query.get("org", [None])[0], query.get("workspace", [None])[0]', handler)
        self.assertIn('if sub == "flow":', SRC.split("def _intel_compute(")[1].split("\ndef ")[0])

    def test_every_intel_card_has_a_failure_state(self):
        for fn in ("loadIntelOverview", "loadVendors", "loadTech", "loadIntelFlow"):
            body = TPL.split("function " + fn + "(")[1].split("\nfunction ")[0]
            self.assertIn("intelNote(", body, fn)


if __name__ == "__main__":
    unittest.main()


class TestIntelCachingAndWholeWeeks(unittest.TestCase):
    def test_intel_answers_are_cached_per_query(self):
        cached = SRC.split("def intel_cached(")[1].split("\ndef ")[0]
        self.assertIn("get_cached_response(key", cached)
        self.assertIn("_intel_store(key, payload", cached)
        self.assertIn("_single_flight(key)", cached)
        # The role is per caller, so it is added to the response, never stored in the cache.
        handler = SRC.split('elif path.startswith("/api/intel/"):')[1].split("elif path ==")[0]
        self.assertIn("dict(payload, _role=role)", handler)
        self.assertNotIn("_role", cached)

    def test_flow_window_starts_on_a_week_boundary(self):
        sig = open(os.path.join(HERE, "..", "signals.py"), encoding="utf-8").read()
        self.assertIn("date_trunc('week', NOW() - (%(days)s", sig)
