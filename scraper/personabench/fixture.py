"""An offline PersonaBench fixture: live rows, no posting text, one command to load.

PersonaBench (run.py) reads a database. The production database is not reachable from a laptop
or a cloud session, and the beta clone holds one employer in ten. This module freezes a
stratified sample of live rows, read through the public search API, into a small file that any
machine can load into a scratch Postgres and benchmark against:

    python -m personabench.fixture build --rows rows_*.jsonl --out personabench/fixtures/X.jsonl.gz
    python -m personabench.fixture load --fixture personabench/fixtures/X.jsonl.gz --dsn "$DSN" [--reset]
    python -m personabench.run --dsn "$DSN" --out bench_out/ --sample 5000

What a row holds and where each field came from:

  * The search API returns title, employer, location and the tags production derived from the
    full posting (category, level, years, work arrangement, country, visa, skills, employment
    type). Those are kept as production has them: production read the description and this
    fixture cannot.
  * Everything the search API does not return (education, inferred signals, the list of
    countries, leadership, grad years, org type, remote-hiring flags, clearance) comes from
    running this branch's own `JobPosting.enrich()` on title, employer and location. Each row
    lists the fields that came from production in `_prod` and those re-derived in `_derived`.
  * No description and no other posting text is stored (research/ethics.md: release
    identifiers and derived labels, not text).

The ids are production ids, so a leak or a miss in a report can be looked up on the live site.
"""
import argparse
import datetime
import glob
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

# Fields the search API returns that production derived from the whole posting. They win over
# re-derivation from the title alone.
PROD_FIELDS = ("category_path", "role_type", "seniority_label", "yoe_min", "work_arrangement", "location_scope",
               "visa_supported", "visa_likelihood", "tech_stack", "employment_type")

# jobs columns the loader writes, in order. Everything the feed index reads (feed_index.FAST_SQL).
COLUMNS = ("id", "fingerprint", "target_id", "company", "title", "url", "location", "job_id", "posted_at",
           "role_type", "industry_domain", "yoe_min", "grad_year", "tech_stack", "education_req", "clearance_req",
           "citizenship_req", "employment_type", "certifications", "location_scope", "location_scopes",
           "work_arrangement", "visa_supported", "hires_globally", "requires_local_residence", "is_aggregator",
           "relocation_supported", "category_path", "seniority_label", "leadership", "org_type", "is_campus",
           "grad_years", "visa_likelihood", "visa_basis", "inferred_signals", "salary_min", "salary_max",
           "salary_currency", "salary_period", "pay_kind")

_ARRAY_COLS = {"tech_stack", "certifications", "location_scopes", "grad_years", "inferred_signals"}
_JSON_COLS = {"certifications"}  # jsonb in db_schema.py, not text[]
# Stored as NULL when empty, exactly as scraper.py's insert does (`j.pay_kind or None`, ...). An
# empty string is not the same value: the feed index reads `pay_kind IS NOT NULL` as "says it is
# unpaid", so '' put every row outside every persona's exact set.
_NULL_IF_EMPTY = {"category_path", "seniority_label", "leadership", "org_type", "visa_basis",
                  "salary_currency", "salary_period", "pay_kind"}
FORMAT = "personabench-fixture/1"


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:60] or "unknown"


def read_rows(paths) -> list:
    """Search-API rows from JSONL files, empty-query markers dropped, first copy of each id kept.
    A row that appears under several strata keeps every stratum it was drawn from in `_q`."""
    seen, out = {}, []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("empty") or r.get("id") is None or not r.get("title"):
                    continue
                try:
                    jid = int(r["id"])
                except (TypeError, ValueError):
                    continue
                q = r.get("q")
                if jid in seen:
                    if q and q not in seen[jid]["_q"]:
                        seen[jid]["_q"].append(q)
                    continue
                r = dict(r, id=jid, _q=[q] if q else [])
                seen[jid] = r
                out.append(r)
    return out


def build_record(row: dict) -> dict:
    """One jobs row: this branch's enrichment of title/employer/location, then production's
    description-based tags on top. No text beyond title, employer and location."""
    from scraper import JobPosting
    jid = int(row["id"])
    url = row.get("url") or f"https://fixture.invalid/job/{jid}"
    posting = JobPosting(target_id=f"fixture-{_slug(row.get('company'))}", company=row.get("company") or "",
                         title=row.get("title") or "", url=url, location=row.get("location") or "",
                         posted_at=row.get("posted_at"))
    rec = {c: getattr(posting, c, None) for c in COLUMNS if c not in ("id", "fingerprint")}
    derived_level = {"role_type": posting.role_type, "yoe_min": posting.yoe_min,
                     "work_arrangement": posting.work_arrangement}
    rec["id"] = jid
    rec["fingerprint"] = f"fixture:{jid}"
    rec["company"] = row.get("company") or posting.company
    rec["title"] = row.get("title") or posting.title
    rec["job_id"] = str(jid)
    prod = []
    for k in PROD_FIELDS:
        if k in row and row[k] is not None:
            v = row[k]
            if k == "tech_stack" and not isinstance(v, list):
                v = [v]
            rec[k] = v
            prod.append(k)
    # The list of countries follows the single scope production gave, unless the enrichment
    # already names it among several (a role in "Bengaluru; Singapore").
    scope = rec.get("location_scope")
    if "location_scope" in prod and scope:
        scopes = list(rec.get("location_scopes") or [])
        if scope not in scopes:
            rec["location_scopes"] = [scope] if scope not in ("unspecified", "remote", "multiple") else scopes
    # inferred_signals names the fields the title-only enrichment guessed. Production read the
    # posting, so where its value differs from the guess, or states years, the field was read,
    # not guessed: drop the flag. Where they agree the flag stays (production may have guessed too).
    inf = list(rec.get("inferred_signals") or [])
    if "yoe_min" in prod and (row.get("yoe_min") or 0) > 0:
        inf = [x for x in inf if x != "experience"]
    if "role_type" in prod and row.get("role_type") != derived_level["role_type"]:
        inf = [x for x in inf if x != "seniority"]
    if "work_arrangement" in prod and row.get("work_arrangement") not in (None, "unspecified", derived_level["work_arrangement"]):
        inf = [x for x in inf if x != "work_arrangement"]
    rec["inferred_signals"] = inf
    # visa_supported absent from a search row means the posting was silent: NULL, not the
    # enrichment's title-only guess.
    if "visa_supported" not in prod:
        rec["visa_supported"] = None
    for k in _ARRAY_COLS:
        if rec.get(k) is None:
            rec[k] = []
    rec["_prod"] = prod
    rec["_derived"] = [c for c in COLUMNS if c not in prod and c not in ("id", "fingerprint", "company", "title", "url",
                                                                         "location", "job_id", "target_id", "posted_at")]
    rec["_q"] = row.get("_q", [])
    return _jsonable(rec)


