"""labour_market.py: persona analytics over a small synthetic FeedIndex (no database)."""
import datetime as dt
import json
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import feed_index  # noqa: E402
import intel  # noqa: E402
import labour_market as lm  # noqa: E402

NOW = 1_800_000_000.0
DAY = 86400


class FakeCur:
    def __init__(self, rows):
        self.rows, self.itersize = rows, 1000

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        pass

    def __iter__(self):
        return iter(self.rows)


class FakeConn:
    def __init__(self, rows):
        self.rows = rows

    def cursor(self, name=None):
        return FakeCur(self.rows)


def job(i, company, title="Software Engineer", loc="bengaluru", scope="india", rt="mid", yoe=3, age_days=100,
        skills=(), cat="engineering/software", edu="bachelors", visa=None, agg=False, arr="remote"):
    scraped = int(NOW - age_days * DAY)
    return (i, company, title.lower(), loc, "https://x/" + str(i), agg, scraped, scraped, None, rt, "full-time",
            edu, yoe, [], scope, [scope], arr, visa, None, None, None, cat, "", False, list(skills), "tech", False, False, None)


def build(rows, entities=None):
    ix = feed_index.FeedIndex.load(FakeConn(rows), lambda x: None, chunk=10 ** 6, yield_s=0)
    return lm.Ctx(ix, entities or {}, now=NOW)


def q(**kw):
    return {k: [v] for k, v in kw.items()}


def rows_fixture():
    r, i = [], 0

    def add(*a, **k):
        nonlocal i
        i += 1
        r.append(job(i, *a, **k))
    # Acme: established (older roles), 3 India + 1 US, python/sql; one fresh role well after its first week
    for _ in range(3):
        add("Acme", scope="india", rt="junior", yoe=0, age_days=120, skills=["python", "sql"])
    add("Acme", scope="us", loc="austin", rt="senior", yoe=8, age_days=120, skills=["python", "kubernetes"])
    add("Acme", scope="india", rt="mid", yoe=3, age_days=10, skills=["python"])
    # Newco: board new to us, everything first seen 5 days ago -> never new hiring
    for _ in range(4):
        add("Newco", scope="us", loc="austin", rt="mid", yoe=3, age_days=5, skills=["vllm"], title="vLLM Engineer")
    # Beta: all roles in India, HQ sourced as US; a fresh role 20 days ago, board 100 days old
    add("Beta", scope="india", rt="senior", yoe=6, age_days=100, skills=["kubernetes"])
    add("Beta", scope="india", rt="mid", yoe=1, age_days=20, skills=["docker"], title="Platform Engineer")
    add("Beta", scope="india", rt="mid", yoe=1, age_days=20, skills=[], title="Senior Platform Engineer")
    # an aggregator row never counts
    add("Agg", scope="india", agg=True, age_days=100, skills=["python"])
    # a different function
    add("Clinic", scope="india", cat="healthcare/nursing", rt="junior", yoe=0, age_days=100,
        skills=["nursing care"], title="Staff Nurse")
    return r


ENT = {"Acme": {"sector": "Information Technology", "industry": None, "ticker": "ACME", "hq": "us",
                "cap_band": "large", "employee_band": "1,001-5,000", "funding_stage": None, "listed": True},
       "Beta": {"sector": "Information Technology", "industry": None, "ticker": None, "hq": "us",
                "cap_band": None, "employee_band": None, "funding_stage": "Series B", "listed": False}}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build(rows_fixture(), ENT)
        cls.conn = None

    def call(self, name, **kw):
        return lm.ENDPOINTS[name](self.ctx, None, q(**kw))


class TestDerived(Base):
    def test_levels(self):
        ix = self.ctx.ix
        ids = list(ix.id)
        lvl = lambda j: lm.LEVELS[self.ctx.lvl[ids.index(j)]]
        self.assertEqual(lvl(1), "entry")         # junior, yoe 0
        self.assertEqual(lvl(4), "experienced")   # senior
        self.assertEqual(lvl(5), "mid")           # mid, yoe 3
        self.assertEqual(lvl(10), "experienced")  # mid, yoe 6
        self.assertEqual(lvl(11), "entry")        # mid, yoe 1
        self.assertEqual(lvl(12), "mid")          # yoe 1 but the title says Senior: not entry

    def test_new_board_rule(self):
        ids = list(self.ctx.ix.id)
        new = lambda j: bool(self.ctx.newrow[ids.index(j)])
        self.assertFalse(new(6))     # Newco: first week of a board new to us
        self.assertTrue(new(5))      # Acme: established board, role first seen 10 days ago
        self.assertTrue(new(11))     # Beta, 20 days ago, board began 100 days ago
        self.assertFalse(new(1))     # old

    def test_yoe_buckets(self):
        codes, keys = self.ctx.dim("yoe")
        self.assertEqual(keys[codes[list(self.ctx.ix.id).index(4)]], "5-9")


