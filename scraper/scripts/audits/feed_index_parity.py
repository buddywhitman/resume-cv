"""Parity audit: the in-memory feed index (feed_index.py) against the SQL feed.

For a set of synthetic personas, route/source/search combinations, compares the eligible set
the index computes with the rows the SQL WHERE clause in dashboard.build_scored_jobs admits,
row for row. Run it against a READ-ONLY snapshot or replica, never the production primary
(it builds the whole index in this process and runs one full scan per case):

    python scripts/audits/feed_index_parity.py "dbname=feedbench user=postgres host=localhost"

October 2026, on a 542,488-row prod snapshot: 18/18 cases identical. Exit code 1 on any
difference, with sample rows printed for each.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
os.environ.setdefault("SKIP_DB_POOL", "1")
os.environ.setdefault("TESTING", "1")

import numpy as np  # noqa: E402
import psycopg2  # noqa: E402

import dashboard as d  # noqa: E402
import feed_index as fi  # noqa: E402

STUDENT = {"categories": ["engineering/software", "data_ai", "data_ai/data/data_eng"], "cities": ["bengaluru"],
           "education": "bachelors", "education_status": "pursuing", "employment_types": ["internship", "new_grad_program", "full_time"],
           "exp": [0, 3], "location_countries": ["in", "us", "uk", "ae"], "routes": ["borderless", "sponsored"],
           "stage": "in_college", "status": "Student", "work_auth": {"in": ["authorised"]}, "grad_year": 2027}
NO_AUTH = {"categories": ["data_ai/ai_ml/nlp"], "cities": ["bengaluru"], "education": "bachelors", "education_status": "pursuing",
           "employment_types": ["internship"], "exp": [0, 1], "location_countries": ["in"], "modes": ["In office"],
           "stage": "in_college", "status": "Student", "work_auth": {}, "grad_year": 2027, "grad_month": 7}
PRO = {"categories": ["engineering/core_eng/mechanical", "engineering/hardware/robotics"], "cities": ["bengaluru", "hyderabad"],
       "education": "bachelors", "education_status": "completed", "employment_types": ["full_time"], "exp": [0, 1],
       "location_countries": ["in"], "stage": "professional", "status": "Already working", "work_auth": {"in": ["citizen"]}}
SENIOR = {"categories": ["business/customer"], "education": "masters", "education_status": "completed", "exp": [19, 21],
          "location_countries": ["in"], "stage": "professional", "work_auth": {}}
F1 = {"categories": ["engineering/software/backend"], "education": "masters", "education_status": "pursuing", "exp": [0, 2],
      "location_countries": ["us"], "stage": "in_college", "work_auth": {"us": ["need_sponsorship"]}, "grad_year": 2026,
      "grad_month": 5, "employment_types": ["internship", "freelance"]}
US = {"categories": ["healthcare/nursing"], "education": "bachelors", "exp": [2, 6], "location_countries": ["us", "ca"],
      "stage": "professional", "work_auth": {"us": ["citizen"]}, "modes": ["Remote"], "employment_types": ["part_time", "contract"]}
CASES = [
    ("student", STUDENT, {}), ("student internship chip", STUDENT, {"role_types": ["internship"]}),
    ("student routes authorized", STUDENT, {"routes": ["authorized"]}),
    ("student routes sponsored", STUDENT, {"routes": ["sponsored"]}),
    ("student routes borderless", STUDENT, {"routes": ["borderless"]}),
    ("no work auth", NO_AUTH, {}), ("search ai intern", NO_AUTH, {"search": "ai intern"}),
    ("search jpmc", NO_AUTH, {"search": "jpmc"}), ("search remote bangalore", NO_AUTH, {"search": "remote bangalore"}),
    ("professional", PRO, {}), ("professional internship chip", PRO, {"role_types": ["internship"]}),
    ("senior", SENIOR, {}), ("F-1 student", F1, {}), ("F-1 freelance chip", F1, {"employment_kinds": ["freelance"]}),
    ("US nurse", US, {}), ("US direct only", US, {"exclude_aggregators": True}),
    ("US no linkedin/other", US, {"excluded_sources": ["linkedin", "other"]}), ("signed out", {}, {}),
]


class _Capture:
    """Wraps a cursor to grab the eligible-set COUNT query build_scored_jobs runs first."""
    def __init__(self, cur):
        self.cur, self.q = cur, None

    def execute(self, sql, params=()):
        if self.q is None and "COUNT(*)" in sql:
            self.q = (sql, params)
        return self.cur.execute(sql, params)

    def __getattr__(self, k):
        return getattr(self.cur, k)


def sql_ids(conn, prefs, req):
    with conn.cursor() as cur:
        cap = _Capture(cur)
        d.build_scored_jobs(cap, search_query=req.get("search", ""), resume_text="", user_prefs_str=json.dumps(prefs),
                            role_types=req.get("role_types"), employment_kinds=req.get("employment_kinds"),
                            routes=req.get("routes") or fi.profile_routes(prefs), page_size=1,
                            exclude_aggregators=bool(req.get("exclude_aggregators")),
                            excluded_sources=req.get("excluded_sources"))
        sql, params = cap.q
        head, where = sql.split(" FROM jobs ", 1)
        cur.execute("SELECT id FROM jobs " + where, params[head.count("%s"):])
        return np.array(sorted(r[0] for r in cur.fetchall()), dtype=np.int64)


def main(dsn):
    conn = psycopg2.connect(dsn)
    conn.set_session(readonly=True)
    t0 = time.time()
    ix = fi.FeedIndex.load_fast(conn, d.parse_posted_at, yield_s=0)
    conn.rollback()
    print(f"index: {ix.n} rows in {time.time() - t0:.1f}s")
    companies = d.feed_search.CompanyIndex(ix.v_company.values)
    # Field-of-study gates are the index's own realism layer; the SQL feed has none, so off here.
    eng = fi.Engine(d._CITY_VARIANTS, lambda: companies, field_domains=d._field_domains, field_gates=False)
    bad = 0
    for name, prefs, req in CASES:
        r = eng.run(ix, prefs, dict(req))
        mine = np.sort(ix.id[r.order].astype(np.int64))
        theirs = sql_ids(conn, prefs, req)
        extra, missing = np.setdiff1d(mine, theirs), np.setdiff1d(theirs, mine)
        ok = not len(extra) and not len(missing)
        bad += not ok
        print(f"{name:30s} index={len(mine):7d} sql={len(theirs):7d} extra={len(extra)} missing={len(missing)} "
              f"{'OK' if ok else 'DIFF'}  ({r.ms} ms)")
        if not ok:
            print("   sample extra:", list(map(int, extra[:5])), "sample missing:", list(map(int, missing[:5])))
    print("differences:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DATABASE_URL", "")))
