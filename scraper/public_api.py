"""The /v1 data API: one query builder, three consumers (HTTP, CLI, MCP).

WHY THIS IS NOT dashboard.build_scored_jobs
-------------------------------------------
The feed ranks rows against one person's résumé and hands back the newest 1,500 it could
score. That is the right answer for a job seeker and the wrong one for every programmatic
consumer: a quant pulling a panel wants *every* matching row, in a stable order, with a
cursor they can resume from - and does not want a similarity score computed against a
résumé they do not have.

So this is a plain, filtered, cursor-paginated read of `jobs`. Same columns the tagger
populates, no per-caller scoring, no 1,500-row window.

THREE THINGS THIS FILE IS CAREFUL ABOUT
---------------------------------------
1. FILTERS ARE PUSHED INTO SQL, ALWAYS. This codebase has fixed the same starvation bug
   three times (ADR 010, then the UI chips, then location_scope): filter in Python after
   a LIMIT and a narrow filter returns almost nothing while the rows sit in Postgres.
   There is no LIMIT before a WHERE anywhere below.

2. AN ABSENT FILTER NEVER EXCLUDES. Every parameter is optional and omitting it widens.
   The one place this is subtle is the visa filter, where "not stated" is the common case
   - see `visa` below.

3. THE CURSOR IS THE PRIMARY KEY, DESCENDING. Stable under concurrent inserts (a new row
   gets a higher id and simply is not in a page you already fetched), needs no OFFSET
   scan, and resumes exactly. Ordering by scraped_at would duplicate and skip rows across
   pages whenever a scrape lands mid-pull.
"""
from __future__ import annotations

import csv
import datetime
import io
import json
import logging
from typing import Any, Iterator, Optional

import description_store
import shift_tags
import taxonomy

log = logging.getLogger("job_scraper.public_api")

# The row shape the API promises. Adding a column here is additive and safe; removing or
# renaming one is a breaking change to every consumer, which is why the list is explicit
# rather than SELECT *.
JOB_FIELDS = [
    "id", "company", "title", "url", "location", "posted_at", "scraped_at",
    "last_seen_at", "is_active", "industry_domain", "category_path", "role_type",
    "seniority_label", "leadership", "employment_type", "yoe_min", "grad_year",
    "education_req", "clearance_req", "citizenship_req", "shifts", "work_arrangement", "location_scope",
    "visa_supported", "visa_likelihood", "visa_basis", "relocation_supported",
    "tech_stack", "org_type", "is_campus", "target_id", "inferred_signals",
    "skills",       # tech_stack under the name its filter has; last, so a CSV's other columns stay where they were
]

_SELECT = ", ".join("j.tech_stack AS skills" if c == "skills" else f"j.{c}" for c in JOB_FIELDS)

MAX_EXPORT_ROWS_DEFAULT = 250_000


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _one(params: dict, key: str, default: str = "") -> str:
    v = params.get(key, default)
    if isinstance(v, list):
        v = v[0] if v else default
    return (v or "").strip()


def _many(params: dict, key: str) -> list[str]:
    """Accepts ?x=a&x=b and ?x=a,b - both spellings are in the wild and neither is wrong."""
    raw = params.get(key) or []
    if isinstance(raw, str):
        raw = [raw]
    out: list[str] = []
    for item in raw:
        out.extend(p.strip() for p in str(item).split(",") if p.strip())
    return out


# One filter under three names: `skills` is the documented one, `tech` the original (a nurse's or an accountant's skill is
# not "tech"), `tech_stack` the field people copy from a row. An unknown name is ignored, so each spelling has to work.
SKILL_KEYS = ("skills", "tech", "tech_stack")


def skills_asked(params: dict) -> list[str]:
    return [s.lower() for key in SKILL_KEYS for s in _many(params, key)]


def _int(params: dict, key: str, default=None):
    v = _one(params, key)
    if v == "":
        return default
    try:
        return int(v)
    except ValueError:
        raise ApiError(f"{key} must be an integer, got {v!r}")


def _bool(params: dict, key: str):
    v = _one(params, key).lower()
    if v == "":
        return None
    if v in ("1", "true", "yes"):
        return True
    if v in ("0", "false", "no"):
        return False
    raise ApiError(f"{key} must be true or false, got {v!r}")