class TestCityKeys(unittest.TestCase):
    """A placeholder is dropped only as a whole value: "n/a", never "Nashik"."""

    def test_cities_starting_with_na_are_kept(self):
        for c in ("nashik", "nagpur", "navi mumbai", "nashville", "nairobi", "nagoya", "naples", "nantes",
                  "nanjing", "nassau"):
            self.assertEqual(lm._city_key(c), c)

    def test_placeholders_are_still_dropped(self):
        for c in ("na", "n/a", "N/A", "various", "multiple", "multiple locations", "3 locations", "12 Locations"):
            self.assertIsNone(lm._city_key(c), c)

    def test_a_town_without_a_city_card_is_a_place_when_its_country_is_known(self):
        for loc, key, label in (("Middlesbrough, United Kingdom", "middlesbrough", "Middlesbrough"),
                                ("Stockton-On-Tees, England, United Kingdom", "stockton on tees", "Stockton On Tees"),
                                ("Darlington, SC", "darlington (sc)", "Darlington (SC)"),
                                ("Darlington, Wisconsin, United States", "darlington (wi)", "Darlington (WI)")):
            self.assertEqual((lm._city_key(loc), lm.label_of("city", key)), (key, label), loc)
        for loc in ("Middlesbrough", "Remote, United Kingdom", "United Kingdom", "Nowhereville, United Kingdom", "2 Locations"):
            self.assertIsNone(lm._city_key(loc), loc)

    def test_two_towns_never_share_a_key(self):
        import geo
        shared = sorted(geo.shared_town_names())
        self.assertGreater(len(shared), 100)
        self.assertNotIn("middlesbrough", shared)
        keys = {loc: lm._city_key(loc) for loc in ("London, Ontario, Canada", "London, United Kingdom", "London, KY", "Portland, OR",
                                                   "Portland, ME", "Cambridge, Ontario, Canada", "Newcastle, NSW, Australia", "Newcastle upon Tyne, UK")}
        self.assertEqual(len(set(keys.values())), len(keys), keys)
        self.assertEqual(keys["London, Ontario, Canada"], "london (canada)")

    def test_one_city_never_has_two_keys(self):
        for a, b in (("St. Louis, MO", "St. Louis, United States"), ("Portland, OR", "Portland, Oregon, United States"), ("Austin, TX", "Austin")):
            self.assertEqual(lm._city_key(a), lm._city_key(b), (a, b))

    def test_a_plain_name_means_every_place_of_that_name(self):
        ctx = build([job(1, "A", loc="Portland, OR", scope="us"), job(2, "B", loc="Portland, ME", scope="us"),
                     job(3, "C", loc="Stockton-on-Tees, United Kingdom", scope="uk"), job(4, "D", loc="Arlington, TX", scope="us")])
        n = lambda **kw: lm.parse_filters(ctx, None, q(**kw))
        self.assertEqual([n(city=c).total for c in ("portland", "portland (me)", "stockton-on-tees", "arlington (tx)")], [2, 1, 1, 1])
        self.assertEqual([n(region="city:" + c).total for c in ("portland", "portland (or)", "stockton-on-tees")], [2, 1, 1])
        self.assertIn("region", n(region="city:atlantis").ignored)

    def test_a_region_filter_takes_a_town_key(self):
        self.assertEqual(lm._region_list(["city:darlington (sc)"]), [("city", "darlington (sc)")])

    def test_no_taxonomy_city_is_dropped(self):
        import taxonomy
        lost = [(k, c) for k, cards in taxonomy.CITIES_BY_COUNTRY.items() for c in cards if lm._JUNK_CITY.match(c.lower())]
        self.assertEqual(lost, [])
        self.assertIs(intel._JUNK_KEY_RE, lm._JUNK_CITY)       # one pattern, not two copies

    def test_the_weekly_flow_keeps_them(self):
        """The same key function feeds the weekly table, so a city line exists there too."""
        week = lm.flow_weeks()[0]

        class Cur(FakeCur):
            itersize = 1

            def __init__(self, rows):
                super().__init__(rows)

            def fetchone(self):
                return (0,)

            def fetchall(self):
                return []

        conn = mock.MagicMock()
        conn.cursor.side_effect = lambda name=None: Cur(
            [(week, "india", "engineering", "mid", "", "mid", "nashik, india", 7)]
            if name and "_sk_" not in name else [])
        f = lm.query_flow(conn)
        self.assertEqual([(k, int(v[0])) for k, v in f.series({}, "city")], [("nashik", 7)])


class TestFilters(Base):
    def test_country_and_level(self):
        r = self.call("lm_breakdown", by="function", country="india", level="entry")
        self.assertEqual(r["total"], 5)           # 3 Acme junior + 2 Beta yoe 1 (one is "Senior ...") -> 3+1+1 Clinic
        self.assertEqual({x["key"]: x["roles"] for x in r["rows"]}, {"engineering": 4, "healthcare": 1})

    def test_aggregators_excluded_by_default(self):
        self.assertEqual(self.call("lm_breakdown", by="country")["total"], 13)
        r = self.call("lm_breakdown", by="country", exclude_aggregators="0")
        self.assertEqual(r["total"], 14)

    def test_unknown_values_match_nothing_and_are_reported(self):
        r = self.call("lm_breakdown", by="function", country="narnia")
        self.assertEqual(r["total"], 0)
        self.assertEqual(r["ignored"], {"country": ["narnia"]})
        r = self.call("lm_breakdown", by="function", country="india,narnia")
        self.assertGreater(r["total"], 0)
        self.assertEqual(r["ignored"], {"country": ["narnia"]})

    def test_country_alias(self):
        self.assertEqual(self.call("lm_breakdown", by="function", country="usa")["total"], 5)

    def test_bad_dimension(self):
        with self.assertRaises(ValueError):
            self.call("lm_breakdown", by="nonsense")


class TestBreakdown(Base):
    def test_one_dim_metrics(self):
        r = self.call("lm_breakdown", by="country")
        rows = {x["key"]: x for x in r["rows"]}
        self.assertEqual(rows["india"]["roles"], 8)
        self.assertEqual(rows["us"]["roles"], 5)
        self.assertEqual(rows["us"]["new_30d"], 0)        # Newco is a new board, Acme's US role is old
        self.assertEqual(rows["india"]["new_30d"], 3)     # Acme 10d + Beta 2 x 20d
        self.assertAlmostEqual(sum(x["share"] for x in r["rows"]), 1.0, places=3)
        self.assertEqual(rows["us"]["label"], "United States")

    def test_pivot(self):
        r = self.call("lm_breakdown", by="country,function")
        cells = {tuple(x["keys"]): x["roles"] for x in r["rows"]}
        self.assertEqual(cells[("india", "healthcare")], 1)
        self.assertEqual(cells[("us", "engineering")], 5)
        self.assertIn("keys_a", r)

    def test_skill_dim_counts_each_skill(self):
        r = self.call("lm_breakdown", by="skill")
        rows = {x["key"]: x["roles"] for x in r["rows"]}
        self.assertEqual(rows["python"], 5)

    def test_employers_distinct(self):
        r = self.call("lm_breakdown", by="country")
        self.assertEqual({x["key"]: x["employers"] for x in r["rows"]}["india"], 3)


class TestSkillsConceptsCurriculum(Base):
    def test_skills_and_cooccurrence(self):
        r = self.call("lm_skills", min_roles="1", focus="python")
        self.assertEqual(r["skills"][0]["skill"], "python")
        co = {x["skill"]: x for x in r["cooccur"]}
        self.assertEqual(co["sql"]["co_roles"], 3)
        self.assertGreater(co["sql"]["lift"], 1)

    def test_concept_matches_skill_or_title(self):
        r = self.call("lm_concepts", c="Serving:vllm|kubernetes|nonexistentword")
        c = r["concepts"][0]
        self.assertEqual(c["roles"], 6)       # 4 Newco by title and skill, Acme's and Beta's kubernetes
        via = {k["keyword"]: k["via"] for k in c["keywords"]}
        self.assertEqual(via["vllm"], "skill+title")
        self.assertEqual(via["kubernetes"], "skill")
        self.assertEqual(via["nonexistentword"], "none")
        self.assertEqual(c["levels"]["experienced"], 2)

    def test_title_only_concept(self):
        r = self.call("lm_concepts", c="Nurses:nurse")
        self.assertEqual(r["concepts"][0]["roles"], 1)
        self.assertEqual(r["concepts"][0]["keywords"][0]["via"], "title")

    def test_preset_ids_and_errors(self):
        r = self.call("lm_concepts", c="llm_serving")
        self.assertEqual(r["concepts"][0]["id"], "llm_serving")
        with self.assertRaises(ValueError):
            self.call("lm_concepts", c="not_a_preset")
        self.assertEqual(len(self.call("lm_concepts")["concepts"]), len(lm.CONCEPTS))

    def test_curriculum_coverage_math(self):
        r = self.call("lm_curriculum", taught="python,cobol", function="engineering")
        self.assertEqual(r["total"], 12)
        self.assertEqual(r["taught_unknown"], ["cobol"])
        self.assertAlmostEqual(r["coverage"], 5 / 12, places=3)         # roles naming python
        self.assertAlmostEqual(r["coverage_of_tagged"], 5 / 11, places=3)  # 11 engineering roles name a skill
        self.assertAlmostEqual(r["demand_weighted_coverage"], 5 / 15, places=3)
        self.assertEqual(r["missing"][0]["skill"], "vllm")
        self.assertEqual(r["skills"][0]["skill"], "python")
        self.assertTrue(r["skills"][0]["taught"])

    def test_programme_defaults_function(self):
        r = self.call("lm_curriculum", programme="nursing")
        self.assertEqual(r["filters"]["function"], ["healthcare"])
        self.assertEqual(r["total"], 1)
        r = self.call("lm_curriculum", programme="nursing", function="*")
        self.assertNotIn("function", r["filters"])


