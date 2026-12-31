"""Hiring intelligence for organisation seats: time series, peers, movers, geography, visa.

WHY A SEPARATE MODULE
---------------------
`signals.py` answers cross-sectional questions over the live corpus ("what does NVIDIA
hire for today"). This module answers the questions a fund actually trades on, which are
all about CHANGE: is this ticker hiring faster than its peers, which cities just surged,
which employers stopped stating visa sponsorship. Those need the daily panel
(`company_daily`, written after every scrape by market_panel.write_daily_snapshot), not a
scan of 600k job rows per click.

THE SAME-STORE RULE
-------------------
Raw totals of `company_daily` rise every time a new employer board is added, so a naive
"open roles over time" chart is mostly a chart of our coverage growth. Every trend here is
a SAME-STORE chain index, the way retail reports like-for-like sales: the change from one
snapshot to the next is measured only over companies observed on BOTH days, and the daily
ratios are chained into an index (first day = 100). A company we did not crawl on a day
(`observed = FALSE`) contributes nothing to that day's ratio instead of a fake zero.

COST
----
Every public function here is a bounded aggregate over `company_daily` (one row per
company per day, ~30k rows a day) or, for the role explorer and visa view, one indexed
scan of `jobs`. The HTTP layer caches each answer by its normalised query (see
dashboard.py, /api/intel/*) and a warmer pre-computes the defaults, so filter changes and
reloads in the workspace are cache reads.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import random
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Optional

import entities as E
import city_resolver
import public_api

# Dimensions stored as JSONB maps on company_daily. Interpolated into SQL only through
# this whitelist.
# A day an employer was read to the end. Partial reads only add roles, so a change measured from or
# to one is our reading; days before read_state existed count as read when they were observed.
WHOLE_READ = "COALESCE(read_state, 'complete') = 'complete'"
DIM_COLUMNS = {
    "function": "by_function",
    "seniority": "by_seniority",
    "country": "by_country",
    "city": "by_city",
    "skill": "by_skill",
    "visa": "by_visa",
    "country_visa": "by_country_visa",
}
MAX_DAYS = 180
# Every dated change in how we read, tag or map (the `method_changes` dataset): a jump on one of
# these days is ours, not hiring. (first day affected, kind, what it affects, what changed). Add a
# row here when a change moves numbers; the charts and the mix events take their days from it.
METHOD_CHANGES = (
    ("2026-10-13", "retag", "function, seniority and skill counts",
     "Every live role was tagged again under new rules, first pass."),
    ("2026-10-14", "retag", "function, seniority and skill counts",
     "Every live role was tagged again under new rules, second pass."),
    # Stated sponsorship fell from about 3.3% to 0.7% of roles overnight at full coverage (#392).
    ("2026-12-09", "visa_retag", "stated visa counts",
     "Postings that refuse sponsorship are no longer counted as offering it. Earlier days are not comparable."),
    ("2026-12-09", "mapping", "tickers on Indian exchanges",
     "A name with 5 or more live roles and under 10% of them in India no longer maps to an Indian ticker "
     "unless its board was checked to be the issuer's own."),
)


def method_days(kind: str) -> tuple:
    return tuple(d for d, k, *_ in METHOD_CHANGES if k == kind)


# The day the readers began to keep every place (migrate.every_place_read).
PLACE_DAY_SQL = "SELECT applied_at::date FROM schema_migrations WHERE name = 'every place read'"


def change_log(conn, mkt=None) -> list[tuple]:
    """METHOD_CHANGES plus the days a new fact began to be stored, read from the data: (day, kind,
    what it affects, what changed), oldest first. The one list behind the `method_changes` dataset,
    the Name chart and the Evidence page. `mkt` is a marketos connection, or None."""
    out = [(_dt.date.fromisoformat(d), kind, scope, what) for d, kind, scope, what in METHOD_CHANGES]
    for sql, c, kind, scope, what in (
            ("SELECT MIN(snapshot_date) FROM panel_coverage WHERE read_states IS NOT NULL", conn, "read_state",
             "closed", "How completely each board was read is stored from this day. The closed count takes in every role that "
             "left from here on and used to miss some, so do not compare it across this day."),
            ("SELECT (MIN(knowledge_ts) AT TIME ZONE 'UTC')::date FROM company_entity_versions", conn, "mapping_history",
             "ticker, sector and size", "Every change to an employer's mapping is stored with its date from this day. "
             "Files finished before it used the mapping of the day they were written."),
            (PLACE_DAY_SQL, conn, "places", "country counts",
             "Every place of a posting is read from this day on Ashby, Lever and Workable boards, not only the first. "
             "A role open in several countries is no longer counted under one of them."),
            ("SELECT (MIN(knowledge_ts) AT TIME ZONE 'UTC')::date FROM marketos.features "
             "WHERE family = 'employed_hiring'", mkt, "backfill", "ticker_features",
             "The first ticker rows were computed on this day, the ones for earlier days included (marked backfilled).")):
        if c is None:
            continue
        with c.cursor() as cur:
            cur.execute(sql)
            first = [r[0] for r in cur.fetchall() if r[0]]
        if first:
            out.append((first[0], kind, scope, what))
    return sorted(out)


# Skill, function and seniority series jump on these days without any hiring change.
RETAG_DAYS = method_days("retag")
# Stated sponsorship before these days used other rules, so visa charts start after them.
VISA_RETAG_DAYS = method_days("visa_retag")
MAX_ENTITIES = 8          # series on one chart; more folds into small multiples client-side


def _rows(cur) -> list[dict]:
    cols = [d[0] for d in cur.description]
    out = []
    for r in cur.fetchall():
        row = {}
        for c, v in zip(cols, r):
            if isinstance(v, (_dt.date, _dt.datetime)):
                v = v.isoformat()
            elif v is not None and not isinstance(v, (int, float, str, bool, list, dict)):
                v = float(v)
            row[c] = v
        out.append(row)
    return out


def _days(v, default=30) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = default
    return max(2, min(n, MAX_DAYS))


def _dim(kind: Optional[str]) -> Optional[str]:
    if not kind or kind == "total":
        return None
    col = DIM_COLUMNS.get(kind)
    if not col:
        raise ValueError(f"Unknown dimension {kind!r}. Use one of: total, "
                         + ", ".join(DIM_COLUMNS))
    return col


# --------------------------------------------------------------------------------------
# Entities: a ticker, a canonical issuer, or a raw company string -> raw company strings
# --------------------------------------------------------------------------------------

def resolve_entity(conn, key: str) -> dict:
    """`T:NVDA` (a ticker), `P:Blackstone` (a curated parent), or a company name.

    Only curated mappings in company_entities roll several strings into one entity; a
    plain company name matches its own spelling(s) case-insensitively and nothing else
    (entities.py: never guess a merge).
    """
    key = (key or "").strip()
    if not key:
        raise ValueError("empty entity")
    with conn.cursor() as cur:
        if key[:2].upper() == "T:":
            # 'T:sie' and 'T:SIE.DE' are the same listing; a bare ticker two exchanges
            # share ('SAN') is left as typed and finds nothing rather than picking one.
            t = E.resolve_symbol(key[2:]) or key[2:].strip().upper()
            cur.execute("SELECT raw_company, canonical FROM company_entities "
                        "WHERE upper(ticker) = %s;", (t,))
            rows = cur.fetchall()
            if not rows:
                raise LookupError(f"No company in the index is mapped to ticker {t}.")
            return {"key": "T:" + t, "label": t, "ticker": t, "canonical": rows[0][1],
                    "companies": sorted({r[0] for r in rows})}
        if key[:2].upper() in ("S:", "I:"):
            # S:<sector> / I:<industry>, optionally "|sourced" to drop inferred rows.
            col = "sector" if key[:2].upper() == "S:" else "industry"
            val, _, mode = key[2:].strip().partition("|")
            val = val.strip()
            src = " AND sector_source NOT LIKE 'inferred:%%'" if mode.strip() == "sourced" else ""
            cur.execute(f"SELECT raw_company, sector_source FROM company_entities "
                        f"WHERE lower({col}) = lower(%s){src};", (val,))
            rows = cur.fetchall()
            if not rows:
                raise LookupError(f"No company in the index has the {col} {val!r}.")
            by_src: dict = {}
            for _co, s_ in rows:
                k = "inferred" if (s_ or "").startswith("inferred:") else "sourced"
                by_src[k] = by_src.get(k, 0) + 1
            return {"key": key[:2].upper() + key[2:].strip(), "label": val, "ticker": None,
                    "canonical": val, "companies": sorted({r[0] for r in rows}),
                    "classification": by_src}
        if key[:2].upper() in ("M:", "E:", "F:"):
            # M:<market-cap band> (mega..nano), E:<employee band> (1-10 .. 10,001+): listed
            # issuers only, from data/issuer_size.json. F:<funding stage> (Seed .. Private
            # equity): unlisted employers verified in data/startup_funding.json.
            col = {"M:": "cap_band", "E:": "employee_band"}.get(key[:2].upper(), "funding_stage")
            val = key[2:].strip()
            cur.execute(f"SELECT raw_company FROM company_entities WHERE lower({col}) = lower(%s);",
                        (val,))
            rows = cur.fetchall()
            if not rows:
                raise LookupError(f"No company in the index has the {col} {val!r}.")
            return {"key": key[:2].upper() + val, "label": val, "ticker": None, "canonical": val,
                    "companies": sorted({r[0] for r in rows})}
        if key[:2].upper() == "P:":
            p = key[2:].strip()
            cur.execute("SELECT raw_company FROM company_entities WHERE lower(parent) = lower(%s);",
                        (p,))
            rows = cur.fetchall()
            if not rows:
                raise LookupError(f"No company in the index has the parent {p!r}.")
            return {"key": "P:" + p, "label": p, "ticker": None, "canonical": p,
                    "companies": sorted({r[0] for r in rows})}
        if key[:2].upper() == "N:":
            # An employer group from the picker (lm_search): every spelling that resolves to
            # the same canonical issuer (company_entities.canonical).
            canon = key[2:].strip().lower()
            cur.execute("SELECT DISTINCT d.company FROM company_daily d JOIN company_entities e "
                        "ON e.raw_company = d.company WHERE lower(e.canonical) = %s "
                        "AND d.snapshot_date >= CURRENT_DATE - 14;", (canon,))
            cos = [r[0] for r in cur.fetchall()]
            if not cos:
                cur.execute("SELECT raw_company FROM company_entities WHERE lower(canonical) = %s;", (canon,))
                cos = [r[0] for r in cur.fetchall()]
            if not cos:
                raise LookupError(f"No employer group {canon!r} in the index.")
            return {"key": "N:" + canon, "label": cos[0], "ticker": None, "canonical": canon, "companies": cos}
        name = key[2:].strip() if key[:2].upper() == "C:" else key
        cur.execute("SELECT DISTINCT company FROM company_daily "
                    "WHERE lower(company) = lower(%s) "
                    "AND snapshot_date >= CURRENT_DATE - 14;", (name,))
        cos = [r[0] for r in cur.fetchall()]
        if not cos:
            cur.execute("SELECT DISTINCT company FROM jobs WHERE is_active "
                        "AND lower(company) = lower(%s) LIMIT 5;", (name,))
            cos = [r[0] for r in cur.fetchall()]
        if not cos:
            raise LookupError(f"No employer named {name!r} in the index.")
        cur.execute("SELECT ticker FROM company_entities WHERE raw_company = ANY(%s) "
                    "AND ticker IS NOT NULL LIMIT 1;", (cos,))
        t = cur.fetchone()
    return {"key": "C:" + cos[0], "label": cos[0], "ticker": t[0] if t else None,
            "canonical": cos[0], "companies": cos}


# The newest day we actually measured. The daily maintenance backstop (06:30 IST) writes
# a company_daily row for every employer before that day's scrape has run, all with
# observed = false. Taking MAX(snapshot_date) then picks a day with no measured employer,
# and every same-store view (movers, sectors, tickers, screener) came back empty each
# morning until a scrape landed (found on prod 2026-12-03).
# A day with only a handful of companies observed (a crawl that has only just started) is
# not "measured" either: it must reach 40% of the best day of the last two weeks.
# panel_coverage answers in milliseconds; the company_daily fallback covers a panel without it.
LATEST_OBSERVED_SQL = (
    "SELECT COALESCE("
    "(SELECT max(snapshot_date) FROM panel_coverage WHERE companies_observed > 0 AND companies_observed >= 0.4 * "
    "(SELECT max(companies_observed) FROM panel_coverage WHERE snapshot_date > "
    "(SELECT max(snapshot_date) FROM panel_coverage) - 14)), "
    "(SELECT max(snapshot_date) FROM company_daily WHERE observed));")


def _window_days(cur, d1, days: int):
    """The newest snapshot on or before d1-7 and d1-days (the two comparison bases)."""
    # Two index lookups (backward scan on idx_company_daily_date): the single-pass
    # max(...) FILTER form read the whole table, 3.6 s on prod at 1.9 M rows.
    cur.execute("""
        SELECT (SELECT max(snapshot_date) FROM company_daily
                WHERE observed AND snapshot_date <= %(d1)s::date - 7),
               (SELECT max(snapshot_date) FROM company_daily
                WHERE observed AND snapshot_date <= %(d1)s::date - %(n)s)
    """, {"d1": d1, "n": days})
    return cur.fetchone()


def _coverage_excluded(conn, d1, d7, dn) -> tuple[list, list]:
    """Employers whose move inside each window is our reading changing (a board added or
    repaired), not hiring. A point-to-point change must leave them out exactly as the chained
    series and movers do: one repaired board (Cushman & Wakefield, 11 -> 2,006 roles on
    2026-11-12) otherwise reads as Real Estate +54% in a week."""
    x7 = _new_board_companies(conn, d7, d1) if d7 else []
    xn = _new_board_companies(conn, dn, d1) if dn else []
    return x7, xn


# ---- One definition of change (hiring_signals.change) ---------------------------------------
_UNIVERSE_MEMO: dict = {}
_UNIVERSE_LOCK = threading.Lock()
UNIVERSE_TTL = 1800


def load_panel(conn, companies: Optional[list], days: int, until=None):
    """hiring_signals.Panel for these employers over the `days` (and two weeks of slack) ending
    `until`: read days only, and the days their boards first appeared."""
    import hiring_signals
    with conn.cursor() as cur:
        cur.execute("""
            SELECT company, snapshot_date, open_roles, opened FROM company_daily
            WHERE company = ANY(%(cos)s) AND observed AND """ + WHOLE_READ + """
              AND snapshot_date > COALESCE(%(d)s::date, CURRENT_DATE) - %(n)s
              AND snapshot_date <= COALESCE(%(d)s::date, CURRENT_DATE);
        """, {"cos": companies, "d": until, "n": days + 14})
        rows = cur.fetchall()
        cur.execute("SELECT company, snapshot_date, decided_at::date FROM panel_steps WHERE status = 'employer' "
                    "AND company = ANY(%s);", (companies,))
        confirmed = {(co, d): known for co, d, known in cur.fetchall()}
    return hiring_signals.Panel(rows, board_days(conn, companies), confirmed)


def board_days(conn, companies: list) -> dict:
    """{employer: [days our reading of it changed]} over the longest window: a board first produced
    a posting, or a board's config or reader changed (company_daily.reader_changed; before that
    was recorded, data/reader_changes.json from git)."""
    out = _first_posting_days(conn, companies)
    for co, days in _reader_change_days(conn, companies).items():
        out.setdefault(co, []).extend(days)
    return out


_READER_CHANGES: dict = {}
_SOURCES_MEMO: dict = {}


def _past_reader_changes() -> dict:
    if not _READER_CHANGES:
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "reader_changes.json"), encoding="utf-8") as f:
                _READER_CHANGES.update(json.load(f))
        except (OSError, ValueError):
            _READER_CHANGES.update(methods={}, targets={})
    return _READER_CHANGES


def employer_sources(conn) -> dict:
    """{employer: [(target, reader, source)]}: the boards behind each employer with an open role.
    `source` is the feed when one target carries SHARED_MIN or more employers, else the vendor."""
    from hiring_signals import SHARED_MIN
    key, hit = panel_version(conn), _SOURCES_MEMO.get("v")
    if hit and hit[0] == key and time.time() - hit[1] < UNIVERSE_TTL:
        return hit[2]
    with conn.cursor() as cur:
        cur.execute("SELECT j.company, j.target_id, COALESCE(h.scrape_method, ''), COUNT(*) FROM jobs j "
                    "LEFT JOIN target_health h USING (target_id) WHERE j.is_active AND j.target_id IS NOT NULL "
                    "AND j.company IS NOT NULL GROUP BY 1, 2, 3 ORDER BY 1, 4 DESC, 2;")
        rows = cur.fetchall()
    size: dict = {}
    for _co, t, _m, _n in rows:
        size[t] = size.get(t, 0) + 1
    out: dict = {}
    for co, t, m, _n in rows:
        out.setdefault(co, []).append((t, m, "feed:" + t if size[t] >= SHARED_MIN else m))
    _SOURCES_MEMO["v"] = (key, time.time(), out)
    return out


def _reader_change_days(conn, companies: Optional[list] = None) -> dict:
    """{employer: [days a board's config or reader changed]}, for these employers or for all."""
    out: dict = {}
    with conn.cursor() as cur:
        cur.execute("SELECT MIN(snapshot_date) FROM panel_coverage WHERE read_states IS NOT NULL")
        recorded = cur.fetchone()[0]
        if recorded:
            cur.execute("SELECT company, snapshot_date FROM company_daily WHERE reader_changed AND snapshot_date >= %s"
                        + (" AND company = ANY(%s)" if companies is not None else ""),
                        (recorded, companies) if companies is not None else (recorded,))
            for co, d in cur.fetchall():
                out.setdefault(co, []).append(d)
    past = _past_reader_changes()
    if past["methods"] or past["targets"]:
        src = employer_sources(conn)
        for co in (companies if companies is not None else src):
            for t, m, _s in src.get(co, ()):
                days = [_dt.date.fromisoformat(d) for d in past["targets"].get(t, []) + past["methods"].get(m, [])]
                days = [d for d in days if not recorded or d < recorded]
                if days:
                    out.setdefault(co, []).extend(days)
    return out


def _first_posting_days(conn, companies: list) -> dict:
    out: dict = {}
    if len(companies) > 200 and (v := panel_version(conn)):
        want = set(companies)
        for d, cos in _new_boards(conn, v).items():
            for co in cos & want:
                out.setdefault(co, []).append(d)
        return out
    with conn.cursor() as cur:
        cur.execute(_nb_sql("AND company = ANY(%(cos)s)"), {"days": MAX_DAYS, "cos": companies})
        for co, d in cur.fetchall():
            out.setdefault(co, []).append(d)
    return out


def panel_version(conn) -> Optional[int]:
    """Moves on any write to company_daily. None on a database without the triggers."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('panel_versions')")
        if not cur.fetchone()[0]:
            return None
        cur.execute("SELECT MAX(version) FROM panel_versions")
        return cur.fetchone()[0]


def latest_day(conn):
    """The newest day that was properly measured, as a date (LATEST_OBSERVED_SQL)."""
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        return cur.fetchone()[0]


def universe(conn) -> dict:
    """Every listed name, week by week, tested against each other: what the Screener, Signals,
    the watchlist mail and the export read. Computed once per panel version.

    {"day", "panel", "groups": {ticker: [employers]}, "sectors", "weekly", "now": the tested week
    ending on the newest measured day}"""
    import hiring_signals as hs
    day, version = latest_day(conn), panel_version(conn)
    with conn.cursor() as cur:
        cur.execute("SELECT upper(ticker), raw_company, sector FROM company_entities WHERE ticker IS NOT NULL ORDER BY 1, 2")
        mapping = cur.fetchall()
    key = (day, version, hash(tuple(tuple(m) for m in mapping)))
    with _UNIVERSE_LOCK:
        hit = _UNIVERSE_MEMO.get("u")
        if hit and hit[0] == key and time.time() - hit[1] < UNIVERSE_TTL:
            return hit[2]
        groups, sectors = {}, {}
        for t, co, sec in mapping:
            groups.setdefault(t, []).append(co)
            sectors[t] = min(filter(None, (sectors.get(t), sec)), default=None)
        u = {"day": day, "groups": groups, "sectors": sectors, "panel": None, "weekly": None, "now": None}
        if day and groups:
            panel = u["panel"] = load_panel(conn, sorted({m[1] for m in mapping}), MAX_DAYS, day)
            def shared(end, n):
                return shared_moves(conn, end, n)["ratios"]
            wk = u["weekly"] = hs.weekly(panel, groups, sectors, day, shared=shared)
            rows = [{"name": t, "sector": sectors[t], **hs.change(panel, cos, day, 7, shared=shared(day, 7))}
                    for t, cos in groups.items()]
            # The current week is judged on the weeks that ended before it began.
            start = (day - _dt.timedelta(days=7)).isoformat()
            u["now"] = hs.test_week(rows, {t: [w for w in h if w["end"] <= start] for t, h in wk["history"].items()})
        _UNIVERSE_MEMO["u"] = (key, time.time(), u)
        return u


_SHARED_MEMO: dict = {}


def shared_moves(conn, end, days: int) -> dict:
    """hiring_signals.shared_moves over every employer for the window ending `end`:
    {"groups": {source: ...}, "ratios": {employer: ratio}}. Kept per pair of panel days."""
    import hiring_signals as hs
    base, version = end - _dt.timedelta(days=days), None
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('panel_versions')")
        if cur.fetchone()[0]:
            cur.execute("SELECT MAX(version) FROM panel_versions WHERE snapshot_date BETWEEN %s AND %s OR snapshot_date BETWEEN %s AND %s",
                        (base - _dt.timedelta(days=hs.TOL_DAYS), base, end - _dt.timedelta(days=hs.TOL_DAYS), end))
            version = cur.fetchone()[0]
        hit = _SHARED_MEMO.get((end, days))
        if hit and hit[0] == version:
            return hit[1]
        cur.execute(f"""
            WITH n AS (SELECT DISTINCT ON (company) company, open_roles FROM company_daily
                       WHERE snapshot_date > %(e)s::date - 3 AND snapshot_date <= %(e)s AND observed AND {WHOLE_READ}
                       ORDER BY company, snapshot_date DESC),
                 t AS (SELECT DISTINCT ON (company) company, open_roles FROM company_daily
                       WHERE snapshot_date > %(b)s::date - 3 AND snapshot_date <= %(b)s AND observed AND {WHOLE_READ}
                       ORDER BY company, snapshot_date DESC)
            SELECT company, t.open_roles, n.open_roles FROM n JOIN t USING (company) WHERE t.open_roles >= 10;
        """, {"e": end, "b": base})
        rows = cur.fetchall()
    src = employer_sources(conn)
    ours = {co for co, ds in _reader_change_days(conn).items() if any(base < d <= end for d in ds)}
    groups = hs.shared_moves((co, src[co][0][2], b, a) for co, b, a in rows if co in src and co not in ours)
    out = {"groups": groups, "ratios": {co: groups[bs[0][2]]["ratio"] for co, bs in src.items() if bs[0][2] in groups}}
    if len(_SHARED_MEMO) > 200:
        _SHARED_MEMO.clear()
    _SHARED_MEMO[(end, days)] = (version, out)
    return out


def source_label(conn, source: str) -> str:
    """A source in words: the feed's own name, or the vendor."""
    if source.startswith("feed:"):
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM target_health WHERE target_id = %s", (source[5:],))
            r = cur.fetchone()
        return (r[0] if r else None) or source[5:]
    return re.sub(r"_(api|html|ats)$", "", source).replace("_", " ").title()


def tickers(conn, days: int = 30) -> dict:
    """The ticker universe with today's open roles and the same-store change over 7 and N days."""
    import hiring_signals as hs
    days = _days(days)
    u = universe(conn)
    d1 = u["day"]
    if not d1:
        return {"as_of": None, "tickers": []}
    with conn.cursor() as cur:
        cur.execute("""
            WITH m AS (SELECT raw_company, upper(ticker) AS ticker, canonical, exchange, country, parent,
                              sector, industry, sector_source, market_cap_usd, cap_band,
                              employees, employee_band, founded_year, size_as_of
                       FROM company_entities WHERE ticker IS NOT NULL)
            SELECT m.ticker, MIN(m.canonical) AS name, MIN(m.exchange) AS exchange,
                   MIN(m.country) AS country, MIN(m.parent) AS parent,
                   MIN(m.sector) AS sector, MIN(m.industry) AS industry,
                   MIN(m.sector_source) AS sector_source,
                   MAX(m.market_cap_usd) AS market_cap_usd, MIN(m.cap_band) AS cap_band,
                   MAX(m.employees) AS employees, MIN(m.employee_band) AS employee_band,
                   MIN(m.founded_year) AS founded_year, MAX(m.size_as_of) AS size_as_of,
                   COUNT(DISTINCT m.raw_company) AS companies,
                   COALESCE(SUM(c.open_roles), 0) AS open_roles
            FROM m LEFT JOIN company_daily c ON c.company = m.raw_company AND c.snapshot_date = %(d1)s
            GROUP BY m.ticker ORDER BY open_roles DESC;
        """, {"d1": d1})
        rows = _rows(cur)
    left_out = 0
    for r in rows:
        r["open_roles"] = int(r["open_roles"])
        cos = u["groups"].get(r["ticker"], [])
        c7 = hs.change(u["panel"], cos, d1, 7, shared=shared_moves(conn, d1, 7)["ratios"])
        cn = hs.change(u["panel"], cos, d1, days, shared=shared_moves(conn, d1, days)["ratios"])
        r["chg_7_pct"], r[f"chg_{days}_pct"] = c7["chg_pct"], cn["chg_pct"]
        r["change_7"], r[f"change_{days}"] = c7, cn
        r["mark"] = c7["mark"]
        left_out += c7["mark"] in ("our_change", "checking")
    return {"as_of": d1.isoformat(), "window_days": days, "tickers": rows,
            "excluded_coverage_events": {"7d": left_out},
            "note": "Changes compare the same employers at both dates. An employer whose number moved because "
                    "of our own reading is left out; when too little is left the change is blank and `mark` says why."}


# Grouping level -> entity-key prefix. Size bands come from a market-data source, so
# their rows count as sourced.
LEVEL_KEYS = {"sector": "S:", "industry": "I:", "cap_band": "M:", "employee_band": "E:",
              "funding_stage": "F:"}


def sectors(conn, days: int = 30, level: str = "sector") -> dict:
    """Every sector (or industry) with today's open roles and same-store change over 7 and
    N days, and how many of its employers are sourced vs inferred classifications."""
    days = _days(days)
    col = level if level in LEVEL_KEYS else "sector"
    inf = "sector_source LIKE 'inferred:%%'" if col in ("sector", "industry") else "FALSE"
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]
        if not d1:
            return {"as_of": None, "level": col, "rows": []}
        d7, dn = _window_days(cur, d1, days)
    x7, xn = _coverage_excluded(conn, d1, d7, dn)
    with conn.cursor() as cur:
        cur.execute(f"""
            WITH m AS (SELECT raw_company, {col} AS g, sector, {inf} AS inf
                       FROM company_entities WHERE {col} IS NOT NULL),
            c AS (SELECT c.snapshot_date, c.company, c.open_roles, c.observed AND {WHOLE_READ} AS observed, m.g
                  FROM company_daily c JOIN m ON m.raw_company = c.company
                  WHERE c.snapshot_date IN (%(d1)s, %(d7)s, %(dn)s)),
            now_ AS (SELECT g, company, open_roles FROM c WHERE snapshot_date = %(d1)s),
            -- A change needs a real read on BOTH days: a row the scrape has not reached yet
            -- carries yesterday's count forward and would dilute every change toward zero.
            nowo AS (SELECT g, company, open_roles FROM c WHERE snapshot_date = %(d1)s AND observed),
            w7 AS (SELECT g, company, open_roles FROM c
                   WHERE snapshot_date = %(d7)s AND observed AND company <> ALL(%(x7)s)),
            wn AS (SELECT g, company, open_roles FROM c
                   WHERE snapshot_date = %(dn)s AND observed AND company <> ALL(%(xn)s))
            SELECT m.g AS name, MIN(m.sector) AS sector,
                   COUNT(*) FILTER (WHERE NOT m.inf) AS sourced_companies,
                   COUNT(*) FILTER (WHERE m.inf) AS inferred_companies,
                   (SELECT COALESCE(SUM(open_roles), 0) FROM now_ WHERE now_.g = m.g) AS open_roles,
                   (SELECT SUM(n.open_roles) FROM nowo n JOIN w7 USING (g, company) WHERE n.g = m.g) AS now_7,
                   (SELECT SUM(w7.open_roles) FROM nowo n JOIN w7 USING (g, company) WHERE n.g = m.g) AS then_7,
                   (SELECT SUM(n.open_roles) FROM nowo n JOIN wn USING (g, company) WHERE n.g = m.g) AS now_n,
                   (SELECT SUM(wn.open_roles) FROM nowo n JOIN wn USING (g, company) WHERE n.g = m.g) AS then_n
            FROM m GROUP BY m.g ORDER BY open_roles DESC;
        """, {"d1": d1, "d7": d7, "dn": dn, "x7": x7, "xn": xn})
        rows = _rows(cur)
    for r in rows:
        r["chg_7_pct"] = _pct(r.pop("then_7"), r.pop("now_7"))
        r[f"chg_{days}_pct"] = _pct(r.pop("then_n"), r.pop("now_n"))
        r["key"] = LEVEL_KEYS[col] + r["name"]
    return {"as_of": d1.isoformat(), "window_days": days, "level": col, "rows": rows,
            "excluded_coverage_events": {"7d": len(x7), f"{days}d": len(xn)},
            "note": "Same-store changes; a board we added or repaired inside a window is left "
                    "out of that window. Sourced = GICS/ICB/NSE constituent lists or a listed "
                    "parent's; inferred = a name or role-mix rule. Use key S:<sector>|sourced "
                    "elsewhere to drop inferred employers."}


def _pct(before, after) -> Optional[float]:
    if before is None or after is None or not before:
        return None
    return round(100.0 * (float(after) - float(before)) / float(before), 1)


# --------------------------------------------------------------------------------------
# Time series
# --------------------------------------------------------------------------------------

# A day-over-day change that at least doubles or halves a company's open roles, with at
# least STEP_MIN roles moving, is treated as a COVERAGE event (our reader started or stopped
# seeing part of a board: pagination fixed, a feed truncated, a board repaired), not hiring.
# Real employers do not double or halve their open requisitions overnight at that size.
STEP_MIN = 50
# A second, wider net for BIG employers: a board of thousands of roles that moves by half
# again overnight (NVIDIA 3,647 -> 2,099 on 2026-09-25) is a read change too, but never
# crosses the x2 line. Needs both a x1.5 move and at least BIG_STEP_MIN roles moving.
BIG_STEP_MIN = 200
_STEP_SQL = ("((cu.tot >= 2 * p.tot AND cu.tot - p.tot >= {m}) OR "
             "(cu.tot * 2 <= p.tot AND p.tot - cu.tot >= {m}) OR "
             "(cu.tot * 2 >= 3 * p.tot AND cu.tot - p.tot >= {b}) OR "
             "(cu.tot * 3 <= 2 * p.tot AND p.tot - cu.tot >= {b}))").format(m=STEP_MIN, b=BIG_STEP_MIN)


# The same step, unless the pages behind it were checked and the change is the employer's own
# (market_panel.adjudicate_steps moves the day's panel version when it decides).
_UNCONFIRMED_STEP_SQL = ("(" + _STEP_SQL + " AND NOT EXISTS (SELECT 1 FROM panel_steps ps WHERE ps.company = cu.company "
                         "AND ps.snapshot_date = cu.snapshot_date AND ps.status = 'employer'))")


# A company whose TOTAL open roles barely moved (within 5%) while the count under this
# dimension key jumped by 25% and at least TAG_STEP_MIN is a TAGGING change, not hiring: a
# description re-read or re-tag changed what the tags say about roles we already had
# (Databricks: 883 -> 882 roles, "databricks" mentions 324 -> 879). Applied to dimension
# series only; the company-day is left out of that chain exactly like a coverage step.
TAG_STEP_MIN = 10
_TAG_STEP_SQL = ("(cu.tot * 20 BETWEEN p.tot * 19 AND p.tot * 21 "
                 "AND ABS(cu.v - p.v) >= {m} AND ABS(cu.v - p.v) * 4 >= GREATEST(p.v, 1))"
                 ).format(m=TAG_STEP_MIN)


def _value_sql(col: Optional[str]) -> str:
    return "c.open_roles" if not col else f"COALESCE((c.{col} ->> %(key)s)::int, 0)"


def _chain_step(idx: float, before, after) -> float:
    """One day's link in the chained index.

    A ratio is only taken when the same-store set had roles on BOTH days. When the other
    companies were excluded as coverage steps and the few that remain fall to zero (NVIDIA:
    three boards, two excluded, a small one empty), `after` is 0 and the ratio 0 would zero
    the whole index for every later day. Nobody's open roles go to zero overnight in a way
    that deserves to erase the history, so that day is held flat instead.
    """
    if before and after is not None and before > 0 and after > 0:
        return idx * float(after) / float(before)
    return idx


def _series_sql(col: Optional[str], days_cte: str, nb_cte: str, rows_filter: str) -> str:
    """One row per day: the level and flows of the observed employers, and the same-store sums
    (`before`, `after`) over the pairs of days in `dates`. `days_cte` gives dates(snapshot_date,
    prev), `nb_cte` gives nb(company, d); both callers share every rule in between."""
    val = _value_sql(col)
    tag_filter = f"AND NOT {_TAG_STEP_SQL}" if col else ""
    return f"""
            WITH d AS (
                SELECT c.snapshot_date, c.company, {val} AS v, c.open_roles AS tot,
                       c.opened, c.closed, c.observed,
                       c.observed AND COALESCE(c.read_state, 'complete') = 'complete' AS whole,
                       COALESCE(c.reader_changed, FALSE) AS rc
                FROM company_daily c
                WHERE {rows_filter}
            ),
            dates AS ({days_cte}),
            lvl AS (
                SELECT snapshot_date, SUM(v) FILTER (WHERE observed) AS level,
                       SUM(opened) FILTER (WHERE observed) AS opened,
                       SUM(closed) FILTER (WHERE observed) AS closed,
                       COUNT(*) FILTER (WHERE observed) AS observed_companies,
                       COUNT(*) AS companies
                FROM d WHERE snapshot_date IN (SELECT snapshot_date FROM dates) GROUP BY 1
            ),
            -- The day each careers board first produced a posting, per company. On that day
            -- a company's count jumps because WE started reading a new source (or repaired
            -- a broken one), so its ratio for that day is left out of the chain.
            nb AS ({nb_cte}),
            ss AS (
                SELECT dt.snapshot_date, SUM(p.v) AS before, SUM(cu.v) AS after
                FROM dates dt
                JOIN d cu ON cu.snapshot_date = dt.snapshot_date AND cu.whole
                JOIN d p  ON p.snapshot_date = dt.prev AND p.company = cu.company AND p.whole
                WHERE NOT EXISTS (SELECT 1 FROM nb WHERE nb.company = cu.company
                                    AND nb.d > dt.prev AND nb.d <= dt.snapshot_date)
                  AND NOT cu.rc
                  AND NOT {_UNCONFIRMED_STEP_SQL}
                  {tag_filter}
                GROUP BY 1
            ),
            ts AS (
                SELECT dt.snapshot_date, COUNT(*) AS tag_steps
                FROM dates dt
                JOIN d cu ON cu.snapshot_date = dt.snapshot_date AND cu.whole
                JOIN d p  ON p.snapshot_date = dt.prev AND p.company = cu.company AND p.whole
                WHERE {_TAG_STEP_SQL if col else "FALSE"}
                GROUP BY 1
            ),
            st AS (
                SELECT dt.snapshot_date, COUNT(*) AS steps
                FROM dates dt
                JOIN d cu ON cu.snapshot_date = dt.snapshot_date AND cu.whole
                JOIN d p  ON p.snapshot_date = dt.prev AND p.company = cu.company AND p.whole
                WHERE {_UNCONFIRMED_STEP_SQL}
                GROUP BY 1
            ),
            rc AS (
                SELECT dt.snapshot_date, COUNT(*) AS reader_changes
                FROM dates dt JOIN d cu ON cu.snapshot_date = dt.snapshot_date AND cu.rc
                WHERE dt.prev IS NOT NULL
                GROUP BY 1
            ),
            br AS (
                SELECT dt.snapshot_date, COUNT(DISTINCT nb.company) AS new_board_companies
                FROM dates dt JOIN nb ON nb.d > dt.prev AND nb.d <= dt.snapshot_date
                JOIN d cu ON cu.snapshot_date = dt.snapshot_date AND cu.company = nb.company
                GROUP BY 1
            )
            SELECT l.snapshot_date AS d, l.level, l.opened, l.closed, l.observed_companies,
                   l.companies, ss.before, ss.after, COALESCE(br.new_board_companies, 0) AS breaks,
                   COALESCE(st.steps, 0) AS steps, COALESCE(ts.tag_steps, 0) AS tag_steps,
                   COALESCE(rc.reader_changes, 0) AS reader_changes
            FROM lvl l LEFT JOIN ss USING (snapshot_date) LEFT JOIN br USING (snapshot_date)
            LEFT JOIN st USING (snapshot_date) LEFT JOIN ts USING (snapshot_date)
            LEFT JOIN rc USING (snapshot_date)
            ORDER BY 1;
        """


def _nb_sql(co_filter: str = "") -> str:
    return f"""SELECT company, (MIN(scraped_at))::date AS d
                FROM jobs
                WHERE target_id IS NOT NULL {co_filter}
                GROUP BY company, target_id
                HAVING MIN(scraped_at) >= CURRENT_DATE - (%(days)s + 1)"""


def _series_rows(conn, companies: Optional[list], days: int, col: Optional[str], key: str) -> list[dict]:
    """The per-day rows straight from the panel, for one entity or (slowly) for the market."""
    sql = _series_sql(
        col, "SELECT snapshot_date, LAG(snapshot_date) OVER (ORDER BY snapshot_date) AS prev "
             "FROM (SELECT DISTINCT snapshot_date FROM d) x",
        _nb_sql("AND company = ANY(%(cos)s)" if companies else ""),
        "c.snapshot_date >= CURRENT_DATE - %(days)s" + (" AND c.company = ANY(%(cos)s)" if companies else ""))
    with conn.cursor() as cur:
        cur.execute(sql, {"days": days, "key": key, "cos": companies or []})
        return _rows(cur)


# ---- The whole market, one day at a time --------------------------------------------------
# The market series used to rescan the whole panel on every read (3.4 million rows; about 92 times
# a day, up to 87 s each) although a past day changes only when somebody writes to it. Each day's
# sums depend on that day's rows, the day before it, the boards that first appeared between the
# two, and the rules in _series_sql. All four are in the signature stored with the result
# (market_series_daily.source_sig), so a day is computed again exactly when one of them changed.
_MARKET_LOCK = threading.Lock()
_BOARDS_MEMO: dict = {}
MARKET_FILL_DAYS = 30       # days computed in one statement, so a first fill stays under the timeout


def _new_boards(conn, version: int) -> dict:
    """{day: [companies whose board first produced a posting that day]} over the longest window.

    The scan of `jobs` runs once per panel version. Boards that appeared since that scan's day
    are read live, by index, because a scrape adds them before its snapshot is written."""
    with conn.cursor() as cur:
        cur.execute("SELECT CURRENT_DATE")
        today = cur.fetchone()[0]
        memo = _BOARDS_MEMO.get("v")
        if not memo or memo[0] != version:
            cur.execute(_nb_sql(), {"days": MAX_DAYS})
            memo = _BOARDS_MEMO["v"] = (version, today, cur.fetchall())
        cur.execute("""
            SELECT company, MIN(scraped_at)::date FROM jobs j
            WHERE target_id IS NOT NULL AND scraped_at >= %(d)s
              AND NOT EXISTS (SELECT 1 FROM jobs o WHERE o.target_id = j.target_id
                                AND o.company = j.company AND o.scraped_at < %(d)s)
            GROUP BY company, target_id;""", {"d": memo[1]})
        live = cur.fetchall()
    out: dict = {}
    for co, d in [r for r in memo[2] if r[1] < memo[1]] + live:
        out.setdefault(d, set()).add(co)
    return out


def _market_rows(conn, days: int, dim: str, col: Optional[str], key: str) -> Optional[list[dict]]:
    """The same rows as _series_rows(conn, None, ...), read from the stored days. None when the
    panel has no versions (a database without the triggers), so the caller reads it directly."""
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('panel_versions') IS NOT NULL AND to_regclass('market_series_daily') IS NOT NULL")
        if not cur.fetchone()[0]:
            return None
        cur.execute("SELECT snapshot_date, version FROM panel_versions ORDER BY 1")
        versions = cur.fetchall()
        cur.execute("SELECT CURRENT_DATE - %s", (days,))
        first = cur.fetchone()[0]
    if not versions:
        return None
    boards = _new_boards(conn, max(v for _, v in versions))
    sql = _series_sql(
        col, "SELECT * FROM unnest(%(ds)s::date[], %(ps)s::date[]) AS t(snapshot_date, prev)",
        "SELECT * FROM unnest(%(nbc)s::text[], %(nbd)s::date[]) AS t(company, d)",
        "c.snapshot_date = ANY(%(need)s::date[])")
    rule = hashlib.sha1(sql.encode()).hexdigest()[:12]
    plan, prev, vprev = [], None, None
    for d, v in versions:
        if d >= first:
            new = sorted((co, x) for x, cos in boards.items() if (prev is None or x > prev) and x <= d for co in cos)
            sig = hashlib.sha1(repr((rule, v, prev, vprev, new)).encode()).hexdigest()
            plan.append((d, prev, sig, new))
        prev, vprev = d, v
    with conn.cursor() as cur:
        cur.execute("SELECT snapshot_date, source_sig, result FROM market_series_daily "
                    "WHERE dim = %s AND key = %s AND snapshot_date >= %s", (dim, key, first))
        have = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    got = {d: have[d][1] for d, _p, sig, _n in plan if d in have and have[d][0] == sig}
    todo = [p for p in plan if p[0] not in got]
    wrote = False
    for i in range(0, len(todo), MARKET_FILL_DAYS):
        part = todo[i:i + MARKET_FILL_DAYS]
        nb = [x for _d, _p, _s, new in part for x in new]
        with conn.cursor() as cur:
            cur.execute(sql, {"key": key, "ds": [p[0] for p in part], "ps": [p[1] for p in part],
                              "need": sorted({x for p in part for x in p[:2] if x}),
                              "nbc": [c for c, _ in nb], "nbd": [x for _, x in nb]})
            fresh = {r["d"]: r for r in _rows(cur)}
        sigs = {p[0]: (p[1], p[2]) for p in part}
        store = []
        for d, (pd, sig) in sigs.items():
            r = got[d] = fresh.get(d.isoformat())
            if r is not None:
                store.append((dim, key, d, pd, sig, json.dumps(r)))
        # Only keys that exist are kept: a mistyped key is all zeros and is not worth a row a day.
        if len(key) <= 80 and any((json.loads(x[5]).get("level") or 0) for x in store):
            wrote = _store_market_days(conn, store) or wrote
    rows = [dict(got[d]) for d, *_ in plan if got.get(d) is not None]
    if rows:        # the first day of a window has nothing before it, exactly as when it is read directly
        rows[0].update(before=None, after=None, breaks=0, steps=0, tag_steps=0, reader_changes=0)
    return rows


def _store_market_days(conn, rows: list) -> bool:
    """Keep computed days. A connection that may not write still gets its answer."""
    try:
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT market_days") if not conn.autocommit else None
            try:
                cur.executemany(
                    "INSERT INTO market_series_daily (dim, key, snapshot_date, prev_date, source_sig, result) "
                    "VALUES (%s, %s, %s, %s, %s, %s::jsonb) ON CONFLICT (dim, key, snapshot_date) DO UPDATE SET "
                    "prev_date = EXCLUDED.prev_date, source_sig = EXCLUDED.source_sig, result = EXCLUDED.result, "
                    "computed_at = NOW()", rows)
            except Exception:       # noqa: BLE001 - read-only transaction or replica
                if not conn.autocommit:
                    cur.execute("ROLLBACK TO SAVEPOINT market_days")
                return False
        if not conn.autocommit:
            conn.commit()
        return True
    except Exception:               # noqa: BLE001
        return False


def series(conn, companies: Optional[list] = None, days: int = 30, dim: Optional[str] = None,
           key: str = "", direct: bool = False) -> dict:
    """Daily same-store index plus raw level for one entity (or the whole market).

    `level` is the plain sum over companies observed that day; `index` is the chained
    same-store index; `opened`/`closed` are gross flows (whole-entity only). The whole market is
    read from stored days (_market_rows); `direct=True` reads the panel itself, for checking them.
    """
    days = _days(days)
    col = _dim(dim)
    if col and not key:
        raise ValueError(f"{dim} needs a key, for example key=engineering")
    rows = None
    if not companies and not direct:
        with _MARKET_LOCK:              # two cold readers would compute the same days twice
            rows = _market_rows(conn, days, dim or "total", col, key if col else "")
    if rows is None:
        rows = _series_rows(conn, companies, days, col, key)
    changes = {}
    if companies and not col:           # the same numbers the Screener and Signals show
        import hiring_signals
        day = latest_day(conn)
        if day:
            panel = load_panel(conn, companies, max(days, 7), day)
            changes = {str(n): hiring_signals.change(panel, companies, day, n, shared=shared_moves(conn, day, n)["ratios"])
                       for n in sorted({7, days})}
    idx = 100.0
    out = []
    for i, r in enumerate(rows):
        if i > 0:
            idx = _chain_step(idx, r.get("before"), r.get("after"))
        out.append({"d": r["d"], "index": round(idx, 2), "level": r["level"],
                    "opened": r["opened"], "closed": r["closed"],
                    "new_boards": int(r.get("breaks") or 0),
                    "coverage_steps": int(r.get("steps") or 0),
                    "tag_steps": int(r.get("tag_steps") or 0),
                    "reader_changes": int(r.get("reader_changes") or 0),
                    "coverage": (round(r["observed_companies"] / r["companies"], 3)
                                 if r["companies"] else None)})
    return {"dim": dim or "total", "key": key, "days": days, "series": out,
            **({"change": changes} if changes else {}),
            "method": ("Chained same-store index. Left out of the chain: a company's change on "
                       "the day one of its careers boards first produced postings (new_boards), "
                       "and any overnight change that doubles or halves a company's open roles "
                       f"with at least {STEP_MIN} moving, or moves it by half again with at least "
                       f"{BIG_STEP_MIN} moving (coverage_steps), unless the pages behind it were checked and are "
                       "really gone; the day a board's config or reader changed (reader_changes); and any day a "
                       "board was not read to the end. All are our reading of a board, not the employer hiring.")}


def _total_mentions(conn, companies: Optional[list], days: int) -> dict:
    """{date: all skill mentions on the observed set}. The denominator that cancels a
    systemic change in tagging density (a description re-read adds mentions everywhere)."""
    co = "AND c.company = ANY(%(cos)s)" if companies else ""
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT c.snapshot_date, COALESCE(SUM(s.v), 0)
            FROM company_daily c
            CROSS JOIN LATERAL (SELECT COALESCE(SUM(x::int), 0) AS v
                                FROM jsonb_each_text(c.by_skill) t(k, x)) s
            WHERE c.observed AND c.snapshot_date >= CURRENT_DATE - %(days)s {co}
            GROUP BY 1;
        """, {"days": days, "cos": companies or []})
        return {r[0].isoformat(): int(r[1]) for r in cur.fetchall()}


REGIME_JUMP = 0.20      # day-over-day change in mentions per role that marks a tagging regime


def tagging_breaks(mentions: dict, roles: dict) -> list[str]:
    """Days on which skill mentions per open role moved by more than REGIME_JUMP in one day.

    Mention density only moves like that when the tagger changed (full descriptions read,
    a vocabulary change), not when employers hire. Momentum is measured from the last such
    day, because shares before and after a break are not comparable.
    """
    days = sorted(d for d in mentions if roles.get(d))
    out, prev = [], None
    for d in days:
        dens = mentions[d] / roles[d]
        if prev and abs(dens / prev - 1) > REGIME_JUMP:
            out.append(d)
        prev = dens
    return out


def skill_momentum(conn, skills: list[str], companies: Optional[list] = None, days: int = 60) -> dict:
    """Share-of-wallet and same-store momentum for up to MAX_ENTITIES skills or vendors.

    `index` is the chained same-store index of postings mentioning the skill (the momentum
    reading; coverage steps and new boards are left out as everywhere else). `share_pct` is
    mentions over all open roles on the same observed set that day, so it says how big the
    skill is, not whether the change is hiring. Skill keys are the panel's lowercase names
    (`python`, `aws`, `snowflake`); a key with no mentions is returned in `missing`.
    """
    skills = [s.strip().lower() for s in skills if s and s.strip()][:MAX_ENTITIES]
    if not skills:
        raise ValueError("Give at least one skill, for example skills=aws,azure,gcp.")
    days = min(_days(days), 90)           # the mention total expands every row's jsonb
    mentions = _total_mentions(conn, companies, days)
    tot_series = series(conn, companies, days)["series"]
    total = {r["d"]: r["level"] for r in tot_series}
    tot_idx = {r["d"]: r["index"] for r in tot_series}
    breaks = tagging_breaks(mentions, total)
    valid_from = breaks[-1] if breaks else None
    out, missing = [], []
    for k in skills:
        pts = []
        for r in series(conn, companies, days, "skill", k)["series"]:
            tot = total.get(r["d"])
            share = (round(100.0 * r["level"] / tot, 2)
                     if tot and r["level"] is not None else None)
            base = tot_idx.get(r["d"])
            m = mentions.get(r["d"])
            ms = (round(100.0 * r["level"] / m, 3) if m and r["level"] is not None else None)
            pts.append({"d": r["d"], "index": r["index"], "level": r["level"], "share_pct": share,
                        "mention_share_pct": ms,
                        "relative_index": (round(100.0 * r["index"] / base, 2) if base else None),
                        "coverage_steps": r["coverage_steps"], "new_boards": r["new_boards"]})
        seen = [p for p in pts if p["level"]]
        if not seen:
            missing.append(k)
            continue
        shares = [p["share_pct"] for p in pts if p["share_pct"] is not None]
        events = sum(1 for p in pts if p["coverage_steps"] or p["new_boards"])
        ms = [p["mention_share_pct"] for p in pts
              if p["mention_share_pct"] and (valid_from is None or p["d"] >= valid_from)]
        share_index = (round(100.0 * ms[-1] / ms[0], 2) if len(ms) > 1 else None)
        out.append({"skill": k, "series": pts, "index_now": pts[-1]["index"],
                    "relative_index_now": pts[-1]["relative_index"],
                    "mention_share_now": ms[-1] if ms else None,
                    "share_index_now": share_index,
                    "event_days": events,
                    "share_now": shares[-1] if shares else None,
                    "share_change_pts": (round(shares[-1] - shares[0], 2) if len(shares) > 1 else None)})
    out.sort(key=lambda r: -(r["share_index_now"] or r["relative_index_now"] or r["index_now"] or 0))
    return {"days": _days(days), "skills": out, "missing": missing,
            "tagging_breaks": breaks, "momentum_valid_from": valid_from or (tot_series[0]["d"] if tot_series else None),
            "method": ("index: chained same-store index of postings mentioning the skill. "
                       "share_pct: mentions over all open roles on the same observed set. "
                       "mention_share_pct / share_index: the skill's mentions over ALL skill mentions "
                       "(first day = 100): a description re-read that raises tagging density "
                       "everywhere cancels out, so this is the momentum reading. It is measured "
                       "from momentum_valid_from, the last day mention density per role jumped "
                       "(tagging_breaks): shares either side of a break are not comparable. "
                       "relative_index: the skill's index over the all-roles index, so a move "
                       "that the whole market shares cancels out. A skill index that jumps while "
                       "the all-roles index is flat can be a tagging change (a re-tag adds "
                       "mentions without adding roles): see retag_days.")
            ,"retag_days": list(RETAG_DAYS)}


_BREAKS_MEMO: dict = {}
BREAKS_TTL = 1800


def _breaks_for(conn, companies: Optional[list], days: int) -> list:
    """Detected tagging breaks plus RETAG_DAYS for a scope, memoised for BREAKS_TTL.

    The detection needs the scope's daily mention total and open-role series: on prod
    (2026-11-13) that is 15 s + 45 s for the whole market, and every skill_trends call
    (each vendor category, each scope) needs the same answer. It only changes when a new
    snapshot lands, so the key includes the newest snapshot date.
    """
    import time as _t
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        newest = cur.fetchone()[0]
    key = (tuple(sorted(companies)) if companies else None, days, newest)
    hit = _BREAKS_MEMO.get(key)
    if hit and _t.time() - hit[0] < BREAKS_TTL:
        return hit[1]
    mentions = _total_mentions(conn, companies, days)
    tot = {r["d"]: r["level"] for r in series(conn, companies, days)["series"]}
    out = sorted(set(tagging_breaks(mentions, tot)) | set(RETAG_DAYS))
    if len(_BREAKS_MEMO) > 256:
        _BREAKS_MEMO.clear()
    _BREAKS_MEMO[key] = (_t.time(), out)
    return out


def skill_trends(conn, days: int = 30, limit: int = 30, min_mentions: int = 30,
                 companies: Optional[list] = None, category: str = "") -> dict:
    """Emerging and declining skills (or, with `category`, vendor share within a category).

    Same-store between two snapshots: employers read on BOTH days, minus the day-window's new
    boards and coverage steps (as in movers). The measure is each skill's share of ALL skill
    mentions (or of the category's mentions), so a description re-read that adds mentions
    everywhere cancels out. The base day is never earlier than the last tagging break
    (`tagging_breaks`): shares either side of a break are not comparable.
    """
    days = min(_days(days), 90)
    limit = max(1, min(int(limit or 30), 200))
    min_mentions = max(1, int(min_mentions or 30))
    members: list = []
    if category:
        from vendors import CATEGORY_MEMBERS
        members = [m.lower() for m in CATEGORY_MEMBERS.get(category, [])]
        if not members:
            raise ValueError(f"Unknown vendor category {category!r}.")
    # Detected density jumps plus the re-tags we know we ran: either makes shares on the two
    # sides incomparable.
    breaks = _breaks_for(conn, companies, days)
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]
        if not d1:
            return {"as_of": None, "emerging": [], "declining": []}
        held_back = None
        while d1.isoformat() in breaks:
            # The newest day starts a new tagging regime: nothing before it compares with
            # it. Step back to the last day that is not itself a break (re-tags can run on
            # consecutive days) rather than show a table of artefacts.
            cur.execute("SELECT MAX(snapshot_date) FROM company_daily WHERE observed AND snapshot_date < %s;", (d1,))
            prev = cur.fetchone()[0]
            if not prev or prev >= d1:
                break
            held_back, d1 = held_back or d1, prev
        floor = max([d1 - _dt.timedelta(days=days)] +
                    [_dt.date.fromisoformat(b) for b in breaks if _dt.date.fromisoformat(b) < d1])
        cur.execute("SELECT MIN(snapshot_date) FROM company_daily WHERE snapshot_date >= %s;", (floor,))
        d0 = cur.fetchone()[0]
        if not d0 or d0 >= d1:
            return {"as_of": d1.isoformat(), "since": None, "emerging": [], "declining": [],
                    "note": "Not enough history since the last tagging change yet."}
        excl = _new_board_companies(conn, d0, d1)
        co = "AND c.company = ANY(%(cos)s)" if companies else ""
        ks = "AND t.k = ANY(%(members)s)" if members else ""
        cur.execute(f"""
            WITH both_ AS (
                SELECT company FROM company_daily WHERE snapshot_date = %(d0)s AND observed
                INTERSECT
                SELECT company FROM company_daily WHERE snapshot_date = %(d1)s AND observed)
            SELECT c.snapshot_date = %(d1)s AS now_, lower(t.k), SUM(t.v::int)
            FROM company_daily c JOIN both_ USING (company),
                 jsonb_each_text(COALESCE(c.by_skill, '{{}}'::jsonb)) t(k, v)
            WHERE c.snapshot_date IN (%(d0)s, %(d1)s) AND t.v ~ '^[0-9]+$'
              AND c.company <> ALL(%(excl)s) {co} {ks}
            GROUP BY 1, 2;
        """, {"d0": d0, "d1": d1, "excl": excl, "cos": companies or [], "members": members})
        then, now = {}, {}
        for is_now, k, n in cur.fetchall():
            (now if is_now else then)[k] = int(n)
        # A skill absent from the same-store set at the base can be new demand, or a word the
        # tagger did not know yet. Only the first counts: the skill must have been tagged
        # SOMEWHERE in the panel on the base day.
        fresh = [k for k in now if not then.get(k)]
        known_then: set = set()
        if fresh:
            cur.execute("""
                SELECT DISTINCT lower(t.k)
                FROM company_daily c, jsonb_object_keys(COALESCE(c.by_skill, '{}'::jsonb)) t(k)
                WHERE c.snapshot_date = %s AND lower(t.k) = ANY(%s);
            """, (d0, fresh))
            known_then = {r[0] for r in cur.fetchall()}
    # Words the tagger learned inside the window are left out of BOTH the rows and the
    # denominator: counted, they shrink every older skill's share (a vocabulary push of a few
    # hundred skills reads as python and go collapsing).
    vocab = {k for k in now if not then.get(k) and k not in known_then}
    now_cmp = {k: v for k, v in now.items() if k not in vocab}
    t0, t1 = sum(then.values()) or 1, sum(now_cmp.values()) or 1
    warning = (f"Tagging changed on {held_back.isoformat()}, so that day does not compare with "
               f"earlier ones yet; showing the last comparable window, ending {d1.isoformat()}."
               if held_back else None)
    rows = []
    for k in set(then) | set(now_cmp):
        a, b = then.get(k, 0), now_cmp.get(k, 0)
        s0, s1 = 100.0 * a / t0, 100.0 * b / t1
        rows.append({"skill": k, "mentions_then": a, "mentions_now": b,
                     "share_then_pct": round(s0, 3), "share_now_pct": round(s1, 3),
                     "share_change_pts": round(s1 - s0, 3),
                     "share_index": round(100.0 * s1 / s0, 1) if s0 else None})
    if category:
        rows.sort(key=lambda r: -r["share_now_pct"])
        return {"as_of": d1.isoformat(), "since": d0.isoformat(), "category": category,
                "vendors": rows, "mentions_then": t0, "mentions_now": t1,
                "vocabulary_added": sorted(vocab),
                "excluded_new_boards": len(excl), "tagging_breaks": breaks, "warning": warning,
                "note": "Share of the category's skill mentions on the same employers on both "
                        "days. Market share of hiring demand, not of revenue."}
    big = [r for r in rows if min(r["mentions_then"], r["mentions_now"]) >= min_mentions]
    emerging = sorted([r for r in big if r["share_change_pts"] > 0],
                      key=lambda r: -(r["share_index"] or 0))[:limit]
    declining = sorted([r for r in big if r["share_change_pts"] < 0],
                       key=lambda r: (r["share_index"] or 0))[:limit]
    fresh_rows = [r for r in rows if r["mentions_then"] == 0 and r["mentions_now"] >= min_mentions]
    new = sorted(fresh_rows, key=lambda r: -r["mentions_now"])[:limit]
    vocabulary_added = sorted(k for k in vocab if now[k] >= min_mentions)
    return {"as_of": d1.isoformat(), "since": d0.isoformat(), "min_mentions": min_mentions,
            "emerging": emerging, "declining": declining, "new": new,
            "vocabulary_added": vocabulary_added,
            "excluded_new_boards": len(excl), "tagging_breaks": breaks, "warning": warning,
            "note": "Share of all skill mentions on employers read on both days (new boards and "
                    "coverage steps left out), measured no earlier than the last tagging change. "
                    "share_index: share now over share then x 100. new: skills these employers "
                    "did not mention at the base but the panel already tagged elsewhere; "
                    "vocabulary_added: skills nobody was tagged with at the base (the tagger "
                    "learned the word); left out of the rows AND the denominator, so they are "
                    "not counted as demand and do not dilute older skills."}


def _ours(conn, companies: list, panel) -> list:
    """Days on which our reading or tagging of these employers changed: no mix event crosses one."""
    import hiring_signals
    days = [_dt.date.fromordinal(d) for co in companies for d in panel.steps(co)]
    days += [_dt.date.fromordinal(d) for co in companies for d in panel.boards.get(co, [])]
    with conn.cursor() as cur:
        cur.execute(PLACE_DAY_SQL)
        places = {hiring_signals.PlaceDay(d.year, d.month, d.day) for d, in cur.fetchall()}
    return sorted(set(days) | {_dt.date.fromisoformat(d) for d in RETAG_DAYS} | places)


def _distinct_titles(conn, companies: list, ev: dict) -> int:
    """How many different titles stand behind a new place: one title posted three times is one role."""
    b, day = ev["basis"], _dt.date.fromisoformat(ev["date"])
    with conn.cursor() as cur:
        cur.execute("""
            SELECT DISTINCT lower(trim(title)), LOWER(TRIM(split_part(COALESCE(location, ''), ',', 1))),
                   COALESCE(NULLIF(location_scope, ''), 'unspecified'), company
            FROM jobs_now WHERE company = ANY(%s) AND scraped_at < %s::date + 1
              AND (is_active OR closed_at >= %s::date OR (closed_at IS NULL AND last_seen_at >= %s::date - 3));
        """, (companies, day, day, day))
        rows = cur.fetchall()
    if b["scope"] == "country":
        return len({t for t, _c, s, _co in rows if s == b["place"]})
    return len({t for t, c, _s, co in rows if c and city_resolver.label(c, co) == b["place"]})


def mix_rows(conn, companies: list, days: int) -> list[dict]:
    """The mix of open roles on each day these employers were read, summed over them, oldest first.
    Places are resolved, so an office typed ten ways is one city."""
    mix: dict = {}
    with conn.cursor() as cur:
        cur.execute("""SELECT snapshot_date, company, by_country, by_city, by_seniority, by_function, by_skill FROM company_daily
                       WHERE company = ANY(%s) AND observed AND snapshot_date >= CURRENT_DATE - %s""",
                    (companies, days))
        for d, co, *cols in cur.fetchall():
            row = mix.setdefault(d.isoformat(), {"d": d.isoformat(), "observed": True,
                                                 "by_country": {}, "by_city": {}, "by_seniority": {},
                                                 "by_function": {}, "by_skill": {}})
            for name, val in zip(("by_country", "by_city", "by_seniority", "by_function", "by_skill"), cols):
                for k, n in (val or {}).items():
                    if name == "by_city":
                        k = city_resolver.label(k, co)
                    row[name][k] = row[name].get(k, 0) + int(n or 0)
    rows = sorted(mix.values(), key=lambda r: r["d"])
    for k in _learned_skills(conn, rows):
        for r in rows:
            r["by_skill"].pop(k, None)
    return rows


def _learned_skills(conn, rows: list, days: int = 35) -> set:
    """Skills the tagger learned inside the window hiring_signals.mix_shift compares (its 28 + 7 days): new to these
    employers and to every employer we read on its first day. Counted, a word we added reads as demand, and it
    shrinks every older skill's share. skill_movers leaves them out the same way."""
    if not rows:
        return set()
    lo = (_dt.date.fromisoformat(rows[-1]["d"]) - _dt.timedelta(days=days)).isoformat()
    window = [r for r in rows if r["d"] > lo]
    fresh = sorted({k for r in window[1:] for k in r["by_skill"]} - set(window[0]["by_skill"]))
    if not fresh:
        return set()
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT t.k FROM company_daily c, jsonb_object_keys(COALESCE(c.by_skill, '{}'::jsonb)) t(k) "
                    "WHERE c.snapshot_date = %s AND t.k = ANY(%s)", (window[0]["d"], fresh))
        return set(fresh) - {r[0] for r in cur.fetchall()}


def signals(conn, companies: list, days: int = 180, ticker: Optional[str] = None) -> dict:
    """Changes, tested weekly events and mix for one entity (hiring_signals.py).

    A listed name (`ticker`) carries the rises, falls and stopped openings that survived the test
    against every other listed name that week. Places are resolved before they are compared, so an
    office typed ten ways is one city."""
    import hiring_signals as hs
    days = max(_days(days), 60)
    u = universe(conn) if ticker else {"day": latest_day(conn)}
    day = u["day"]
    listed = bool(ticker and u.get("groups", {}).get(ticker))
    panel = u["panel"] if listed else load_panel(conn, companies, MAX_DAYS, day)
    mix = mix_rows(conn, companies, days)
    ev = u["weekly"]["events"].get(ticker, []) if listed else []
    out = hs.signals(panel, companies, day, ev, mix,
                     _ours(conn, companies, panel), tested=listed,
                     shared=lambda end, n: shared_moves(conn, end, n)["ratios"])
    kept = []
    for e in out["events"]:
        if e["type"] == "new_geography":
            e["basis"]["distinct_titles"] = _distinct_titles(conn, companies, e)
            if e["basis"]["distinct_titles"] < hs.NEW_GEO_MIN:
                continue
        kept.append(e)
    out.update({"events": kept, "days": days, "companies": len(companies)})
    return out


SPARK_WEEKS = 8
# Constituents an index has by its own name or rules; None where the number is not fixed.
INDEX_SIZE = {"S&P 500": 500, "S&P 400": 400, "S&P 600": 600, "STOXX 600": 600, "Euro Stoxx 50": 50, "FTSE 100": 100, "FTSE 250": 250,
              "DAX": 40, "MDAX": 50, "CAC 40": 40, "ASX 200": 200, "TSX 60": 60, "BEL 20": 20, "OMXS30": 30, "SMI": 20, "AEX": 25,
              "IBEX 35": 35, "OBX": 25, "KOSPI 200": 200, "Nifty 50": 50, "Nifty 100": 100, "Nifty 500": 500,
              "Nifty Midcap 150": 150, "Nifty Smallcap 250": 250, "Nifty Microcap 250": 250, "Nifty Total Market": 750}


def _spark(history: list) -> list:
    """The last weeks as an index (100 at the start) from same-store weekly changes; None where a
    week's change was withheld, so our own changes are gaps and not steps."""
    out, idx = [100.0], 100.0
    for w in history[-SPARK_WEEKS:]:
        if w.get("mark") in (None, "shared_move", "small") and w.get("before"):
            idx *= w["after"] / w["before"]
            out.append(round(idx, 1))
        else:
            out.append(None)
    return out


def index_coverage(conn) -> list[dict]:
    """How much of each index the screen can speak for: `size` by the index's own rules, `listed` in
    our registry with that tag (and its date), `mapped` to an employer we read, `with_roles` today,
    `read` completely at both ends of this week."""
    u = universe(conn)
    rows = {r["name"]: r for r in (u["now"] or {}).get("rows", [])}
    day = u["day"].toordinal() if u["day"] else 0
    out: dict = {}
    for sym, tags in E.INDEX_TAGS.items():
        cos = u["groups"].get(sym, [])
        live = sum((u["panel"].reading(c, day, 14) or (0, 0))[1] for c in cos) if cos else 0
        r = rows.get(sym) or {}
        for t in tags:
            e = out.setdefault(t["index"], {"index": t["index"], "as_of": t["as_of"], "size": INDEX_SIZE.get(t["index"]),
                                            "listed": 0, "mapped": 0, "with_roles": 0, "read": 0})
            e["as_of"] = min(e["as_of"], t["as_of"])
            e["listed"] += 1
            e["mapped"] += bool(cos)
            e["with_roles"] += live > 0
            e["read"] += r.get("mark") in (None, "small", "shared_move") and r.get("before") is not None
    return sorted(out.values(), key=lambda e: (-e["with_roles"], e["index"]))


def screener(conn, days: int = 30, min_roles: int = 10, sector: str = "", country: str = "",
             index: str = "", sort: str = "evidence", limit: int = 50, view: str = "all", q: str = "", page: int = 1) -> dict:
    """One page of the ticker universe, strongest evidence first: this week's change, its test against
    every other name, eight weeks of history, and how each index is covered."""
    import hiring_signals
    t, u = tickers(conn, days), universe(conn)
    out = hiring_signals.screen(t["tickers"], _days(days), int(min_roles), sector or None, country or None,
                                index or None, sort, int(limit), E.INDICES, u["now"], view, q, int(page or 1))
    out["as_of"] = t.get("as_of")
    src = employer_sources(conn) if out["rows"] else {}
    for r in out["rows"]:
        cos = u["groups"].get(r["ticker"], [])
        now = [(u["panel"].reading(c, u["day"].toordinal()) or (0, 0))[1] for c in cos]
        r["spark"] = _spark(u["weekly"]["history"].get(r["ticker"], []))
        r["boards"] = len({b[0] for c in cos for b in src.get(c, ())})
        r["top_employer_share"] = round(max(now) / sum(now), 3) if sum(now) else None
        r["index_tags"] = E.INDEX_TAGS.get(r["ticker"], [])
    if t.get("as_of"):
        out["coverage"] = index_coverage(conn)
        out["sectors"] = sorted({r["sector"] for r in t["tickers"] if r.get("sector")})
        # The scatter: every match, not only this page, as [ticker, change, z, open roles, sector, flagged, net of source].
        pts = hiring_signals.screen(t["tickers"], _days(days), int(min_roles), sector or None, country or None, index or None,
                                    "evidence", 200, E.INDICES, u["now"], view, q)["rows"]
        out["points"] = [[r["ticker"], r["chg_7_pct"], r["z"], r["open_roles"], r.get("sector"), r["unusual"], r["mark"] == "shared_move"]
                         for r in pts if r["chg_7_pct"] is not None]
    return out


def lifecycle(conn, companies: list, days: int = 90) -> dict:
    """How long postings stay open and how often they come back, for one entity.

    Derived from columns `jobs` already has, with no new schema: `scraped_at` is the first
    day we saw a posting, `last_seen_at` the last scrape that still listed it, and an
    inactive row was gone by the next revisit. So time-open is a LOWER bound quantised by the
    scrape cadence (8 hours, longer for boards read adaptively), never an exact fill time.
    A repost is a later row with the same company, title and location that appears within
    30 days of an earlier one closing: the usual ghost-job signature.
    """
    if not companies:
        raise ValueError("lifecycle needs an entity (a ticker as T:NVDA or a company name).")
    days = _days(days)
    with conn.cursor() as cur:
        cur.execute("""
            WITH j AS (
                -- ONE pass over the entity's rows; every later step joins this small set,
                -- never the 1.2M-row table (a correlated lookup per closed row took > 60 s).
                SELECT id, company, lower(title) AS t, lower(COALESCE(location, '')) AS l,
                       scraped_at, last_seen_at, is_active
                FROM jobs_now
                WHERE company = ANY(%(cos)s)
                  AND (last_seen_at >= NOW() - (%(d)s + 30) * INTERVAL '1 day' OR is_active)),
            c AS (
                SELECT *, EXTRACT(EPOCH FROM (last_seen_at - scraped_at)) / 86400.0 AS open_days
                FROM j
                WHERE NOT is_active AND last_seen_at >= NOW() - %(d)s * INTERVAL '1 day'
                  AND last_seen_at >= scraped_at)
            SELECT COUNT(*),
                   PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY open_days),
                   PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY open_days),
                   PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY open_days),
                   COUNT(*) FILTER (WHERE open_days < 14),
                   COUNT(*) FILTER (WHERE open_days < 1),
                   COUNT(*) FILTER (WHERE EXISTS (
                       SELECT 1 FROM j j2
                       WHERE j2.company = c.company AND j2.t = c.t AND j2.l = c.l
                         AND j2.id <> c.id AND j2.scraped_at > c.last_seen_at
                         AND j2.scraped_at <= c.last_seen_at + INTERVAL '30 days'))
            FROM c;
        """, {"cos": companies, "d": days})
        n, med, p25, p75, fast, same_day, reposted = cur.fetchone()
        cur.execute("""
            SELECT COUNT(*),
                   PERCENTILE_CONT(0.5) WITHIN GROUP
                       (ORDER BY EXTRACT(EPOCH FROM (NOW() - scraped_at)) / 86400.0),
                   COUNT(*) FILTER (WHERE scraped_at < NOW() - INTERVAL '60 days')
            FROM jobs WHERE company = ANY(%s) AND is_active;
        """, (companies,))
        na, age_med, old = cur.fetchone()

    def r1(v):
        return round(float(v), 1) if v is not None else None
    return {"days": days, "companies": len(companies),
            "closed": {"n": int(n or 0), "median_days_open": r1(med), "p25_days_open": r1(p25),
                       "p75_days_open": r1(p75),
                       "share_closed_within_14d": (round(fast / n, 3) if n else None),
                       "share_closed_same_day": (round(same_day / n, 3) if n else None),
                       "repost_rate": (round(reposted / n, 3) if n else None)},
            "open": {"n": int(na or 0), "median_age_days": r1(age_med),
                     "share_older_than_60d": (round(old / na, 3) if na else None)},
            "method": ("Closed postings only, last seen within the window. Time open is last_seen_at "
                       "minus first seen: a lower bound, quantised by scrape cadence. A repost is "
                       "the same company, title and location reappearing within 30 days of a "
                       "close. Neither is a measured time-to-fill. A high share_closed_same_day "
                       "means the employer's feed rotates or is truncated (rows appear and vanish "
                       "between reads), so the durations say nothing about hiring speed.")}


def compare(conn, keys: list[str], days: int = 30, dim: Optional[str] = None, key: str = "") -> dict:
    """Same-store series for up to MAX_ENTITIES entities, plus each one's current mix."""
    keys = [k for k in keys if k.strip()][:MAX_ENTITIES]
    if not keys:
        raise ValueError("Give at least one entity (a ticker as T:NVDA or a company name).")
    ents, missing = [], []
    for k in keys:
        try:
            e = resolve_entity(conn, k)
        except LookupError as ex:
            missing.append({"key": k, "error": str(ex)})
            continue
        e["series"] = series(conn, e["companies"], days, dim, key)["series"]
        e["mix"] = mix(conn, e["companies"])
        e["companies_n"] = len(e.pop("companies"))
        ents.append(e)
    return {"days": _days(days), "dim": dim or "total", "key": key, "entities": ents,
            "missing": missing}


def mix(conn, companies: list) -> dict:
    """Latest snapshot's function / seniority / country / visa mix as counts and shares, so
    employers of different size compare on emphasis, not scale."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT open_roles, by_function, by_seniority, by_country, by_visa
            FROM company_daily
            WHERE company = ANY(%s)
              AND snapshot_date = (SELECT MAX(snapshot_date) FROM company_daily WHERE company = ANY(%s));
        """, (companies, companies))
        rows = cur.fetchall()
    total = sum(r[0] or 0 for r in rows)
    out: dict[str, Any] = {"open_roles": total}
    for i, name in enumerate(("function", "seniority", "country", "visa"), start=1):
        agg: dict[str, int] = {}
        for r in rows:
            for k, v in (r[i] or {}).items():
                agg[k] = agg.get(k, 0) + int(v or 0)
        out[name] = dict(sorted(agg.items(), key=lambda kv: -kv[1])[:15])
        out[name + "_pct"] = {k: round(100.0 * v / total, 1) for k, v in out[name].items()} if total else {}
    return out