# jobs.posted_at is TEXT in four formats (ISO date or datetime, epoch seconds, epoch millis).
# Compared raw against a timestamptz it is a COALESCE type error, so it is parsed here, the
# same way signals._POSTED_AT_TS does for the flow series; unparseable values fall back to
# scraped_at.
_POSTED_TS = (
    "(CASE WHEN j.posted_at ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}' "
    "THEN to_timestamp(substring(j.posted_at from 1 for 10), 'YYYY-MM-DD') "
    "WHEN j.posted_at ~ '^[0-9]{13}$' THEN to_timestamp(j.posted_at::bigint / 1000.0) "
    "WHEN j.posted_at ~ '^[0-9]{10}$' THEN to_timestamp(j.posted_at::bigint) END)"
)


def _date(params: dict, key: str):
    v = _one(params, key)
    if not v:
        return None
    try:
        return datetime.date.fromisoformat(v[:10])
    except ValueError:
        raise ApiError(f"{key} must be an ISO date (YYYY-MM-DD), got {v!r}")


def build_where(params: dict) -> tuple[str, list]:
    """Every filter, as SQL. Returns (where_sql, args) with no LIMIT - see rule 1."""
    where: list[str] = []
    args: list[Any] = []

    active = _bool(params, "active")
    if active is None:
        active = True          # a closed posting is not what anyone means by "jobs"
    where.append("j.is_active = %s")
    args.append(active)

    q = _one(params, "q")
    if q:
        # Both sides are pg_trgm-indexed; a single ILIKE over the two fields people
        # actually search is worth more than a tsvector nobody can spell queries for.
        where.append("(j.title ILIKE %s OR j.company ILIKE %s)")
        args += [f"%{q}%", f"%{q}%"]

    for key, col in (("company", "j.company"), ("target_id", "j.target_id")):
        vals = _many(params, key)
        if vals:
            where.append(f"lower({col}) = ANY(%s)")
            args.append([v.lower() for v in vals])

    for key, col in (("domain", "j.industry_domain"), ("role_type", "j.role_type"),
                     ("employment_type", "j.employment_type"),
                     ("seniority", "j.seniority_label"), ("leadership", "j.leadership"),
                     ("org_type", "j.org_type"), ("education", "j.education_req"),
                     ("location_scope", "j.location_scope"),
                     ("work_mode", "j.work_arrangement")):
        vals = _many(params, key)
        if vals:
            where.append(f"{col} = ANY(%s)")
            args.append(vals)

    shifts = _many(params, "shift")
    if shifts:
        unknown = [s for s in shifts if s not in shift_tags.BITS]
        if unknown:
            raise ApiError(f"shift must be one of {', '.join(shift_tags.SHIFTS)}, got {unknown[0]!r}")
        where.append("j.shifts && %s::text[]")
        args.append(shifts)

    cats = _many(params, "category")
    if cats:
        # A parent filter is a path prefix, so it reaches every child AND the parent's own
        # misc roles - dropping those is how a category filter quietly loses real jobs.
        clauses = []
        for c in cats:
            clauses.append("(j.category_path = %s OR j.category_path LIKE %s)")
            args += [c, c.rstrip("/") + "/%"]
        where.append("(" + " OR ".join(clauses) + ")")

    cities = _many(params, "city")
    if cities:
        # Substring plus synonyms, never equality: `location` is free scraped text, and
        # "Bangalore" equals 613 rows while being a substring of 4,510 - another 3,050
        # spell it "Bengaluru". city_spellings works from any spelling, not just the
        # canonical key (asking for "bangalore" used to miss every "Bengaluru" row).
        clauses, seen = [], set()
        for c in cities:
            for alias in [c] + taxonomy.city_spellings(c):
                if alias.lower() in seen:
                    continue
                seen.add(alias.lower())
                clauses.append("j.location ILIKE %s")
                args.append(f"%{alias}%")
        where.append("(" + " OR ".join(clauses) + ")")

    skills = skills_asked(params)
    if skills:
        where.append("j.tech_stack && %s")
        args.append(skills)

    visa = _one(params, "visa").lower()
    if visa:
        # Three answers, because the data has three: stated, deduced, and silent. Asking
        # for `stated` and getting the inferred rows too would present a deduction as a
        # fact, which is the one thing inference.py is built not to do.
        if visa in ("1", "true", "stated"):
            where.append("j.visa_supported IS TRUE")
        elif visa == "likely":
            where.append("(j.visa_supported IS TRUE OR j.visa_likelihood >= 0.5)")
        elif visa in ("0", "false", "refused"):
            where.append("j.visa_supported IS FALSE")
        else:
            raise ApiError("visa must be one of: stated, likely, refused")

    campus = _bool(params, "campus")
    if campus is not None:
        where.append("j.is_campus = %s")
        args.append(campus)

    yoe_max = _int(params, "yoe_max")
    if yoe_max is not None:
        where.append("j.yoe_min <= %s")
        args.append(yoe_max)
    yoe_min = _int(params, "yoe_min")
    if yoe_min is not None:
        where.append("j.yoe_min >= %s")
        args.append(yoe_min)

    grad = _int(params, "grad_year")
    if grad is not None:
        where.append("(j.grad_year = %s OR %s = ANY(j.grad_years))")
        args += [grad, grad]

    seen_after = _date(params, "seen_after")
    if seen_after:
        where.append("j.last_seen_at >= %s")
        args.append(seen_after)
    # "Posted before/after": the employer's own posting date when it gave one, else the day we
    # first read the row. Lets a caller compare a role against another from an earlier period
    # (the MCPJam analyst wanted roles posted before a date; only seen_after existed).
    posted_after = _date(params, "posted_after")
    if posted_after:
        where.append(f"COALESCE({_POSTED_TS}, j.scraped_at) >= %s")
        args.append(posted_after)
    posted_before = _date(params, "posted_before")
    if posted_before:
        where.append(f"COALESCE({_POSTED_TS}, j.scraped_at) < %s")
        args.append(posted_before)
    seen_before = _date(params, "seen_before")
    if seen_before:
        where.append("j.last_seen_at < %s")
        args.append(seen_before)
    scraped_after = _date(params, "scraped_after")
    if scraped_after:
        where.append("j.scraped_at >= %s")
        args.append(scraped_after)

    return " AND ".join(where), args


