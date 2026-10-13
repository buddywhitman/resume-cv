"""Exhaustive filter-pane stacking against the promise the feed makes (issue #129).

For a few profile shapes, every combination of up to three pane sections, each with one or two of
the options the pane would offer, is run through feed_index.Engine on a synthetic index, and the
invariants are asserted for each:

  1. chips never change how many roles the person may apply to (only routes and search do);
  2. a chip drawn from the profile's own options only ever narrows the exact matches;
  3. a section left alone keeps the profile's answer (the response says which source each used);
  4. the count shown on a chip equals the exact matches you get by clicking it alone;
  5. nothing eligible is dropped, and exact rows lead the order;
  6. every request answers inside a latency budget.

The synthetic index is built row by row so every section has rows that match and rows that do
not. Real-data speed and SQL parity are checked by scripts/audits/feed_index_parity.py and
scripts/audits/feed_stacking_audit.py against a prod snapshot.
"""
import datetime
import itertools
import random
import time
import unittest

import numpy as np

import feed_index as fi
from tests.test_feed_index import _Companies, _Conn, _parse, _row

CATS = ["data_ai/data/data_eng", "data_ai/data/analytics", "data_ai/ai_ml/nlp", "data_ai/ai_ml/mle",
        "engineering/software/backend", "engineering/software/frontend", "design/graphic",
        "business/sales", "healthcare/nursing"]
PLACES = [("Bengaluru, India", "india"), ("Pune, India", "india"), ("Hyderabad, India", "india"),
          ("London, UK", "uk"), ("Remote", "remote"), ("Dubai, UAE", "ae")]
LEVELS = [("internship", "internship"), ("new_grad", "full_time"), ("junior", "full_time"),
          ("junior", "part_time"), ("mid", "contract"), ("new_grad", "permanent")]


def _rows(n=900, seed=7):
    rnd = random.Random(seed)
    out = []
    for i in range(1, n + 1):
        cat = rnd.choice(CATS)
        loc, scope = rnd.choice(PLACES)
        rt, emp = rnd.choice(LEVELS)
        out.append(_row(
            i, f"{rnd.choice(['Data', 'ML', 'Backend', 'Sales', 'Design', 'Nurse'])} role {i}", cat, loc,
            scope, rt=rt, emp=("internship" if rt == "internship" else emp),
            arr=rnd.choice(["", "remote", "on_site", "hybrid"]), org=rnd.choice(["", "startup", "mnc"]),
            posted_days=rnd.choice([1, 3, 10, 40]), unpaid=rnd.random() < 0.05,
            visa=rnd.choice([None, True, False]), vlik=rnd.choice([None, 0.2, 0.6, 0.9]),
            skills=rnd.sample(["python", "sql", "react", "figma", "excel", "pytorch"], 2),
            scopes=[] if scope == "remote" else [scope]))
    return out


STUDENT = {"categories": ["data_ai/data", "data_ai/ai_ml/nlp"], "cities": ["bengaluru"],
           "location_countries": ["in", "uk"], "work_auth": {"in": ["citizen"]},
           "employment_types": ["internship", "new_grad_program", "full_time"], "education": "bachelors",
           "education_status": "pursuing", "stage": "in_college", "exp": [0, 1],
           "grad_year": datetime.date.today().year + 1, "grad_month": 6, "skills": ["python", "sql"]}
PRO = {"categories": ["engineering/software", "design"], "cities": ["pune"], "location_countries": ["in"],
       "work_auth": {"in": ["citizen"]}, "employment_types": ["full_time", "contract"], "modes": [],
       "education": "bachelors", "stage": "professional", "exp": [1, 5], "skills": ["react", "figma"]}
NO_AUTH = {"categories": ["business/sales"], "cities": [], "location_countries": ["in", "ae"],
           "work_auth": {}, "education": "bachelors", "stage": "professional", "exp": [0, 3]}

