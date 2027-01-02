"""live_query.py must give the same answers as the SQL it replaces, on a real Postgres.

Inserts a few hundred varied rows under one target_id, builds a feed index from the database,
and compares every public filter, a spread of /jobs pages and the headline numbers with the
SQL versions. Rows are removed afterwards."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import numpy as np
import psycopg2

import dashboard
import feed_index
import job_hubs
import live_query
import public_api
import public_numbers

DSN = os.getenv("DATABASE_URL")
TARGET = "live-query-parity"
FILTERS = [
    {}, {"q": "engineer"}, {"q": "ACME"}, {"company": "acme,GLOBEX"}, {"domain": "data"}, {"role_type": "junior,mid"},
    {"employment_type": "contract"}, {"location_scope": "india"}, {"work_mode": "remote"}, {"category": "engineering"}, {"shift": "night"}, {"shift": "day,weekend"},
    {"category": "engineering/software,data_ai"}, {"city": "bangalore"}, {"city": "pune,berlin"}, {"tech": "python"}, {"skills": "python,excel"}, {"skills": "python", "tech_stack": "sql"},
    {"visa": "stated"}, {"visa": "likely"}, {"visa": "refused"}, {"yoe_max": "1"}, {"yoe_min": "2"},
    {"posted_after": "2026-12-10"}, {"scraped_after": "2026-12-01"}, {"education": "bachelors"},
    {"location_scope": "india", "role_type": "internship", "work_mode": "remote", "q": "data"},
]
SPECS = [{"kind": "place", "scope": "india"}, {"kind": "place", "scope": "de"}, {"kind": "visa", "scope": "india"},
         {"kind": "entry", "scope": "india"}, {"kind": "cell", "scope": "india", "field": "engineering"},
         {"kind": "topic", "field": "data_ai"}, {"kind": "gfield", "field": "engineering"},
         {"kind": "topic", "field": "set:high-finance"}, {"kind": "topic", "field": "set:new-grad"},
         {"kind": "cell", "scope": "india", "field": "set:big-law"}, {"kind": "company", "company": "Citadel"},
         {"kind": "vfield", "scope": "india", "field": "engineering"}]


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = psycopg2.connect(DSN)
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE target_id = %s", (TARGET,))
            cur.execute("""
                INSERT INTO jobs (fingerprint, target_id, company, title, url, location, location_scope, location_scopes,
                    work_arrangement, role_type, industry_domain, employment_type, category_path, tech_stack, yoe_min,
                    visa_supported, visa_likelihood, education_req, salary_min, inferred_signals, is_aggregator,
                    is_active, posted_at, scraped_at, last_seen_at)
                SELECT 'lqp-' || g, %s,
                    (ARRAY['Acme','Globex','Citadel','Cooley LLP','JPMorgan','acme'])[1 + g %% 6],
                    (ARRAY['Data Engineer','Software Engineer','Associate','Nurse'])[1 + g %% 4] || ' ' || g,
                    'https://example.com/lqp/' || g,
                    (ARRAY['Bengaluru, India','Pune; Berlin','Berlin, Germany','Remote',NULL])[1 + g %% 5],
                    (ARRAY['india','multiple','de','remote',NULL])[1 + g %% 5],
                    CASE g %% 5 WHEN 1 THEN ARRAY['india','de'] WHEN 0 THEN ARRAY['india'] END,
                    (ARRAY['remote','hybrid','onsite',NULL])[1 + g %% 4],
                    (ARRAY['internship','new_grad','junior','mid','senior'])[1 + g %% 5],
                    (ARRAY['tech','data','finance'])[1 + g %% 3], (ARRAY['full_time','contract'])[1 + g %% 2],
                    (ARRAY['engineering/software','engineering','data_ai/research','finance/ib','engineeringx',NULL])[1 + g %% 6],
                    CASE WHEN g %% 3 = 0 THEN ARRAY['python','sql'] END, CASE WHEN g %% 7 > 0 THEN g %% 7 END,
                    (ARRAY[TRUE,FALSE,NULL])[1 + g %% 3], CASE WHEN g %% 4 = 0 THEN 0.7 END,
                    (ARRAY['bachelors','unspecified'])[1 + g %% 2], CASE WHEN g %% 5 = 0 THEN 100000 END,
                    CASE WHEN g %% 8 = 0 THEN ARRAY['work_arrangement'] END, g %% 11 = 0, g %% 13 <> 0,
                    CASE WHEN g %% 2 = 0 THEN '2026-12-' || lpad((1 + g %% 28)::text, 2, '0') END,
                    NOW() - (g || ' hours')::interval, NOW() - (g || ' hours')::interval
                FROM generate_series(1, 400) g""", (TARGET,))
        cls.conn.commit()
        cls.ix = feed_index.FeedIndex.load_fast(cls.conn, dashboard.parse_posted_at)
        cls.conn.rollback()

    @classmethod
    def tearDownClass(cls):
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE target_id = %s", (TARGET,))
        cls.conn.commit()
        cls.conn.close()

    def test_the_public_api_filters(self):
        for f in FILTERS:
            params = {k: [v] for k, v in f.items()}
            with self.subTest(f=f):
                self.assertIsNotNone(live_query.api_mask(self.ix, params, public_api._many, public_api._one,
                                                         public_api._int, public_api._date))
                self.assertEqual(public_api.count_jobs(self.conn, params, ix=self.ix),
                                 public_api.count_jobs(self.conn, params))
                a = public_api.search_jobs(self.conn, {**params, "limit": ["20"]}, ix=self.ix)
                b = public_api.search_jobs(self.conn, {**params, "limit": ["20"]})
                self.assertEqual([r["id"] for r in a["data"]], [r["id"] for r in b["data"]])
                self.assertEqual((a["next_cursor"], a["has_more"]), (b["next_cursor"], b["has_more"]))
                if b["next_cursor"]:
                    more = {**params, "limit": ["20"], "cursor": [str(b["next_cursor"])]}
                    self.assertEqual([r["id"] for r in public_api.search_jobs(self.conn, more, ix=self.ix)["data"]],
                                     [r["id"] for r in public_api.search_jobs(self.conn, more)["data"]])

    def test_the_feeds_one_value_filters(self):
        """?work_mode=remote and the rest give the same number from the index as from SQL (#82)."""
        engine = feed_index.Engine({}, lambda: None, min_rows=1)
        cases = [{}] + [{key: value} for key, value in (
            ("work_mode", "remote"), ("work_mode", "unspecified"), ("role_type", "internship"), ("role_type", "senior"),
            ("location_scope", "india"), ("location_scope", "unspecified"), ("domain", "tech"), ("domain", "data"), ("visa", True))]
        names = {"domain": "domain_filter", "role_type": "role_type_filter", "visa": "visa_required"}
        seen = set()
        with self.conn.cursor() as cur:
            # The index hides what no read has seen for six days; the SQL feed leaves that to the sweep.
            cur.execute("UPDATE jobs SET last_seen_at = NOW() WHERE target_id = %s", (TARGET,))
            fresh = feed_index.FeedIndex.load_fast(self.conn, dashboard.parse_posted_at)
            for asked in cases:
                with self.subTest(asked=asked):
                    strict = {k: v if v is True else [v] for k, v in asked.items()}
                    total = engine.run(fresh, {}, {"strict": strict, "facet_options": {}}).total
                    sql = dashboard.build_scored_jobs(cur, "", "", "", **{names.get(k, k): v for k, v in asked.items()})
                    self.assertEqual(total, sql.match_total)
                    self.assertTrue(total)
                    seen.add(total)
        self.conn.rollback()
        self.assertGreater(len(seen), 4, "the filters do narrow")

    def test_companies(self):
        key = lambda rows: sorted((r["company"], r["open_roles"], r["geographies"]) for r in rows["data"])
        self.assertEqual(key(public_api.companies(self.conn, {}, ix=self.ix)), key(public_api.companies(self.conn, {})))

    def test_filters_it_cannot_answer_go_to_sql(self):
        for f in ({"target_id": [TARGET]}, {"active": ["false"]}, {"grad_year": ["2027"]}, {"q": ["50%"]}):
            self.assertIsNone(live_query.api_mask(self.ix, f, public_api._many, public_api._one, public_api._int,
                                                  public_api._date))

    def test_the_jobs_pages(self):
        with self.conn.cursor() as cur:
            for spec in SPECS:
                with self.subTest(spec=spec):
                    a, b = job_hubs.page_data(cur, spec, self.ix), job_hubs.page_data(cur, spec)
                    self.assertEqual(a["n"], b["n"])
                    if not b["n"]:
                        continue
                    for k in ("companies", "visa_yes", "visa_no", "remote", "hybrid", "entry", "paid", "rows"):
                        self.assertEqual(a[k], b[k], k)
                    self.assertEqual(sorted(n for _c, n in a["top"]), sorted(n for _c, n in b["top"]))
                    self.assertAlmostEqual(a["seen"].timestamp(), b["seen"].timestamp(), delta=1)
                    if spec["kind"] == "company":
                        self.assertEqual((a["opened_7d"], a["closed_7d"]), (b["opened_7d"], b["closed_7d"]))
                        self.assertEqual(sorted(a["places"]), sorted(b["places"]))
                        self.assertEqual(sorted(a["fields"]), sorted(b["fields"]))
                        self.assertTrue(a["places"])

    def test_listed_roles_kept_in_memory_are_the_ones_postgres_gives(self):
        asked = []
        with self.conn.cursor() as cur:
            def fetch(ids):
                asked.append(list(ids))
                return job_hubs.ListedRows.read(cur, ids)
            listed = job_hubs.ListedRows(fetch)
            for spec in SPECS:
                a = job_hubs.page_data(cur, spec, self.ix, listed)
                if a["n"]:
                    self.assertEqual(a["rows"], job_hubs.page_data(cur, spec)["rows"], spec)
            n = len(asked)
            for spec in SPECS:
                job_hubs.page_data(cur, spec, self.ix, listed)
        self.assertEqual(len(asked), n, "the second visit asks for nothing")
        self.assertEqual(len({i for ids in asked for i in ids}), sum(map(len, asked)), "and no role is asked for twice")

    def test_now_shows_the_same_roles(self):
        import instant_feed
        with self.conn.cursor() as cur:
            shown = 0
            for scope, city, field, early in (("india", "Bengaluru", "", True), ("india", "Pune", "software", False), ("de", "Berlin", "", False),
                                              ("india", None, "data", True), (None, None, "", True)):
                a = instant_feed.fetch(cur, scope, city, field, early, self.ix)
                self.assertEqual(a, instant_feed.fetch(cur, scope, city, field, early), (scope, city, field, early))
                shown += sum(len(r) for _h, r in a)
            self.assertGreater(shown, 20)
        self.conn.rollback()

    def test_the_counts_on_the_chips(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT LOWER(COALESCE(employment_type,'full_time')), LOWER(COALESCE(role_type,'')), COUNT(*)"
                        " FROM jobs WHERE is_active GROUP BY 1, 2")
            want = {(a, b): n for a, b, n in cur.fetchall()}
            got = {}
            for a, b, n in live_query.employment_counts(self.ix):
                got[a, b] = got.get((a, b), 0) + n
            self.assertEqual(got, want)
            cur.execute("SELECT COUNT(*) FILTER (WHERE is_aggregator IS NOT TRUE), COUNT(*) FILTER (WHERE is_aggregator) FROM jobs WHERE is_active")
            n = live_query.source_counts(self.ix)
            self.assertEqual((n[0], sum(n[1:])), cur.fetchone())

    def test_employer_names_as_they_are_typed(self):
        with self.conn.cursor() as cur:
            for q in ("ac", "ACM", "o", "citadel", "llp", "zzz"):
                cur.execute("SELECT company FROM jobs WHERE is_active AND company ILIKE %s GROUP BY company", (f"%{q}%",))
                self.assertEqual(sorted(live_query.companies_like(self.ix, q, 10_000)), sorted(r[0] for r in cur.fetchall()), q)

    def test_a_string_is_found_by_checksum_as_by_a_walk(self):
        v = feed_index._Vocab()
        for i in range(300):
            v.code(f"place {i}")
        v.append_only()
        for x in ("place 5", "place 5", "late"):            # append-only: the same string can have two codes
            v.code(x)
        for want in (["place 5", "late", "nowhere", None], [], ["place 299"]):
            self.assertEqual(v.find(want).tolist(), np.flatnonzero(v.mask(want)).tolist())
        v.code("after")
        self.assertEqual(v.find(["after"]).tolist(), [303])

    def test_the_headline_numbers(self):
        with self.conn.cursor() as cur:
            public_numbers._BOARDS.update(n=None, at=0.0)
            a, b = public_numbers.build(cur, self.ix), public_numbers.build(cur)
        for k in ("live_postings", "employers", "boards_live", "countries", "ats_families"):
            self.assertEqual(a[k], b[k], k)

    def test_a_map_page_reads_its_own_rows_and_finds_the_same_ones_as_a_scan(self):
        ix = self.ix
        scopes = [s for s in ix.v_scope.values if s]
        locs = [l for l in ix.v_loc.values if l]
        for scope in scopes:
            for field, kind in ((None, None), ("engineering", None), (None, "visa"), (None, "entry")):
                r = live_query.map_rows(ix, scope, locs, field, kind)
                m = ix.alive & (ix.agg == 0) & live_query._codes(ix.v_loc, locs)[ix.loc]
                m &= live_query._codes(ix.v_scope, (scope,) + live_query._ANYWHERE)[ix.scope]
                if field:
                    m &= ix.cat_table([field])[ix.cat]
                if kind == "visa":
                    m &= ix.visa == 1
                if kind == "entry":
                    m &= live_query._codes(ix.v_rt, ["internship", "new_grad"])[ix.rt]
                self.assertEqual(sorted(r.tolist()), np.flatnonzero(m).tolist(), (scope, field, kind))
        self.assertEqual(len(live_query.map_rows(ix, scopes[0], [], None)), 0)

    def test_places(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT LOWER(COALESCE(location_scope,'unspecified')), COUNT(*) FROM jobs WHERE is_active GROUP BY 1")
            self.assertEqual(dict(live_query.scope_counts(self.ix, 1)), dict(cur.fetchall()))
            per, _ = live_query.city_counts(self.ix, {"india": ["Bengaluru", "Pune"]})
            for city, spellings in (("Bengaluru", ("%bengaluru%", "%bangalore%")), ("Pune", ("%pune%",))):
                cur.execute("""SELECT COUNT(*) FROM jobs WHERE is_active AND location ILIKE ANY(%s)
                               AND (location_scope = 'india' OR 'india' = ANY(location_scopes))""", (list(spellings),))
                self.assertEqual(per["india"].get(city, 0), cur.fetchone()[0], city)


if __name__ == "__main__":
    unittest.main()
