"""reel_pack.py: five lists from cached intel answers, each row with a hook built from its numbers."""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import reel_pack  # noqa: E402


def fake(sub, q):
    if sub == "movers":
        if q.get("key") == ["new_grad"]:
            return 200, {"surges": [{"group": "Infosys", "before": 60, "after": 90, "delta": 30, "pct": 50.0}]}
        return 200, {"as_of": "2026-12-19", "since": "2026-12-12",
                     "surges": [{"group": f"Up{i}", "before": 100, "after": 150 + i, "delta": 50 + i, "pct": 50.0}
                                for i in range(8)],
                     "declines": [{"group": "Acme", "before": 412, "after": 272, "delta": -140, "pct": -34.0}]}
    if sub == "skill_trends":
        return 200, {"emerging": [{"skill": "rust", "share_then_pct": 0.4, "share_now_pct": 0.6, "share_index": 150}],
                     "declining": [{"skill": "jquery", "share_then_pct": 0.9, "share_now_pct": 0.5, "share_index": 55}]}
    if sub == "visa_breaks":
        return 200, {"rows": [
            {"country": "uk", "break_date": "2026-11-02", "before": 9.1, "after": 5.4, "p_value": 0.01},
            {"country": "us", "break_date": "2026-11-05", "before": 4.0, "after": 3.0, "p_value": 0.01,
             "coverage": {"coincides": True}},
            {"country": "de", "break_date": "2026-11-09", "before": 2.0, "after": 2.4, "p_value": 0.2}]}
    if sub == "lifecycle":
        co = q["entity"][0]
        return 200, {"closed": {"n": {"Big": 300, "Rotating": 500, "Tiny": 5}[co],
                                "repost_rate": {"Big": 0.31, "Rotating": 0.9, "Tiny": 0.8}[co],
                                "share_closed_same_day": 0.8 if co == "Rotating" else 0.05,
                                "median_days_open": 21.0}}
    return 404, {}


class ReelPackTests(unittest.TestCase):
    def setUp(self):
        self.pack = reel_pack.build(fake, ["Big", "Rotating", "Tiny"], today=date(2026, 12, 21))

    def test_lists_capped_and_dated(self):
        self.assertEqual(self.pack["week_of"], "2026-12-21")
        self.assertEqual(self.pack["as_of"], "2026-12-19")
        self.assertEqual(len(self.pack["surges"]), reel_pack.TOP)

    def test_hooks_state_the_numbers(self):
        self.assertEqual(self.pack["pullbacks"][0]["hook"],
                         "Acme took down 140 open roles in 7 days (412 → 272, -34%).")
        self.assertIn("new-grad roles", self.pack["new_grad_surges"][0]["hook"])
        self.assertIn("rust went from 0.4% to 0.6%", self.pack["skills_up"][0]["hook"])
        self.assertEqual(self.pack["skills_down"][0]["skill"], "jquery")

    def test_visa_keeps_only_significant_and_clear_of_coverage(self):
        self.assertEqual([r["country"] for r in self.pack["visa"]], ["uk"])
        self.assertIn("9.1% to 5.4%", self.pack["visa"][0]["hook"])

    def test_reposts_skip_small_and_rotating_feeds(self):
        self.assertEqual([r["company"] for r in self.pack["reposts"]], ["Big"])
        self.assertIn("31% of the 300 roles", self.pack["reposts"][0]["hook"])

    def test_failed_reads_give_empty_lists(self):
        def boom(sub, q):
            raise RuntimeError("down")
        p = reel_pack.build(boom, ["Big"])
        for k in ("pullbacks", "surges", "new_grad_surges", "skills_up", "skills_down", "visa", "reposts"):
            self.assertEqual(p[k], [])


if __name__ == "__main__":
    unittest.main()