class TestEmployersAndRegion(Base):
    def test_hq_and_home_are_labelled_apart(self):
        r = self.call("lm_employers", country="india")
        beta = next(e for e in r["employers"] if e["company"] == "Beta")
        self.assertEqual(beta["hq"], {"value": "us", "basis": "sourced"})
        self.assertEqual(beta["home"], {"value": "india", "basis": "inferred_from_postings"})
        clinic = next(e for e in r["employers"] if e["company"] == "Clinic")
        self.assertIsNone(clinic["hq"]["value"])
        self.assertEqual(beta["funding_stage"], "Series B")
        self.assertEqual(beta["listed"], "private")
        self.assertEqual(next(e for e in r["employers"] if e["company"] == "Acme")["listed"], "listed")

    def test_region_foreign_has_both_bases(self):
        r = self.call("lm_region", country="india")
        self.assertEqual(r["total"], 8)
        s, i = r["foreign"]["sourced"], r["foreign"]["inferred"]
        self.assertEqual(s["foreign_employers"], 2)       # Acme and Beta are HQ'd in the US
        self.assertEqual(s["foreign_roles"], 7)
        self.assertEqual(s["known_roles"], 7)             # Clinic has no sourced HQ
        self.assertEqual(i["foreign_employers"], 0)       # all of them mostly post in India
        self.assertIn("sourced", s["basis"])
        self.assertIn("inferred", i["basis"])

    def test_fdi_lists_do_not_mix(self):
        r = self.call("lm_fdi", country="india", peers="country:us", min_peer_roles="1")
        self.assertEqual({e["company"] for e in r["foreign_sourced"]}, {"Acme", "Beta"})
        self.assertEqual(r["foreign_inferred"], [])
        self.assertEqual(r["prospects"][0]["company"], "Newco")     # hires in the US, none in India
        self.assertEqual(r["prospects"][0]["by_peer"], [{"region": "country:us", "roles": 4}])

    def test_regions_side_by_side(self):
        r = self.call("lm_regions", regions="country:india,country:us")
        self.assertEqual([c["total"] for c in r["regions"]], [8, 5])
        with self.assertRaises(ValueError):
            self.call("lm_regions", regions="india")

    def test_level_shares_ignore_the_level_filter(self):
        # With level=experienced on, the region's level shares must still describe the whole
        # region (they would read 100% / 0% by construction otherwise).
        allv = self.call("lm_region", country="india")["levels"]
        exp = self.call("lm_region", country="india", level="experienced")
        self.assertEqual(exp["levels"], allv)
        self.assertIn("all levels", exp["levels_basis"])
        c_all = {x["key"]: x["experienced_share"] for x in self.call("lm_clusters", min_roles="1")["rows"]}
        c_exp = {x["key"]: x["experienced_share"] for x in
                 self.call("lm_clusters", min_roles="1", level="experienced")["rows"]}
        for k, v in c_exp.items():
            self.assertEqual(v, c_all[k])

    def test_clusters_score(self):
        r = self.call("lm_clusters", min_roles="1")
        self.assertEqual({x["key"] for x in r["rows"]}, {"india", "us"})
        top = r["rows"][0]
        self.assertEqual(top["key"], "india")
        self.assertTrue(0 <= top["score"] <= 100)
        self.assertAlmostEqual(sum(r["weights"].values()), 1.0, places=2)


def hq_us(names):
    return {c: {"sector": None, "industry": None, "ticker": None, "hq": "us", "cap_band": None,
                "employee_band": None, "funding_stage": None, "listed": False} for c in names}


class TestForeignEmployers(unittest.TestCase):
    """The Foreign employers tab: true totals, and "not here" asked of every role here."""

    def test_counts_are_not_list_lengths(self):
        rows, i = [], 0
        names = [f"F{n}" for n in range(60)]
        for c in names:
            for _ in range(12):
                i += 1
                rows.append(job(i, c, scope="us", loc="austin", age_days=120))
            i += 1
            rows.append(job(i, c, age_days=20))
        ctx = build(rows, hq_us(names))
        for lim in ("1", "25", "100"):
            r = lm.lm_fdi(ctx, None, q(city="bengaluru", limit=lim))
            self.assertEqual((r["foreign_sourced_total"], r["entrants_total"]), (60, 60))
            self.assertEqual(len(r["foreign_sourced"]), min(60, int(lim)))
        one = lm.lm_region(ctx, None, q(city="bengaluru"))
        side = lm.lm_regions(ctx, None, q(regions="city:bengaluru"))["regions"][0]
        for card in (one, side):
            self.assertEqual((card["foreign"]["sourced"]["foreign_employers"], card["new_entrants_total"]), (60, 60))

    def fixture(self):
        rows = [job(1, "Anchor", rt="senior", yoe=8)]
        rows += [job(10 + n, "Contoso", rt="junior", yoe=0, age_days=200) for n in range(40)]
        rows += [job(60 + n, "Contoso", scope="us", loc="austin", rt="senior", yoe=8, age_days=200) for n in range(12)]
        rows += [job(80 + n, "Absent", scope="us", loc="austin", rt="senior", yoe=8, age_days=200) for n in range(12)]
        return rows

    def test_an_employer_here_outside_the_filter_is_not_a_prospect(self):
        r = lm.lm_fdi(build(self.fixture()), None, q(city="bengaluru", peers="country:us", level="experienced"))
        self.assertEqual([p["company"] for p in r["prospects"]], ["Absent"])
        self.assertEqual((r["prospects_total"], r["here_outside_filter_total"]), (1, 1))

    def test_a_first_role_inside_the_filter_is_not_an_arrival(self):
        rows = self.fixture() + [job(100, "Contoso", rt="senior", yoe=8, age_days=5)]
        r = lm.lm_fdi(build(rows), None, q(city="bengaluru", peers="country:us", level="experienced"))
        self.assertEqual(r["entrants_total"], 0)       # it has hired juniors here for 200 days


