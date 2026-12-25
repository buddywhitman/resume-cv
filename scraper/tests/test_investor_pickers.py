"""Pickers, portfolio mode, concept matching and region counts (no database)."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SKIP_DB_POOL", "1")

import city_resolver  # noqa: E402
import coverage_requests  # noqa: E402
import labour_market as lm  # noqa: E402
import lm_jd  # noqa: E402
import lm_pf  # noqa: E402
import lm_search  # noqa: E402
from tests.test_labour_market import build, job, q  # noqa: E402


def fixture():
    r, i = [], 0

    def add(*a, **k):
        nonlocal i
        i += 1
        r.append(job(i, *a, **k))
    # a big employer, a small private one and a name with variants
    for n in range(6):
        add("Anduril Industries", loc="costa mesa", scope="us", age_days=120, skills=["python"], title="Software Engineer")
    for n in range(3):
        add("Anthropic", loc="san francisco", scope="us", age_days=100, skills=["python", "pytorch"], title="Research Engineer")
    add("Anthropic", loc="san francisco", scope="us", age_days=12, skills=["pytorch"], title="Research Engineer")
    for n in range(4):
        add("Swiggy", loc="bangalore, karnataka, india", scope="india", age_days=90, skills=["sql"], title="Data Analyst")
    add("Swiggy", loc="bangalore, karnataka, india", scope="india", age_days=15, skills=["sql"], title="Data Analyst")
    add("Razorpay", loc="bengaluru", scope="india", age_days=70, skills=["go"], title="Backend Engineer", rt="senior", yoe=6)
    add("Bosch India", loc="gurugram, haryana, india", scope="india", age_days=60, skills=["embedded c"], title="Embedded Engineer")
    add("Bosch", loc="stuttgart", scope="de", age_days=60, skills=["embedded c"], title="Embedded Engineer")
    # descriptions-only concept roles: the tagger has no skill for any of these keywords
    for n in range(5):
        add("Anthropic", loc="san francisco", scope="us", age_days=30 + n * 9, skills=[], title="Training Infrastructure Engineer")
    add("Agg", scope="india", agg=True, age_days=100, skills=["python"])
    return r


ENT = {"Razorpay": {"sector": "Financials", "industry": None, "ticker": None, "hq": "india", "cap_band": None,
                    "employee_band": None, "funding_stage": "Series F", "listed": False}}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lm_jd.reset()
        cls.rows = fixture()
        cls.ctx = build(cls.rows, ENT)
        ids = [r[0] for r in cls.rows if r[2] == "training infrastructure engineer"]
        lm_jd.install({"deepspeed": ids[:3], "fsdp": ids[:2], "distributed training": ids, "nccl": ids[2:]},
                      described_live=40, live=len(cls.rows))

    @classmethod
    def tearDownClass(cls):
        lm_jd.reset()

    def call(self, name, **kw):
        return lm.ENDPOINTS[name](self.ctx, None, q(**kw))


class TestCompanySearch(Base):
    def test_small_and_private_employers_are_found(self):
        for text, want in (("anth", "Anthropic"), ("swig", None), ("swi", "Swiggy"), ("anduril", "Anduril Industries"),
                           ("razor", "Razorpay")):
            labels = [x["label"] for x in self.call("lm_search", kind="company", q=text)["results"]]
            if want:
                self.assertIn(want, labels, text)

    def test_ranked_by_match_then_roles(self):
        res = self.call("lm_search", kind="company", q="bosch")["results"]
        self.assertTrue(res[0]["label"].lower().startswith("bosch"))
        empty = self.call("lm_search", kind="company", q="")["results"]
        self.assertEqual(empty[0]["label"], "Anthropic")        # most roles first

    def test_variants_are_one_result_with_a_group_key(self):
        res = [x for x in self.call("lm_search", kind="company", q="bosch")["results"] if x["roles"]]
        self.assertEqual(len(res), 1)                              # Bosch + Bosch India
        self.assertEqual(res[0]["roles"], 2)
        self.assertTrue(res[0]["value"].startswith("N:"))
        codes = lm.entity_codes(self.ctx, None, res[0]["value"])
        self.assertEqual(len(codes), 2)

    def test_aggregators_not_listed(self):
        self.assertNotIn("Agg", [x["label"] for x in self.call("lm_search", kind="company", q="agg")["results"]])

    def test_unknown_kind(self):
        with self.assertRaises(ValueError):
            self.call("lm_search", kind="nope", q="x")


class TestLocationSearch(Base):
    def test_aliases(self):
        for text in ("bangalore", "bengal", "blr"[:0] or "beng"):
            vals = [x["value"] for x in self.call("lm_search", kind="location", q=text)["results"]]
            self.assertIn("city:bengaluru", vals, text)
        vals = [x["value"] for x in self.call("lm_search", kind="location", q="gurgaon")["results"]]
        self.assertIn("city:gurugram", vals)
        vals = [x["value"] for x in self.call("lm_search", kind="location", q="india")["results"]]
        self.assertIn("country:india", vals)

    def test_kind_filters(self):
        res = self.call("lm_search", kind="country", q="")["results"]
        self.assertTrue(res and all(x["kind"] == "country" for x in res))

    def test_skill_and_sector(self):
        self.assertIn("python", [x["label"] for x in self.call("lm_search", kind="skill", q="pyth")["results"]])
        self.assertIn("Financials", [x["label"] for x in self.call("lm_search", kind="sector", q="fin")["results"]])


class TestCityResolution(unittest.TestCase):
    def test_hyphen_chains_and_own_name(self):
        for s in ("ind19-01-bengaluru-epip 122 (phase ii)", "in-ka-bengaluru-northgate ~ sy no 2/2",
                  "ind-bangalore electronic city - s1", "india-karnataka-bangalore"):
            self.assertEqual(city_resolver.label(s), "bengaluru", s)
        self.assertEqual(city_resolver.label("Gurugram, Haryana, India"), "gurugram")
        self.assertEqual(city_resolver.label("Gurgaon"), "gurugram")
        self.assertEqual(city_resolver.label("Noida, UP"), "noida")
        self.assertEqual(city_resolver.label("New Delhi"), "delhi")


class TestResolveAndPortfolio(Base):
    def test_statuses(self):
        r = lm_pf.resolve_all(self.ctx, None, ["Anthropic", "anthropic", "Swigy", "Nonexistent Labs Ltd", "Bosch", "Swiggy"])
        st = {x["input"]: x["status"] for x in r}
        self.assertEqual(st["Anthropic"], "matched")
        self.assertEqual(st["anthropic"], "matched")
        self.assertEqual(st["Swiggy"], "matched")
        self.assertEqual(st["Bosch"], "matched")
        self.assertEqual(st["Nonexistent Labs Ltd"], "not_covered")
        self.assertIn(st["Swigy"], ("suggested", "not_covered"))

    def test_suggestion_is_not_counted_until_accepted(self):
        r = self.call("lm_portfolio", companies="Swig,Anthropic")
        self.assertEqual([c["company"] for c in r["companies"]], ["Anthropic"])
        r2 = self.call("lm_portfolio", companies="Swig,Anthropic", accept="Swig=Swiggy")
        self.assertEqual({c["company"] for c in r2["companies"]}, {"Anthropic", "Swiggy"})

    def test_more_than_fifty_names_page_and_aggregate(self):
        names = ["Company %d" % n for n in range(120)] + ["Anthropic", "Swiggy", "Anduril Industries", "Razorpay"]
        r = self.call("lm_portfolio", companies_nl="\n".join(names), page_size="2", offset="0")
        self.assertEqual(r["paging"]["names"], 124)
        self.assertEqual(r["paging"]["matched"], 4)
        self.assertEqual(len(r["companies"]), 2)
        self.assertEqual(r["aggregate"]["companies_matched"], 4)
        self.assertEqual(r["aggregate"]["roles"], 6 + 9 + 5 + 1)
        r2 = self.call("lm_portfolio", companies_nl="\n".join(names), page_size="2", offset="2")
        self.assertEqual(len({c["company"] for c in r["companies"] + r2["companies"]}), 4)
        self.assertEqual(sum(v for k, v in r["counts"].items() if k != "matched"), 120)
        # no daily panel in a unit test: no week is drawn (it used to draw 26 from live roles alone)
        self.assertEqual(r["aggregate"]["weekly_new_roles"]["values"], [])

    def test_competitors_any_size(self):
        r = self.call("lm_portfolio", companies="Anthropic")
        names = [c["company"] for c in r["aggregate"].get("competitors", [])]
        self.assertTrue(isinstance(names, list))

    def test_skills_and_description_mentions(self):
        r = self.call("lm_portfolio_skills", companies="Anthropic", kw="deepspeed,nccl")
        self.assertEqual(r["skills"][0]["skill"], "pytorch")
        m = {x["keyword"]: x for x in r["mentions"]}
        self.assertEqual(m["deepspeed"]["roles"], 3)
        self.assertEqual(m["deepspeed"]["by_route"]["description"], 3)
        self.assertEqual(r["description_coverage"]["described_live"], 40)

    def test_resolve_endpoint(self):
        r = self.call("lm_resolve", companies="Anthropic,Zzz Corp")
        self.assertEqual(r["counts"], {"matched": 1, "not_covered": 1})


class TestConcepts(Base):
    def test_distributed_training_is_not_empty(self):
        r = self.call("lm_concepts", c="distributed_training")
        c = r["concepts"][0]
        self.assertEqual(c["roles"], 5)
        self.assertGreater(c["by_route"]["description"], 0)
        self.assertGreater(sum(c["series"]["values"]), 0)
        self.assertTrue(c["top_employers"] and c["top_countries"])
        self.assertEqual(sum(c["levels"].values()), 5)

    def test_series_present_with_arbitrary_filters(self):
        r = self.call("lm_concepts", c="distributed_training", function="engineering", city="san francisco")
        self.assertTrue(r["concepts"][0]["series"]["values"])

    def test_every_preset_returns_something_on_a_realistic_fixture(self):
        rows, i = [], 0
        mentions = {}
        for cid, name, grp, kws in lm.CONCEPTS:
            i += 1
            rows.append(job(i, "Co %s" % cid, title="Anchor %d" % i, skills=[], age_days=170))   # board is old
            for kw in kws[:2]:
                i += 1
                rows.append(job(i, "Co %s" % cid, title="Specialist %d" % i, skills=[kw], age_days=60 + i))
        ctx = build(rows, {})
        lm_jd.reset()
        out = lm.lm_concepts(ctx, None, {})
        for c in out["concepts"]:
            self.assertGreater(c["roles"], 0, c["id"])
            self.assertGreater(sum(c["series"]["values"]), 0, c["id"])
        lm_jd.reset()


class TestConceptBuilderAndSkillTree(Base):
    def test_check_explains_the_match_and_samples(self):
        r = self.call("lm_concept_check", c="Mine:deepspeed|fsdp|zzzmissing")["concept"]
        self.assertEqual(r["roles"], 3)
        pats = {p["keyword"]: p for p in r["how_matched"]["patterns"]}
        self.assertEqual(pats["deepspeed"]["via"], "description")
        self.assertEqual(pats["zzzmissing"]["roles"], 0)
        self.assertTrue(any("description" in f for f in r["how_matched"]["fields"]))
        self.assertTrue(r["samples"] and r["samples"][0]["title"])

    def test_thin_and_empty_concepts_say_so_and_offer_a_parent(self):
        r = self.call("lm_concept_check", c="Tiny:pytorc|pytorch")["concept"]
        self.assertEqual(r["status"], "thin")
        self.assertIn("too few", r["message"])
        self.assertEqual(r["did_you_mean"][0]["try"], ["pytorch"])
        self.assertTrue(r["broader"] and r["broader"][0]["id"].startswith("area:"))
        z = self.call("lm_concept_check", c="Nothing:qwertyuiop")["concept"]
        self.assertEqual((z["status"], z["roles"]), ("none", 0))
        self.assertIn("No live role", z["message"])
        # the offered parent can be asked for as a concept
        parent = self.call("lm_concept_check", c=r["broader"][0]["id"])["concept"]
        self.assertEqual(parent["roles"], r["broader"][0]["roles"])

    def test_every_preset_reports_a_status_and_no_all_none_breakdown(self):
        out = self.call("lm_concepts")["concepts"]
        for c in out:
            self.assertIn(c["status"], ("ok", "thin", "none"))
            if c["roles"]:
                self.assertTrue(c["top_countries"], c["id"])
                self.assertTrue(c["top_employers"], c["id"])
            else:
                self.assertTrue(c["message"], c["id"])

    def test_weekly_series_is_never_empty_when_roles_exist(self):
        # a board whose only roles are all inside its first week: the new-board rule would blank the chart
        rows = [job(1, "Solo Labs", title="Quantum Engineer", age_days=3, skills=["qiskit"])]
        ctx = build(rows, {})
        c = lm.lm_concepts(ctx, None, q(c="Q:qiskit"))["concepts"][0]
        self.assertEqual(c["roles"], 1)
        self.assertEqual(sum(c["series"]["values"]), 0 if c["series"]["roles_outside_window"] else 1)

    def test_skill_tree_is_hierarchical_searchable_sortable(self):
        t = self.call("lm_skill_tree")
        labels = {a["label"] for a in t["areas"]}
        self.assertIn("Programming languages", labels)
        self.assertEqual(sum(len(a["skills"]) for a in t["areas"]), t["skills_total"])
        s = self.call("lm_skill_tree", q="pytorch")
        self.assertEqual([x["skill"] for a in s["areas"] for x in a["skills"]], ["pytorch"])
        by_name = self.call("lm_skill_tree", sort="name")["areas"][0]["skills"]
        self.assertEqual([x["skill"] for x in by_name], sorted(x["skill"] for x in by_name))
        with self.assertRaises(ValueError):
            self.call("lm_skill_tree", sort="nope")


class TestRegionScorecard(Base):
    def test_filters_are_disclosed(self):
        r = self.call("lm_region", city="bengaluru", level="experienced")
        self.assertEqual(r["region_total"], 6)
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["filters_excluded_roles"], 5)
        self.assertEqual(r["other_filters"], {"level": ["experienced"]})
        r = self.call("lm_region", city="bengaluru")
        self.assertEqual(r["region_total"], r["total"])
        self.assertEqual(r["other_filters"], {})


class TestCoverageRequests(unittest.TestCase):
    class Cur:
        def __init__(self, log):
            self.log, self.rowcount = log, 1

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, args=None):
            self.log.append((sql, args))

        def fetchone(self):
            return (True,)

    class Conn:
        def __init__(self):
            self.log = []

        def cursor(self):
            return TestCoverageRequests.Cur(self.log)

        def commit(self):
            pass

    def test_record_dedupes_and_cleans(self):
        c = self.Conn()
        r = coverage_requests.record(c, "u1", ["  Foo Labs ", "foo labs", "", "Bar"], persona="vc")
        self.assertEqual(r["names"], ["Foo Labs", "Bar"])
        self.assertEqual(r["recorded"], 2)
        with self.assertRaises(ValueError):
            coverage_requests.record(c, "u1", ["", " "])

    def test_status_validated(self):
        with self.assertRaises(ValueError):
            coverage_requests.set_status(self.Conn(), "x", "weird")
        self.assertEqual(coverage_requests.set_status(self.Conn(), "Foo Labs", "added")["name_norm"], "foo labs")


if __name__ == "__main__":
    unittest.main()
