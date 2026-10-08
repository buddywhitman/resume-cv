"""Read-only coverage audit for a set of fields: pool per (field x country) and what a person
in each field and country actually sees. Run inside the worker against production:

    docker exec job-scraper-worker python /app/scripts/coverage/sector_audit.py \
        --leaves healthcare/nursing,hospitality/fnb --countries us,uk,india

Thin pool cells are a sources problem; a thick cell whose persona top 20 is in the wrong
field is a tagging or ranking problem. See .claude/skills/expand-sector-coverage.
"""
import argparse
import collections
import json
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
logging.disable(logging.WARNING)

import psycopg2  # noqa: E402

import dashboard as d  # noqa: E402

CITY = {"us": "new york", "uk": "london", "india": "mumbai", "ca": "toronto", "au": "sydney",
        "de": "berlin", "ae": "dubai", "sg": "singapore"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--leaves", required=True)
    ap.add_argument("--countries", default="us,uk,india")
    args = ap.parse_args()
    leaves, scopes = args.leaves.split(","), args.countries.split(",")
    cur = psycopg2.connect(os.environ["DATABASE_URL"]).cursor()

    cur.execute("""SELECT x.leaf, s.sc, count(j.id) FROM unnest(%s::text[]) x(leaf)
                   CROSS JOIN unnest(%s::text[]) s(sc)
                   LEFT JOIN jobs j ON j.is_active
                    AND (j.category_path = x.leaf OR j.category_path LIKE x.leaf || '/%%')
                    AND (j.location_scope = s.sc OR j.location_scopes && ARRAY[s.sc])
                   GROUP BY 1, 2""", (leaves, scopes))
    pool = {(leaf, sc): n for leaf, sc, n in cur.fetchall()}
    print("pool".ljust(34) + "".join(s.rjust(8) for s in scopes))
    for leaf in leaves:
        print(leaf.ljust(34) + "".join(str(pool[(leaf, s)]).rjust(8) for s in scopes))

    print("\npersona feeds (total / exact / top-20 roots)")
    for sc in scopes:
        for leaf in leaves:
            # work_auth is keyed by country code ("in"), as onboarding saves it; a scope name
            # ("india") reads as no stated authorisation and disables eligibility.
            code = next((k for k, v in d.taxonomy.COUNTRY_TO_SCOPE.items() if v == sc and len(k) == 2), sc)
            prefs = dict(stage="professional", education="bachelors", exp=[1, 4], categories=[leaf],
                         cities=[CITY.get(sc, "")], location_countries=[sc], work_auth={code: ["citizen"]})
            rows = d.build_feed_relaxed(cur, dict(search_query="", resume_text="",
                                                  user_prefs_str=json.dumps(prefs), routes=None))
            cur.execute("SELECT category_path FROM jobs WHERE id = ANY(%s)", ([j["id"] for j in rows[:20]],))
            roots = collections.Counter((p or "(none)").split("/")[0] for (p,) in cur.fetchall())
            print(f"  {sc:6s} {leaf:34s} {rows.match_total:8d} {rows.exact_total:6d} {dict(roots)}")


if __name__ == "__main__":
    main()