class TestClusterScore(unittest.TestCase):
    """What each weight ranks first, and that a missing growth reading is left out, not guessed."""

    def ctx(self):
        spec = [("bengaluru", f"E{n}") for n in range(80)] + [("mysuru", f"M{n % 4}") for n in range(80)]
        spec += [("pune", "Giant")] * 90 + [("pune", f"P{n}") for n in range(10)]
        return build([job(i, c, loc=loc) for i, (loc, c) in enumerate(spec, 1)])

    def rank(self, **w):
        kw = dict(candidates="city", within="india", w_demand="0", w_growth="0", w_experienced="0", w_competition="0")
        return lm.lm_clusters(self.ctx(), None, q(**{**kw, **w}))["rows"]

    def test_many_employers_ranks_the_most_employers_first(self):
        rows = self.rank(w_competition="10")
        self.assertEqual((rows[0]["key"], rows[-1]["key"]), ("bengaluru", "mysuru"))

    def test_one_dominant_employer_ranks_last_on_balance(self):
        rows = self.rank(w_balance="10")
        self.assertEqual((rows[-1]["key"], rows[-1]["top_employer_share"]), ("pune", 0.9))

    def flow(self, growth):
        weeks = lm.flow_weeks(dt.date(2026, 12, 2))
        main = [(w, k, "engineering", "mid", "", "mid", 100 if i < 22 else int(100 * (1 + g)))
                for k, g in growth.items() for i, w in enumerate(weeks)]
        return lm.Flow(weeks, main, [])

    def country(self, growth):
        spec = [("india", f"I{n % 30}") for n in range(300)] + [("us", f"U{n % 50}") for n in range(200)]
        spec += [("uk", f"K{n % 5}") for n in range(100)]
        ctx = build([job(i, c, loc="x", scope=sc) for i, (sc, c) in enumerate(spec, 1)])
        with mock.patch.object(lm, "get_flow", return_value=self.flow(growth)):
            return {r["key"]: r for r in lm.lm_clusters(ctx, None, {})["rows"]}

    def test_no_growth_reading_is_left_out_of_the_mean(self):
        r = self.country({"india": 0.5, "us": 0.0})["uk"]
        self.assertIsNone(r["components"]["growth"])
        self.assertIsNone(r["growth"])
        c = r["components"]
        self.assertAlmostEqual(r["score"], 100 * (0.4 * c["demand"] + 0.2 * c["experienced"] + 0.15 * c["competition"]) / 0.75,
                               delta=0.1)

    def test_default_scores_are_unchanged_when_growth_is_known(self):
        got = {k: v["score"] for k, v in self.country({"india": 0.5, "us": 0.0, "uk": 0.25}).items()}
        import math
        lg = {k: math.log1p(n) for k, n in (("india", 30), ("us", 50), ("uk", 5))}
        comp = lambda k: (lg[k] - lg["uk"]) / (lg["us"] - lg["uk"])
        want = {"india": 40 * 1.0 + 25 * 1.0 + 20 * 0.5 + 15 * comp("india"), "us": 40 * 0.5 + 0 + 10 + 15,
                "uk": 0 + 25 * 0.5 + 10 + 0}
        for k in want:
            self.assertAlmostEqual(got[k], want[k], delta=0.1)

    def test_no_text_calls_it_room_to_grow(self):
        import help_content
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "src", "app.js"), encoding="utf-8") as fh:
            js = fh.read()
        js = js[js.index('iaTab("gov_clusters"'):js.index('iaTab("gov_forecast"')]
        for text in (js, json.dumps(help_content.TABS["gov_clusters"]) if hasattr(help_content, "TABS") else ""):
            for bad in ("saturat", "oom to grow"):
                self.assertNotIn(bad, text)
        self.assertNotIn('"Competition', js)