# --------------------------------------------------------------------------------------
# Movers: sudden surges and declines, by company, ticker or the whole market
# --------------------------------------------------------------------------------------

# Location strings that are not places. "Remote" is a real row here; a new-place event is stricter
# and drops it too (hiring_signals.JUNK_PLACE_RE).
_JUNK_KEY_RE = city_resolver.NOT_A_PLACE


def coverage_flags(conn, companies: list, since) -> dict:
    """Why a company's change may be OUR coverage rather than THEIR hiring.

    new_board  most of its live roles come from a board whose first posting we read on or
               after `since` (a board we just added or repaired): a jump from 3 to 3,366 is
               a new source, not a hiring spree.
    failing    one of its boards failed its last run, so a drop may be a read failure.
    """
    companies = [c for c in dict.fromkeys(companies) if c][:400]
    if not companies:
        return {}
    with conn.cursor() as cur:
        cur.execute("""
            WITH t AS (SELECT DISTINCT target_id FROM jobs
                       WHERE is_active AND company = ANY(%(cos)s) AND target_id IS NOT NULL),
                 f AS (SELECT j.target_id, MIN(j.scraped_at) AS first_seen
                       FROM jobs j WHERE j.target_id IN (SELECT target_id FROM t) GROUP BY 1)
            SELECT j.company,
                   COUNT(*) FILTER (WHERE f.first_seen >= %(since)s) AS new_roles,
                   COUNT(*) AS roles,
                   BOOL_OR(COALESCE(h.consecutive_failures, 0) > 0) AS failing
            FROM jobs j JOIN f USING (target_id)
            LEFT JOIN target_health h ON h.target_id = j.target_id
            WHERE j.is_active AND j.company = ANY(%(cos)s)
            GROUP BY 1;
        """, {"cos": companies, "since": since})
        out = {}
        for co, new_roles, roles, failing in cur.fetchall():
            if roles and new_roles / roles > 0.5:
                out[co] = "new_board"
            elif failing:
                out[co] = "failing"
        cur.execute(f"""
            SELECT DISTINCT cu.company
            FROM company_daily cu JOIN company_daily p
              ON p.company = cu.company AND p.snapshot_date = cu.snapshot_date - 1
            WHERE cu.company = ANY(%(cos)s) AND cu.snapshot_date > %(since)s
              AND cu.observed AND p.observed
              AND NOT EXISTS (SELECT 1 FROM panel_steps ps WHERE ps.company = cu.company
                              AND ps.snapshot_date = cu.snapshot_date AND ps.status = 'employer')
              AND ((cu.open_roles >= 2 * p.open_roles AND cu.open_roles - p.open_roles >= {STEP_MIN})
                OR (cu.open_roles * 2 <= p.open_roles AND p.open_roles - cu.open_roles >= {STEP_MIN})
                OR (cu.open_roles * 2 >= 3 * p.open_roles AND cu.open_roles - p.open_roles >= {BIG_STEP_MIN})
                OR (cu.open_roles * 3 <= 2 * p.open_roles AND p.open_roles - cu.open_roles >= {BIG_STEP_MIN}));
        """, {"cos": companies, "since": since})
        for (co,) in cur.fetchall():
            if out.get(co) != "new_board":
                out[co] = "coverage_step"
    return out