def _rows(cur) -> list[dict]:
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _mask(ix, params: dict):
    """The feed index's answer to these filters, or None when only SQL can give it."""
    if ix is None:
        return None
    import live_query
    return live_query.api_mask(ix, params, _many, _one, _int, _date)


def search_jobs(conn, params: dict, max_page_size: int = 100, ix=None) -> dict:
    """One page of matching jobs, plus the cursor for the next one."""
    limit = _int(params, "limit", 50) or 50
    if limit < 1:
        raise ApiError("limit must be at least 1")
    if limit > max_page_size:
        raise ApiError(f"limit {limit} exceeds the {max_page_size} rows your plan allows "
                       f"per page. Page through with the cursor, or use /v1/export.", 403)

    where, args = build_where(params)
    cursor = _int(params, "cursor")
    mask = _mask(ix, params)
    if mask is not None:
        # Filtered in memory, then only this page's rows are read, by primary key.
        import live_query
        ids = live_query.page_ids(ix, mask, limit + 1, cursor)
        with conn.cursor() as cur:
            cur.execute(f"SELECT {_SELECT} FROM jobs_now j WHERE j.id = ANY(%s) AND j.is_active "
                        "ORDER BY j.id DESC;", (ids[:limit],))
            rows = _rows(cur)
        return {"data": rows, "next_cursor": ids[limit - 1] if len(ids) > limit else None,
                "has_more": len(ids) > limit}
    if cursor is not None:
        where += " AND j.id < %s"
        args.append(cursor)

    with conn.cursor() as cur:
        cur.execute(f"SELECT {_SELECT} FROM jobs_now j WHERE {where} "
                    f"ORDER BY j.id DESC LIMIT %s;", args + [limit + 1])
        rows = _rows(cur)

    has_more = len(rows) > limit
    rows = rows[:limit]
    return {
        "data": rows,
        "next_cursor": rows[-1]["id"] if (has_more and rows) else None,
        "has_more": has_more,
    }


def count_jobs(conn, params: dict, ix=None) -> dict:
    """The size of the match. Separate from search because it is the expensive half and
    most callers paging through do not want to pay for it on every page."""
    where, args = build_where(params)
    mask = _mask(ix, params)
    if mask is not None:
        return {"count": int(mask.sum())}
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM jobs_now j WHERE {where};", args)
        return {"count": cur.fetchone()[0]}


