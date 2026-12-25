"""Bulk point-in-time datasets for quant ingestion (#78 item 8).

WHAT
----
Daily Parquet panels in a Hive layout, `<root>/<dataset>/date=YYYY-MM-DD/part-0.parquet`, so
`polars.scan_parquet(".../company_daily/**/*.parquet", hive_partitioning=True)`, DuckDB's
`read_parquet(..., hive_partitioning=1)`, Spark, Athena and a Snowflake external stage all read
the tree as one table. `_catalog.json` at the root lists every dataset, its columns and every
partition with rows, bytes and sha256. When R2 is configured (`R2_*` env, see `r2_config`), every
written file is mirrored to the bucket under the same keys and the API hands out short-lived
presigned URLs instead of streaming from the edge node.

POINT-IN-TIME HONESTY
---------------------
A partition holds what the panel said about that day. Counts are raw (not same-store): every
company-day carries `coverage_step` and `first_seen` so a buyer can drop our reading changes the
same way the workspace's chained indices do. `ticker_features` is market-os's own point-in-time
row (`knowledge_ts` = when we computed it). Stated visa counts only; inferred visa never appears.

Build: `python datasets.py` (the newest panel day, plus snapshots), `--date YYYY-MM-DD`,
`--backfill` (every panel day; idempotent). Runs daily in ops/edge-node/bin/maintenance.sh.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import json
import os
import time
import re
import urllib.parse
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(os.getenv("DATASETS_DIR") or Path(__file__).parent / "datasets_store")
PART = "part-0.parquet"
_PATH_RE = re.compile(r"^(?:date=\d{4}-\d{2}-\d{2}/part-0\.parquet|snapshot\.parquet)$")

# Mirrors intel.STEP_MIN / BIG_STEP_MIN: the same overnight jump the workspace excludes.
_STEP = """((cu.open_roles >= 2 * p.open_roles AND cu.open_roles - p.open_roles >= {m})
         OR (cu.open_roles * 2 <= p.open_roles AND p.open_roles - cu.open_roles >= {m})
         OR (cu.open_roles * 2 >= 3 * p.open_roles AND cu.open_roles - p.open_roles >= {b})
         OR (cu.open_roles * 3 <= 2 * p.open_roles AND p.open_roles - cu.open_roles >= {b}))"""


def _step_sql() -> str:
    import intel
    return _STEP.format(m=intel.STEP_MIN, b=intel.BIG_STEP_MIN)


# ------------------------------------------------------------------------------------------
# Builders: (src_conn, day, mkt_conn) -> (column names, rows). Pure SQL reads, read-only.
# ------------------------------------------------------------------------------------------

def _q(conn, sql: str, args) -> tuple[list, list]:
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return [d[0] for d in cur.description], cur.fetchall()


def build_company_daily(src, day, mkt=None):
    return _q(src, f"""
        WITH prev AS (
            SELECT DISTINCT ON (company) company, open_roles
            FROM company_daily WHERE snapshot_date < %(d)s AND snapshot_date >= %(d)s - 7
              AND observed ORDER BY company, snapshot_date DESC)
        SELECT cu.snapshot_date AS date, cu.company, e.canonical, e.ticker, e.exchange,
               e.country AS hq_country, e.parent, e.sector, e.industry, e.sector_source,
               e.market_cap_usd, e.cap_band, e.employees, e.employee_band, e.founded_year,
               e.funding_stage, e.funding_last_round, e.funding_last_round_on,
               e.funding_total_usd, e.funding_source, e.funding_as_of,
               cu.open_roles, cu.opened, cu.closed,
               cu.median_age_days::float AS median_age_days, cu.observed,
               COALESCE(cu.read_state, 'unknown') AS read_state,
               p.open_roles AS prev_open_roles,
               COALESCE({_step_sql()}, false) AS coverage_step,
               NOT EXISTS (SELECT 1 FROM company_daily o
                           WHERE o.company = cu.company AND o.snapshot_date < %(d)s) AS first_seen
        FROM company_daily cu
        LEFT JOIN prev p USING (company)
        LEFT JOIN company_entities e ON e.raw_company = cu.company
        WHERE cu.snapshot_date = %(d)s ORDER BY cu.company""", {"d": day})


_DIMS = (("function", "by_function"), ("seniority", "by_seniority"), ("country", "by_country"),
         ("city", "by_city"), ("skill", "by_skill"), ("visa", "by_visa"),
         ("country_visa_stated_yes", "by_country_visa"))


def _breakdown_sql(select_company: bool) -> str:
    parts = " UNION ALL ".join(
        f"SELECT '{name}' AS dim, k, v FROM jsonb_each_text(COALESCE(c.{col}, '{{}}'::jsonb)) AS t(k, v)"
        for name, col in _DIMS)
    co = "c.company, " if select_company else ""
    return f"""SELECT c.snapshot_date AS date, {co}x.dim, x.k AS key, x.v::int AS roles
               FROM company_daily c CROSS JOIN LATERAL ({parts}) x
               WHERE c.snapshot_date = %(d)s AND x.v ~ '^[0-9]+$'"""


def build_company_breakdown(src, day, mkt=None):
    return _q(src, _breakdown_sql(True) + " ORDER BY 2, 3, 4", {"d": day})


_FLAGS: dict = {}


def coverage_companies(src, day) -> list:
    """Employers whose number moved on `day` because of us: a coverage step, or the day their
    board first appeared. Kept for the run, since a day's builders share it."""
    if day not in _FLAGS:
        _FLAGS.clear()
        _FLAGS[day] = [r[0] for r in _q(src, f"""
            WITH prev AS (
                SELECT DISTINCT ON (company) company, open_roles
                FROM company_daily WHERE snapshot_date < %(d)s AND snapshot_date >= %(d)s - 7
                  AND observed ORDER BY company, snapshot_date DESC)
            SELECT cu.company FROM company_daily cu LEFT JOIN prev p USING (company)
            WHERE cu.snapshot_date = %(d)s
              AND (COALESCE({_step_sql()}, false)
                   OR NOT EXISTS (SELECT 1 FROM company_daily o
                                  WHERE o.company = cu.company AND o.snapshot_date < %(d)s))""",
            {"d": day})[1]]
    return _FLAGS[day]