_NB_CACHE: dict = {}
_NB_LOCK = threading.Lock()
NEW_BOARD_TTL = 1800


def _new_board_companies(conn, d0, d1) -> list:
    """Memoised for NEW_BOARD_TTL. It is a pure function of two snapshot dates, yet every
    series/movers/sectors/tickers/compare/geography read re-ran it (a company_daily self-join
    plus a scan of `jobs` by company list, seconds each): on 2026-12-09 several copies of the
    same statement were in flight at once and held Postgres near 190% CPU."""
    key = (d0, d1)
    now = time.time()
    with _NB_LOCK:
        hit = _NB_CACHE.get(key)
        if hit and now - hit[0] < NEW_BOARD_TTL:
            return list(hit[1])
        lock = _NB_LOCKS.setdefault(key, threading.Lock())
    with lock:                                  # one computation per key; the others wait for it
        with _NB_LOCK:
            hit = _NB_CACHE.get(key)
            if hit and time.time() - hit[0] < NEW_BOARD_TTL:
                return list(hit[1])
        out = _new_board_companies_uncached(conn, d0, d1)
        with _NB_LOCK:
            _NB_CACHE[key] = (time.time(), out)
            while len(_NB_CACHE) > 64:
                _NB_CACHE.pop(next(iter(_NB_CACHE)))
        return list(out)


