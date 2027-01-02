"""Re-read postings already in Postgres and re-derive every signal with the current code.

backfill_descriptions.py opened each posting once, with the tagger of the day, and never wrote
pay wording ("unpaid", "certificate instead of stipend"), the residency/global-hiring facts or
the places a Workday posting lists behind "5 Locations". Descriptions are not stored, so the
only way to apply today's rules to yesterday's rows is to read them again. This does that,
resumably (`refreshed_at`), most useful rows first: placeholder locations, then the levels
and engagements unpaid wording lives in (internships, trainee, volunteer, part time), then
everything else, newest first.

Never makes a row worse. A failed fetch, or a page that does not mention the job's title (a
closed posting redirecting to the careers home page), leaves every signal as it was and only
stamps refreshed_at. Each change is logged, old values included, to undo/refresh_<day>.jsonl.gz;
--restore <file> puts them back.

    python refresh_postings.py --limit 200                 # dry run, report only
    python refresh_postings.py --limit 400 --apply --concurrency 10
    python refresh_postings.py --restore undo/refresh_20261008.jsonl.gz
"""
from crawl_policy import BOT_UA
import argparse
import asyncio
import datetime
import gzip
import json
import os
import re
import time
from pathlib import Path

import httpx
import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

import description_store
import scraper as S
import taxonomy

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"
UNDO_DIR = Path(__file__).parent / "undo"
UA = (BOT_UA)

# Columns re-derived from the posting. `location` only changes when it was a placeholder.
FIELDS = ["location", "role_type", "industry_domain", "yoe_min", "grad_year", "tech_stack",
          "education_req", "clearance_req", "citizenship_req", "shifts", "employment_type", "certifications",
          "location_scope", "location_scopes", "work_arrangement", "visa_supported",
          "hires_globally", "requires_local_residence", "relocation_supported",
          "category_path", "seniority_label", "leadership", "org_type", "is_campus",
          "grad_years", "visa_likelihood", "visa_basis", "inferred_signals", "salary_min",
          "salary_max", "salary_currency", "salary_period", "pay_kind"]

# A fetch that was throttled or got no answer is retried later, at the back of the queue, up
# to MAX_TRIES; a readable page, or a definitive answer such as 404, is final.
MAX_TRIES = 5
BATCH_PER_WORKER = 8      # pages read between two saves, for each page read at once
RETRY_SQL = """
CREATE TABLE IF NOT EXISTS refresh_retry (job_id BIGINT PRIMARY KEY, tries INT NOT NULL DEFAULT 0);
ALTER TABLE refresh_retry ADD COLUMN IF NOT EXISTS next_try_at TIMESTAMPTZ;
"""
RETRYABLE = {0, 403, 408, 425, 429, 500, 502, 503, 504}
# When to try a throttled posting again. The ATS's own Retry-After wins (that is its stated
# relaxation schedule); without one, exponential backoff with full jitter (a random wait up to
# BASE * 2^(tries-1), capped at a day), the scheme Workday, Greenhouse and Lever document for
# their own clients, so a retry wave never lines up into the burst that tripped the limit.
BACKOFF_BASE = 15 * 60
BACKOFF_CAP = 24 * 3600


def retry_delay(tries: int, retry_after=None, rand=None) -> float:
    """Seconds until the next try, after `tries` throttled attempts."""
    import email.utils
    import random
    if retry_after:
        try:
            return min(BACKOFF_CAP, max(1.0, float(retry_after)))
        except (TypeError, ValueError):
            when = email.utils.parsedate_to_datetime(str(retry_after))
            if when is not None:
                return min(BACKOFF_CAP, max(1.0, (when - datetime.datetime.now(when.tzinfo)).total_seconds()))
    ceiling = min(BACKOFF_CAP, BACKOFF_BASE * (2 ** max(0, tries - 1)))
    return max(BACKOFF_BASE / 2, (rand or random.random)() * ceiling)