# What the pane offers each profile, section by section (the browser's levelOptionList,
# hoursOptionList, placeOptionList and the field tree; values in request form).
OFFERED = {
    "STUDENT": {
        "categories": [["data_ai/data"], ["data_ai/data/data_eng"], ["data_ai/data/analytics"],
                       ["data_ai/ai_ml/nlp"], ["data_ai/data/data_eng", "data_ai/ai_ml/nlp"]],
        "cities": [["bengaluru"], ["pune"], ["bengaluru", "hyderabad"]],
        "location_scopes": [["india"], ["uk"]],
        "role_types": [["internship"], ["new_grad"], ["internship", "new_grad"]],
        # Hours: the profile answered "full time" alone, so the pane shows a line, not chips.
        "work_modes": [["remote"], ["office"]],
        "org_types": [["startup"], ["mnc"]],
        "posted_within_hours": [24 * 7, 24 * 30],
    },
    "PRO": {
        "categories": [["engineering/software/backend"], ["engineering/software/frontend"], ["design/graphic"]],
        "cities": [["pune"], ["bengaluru"]],
        "location_scopes": [["india"]],
        "role_types": [["junior", "mid", "senior", "lead_exec", "founding_engineer"]],
        "employment_kinds": [["full_time"], ["contract"]],
        "work_modes": [["remote"], ["office"]],
        "org_types": [["startup"], ["mnc"]],
        "posted_within_hours": [24 * 7],
    },
    "NO_AUTH": {
        "location_scopes": [["india"], ["ae"]],
        "work_modes": [["remote"], ["office"]],
        "org_types": [["startup"], ["mnc"]],
        "posted_within_hours": [24 * 30],
    },
}
PROFILES = {"STUDENT": STUDENT, "PRO": PRO, "NO_AUTH": NO_AUTH}
SECTION_OF = {"categories": "field", "cities": "place", "location_scopes": "place", "role_types": "level",
              "employment_kinds": "hours", "work_modes": "mode", "org_types": "org",
              "posted_within_hours": "fresh"}
BUDGET_MS = 60          # per request on the synthetic index (the real one: see the audit script)


def _combos(offered, max_sections=3):
    keys = sorted(offered)
    for k in range(1, max_sections + 1):
        for secs in itertools.combinations(keys, k):
            # city and country chips are one pane section: don't stack them as two
            if "cities" in secs and "location_scopes" in secs:
                continue
            for values in itertools.product(*(offered[s] for s in secs)):
                yield dict(zip(secs, values))