_NB_LOCKS: dict = {}


def _new_board_companies_uncached(conn, d0, d1) -> list:
    """Companies whose total moved enough to matter AND whose move is a new source. Their
    rows are left out of market-wide sums so one added board cannot fake a country surge."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT a.company FROM company_daily a JOIN company_daily b USING (company)
            WHERE a.snapshot_date = %s AND b.snapshot_date = %s AND a.observed AND b.observed
              AND a.open_roles - b.open_roles >= 30 AND a.open_roles >= 2 * b.open_roles
            ORDER BY a.open_roles - b.open_roles DESC LIMIT 400;
        """, (d1, d0))
        cands = [r[0] for r in cur.fetchall()]
    with conn.cursor() as cur:
        cur.execute("""
            SELECT a.company FROM company_daily a JOIN company_daily b USING (company)
            WHERE a.snapshot_date = %s AND b.snapshot_date = %s AND a.observed AND b.observed
              AND b.open_roles - a.open_roles >= 30 AND a.open_roles * 2 <= b.open_roles
            ORDER BY b.open_roles - a.open_roles DESC LIMIT 400;
        """, (d1, d0))
        cands += [r[0] for r in cur.fetchall()]
    flags = coverage_flags(conn, cands, d0)
    out = [c for c, why in flags.items() if why in ("new_board", "coverage_step")]
    # Every employer we read differently inside the window, whatever its size: a board that
    # completes a little more each run after its reader changed never doubles.
    out += [co for co, ds in _reader_change_days(conn).items() if any(d0 < d <= d1 for d in ds)]
    return list(dict.fromkeys(out))


