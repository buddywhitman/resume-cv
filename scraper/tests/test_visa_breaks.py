"""Visa structural-break statistics (#78 item 6): pure functions, no database."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://localhost/none")
import intel  # noqa: E402


def ar1(n, rho=0.8, sd=0.3, seed=7):
    r, x, out = random.Random(seed), 0.0, []
    for _ in range(n):
        x = rho * x + r.gauss(0, sd)
        out.append(x)
    return out


class MeanShiftBreak(unittest.TestCase):
    def test_finds_a_real_shift_and_its_date(self):
        y = [12.0 + e + (2.0 if i >= 25 else 0.0) for i, e in enumerate(ar1(45))]
        b = intel.mean_shift_break(y)
        self.assertLessEqual(abs(b["index"] - 25), 2)
        self.assertGreater(b["shift_pp"], 1.0)
        self.assertIn(b["significance"], ("1%", "5%"))

    def test_autocorrelated_noise_is_not_a_break(self):
        # Persistent wiggles are what an iid test mistakes for breaks; HAC must not.
        hits = sum(1 for s in range(20)
                   if intel.mean_shift_break([10 + e for e in ar1(45, seed=s)])["significance"]
                   in ("1%", "5%"))
        self.assertLessEqual(hits, 4)

    def test_chow_at_a_known_date(self):
        y = [5.0 + e + (1.5 if i >= 20 else 0.0) for i, e in enumerate(ar1(42, sd=0.2))]
        b = intel.mean_shift_break(y, at=20)
        self.assertEqual(b["index"], 20)
        self.assertIsNotNone(b["significance"])

    def test_flat_and_perfect_step_series_stay_valid_json(self):
        import json
        for y in ([0.0] * 40, [5.0] * 20 + [9.0] * 20):
            json.dumps(intel.mean_shift_break(y), allow_nan=False)
        self.assertIsNone(intel.mean_shift_break([0.0] * 40)["significance"])
        self.assertEqual(intel.mean_shift_break([5.0] * 20 + [9.0] * 20)["significance"], "1%")

    def test_too_short_or_date_at_the_edge(self):
        self.assertIsNone(intel.mean_shift_break([1.0] * 10))
        self.assertIsNone(intel.mean_shift_break([1.0, 2.0] * 15, at=2))


class CoverageOverlay(unittest.TestCase):
    def points(self):
        # prod shape: boards are added every day, so only a day far above the median counts
        base = [{"d": f"2026-11-{i:02d}", "new_boards": 300, "coverage_steps": 9} for i in range(1, 29)]
        base[4]["new_boards"] = 715                     # 11-05
        base[14]["coverage_steps"] = 96                 # 11-15
        return base

    def test_event_days_are_relative_to_a_normal_day(self):
        ev, typical = intel.coverage_event_days(self.points(), ["2026-11-24", "2026-10-13"])
        self.assertEqual(typical, {"new_boards": 300, "coverage_steps": 9})
        self.assertEqual([(e["d"], e["kinds"]) for e in ev], [
            ("2026-10-13", ["tagging"]), ("2026-11-05", ["new_boards"]),
            ("2026-11-15", ["coverage_steps"]), ("2026-11-24", ["tagging"])])

    def test_breaks_near_an_event_are_marked(self):
        ev, _ = intel.coverage_event_days(self.points(), [])
        rows = [{"break_date": d} for d in ("2026-11-07", "2026-11-17", "2026-11-10", "2026-11-21")]
        intel.overlay_coverage(rows, ev)
        self.assertEqual([r["coverage"]["coincides"] for r in rows], [True, True, False, False])
        self.assertEqual(rows[0]["coverage"]["events"][0]["d"], "2026-11-05")


class WarmKeys(unittest.TestCase):
    def test_the_quant_defaults_are_warmed_under_the_keys_the_browser_sends(self):
        import urllib.parse

        import dashboard
        warmed = {dashboard.intel_cache_key(s, q) for s, q in dashboard.INTEL_WARM_QUERIES}
        # exactly what the tabs request on first paint (iaQS and parse_qs both drop blanks)
        for sub, qs in (("overview", ""), ("flow", "weeks=6"), ("technologies", ""),
                        ("vendors", "category=data_platform"), ("tickers", "days=30"), ("sectors", "days=30"),
                        ("sectors", "days=30&level=sector"), ("series", "days=30&dim=total"),
                        ("movers", "days=7&group=market&kind=country"),
                        ("movers", "days=7&group=company&kind=total&limit=40&min_base=10"),
                        ("skill_trends", "days=30&limit=40&min_mentions=30"),
                        ("skill_trends", "category=data_platform&days=30"),
                        ("visa", "group=country&min_roles=50"), ("visa_series", "days=90"), ("visa_breaks", "")):
            q = urllib.parse.parse_qs(qs + "&clerk_id=u1")
            self.assertIn(dashboard.intel_cache_key(sub, q), warmed, sub + "?" + qs)


if __name__ == "__main__":
    unittest.main()
