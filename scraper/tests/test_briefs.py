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
            return 200, {"total": 5300, "coverage": 0.61, "half_covered": {"share": 0.61, "n_scored": 4100}, "demand_weighted_coverage": 0.34,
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


def region_card(label="Karnataka", total=1463, grade="good", **kw):
    ok = grade in ("good", "usable")
    return {"as_of": "2026-12-25T04:00:00Z", "region": {"label": label}, "total": total, "read_since": "2026-09-07",
            "base": {"employers": 131, "grade": grade, "shares_ok": ok, "top_employer": {"company": "Alpha <Co>", "share": 0.06},
                     "sector_known_share": 0.8},
            "foreign": {"sourced": {"foreign_share": 0.36, "known_roles": int(total * 0.84)}},
            "top_employers": [{"company": "Alpha <Co>", "roles": 21}],
            "change": {"before": 1229, "after": 1244, "change": 0.0122, "withheld": None, "since": "2026-11-25", "as_of": "2026-12-25",
                       "filters_not_applied": [], "arrived": [{"company": "Newcomer", "roles": 12, "first_seen": "2026-12-09"}], "arrived_total": 1,
                       "quiet": [{"company": "Gone", "roles_before": 34, "last_seen": "2026-12-02"}], "quiet_total": 1}, **kw}


class GovIntel:
    """Region cards by id; counts how often it is asked."""

    def __init__(self, cards):
        self.cards, self.calls = cards, 0

    def __call__(self, sub, q):
        self.calls += 1
        rid = q["region"][0]
        if sub == "lm_region":
            return (200, self.cards[rid]) if rid in self.cards else (404, {})
        if sub == "lm_flow":
            weeks = [f"2026-10-{d:02d}" for d in range(5, 29, 7)] + ["2026-11-02", "2026-11-09", "2026-11-16"]
            return 200, {"weeks": weeks, "history_starts": weeks[0], "series": [{"values": [100, 100, 100, 100, 110, 120, 130]}]}
        if sub == "lm_fdi":
            return 200, {"prospects": [{"company": "Next Door", "peer_roles": 55}], "prospects_total": 54}
        return 404, {}


class GovBriefTests(unittest.TestCase):
    SPEC = {"title": "Cabinet note", "note": "", "region": ["state:in-ka"], "region_name": "", "peers": ["state:in-tn"], "sector": [], "level": []}

    def test_spec(self):
        spec, errs = briefs.normalise("gov", {"title": "T", "region": ["state:Karnataka", "city:hosur"], "peers": "state:in-tn,state:in-mh,state:in-ts,state:in-kl",
                                              "level": ["experienced", "guru"], "sector": "Financials"})
        self.assertEqual(errs, [])
        self.assertEqual((spec["region"], len(spec["peers"]), spec["level"], spec["sector"]),
                         (["state:in-ka", "city:hosur"], briefs.MAX_PEERS, ["experienced"], ["financials"]))
        self.assertTrue(briefs.normalise("gov", {"title": "T", "region": ["mars"]})[1])

    def test_page_has_four_numbers_changes_and_basis(self):
        fetch = GovIntel({"state:in-ka": region_card(), "state:in-tn": region_card("Tamil Nadu", 693)})
        d = briefs.gov_data(fetch, self.SPEC)
        page = briefs.render_gov({"spec": self.SPEC}, d)
        self.assertEqual(page.count('class="tile"'), 4)
        tiles = page[page.index('class="grid"'):page.index("New roles seen each week")]
        self.assertEqual(tiles.lower().count("advertised roles we read"), 4)
        self.assertEqual(tiles.count("25 Dec"), 4)
        for want in ("1,463", "+1.2%", "1,229 to 1,244", "0 to 12 roles", "34 to 0 roles", "Next Door", "54 in all", "Tamil Nadu", "not vacancies"):
            self.assertIn(want, page)
        self.assertNotIn("<Co>", page)
        self.assertIn("size:A4 portrait", briefs.css_for("gov"))
        self.assertIn("size:A4 landscape", briefs.css_for("vc"))

    def test_a_thin_region_says_so_and_has_no_share_or_trend(self):
        fetch = GovIntel({"state:in-ka": region_card(total=35, grade="thin")})
        page = briefs.render_gov({"spec": self.SPEC}, briefs.gov_data(fetch, dict(self.SPEC, peers=[])))
        self.assertIn("Few independent employers", page)
        self.assertNotIn("%", page)
        self.assertNotIn("<svg", page)
        self.assertIn("Alpha &lt;Co&gt;", page)            # names and counts stay

    def test_a_frozen_page_never_asks_again(self):
        import json
        fetch = GovIntel({"state:in-ka": region_card(), "state:in-tn": region_card("Tamil Nadu", 693)})
        snap = json.loads(json.dumps(briefs.gov_data(fetch, self.SPEC)))        # as JSONB gives it back
        fz = {"kind": "gov", "spec": self.SPEC, "snapshot": snap, "frozen_at": "x", "live_slug": "cabinet-note-1"}
        live = {"kind": "gov", "spec": self.SPEC}
        a = briefs.render(fz, fetch)[2]
        n = fetch.calls
        fetch.cards["state:in-ka"] = region_card(total=2000)
        self.assertEqual(briefs.render(fz, fetch)[2], a)
        self.assertEqual(fetch.calls, n)
        self.assertIn("/brief/gov/cabinet-note-1", a)
        self.assertIn("2,000", briefs.render(live, fetch)[2])

    def test_no_figures_yet(self):
        page = briefs.render_gov({"spec": self.SPEC}, briefs.gov_data(lambda s, q: (503, {}), self.SPEC))
        self.assertIn("Reload this page", page)


class OrgBriefAccess(unittest.TestCase):
    """dashboard.org_brief_action: who may make, freeze and revoke."""

    def act(self, body, seat=None, staff=False):
        import dashboard
        from unittest import mock
        with mock.patch.object(briefs, "create", return_value={"slug": "x"}) as c, mock.patch.object(briefs, "org_list", return_value=[]) as li, \
                mock.patch.object(briefs, "freeze", return_value={"slug": "y"}) as f, mock.patch.object(briefs, "revoke", side_effect=LookupError("No such brief")) as r:
            st, out = dashboard.org_brief_action(None, body, staff, seat, "u1")
        return st, out, dict(create=c, list=li, freeze=f, revoke=r)

    def seat(self, **kw):
        return {**{"role": "analyst", "org_key": "org-a", "audience": "government", "workspaces": ["edu", "gov"], "trial_expired": False}, **kw}

    def test_analysts_and_admins_write_for_their_own_organisation(self):
        for role in ("analyst", "org_admin"):
            st, _o, m = self.act({"action": "create", "title": "T"}, self.seat(role=role))
            self.assertEqual((st, m["create"].call_args.kwargs["org_key"]), (200, "org-a"))

    def test_a_viewer_can_only_list(self):
        self.assertEqual(self.act({"action": "list"}, self.seat(role="viewer"))[1]["can_write"], False)
        for a in ("create", "freeze", "revoke"):
            st, _o, m = self.act({"action": a, "slug": "s"}, self.seat(role="viewer"))
            self.assertEqual(st, 403)
            self.assertFalse(m[a].called)

    def test_everyone_else_is_refused(self):
        for s in (None, self.seat(audience="university"), self.seat(audience=None), self.seat(workspaces=["vc"]), self.seat(trial_expired=True), self.seat(role="ghost")):
            self.assertEqual(self.act({"action": "list"}, s)[0], 403)

    def test_another_organisations_brief_does_not_exist(self):
        st, _o, m = self.act({"action": "revoke", "slug": "theirs-12345678"}, self.seat())
        self.assertEqual((st, m["revoke"].call_args.args[2]), (404, "org-a"))

    def test_unknown_action(self):
        self.assertEqual(self.act({"action": "publish"}, staff=True)[0], 400)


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