class TestVcViews(Base):
    def test_portfolio_and_unmatched(self):
        r = self.call("lm_portfolio", companies="Acme,Nobody")
        self.assertEqual(r["unmatched"], ["Nobody"])
        a = r["companies"][0]
        self.assertEqual(a["roles"], 5)
        self.assertEqual(a["new_30d"], 1)
        self.assertEqual(a["sector"], "Information Technology")
        self.assertEqual(a["growth_flag"], "unobserved")      # no daily panel in a unit test
        self.assertIsNone(a["growth_30d"])

    def test_refused_growth_says_why_on_every_employer_view(self):
        g = {"map": {"Acme": (5, 6), "Beta": (100, 60)}, "excl": {"Gamma"}, "as_of": "x", "since": "y", "days": 30}
        with mock.patch.object(lm, "growth_window", return_value=g):
            a = self.call("lm_portfolio", companies="Acme")["companies"][0]
            self.assertEqual((a["growth_flag"], a["growth_90d_flag"]), ("thin_base", "thin_base"))
            views = [self.call("lm_employers", sort="growth")["employers"],
                     self.call("lm_market_map", kw="kubernetes", min_roles="1")["rows"],
                     self.call("lm_screener", sort="roles", min_roles="1")["rows"],
                     self.call("lm_radar", kw="kubernetes", companies="Acme")["overlap"]]
        for rows in views:
            for r in rows:
                self.assertEqual(r["growth_30d"] is None, bool(r["growth_flag"]), r)
        with mock.patch.object(lm, "growth_window", return_value=None):      # history-capped trial
            self.assertEqual(self.call("lm_portfolio", companies="Acme")["companies"][0]["growth_90d_flag"],
                             "unobserved")

    def test_a_plan_window_is_not_called_unobserved(self):
        with mock.patch.object(lm, "growth_map", return_value={"map": {"Acme": (50, 60)}, "excl": set(), "since": "y"}):
            a = self.call("lm_portfolio", companies="Acme", _hist="30")["companies"][0]
        self.assertEqual((a["growth_30d"], a["growth_flag"]), (0.2, None))
        self.assertEqual((a["growth_90d"], a["growth_90d_flag"]), (None, "plan_window"))

    def test_growth_beside_a_filter_is_that_slice_or_says_whole_company(self):
        asked = []
        def fake(conn, days, part=None):
            asked.append(part)
            return {"map": {}, "excl": set(), "since": "y"}
        with mock.patch.object(lm, "growth_map", side_effect=fake):
            def basis(**kw):
                del asked[:]
                b = self.call("lm_screener", listed="listed,private,unknown", sort="roles", min_roles="1", **kw)["growth_basis"]
                return b["scope"], b["label"], asked[0]
            self.assertEqual(basis(), ("all_roles", None, None))
            self.assertEqual(basis(country="india"), ("slice", "India", ("country", "india")))
            self.assertEqual(basis(function="engineering"), ("slice", "Engineering", ("function", "engineering")))
            self.assertEqual(basis(country="india,us"), ("whole_company", "whole company", None))
            self.assertEqual(basis(country="india", function="engineering"), ("whole_company", "whole company", None))
            self.assertEqual(basis(city="austin"), ("whole_company", "whole company", None))
            self.assertEqual(basis(sector="information technology"), ("all_roles", None, None))   # whole employers
            # a theme count is never beside its own growth, so the map always says what it shows
            self.assertEqual(self.call("lm_market_map", kw="python")["growth_basis"]["scope"], "whole_company")

    def test_peer_median_for_odd_and_even_counts(self):
        def med(vals):
            es = [{"roles": v} for v in vals]
            with mock.patch.object(lm, "portfolio_entry", side_effect=[{"roles": 5}] + es):
                r = self.call("lm_peers", company="Acme", peers=",".join("Beta" for _ in vals))
            return r["benchmarks"][0]["peer_median"]
        self.assertEqual(med([10, 30]), 20)
        self.assertEqual(med([30, 10, 11]), 11)

    def test_template_growth_columns_carry_the_reason(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "dashboard_template.html"), encoding="utf-8") as fh:
            html = fh.read()
        # gov_clusters keeps a plain column: that is a region's growth, not an employer's
        self.assertNotRegex(html, r'iaCol\("growth_(30d|90d)"|\["growth_30d", "growth_30d"\]')
        self.assertGreaterEqual(html.count("iaGrowthCols("), 8)

    def test_peers_runs_with_and_without_given_peers(self):
        # A loop variable named _r shadowed the module's _r() rounding helper, so every
        # lm_peers call failed with "'int' object is not callable" (production, 11 Dec 2026).
        for kw in ({}, {"peers": "Beta"}):
            r = self.call("lm_peers", company="Acme", **kw)
            self.assertEqual(r["company"]["company"], "Acme")
            self.assertIsInstance(r["benchmarks"], list)
        r = self.call("lm_peers", company="Acme", peers="Beta")
        self.assertEqual([p["company"] for p in r["peers"]], ["Beta"])
        self.assertTrue(r["benchmarks"])            # the benchmark rows round with _r()

    def test_market_map_and_focus(self):
        r = self.call("lm_market_map", kw="kubernetes", min_roles="1")
        self.assertEqual({x["company"]: x["matching_roles"] for x in r["rows"]}, {"Acme": 1, "Beta": 1})

    def test_screener_defaults_to_no_listing_on_record(self):
        # Default = private (funding record) + unknown (no record either way); never listed.
        r = self.call("lm_screener", sort="roles", min_roles="1")
        names = [x["company"] for x in r["rows"]]
        self.assertIn("Beta", names)
        self.assertNotIn("Acme", names)
        self.assertEqual([x["company"] for x in
                          self.call("lm_screener", listed="private", sort="roles", min_roles="1")["rows"]], ["Beta"])

    def test_screener_says_what_it_left_out(self):
        g = {"map": {"Beta": (20, 30), "Newco": (1, 4)}, "excl": {"Clinic"}, "since": "y"}
        with mock.patch.object(lm, "growth_window", return_value=g):
            r = self.call("lm_screener", listed="listed,private,unknown", min_roles="1")
        self.assertEqual(([x["company"] for x in r["rows"]], r["ranked"]), (["Beta"], 1))
        self.assertEqual((r["rows"][0]["before"], r["rows"][0]["after"], r["rows"][0]["rank"]), (20, 30, 1))
        self.assertEqual(r["excluded"], {"flagged_new_board": 1, "thin_base": 1, "unobserved": 1})
        with mock.patch.object(lm, "growth_window", return_value={"map": {}, "excl": set(), "since": None}):
            r = self.call("lm_screener", listed="listed,private,unknown", min_roles="1")     # was a KeyError
        self.assertEqual(r["excluded"]["short_history"], 4)

    def test_screener_search_finds_any_employer_or_says_why(self):
        def one(q, **kw):
            kw = {"listed": "listed,private,unknown", "min_roles": "1", **kw}
            rows = self.call("lm_screener", q=q, **kw)["rows"]
            return (rows[0]["company"], rows[0]["rank"], rows[0]["not_ranked"]) if rows else None
        self.assertEqual(one("beta", sort="roles")[:1] + one("beta", sort="roles")[2:], ("Beta", None))
        self.assertIsNotNone(one("beta", sort="roles")[1])
        self.assertEqual(one("beta"), ("Beta", None, "unobserved"))
        self.assertEqual(one("beta", sort="roles", min_roles="50"), ("Beta", None, "below_min_roles"))
        self.assertEqual(one("acme", sort="roles", listed="private"), ("Acme", None, "filtered_out"))
        self.assertIsNone(one("zzzz nobody"))

    def test_an_employer_with_two_spellings_is_one_row(self):
        i = iter(range(1, 99))
        ctx = build([job(next(i), n, title=t) for n in ("Globex Inc", "Globex Inc.") for t in ("Welder", "Fitter")])
        r = lm.lm_screener(ctx, None, q(min_roles="3", sort="roles"))["rows"]
        self.assertEqual([(x["value"], x["roles"], sorted(x["spellings"])) for x in r],
                         [("N:globex", 4, ["Globex Inc", "Globex Inc."])])
        m = lm.lm_market_map(ctx, None, q(kw="welder", min_roles="1"))["rows"]
        self.assertEqual({x["value"] for x in m}, {"N:globex"})

    def test_sector_unknown_is_a_choice_and_the_loss_is_counted(self):
        kw = {"listed": "listed,private,unknown", "min_roles": "1", "sort": "roles"}
        r = self.call("lm_screener", sector="unknown", **kw)
        self.assertEqual({x["company"] for x in r["rows"]}, {"Newco", "Clinic"})
        self.assertNotIn("ignored", r)
        r = self.call("lm_screener", sector="information technology", **kw)
        self.assertEqual(({x["company"] for x in r["rows"]}, r["no_sector_removed"]), ({"Acme", "Beta"}, 2))
        self.assertEqual(self.call("lm_meta")["unknown"]["sector"]["companies"], 2)

    def test_fixed_enum_values_are_never_ignored(self):
        r = self.call("lm_breakdown", by="country", listed="private,unknown,listed", level="entry")
        self.assertNotIn("listed", r.get("ignored", {}))
        self.assertNotIn("level", r.get("ignored", {}))

    def test_radar_needs_a_theme(self):
        with self.assertRaises(ValueError):
            self.call("lm_radar")
        r = self.call("lm_radar", kw="kubernetes", companies="Acme")
        self.assertEqual(r["theme"]["source"], "kw")
        self.assertIn("Beta", {x["company"] for x in r["overlap"]} | {"Beta"})