def build_market_breakdown(src, day, mkt=None):
    """Market totals per dimension key, raw and excluding that day's coverage steps and
    first-seen boards (`roles_ex_coverage`), so a new board cannot fake a country surge.

    The flagged employers are read first and passed in. Joining them inside the query made
    Postgres re-expand every employer's breakdown per flag row: 12 minutes a day on the edge,
    which is what timed the daily run out on 23 and 24 Dec 2026."""
    return _q(src, f"""
        SELECT b.date, b.dim, b.key, sum(b.roles)::bigint AS roles,
               (sum(b.roles) FILTER (WHERE NOT b.company = ANY(%(ev)s)))::bigint AS roles_ex_coverage,
               count(*) AS companies
        FROM ({_breakdown_sql(True)}) b
        GROUP BY 1, 2, 3 ORDER BY 2, 4 DESC""", {"d": day, "ev": coverage_companies(src, day)})


def build_entity_map(src, day, mkt=None):
    return _q(src, """SELECT %(d)s::date AS date, raw_company, canonical, ticker, exchange,
                             country, parent, business_unit, method, postings,
                             sector, industry, sector_source, market_cap_usd, cap_band,
                             employees, employee_band, founded_year, size_as_of,
                             funding_stage, funding_last_round, funding_last_round_on,
                             funding_total_usd, funding_source, funding_as_of,
                             reviewed_by IS NOT NULL AS reviewed
                      FROM company_entities ORDER BY raw_company""", {"d": day})


