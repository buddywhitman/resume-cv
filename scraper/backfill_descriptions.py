"""Fetch job descriptions for rows already in Postgres and re-tag them.

`scraper.py` now fetches a description for every *new* posting whose source doesn't
provide one, so the index heals itself going forward. This handles the rows that were
already stored before that existed - 186k of them, tagged from their titles alone, which
is why sponsorship, clearance, degree and real years-of-experience were empty across most
of the catalogue.

Why a separate script rather than part of the scrape: this is one HTTP request per row and
a one-off. Putting it in the eight-hourly run would spend six figures of requests
re-learning what it already knows, and `backfill_descriptions()` in the scraper
deliberately skips anything already in the database for exactly that reason.

Resumable and bounded. It walks oldest-untagged-first and stops at --limit, so it can be
run repeatedly in modest chunks rather than as one enormous pass:

    python backfill_descriptions.py --limit 200            # dry run, report only
    python backfill_descriptions.py --limit 2000 --apply
    python backfill_descriptions.py --apply --method workday_api

Descriptions themselves are never stored - only the signals derived from them. The `jobs`
table has no description column and does not need one; re-deriving is cheap once the text
has been read.
"""
from crawl_policy import BOT_UA
import argparse
import asyncio
import json
import os
import re
from pathlib import Path

import httpx
import psycopg2
import psycopg2.extras

import description_store
from dotenv import load_dotenv

import scraper as S
import taxonomy

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"
UA = (BOT_UA)

# A row this script can improve is simply one whose posting we have never opened.
#
# This used to ALSO require visa_supported IS NULL, education_req = 'unspecified' and an
# empty tech_stack - "a row that has them was already enriched and is skipped". That
# reasoning was true when it was written and `inference.py` silently invalidated it: the
# inference engine fills education_req probabilistically AT INGEST, so 52,497 rows read
# "bachelors" having never had a single byte of their description fetched. Combined with
# the other two, the intersection went to **exactly zero** - measured on production,
# 97,243 rows were awaiting a description and this query returned 0 of them, every run,
# reporting "postings not yet opened: 0" as though the work were done.
#
# It is the same rule this codebase states elsewhere and broke here: *a deduction can
# never pass for a fact*. An inferred education requirement is precisely the evidence that
# we should go and read the posting, not evidence that we already have.
#
# `description_fetched_at IS NULL` is both the honest test ("we have never opened this
# posting") and the resumability marker - it is stamped whether or not the fetch found
# anything, so a row whose description states none of these signals is tried once and
# never re-queued. That makes the extra conditions redundant as well as wrong.
UNTAGGED_SQL = """
    SELECT id, target_id, title, url, location
    FROM jobs
    WHERE is_active = TRUE
      AND url IS NOT NULL AND url <> ''
      AND description_fetched_at IS NULL
      --SCOPE--
      --METHOD--
    ORDER BY scraped_at DESC
    LIMIT %s
"""

UPDATE_SQL = """
    UPDATE jobs SET
        role_type = %s, industry_domain = %s, yoe_min = %s, grad_year = %s,
        tech_stack = %s, education_req = %s, clearance_req = %s,
        citizenship_req = %s, shifts = %s,
        employment_type = %s, certifications = %s, location_scope = %s,
        work_arrangement = %s, visa_supported = %s, relocation_supported = %s,
        category_path = %s, seniority_label = %s, leadership = %s,
        org_type = %s, is_campus = %s, grad_years = %s,
        visa_likelihood = %s, visa_basis = %s, inferred_signals = %s,
        salary_min = %s, salary_max = %s,
        salary_currency = %s, salary_period = %s,
        description_fetched_at = NOW()
    WHERE id = %s
"""