def _jsonable(rec: dict) -> dict:
    out = {}
    for k, v in rec.items():
        if isinstance(v, (datetime.date, datetime.datetime)):
            v = v.isoformat()
        elif isinstance(v, tuple):
            v = list(v)
        out[k] = v
    return out


def write_fixture(records: list, path: str, meta: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(json.dumps({"_meta": dict(meta, format=FORMAT, rows=len(records))}, ensure_ascii=False) + "\n")
        for r in sorted(records, key=lambda r: r["id"]):
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read_fixture(path: str):
    meta, recs = {}, []
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if "_meta" in r:
                meta = r["_meta"]
            else:
                recs.append(r)
    return meta, recs


def _db_value(rec: dict, col: str):
    """One column as scraper.py's insert writes it."""
    import psycopg2.extras
    v = rec.get(col)
    if col in _JSON_COLS:
        return psycopg2.extras.Json(v or [])
    if col in _NULL_IF_EMPTY:
        return v or None
    return v


def load(dsn: str, records: list, reset: bool = False) -> int:
    """Insert the fixture into a scratch database whose schema dashboard.py created. Rows are
    live as of now (last_seen_at = scraped_at = NOW()), with their production ids."""
    import psycopg2
    import psycopg2.extras
    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor() as cur:
            if reset:
                cur.execute("DELETE FROM jobs WHERE fingerprint LIKE 'fixture:%%'")
            cols = list(COLUMNS)
            vals = [tuple(_db_value(r, c) for c in cols) for r in records]
            psycopg2.extras.execute_values(
                cur,
                f"INSERT INTO jobs ({', '.join(cols)}, is_active, scraped_at, last_seen_at) VALUES %s "
                "ON CONFLICT (fingerprint) DO NOTHING",
                vals, template="(" + ", ".join(["%s"] * len(cols)) + ", TRUE, NOW(), NOW())", page_size=1000)
            n = cur.rowcount
            cur.execute("SELECT setval('jobs_id_seq', GREATEST((SELECT COALESCE(MAX(id), 1) FROM jobs), 1))")
        conn.commit()
        return n
    finally:
        conn.close()


def strata_table(records: list) -> dict:
    """{root: {scope: rows}} from the stratum each row was drawn under."""
    out = {}
    for r in records:
        for q in r.get("_q") or ["?|?|"]:
            root, scope = (q.split("|") + ["", ""])[:2]
            out.setdefault(root, {}).setdefault(scope, 0)
            out[root][scope] += 1
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="merge search-API rows into a fixture file, optionally load it")
    b.add_argument("--rows", nargs="+", required=True, help="JSONL files (globs allowed)")
    b.add_argument("--out", default="", help="write the fixture here (.jsonl.gz)")
    b.add_argument("--dsn", default="", help="also load it into this scratch database")
    b.add_argument("--reset", action="store_true")
    b.add_argument("--sampled", default="", help="date the rows were read, for the fixture header")
    ld = sub.add_parser("load", help="load a fixture file into a scratch database")
    ld.add_argument("--fixture", required=True)
    ld.add_argument("--dsn", required=True)
    ld.add_argument("--reset", action="store_true")
    args = ap.parse_args(argv)

    os.environ.setdefault("TESTING", "1")
    if args.cmd == "build":
        paths = sorted({p for g in args.rows for p in (glob.glob(g) or [g])})
        rows = read_rows(paths)
        records = []
        for r in rows:
            try:
                records.append(build_record(r))
            except Exception as e:
                print(f"skip {r.get('id')}: {type(e).__name__}: {e}", file=sys.stderr)
        print(f"{len(rows)} rows read, {len(records)} built")
        if args.out:
            write_fixture(records, args.out, {"sampled": args.sampled or datetime.date.today().isoformat(),
                                             "source": "public search API (search_jobs), stratified",
                                             "prod_fields": list(PROD_FIELDS)})
            print(f"fixture written: {args.out}")
        if args.dsn:
            print(f"loaded {load(args.dsn, records, reset=args.reset)} rows")
        return 0
    meta, records = read_fixture(args.fixture)
    print(f"fixture {meta.get('sampled')} · {len(records)} rows")
    print(f"loaded {load(args.dsn, records, reset=args.reset)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