def build_ticker_features(src, day, mkt=None):
    if mkt is None:
        return [], []
    cols, rows = _q(mkt, """
        SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date AS date, knowledge_ts, features
        FROM marketos.features WHERE family = 'employed_hiring'
          AND (asof_ts AT TIME ZONE 'UTC')::date = %(d)s ORDER BY symbol""", {"d": day})
    keys = ("idx_same_store", "open_roles", "chg_7d_pct", "chg_28d_pct", "opened_7d", "closed_7d",
            "coverage_events_28d", "coverage_step_today", "first_seen_today", "n_companies",
            "history_days", "backfilled", "change_rule", "before_7d", "after_7d", "mark_7d",
            "before_28d", "after_28d", "mark_28d")
    out = []
    for sym, d, kts, f in rows:
        shares = {k[6:]: v for k, v in f.items() if k.startswith("share_")}
        extra = {k: v for k, v in f.items() if k not in keys and not k.startswith("share_")}
        out.append((sym, d, kts, *[f.get(k) for k in keys],
                    json.dumps(shares, sort_keys=True) if shares else None,
                    json.dumps(extra, sort_keys=True) if extra else None))
    return ["symbol", "date", "knowledge_ts", *keys, "function_shares_json", "extra_json"], out


def build_ticker_signals(src, day, mkt=None):
    """Per ticker on `day`: 7d/28d change and `z_7d`, this week's change against the ticker's own
    earlier weeks (hiring_signals.own_z), from market-os's stored rows.

    The baseline is the stored change 7, 14, 21, ... days earlier: weeks that do not overlap, and
    only rows written with today's change rule (`change_rule`). It needs 12 clean weeks; before
    that z_7d is null, z_blank_reason says how many there are and z_possible_from is the first date
    it can exist. Computed from stored features, so knowledge_ts is the stored row's."""
    if mkt is None:
        return [], []
    import hiring_signals
    cols, rows = _q(mkt, """
        SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date AS d, knowledge_ts, features
        FROM marketos.features WHERE family = 'employed_hiring'
          AND (asof_ts AT TIME ZONE 'UTC')::date BETWEEN %(lo)s AND %(d)s
        ORDER BY symbol, d""", {"d": day, "lo": day - _dt.timedelta(days=185)})
    by: dict = {}
    for sym, d, kts, f in rows:
        by.setdefault(sym, []).append((d, kts, f or {}))
    out = []
    for sym, rs in by.items():
        d, kts, f = rs[-1]
        if d != day:
            continue
        at = {x[0]: x[2].get("chg_7d_pct") for x in rs if x[2].get("change_rule")}
        z = hiring_signals.own_z(f.get("chg_7d_pct"), [at.get(day - _dt.timedelta(days=7 * k)) for k in range(1, 27)], day)
        out.append((sym, d, kts, f.get("open_roles"), f.get("chg_7d_pct"), f.get("chg_28d_pct"),
                    f.get("coverage_events_28d"), z["z"], z["weeks"], z["reason"], z["possible_from"]))
    return ["symbol", "date", "knowledge_ts", "open_roles", "chg_7d_pct", "chg_28d_pct",
            "coverage_events_28d", "z_7d", "z_samples", "z_blank_reason", "z_possible_from"], out


def build_earnings_events(src, day, mkt=None):
    if mkt is None:
        return [], []
    import market_export
    st = market_export.earnings_study(mkt, today=day)
    out = []
    for r in st["past"] + st["upcoming"]:
        p = r.get("pre") or {}
        g = lambda k, f: (p.get(k) or {}).get(f)
        out.append((r["symbol"], r["report_date"], "past" if r in st["past"] else "upcoming",
                    p.get("open_roles"), p.get("coverage_events_28d"), p.get("reconstructed"),
                    g("chg_7d_pct", "own"), g("chg_7d_pct", "panel_median"), g("chg_7d_pct", "abnormal"),
                    g("chg_28d_pct", "own"), g("chg_28d_pct", "panel_median"), g("chg_28d_pct", "abnormal"),
                    r.get("px_reaction_pct"), r.get("px_5d_pct")))
    return ["symbol", "report_date", "status", "open_roles", "coverage_events_28d", "reconstructed",
            "chg_7d_pct", "chg_7d_panel_median", "chg_7d_abnormal",
            "chg_28d_pct", "chg_28d_panel_median", "chg_28d_abnormal",
            "px_reaction_pct", "px_5d_pct"], out