async def process(rows, targets_by_id, concurrency, apply, conn):
    gate = asyncio.Semaphore(concurrency)
    stats = {"fetched": 0, "no_text": 0, "updated": 0, "gained_visa": 0,
             "gained_edu": 0, "gained_stack": 0, "gained_yoe": 0}
    pending = []
    desc_rows = []

    async with httpx.AsyncClient(follow_redirects=True, timeout=30,
                                 headers={"User-Agent": UA}) as client:

        async def one(row):
            job_id, target_id, title, url, location = row
            target = targets_by_id.get(target_id) or {"id": target_id}
            async with gate:
                text = await S.fetch_description(client, _Stub(url), target)
            if not text or len(text) < 200:
                stats["no_text"] += 1
                return
            stats["fetched"] += 1
            posting = S.JobPosting(target_id=target_id, company="", title=title or "",
                                   url=url, location=location or "", description=text)
            if posting.visa_supported is not None:
                stats["gained_visa"] += 1
            if posting.education_req and posting.education_req != "unspecified":
                stats["gained_edu"] += 1
            if posting.tech_stack:
                stats["gained_stack"] += 1
            if (posting.yoe_min or 0) > 0:
                stats["gained_yoe"] += 1
            # sha1(url) is the row's fingerprint for every row since ADR 020.
            posting.compute_fingerprint()
            desc_rows.append((posting.fingerprint, text, "backfill", posting.evidence_trace or None))
            # Collected, not written here. A psycopg2 connection is not safe to use from
            # several coroutines at once, and gather(return_exceptions=True) swallowed the
            # resulting errors silently - the first run of this reported "updated: 0"
            # while claiming 1,540 successful fetches.
            pending.append((
                posting.role_type, posting.industry_domain, posting.yoe_min,
                # tech_stack is text[] and certifications is jsonb (see db_schema.py).
                # A bare list adapts to a Postgres array; Json() produces a string that
                # text[] rejects as a malformed array literal. retag_jobs.py documents
                # the same distinction.
                posting.grad_year, list(posting.tech_stack or []),
                posting.education_req, posting.clearance_req, posting.citizenship_req, posting.shifts,
                posting.employment_type,
                psycopg2.extras.Json(posting.certifications or []),
                posting.location_scope, posting.work_arrangement,
                posting.visa_supported, posting.relocation_supported,
                # taxonomy.py axes. A fetched description is exactly what these need:
                # category_path and leadership both fall back to it when the title is
                # silent, which is the whole reason this backfill exists.
                posting.category_path or None, posting.seniority_label or None,
                posting.leadership or None, posting.org_type or None,
                bool(posting.is_campus), list(posting.grad_years or []),
                # Always written here, unlike in retag_jobs: this pass HAS the description,
                # so its estimate sees relocation and visa-support language a title-only
                # pass cannot, and is strictly better than whatever is stored.
                posting.visa_likelihood, posting.visa_basis or None,
                list(posting.inferred_signals or []),
                # Employer-stated pay, from the description this pass just fetched
                # - the only place it can come from.
                posting.salary_min, posting.salary_max,
                posting.salary_currency or None, posting.salary_period or None,
                job_id))

        results = await asyncio.gather(*(one(r) for r in rows), return_exceptions=True)
        errs = [r for r in results if isinstance(r, Exception)]
        if errs:
            print(f"  ({len(errs)} fetch errors, first: {type(errs[0]).__name__}: {errs[0]})")

    if apply and pending:
        with conn.cursor() as cur:
            for params in pending:
                try:
                    cur.execute(UPDATE_SQL, params)
                    stats["updated"] += 1
                except Exception as e:
                    conn.rollback()
                    print(f"  update failed for job {params[-1]}: {e}")
            try:
                stats["stored"] = description_store.store(cur, desc_rows)
            except Exception as e:
                conn.rollback()
                print(f"  description store failed: {e}")
        conn.commit()
    return stats


class _Stub:
    """fetch_description only reads `.url`."""
    def __init__(self, url):
        self.url = url


# Sources that STATE the engagement in a field of their own (NHS "Contract type", the schools
# feed's employmentType); their stored value is a fact and is never re-derived from prose.
STRUCTURED_ENGAGEMENT_METHODS = {"nhs_jobs_api", "teaching_vacancies_api", "usajobs_api"}
ENGAGEMENT_CLAIMS = ("contract", "part_time", "permanent", "freelance")
_ENGAGEMENT_TITLE = re.compile(
    r"contract|contractor|fixed[\s-]?term|temporary|\btemp\b|secondment|freelanc|1099|"
    r"part[\s-]?time|teilzeit|permanent|casual|seasonal|locum|bank\b", re.I)

EDUCATION_CLAIMS = ("masters", "phd", "jd", "md")

ENGAGEMENT_SQL = """
    SELECT id, target_id, title, url, location, role_type, employment_type, education_req
    FROM jobs
    WHERE is_active = TRUE AND url IS NOT NULL AND url <> ''
      AND (employment_type = ANY(%s) OR education_req = ANY(%s)) AND id > %s
    ORDER BY id
    LIMIT %s
"""


