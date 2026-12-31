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
A partition holds what the panel said about that day, and once its day is over it never changes:
a later run writes only the partitions that are missing. The employer mapping is the one we held
that day (`company_entity_versions`); where we had not stored one yet the row says
`reconstructed`. Every row carries `knowledge_ts`, when we computed it. A correction is a new file
under `revisions/`, listed in the catalog beside the original (`--date D --revise "why"`).
Counts are raw (not same-store): every
company-day carries `coverage_step` and `first_seen` so a buyer can drop our reading changes the
same way the workspace's chained indices do. `ticker_features` is market-os's own point-in-time
row (`knowledge_ts` = when we computed it). Stated visa counts only; inferred visa never appears.

Build: `python datasets.py` (the newest panel day, any of the last two weeks not finished yet,
and the snapshots), `--date YYYY-MM-DD`, `--backfill` (every panel day that has no finished file). Runs daily in ops/edge-node/bin/maintenance.sh.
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
REVISIONS = "_revisions"      # beside the datasets, so a glob over one never reads a day twice
_PATH_RE = re.compile(r"^(?:date=\d{4}-\d{2}-\d{2}/part-0\.parquet|snapshot\.parquet"
                      r"|revisions/date=\d{4}-\d{2}-\d{2}/part-0\.r\d+\.parquet)$")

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


# The mapping we held for a day: the newest version stored by the morning after it, when the day's
# files are finished. An employer whose first version is younger gets that one, marked `later`.
_MAPPING = """mapping AS (
            SELECT DISTINCT ON (raw_company) * FROM (
                SELECT v.*, knowledge_ts >= ((%(d)s::date + 2)::timestamp AT TIME ZONE 'UTC') AS later
                FROM company_entity_versions v) x
            ORDER BY raw_company, later,
                     CASE WHEN later THEN NULL ELSE knowledge_ts END DESC NULLS LAST, knowledge_ts)"""