# name -> (kind, builder, description). kind "daily" = one partition per panel day;
# "snapshot" = one file, rewritten each run.
DATASETS: dict[str, tuple[str, Callable, str]] = {
    "company_daily": ("daily", build_company_daily,
                      "One row per employer per day: open roles, opened, closed, median age, the "
                      "employer's issuer/ticker mapping, and coverage_step / first_seen flags so "
                      "same-store series can be rebuilt exactly as the workspace does."),
    "company_breakdown": ("daily", build_company_breakdown,
                          "Long format: employer x day x dimension (function, seniority, country, "
                          "city, skill, visa, country_visa_stated_yes) x key -> roles. Skill values "
                          "are roles mentioning the skill. Visa is stated only."),
    "market_breakdown": ("daily", build_market_breakdown,
                         "Market totals per dimension key per day, raw and with that day's coverage "
                         "steps and first-seen boards removed (roles_ex_coverage)."),
    "entity_map": ("daily", build_entity_map,
                   "Security master as of each day: raw employer string -> canonical issuer, ticker, "
                   "exchange, country, parent, sector, industry and sector_source (GICS/ICB/NSE "
                   "or inferred:*), and for listed issuers market_cap_usd/cap_band (mega..nano), "
                   "employees/employee_band and founded_year with size_as_of; for private employers "
                   "funding_stage/last round/total raised (Crunchbase, funding_source) as of "
                   "funding_as_of. Point-in-time, so a mapping change is visible."),
    "ticker_features": ("daily", build_ticker_features,
                        "Per-ticker hiring features exactly as exported to market-os (chained "
                        "same-store index, 7d/28d change, coverage events); knowledge_ts is when "
                        "the row was computed."),
    "ticker_signals": ("daily", build_ticker_signals,
                       "Per-ticker hiring momentum: 7d/28d change and z_7d, this week's change against the "
                       "ticker's own earlier weeks. Needs 12 weeks that do not overlap; until then it is "
                       "blank with a reason and the first date it can exist. Ordinal, not a p-value."),
    "earnings_events": ("snapshot", build_earnings_events,
                        "Hiring before each earnings report next to the share move. Descriptive."),
}


# ------------------------------------------------------------------------------------------
# Writing
# ------------------------------------------------------------------------------------------

def _table(cols: list, rows: list):
    import pyarrow as pa
    data = {c: [r[i] for r in rows] for i, c in enumerate(cols)}
    for c, v in data.items():          # Decimal -> float; pyarrow would make decimal128
        if v and any(type(x).__name__ == "Decimal" for x in v):
            data[c] = [float(x) if x is not None else None for x in v]
    return pa.table(data)


def _atomic_write(table, path: Path) -> None:
    import pyarrow.parquet as pq
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp, compression="zstd")
    os.replace(tmp, path)


def file_for(name: str, day: Optional[_dt.date] = None, root: Path = ROOT) -> Path:
    if DATASETS[name][0] == "snapshot":
        return root / name / "snapshot.parquet"
    return root / name / f"date={day.isoformat()}" / PART