def get_job(conn, job_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {_SELECT} FROM jobs_now j WHERE j.id = %s;", (job_id,))
        rows = _rows(cur)
        if not rows:
            raise ApiError(f"No job with id {job_id}", 404)
        job, text = rows[0], None
        if job.get("visa_supported") is not None:
            cur.execute("SELECT d.description FROM job_descriptions d JOIN jobs j ON j.fingerprint = d.fingerprint "
                        "WHERE j.id = %s;", (job_id,))
            text = (cur.fetchone() or [None])[0]
    # One sentence, so a reader can check the tag; the full text stays on the employer's page (`url`).
    from hierarchical_tagger import visa_quote
    if description_store.is_markup(text):       # Greenhouse text stored before 2 January 2027
        text = description_store.plain_text(text)
    job["visa_quote"] = visa_quote(text, job["visa_supported"]) if text else None
    return job


def companies(conn, params: dict, ix=None) -> dict:
    """Employers in the index, with their live role count - the list a consumer needs to
    know what `company=` accepts."""
    where, args = build_where(params)
    limit = _int(params, "limit", 200)
    if limit < 1:
        # A negative LIMIT is a Postgres error, i.e. a 500 for a caller's typo.
        raise ApiError("limit must be at least 1")
    limit = min(limit, 5000)
    mask = _mask(ix, params)
    if mask is not None:
        import live_query
        return {"data": live_query.company_counts(ix, mask, limit)}
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT j.company, COUNT(*) AS open_roles,
                   MAX(j.last_seen_at) AS last_seen,
                   COUNT(DISTINCT j.location_scope) AS geographies
            FROM jobs_now j WHERE {where}
            GROUP BY j.company ORDER BY COUNT(*) DESC LIMIT %s;
        """, args + [limit])
        return {"data": _rows(cur)}


def company_profile(conn, name: str) -> dict:
    """GET /v1/companies/{name}: one employer's profile, resolved case-insensitively.

    `/v1/jobs?company=` already matches case-insensitively, so a name that works there
    must work here too. An employer with no live postings is a 404, as the error table
    documents - a 200 with open_roles 0 reads as "this company exists and is not hiring",
    which is a claim about a company we may never have heard of.
    """
    import signals
    with conn.cursor() as cur:
        # Most-populated spelling wins if the index holds two casings of one employer.
        cur.execute("SELECT company FROM jobs WHERE is_active AND lower(company) = lower(%s) "
                    "GROUP BY company ORDER BY COUNT(*) DESC LIMIT 1;", ((name or "").strip(),))
        row = cur.fetchone()
    if not row:
        raise ApiError(f"No live postings for a company named {name!r}. "
                       "GET /v1/companies lists the names the index holds.", 404)
    canonical = row[0]
    payload = signals.company_profile(conn, canonical)
    payload["posting_flow"] = signals.posting_flow(conn, company=canonical, weeks=8)
    return payload


# --------------------------------------------------------------------------------------
# Bulk export
# --------------------------------------------------------------------------------------

def _server_cursor(conn, where: str, args: list, cap: Optional[int]):
    """Stream rows without materialising the result set in this process.

    A named cursor keeps the rows on the server and fetches them in batches. The plain
    cursor would build the whole list in memory first, which for a 300k-row export is how
    the container gets OOM-killed halfway through writing a file the caller is already
    downloading.
    """
    # NB a named cursor's `.description` is None until the first row has been fetched, so
    # every caller below takes its column names from JOB_FIELDS instead. Reading
    # description here is what makes an export 500 after the 200 has already been sent -
    # the worst shape of failure, because the client has a truncated file and a success
    # status.
    name = f"export_{id(args):x}"
    cur = conn.cursor(name=name)
    cur.itersize = 5_000
    sql = f"SELECT {_SELECT} FROM jobs_now j WHERE {where} ORDER BY j.id DESC"
    if cap:
        sql += f" LIMIT {int(cap)}"
    cur.execute(sql + ";", args)
    return cur


def _scalar(v):
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat()
    if isinstance(v, list):
        return ";".join(str(x) for x in v)
    return v


def export(conn, params: dict, fmt: str = "jsonl",
           max_rows: Optional[int] = MAX_EXPORT_ROWS_DEFAULT) -> tuple[Iterator[bytes], str, str]:
    """(chunks, content_type, filename) for a bulk pull.

    Streamed rather than assembled: the caller is a script writing to disk, and the point
    of the endpoint is the volume that would not fit in a response body built in memory.
    """
    fmt = (fmt or "jsonl").lower()
    where, args = build_where(params)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")

    # Anything that can refuse must refuse HERE, before a generator is handed back - the
    # caller sends its 200 and its headers the moment it has one. A check left inside the
    # generator body does not run until the first chunk is pulled, which is after the
    # success status is already on the wire: the client then gets a truncated file under
    # a 200, which is worse than any honest error.
    if fmt == "parquet":
        _require_pyarrow()
    elif fmt not in ("jsonl", "csv"):
        raise ApiError("format must be one of: jsonl, csv, parquet")

    if fmt == "jsonl":
        return _jsonl(conn, where, args, max_rows), "application/x-ndjson", f"guaq_jobs_{stamp}.jsonl"
    if fmt == "csv":
        return _csv(conn, where, args, max_rows), "text/csv", f"guaq_jobs_{stamp}.csv"
    if fmt == "parquet":
        return _parquet(conn, where, args, max_rows), "application/vnd.apache.parquet", f"guaq_jobs_{stamp}.parquet"
    raise ApiError("format must be one of: jsonl, csv, parquet")


def _jsonl(conn, where, args, cap) -> Iterator[bytes]:
    cur = _server_cursor(conn, where, args, cap)
    try:
        cols = JOB_FIELDS
        for row in cur:
            rec = {k: _scalar(v) if not isinstance(v, list) else v
                   for k, v in zip(cols, row)}
            yield (json.dumps(rec, default=str) + "\n").encode()
    finally:
        cur.close()


def _csv(conn, where, args, cap) -> Iterator[bytes]:
    cur = _server_cursor(conn, where, args, cap)
    try:
        cols = JOB_FIELDS
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(cols)
        yield buf.getvalue().encode()
        for row in cur:
            buf.seek(0)
            buf.truncate(0)
            w.writerow([_scalar(v) for v in row])
            yield buf.getvalue().encode()
    finally:
        cur.close()


def _require_pyarrow():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
        return pa, pq
    except ImportError:
        raise ApiError(
            "Parquet export needs pyarrow, which is not installed on this deployment. "
            "Use format=jsonl or format=csv - pandas and polars read both directly.", 503)


# Parquet column types, one per JOB_FIELDS entry. Explicit because pyarrow's inference
# reads only the batch in front of it: a column that is all-NULL in the first 20k rows
# (clearance_req, visa_basis often are) infers as `null`, and the next batch that has a
# value fails with "Table schema does not match schema used to create file" - a 400 with
# pyarrow's text in it, for a perfectly valid request.
_PARQUET_TYPES = {
    "id": "int64", "yoe_min": "int32", "grad_year": "int32",
    "is_active": "bool", "visa_supported": "bool", "relocation_supported": "bool",
    "is_campus": "bool", "visa_likelihood": "float32",
    "scraped_at": "timestamp", "last_seen_at": "timestamp",
    "tech_stack": "list", "skills": "list", "inferred_signals": "list",
}


def _parquet_schema(pa):
    t = {"int64": pa.int64(), "int32": pa.int32(), "bool": pa.bool_(),
         "float32": pa.float32(), "timestamp": pa.timestamp("us", tz="UTC"),
         "list": pa.list_(pa.string())}
    return pa.schema([(c, t.get(_PARQUET_TYPES.get(c), pa.string())) for c in JOB_FIELDS])


def _parquet(conn, where, args, cap) -> Iterator[bytes]:
    """Parquet is what the buyers actually load, so it is a first-class format here.

    Written in 20k-row row groups against one fixed schema into a temporary FILE, then
    streamed out in 1MB chunks. Parquet's footer (the row-group index) is only known once
    every group is written, so nothing can be sent before the last row - but the bytes
    wait on disk, not in this process: an in-memory sink would hold the whole file (up to
    the 250k-row cap) in RAM on a 1.5GB container.
    """
    import tempfile
    pa, pq = _require_pyarrow()
    schema = _parquet_schema(pa)
    cur = _server_cursor(conn, where, args, cap)
    with tempfile.TemporaryFile() as fh:
        writer = pq.ParquetWriter(fh, schema, compression="snappy")
        try:
            batch: list[tuple] = []
            for row in cur:
                batch.append(row)
                if len(batch) >= 20_000:
                    writer.write_table(_parquet_table(pa, schema, batch))
                    batch = []
            if batch:
                writer.write_table(_parquet_table(pa, schema, batch))
        finally:
            cur.close()
            writer.close()
        fh.seek(0)
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            yield chunk


def _parquet_table(pa, schema, batch):
    arrays = []
    for i, field in enumerate(schema):
        vals = [r[i] for r in batch]
        if pa.types.is_list(field.type):
            vals = [list(v) if v else None for v in vals]
        elif pa.types.is_string(field.type):
            vals = [None if v is None else str(_scalar(v)) for v in vals]
        arrays.append(pa.array(vals, type=field.type))
    return pa.Table.from_arrays(arrays, schema=schema)
