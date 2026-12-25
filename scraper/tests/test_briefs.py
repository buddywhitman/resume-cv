"""briefs.py: spec cleaning, slug, data assembly from cached intel answers, and the page."""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import briefs  # noqa: E402


def _series(start_index: float, end_index: float, days: int = 61):
    out = []
    for i in range(days):
        d = date.fromordinal(date(2026, 10, 20).toordinal() + i)
        out.append({"d": d.isoformat(), "index": start_index + (end_index - start_index) * i / (days - 1),
                    "level": 100})
    return out


class FakeIntel:
    def __init__(self, missing=()):
        self.calls = []
        self.missing = set(missing)

    def __call__(self, sub, query):
        self.calls.append((sub, query))
        name = (query.get("entity") or [""])[0]
        if name in self.missing:
            return 200, {"entities": [], "missing": [{"key": name}]}
        if sub == "compare":
            grow = {"Zepto": (100, 130), "Blinkit": (100, 80)}.get(name, (100, 101))
            return 200, {"entities": [{"label": name, "series": _series(*grow),
                                       "mix": {"open_roles": 412,
                                               "seniority": {"new_grad": 20, "intern": 4, "senior": 50}}}]}
        if sub == "lifecycle":
            return 200, {"closed": {"n": 120, "repost_rate": 0.22 if name == "Blinkit" else 0.04,
                                    "median_days_open": 18.5},
                         "open": {"n": 400, "share_older_than_60d": 0.12}}
        if sub == "skill_trends":
            return 200, {"new": [{"skill": "rust"}], "emerging": [{"skill": "kafka"}, {"skill": "rust"}]}
        if sub == "lm_curriculum":
            return 200, {"total": 5300, "coverage": 0.61, "demand_weighted_coverage": 0.34,
                         "missing": [{"skill": "kubernetes", "roles": 300, "growth_4w": 0.12, "new_30d": 80},
                                     {"skill": "terraform", "roles": 120, "growth_4w": 0.31, "new_30d": 40},
                                     {"skill": "tiny", "roles": 2, "growth_4w": 3.0, "new_30d": 1}],
                         "low_demand": [{"skill": "cobol", "roles": 1}]}
        if sub == "visa_breaks":
            c = query["country"][0]
            rows = [{"break_date": "2026-11-02", "before": 9.1, "after": 5.4, "shift_pp": -3.7,
                     "p_value": 0.02, "coverage": {"coincides": False}}] if c == "uk" else \
                   [{"break_date": "2026-10-01", "before": 1, "after": 1.2, "shift_pp": 0.2, "p_value": 0.6}]
            return 200, {"rows": rows}
        return 404, {}


class SpecTests(unittest.TestCase):
    def test_vc_spec_dedupes_and_caps(self):
        spec, errs = briefs.normalise("vc", {"title": " Accel  India ", "portfolio": "Zepto, zepto,Razorpay",
                                             "peers": ["Blinkit"] * 3 + [f"P{i}" for i in range(10)]})
        self.assertEqual(errs, [])
        self.assertEqual(spec["title"], "Accel India")
        self.assertEqual(spec["portfolio"], ["Zepto", "Razorpay"])
        self.assertEqual(len(spec["portfolio"]) + len(spec["peers"]), briefs.MAX_COMPANIES)

    def test_vc_needs_portfolio_and_title(self):
        _, errs = briefs.normalise("vc", {"peers": "Blinkit"})
        self.assertTrue(any("title" in e for e in errs))
        self.assertTrue(any("portfolio" in e for e in errs))

    def test_uni_validates_programme_and_country(self):
        _, errs = briefs.normalise("uni", {"title": "X", "programme": "astrology", "country": "mars"})
        self.assertTrue(any("programme" in e for e in errs))
        self.assertTrue(any("mars" in e for e in errs))
        spec, errs = briefs.normalise("uni", {"title": "MAHE", "programme": "cse_it", "country": "UK, us"})
        self.assertEqual(errs, [])
        self.assertEqual(spec["countries"], ["uk", "us"])

    def test_unknown_kind(self):
        self.assertTrue(briefs.normalise("gov", {"title": "x"})[1])

    def test_slug_is_unguessable_and_valid(self):
        a, b = briefs.slugify("Accel India!"), briefs.slugify("Accel India!")
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("accel-india-"))
        self.assertRegex(a, briefs.SLUG_RE)

    def test_load_rejects_bad_slug_without_db(self):
        self.assertIsNone(briefs.load(None, "vc", "../../etc"))
        self.assertIsNone(briefs.load(None, "xx", "abc-12345678"))