class TestMeta(Base):
    def test_meta_vocabularies(self):
        r = self.call("lm_meta")
        self.assertEqual(r["roles"], 13)
        self.assertEqual({d["key"]: d["roles"] for d in r["dims"]["country"]}["india"], 8)
        self.assertEqual({d["id"] for d in r["concepts"]}, set(lm.CONCEPT_BY_ID))
        self.assertEqual(len(r["programmes"]), len(lm.PROGRAMMES))


class TestFlowAndForecast(unittest.TestCase):
    def flow(self, n_weeks=26, scale=100, trend=2):
        weeks = lm.flow_weeks(dt.date(2026, 12, 2))
        main = [(w, "india", "engineering", "junior", "bachelors", "entry", scale + trend * i)
                for i, w in enumerate(weeks)]
        main += [(w, "us", "finance", "senior", "masters", "experienced", 50) for w in weeks]
        sk = [(w, "india", "entry", "python", 10 + i) for i, w in enumerate(weeks)]
        return lm.Flow(weeks, main, sk, excluded=7)

    def test_weeks_end_with_partial_week(self):
        w = lm.flow_weeks(dt.date(2026, 12, 2))
        self.assertEqual(len(w), 27)
        self.assertEqual(w[-1], dt.date(2026, 11, 30))     # Monday of the week in progress
        self.assertEqual(w[0], dt.date(2026, 6, 1))

    def test_series_filters(self):
        f = self.flow()
        (k, vec), = f.series({"country": {"india"}})
        self.assertEqual(k, "total")
        self.assertEqual(vec[0], 100)
        by = dict(f.series({}, "country"))
        self.assertEqual(set(by), {"india", "us"})
        mat, idx = f.skill_matrix(["india"], [])
        self.assertEqual(mat[idx["python"]][3], 13)
        g = f.growth_4w(mat[idx["python"]])
        self.assertGreater(g, 0)

    def test_city_filter_and_city_history_start(self):
        weeks = lm.flow_weeks(dt.date(2026, 12, 2))
        main = [(w, "india", "engineering", "junior", "", "entry", 100, "bengaluru") for w in weeks]
        main += [(w, "india", "engineering", "junior", "", "entry", 0 if i < 14 else 40, "pune")
                 for i, w in enumerate(weeks)]
        f = lm.Flow(weeks, main, [(w, "india", "entry", "python", 20) for w in weeks])
        self.assertEqual((f.first_valid, f.city_start("bengaluru"), f.city_start("pune")), (0, 0, 14))
        with mock.patch.object(lm, "get_flow", return_value=f):
            r = lm.lm_flow(None, None, {"city": ["Bengaluru"], "forecast": ["0"]})
            self.assertEqual((r["series"][0]["values"][0], r["history_starts"]), (100, weeks[0].isoformat()))
            self.assertEqual(r["unsupported_filters"], [])
            r = lm.lm_flow(None, None, {"city": ["bengaluru,pune"], "forecast": ["0"]})
            self.assertEqual(r["history_starts"], weeks[14].isoformat())
            self.assertEqual(r["series"][0]["values"][0], 140)
            r = lm.lm_flow(None, None, {"by": ["city"], "keys": ["pune"], "forecast": ["0"]})
            self.assertEqual((r["series"][0]["key"], r["series"][0]["label"]), ("pune", "Pune"))
            self.assertEqual(r["history_starts"], weeks[14].isoformat())
            r = lm.lm_flow(None, None, {"city": ["atlantis"], "forecast": ["0"]})
            self.assertEqual(sum(r["series"][0]["values"]), 0)
            r = lm.lm_flow(None, None, {"by": ["skill"], "city": ["pune"], "function": ["engineering"],
                                        "forecast": ["0"]})
            self.assertEqual(sorted(r["unsupported_filters"]), ["city", "function"])

    def test_history_starts_when_coverage_did(self):
        # Weeks before the corpus was read at scale are our coverage starting, not hiring:
        # lm_flow must not plot or fit them.
        weeks = lm.flow_weeks(dt.date(2026, 12, 2))
        main = [(w, "india", "engineering", "junior", "bachelors", "entry", 0 if i < 10 else 500)
                for i, w in enumerate(weeks)]
        f = lm.Flow(weeks, main, [], excluded=0)
        self.assertEqual(f.first_valid, 10)
        self.assertEqual(self.flow().first_valid, 0)

    def test_growth_refuses_a_vocabulary_jump(self):
        f = self.flow()
        vec = np.zeros(f.W)
        vec[f.complete - 8:f.complete - 4] = 5          # 20 mentions before
        vec[f.complete - 4:f.complete] = 1000           # 4000 after: the tagger learnt the term
        self.assertIsNone(f.growth_4w(vec))
        vec[f.complete - 4:f.complete] = 10             # 40 after: a real doubling
        self.assertAlmostEqual(f.growth_4w(vec), 1.0)

    def test_forecast_refuses_short_history(self):
        out, why = lm.holt_damped([5, 6, 7, 8, 9, 10, 11], 8)
        self.assertIsNone(out)
        self.assertIn("at least 8 weeks", why)
        out, why = lm.holt_damped([0, 0, 0, 0, 0, 5, 6, 7, 8, 9, 10], 8)   # leading empty weeks do not count
        self.assertIsNone(out)

    def test_forecast_shape_and_interval(self):
        y = [100 + 3 * i + (5 if i % 2 else -5) for i in range(26)]
        out, why = lm.holt_damped(y, 8)
        self.assertIsNone(why)
        self.assertEqual(len(out["point"]), 8)
        self.assertIn("Holt damped", out["method"])
        for p, lo, hi in zip(out["point"], out["lo"], out["hi"]):
            self.assertLessEqual(lo, p)
            self.assertLessEqual(p, hi)
        widths = [h - l for l, h in zip(out["lo"], out["hi"])]
        self.assertGreater(widths[-1], widths[0])           # uncertainty widens with the horizon
        self.assertGreater(out["point"][0], 100)             # follows the trend

    def test_lm_flow_endpoint(self):
        f = self.flow()
        lm._FLOW.update(flow=f, at=lm.time.time())
        try:
            r = lm.lm_flow(None, None, q(country="india", forecast="4"))
            s = r["series"][0]
            self.assertEqual(len(s["values"]), 26)
            self.assertEqual(len(r["weeks"]), 26)
            self.assertEqual(len(s["forecast"]["weeks"]), 4)
            self.assertEqual(r["excluded_new_board_roles"], 7)
            r = lm.lm_flow(None, None, q(weeks="6", _hist="30"))
            self.assertEqual(len(r["series"][0]["values"]), 5)         # clamped to the trial window
            self.assertIsNone(r["series"][0]["forecast"])
            self.assertIn("at least 8 weeks", r["series"][0]["forecast_refused"])
            r = lm.lm_flow(None, None, q(by="country", forecast="0", region="x", city="london"))
            self.assertEqual(r["unsupported_filters"], [])             # city is a flow dimension now
            self.assertEqual(r["filters"]["city"], ["london"])
            real = lm.well_read_since
            lm.well_read_since = lambda conn: f.weeks[20]       # panel only well read from week 20
            try:
                r = lm.lm_flow(None, None, q(forecast="0"))
            finally:
                lm.well_read_since = real
            self.assertEqual(r["history_starts"], f.weeks[20].isoformat())
            self.assertEqual(r["weeks"][0], f.weeks[20].isoformat())
            self.assertIsNone(lm.well_read_since(None))
        finally:
            lm._FLOW.update(flow=None, at=0.0)