def movers(conn, kind: str = "total", days: int = 7, group: str = "company", min_base: int = 10,
           limit: int = 25, companies: Optional[list] = None, key: str = "",
           include_coverage: bool = False) -> dict:
    """Largest same-store changes between the latest snapshot and the one `days` before.

    kind   total | function | seniority | country | city | skill | visa
    group  company | ticker | sector | industry | market (market sums every company per key:
           "which countries surged", independent of who drove it; sector/industry sum the
           employers classified into each, sourced and inferred alike)
    Ranked by a Poisson-style score (delta / sqrt(base + 1)) so a move from 2 to 6 does not
    outrank one from 400 to 520; the percentage is returned alongside.
    """
    days = max(1, min(int(days or 7), MAX_DAYS))
    min_base = max(1, min(int(min_base or 10), 100000))
    limit = max(1, min(int(limit or 25), 200))
    col = _dim(kind)
    if group not in ("company", "ticker", "sector", "industry", "cap_band", "employee_band",
                     "funding_stage", "market"):
        raise ValueError("group must be company, ticker, sector, industry, cap_band, "
                         "employee_band, funding_stage or market")
    if group == "market" and not col:
        raise ValueError("market movers need a dimension (country, city, function, ...)")
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]
        cur.execute("SELECT MAX(snapshot_date) FROM company_daily WHERE observed AND snapshot_date <= %s::date - %s;",
                    (d1, days))
        d0 = cur.fetchone()[0] if d1 else None
        if not d1 or not d0:
            return {"as_of": d1.isoformat() if d1 else None, "since": None, "surges": [],
                    "declines": [], "note": "Not enough snapshot history yet for this window."}
        co_filter = "AND company = ANY(%(cos)s)" if companies else ""
        excl = [] if include_coverage else _new_board_companies(conn, d0, d1)
        if excl:
            co_filter += " AND company <> ALL(%(excl)s)"
        p = {"d1": d1, "d0": d0, "cos": companies or [], "key": key, "excl": excl}
        per_company = kind == "city" and group == "market"
        gsel = {"company": "m.company AS g", "ticker": "e.ticker AS g",
                "sector": "e.sector AS g", "industry": "e.industry AS g",
                "cap_band": "e.cap_band AS g", "employee_band": "e.employee_band AS g",
                "funding_stage": "e.funding_stage AS g", "market": "'market' AS g"}["company" if per_company else group]
        gjoin = (f"JOIN company_entities e ON e.raw_company = m.company AND e.{group} IS NOT NULL"
                 if group in ("ticker", "sector", "industry", "cap_band", "employee_band",
                              "funding_stage") else "")
        if not col:
            sql = f"""
                WITH a AS (SELECT company, open_roles n FROM company_daily
                           WHERE snapshot_date = %(d1)s AND observed AND {WHOLE_READ} {co_filter}),
                     b AS (SELECT company, open_roles n FROM company_daily
                           WHERE snapshot_date = %(d0)s AND observed AND {WHOLE_READ} {co_filter}),
                     m AS (SELECT a.company, b.n AS before, a.n AS after FROM a JOIN b USING (company))
                SELECT {gsel}, 'total' AS k, SUM(m.before) AS before, SUM(m.after) AS after
                FROM m {gjoin} GROUP BY 1, 2;
            """
        else:
            kf = "WHERE k = %(key)s" if key else ""
            sql = f"""
                WITH a AS (SELECT company, {col} j FROM company_daily
                           WHERE snapshot_date = %(d1)s AND observed AND {WHOLE_READ} {co_filter}),
                     b AS (SELECT company, {col} j FROM company_daily
                           WHERE snapshot_date = %(d0)s AND observed AND {WHOLE_READ} {co_filter}),
                     bo AS (SELECT a.company, a.j AS ja, b.j AS jb FROM a JOIN b USING (company)),
                     ka AS (SELECT company, k, v::int AS n FROM bo, jsonb_each_text(COALESCE(ja, '{{}}'::jsonb)) e(k, v)),
                     kb AS (SELECT company, k, v::int AS n FROM bo, jsonb_each_text(COALESCE(jb, '{{}}'::jsonb)) e(k, v)),
                     m0 AS (SELECT COALESCE(ka.company, kb.company) AS company, COALESCE(ka.k, kb.k) AS k,
                                   COALESCE(kb.n, 0) AS before, COALESCE(ka.n, 0) AS after
                            FROM ka FULL JOIN kb ON ka.company = kb.company AND ka.k = kb.k),
                     m AS (SELECT * FROM m0 {kf})
                SELECT {gsel}, m.k, SUM(m.before) AS before, SUM(m.after) AS after
                FROM m {gjoin} GROUP BY 1, 2;
            """
        cur.execute(sql, p)
        rows = cur.fetchall()
    if kind == "city":
        # One office typed ten ways is one city: "london - the river building hq (remote)"
        # and "london - tower place west" are London, "greater seattle area; denver" is
        # Seattle (first location, never double counted). city_resolver.py has the rules.
        merged: dict = {}
        for g, k, before, after in rows:
            # Market rows were fetched per company so a key can be read in its employer's
            # context (a name that is Queenstown, NZ for one and Queenstown, MD for another).
            lab = city_resolver.label(k, g if per_company else None)
            acc = merged.setdefault(("market" if per_company else g, lab), [0, 0])
            acc[0] += int(before or 0)
            acc[1] += int(after or 0)
        rows = [(g, k, b, a) for (g, k), (b, a) in merged.items()]
    scored = []
    for g, k, before, after in rows:
        before, after = int(before or 0), int(after or 0)
        if max(before, after) < min_base or before == after or g is None:
            continue
        if kind in ("city", "country") and _JUNK_KEY_RE.match((k or "").strip()):
            continue
        delta = after - before
        scored.append({"group": g, "key": k, "before": before, "after": after, "delta": delta,
                       "pct": _pct(before, after) if before else None,
                       "new": before == 0, "gone": after == 0,
                       "score": round(delta / math.sqrt(before + 1), 2)})
    # A key going from nothing to something (or the reverse) is listed on its own: ranked
    # with the rest, a reclassified country with 40 roles outranks a real 10% move in the US.
    appeared = sorted([r for r in scored if r["new"]], key=lambda r: -r["after"])[:limit]
    disappeared = sorted([r for r in scored if r["gone"]], key=lambda r: -r["before"])[:limit]
    ranked = [r for r in scored if not r["new"] and not r["gone"]]
    surges = sorted([r for r in ranked if r["delta"] > 0], key=lambda r: -r["score"])[:limit * 2]
    declines = sorted([r for r in ranked if r["delta"] < 0], key=lambda r: r["score"])[:limit * 2]
    held_back: dict = {}
    if group in ("company", "ticker") and not col and (surges or declines):
        held_back, (surges, declines) = _confirm_movers(conn, surges + declines, group, d1, days, companies, include_coverage)
    elif group in ("company", "ticker") and (surges or declines):
        groups = {r["group"] for r in surges + declines}
        if group == "ticker":
            with conn.cursor() as cur:
                cur.execute("SELECT upper(ticker), raw_company FROM company_entities "
                            "WHERE upper(ticker) = ANY(%s);", ([str(g).upper() for g in groups],))
                by_t: dict = {}
                for tk, co in cur.fetchall():
                    by_t.setdefault(tk, []).append(co)
            flags = coverage_flags(conn, [c for cs in by_t.values() for c in cs], d0)
            gflag = {tk: next((flags[c] for c in cs if c in flags), None) for tk, cs in by_t.items()}
        else:
            gflag = coverage_flags(conn, list(groups), d0)
        for r in surges + declines:
            r["flag"] = gflag.get(str(r["group"]).upper() if group == "ticker" else r["group"])
        if not include_coverage:
            surges = [r for r in surges if r.get("flag") not in ("new_board", "coverage_step")]
            declines = [r for r in declines if r.get("flag") not in ("new_board", "coverage_step")]
    return {"as_of": d1.isoformat(), "since": d0.isoformat(), "kind": kind, "group": group,
            "min_base": min_base, "surges": surges[:limit], "declines": declines[:limit],
            "appeared": appeared, "disappeared": disappeared,
            "excluded_new_boards": len(excl),
            # Employers whose change is ours, not theirs, and sources that moved as one.
            "held_back": {**held_back, "our_change": held_back.get("our_change", 0) + len(excl)},
            "shared_moves": ([{"source": source_label(conn, k), **v} for k, v in shared_moves(conn, d1, days)["groups"].items()]
                             if group in ("company", "ticker") else []),
            "note": ("Same-store: only employers observed on both dates. Moves that come from "
                     "a board we added or repaired inside the window are left out (flag "
                     "new_board); 'failing' marks an employer whose board failed its last "
                     "read. Ranked by delta / sqrt(before + 1).")}