def build(src, day: _dt.date, mkt=None, names=None, root: Path = ROOT) -> list[Path]:
    """Write every daily dataset for `day` (and every snapshot). Empty builds write nothing."""
    out = []
    for name, (kind, fn, _) in DATASETS.items():
        if names and name not in names:
            continue
        t0 = time.time()
        cols, rows = fn(src, day, mkt)
        if not cols or not rows:
            continue
        p = file_for(name, day, root)
        print(f"{name} {day}: {len(rows)} rows in {time.time() - t0:.0f}s", flush=True)
        t = _table(cols, rows)
        if kind == "daily" and "date" in t.column_names:
            # The partition directory carries the date; a copy inside the file makes Hive
            # readers (pyarrow, Spark, Athena) refuse to merge the two.
            t = t.drop(["date"])
        _atomic_write(t, p)
        out.append(p)
    return out


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def write_catalog(root: Path = ROOT) -> dict:
    """Scan the tree and write `_catalog.json`. The schema comes from the newest file."""
    import pyarrow.parquet as pq
    cat = {"generated": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
           "layout": "<dataset>/date=YYYY-MM-DD/part-0.parquet (Hive) or <dataset>/snapshot.parquet",
           "datasets": {}}
    for name, (kind, _, desc) in DATASETS.items():
        files = sorted((root / name).glob("date=*/" + PART)) if kind == "daily" else \
            [p for p in [root / name / "snapshot.parquet"] if p.exists()]
        if not files:
            continue
        schema = pq.read_schema(files[-1])
        parts = []
        for f in files:
            md = pq.read_metadata(f)
            parts.append({"path": f.relative_to(root / name).as_posix(),
                          "date": f.parent.name[5:] if kind == "daily" else None,
                          "rows": md.num_rows, "bytes": f.stat().st_size, "sha256": _sha256(f)})
        cat["datasets"][name] = {
            "kind": kind, "description": desc,
            "columns": [{"name": fld.name, "type": str(fld.type)} for fld in schema],
            "partitions": parts, "rows": sum(p["rows"] for p in parts),
            "bytes": sum(p["bytes"] for p in parts),
            "first_date": parts[0]["date"], "last_date": parts[-1]["date"]}
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / "_catalog.json.tmp"
    tmp.write_text(json.dumps(cat, indent=1), encoding="utf-8")
    os.replace(tmp, root / "_catalog.json")
    return cat


