"""Backfill classification (domain / seniority / YOE / tech-stack) onto rows already in
Postgres.

Enrichment now runs at ingest (`JobPosting.enrich`), so this is only needed for rows
scraped before that existed, or after the classifiers change. It is deliberately **not**
a second implementation of the tagging rules: it builds a real `JobPosting` and reads the
enriched fields back off it, so a backfilled row is classified byte-identically to a
freshly-scraped one. (The predecessor of this script, `patch_tagging.py`, called the
tagger directly with its own field mapping and its own hardcoded DSN, which is how the
ingest path and the backfill path were free to drift apart in the first place.)

    python retag_jobs.py                 # report what would change
    python retag_jobs.py --apply         # write
    python retag_jobs.py --apply --only-untagged   # cheaper: skip rows already classified
"""
import argparse
import os
import sys
from collections import Counter
from pathlib import Path

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))

# Load scraper/scraper.py by explicit path: imported from the repo root (or from a test
# running as scraper.tests.*), a plain `import scraper` resolves to the scraper/ package
# rather than this sibling module of the same name.
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("_scraper_module", Path(__file__).parent / "scraper.py")
_scraper = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("_scraper_module", _scraper)
_spec.loader.exec_module(_scraper)
JobPosting = _scraper.JobPosting

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

UPDATE_SQL = """
UPDATE jobs SET industry_domain = %s, role_type = %s, yoe_min = %s, grad_year = %s,
                tech_stack = %s, education_req = %s, clearance_req = %s,
                employment_type = %s, certifications = %s, location_scope = %s,
                work_arrangement = %s, visa_supported = %s, relocation_supported = %s,
                category_path = %s, seniority_label = %s, leadership = %s,
                org_type = %s, is_campus = %s, grad_years = %s
WHERE id = %s
"""


def classify(title, location, url):
    """Single source of truth: the same enrichment a freshly-scraped posting gets.

    NB the backfill has only title+location to work with — descriptions are not stored —
    so description-derived signals (tech_stack, visa, work_arrangement) will be weaker on
    backfilled rows than on freshly-scraped ones. They fill in properly as each target is
    re-scraped.
    """
    j = JobPosting(target_id="", company="", title=title or "", url=url or "",
                   location=location or "")
    return (j.industry_domain, j.role_type, j.yoe_min, j.grad_year, j.tech_stack,
            j.education_req, j.clearance_req, j.employment_type,
            # jsonb column, unlike text[] tech_stack — a bare list adapts to text[] and
            # fails the batch. Same trap as DB.insert_many; see ADR 011.
            psycopg2.extras.Json(j.certifications or []), j.location_scope,
            j.work_arrangement, j.visa_supported, j.relocation_supported,
            # taxonomy.py axes. "" -> NULL so the category prefix filter never has to
            # reason about an empty path; grad_years is INTEGER[] and takes a bare list.
            j.category_path or None, j.seniority_label or None, j.leadership or None,
            j.org_type or None, bool(j.is_campus), list(j.grad_years or []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="actually write changes")
    ap.add_argument("--only-untagged", action="store_true",
                    help="only rows that still look like scraper defaults")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    where = "is_active"
    if args.only_untagged:
        # The default-shaped fingerprint: never classified, or classified by the old
        # intern-or-everything-else rule.
        where += (" AND (role_type IN ('new_grad','') OR role_type IS NULL"
                  " OR (industry_domain = 'tech' AND yoe_min = 0"
                  "     AND (tech_stack = '{}' OR tech_stack IS NULL)))")

    conn = psycopg2.connect(args.dsn)
    with conn.cursor() as cur:
        cur.execute(f"SELECT id, title, location, url, industry_domain, role_type FROM jobs WHERE {where};")
        rows = cur.fetchall()
    print(f"scanned {len(rows)} rows")

    updates, dom_moves, role_moves = [], Counter(), Counter()
    for jid, title, location, url, old_dom, old_role in rows:
        vals = classify(title, location, url)
        if (vals[0], vals[1]) != (old_dom, old_role):
            if vals[0] != old_dom:
                dom_moves[f"{old_dom} -> {vals[0]}"] += 1
            if vals[1] != old_role:
                role_moves[f"{old_role} -> {vals[1]}"] += 1
        updates.append(vals + (jid,))

    print(f"\n  domain reclassifications ({sum(dom_moves.values())}):")
    for k, n in dom_moves.most_common(12):
        print(f"    {k:38} {n}")
    print(f"\n  seniority reclassifications ({sum(role_moves.values())}):")
    for k, n in role_moves.most_common(12):
        print(f"    {k:38} {n}")

    if not args.apply:
        print("\n(dry run — pass --apply to write)")
        return

    with conn.cursor() as cur:
        for i in range(0, len(updates), 2000):
            cur.executemany(UPDATE_SQL, updates[i:i + 2000])
            conn.commit()
            print(f"  wrote {min(i + 2000, len(updates))}/{len(updates)}")
    print("done")


if __name__ == "__main__":
    main()