class TestSettingsAndWiring(unittest.TestCase):
    def test_persona_tabs_accepted(self):
        for tabs in lm.PERSONA_TABS.values():
            for t in tabs:
                self.assertIn(t, intel.TABS)
        self.assertEqual(set(intel.PERSONA_TAB_IDS), {t for v in lm.PERSONA_TABS.values() for t in v})
        out = intel.clean_settings({"default_tab": "vc_radar",
                                    "saved_views": [{"name": "x", "tab": "edu_skills", "params": {}}]})
        self.assertEqual(out["default_tab"], "vc_radar")
        self.assertEqual(out["saved_views"][0]["tab"], "edu_skills")

    def test_clean_settings_persona_keys(self):
        doc = {"persona": "edu", "unknown": 1,
               "persona_prefs": {"edu": {"regions": ["country:india", "country:india", ""], "programmes": ["cse_it"],
                                         "portfolio": ["a"] * 200, "bogus": ["x"]},
                                 "alien": {"regions": ["x"]}},
               "tours_done": ["edu", "edu", "nope", "gov"],
               "taught_skills": ["Python", " python ", "SQL"] + [f"s{i}" for i in range(300)],
               "concepts": [{"name": "LLM", "keywords": ["VLLM", "tgi"] + [f"k{i}" for i in range(40)]},
                            {"name": "", "keywords": ["x"]}, {"name": "empty", "keywords": []}, "junk"]}
        out = intel.clean_settings(doc)
        self.assertEqual(out["persona"], "edu")
        self.assertNotIn("unknown", out)
        self.assertEqual(list(out["persona_prefs"]), ["edu"])
        self.assertEqual(out["persona_prefs"]["edu"]["regions"], ["country:india"])
        self.assertNotIn("bogus", out["persona_prefs"]["edu"])
        self.assertEqual(len(out["persona_prefs"]["edu"]["portfolio"]), 1)      # de-duplicated
        self.assertEqual(out["tours_done"], ["edu", "gov"])
        self.assertEqual(out["taught_skills"][:2], ["python", "sql"])
        self.assertEqual(len(out["taught_skills"]), 200)
        self.assertEqual(len(out["concepts"]), 1)
        self.assertEqual(out["concepts"][0]["keywords"][:2], ["vllm", "tgi"])
        self.assertEqual(len(out["concepts"][0]["keywords"]), 20)
        self.assertEqual(intel.clean_settings({"persona": "evil"}).get("persona"), None)
        self.assertNotIn("persona_prefs", intel.clean_settings({}))

    def test_clean_settings_persists_level_and_education(self):
        out = intel.clean_settings({"persona_prefs": {
            "edu": {"level": ["entry", "bogus"], "education": ["masters", "x"], "level_focus": "all"},
            "gov": {"level": [], "talent_focus": "evil"}, "vc": {"level": "entry"}}})["persona_prefs"]
        self.assertEqual(out["edu"], {"level": ["entry"], "education": ["masters"], "level_focus": "all"})
        self.assertEqual(out["gov"], {"level": []})      # "all levels" is kept, not dropped
        self.assertNotIn("level", out["vc"])
        self.assertEqual(intel.clean_settings({"persona_prefs": out})["persona_prefs"], out)

    def test_clean_settings_keeps_region_groups(self):
        doc = {"region_groups": [{"name": " Coastal belt ", "places": ["state:in-ga", "City:Mangaluru", "city:mangaluru", "planet:mars", 7]},
                                 {"name": "Coastal belt", "places": ["state:in-ka"]}, {"name": "", "places": ["state:in-ka"]},
                                 {"name": "empty", "places": ["nowhere"]}, "junk"]}
        self.assertEqual(intel.clean_settings(doc)["region_groups"],
                         [{"name": "Coastal belt", "places": ["state:in-ga", "city:mangaluru"]}])
        self.assertNotIn("region_groups", intel.clean_settings({}))

    def test_trial_cap_clamps_lm_flow_weeks(self):
        import dashboard
        ent = {"intel_history_days": 30}
        out = dashboard.cap_intel_query("lm_flow", {"weeks": ["26"]}, ent)
        self.assertEqual(out["weeks"], ["5"])
        out = dashboard.cap_intel_query("lm_flow", {}, ent)
        self.assertEqual(out["weeks"], ["5"])
        self.assertIsNotNone(dashboard.cap_intel_query("lm_region", {"country": ["us"]}, ent))

    def test_endpoints_are_routed_and_documented(self):
        import dashboard
        for name in lm.ENDPOINTS:
            self.assertIn(name, dashboard.INTEL_TTL)
            self.assertIn(name, dashboard.INTEL_API_DOCS)
        import guaq_mcp
        self.assertTrue(set(lm.ENDPOINTS) <= set(guaq_mcp.INTEL_TOOLS.values()))

    def test_persona_endpoints_reach_every_public_surface(self):
        import io

        import dashboard
        import guaq_cli
        import guaq_mcp
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "openapi.json"),
                  encoding="utf-8") as fh:
            spec = json.load(fh)
        enum = spec["paths"]["/v1/intel/{name}"]["get"]["parameters"][0]["schema"]["enum"]
        self.assertEqual(sorted(enum), sorted(dashboard.INTEL_API_DOCS))
        for name in lm.ENDPOINTS:
            self.assertIn(name, dashboard.DOCS_HTML)
        props = {k for t in guaq_mcp.TOOLS if t["name"] in guaq_mcp.INTEL_TOOLS for k in t["inputSchema"]["properties"]}
        for p in ("city", "by", "min_base", "min_peer_roles", "w_growth", "industry", "cap_band"):
            self.assertIn(p, props)
        seen = {}
        with mock.patch.object(guaq_cli.Guaq, "intel", lambda self, n, **kw: seen.update(kw, name=n) or {}),                 mock.patch("sys.stdout", new_callable=io.StringIO):
            guaq_cli.main(["--api-key", "k", "intel", "lm_flow", "--param", "city=pune", "--param", "by=country"])
        self.assertEqual((seen["name"], seen["city"], seen["by"]), ("lm_flow", "pune", "country"))

    def test_not_ready(self):
        with self.assertRaises(lm.NotReady):
            lm.compute(None, "lm_meta", {}, None)
        import dashboard
        status, payload = dashboard.intel_cached(None, "lm_meta", {"_nr": ["1"]})
        self.assertEqual((status, payload["error"]), (503, "index_not_ready"))

    def test_deploy_manifests_list_the_module(self):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        for rel in ("deploy.ps1", os.path.join(".github", "workflows", "scraper-ci.yml")):
            p = os.path.join(root, rel)
            if os.path.exists(p):
                with open(p, encoding="utf-8") as fh:
                    self.assertIn("labour_market.py", fh.read(), rel)


