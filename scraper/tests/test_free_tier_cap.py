"""A free account sees its top 15 in any list, enforced server-side; the limit is on Apply."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
HERE = os.path.dirname(os.path.abspath(__file__))
DASH = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()
API = open(os.path.join(HERE, "..", "api_keys.py"), encoding="utf-8").read()


class FreeTier(unittest.TestCase):
    def test_a_free_list_is_never_smaller_than_fifteen(self):
        self.assertIn("FREE_TIER_ROWS = free_reveals.CAP", DASH)
        import free_reveals as fr
        self.assertGreaterEqual(fr.CAP, 15)

    def test_free_never_pages_and_is_sliced_after_every_filter(self):
        self.assertIn("if not is_pro_access:\n                            page_no = 0", DASH)
        self.assertIn("jobs = jobs[:FREE_TIER_ROWS]", DASH)

    def test_free_trial_is_off_by_default(self):
        self.assertIn('"FREE_API_TRIAL_CALLS", "0"', API)

    def test_connector_account_routes_go_through_the_daily_limit(self):
        self.assertEqual(API.count("    _account_gate(conn, "), 2)
        self.assertIn('"FREE_ACCOUNT_CALLS_PER_DAY", "5"', API)


if __name__ == "__main__":
    unittest.main()


class MapLedger(unittest.TestCase):
    """The map keeps a ledger of what it has shown, so pins cannot be walked one by one."""

    def test_map_jobs_uses_the_ledger_not_a_per_pin_cap(self):
        self.assertIn("self._free_visible(cid, rows", DASH)
        self.assertNotIn("MAP_ANON_ROWS", DASH)

    def test_the_ledger_table_and_module_ship(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS free_reveals", DASH)
        self.assertIn("import free_reveals", DASH)

    def test_the_ledger_fails_closed(self):
        # An unreadable ledger shows nothing (and, to the map, no free slots left).
        self.assertIn("log.warning(f\"[free-ledger] {e}\")\n            return ([], 0) if with_left else []", DASH)


class MapPromptOnlyWhenExhausted(unittest.TestCase):
    """The map's upgrade prompt appears only once the ten free roles are used up; paid sees none."""

    def test_gate_waits_for_an_empty_ledger(self):
        self.assertIn("if left == 0 and (len(rows) < seen", DASH)

    def test_jobmap_never_covers_the_map_and_blurs_the_pane_for_free(self):
        js = open(os.path.join(os.path.dirname(__file__), "..", "jobmap.js"), encoding="utf-8").read()
        self.assertIn('if (auth.state === "paid") return;', js)
        # No upgrade bar over the map: every pin stays clickable; the prompt is in the roles panel.
        self.assertNotIn('showDock("upgrade")', js)
        self.assertIn("jm-lock", js)
        self.assertIn("jm-blur", js)
        self.assertNotIn("d.soft", js)

    def test_map_counts_its_own_ten(self):
        self.assertIn('surface="map"', DASH)
        import free_reveals as fr
        self.assertNotEqual(fr.visitor_key("user_1", "1.1.1.1"), fr.visitor_key("user_1", "1.1.1.1", "map"))
        self.assertNotEqual(fr.visitor_key("", "1.1.1.1"), fr.visitor_key("", "1.1.1.1", "map"))