PENDING_SQL = """
    SELECT id, fingerprint, target_id, company, title, url, """ + ", ".join("jobs." + f for f in FIELDS) + """
    FROM jobs LEFT JOIN refresh_retry rr ON rr.job_id = jobs.id
    WHERE is_active = TRUE AND refreshed_at IS NULL AND url IS NOT NULL AND url <> ''
      AND (rr.next_try_at IS NULL OR rr.next_try_at <= NOW())
    ORDER BY COALESCE(rr.tries, 0) ASC,
             -- remote/hybrid that only the description claimed, often wrongly ("virtual tour")
             (work_arrangement IN ('remote','hybrid')
              AND COALESCE(title,'') || ' ' || COALESCE(location,'')
                  !~* '(remote|hybrid|home|virtual|telework|telecommut|anywhere|wfh|remoto|t[eé]l[eé]travail|h[ií]brido)') DESC,
             (location ~* '^[[:space:]]*([0-9]+[[:space:]]+locations?|multiple[[:space:]]+locations)') DESC,
             (LOWER(COALESCE(role_type,'')) IN ('internship','new_grad')
              OR LOWER(COALESCE(employment_type,'')) IN ('internship','trainee','volunteer',
                                                         'part_time','part-time','apprenticeship')) DESC,
             scraped_at DESC
    LIMIT %s
"""

# "Remote" and nothing else: the posting's page often says whose residents may apply (scraper.page_remote_places),
# and nothing read it before 2026-12-31. Workday answers from its own API, which has no such field.
BARE_REMOTE_SQL = PENDING_SQL.replace("refreshed_at IS NULL", """(refreshed_at IS NULL OR refreshed_at < COALESCE(
          (SELECT applied_at FROM schema_migrations WHERE step = 3), 'epoch'))
      AND location ~* '^[[:space:]]*(fully[[:space:]]+)?remote[[:space:]]*$' AND url NOT LIKE '%%myworkdayjobs.com%%'""")

# Text stored before 2 January 2027 as the employer's HTML (every Greenhouse posting): tagged as markup, so about
# three in ten were misread. Read again from our own copy, with no request to anybody. A row leaves this list when
# its text is written back clean.
STORED_MARKUP_SQL = """
    SELECT id, jobs.fingerprint, target_id, company, title, url, d.description AS _stored, """ + ", ".join("jobs." + f for f in FIELDS) + """
    FROM jobs JOIN job_descriptions d ON d.fingerprint = jobs.fingerprint
    WHERE is_active = TRUE AND LEFT(d.description, 60) LIKE '%%&lt;%%' AND id < %s
    ORDER BY id DESC LIMIT %s
"""

_WORD_RE = re.compile(r"[a-z][a-z0-9+#]{3,}")


def mentions_title(text: str, title: str) -> bool:
    """Whether the page is about this posting: at least half of the title's words appear."""
    words = set(_WORD_RE.findall((title or "").lower()))
    if not words:
        return True
    low = (text or "").lower()
    return sum(1 for w in words if w in low) * 2 >= len(words)