def build_company_daily(src, day, mkt=None):
    return _q(src, f"""
        WITH {_MAPPING}, prev AS (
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
                           WHERE o.company = cu.company AND o.snapshot_date < %(d)s) AS first_seen,
               COALESCE(e.later, false) AS reconstructed
        FROM company_daily cu
        LEFT JOIN prev p USING (company)
        LEFT JOIN mapping e ON e.raw_company = cu.company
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
    """The mapping held that day. An employer first mapped later is listed only if the panel had
    already seen it, so a past day never names somebody we had not met."""
    return _q(src, f"""WITH {_MAPPING}
                      SELECT %(d)s::date AS date, e.raw_company, canonical, ticker, exchange,
                             country, parent, business_unit, method, cu.open_roles AS postings,
                             sector, industry, sector_source, market_cap_usd, cap_band,
                             employees, employee_band, founded_year, size_as_of,
                             funding_stage, funding_last_round, funding_last_round_on,
                             funding_total_usd, funding_source, funding_as_of,
                             reviewed, e.knowledge_ts AS mapping_known_ts, e.later AS reconstructed
                      FROM mapping e
                      LEFT JOIN company_daily cu ON cu.company = e.raw_company AND cu.snapshot_date = %(d)s
                      WHERE NOT e.later OR EXISTS (SELECT 1 FROM company_daily o
                                                   WHERE o.company = e.raw_company AND o.snapshot_date <= %(d)s)
                      ORDER BY e.raw_company""", {"d": day})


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
            "before_28d", "after_28d", "mark_28d", "below_floor", "revision")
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


def build_universe(src, day, mkt=None):
    """Every ticker we ever published, kept when it shrinks, is renamed or is delisted: dropping
    those is survivorship bias. `ended` means no row on the newest day; we do not know why."""
    if mkt is None:
        return [], []
    import market_export
    rows = _q(mkt, """
        WITH f AS (SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date AS d, features
                   FROM marketos.features WHERE family = 'employed_hiring' AND symbol <> %(all)s)
        SELECT symbol, MIN(d), MAX(d), COUNT(*), (SELECT MAX(d) FROM f),
               (ARRAY_AGG((features ->> 'open_roles')::int ORDER BY d DESC))[1],
               (ARRAY_AGG(features ->> 'below_floor' ORDER BY d DESC))[1]
        FROM f GROUP BY symbol ORDER BY symbol""", {"all": market_export.BROADCAST_SYMBOL})[1]
    out = [(sym, "ended" if last < newest else "below_floor" if below == "true" else "active",
            first, last, n, roles) for sym, first, last, n, newest, roles, below in rows]
    return ["symbol", "status", "first_date", "last_date", "days", "last_open_roles"], out


def build_method_changes(src, day, mkt=None):
    """intel.METHOD_CHANGES, plus the days new facts began to be stored, read from the data."""
    import intel
    out = [(_dt.date.fromisoformat(d), kind, scope, what) for d, kind, scope, what in intel.METHOD_CHANGES]
    for sql, conn, kind, scope, what in (
            ("SELECT MIN(snapshot_date) FROM panel_coverage WHERE read_states IS NOT NULL", src, "read_state",
             "closed", "How completely each board was read is stored from this day. `closed` counts every role that "
             "left from here on and used to miss some, so do not compare it across this day."),
            ("SELECT (MIN(knowledge_ts) AT TIME ZONE 'UTC')::date FROM company_entity_versions", src, "mapping_history",
             "ticker, sector and size", "Every change to an employer's mapping is stored with its date from this day. "
             "Files finished before it used the mapping of the day they were written."),
            ("SELECT (MIN(knowledge_ts) AT TIME ZONE 'UTC')::date FROM marketos.features "
             "WHERE family = 'employed_hiring'", mkt, "backfill", "ticker_features",
             "The first ticker rows were computed on this day, the ones for earlier days included (`backfilled`).")):
        first = _q(conn, sql, {})[1] if conn is not None else []
        if first and first[0][0]:
            out.append((first[0][0], kind, scope, what))
    return ["change_date", "kind", "affects", "what_changed"], sorted(out)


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
                   "Security master as we held it each day: raw employer string -> canonical issuer, ticker, "
                   "exchange, country, parent, sector, industry and sector_source (GICS/ICB/NSE "
                   "or inferred:*), and for listed issuers market_cap_usd/cap_band (mega..nano), "
                   "employees/employee_band and founded_year with size_as_of; for private employers "
                   "funding_stage/last round/total raised (Crunchbase, funding_source) as of "
                   "funding_as_of. mapping_known_ts is when we stored that answer; reconstructed marks "
                   "days before we kept a history."),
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
    "universe": ("snapshot", build_universe,
                 "Every ticker ever published, with first and last day and status (active, below_floor, "
                 "ended), so a test is not run on survivors only."),
    "method_changes": ("snapshot", build_method_changes,
                       "Dated list of our own changes in reading, tagging and mapping. A jump on one of "
                       "these days is ours, not hiring."),
}


# ------------------------------------------------------------------------------------------
# Writing
# ------------------------------------------------------------------------------------------

# A column with no value on some day still needs its type: readers take the first file's types for
# the whole tree. First match wins; anything else is text.
_EMPTY = [(re.compile(rx), t) for rx, t in (
    (r"^(backfilled|below_floor|reconstructed|first_seen|coverage_step|observed|reviewed)$|_today$", "bool"),
    (r"^(chg_|px_|idx_|z_7d$|median_age)", "double"),
    (r"^(before_|after_)|roles|^opened|^closed|^employees$|_year$|_usd$|^revision$|_events_|^n_|_days$|_samples$", "int64"),
    (r"_ts$", "timestamp"), (r"(_on|_as_of)$", "date32"))]


def _typed(name: str, n: int):
    import pyarrow as pa
    t = next((t for rx, t in _EMPTY if rx.search(name)), "string")
    return pa.nulls(n, pa.timestamp("us", tz="UTC") if t == "timestamp" else pa.type_for_alias(t))


def _table(cols: list, rows: list):
    import pyarrow as pa
    data = {c: [r[i] for r in rows] for i, c in enumerate(cols)}
    for c, v in data.items():
        if v and all(x is None for x in v):
            data[c] = _typed(c, len(v))
    for c, v in data.items():          # Decimal -> float; pyarrow would make decimal128
        if isinstance(v, list) and any(type(x).__name__ == "Decimal" for x in v):
            data[c] = [float(x) if x is not None else None for x in v]
    return pa.table(data)


_BUILT, _FINAL = b"employed.built_at", b"employed.final"


def _utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _finished(built: _dt.datetime, day: _dt.date) -> bool:
    """The scrape was still writing a day's rows until the day was over."""
    return built.date() > day


def _dated(t, built: _dt.datetime, final: bool, reconstructed: Optional[bool] = None):
    """The table with when we knew it, in every row and in the file's own metadata."""
    import pyarrow as pa
    if "knowledge_ts" not in t.column_names:
        t = t.append_column("knowledge_ts", pa.array([built] * t.num_rows, pa.timestamp("us", tz="UTC")))
    if reconstructed is not None and "reconstructed" not in t.column_names:
        t = t.append_column("reconstructed", pa.array([reconstructed] * t.num_rows, pa.bool_()))
    return t.replace_schema_metadata({**(t.schema.metadata or {}), _BUILT: built.isoformat().encode(),
                                      _FINAL: b"1" if final else b"0"})


def _facts(p: Path) -> Optional[dict]:
    """{"built", "final"} from the file itself, or None for one written before files carried them."""
    import pyarrow.parquet as pq
    md = pq.read_schema(p).metadata or {}
    if _BUILT not in md:
        return None
    return {"built": _dt.datetime.fromisoformat(md[_BUILT].decode()), "final": md.get(_FINAL) == b"1"}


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


def is_final(name: str, day: _dt.date, root: Path = ROOT) -> bool:
    p = file_for(name, day, root)
    return p.exists() and bool((_facts(p) or {}).get("final"))


def _like(t, schema):
    """`t` with the newest file's columns in its order and types: a missing one is empty, and a
    column the newest file no longer has stays at the end."""
    import pyarrow as pa
    cols = {f.name: (t[f.name].cast(f.type) if f.name in t.column_names else pa.nulls(t.num_rows, f.type)) for f in schema}
    cols.update({c: t[c] for c in t.column_names if c not in cols})
    return pa.table(cols).replace_schema_metadata(t.schema.metadata)


def match_columns(paths: list, root: Path = ROOT) -> None:
    """Give these old files the columns and types of their dataset's newest day, once."""
    import pyarrow.parquet as pq
    newest: dict = {}
    for p in paths:
        name = p.relative_to(root).parts[0]
        if name not in newest:
            newest[name] = pq.read_schema(max((root / name).glob("date=*/" + PART)))
        t = pq.ParquetFile(p).read()
        new = _like(t, newest[name])
        if new.schema != t.schema:
            _atomic_write(new, p)


def date_old_files(root: Path = ROOT) -> list[Path]:
    """Files written before they carried their own dates: add them once, from the time the file was
    written. No value changes. Without this, readers would refuse to merge old and new days."""
    import pyarrow.parquet as pq
    out = []
    for name, (kind, _, _) in DATASETS.items():
        for p in sorted((root / name).glob("date=*/" + PART)) if kind == "daily" else ():
            if _facts(p):
                continue
            day = _dt.date.fromisoformat(p.parent.name[5:])
            built = _dt.datetime.fromtimestamp(int(p.stat().st_mtime), _dt.timezone.utc)
            late = built.date() > day + _dt.timedelta(days=1) if name in ("company_daily", "entity_map") else None
            t = pq.ParquetFile(p).read()
            _atomic_write(_dated(t, built, _finished(built, day), late), p)
            out.append(p)
    return out


def _revision_path(name: str, day: _dt.date, root: Path) -> Path:
    d = root / REVISIONS / name / f"date={day.isoformat()}"
    return d / f"part-0.r{len(list(d.glob('part-0.r*.parquet'))) + 1}.parquet"


def build(src, day: _dt.date, mkt=None, names=None, root: Path = ROOT, revise: str = "",
          now: Optional[_dt.datetime] = None) -> list[Path]:
    """Write every dataset for `day` that is not finished yet. Empty builds write nothing.

    A finished partition is never written again. `revise` (the reason) writes a corrected copy
    beside it instead, under `_revisions/`."""
    out = []
    now = now or _utcnow()
    for name, (kind, fn, _) in DATASETS.items():
        if names and name not in names:
            continue
        frozen = kind == "daily" and is_final(name, day, root)
        if (frozen and not revise) or (revise and not frozen):
            continue
        t0 = time.time()
        cols, rows = fn(src, day, mkt)
        if not cols or not rows:
            continue
        p = _revision_path(name, day, root) if revise else file_for(name, day, root)
        print(f"{name} {day}: {len(rows)} rows in {time.time() - t0:.0f}s", flush=True)
        t = _table(cols, rows)
        if kind == "daily" and "date" in t.column_names:
            # The partition directory carries the date; a copy inside the file makes Hive
            # readers (pyarrow, Spark, Athena) refuse to merge the two.
            t = t.drop(["date"])
        t = _dated(t, now, kind == "daily" and _finished(now, day))
        if revise:
            t = t.replace_schema_metadata({**t.schema.metadata, b"employed.reason": revise.encode()})
        _atomic_write(t, p)
        out.append(p)
    return out


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _entry(f: Path, rel: str, day: Optional[str]) -> dict:
    """One file's catalog line, with the span of its knowledge_ts from the parquet statistics."""
    import pyarrow.parquet as pq
    md = pq.read_metadata(f)
    facts = _facts(f) or {}
    seen = []
    for g in range(md.num_row_groups):
        for c in range(md.num_columns):
            col = md.row_group(g).column(c)
            if col.path_in_schema == "knowledge_ts" and col.statistics and col.statistics.has_min_max:
                seen += [col.statistics.min, col.statistics.max]
    return {"path": rel, "date": day, "rows": md.num_rows, "bytes": f.stat().st_size, "sha256": _sha256(f),
            "final": facts.get("final", False),
            "first_knowledge_ts": min(seen).isoformat() if seen else None,
            "last_knowledge_ts": max(seen).isoformat() if seen else None}


def write_catalog(root: Path = ROOT) -> dict:
    """Scan the tree and write `_catalog.json`. The schema comes from the newest file."""
    import pyarrow.parquet as pq
    cat = {"generated": _utcnow().isoformat(timespec="seconds"),
           "layout": "<dataset>/date=YYYY-MM-DD/part-0.parquet (Hive) or <dataset>/snapshot.parquet",
           "policy": "A partition with final=true never changes. A correction is a separate file listed under "
                     "`revisions`. For what was known at time T, keep rows with knowledge_ts <= T.",
           "datasets": {}}
    for name, (kind, _, desc) in DATASETS.items():
        files = sorted((root / name).glob("date=*/" + PART)) if kind == "daily" else \
            [p for p in [root / name / "snapshot.parquet"] if p.exists()]
        if not files:
            continue
        schema = pq.read_schema(files[-1])
        parts = [_entry(f, f.relative_to(root / name).as_posix(), f.parent.name[5:] if kind == "daily" else None)
                 for f in files]
        revs = []
        for f in sorted((root / REVISIONS / name).glob("date=*/part-0.r*.parquet")):
            reason = (pq.read_schema(f).metadata or {}).get(b"employed.reason", b"").decode()
            revs.append({**_entry(f, "revisions/" + f.relative_to(root / REVISIONS / name).as_posix(), f.parent.name[5:]),
                         "revision": int(f.name.split(".")[1][1:]), "reason": reason})
        known = [p["first_knowledge_ts"] for p in parts if p["first_knowledge_ts"]]
        cat["datasets"][name] = {
            "kind": kind, "description": desc,
            "columns": [{"name": fld.name, "type": str(fld.type)} for fld in schema],
            "partitions": parts, "revisions": revs, "rows": sum(p["rows"] for p in parts),
            "bytes": sum(p["bytes"] for p in parts),
            "first_date": parts[0]["date"], "last_date": parts[-1]["date"],
            "first_knowledge_date": min(known)[:10] if known else None}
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


def key_for(name: str, rel: str) -> str:
    """Where a catalogued path lives under the root, on disk and in the bucket."""
    return f"{REVISIONS}/{name}/{rel[10:]}" if rel.startswith("revisions/") else f"{name}/{rel}"


def resolve(name: str, rel: str, root: Path = ROOT) -> Optional[Path]:
    """The file a request names, or None. Only catalogued dataset names and the known file
    shapes are accepted, so no request can reach outside the tree."""
    if name not in DATASETS or not _PATH_RE.match(rel or ""):
        return None
    p = (root / key_for(name, rel)).resolve()
    try:
        p.relative_to(root.resolve())
    except ValueError:
        return None
    return p if p.is_file() else None


def visible_partitions(entry: dict, history_days: Optional[int],
                       today: Optional[_dt.date] = None, key: str = "partitions") -> list:
    """Partitions (or `revisions`) a tier may see: all of them, or the last `history_days` days."""
    if not history_days:
        return entry.get(key, [])
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    floor = (today - _dt.timedelta(days=int(history_days))).isoformat()
    return [p for p in entry.get(key, []) if p["date"] is None or p["date"] >= floor]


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
    ap.add_argument("--revise", default="", metavar="WHY", help="with --date: write a corrected copy of a finished day")
    a = ap.parse_args(argv)
    if a.revise and not a.date:
        ap.error("--revise needs --date")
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
    # A finished file is final, so never finish one against an empty mapping history.
    if not _q(src, "SELECT EXISTS (SELECT 1 FROM company_entity_versions)", {})[1][0][0]:
        raise SystemExit("company_entity_versions is empty: run the entity refresh first")
    dated = date_old_files()
    days = panel_days(src)
    if a.date:
        days = [_dt.date.fromisoformat(a.date)]
    elif not a.backfill:
        # The newest day may still be filling (the scrape writes it), and a night that failed
        # leaves a gap: finish whatever the last two weeks are missing.
        days = days[-14:]
    daily = [n for n, d in DATASETS.items() if d[0] == "daily" and (not names or n in names)]
    snaps = {n for n, d in DATASETS.items() if d[0] == "snapshot" and (not names or n in names)}
    written = set(dated)
    for d in days:
        if a.revise or not all(is_final(n, d) for n in daily):
            written |= set(build(src, d, mkt, set(daily), revise=a.revise))
    if snaps and days and not a.revise:
        written |= set(build(src, days[-1], mkt, snaps))
    match_columns(dated)
    written = sorted(written)
    cat = write_catalog()
    up = mirror(written)
    print(json.dumps({"days": [d.isoformat() for d in days], "files": len(written),
                      "mirrored": up, "datasets": {k: v["rows"] for k, v in cat["datasets"].items()}}))


if __name__ == "__main__":
    main()