async def engagement_pass(conn, by_id, limit, concurrency, apply, after_id):
    """Re-read rows whose stored engagement or advanced-degree claim the old description rules
    could make from boilerplate (#183), and write only the fields that changed.

    engagement: contract / part_time / permanent / freelance that the TITLE does not back.
    Before the strict rules in taxonomy.classify_employment_type, a federal-contractor footer or
    a filter widget ("Type of contract: All") was enough: 77,887 of 83,476 live contract rows
    had no such word in the title.
    education: masters / phd / jd / md. Before the word-sense and preference rules in
    hierarchical_tagger, "mastery", "master of your craft" and "Master's preferred" were each
    a requirement (8 of 10 sampled stored masters rows were wrong).

    Only employment_type and education_req are written, and description_fetched_at is not
    touched, so this never claims the full re-derivation that column means. Returns
    (stats, last_id) so a runner can resume."""
    with conn.cursor() as cur:
        cur.execute(ENGAGEMENT_SQL, (list(ENGAGEMENT_CLAIMS), list(EDUCATION_CLAIMS), after_id, limit))
        rows = cur.fetchall()
    if not rows:
        return {"scanned": 0}, after_id
    stats = {"scanned": len(rows), "skipped": 0, "no_text": 0, "same": 0, "changed": 0, "moves": {}}
    todo, pending = [], []
    for r in rows:
        method = (by_id.get(r[1]) or {}).get("scrape_method")
        emp_claim = r[6] in ENGAGEMENT_CLAIMS and method not in STRUCTURED_ENGAGEMENT_METHODS \
            and not _ENGAGEMENT_TITLE.search(r[2] or "")
        edu_claim = r[7] in EDUCATION_CLAIMS
        if emp_claim or edu_claim:
            todo.append((r, emp_claim, edu_claim))
        else:
            stats["skipped"] += 1
    gate = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(follow_redirects=True, timeout=30,
                                 headers={"User-Agent": UA}) as client:
        async def one(item):
            (jid, target_id, title, url, location, role_type, old_emp, old_edu), emp_claim, edu_claim = item
            async with gate:
                text = await S.fetch_description(client, _Stub(url), by_id.get(target_id) or {"id": target_id})
            # Longer floor than the full backfill: a JS shell ("Loading...") says nothing, and
            # an empty page must not read as "states nothing" and erase a stored claim.
            if not text or len(text) < 500:
                stats["no_text"] += 1
                return
            posting = S.JobPosting(target_id=target_id, company="", title=title or "",
                                   url=url, location=location or "", description=text)
            new_emp = posting.employment_type if emp_claim else old_emp
            new_edu = posting.education_req if edu_claim else old_edu
            if new_emp == old_emp and new_edu == old_edu:
                stats["same"] += 1
                return
            stats["changed"] += 1
            for label, o, n in (("emp", old_emp, new_emp), ("edu", old_edu, new_edu)):
                if o != n:
                    key = f"{label}: {o} -> {n}"
                    stats["moves"][key] = stats["moves"].get(key, 0) + 1
            pending.append((new_emp, new_edu, jid))
        await asyncio.gather(*(one(i) for i in todo), return_exceptions=True)
    if apply and pending:
        with conn.cursor() as cur:
            psycopg2.extras.execute_batch(
                cur, "UPDATE jobs SET employment_type = %s, education_req = %s WHERE id = %s",
                pending, page_size=500)
        conn.commit()
    return stats, rows[-1][0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the re-derived tags")
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--method", default="", help="only rows from targets using this scrape_method")
    ap.add_argument("--scope", default="",
                    help="only rows in this location_scope (e.g. india, us). Lets the "
                         "audience that needs the signals most be backfilled first "
                         "instead of waiting for a whole-index pass to reach them.")
    ap.add_argument("--split-levels", action="store_true",
                    help="re-open rows whose level and years disagree (internship/new_grad "
                         "with yoe_min > 0, a pair the tagger never produces), even if "
                         "their description was fetched before")
    ap.add_argument("--software-misfiles", action="store_true",
                    help="re-open rows filed under software/mobile or software on a bare "
                         "'mobile' or 'coding' (taxonomy no longer reads those as software) "
                         "whose title names no development work")
    ap.add_argument("--engagement", action="store_true",
                    help="re-read contract/part_time/permanent/freelance rows the title does not "
                         "back, and masters/phd rows, writing only employment_type and education_req "
                         "(see engagement_pass)")
    ap.add_argument("--geospatial", action="store_true",
                    help="re-open generically filed rows (taxonomy.GEO_OVERRIDABLE) at employers "
                         "where 5%%+ of live roles are geospatial: an 'Analyst' whose description names "
                         "ArcGIS, QGIS and LiDAR is a geospatial job, and gains those skills")
    ap.add_argument("--after-id", type=int, default=0,
                    help="with --engagement: resume after this row id (the last id is printed)")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in targets}

    if args.engagement:
        conn = psycopg2.connect(args.dsn, connect_timeout=15)
        stats, last_id = asyncio.run(engagement_pass(conn, by_id, args.limit, args.concurrency,
                                                     args.apply, args.after_id))
        conn.close()
        print(json.dumps(stats))
        print(f"last_id={last_id}")
        return

    method_clause = ""
    scope_clause = ""
    params = []
    if args.scope:
        scope_clause = "AND LOWER(COALESCE(location_scope,'')) = %s"
        params.append(args.scope.strip().lower())
    if args.method:
        wanted = [t["id"] for t in targets if t.get("scrape_method") == args.method]
        if not wanted:
            print(f"no targets use scrape_method={args.method}")
            return
        method_clause = "AND target_id = ANY(%s)"
        params.append(wanted)
    params.append(args.limit)

    sql = UNTAGGED_SQL
    if args.split_levels:
        # An old title-only retag kept a stored new_grad but replaced its 0 years with the
        # fallback's 2 (see retag_jobs.classify). Only the posting's own text can say which
        # half was right, so these are re-read whether or not they were opened before.
        sql = sql.replace("AND description_fetched_at IS NULL",
                          "AND role_type IN ('internship', 'new_grad') AND yoe_min > 0")
    if args.software_misfiles:
        # "Mobile Catering Assistant" and "Clinical Coding Officer" were software roles while
        # bare "mobile" and "coding" were software keywords; the posting text decides again.
        sql = sql.replace("AND description_fetched_at IS NULL",
                          "AND category_path LIKE 'engineering/software%%' "
                          "AND (category_path LIKE 'engineering/software/mobile%%' OR title ~* 'coding') "
                          "AND title !~* '(app|android|ios|flutter|react native|kotlin|swift|developer|"
                          "engineer|software|sdk|frontend|front-end|programm|architect|qa|test)'")
    if args.geospatial:
        sql = sql.replace("AND description_fetched_at IS NULL",
                          "AND COALESCE(category_path, '') = ANY(%s) "
                          "AND target_id IN (SELECT target_id FROM jobs WHERE is_active "
                          "GROUP BY target_id HAVING avg((category_path = "
                          "'engineering/core_eng/geospatial')::int) >= 0.05)")
        # 5%, not "any": one GIS role at WSP/AECOM/Jacobs made 24,036 rows candidates and
        # 0 of 600 sampled moved; at >=5% it is 158 rows (Esri, survey firms), 71 of them geospatial.
        # Its placeholder precedes --SCOPE--/--METHOD-- in UNTAGGED_SQL.
        params.insert(0, sorted(taxonomy.GEO_OVERRIDABLE | {""}))
    conn = psycopg2.connect(args.dsn, connect_timeout=15)
    with conn.cursor() as cur:
        cur.execute(sql.replace('--SCOPE--', scope_clause)
                       .replace('--METHOD--', method_clause), params)
        rows = cur.fetchall()
    print(f"postings not yet opened: {len(rows)} (limit {args.limit})")
    if not rows:
        conn.close()
        return

    stats = asyncio.run(process(rows, by_id, args.concurrency, args.apply, conn))
    if args.apply:
        # Mark every row we *attempted*, not just the ones that produced a signal. A page
        # that 404s or states nothing is still answered - leaving it unmarked would make
        # it a candidate for ever and every later chunk would re-fetch it.
        attempted = [r[0] for r in rows]
        with conn.cursor() as cur:
            cur.execute("UPDATE jobs SET description_fetched_at = NOW() "
                        "WHERE id = ANY(%s) AND description_fetched_at IS NULL;",
                        (attempted,))
        conn.commit()
    conn.close()

    print(f"\nfetched a description for : {stats['fetched']}/{len(rows)}")
    print(f"no usable text            : {stats['no_text']}")
    print(f"  gained a visa signal    : {stats['gained_visa']}")
    print(f"  gained an education req : {stats['gained_edu']}")
    print(f"  gained a tech stack     : {stats['gained_stack']}")
    print(f"  gained a real yoe_min   : {stats['gained_yoe']}")
    print(f"rows updated              : {stats['updated']}"
          f"{'' if args.apply else '   (dry run - pass --apply to write)'}")


if __name__ == "__main__":
    main()