def derive(row: dict, text: str, places: list, ours: bool = False) -> dict | None:
    """The new values for FIELDS, or None when the fetch gave nothing to go on. `ours`: the text is our stored copy of
    this posting, so it need not prove that it is the right page."""
    usable = bool(text) and (ours or (len(text) >= 200 and mentions_title(text, row["title"])))
    posting = S.JobPosting(target_id=row["target_id"], company=row["company"] or "",
                           title=row["title"] or "", url=row["url"], location=row["location"] or "",
                           description=text if usable else "")
    moved = S.apply_locations(posting, places)
    if not usable and not moved:
        return None
    if moved:
        posting.enrich()
    if usable:
        # Kept beside the row (description_store), popped before the diff in main().
        desc = {"_description": posting.description, "_evidence": posting.evidence_trace or None}
    else:
        desc = {}
    if not usable:
        # Only the places are new: re-derive just what they decide.
        return {"location": posting.location, "location_scope": posting.location_scope,
                "location_scopes": list(posting.location_scopes or [])}
    return {
        **desc,
        "location": posting.location, "role_type": posting.role_type,
        "industry_domain": posting.industry_domain, "yoe_min": posting.yoe_min,
        "grad_year": posting.grad_year, "tech_stack": list(posting.tech_stack or []),
        "education_req": posting.education_req, "clearance_req": posting.clearance_req,
        "citizenship_req": posting.citizenship_req, "shifts": posting.shifts,
        "employment_type": posting.employment_type,
        "certifications": list(posting.certifications or []),
        "location_scope": posting.location_scope,
        "location_scopes": list(posting.location_scopes or []),
        "work_arrangement": posting.work_arrangement, "visa_supported": posting.visa_supported,
        "hires_globally": posting.hires_globally,
        "requires_local_residence": posting.requires_local_residence,
        "relocation_supported": posting.relocation_supported,
        "category_path": posting.category_path or None,
        "seniority_label": posting.seniority_label or None,
        "leadership": posting.leadership or None, "org_type": posting.org_type or None,
        "is_campus": bool(posting.is_campus), "grad_years": list(posting.grad_years or []),
        "visa_likelihood": posting.visa_likelihood, "visa_basis": posting.visa_basis or None,
        "inferred_signals": list(posting.inferred_signals or []),
        "salary_min": posting.salary_min, "salary_max": posting.salary_max,
        "salary_currency": posting.salary_currency or None,
        "salary_period": posting.salary_period or None, "pay_kind": posting.pay_kind or None,
    }


