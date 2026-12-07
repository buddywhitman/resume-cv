"""Freshness summary shape and the city-coverage report's matching rules (no database)."""
import datetime as dt
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts", "audits"))

import freshness
import city_coverage as cc


class FakeCur:
    def __init__(self):
        self.q = []
        now = dt.datetime.now(dt.timezone.utc)
        self.results = [
            [(100, 90, 80, 6.5, 30.0, now, now)],
            [("jazzhr_api", 70, now, 9.0, 60), ("lever_api", 30, now, 2.0, 30)],
            [(dt.date(2026, 12, 5), 7609), (dt.date(2026, 12, 6), 11987)],
            [(11987,)],
        ]

    def execute(self, sql):
        self.q.append(sql)

    def fetchone(self):
        return self.results[len(self.q) - 1][0]

    def fetchall(self):
        return self.results[len(self.q) - 1]


class Freshness(unittest.TestCase):
    def test_summary(self):
        v = freshness.compute(FakeCur())
        self.assertEqual(v["share_read_24h"], 0.8)
        self.assertEqual(v["median_age_hours"], 6.5)
        self.assertEqual(v["postings_first_seen_24h"], 11987)
        self.assertEqual(v["sources"][0]["read_24h_share"], round(60 / 70, 3))
        self.assertEqual(v["first_seen_per_day"][0]["day"], "2026-12-05")
        self.assertIn("as_of", v)

    def test_get_never_raises(self):
        freshness._cache.update(at=0.0, val=None)
        class Boom:
            def execute(self, *_): raise RuntimeError("db down")
        self.assertIn("error", freshness.get(Boom()))


class CityReport(unittest.TestCase):
    def test_employer_pattern_is_word_bounded(self):
        p = cc.employer_pattern({"name": "Target in India"})
        self.assertFalse(p.search(cc.norm("Targeted Solutions")))
        p = cc.employer_pattern({"name": "Zomato (Eternal)"})
        self.assertTrue(p.search(cc.norm("Zomato Limited")))

    def test_employer_list_is_well_formed(self):
        emps = json.load(open(os.path.join(ROOT, "data", "bangalore_employers.json"), encoding="utf-8"))
        ids = [e["id"] for e in emps]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreater(len(emps), 300)
        self.assertTrue(all({"id", "name", "sector"} <= set(e) for e in emps))


if __name__ == "__main__":
    unittest.main()