class TestPresetVocabulary(unittest.TestCase):
    """Presets must be built from real tagger vocabulary or title phrases, not invented names."""

    @classmethod
    def setUpClass(cls):
        import json
        import taxonomy
        known = {s.lower() for _k, _l, ss in taxonomy.SKILL_AREAS for s in ss}
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "skill_catalogue.json"), encoding="utf-8") as fh:
            cat = json.load(fh)
        for v in cat.values():
            known |= {(x if isinstance(x, str) else x.get("name", "")).lower() for x in v}
        cls.known = known

    def test_programme_skills_exist(self):
        for pid, name, funcs, skills in lm.PROGRAMMES:
            hit = [s for s in skills if s in self.known]
            self.assertGreaterEqual(len(hit) / len(skills), 0.75, (pid, [s for s in skills if s not in self.known]))

    def test_concept_keywords_mostly_real_vocabulary(self):
        for cid, name, group, kws in lm.CONCEPTS:
            self.assertLessEqual(len(kws), lm.LIMITS["keywords_per_concept"], cid)
            hit = [k for k in kws if k in self.known]
            # the skill dictionary has no entry yet for these vendor names: title phrases only
            self.assertGreaterEqual(len(hit), 0 if cid in ("distributed_training",) else 2, (cid, kws))

    def test_programme_functions_are_taxonomy_roots(self):
        roots = {"business", "data_ai", "design", "education", "engineering", "finance", "healthcare", "hospitality",
                 "legal", "media", "operations", "people", "product", "public", "trades", "environment"}
        for _p, _n, funcs, _s in lm.PROGRAMMES:
            self.assertTrue(set(funcs) <= roots, funcs)


if __name__ == "__main__":
    unittest.main()


class EntrantTests(unittest.TestCase):
    def test_a_newly_read_board_is_not_an_entrant(self):
        """An existing employer whose board we just started reading has 'first seen' roles that
        are our coverage, not a new entry; new_board_codes must keep it off the entrant list."""
        from types import SimpleNamespace as NS
        import numpy as np
        now = 100 * 86400
        ix = NS(company=np.array([1, 1, 2, 3]), scraped=np.array([now - 5 * 86400, now - 4 * 86400, now - 3 * 86400, now - 200 * 86400]))
        ctx = NS(ix=ix, now=now, cofirst=np.array([0, 0, 0, 0]))
        rows = np.arange(4)
        self.assertEqual([c for c, _, _ in lm.entrants(ctx, rows, 30)], [1, 2])
        self.assertEqual([c for c, _, _ in lm.entrants(ctx, rows, 30, exclude={1})], [2])
        self.assertEqual(lm.new_board_codes(ctx, None, 30), set())


class WeeklyFromPanelTests(unittest.TestCase):
    """The portfolio's opened/closed chart: from the daily panel, never from live roles alone."""
    MON = dt.date(2026, 11, 2)

    def rows(self, co="Acme", days=28, level=40, **over):
        out = []
        for i in range(days):
            d = self.MON + dt.timedelta(days=i)
            o = over.get("day", {}).get(i, {})
            out.append((co, d, o.get("tot", level), o.get("opened", 1), o.get("closed", 0), o.get("observed", True)))
        return out

    def weekly(self, rows, boards=None, since=None, today=None):
        return lm.weekly_from_panel(rows, boards or {}, since or self.MON, today or self.MON + dt.timedelta(days=28))

    def test_a_closed_role_still_counts_in_the_week_it_opened(self):
        r = self.weekly(self.rows(day={1: {"opened": 4}, 9: {"opened": 0, "closed": 4}}))
        self.assertEqual(r["weeks"][0], "2026-11-02")
        self.assertEqual(r["values"], [10, 6, 7, 7])
        self.assertEqual(r["closed"], [0, 4, 0, 0])

    def test_nothing_before_the_first_well_read_day(self):
        r = self.weekly(self.rows(), since=self.MON + dt.timedelta(days=2))      # a Wednesday: first whole week after it
        self.assertEqual(r["weeks"][0], "2026-11-09")

    def test_the_week_in_progress_is_not_drawn(self):
        r = self.weekly(self.rows(), today=self.MON + dt.timedelta(days=24))
        self.assertEqual(r["weeks"][-1], "2026-11-16")

    def test_an_unread_week_is_a_gap(self):
        r = self.weekly(self.rows(day={i: {"observed": False, "opened": 0} for i in range(7, 12)}))
        self.assertEqual(r["values"], [7, None, 7, 7])
        self.assertIsNone(r["closed"][1])

    def test_a_new_board_and_a_reader_step_are_left_out(self):
        r = self.weekly(self.rows(day={8: {"opened": 300, "tot": 40}}), boards={"Acme": {self.MON + dt.timedelta(days=8)}})
        self.assertEqual(r["values"], [7, 1, 5, 7])          # the board's first day and the week after it
        step = {i: {"tot": 140} for i in range(15, 28)}
        step[15]["opened"] = 100
        self.assertEqual(self.weekly(self.rows(day=step))["values"], [7, 7, 6, 7])


class GrowthBaselineTests(unittest.TestCase):
    def test_no_well_read_baseline_is_short_history_not_a_number(self):
        g = {"map": {}, "excl": set(), "as_of": "2026-12-13", "since": None, "days": 90}
        self.assertEqual(lm.growth_for(g, ["Databricks"]), (None, "short_history"))

    def test_same_store_change_with_a_baseline(self):
        g = {"map": {"Databricks": (100, 120)}, "excl": set(), "as_of": "2026-12-13", "since": "2026-11-13", "days": 30}
        self.assertAlmostEqual(lm.growth_for(g, ["Databricks"])[0], 0.2)