def _confirm_movers(conn, rows: list, group: str, day, days: int, only: Optional[list], show_held: bool) -> tuple:
    """The ranked candidates restated with hiring_signals.change, so a mover shows the number the
    Screener, Signals and the watchlist show for the same name and dates. A withheld change is
    dropped, or kept with its reason as `flag` when the caller asked to see coverage events."""
    import hiring_signals as hs
    names = [r["group"] for r in rows]
    if group == "ticker":
        with conn.cursor() as cur:
            cur.execute("SELECT upper(ticker), raw_company FROM company_entities WHERE upper(ticker) = ANY(%s) ORDER BY 1, 2",
                        ([str(n).upper() for n in names],))
            of: dict = {}
            for t, co in cur.fetchall():
                if not only or co in only:
                    of.setdefault(t, []).append(co)
        of = {n: of.get(str(n).upper(), []) for n in names}
    else:
        of = {n: [n] for n in names}
    panel = load_panel(conn, sorted({c for cs in of.values() for c in cs}), days, day)
    ratios = shared_moves(conn, day, days)["ratios"]
    out, left = [], {}
    for r in rows:
        c = hs.change(panel, of[r["group"]], day, days, shared=ratios)
        held = c["mark"] not in (None, "small", "shared_move")
        if held:
            left[c["mark"]] = left.get(c["mark"], 0) + 1
            if not show_held:
                continue
        r = dict(r, flag=c["mark"] if held else None, mark=c["mark"], employers=c["employers"], cover=c["cover"])
        if c["before"] is not None:
            net = c["after"] - (c["expected"] if c["mark"] == "shared_move" else c["before"])
            if c["mark"] == "shared_move" and abs(net) < hs.MIN_MOVE:
                left["shared_move"] = left.get("shared_move", 0) + 1
                continue                    # it moved with its source, which is reported once
            r.update(before=c["before"], after=c["after"], delta=c["net"], pct=c["chg_pct"],
                     score=round(net / math.sqrt(c["before"] + 1), 2))
        if r["delta"]:
            out.append(r)
    return left, (sorted((r for r in out if r["delta"] > 0), key=lambda r: -r["score"]),
            sorted((r for r in out if r["delta"] < 0), key=lambda r: r["score"]))


def geography(conn, companies: Optional[list] = None, days: int = 30, level: str = "country") -> dict:
    """Where an entity (or the market) hires now, what changed, and which locations are new."""
    kind = "city" if level == "city" else "country"
    m = movers(conn, kind=kind, days=days, group="market", min_base=1, limit=200,
               companies=companies)
    rows = m.get("surges", []) + m.get("declines", []) + m.get("appeared", []) + m.get("disappeared", [])
    return {"as_of": m.get("as_of"), "since": m.get("since"), "level": kind,
            "rows": sorted(rows, key=lambda r: -r["after"])[:150],
            "new_locations": [r for r in rows if r["new"]][:40],
            "exited_locations": [r for r in rows if r["gone"]][:40]}


# --------------------------------------------------------------------------------------
# Visa and labour signals
# --------------------------------------------------------------------------------------

_VISA_GROUPS = {
    "country": "COALESCE(NULLIF(j.location_scope, ''), 'unspecified')",
    "company": "j.company",
    "ticker": "e.ticker",
    "function": "split_part(COALESCE(NULLIF(j.category_path, ''), 'unclassified'), '/', 1)",
}


def visa(conn, group: str = "country", country: str = "", min_roles: int = 50, limit: int = 60,
         companies: Optional[list] = None) -> dict:
    """Where sponsorship is STATED, refused, or only inferred, from live postings.

    Stated yes / stated no come from the posting text; `likely` is the inference in
    inference.py and is reported separately, never added to the stated count.
    """
    g = _VISA_GROUPS.get(group)
    if not g:
        raise ValueError("group must be one of: " + ", ".join(_VISA_GROUPS))
    min_roles = max(1, min(int(min_roles or 50), 100000))
    limit = max(1, min(int(limit or 60), 500))
    join = ("JOIN company_entities e ON e.raw_company = j.company AND e.ticker IS NOT NULL"
            if group == "ticker" else "")
    where = ["j.is_active"]
    args: list[Any] = []
    if country:
        where.append("j.location_scope = %s")
        args.append(country)
    if companies:
        where.append("j.company = ANY(%s)")
        args.append(companies)
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT {g} AS g, COUNT(*) AS roles,
                   COUNT(*) FILTER (WHERE j.visa_supported IS TRUE)  AS stated_yes,
                   COUNT(*) FILTER (WHERE j.visa_supported IS FALSE) AS stated_no,
                   COUNT(*) FILTER (WHERE j.visa_supported IS NULL AND j.visa_likelihood >= 0.5) AS likely
            FROM jobs j {join}
            WHERE {' AND '.join(where)}
            GROUP BY 1 HAVING COUNT(*) >= %s
            ORDER BY COUNT(*) FILTER (WHERE j.visa_supported IS TRUE) DESC, COUNT(*) DESC
            LIMIT %s;
        """, args + [min_roles, limit])
        rows = _rows(cur)
    for r in rows:
        n = r["roles"] or 1
        r["stated_yes_pct"] = round(100.0 * r["stated_yes"] / n, 2)
        r["stated_no_pct"] = round(100.0 * r["stated_no"] / n, 2)
        r["likely_pct"] = round(100.0 * r["likely"] / n, 2)
    return {"group": group, "country": country, "rows": rows,
            "note": ("Stated = the posting says so. Likely = inferred from employer history "
                     "and role, never counted as stated. The daily panel records stated "
                     "sponsorship from 2026-10-15, so trends build from then.")}


def visa_series(conn, companies: Optional[list] = None, country: str = "", days: int = 60) -> dict:
    """Stated-sponsorship share over time from the daily panel (accrues from 2026-10-15)."""
    days = _days(days, 60)
    co_filter = "AND company = ANY(%(cos)s)" if companies else ""
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]                     # a day still being read is not a point yet
        co_filter += " AND snapshot_date <= %(d1)s" if d1 else ""
        if country:
            cur.execute(f"""
                SELECT snapshot_date AS d,
                       SUM(COALESCE((by_country_visa ->> %(c)s)::int, 0)) AS stated_yes,
                       SUM(COALESCE((by_country ->> %(c)s)::int, 0)) AS roles
                FROM company_daily
                WHERE snapshot_date >= CURRENT_DATE - %(days)s AND observed
                  AND by_country_visa IS NOT NULL {co_filter}
                GROUP BY 1 ORDER BY 1;
            """, {"c": country, "days": days, "cos": companies or [], "d1": d1})
        else:
            cur.execute(f"""
                SELECT snapshot_date AS d,
                       SUM(COALESCE((by_visa ->> 'stated_yes')::int, 0)) AS stated_yes,
                       SUM(COALESCE((by_visa ->> 'stated_no')::int, 0)) AS stated_no,
                       SUM(open_roles) AS roles
                FROM company_daily
                WHERE snapshot_date >= CURRENT_DATE - %(days)s AND observed
                  AND by_visa IS NOT NULL {co_filter}
                GROUP BY 1 ORDER BY 1;
            """, {"days": days, "cos": companies or [], "d1": d1})
        rows = _rows(cur)
    for r in rows:
        r["stated_yes_pct"] = round(100.0 * (r["stated_yes"] or 0) / r["roles"], 2) if r["roles"] else None
    seen = {str(r["d"])[:10] for r in rows}
    retags = [d for d in VISA_RETAG_DAYS if rows and str(rows[0]["d"])[:10] < d <= max(seen)]
    return {"country": country, "series": rows, "retag_days": retags, "valid_from": retags[-1] if retags else None,
            "note": ("Visa tagging changed on " + retags[-1] + ", so the line starts there; earlier days used "
                     "different rules and are not comparable.") if retags else ""}


# --------------------------------------------------------------------------------------
# Visa structural breaks (#78 item 6): did the stated-sponsorship share shift, and when?
# --------------------------------------------------------------------------------------
VISA_PANEL_START = "2026-10-15"   # by_visa / by_country_visa accrue from this snapshot
BREAK_MIN_SEG = 7                 # days each side of a candidate break (one weekly cycle)
BREAK_REPS = 499                  # bootstrap replications for a p-value


def _sup_f(y: list, ks) -> tuple:
    """(F, k, mean before, mean after) for the best single mean shift among indices ks."""
    n = len(y)
    ybar = sum(y) / n
    ssr0 = sum((v - ybar) ** 2 for v in y)
    pre = [0.0]
    for v in y:
        pre.append(pre[-1] + v)
    best = (-1.0, ks[0], ybar, ybar)
    for k in ks:
        a, b = pre[k] / k, (pre[n] - pre[k]) / (n - k)
        gain = k * (a - ybar) ** 2 + (n - k) * (b - ybar) ** 2
        ssr1 = ssr0 - gain
        # floored, never inf: a flat or perfectly stepped share would otherwise put Infinity in
        # the JSON, which the browser cannot parse, and the whole Visa breaks table went empty
        f = gain * (n - 2) / max(ssr1, 1e-12)
        if f > best[0]:
            best = (f, k, a, b)
    return best


def mean_shift_break(y: list, at: Optional[int] = None, reps: int = BREAK_REPS) -> Optional[dict]:
    """The single most likely level shift in y (sup-F over trimmed dates), or the Chow test
    at index `at`, with a p-value from an AR(1) sieve bootstrap under 'no break'.

    Daily panel shares are strongly autocorrelated (a posting stays up for weeks). Textbook
    critical values, even with a Newey-West variance, call most persistent wiggles a break
    at n of about 45 (14 of 20 in tests/test_visa_breaks.py); simulating the null from the
    series' own persistence does not. None when the series is too short to test."""
    n = len(y)
    lo = max(BREAK_MIN_SEG, int(math.ceil(0.15 * n)))
    if n < 2 * lo:
        return None
    if at is not None and not lo <= at <= n - lo:
        return None
    ks = [at] if at is not None else list(range(lo, n - lo + 1))
    f, k, before, after = _sup_f(y, ks)
    ybar = sum(y) / n
    e = [v - ybar for v in y]
    den = sum(v * v for v in e[:-1])
    rho = max(-0.98, min(0.98, sum(e[t] * e[t - 1] for t in range(1, n)) / den)) if den else 0.0
    innov = [e[t] - rho * e[t - 1] for t in range(1, n)]
    mu = sum(innov) / len(innov)
    innov = [v - mu for v in innov]
    rng = random.Random(n * 1000003 + int(abs(ybar) * 1000))   # deterministic per series
    hits = 0
    for _ in range(reps):
        x, sim = 0.0, []
        for t in range(n + 50):
            x = rho * x + innov[rng.randrange(len(innov))]
            if t >= 50:
                sim.append(x)
        if _sup_f(sim, ks)[0] >= f:
            hits += 1
    p = (hits + 1) / (reps + 1)
    sig = "1%" if p <= 0.01 else "5%" if p <= 0.05 else "10%" if p <= 0.10 else None
    return {"index": k, "f_stat": round(f, 2), "p_value": round(p, 3), "rho": round(rho, 2),
            "before": round(before, 3), "after": round(after, 3),
            "shift_pp": round(after - before, 3), "significance": sig}


