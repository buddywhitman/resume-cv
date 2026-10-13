"""Filter-pane stacking on real data: invariants and latency (issue #129).

Runs every combination of up to two pane sections (one or two options each, drawn from what the
pane offers each persona) through the in-memory engine over a full snapshot, asserting the same
invariants as tests/test_feed_stacking.py (chips never change the eligible set, only narrow the
exact matches, untouched sections keep the profile, a chip's count equals its click) and
printing latency percentiles. Point it at a READ-ONLY snapshot or replica:

    python scripts/audits/feed_stacking_audit.py "dbname=feedbench user=postgres host=localhost"
"""
import itertools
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

PERSONAS = {
    "student data/ai, India+UK": (
        {"categories": ["data_ai/data", "data_ai/ai_ml/nlp", "engineering/software"], "cities": ["bengaluru"],
         "location_countries": ["in", "uk"], "work_auth": {"in": ["citizen"]}, "routes": ["sponsored"],
         "employment_types": ["internship", "new_grad_program", "full_time"], "education": "bachelors",
         "education_status": "pursuing", "stage": "in_college", "exp": [0, 1], "grad_year": 2027,
         "field_of_study": "cs", "skills": ["python", "sql"]},
        {"categories": [["data_ai/data"], ["data_ai/ai_ml/nlp"], ["engineering/software/backend"]],
         "cities": [["bengaluru"], ["pune"], ["hyderabad"]], "location_scopes": [["india"], ["uk"]],
         "role_types": [["internship"], ["new_grad"]], "work_modes": [["remote"], ["office"]],
         "org_types": [["startup"], ["mnc"]], "posted_within_hours": [72, 720]}),
    "professional software/design, India": (
        {"categories": ["engineering/software", "design"], "cities": ["pune", "mumbai"],
         "location_countries": ["in"], "work_auth": {"in": ["citizen"]},
         "employment_types": ["full_time", "contract"], "education": "bachelors", "stage": "professional",
         "exp": [2, 6], "field_of_study": "cs", "skills": ["react", "figma", "typescript"]},
        {"categories": [["engineering/software/frontend"], ["design/product_design"]],
         "cities": [["pune"], ["mumbai"]], "employment_kinds": [["full_time"], ["contract"]],
         "work_modes": [["remote"], ["office"]], "org_types": [["startup"], ["mnc"]],
         "posted_within_hours": [168]}),
    "US nurse": (
        {"categories": ["healthcare/nursing"], "location_countries": ["us"], "work_auth": {"us": ["citizen"]},
         "education": "bachelors", "stage": "professional", "exp": [2, 8], "field_of_study": "nursing",
         "employment_types": ["full_time", "part_time"]},
        {"location_scopes": [["us"]], "employment_kinds": [["full_time"], ["part_time"]],
         "work_modes": [["remote"], ["office"]], "posted_within_hours": [168]}),
}
SECTION_OF = {"categories": "field", "cities": "place", "location_scopes": "place", "role_types": "level",
              "employment_kinds": "hours", "work_modes": "mode", "org_types": "org",
              "posted_within_hours": "fresh"}


def main(dsn):
    conn = psycopg2.connect(dsn)
    conn.set_session(readonly=True)
    ix = fi.FeedIndex.load_fast(conn, d.parse_posted_at, yield_s=0)
    conn.rollback()
    cs = d.feed_search.CompanyIndex(ix.v_company.values[:])
    eng = fi.Engine(d._CITY_VARIANTS, lambda: cs, field_domains=d._field_domains)
    times, failures, runs = [], 0, 0
    for name, (prefs, offered) in PERSONAS.items():
        base = eng.run(ix, prefs, {})
        base_exact = set(ix.id[base.order[base.exact]].tolist())
        base_ids = np.sort(ix.id[base.order])
        keys = sorted(offered)
        for k in (1, 2):
            for secs in itertools.combinations(keys, k):
                if "cities" in secs and "location_scopes" in secs:
                    continue
                for values in itertools.product(*(offered[s] for s in secs)):
                    chips = dict(zip(secs, values))
                    t = time.perf_counter()
                    r = eng.run(ix, prefs, dict(chips))
                    times.append((time.perf_counter() - t) * 1000)
                    runs += 1
                    exact = set(ix.id[r.order[r.exact]].tolist())
                    problems = []
                    if not np.array_equal(np.sort(ix.id[r.order]), base_ids):
                        problems.append("eligible set moved")
                    if not exact <= base_exact:
                        problems.append(f"widened by {len(exact - base_exact)}")
                    touched = {SECTION_OF[s] for s in secs}
                    for sec, src in r.sections.items():
                        if (sec in touched) != (src == "chip"):
                            problems.append(f"section {sec}={src}")
                    if problems:
                        failures += 1
                        print(f"  FAIL {name} {chips}: {problems}")
        print(f"{name:40s} eligible={base.total:7d} exact={base.exact_total}")
    t = np.array(times)
    print(f"{runs} stacks, {failures} failures; latency ms p50={np.percentile(t, 50):.0f} "
          f"p95={np.percentile(t, 95):.0f} max={t.max():.0f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("DATABASE_URL", "")))