class ExhaustiveStacking(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ix = fi.FeedIndex.load(_Conn(_rows()), _parse, yield_s=0)
        cls.eng = fi.Engine({"bengaluru": ["bengaluru", "bangalore"]}, lambda: _Companies(), min_rows=1)

    def run_req(self, prefs, req):
        t = time.perf_counter()
        r = self.eng.run(self.ix, prefs, dict(req))
        return r, (time.perf_counter() - t) * 1000

    def _exact_ids(self, r):
        return {int(self.ix.id[p]) for p, e in zip(r.order, r.exact) if e}

    def test_every_stack_honours_the_promise(self):
        checked = 0
        worst = 0.0
        for pname, prefs in PROFILES.items():
            base, _ = self.run_req(prefs, {})
            base_exact = self._exact_ids(base)
            base_ids = {int(self.ix.id[p]) for p in base.order}
            for chips in _combos(OFFERED[pname]):
                r, ms = self.run_req(prefs, chips)
                worst = max(worst, ms)
                ids = {int(self.ix.id[p]) for p in r.order}
                exact = self._exact_ids(r)
                label = f"{pname} {chips}"
                # 1. the eligible set does not move
                self.assertEqual(r.total, base.total, label)
                self.assertEqual(ids, base_ids, label)
                # 2. narrowing only
                self.assertTrue(exact <= base_exact, f"{label}: a chip widened the exact set")
                # 3. untouched sections keep the profile's answer, touched ones say chip
                touched = {SECTION_OF[k] for k in chips}
                for sec, src in r.sections.items():
                    if sec in touched:
                        self.assertEqual(src, "chip", f"{label}: {sec}")
                    else:
                        self.assertEqual(src, base.sections[sec], f"{label}: {sec} changed")
                # 5. exact rows lead
                flags = list(r.exact)
                if any(flags):
                    self.assertTrue(all(flags[:len(exact)]) and not any(flags[len(exact):]), label)
                self.assertEqual(r.exact_total, len(exact), label)
                checked += 1
        self.assertGreater(checked, 300)
        self.assertLess(worst, BUDGET_MS * 4, f"slowest stack {worst:.0f} ms")

    def test_chip_counts_equal_what_a_click_gives(self):
        """4. facets: the number on a chip is the exact-match count after clicking it alone."""
        for pname, prefs in PROFILES.items():
            offered = OFFERED[pname]
            opts = {"categories": [c[0] for c in offered.get("categories", []) if len(c) == 1],
                    "cities": [c[0] for c in offered.get("cities", []) if len(c) == 1],
                    "places": [c[0] for c in offered.get("location_scopes", []) if len(c) == 1]}
            r = self.eng.run(self.ix, prefs, {"facet_options": opts})
            for path in opts["categories"]:
                clicked, _ = self.run_req(prefs, {"categories": [path]})
                self.assertEqual(r.facets["categories"][path], clicked.exact_total, f"{pname} field {path}")
            for city in opts["cities"]:
                clicked, _ = self.run_req(prefs, {"cities": [city]})
                self.assertEqual(r.facets["cities"][city], clicked.exact_total, f"{pname} city {city}")
            for sc in opts["places"]:
                clicked, _ = self.run_req(prefs, {"location_scopes": [sc]})
                self.assertEqual(r.facets["places"][sc], clicked.exact_total, f"{pname} country {sc}")
            for mode in ("remote", "office"):
                clicked, _ = self.run_req(prefs, {"work_modes": [mode]})
                self.assertEqual(r.facets["modes"][mode], clicked.exact_total, f"{pname} mode {mode}")
            for org in ("startup", "mnc"):
                clicked, _ = self.run_req(prefs, {"org_types": [org]})
                self.assertEqual(r.facets["org"][org], clicked.exact_total, f"{pname} org {org}")
            levels = {"internship": ["internship"], "new_grad": ["new_grad"],
                      "experienced": ["junior", "mid", "senior", "lead_exec", "founding_engineer"]}
            offered_levels = [v for v in offered.get("role_types", []) if len(v) == 1 or len(v) == 5]
            for key, want in levels.items():
                if want not in offered_levels:      # the pane never offers it to this profile
                    continue
                clicked, _ = self.run_req(prefs, {"role_types": want})
                self.assertEqual(r.facets["levels"][key], clicked.exact_total, f"{pname} level {key}")
            for hours in [v[0] for v in offered.get("employment_kinds", [])]:
                clicked, _ = self.run_req(prefs, {"employment_kinds": [hours]})
                self.assertEqual(r.facets["hours"][hours], clicked.exact_total, f"{pname} hours {hours}")

    def test_routes_narrow_eligibility_only_within_the_profile(self):
        prefs = dict(STUDENT, routes=["sponsored", "borderless"])
        base, _ = self.run_req(prefs, {})
        for routes in (["authorized"], ["sponsored"], ["borderless"], ["authorized", "sponsored"]):
            r, _ = self.run_req(prefs, {"routes": routes})
            self.assertLessEqual(r.total, base.total, routes)
            got = {int(self.ix.id[p]) for p in r.order}
            self.assertTrue(got <= {int(self.ix.id[p]) for p in base.order}, routes)

    def test_sort_and_lucky_keep_membership(self):
        for prefs in PROFILES.values():
            base, _ = self.run_req(prefs, {})
            ids = sorted(int(self.ix.id[p]) for p in base.order)
            for sort in ("fresh", "lucky"):
                r, _ = self.run_req(prefs, {"sort": sort, "seed": "x"})
                self.assertEqual(sorted(int(self.ix.id[p]) for p in r.order), ids, sort)

    def test_repeated_requests_are_cached_and_identical(self):
        req = {"cities": ["bengaluru"], "cache_key": "stack-test"}
        a, _ = self.run_req(STUDENT, req)
        t = time.perf_counter()
        b, _ = self.run_req(STUDENT, req)
        self.assertLess((time.perf_counter() - t) * 1000, 5)
        self.assertTrue(np.array_equal(a.order, b.order))


if __name__ == "__main__":
    unittest.main(verbosity=2)