class DataTests(unittest.TestCase):
    def test_delta_over_window(self):
        s = _series(100, 130)
        self.assertAlmostEqual(briefs._delta(s, 60), 30.0, places=1)
        self.assertGreater(briefs._delta(s, 30), 10)
        self.assertIsNone(briefs._delta(s[:1], 30))

    def test_vc_rows_headline_and_missing(self):
        fake = FakeIntel(missing={"Ghost Co"})
        d = briefs.vc_data(fake, {"portfolio": ["Zepto", "Ghost Co"], "peers": ["Blinkit"]})
        rows = {r["name"]: r for r in d["rows"]}
        self.assertFalse(rows["Ghost Co"]["found"])
        self.assertEqual(rows["Zepto"]["open_roles"], 412)
        self.assertEqual(rows["Zepto"]["new_skills"], ["rust", "kafka"])
        self.assertEqual(rows["Blinkit"]["role"], "peer")
        text = " ".join(d["headline"])
        self.assertIn("Zepto grew", text)
        self.assertIn("Blinkit cut", text)
        self.assertIn("Blinkit reposts 22%", text)

    def test_uni_rising_filters_small_and_sorts_by_growth(self):
        fake = FakeIntel()
        d = briefs.uni_data(fake, {"programme": "cse_it", "countries": ["uk", "us"], "companies": ["Infosys"],
                                   "city": ""})
        self.assertEqual([r["skill"] for r in d["rising"]], ["terraform", "kubernetes"])
        self.assertEqual(len(d["breaks"]), 1)
        self.assertEqual(d["breaks"][0]["country"], "uk")
        self.assertEqual(d["employers"][0]["entry_open"], 24)
        q = next(q for s, q in fake.calls if s == "lm_curriculum")
        self.assertEqual(q["level"], ["entry"])
        self.assertEqual(q["programme"], ["cse_it"])

    def test_fetch_errors_degrade(self):
        def boom(sub, query):
            raise RuntimeError("db down")
        d = briefs.vc_data(boom, {"portfolio": ["Zepto"], "peers": []})
        self.assertFalse(d["rows"][0]["found"])
        u = briefs.uni_data(boom, {"programme": "cse_it", "countries": ["india"]})
        self.assertFalse(u["ok"])
        self.assertIn("Placement brief", briefs.render_uni({"spec": {"title": "T", "countries": ["india"]}}, u))


class PageTests(unittest.TestCase):
    def test_vc_page_escapes_and_prints(self):
        brief = {"kind": "vc", "spec": {"title": "<Fund>", "portfolio": ["Zepto"], "peers": ["Blinkit"],
                                        "note": "for <b>you</b>"}}
        title, desc, body = briefs.render(brief, FakeIntel(), today=date(2026, 12, 20))
        self.assertIn("&lt;Fund&gt;", body)
        self.assertNotIn("<b>you</b>", body)
        self.assertIn("window.print()", body)
        self.assertIn("20 December 2026", body)
        self.assertIn('class="tag">peer', body)
        self.assertIn("@page", briefs.PAGE_CSS)

    def test_uni_page_sections(self):
        brief = {"kind": "uni", "spec": {"title": "MAHE", "programme": "cse_it", "countries": ["uk"],
                                         "companies": [], "city": ""}}
        _, _, body = briefs.render(brief, FakeIntel(), today=date(2026, 12, 20))
        for needle in ("Rising skills the syllabus does not teach", "terraform", "United Kingdom",
                       "-3.7 pts", "61%", "cobol"):
            self.assertIn(needle, body)


if __name__ == "__main__":
    unittest.main()