# Visa breaks against our own coverage. A day is a coverage event when the panel moved for a
# reason of ours: far more boards than usual first read, far more employers than usual
# doubling or halving (a board repaired or truncated), or a tagging break. "Far more" is twice
# the window's median, with a floor: some boards are added almost every day.
COVERAGE_NEAR_DAYS = 2
COVERAGE_MIN_BOARDS = 100
COVERAGE_MIN_STEPS = 20
_COVERAGE_MEMO: dict = {}
COVERAGE_TTL = 6 * 3600


def coverage_event_days(points: list, tag_days) -> tuple[list, dict]:
    """([{d, new_boards, coverage_steps, kinds}], typical per day) from the market series."""
    typical, floor = {}, {"new_boards": COVERAGE_MIN_BOARDS, "coverage_steps": COVERAGE_MIN_STEPS}
    for k in floor:
        v = sorted(p.get(k) or 0 for p in points)
        typical[k] = v[len(v) // 2] if v else 0
    tags = {str(d)[:10] for d in tag_days}
    out = {}
    for p in points:
        d = str(p["d"])[:10]
        kinds = [k for k in floor if (p.get(k) or 0) >= max(floor[k], 2 * typical[k])]
        if kinds or d in tags:
            out[d] = {"d": d, "new_boards": p.get("new_boards") or 0,
                      "coverage_steps": p.get("coverage_steps") or 0,
                      "kinds": kinds + (["tagging"] if d in tags else [])}
    for d in tags - set(out):                      # a re-tag day the panel has no row for
        out[d] = {"d": d, "new_boards": 0, "coverage_steps": 0, "kinds": ["tagging"]}
    return [out[d] for d in sorted(out)], typical


def overlay_coverage(rows: list, events: list, near: int = COVERAGE_NEAR_DAYS) -> None:
    """Adds `coverage` to each break row: the coverage events within `near` days of it."""
    for r in rows:
        b = _dt.date.fromisoformat(r["break_date"])
        hit = [e for e in events if abs((_dt.date.fromisoformat(e["d"]) - b).days) <= near]
        r["coverage"] = {"coincides": bool(hit), "events": hit}


def market_coverage_events(conn) -> tuple[list, dict]:
    """Panel-wide coverage event days, memoised per newest snapshot: the market series and
    mention total behind it take about a minute on prod, so the warm loop pays for it."""
    import time as _t
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        newest = cur.fetchone()[0]
    hit = _COVERAGE_MEMO.get(newest)
    if hit and _t.time() - hit[0] < COVERAGE_TTL:
        return hit[1]
    days = 90                                      # the same cap as skill_trends: jsonb is expanded
    pts = series(conn, None, days)["series"]
    tags = tagging_breaks(_total_mentions(conn, None, days), {p["d"]: p["level"] for p in pts})
    out = coverage_event_days(pts, set(tags) | set(RETAG_DAYS) | set(VISA_RETAG_DAYS))
    _COVERAGE_MEMO.clear()
    _COVERAGE_MEMO[newest] = (_t.time(), out)
    return out


def visa_breaks(conn, country: str = "", companies: Optional[list] = None, days: int = 120,
                min_roles: int = 200, at: str = "", limit: int = 40) -> dict:
    """Structural breaks in the STATED sponsorship share, per country (or one country, or
    the market when country='*'). Same-store: only employers observed on at least 90% of
    the window's days, minus boards we added or repaired inside it, so a new board cannot
    read as a policy shift. Stated only (by_visa / by_country_visa); inferred likelihood is
    never mixed in. `at=YYYY-MM-DD` tests a known policy date instead of searching."""
    days = _days(days, 120)
    min_roles = max(1, int(min_roles or 200))
    with conn.cursor() as cur:
        cur.execute(LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]
        if not d1:
            return {"as_of": None, "rows": []}
        d0 = max(d1 - _dt.timedelta(days=days), _dt.date.fromisoformat(VISA_PANEL_START))
        cur.execute("SELECT COUNT(DISTINCT snapshot_date) FROM company_daily "
                    "WHERE snapshot_date BETWEEN %s AND %s;", (d0, d1))
        ndays = cur.fetchone()[0] or 0
        co_filter = "AND company = ANY(%(cos)s)" if companies else ""
        cur.execute(f"""
            SELECT company FROM company_daily
            WHERE snapshot_date BETWEEN %(d0)s AND %(d1)s AND by_visa IS NOT NULL {co_filter}
            GROUP BY company HAVING COUNT(*) FILTER (WHERE observed) >= 0.9 * %(n)s;
        """, {"d0": d0, "d1": d1, "n": ndays, "cos": companies or []})
        stable = [r[0] for r in cur.fetchall()]
    excl = set(_new_board_companies(conn, d0, d1))
    stable = [c for c in stable if c not in excl]
    p = {"d0": d0, "d1": d1, "cos": stable, "c": country}
    with conn.cursor() as cur:
        if country == "*":
            cur.execute("""
                SELECT '*' AS k, snapshot_date AS d,
                       SUM(COALESCE((by_visa ->> 'stated_yes')::int, 0)) AS yes, SUM(open_roles) AS roles
                FROM company_daily
                WHERE snapshot_date BETWEEN %(d0)s AND %(d1)s AND observed AND company = ANY(%(cos)s)
                GROUP BY 1, 2 ORDER BY 1, 2;""", p)
        else:
            one = "AND r.key = %(c)s" if country else ""
            cur.execute(f"""
                SELECT r.key AS k, c.snapshot_date AS d,
                       SUM(COALESCE((c.by_country_visa ->> r.key)::int, 0)) AS yes,
                       SUM(r.value::int) AS roles
                FROM company_daily c, jsonb_each_text(c.by_country) r
                WHERE c.snapshot_date BETWEEN %(d0)s AND %(d1)s AND c.observed
                  AND c.by_country_visa IS NOT NULL AND c.company = ANY(%(cos)s) {one}
                GROUP BY 1, 2 ORDER BY 1, 2;""", p)
        raw = cur.fetchall()
    series: dict = {}
    for k, d, yes, roles in raw:
        series.setdefault(k, []).append((d, yes or 0, roles or 0))
    at_d = _dt.date.fromisoformat(at) if at else None
    rows = []
    for k, pts in series.items():
        if len(pts) < 2 or sum(r for _, _, r in pts) / len(pts) < min_roles:
            continue
        y = [100.0 * yes / roles if roles else 0.0 for _, yes, roles in pts]
        idx = next((i for i, (d, _, _) in enumerate(pts) if d >= at_d), None) if at_d else None
        if at_d and idx is None:
            continue
        b = mean_shift_break(y, idx)
        if not b:
            continue
        b["break_date"] = pts[b.pop("index")][0].isoformat()
        rows.append({"country": k, "days": len(pts),
                     "avg_roles": round(sum(r for _, _, r in pts) / len(pts)), **b})
    rows.sort(key=lambda r: (r["p_value"], -r["f_stat"]))
    rows = rows[:max(1, min(int(limit or 40), 200))]
    events, typical = market_coverage_events(conn)
    overlay_coverage(rows, events)
    in_window = [e for e in events if d0.isoformat() <= e["d"] <= d1.isoformat()]
    span = [d0 + _dt.timedelta(days=i) for i in range((d1 - d0).days + 1)]
    near = sum(1 for d in span if any(abs((_dt.date.fromisoformat(e["d"]) - d).days) <= COVERAGE_NEAR_DAYS
                                      for e in events))
    return {"as_of": d1.isoformat(), "since": d0.isoformat(), "stable_employers": len(stable),
            "excluded_new_boards": len(excl), "test": "chow" if at else "sup_f",
            "at": at or None, "rows": rows,
            "coverage_overlay": {
                "near_days": COVERAGE_NEAR_DAYS, "event_days": in_window, "typical_day": typical,
                "share_of_days_near_event": round(near / len(span), 3) if span else None,
                "method": ("An event day is a day with at least twice the median (and at least "
                           f"{COVERAGE_MIN_BOARDS}) employers on a newly read board, or twice the median "
                           f"(and at least {COVERAGE_MIN_STEPS}) employers doubling or halving overnight, "
                           "or a re-tag / tagging break. A break within near_days of one is not "
                           "evidence of a policy change. share_of_days_near_event is how often any "
                           "date would coincide by chance.")},
            "note": "Share of open roles whose posting STATES sponsorship, same-store. One mean "
                    "shift per series (sup-F over dates at least a week from either end, or the "
                    "F test at a fixed date); p-value from an AR(1) sieve bootstrap, because the "
                    "daily share is persistent. Our own coverage or tagging changes also shift "
                    "the share: each row's coverage field lists such events near its date."}


# --------------------------------------------------------------------------------------
# Role explorer: every tag on every role, filterable and sortable
# --------------------------------------------------------------------------------------

_SORTS = {
    "newest": "j.scraped_at DESC, j.id DESC",
    "oldest": "j.scraped_at ASC, j.id ASC",
    "posted": "j.posted_at DESC NULLS LAST, j.id DESC",
    "company": "j.company ASC, j.id DESC",
    "title": "j.title ASC, j.id DESC",
    "visa": "j.visa_supported DESC NULLS LAST, j.visa_likelihood DESC NULLS LAST, j.id DESC",
    "experience": "j.yoe_min DESC NULLS LAST, j.id DESC",
}
ROLE_FIELDS = ["id", "company", "title", "url", "location", "location_scope", "posted_at",
               "scraped_at", "category_path", "role_type", "seniority_label", "employment_type",
               "work_arrangement", "education_req", "yoe_min", "visa_supported",
               "visa_likelihood", "clearance_req", "org_type", "tech_stack"]


def _expand_entity_params(conn, params: dict) -> dict:
    """`entity=T:NVDA` (repeatable) becomes the company filter build_where already speaks."""
    params = {k: (v if isinstance(v, list) else [v]) for k, v in params.items()}
    ents = [e for v in params.pop("entity", []) for e in str(v).split(",") if e.strip()]
    if ents:
        cos: list[str] = list(params.get("company", []))
        for e in ents[:20]:
            cos += resolve_entity(conn, e)["companies"]
        params["company"] = cos
    return params


def _role_window(p: dict, where: str, args: list) -> tuple[str, list]:
    """state=opened|closed with since= and until= (dates, both included): the postings first seen, or closed by
    the employer, between them. Without a state the list is what is open now."""
    state = (p.get("state") or ["open"])[0] or "open"
    if state not in ("open", "opened", "closed"):
        raise ValueError("state must be open, opened or closed.")
    try:
        since, until = ((_dt.date.fromisoformat(v) if v else None) for v in ((p.get(k) or [""])[0] for k in ("since", "until")))
    except ValueError:
        raise ValueError("since and until must be dates, YYYY-MM-DD.") from None
    cap = (p.get("_hist") or [""])[0]          # a trial's window (dashboard.cap_intel_query)
    if cap and since:
        since = max(since, _dt.date.today() - _dt.timedelta(days=int(cap)))
    if state != "open" and not since:
        raise ValueError(f"state={state} needs since=YYYY-MM-DD.")
    col = "j.scraped_at"
    if state != "open":
        # build_where starts with the open-roles rule; these two states replace it.
        first, _, rest = where.partition(" AND ")
        assert first == "j.is_active = %s", first
        where, args = rest or "TRUE", args[1:]
    if state == "closed":
        from market_panel import OUR_CLOSE_REASONS
        col = "j.closed_at"
        where += " AND NOT j.is_active AND j.closed_reason IS NOT NULL AND j.closed_reason NOT LIKE ALL(%s)"
        args = args + [list(OUR_CLOSE_REASONS)]
    if since:
        where, args = where + f" AND {col} >= %s", args + [since]
    if until:
        where, args = where + f" AND {col} < %s::date + 1", args + [until]
    return where, args


def roles(conn, params: dict) -> dict:
    p = _expand_entity_params(conn, params)
    where, args = _role_window(p, *public_api.build_where(p))
    sort = (p.get("sort") or ["newest"])[0]
    order = _SORTS.get(sort, _SORTS["newest"])
    try:
        limit = max(1, min(int((p.get("limit") or ["50"])[0]), 100))
        offset = max(0, min(int((p.get("offset") or ["0"])[0]), 10000))
    except ValueError:
        raise ValueError("limit and offset must be numbers")
    cols = ", ".join("j." + c for c in ROLE_FIELDS)
    with conn.cursor() as cur:
        cur.execute(f"SELECT {cols} FROM jobs j WHERE {where} ORDER BY {order} LIMIT %s OFFSET %s;",
                    args + [limit + 1, offset])
        rows = _rows(cur)
    has_more = len(rows) > limit
    return {"rows": rows[:limit], "offset": offset, "limit": limit, "has_more": has_more,
            "sort": sort if sort in _SORTS else "newest", "sorts": sorted(_SORTS)}


def role_facets(conn, params: dict) -> dict:
    """Counts behind the explorer's filters, for the current filter, in one scan."""
    p = _expand_entity_params(conn, params)
    where, args = public_api.build_where(p)
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT COUNT(*) FROM jobs j WHERE {where};
        """, args)
        total = cur.fetchone()[0]
        cur.execute(f"""
            SELECT GROUPING(j.company) AS gc, GROUPING(j.location_scope) AS gl,
                   GROUPING(split_part(j.category_path, '/', 1)) AS gf, GROUPING(j.role_type) AS gr,
                   GROUPING(j.work_arrangement) AS gw, GROUPING(j.employment_type) AS ge,
                   j.company, j.location_scope, split_part(j.category_path, '/', 1) AS fn,
                   j.role_type, j.work_arrangement, j.employment_type, COUNT(*) AS n
            FROM jobs j WHERE {where}
            GROUP BY GROUPING SETS ((j.company), (j.location_scope),
                                    (split_part(j.category_path, '/', 1)), (j.role_type),
                                    (j.work_arrangement), (j.employment_type));
        """, args)
        facet: dict[str, list] = {k: [] for k in
                                  ("company", "location_scope", "function", "role_type",
                                   "work_mode", "employment_type")}
        for (gc, gl, gf, gr, gw, ge, co, ls, fn, rt, wa, et, n) in cur.fetchall():
            if not gc:
                facet["company"].append((co, n))
            elif not gl:
                facet["location_scope"].append((ls, n))
            elif not gf:
                facet["function"].append((fn, n))
            elif not gr:
                facet["role_type"].append((rt, n))
            elif not gw:
                facet["work_mode"].append((wa, n))
            elif not ge:
                facet["employment_type"].append((et, n))
    return {"total": total,
            "facets": {k: [{"value": v or "unspecified", "n": n}
                           for v, n in sorted(lst, key=lambda x: -x[1])[:15]]
                       for k, lst in facet.items()}}


# --------------------------------------------------------------------------------------
# News: Google News RSS, cached in Postgres so a page view never fetches
# --------------------------------------------------------------------------------------

NEWS_TTL_HOURS = 3
NEWS_TOPICS = {
    "all": "",
    "workforce": " (hiring OR layoffs OR jobs OR headcount OR \"hiring freeze\" OR restructuring)",
    "expansion": " (expansion OR \"new office\" OR \"opens\" OR acquisition OR investment)",
}
NEWS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS intel_news_cache (
    cache_key  TEXT PRIMARY KEY,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    items      JSONB NOT NULL
);
"""


def _clean_query(q: str) -> str:
    q = re.sub(r"[^\w\s&.\-']", " ", q or "", flags=re.U)
    return re.sub(r"\s+", " ", q).strip()[:80]


def _fetch_google_news(query: str, timeout: float = 6.0) -> list[dict]:
    url = ("https://news.google.com/rss/search?" +
           urllib.parse.urlencode({"q": query + " when:30d", "hl": "en-US", "gl": "US",
                                   "ceid": "US:en"}))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (EmployedIntel)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:      # fixed host, no user URL
        body = resp.read(1_500_000)
    # An RSS feed never needs a DTD. Refusing any DOCTYPE/ENTITY declaration before parsing
    # rules out entity-expansion ("billion laughs") payloads; expat does not fetch external
    # entities, so nothing else in the document can reach out.
    head = body[:4096].lower()
    if b"<!doctype" in head or b"<!entity" in body.lower():
        raise ValueError("news feed contained a DTD; refused")
    root = ET.fromstring(body)
    items = []
    for it in root.iter("item"):
        src = it.find("source")
        link = (it.findtext("link") or "").strip()
        if not link.startswith("https://"):
            continue
        items.append({"title": (it.findtext("title") or "").strip()[:300],
                      "url": link,
                      "source": (src.text or "").strip()[:80] if src is not None else "",
                      "published": (it.findtext("pubDate") or "").strip()})
        if len(items) >= 30:
            break
    return items


def news(conn, name: str, topic: str = "workforce", fetch=_fetch_google_news) -> dict:
    q = _clean_query(name)
    if not q:
        raise ValueError("A company or ticker name is required for news.")
    topic = topic if topic in NEWS_TOPICS else "workforce"
    key = f"{topic}:{q.lower()}"
    with conn.cursor() as cur:
        cur.execute("SELECT current_setting('transaction_read_only') = 'on'")
        read_only = cur.fetchone()[0]           # a demo link's connection: it reads the cache and keeps nothing
        if not read_only:
            cur.execute(NEWS_SCHEMA_SQL)
        cur.execute("SELECT fetched_at, items FROM intel_news_cache WHERE cache_key = %s "
                    "AND fetched_at > NOW() - make_interval(hours => %s);", (key, NEWS_TTL_HOURS))
        row = cur.fetchone()
    conn.commit()
    if row:
        return {"query": q, "topic": topic, "fetched_at": row[0].isoformat(), "items": row[1],
                "cached": True}
    try:
        items = fetch(f'"{q}"' + NEWS_TOPICS[topic])
    except Exception as e:
        return {"query": q, "topic": topic, "items": [], "error": f"News source unavailable: {e}"}
    if not read_only:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO intel_news_cache (cache_key, fetched_at, items) VALUES (%s, NOW(), %s)
                ON CONFLICT (cache_key) DO UPDATE SET fetched_at = NOW(), items = EXCLUDED.items;
            """, (key, json.dumps(items)))
        conn.commit()
    return {"query": q, "topic": topic, "fetched_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
            "items": items, "cached": False}


# --------------------------------------------------------------------------------------
# Per-user workspace settings
# --------------------------------------------------------------------------------------

SETTINGS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS intel_user_settings (
    clerk_id   TEXT PRIMARY KEY,
    settings   JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""
PERSONA_TAB_IDS = ("edu_home", "edu_skills", "edu_concepts", "edu_catalogue", "edu_curriculum", "edu_programmes", "edu_insights",
                   "edu_compare", "edu_outreach", "edu_report",
                   "gov_home", "gov_compare", "gov_fdi", "gov_clusters", "gov_skills", "gov_forecast", "gov_evidence",
                   "vc_home", "vc_companies", "vc_company", "vc_peers", "vc_screener", "vc_map", "vc_radar")   # = labour_market.PERSONA_TABS
TABS = ("brief", "overview", "watchlist", "screener", "name", "compare", "movers", "sectors", "skills", "geography", "visa", "roles", "news", "evidence", "data",
        "settings") + PERSONA_TAB_IDS
PERSONAS = ("edu", "gov", "vc", "quant")
PREF_KEYS = ("regions", "programmes", "sectors", "functions", "portfolio", "competitors", "thesis", "outreach",
             "tickers")
# Filter choices kept with a persona: only values the lm_* filters understand are stored.
PREF_CHOICES = {"level": ("entry", "mid", "experienced"),
                "education": ("high_school", "diploma", "bachelors", "masters", "phd", "unspecified")}
PREF_RADIOS = {"level_focus": ("entry", "all"), "talent_focus": ("experienced", "entry", "both"),
               # universities: which desk a person sits at decides the tab that opens first
               "desk": ("leadership", "dean", "hod", "faculty", "placement")}
DEFAULT_SETTINGS = {
    "default_tab": "brief",
    "window_days": 30,
    "movers_days": 7,
    "normalize": "index",          # index | level | share
    "min_base": 10,
    "surge_threshold_pct": 25,
    "density": "comfortable",      # comfortable | compact
    "news_topic": "workforce",
    "home_dimension": "total",
    "watchlists": [{"id": "default", "name": "My watchlist", "entities": []}],
    "saved_views": [],
    "hidden_cards": [],
}


def _s(v, n=80) -> str:
    return re.sub(r"[\x00-\x1f]", "", str(v or ""))[:n]


EDU_PROGRAMME_LEVELS = ("certificate", "diploma", "ug", "pg", "doctoral")
EDU_MAX_PROGRAMMES = 30


def clean_edu_programmes(items: list) -> list:
    """The programmes a university has confirmed (from an uploaded brochure/syllabus or picked
    from the catalogue). Only the structured result is kept; the document itself is never stored.
    Every field is bounded; skills are lower-cased keys, courses keep a code, title, credits,
    semester and the tracked skills read in their title (at most 12)."""
    out, seen = [], set()
    for it in items[:EDU_MAX_PROGRAMMES * 2]:
        if not isinstance(it, dict):
            continue
        name = _s(it.get("name"), 120).strip()
        if not name:
            continue
        pid = re.sub(r"[^a-z0-9_\-]+", "-", _s(it.get("id") or name, 60).lower()).strip("-") or "programme"
        if pid in seen:
            continue
        seen.add(pid)
        rec = {"id": pid, "name": name,
               "source": it.get("source") if it.get("source") in ("document", "catalogue", "manual") else "manual",
               "level": it.get("level") if it.get("level") in EDU_PROGRAMME_LEVELS else None,
               "degree": _s(it.get("degree"), 40), "specialisation": _s(it.get("specialisation"), 100),
               "catalogue_id": _s(it.get("catalogue_id"), 40) or None, "document": _s(it.get("document"), 120) or None}
        try:
            rec["years"] = max(0.0, min(float(it["years"]), 10.0)) if it.get("years") is not None else None
        except (TypeError, ValueError):
            rec["years"] = None
        for k, cap, n in (("skills", 200, 60), ("topics", 80, 100), ("functions", 15, 30), ("categories", 20, 60)):
            v = it.get(k) if isinstance(it.get(k), list) else []
            rec[k] = list(dict.fromkeys(x for x in (_s(a, n).strip().lower() for a in v[:cap * 2]) if x))[:cap]
        courses = []
        for c in (it.get("courses") if isinstance(it.get("courses"), list) else [])[:150]:
            if isinstance(c, dict) and _s(c.get("title"), 120).strip():
                try:
                    cr = float(c["credits"]) if c.get("credits") is not None else None
                except (TypeError, ValueError):
                    cr = None
                sem = c.get("semester")
                sk = c.get("skills") if isinstance(c.get("skills"), list) else []
                courses.append({"skills": list(dict.fromkeys(x for x in (_s(a, 60).strip().lower() for a in sk[:24]) if x))[:12], "code": _s(c.get("code"), 20), "title": _s(c.get("title"), 120).strip(),
                                "credits": cr if cr is not None and 0 < cr <= 40 else None,
                                "semester": sem if isinstance(sem, int) and 0 < sem <= 20 else None})
        rec["courses"] = courses
        out.append(rec)
        if len(out) >= EDU_MAX_PROGRAMMES:
            break
    return out


def clean_settings(doc: Any) -> dict:
    """Validate a settings document field by field; unknown keys are dropped."""
    if not isinstance(doc, dict):
        raise ValueError("settings must be an object")
    out = json.loads(json.dumps(DEFAULT_SETTINGS))
    if doc.get("default_tab") in TABS:
        out["default_tab"] = doc["default_tab"]
    for k, lo, hi in (("window_days", 7, MAX_DAYS), ("movers_days", 1, 60),
                      ("min_base", 1, 10000), ("surge_threshold_pct", 1, 1000)):
        if k in doc:
            try:
                out[k] = max(lo, min(int(doc[k]), hi))
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a number")
    for k, allowed in (("normalize", ("index", "level", "share")),
                       ("density", ("comfortable", "compact")),
                       ("news_topic", tuple(NEWS_TOPICS)),
                       ("home_dimension", ("total",) + tuple(DIM_COLUMNS))):
        if doc.get(k) in allowed:
            out[k] = doc[k]
    if isinstance(doc.get("watchlists"), list):
        wls = []
        for w in doc["watchlists"][:20]:
            if not isinstance(w, dict) or not _s(w.get("name")):
                continue
            ents = [_s(e, 120) for e in (w.get("entities") or [])[:50] if _s(e, 120)]
            wls.append({"id": _s(w.get("id") or w.get("name"), 40), "name": _s(w.get("name"), 60),
                        "entities": list(dict.fromkeys(ents))})
        out["watchlists"] = wls or out["watchlists"]
    if isinstance(doc.get("saved_views"), list):
        views = []
        for v in doc["saved_views"][:50]:
            if not isinstance(v, dict) or v.get("tab") not in TABS or not _s(v.get("name")):
                continue
            params = v.get("params") if isinstance(v.get("params"), dict) else {}
            params = {_s(k, 40): _s(x, 400) for k, x in list(params.items())[:30]}
            views.append({"id": _s(v.get("id") or v.get("name"), 40), "name": _s(v.get("name"), 60),
                          "tab": v["tab"], "params": params})
        out["saved_views"] = views
    if isinstance(doc.get("hidden_cards"), list):
        out["hidden_cards"] = [_s(c, 40) for c in doc["hidden_cards"][:40]]
    # Persona workspaces (labour_market.py). These keys appear only once the user has set them.
    if doc.get("persona") in PERSONAS:
        out["persona"] = doc["persona"]
    if isinstance(doc.get("persona_prefs"), dict):
        prefs = {}
        for p_, d in doc["persona_prefs"].items():
            if p_ not in PERSONAS or not isinstance(d, dict):
                continue
            pd = {}
            for k in PREF_KEYS:
                if isinstance(d.get(k), list):
                    cap = 500 if k == "portfolio" else 30
                    pd[k] = list(dict.fromkeys(x for x in (_s(v) for v in d[k][:cap * 2]) if x))[:cap]
            for k, allowed in PREF_CHOICES.items():
                if isinstance(d.get(k), list):      # [] is a choice too: "all levels"
                    pd[k] = [a for a in allowed if a in d[k]]
            for k, allowed in PREF_RADIOS.items():
                if d.get(k) in allowed:
                    pd[k] = d[k]
            if isinstance(d.get("home_country"), str) and re.fullmatch(r"[a-z]{2,12}", d["home_country"]):
                pd["home_country"] = d["home_country"]      # an index country key, e.g. "india", "uk"
            prefs[p_] = pd
        out["persona_prefs"] = prefs
    if isinstance(doc.get("tours_done"), list):
        out["tours_done"] = [p_ for p_ in dict.fromkeys(doc["tours_done"]) if p_ in PERSONAS]
    if isinstance(doc.get("taught_skills"), list):
        out["taught_skills"] = list(dict.fromkeys(x for x in (_s(v, 60).strip().lower() for v in
                                                              doc["taught_skills"][:400]) if x))[:200]
    if isinstance(doc.get("edu_programmes"), list):
        out["edu_programmes"] = clean_edu_programmes(doc["edu_programmes"])
    if isinstance(doc.get("custom_skills"), list):          # skills the user asked us to track, as typed
        out["custom_skills"] = list(dict.fromkeys(x for x in (_s(v, 60).strip().lower() for v in doc["custom_skills"][:120]) if x))[:60]
    if isinstance(doc.get("edu_cities"), list):             # the cities a university recruits in, listed first
        out["edu_cities"] = list(dict.fromkeys(x for x in (_s(v, 40).strip().lower() for v in doc["edu_cities"][:40]) if x))[:20]
    if isinstance(doc.get("edu_units"), list):              # campuses, schools or departments the user defines
        us = []
        for u in doc["edu_units"][:16]:
            if not isinstance(u, dict) or not _s(u.get("label"), 60).strip():
                continue
            cs = [x for x in (_s(c, 40).strip().lower() for c in (u.get("cities") if isinstance(u.get("cities"), list) else [])[:40]) if x]
            ps = [x for x in (_s(c, 60).strip().lower() for c in (u.get("programmes") if isinstance(u.get("programmes"), list) else [])[:80]) if x]
            us.append({"label": _s(u["label"], 60).strip(), "cities": list(dict.fromkeys(cs))[:20], "programmes": list(dict.fromkeys(ps))[:60]})
        out["edu_units"] = us[:8]
    if isinstance(doc.get("region_groups"), list):          # places a government seat takes together, by name
        gs = []
        for g in doc["region_groups"][:40]:
            name = _s(g.get("name"), 60).strip() if isinstance(g, dict) else ""
            places = [p.strip().lower() for p in (g.get("places") if isinstance(g, dict) and isinstance(g.get("places"), list) else [])[:60]
                      if isinstance(p, str) and re.fullmatch(r"(?:country|state|city):[^|]{1,60}", p.strip(), re.I)]
            if name and places and name not in {x["name"] for x in gs}:
                gs.append({"name": name, "places": list(dict.fromkeys(places))[:30]})
        out["region_groups"] = gs[:20]
    if isinstance(doc.get("concepts"), list):
        cs = []
        for c in doc["concepts"][:60]:
            if not isinstance(c, dict) or not _s(c.get("name"), 60).strip():
                continue
            kws = c.get("keywords") if isinstance(c.get("keywords"), list) else []
            kws = list(dict.fromkeys(x for x in (_s(k, 60).strip().lower() for k in kws[:40]) if x))[:20]
            if kws:
                cs.append({"name": _s(c["name"], 60).strip(), "keywords": kws})
        out["concepts"] = cs[:30]
    return out


def get_settings(conn, clerk_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute(SETTINGS_SCHEMA_SQL)
        cur.execute("SELECT settings FROM intel_user_settings WHERE clerk_id = %s;", (clerk_id,))
        row = cur.fetchone()
    conn.commit()
    try:
        return clean_settings(row[0] if row else {})
    except ValueError:
        return json.loads(json.dumps(DEFAULT_SETTINGS))


def save_settings(conn, clerk_id: str, doc: Any) -> dict:
    clean = clean_settings(doc)
    with conn.cursor() as cur:
        cur.execute(SETTINGS_SCHEMA_SQL)
        cur.execute("""
            INSERT INTO intel_user_settings (clerk_id, settings, updated_at) VALUES (%s, %s, NOW())
            ON CONFLICT (clerk_id) DO UPDATE SET settings = EXCLUDED.settings, updated_at = NOW();
        """, (clerk_id, json.dumps(clean)))
    conn.commit()
    return clean