def read_catalog(root: Path = ROOT) -> dict:
    try:
        return json.loads((root / "_catalog.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"datasets": {}}


def resolve(name: str, rel: str, root: Path = ROOT) -> Optional[Path]:
    """The file a request names, or None. Only catalogued dataset names and the two file
    shapes are accepted, so no request can reach outside the tree."""
    if name not in DATASETS or not _PATH_RE.match(rel or ""):
        return None
    p = (root / name / rel).resolve()
    try:
        p.relative_to(root.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


def visible_partitions(entry: dict, history_days: Optional[int],
                       today: Optional[_dt.date] = None) -> list:
    """Partitions a tier may see: all of them, or the last `history_days` days."""
    if not history_days:
        return entry["partitions"]
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    floor = (today - _dt.timedelta(days=int(history_days))).isoformat()
    return [p for p in entry["partitions"] if p["date"] is None or p["date"] >= floor]


# ------------------------------------------------------------------------------------------
# R2 (S3-compatible) mirror and presigned downloads. Off until R2_* is set.
# ------------------------------------------------------------------------------------------

def r2_config(any_bucket: bool = False) -> Optional[dict]:
    """R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET (and optional
    R2_PREFIX, default 'v1'). Any missing -> None (mirror and presign are no-ops).
    `any_bucket`: the caller brings its own bucket (corpus_archive.py)."""
    keys = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
    v = {k: os.getenv(k, "") for k in keys}
    if not all(v[k] for k in keys[:3 if any_bucket else 4]):
        return None
    return {"endpoint": f"{v['R2_ACCOUNT_ID']}.r2.cloudflarestorage.com",
            "key": v["R2_ACCESS_KEY_ID"], "secret": v["R2_SECRET_ACCESS_KEY"],
            "bucket": v["R2_BUCKET"], "prefix": os.getenv("R2_PREFIX", "v1").strip("/")}


def mirror(paths: list, root: Path = ROOT, cfg: Optional[dict] = None) -> int:
    """Upload files (and the catalog, when the root has one) to R2 under <prefix>/<same path>."""
    cfg = cfg if cfg is not None else r2_config()
    if not cfg:
        return 0
    from pyarrow import fs
    s3 = fs.S3FileSystem(access_key=cfg["key"], secret_key=cfg["secret"], region="auto",
                         endpoint_override="https://" + cfg["endpoint"],
                         # A name lookup on the server takes 3 s; the default gives up at 3.1.
                         connect_timeout=30, request_timeout=120)
    n = 0
    catalog = root / "_catalog.json"
    for p in list(paths) + ([catalog] if catalog.exists() else []):
        rel = Path(p).relative_to(root).as_posix()
        with open(p, "rb") as src, s3.open_output_stream(
                f"{cfg['bucket']}/{cfg['prefix']}/{rel}") as dst:
            for b in iter(lambda: src.read(1 << 20), b""):
                dst.write(b)
        n += 1
    return n


def sigv4_presign(host: str, path: str, key: str, secret: str, region: str,
                  now: _dt.datetime, expires: int = 900) -> str:
    """AWS SigV4 query-string presigned GET. `path` is already URI-encoded. Stdlib only."""
    amz_date, date = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    scope = f"{date}/{region}/s3/aws4_request"
    q = {"X-Amz-Algorithm": "AWS4-HMAC-SHA256", "X-Amz-Credential": f"{key}/{scope}",
         "X-Amz-Date": amz_date, "X-Amz-Expires": str(int(expires)),
         "X-Amz-SignedHeaders": "host"}
    qs = "&".join(f"{urllib.parse.quote(k, safe='-_.~')}={urllib.parse.quote(v, safe='-_.~')}"
                  for k, v in sorted(q.items()))
    canonical = f"GET\n{path}\n{qs}\nhost:{host}\n\nhost\nUNSIGNED-PAYLOAD"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                         hashlib.sha256(canonical.encode()).hexdigest()])
    k = ("AWS4" + secret).encode()
    for part in (date, region, "s3", "aws4_request"):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    return f"https://{host}{path}?{qs}&X-Amz-Signature={sig}"


def presign(rel_key: str, cfg: dict, expires: int = 900,
            now: Optional[_dt.datetime] = None) -> str:
    """Presigned R2 GET for `<prefix>/<rel_key>` (path-style, region 'auto')."""
    path = "/" + urllib.parse.quote(f"{cfg['bucket']}/{cfg['prefix']}/{rel_key}", safe="/-_.~")
    return sigv4_presign(cfg["endpoint"], path, cfg["key"], cfg["secret"], "auto",
                         now or _dt.datetime.now(_dt.timezone.utc), expires)


# ------------------------------------------------------------------------------------------

def panel_days(src) -> list:
    with src.cursor() as cur:
        cur.execute("SELECT DISTINCT snapshot_date FROM company_daily ORDER BY 1")
        return [r[0] for r in cur.fetchall()]


def main(argv=None) -> None:
    import argparse
    import psycopg2
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date")
    ap.add_argument("--backfill", action="store_true")
    ap.add_argument("--only", help="comma-separated dataset names")
    a = ap.parse_args(argv)
    db = os.getenv("DATABASE_URL")
    src = psycopg2.connect(db, options="-c default_transaction_read_only=on")
    src.autocommit = True
    try:
        import market_export
        mkt = psycopg2.connect(market_export.marketos_url(db, os.getenv("MARKETOS_DATABASE_URL")),
                               options="-c default_transaction_read_only=on")
        mkt.autocommit = True
    except Exception as e:                       # the job panel alone is still worth writing
        print(f"marketos unavailable, skipping ticker_features/earnings_events: {e}")
        mkt = None
    names = set(a.only.split(",")) if a.only else None
    days = panel_days(src)
    if a.date:
        days = [_dt.date.fromisoformat(a.date)]
    elif not a.backfill:
        # The newest day may still be filling (the scrape writes it); re-write the day before too.
        days = days[-2:]
    written = []
    for d in days:
        written += build(src, d, mkt, names)
    cat = write_catalog()
    up = mirror(written)
    print(json.dumps({"days": [d.isoformat() for d in days], "files": len(written),
                      "mirrored": up, "datasets": {k: v["rows"] for k, v in cat["datasets"].items()}}))


if __name__ == "__main__":
    main()
