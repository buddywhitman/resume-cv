"""/v1/intel/*: the workspace's reads over an API key, and the history cap a tier may carry."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import dashboard  # noqa: E402
import organizations  # noqa: E402


class TestDataNote(unittest.TestCase):
    """Every number says what it is (#78): the note is on both families and never written into the shared cache."""

    def get(self, path, tier="team", **patches):
        h = mock.MagicMock()
        caller = {"entitlements": dict(organizations.TIERS[tier], signals=True), "calls_today": 1, "quota": 10}
        with mock.patch.object(dashboard, "db_pool", mock.MagicMock()), \
                mock.patch.object(dashboard.api_keys, "verify", return_value=caller), \
                mock.patch.object(dashboard, "intel_cached", return_value=patches.get("cached", (200, {}))):
            h.v1_signals = lambda *a: patches.get("signal")
            dashboard.DashboardHandler.handle_v1(h, path, {})
        return h.send_json.call_args

    def test_both_families_carry_it(self):
        cached = {"rows": [1]}
        sent = self.get("/v1/intel/series", cached=(200, cached)).args[0]
        self.assertEqual(sent, {"rows": [1], "data_note": dashboard.DATA_NOTE})
        self.assertEqual(cached, {"rows": [1]})
        self.assertEqual(self.get("/v1/signals/flow", signal={"weeks": []}).args[0]["data_note"], dashboard.DATA_NOTE)

    def test_an_error_does_not(self):
        self.assertNotIn("data_note", self.get("/v1/intel/series", cached=(400, {"error": "x"})).args[0])


class TestIntelApi(unittest.TestCase):
    def _call(self, name, params, tier, **over):
        ent = dict(organizations.TIERS[tier], **over)
        seen = {}

        def fake_cached(conn, sub, q):
            seen.update(sub=sub, q=q)
            return 200, {"ok": True}
        with mock.patch.object(dashboard, "intel_cached", fake_cached):
            status, payload = dashboard.intel_api(None, name, params, ent)
        return status, payload, seen

    def test_pilots_see_the_whole_panel(self):
        _, _, seen = self._call("series", {"days": ["180"]}, "trial")
        self.assertEqual(seen["q"]["days"], ["180"])
        status, payload, _ = self._call("", {}, "trial")
        self.assertEqual((status, payload["history_days"]), (200, "full panel"))

    def test_a_capped_entitlement_is_held_to_its_window(self):
        _, _, seen = self._call("series", {"days": ["180"], "entity": ["T:NVDA"]}, "trial", intel_history_days=30)
        self.assertEqual(seen["q"]["days"], ["30"])
        self.assertEqual(seen["q"]["entity"], ["T:NVDA"])

    def test_the_cap_applies_when_days_is_omitted_or_junk(self):
        _, _, seen = self._call("movers", {}, "trial", intel_history_days=30)
        self.assertEqual(seen["q"]["days"], ["30"])
        _, _, seen = self._call("movers", {"days": ["abc"]}, "trial", intel_history_days=30)
        self.assertEqual(seen["q"]["days"], ["30"])

    def test_paid_tiers_keep_full_history(self):
        for tier in ("team", "enterprise"):
            _, _, seen = self._call("series", {"days": ["180"]}, tier)
            self.assertEqual(seen["q"]["days"], ["180"])

    def test_api_key_never_reaches_the_cache_key(self):
        _, _, seen = self._call("tickers", {"api_key": ["guaq_sk_x"]}, "team")
        self.assertNotIn("api_key", seen["q"])

    def test_settings_and_unknown_names_are_not_served(self):
        for name in ("settings", "nope"):
            status, payload, seen = self._call(name, {}, "team")
            self.assertEqual(status, 404)
            self.assertFalse(seen)

    def test_index_lists_every_endpoint_the_workspace_computes(self):
        status, payload, _ = self._call("", {}, "trial", intel_history_days=30)
        self.assertEqual(status, 200)
        self.assertEqual(payload["history_days"], 30)
        for name in dashboard.INTEL_API_DOCS:
            self.assertIn(name, dashboard.INTEL_TTL, name)      # every documented one is cached

    def test_tiers_declare_the_new_entitlements(self):
        for tier, row in organizations.TIERS.items():
            self.assertIn("intel_history_days", row, tier)
            self.assertIn("datasets", row, tier)
        self.assertFalse(organizations.TIERS["trial"]["datasets"])


if __name__ == "__main__":
    unittest.main()