def _plain(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    if hasattr(v, "__float__") and not isinstance(v, (int, float, bool)):
        return float(v)
    return v


# What "the re-read could not tell" looks like per value. Some signals come from the employer
# registry at ingest (org_type) or from text this pass may not see again; an unknown answer
# never overwrites a known one.
_UNKNOWN = (None, "", "unspecified", "none", [], ())


def changes(row: dict, new: dict) -> dict:
    """{field: (old, new)} for what actually differs, never replacing a known value with an
    unknown one."""
    out = {}
    for k, v in new.items():
        old = row.get(k)
        # A read posting that no longer supports remote/hybrid clears it: the old tag came
        # from description words like "virtual tour" or "Remote job: No", not a statement.
        if k == "work_arrangement" and v == "unspecified" and old in ("remote", "hybrid"):
            out[k] = (old, v)
            continue
        if (v in _UNKNOWN or v == []) and old not in _UNKNOWN and old != []:
            continue
        # The tagger's default when a posting says nothing about hours is full time.
        if k == "employment_type" and v in ("full_time", "full-time") and old not in _UNKNOWN:
            continue
        # Employer-level facts come from the registry at ingest; a posting's wording only fills a gap.
        if k == "org_type" and old not in _UNKNOWN:
            continue
        # A guessed level (or the years that come with the guess) never replaces a stated one.
        if k in ("role_type", "yoe_min") and old not in _UNKNOWN \
                and "seniority" in (new.get("inferred_signals") or []) \
                and "seniority" not in (row.get("inferred_signals") or []):
            continue
        # A field read from a description picks up its boilerplate ("Estimator" filed under
        # HR operations from a benefits paragraph), so a stored field is replaced only when
        # the title itself names another; an empty one is always filled.
        if k in ("category_path", "industry_domain") and old not in _UNKNOWN:
            if k == "industry_domain" or not row.get("_title_field") or row["_title_field"] == old:
                continue
            v = row["_title_field"]
        if isinstance(old, list) or isinstance(v, list):
            if sorted(map(str, old or [])) == sorted(map(str, v or [])):
                continue
        elif _plain(old) == _plain(v):
            continue
        out[k] = (_plain(old), _plain(v))
    return out


def stored_pass(conn, limit: int, apply: bool, minutes: float = 0) -> dict:
    """Re-derive rows from the text we hold (STORED_MARKUP_SQL) and write that text back readable. Newest first, a few
    hundred texts in memory at a time, each batch its own commit; stops after `minutes`."""
    stats, began, below = {"read": 0, "changed": 0}, datetime.datetime.now(), 2 ** 62
    spent = lambda: (datetime.datetime.now() - began).total_seconds()       # noqa: E731
    while stats["read"] < limit and not (minutes and spent() > minutes * 60):
        log = []
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(STORED_MARKUP_SQL, [below, min(300, limit - stats["read"])])
            rows = [dict(r) for r in cur.fetchall()]
            for row in rows:
                below = row["id"]
                text = description_store.plain_text(row.pop("_stored"))
                stats["read"] += 1
                new = derive(row, text, [], ours=True) or {}
                new.pop("_description", None)
                evidence = new.pop("_evidence", None)
                row["_title_field"] = taxonomy.classify_category(row["title"] or "") \
                    or taxonomy.refine_category(row.get("category_path") or "", row["title"] or "")
                diff = changes(row, new)
                if row.get("tech_stack") and new.get("tech_stack") == []:
                    diff["tech_stack"] = (row["tech_stack"], [])     # the only skills came from the markup itself
                if diff:
                    stats["changed"] += 1
                    log.append({"id": row["id"], "changes": diff})
                if apply:
                    if diff:
                        cur.execute("UPDATE jobs SET " + ", ".join(f"{k} = %s" for k in diff) + " WHERE id = %s",
                                    [_adapt(k, v[1]) for k, v in diff.items()] + [row["id"]])
                    description_store.rewrite(cur, row["fingerprint"], text, evidence)
        if apply:
            _write_undo(log)
            conn.commit()
        else:
            conn.rollback()
        if not rows:
            break
    print(f"stored markup: read {stats['read']}, changed {stats['changed']} in {spent():.0f} s"
          + ("" if apply else "   (dry run)"))
    return stats


def _write_undo(log: list) -> None:
    if not log:
        return
    UNDO_DIR.mkdir(exist_ok=True)
    with gzip.open(UNDO_DIR / f"refresh_{datetime.date.today():%Y%m%d}.jsonl.gz", "at", encoding="utf-8") as f:
        for rec in log:
            f.write(json.dumps(rec, default=str) + "\n")


def _adapt(field, value):
    return psycopg2.extras.Json(value or []) if field == "certifications" else value


async def run_chunk(rows, targets_by_id, concurrency, paused=None):
    from urllib.parse import urlparse
    gate = asyncio.Semaphore(concurrency)
    results = {}
    # A host that throttled us once gets no further requests in this run (`paused` is handed
    # from one batch to the next): the rest of its rows wait for the same retry, instead of
    # hammering a limiter that has already said stop.
    paused = {} if paused is None else paused
    async with httpx.AsyncClient(follow_redirects=True, timeout=30,
                                 headers={"User-Agent": UA}) as client:
        async def one(row):
            target = targets_by_id.get(row["target_id"]) or {"id": row["target_id"]}
            host = urlparse(row["url"]).netloc
            stub = _Stub(row["url"], row["location"])
            async with gate:
                if host in paused:
                    row["_status"], row["_retry_after"] = 429, paused[host]
                    results[row["id"]] = None
                    return
                text, places = await S.fetch_posting(client, stub, target)
            row["_status"] = getattr(stub, "fetch_status", None)
            row["_retry_after"] = getattr(stub, "retry_after", None)
            if row["_status"] in (429, 503):
                paused[host] = row["_retry_after"]
            try:
                results[row["id"]] = derive(row, text, places)
            except Exception as e:  # a tagger crash on one posting never stops the pass
                print(f"  derive failed for {row['id']}: {type(e).__name__}: {e}")
        await asyncio.gather(*(one(r) for r in rows), return_exceptions=True)
    return results


class _Stub:
    """fetch_posting reads `.url`; apply_locations reads `.location`."""
    def __init__(self, url, location):
        self.url, self.location, self.fetch_status, self.retry_after = url, location, None, None


def write_results(conn, rows, results, apply: bool, stats: dict) -> None:
    """Save what one batch of pages said, in its own commit."""
    retry = []
    log = []
    desc_rows = []
    with conn.cursor() as cur:
        for row in rows:
            new = results.get(row["id"])
            if new is None:
                stats["unreadable"] += 1
                if row.get("_status") in RETRYABLE:
                    stats["retry"] += 1
                    retry.append((row["id"], row.get("_retry_after")))
                continue
            stats["read"] += 1
            text = new.pop("_description", None)
            evidence = new.pop("_evidence", None)
            if text and row.get("fingerprint"):
                desc_rows.append((row["fingerprint"], text, "refresh", evidence))
            # The title's own field, or the speciality it names inside the stored one.
            row["_title_field"] = taxonomy.classify_category(row["title"] or "") \
                or taxonomy.refine_category(row.get("category_path") or "", row["title"] or "")
            diff = changes(row, new)
            if not diff:
                continue
            stats["changed"] += 1
            stats["places"] += "location_scopes" in diff
            stats["pay"] += "pay_kind" in diff
            stats["field"] += "category_path" in diff
            stats["level"] += "role_type" in diff
            log.append({"id": row["id"], "changes": diff})
            if apply:
                cur.execute("UPDATE jobs SET " + ", ".join(f"{k} = %s" for k in diff) + " WHERE id = %s",
                            [_adapt(k, v[1]) for k, v in diff.items()] + [row["id"]])
        if apply:
            # Throttled or unanswered: tried again later, until MAX_TRIES. Everything else
            # attempted is answered, readable or not, and never re-queued.
            given_up = []
            for jid, retry_after in retry:
                cur.execute("INSERT INTO refresh_retry (job_id, tries) VALUES (%s, 1) ON CONFLICT (job_id)"
                            " DO UPDATE SET tries = refresh_retry.tries + 1 RETURNING tries", (jid,))
                tries = cur.fetchone()[0]
                if tries >= MAX_TRIES:
                    given_up.append(jid)
                else:
                    cur.execute("UPDATE refresh_retry SET next_try_at = NOW() + make_interval(secs => %s)"
                                " WHERE job_id = %s", (retry_delay(tries, retry_after), jid))
            waiting = {jid for jid, _ in retry}
            done = [r["id"] for r in rows if r["id"] not in waiting] + given_up
            cur.execute("UPDATE jobs SET refreshed_at = NOW() WHERE id = ANY(%s)", (done,))
            # Phase 0 of EvidenceRank: keep the text we just read (description_store).
            try:
                stats["stored"] = stats.get("stored", 0) + description_store.store(cur, desc_rows)
            except Exception as e:
                print(f"  description store failed: {e}")
    if apply:
        _write_undo(log)
        conn.commit()


def relay_fetch(args) -> None:
    """--fetch: read and re-derive the exported rows with no database at all."""
    i, n = (int(x) for x in args.shard.split("/"))
    rows = []
    with open(args.fetch[0]) as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                if int(r["id"]) % n == i:
                    rows.append(r)
    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in targets}
    results = {}
    for start in range(0, len(rows), 400):
        chunk = rows[start:start + 400]
        results.update(asyncio.run(run_chunk(chunk, by_id, args.concurrency)))
    with open(args.fetch[1], "w") as f:
        for r in rows:
            new = results.get(r["id"])
            f.write(json.dumps({"id": r["id"], "new": new, "_status": r.get("_status"),
                                "_retry_after": r.get("_retry_after")}, default=_plain) + "\n")
    print(f"shard {i}/{n}: fetched {len(rows)}, readable {sum(1 for r in rows if results.get(r['id']))}"
          f" -> {args.fetch[1]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=400)
    ap.add_argument("--concurrency", type=int, default=10)
    ap.add_argument("--bare-remote", action="store_true", help='only roles whose place is just "Remote"')
    ap.add_argument("--stored-markup", action="store_true",
                    help="re-read postings whose stored text is still HTML, from that text (no requests)")
    ap.add_argument("--minutes", type=float, default=0, help="stop after this long; what was read is already saved")
    ap.add_argument("--restore", default="")
    ap.add_argument("--dsn", default=DB_DSN)
    # Relay mode (docs/deployment/actions-offload.md): the network-heavy middle runs on
    # GitHub-hosted runners, the database ends run on the edge node. Same code path as a
    # local run; only where each step happens changes.
    ap.add_argument("--export", metavar="ROWS.jsonl", help="write the pending rows' ids and urls, then stop")
    ap.add_argument("--fetch", nargs=2, metavar=("ROWS.jsonl", "OUT.jsonl"),
                    help="no database: fetch and re-derive those rows, write the results")
    ap.add_argument("--shard", default="0/1", help="with --fetch: i/n, rows whose id %% n == i")
    ap.add_argument("--ingest", nargs="+", metavar="OUT.jsonl", help="write fetched results (needs --apply)")
    args = ap.parse_args()

    if args.fetch:
        return relay_fetch(args)
    conn = psycopg2.connect(args.dsn, connect_timeout=15)

    if args.restore:
        n = 0
        with gzip.open(args.restore, "rt", encoding="utf-8") as f, conn.cursor() as cur:
            for line in f:
                rec = json.loads(line)
                old = {k: v[0] for k, v in rec["changes"].items()}
                cur.execute("UPDATE jobs SET " + ", ".join(f"{k} = %s" for k in old) + " WHERE id = %s",
                            [_adapt(k, v) for k, v in old.items()] + [rec["id"]])
                n += 1
        conn.commit()
        print(f"restored {n} rows")
        return
    if args.stored_markup:
        stored_pass(conn, args.limit, args.apply, args.minutes)
        conn.close()
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in targets}
    with conn.cursor() as cur:
        cur.execute(RETRY_SQL)
    conn.commit()
    fetched = None
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        if args.ingest:
            fetched = {}
            for path in args.ingest:
                with open(path) as f:
                    for line in f:
                        if line.strip():
                            rec = json.loads(line)
                            fetched[int(rec["id"])] = rec
            # Fresh rows from the database (correct types for the diff), only those fetched.
            cur.execute(PENDING_SQL.replace("WHERE is_active = TRUE", "WHERE jobs.id = ANY(%s) AND is_active = TRUE"),
                        [list(fetched), len(fetched) or 1])
        else:
            cur.execute(BARE_REMOTE_SQL if args.bare_remote else PENDING_SQL, [args.limit])
        rows = [dict(r) for r in cur.fetchall()]
    print(f"postings not yet re-read: {len(rows)} (limit {args.limit})")
    if not rows:
        conn.close()
        return
    if args.export:
        with open(args.export, "w") as f:
            for r in rows:
                f.write(json.dumps({"id": r["id"], "target_id": r["target_id"], "company": r["company"],
                                    "title": r["title"], "url": r["url"], "location": r["location"]}) + "\n")
        print(f"exported {len(rows)} rows -> {args.export}")
        conn.close()
        return

    stats = {"read": 0, "unreadable": 0, "retry": 0, "changed": 0, "places": 0, "pay": 0, "field": 0, "level": 0}
    if fetched is not None:
        results = {}
        for row in rows:
            rec = fetched.get(row["id"]) or {}
            row["_status"], row["_retry_after"] = rec.get("_status"), rec.get("_retry_after")
            results[row["id"]] = rec.get("new")
        write_results(conn, rows, results, args.apply, stats)
    else:
        # A batch at a time, each saved before the next: one that ran out of time used to lose every page it had
        # read and start on the same ones the day after.
        began, paused, size = time.monotonic(), {}, max(1, args.concurrency) * BATCH_PER_WORKER
        for start in range(0, len(rows), size):
            if args.minutes and time.monotonic() - began > args.minutes * 60:
                print(f"time is up: {start} of {len(rows)} read, the rest left for the next run")
                break
            batch = rows[start:start + size]
            read = asyncio.run(run_chunk(batch, by_id, args.concurrency, paused))
            write_results(conn, batch, read, args.apply, stats)
    conn.close()
    print("re-read: {read}  unreadable (left as it was): {unreadable}  of which retry later: {retry}  changed: {changed}  "
          "places: {places}  pay wording: {pay}  field: {field}  level: {level}".format(**stats)
          + ("" if args.apply else "   (dry run)"))


if __name__ == "__main__":
    main()
