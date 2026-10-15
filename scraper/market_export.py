"""Per-ticker hiring features for market-os (`marketos.features`, family `employed_hiring`).

WHY
---
A fund buys a hiring signal only if it can be joined to prices and tested point in time.
market-os keeps prices and its feature store in the same Postgres instance under the
`marketos` database; this module turns the same-store chain that the workspace draws
(`intel.series`) into one row per (symbol, snapshot date).

POINT-IN-TIME HONESTY
---------------------
`asof_ts` is the snapshot day (end of day UTC). `knowledge_ts` is when WE computed the row,
never the asof day, because a backtest that sees a number before it existed is worthless.
Rows computed for days that already passed carry `"backfilled": true`.

SCOPE OF THE WRITE
------------------
Only family `employed_hiring` is ever touched. Symbols are bare US and bare NSE, the same
convention market-os uses for prices (`X.US` is mapped back to `X`). Listings on other
exchanges carry a Yahoo suffix here and are skipped: market-os has no prices for them, and
a row nobody can join is just noise in someone else's table.

The pure builder (`build_feature_row`) takes plain dicts so it is unit-tested without a
database; `write_features` takes any DB-API connection.
"""
from __future__ import annotations

import datetime as _dt
import json
from typing import Any, Iterable, Optional

FAMILY = "employed_hiring"
MIN_ROLES = 10          # below this a percentage change is mostly noise
_WEEK, _MONTH = 7, 28


def to_market_symbol(sym: Optional[str]) -> Optional[str]:
    """Our unique symbol -> market-os's, or None when market-os would not know it."""
    if not sym:
        return None
    s = sym.strip().upper()
    if s.endswith(".US"):
        return s[:-3]
    if "." in s:
        return None
    return s


def _at_or_before(series: list[dict], day: _dt.date) -> Optional[dict]:
    best = None
    for r in series:
        if _dt.date.fromisoformat(r["d"]) <= day:
            best = r
        else:
            break
    return best


def _pct(then: Optional[float], now: Optional[float]) -> Optional[float]:
    if then is None or now is None or not then:
        return None
    return round(100.0 * (float(now) - float(then)) / float(then), 2)


def build_feature_row(series: list[dict], shares: Optional[dict] = None,
                      n_companies: int = 0) -> Optional[dict]:
    """Features for the LAST day of `series` (`intel.series(...)["series"]`, oldest first).

    Returns None when the entity is too small or there is no history to chain. Changes use
    the chained same-store index, so a board we added mid-window cannot read as hiring.
    """
    # A snapshot written before the scrape has touched anything has no observed companies
    # (level None). The feature day is the latest day that was actually read.
    series = list(series)
    while series and series[-1].get("level") is None:
        series.pop()
    if not series:
        return None
    last = series[-1]
    level = last.get("level")
    if level is None or level < MIN_ROLES:
        return None
    day = _dt.date.fromisoformat(last["d"])
    idx = last.get("index")
    if idx is None or idx <= 1:
        return None          # the chain collapsed (a board went empty); not a hiring reading
    ago7 = _at_or_before(series, day - _dt.timedelta(days=_WEEK))
    ago28 = _at_or_before(series, day - _dt.timedelta(days=_MONTH))
    week = [r for r in series if day - _dt.timedelta(days=_WEEK) < _dt.date.fromisoformat(r["d"]) <= day]
    # Our reader changing a board inside the window makes the chained change unreliable even
    # though the chain skips those days: say so instead of publishing a number a fund would trade.
    events = sum(int(r.get("coverage_steps") or 0) + int(r.get("new_boards") or 0)
                 for r in series if day - _dt.timedelta(days=_MONTH) < _dt.date.fromisoformat(r["d"]) <= day)
    f: dict[str, Any] = {
        "idx_same_store": idx,
        "open_roles": int(level),
        "chg_7d_pct": _pct(ago7["index"], idx) if ago7 and ago7 is not last else None,
        "chg_28d_pct": (_pct(ago28["index"], idx)
                        if ago28 and ago28 is not last and not events else None),
        "coverage_events_28d": events,
        "opened_7d": int(sum(r.get("opened") or 0 for r in week)),
        "closed_7d": int(sum(r.get("closed") or 0 for r in week)),
        "coverage_step_today": bool(last.get("coverage_steps")),
        "first_seen_today": bool(last.get("new_boards")),
        "n_companies": int(n_companies),
        "history_days": len(series),
    }
    for k, v in sorted((shares or {}).items()):
        f[f"share_{k}"] = v
    return f


def function_shares(by_function: dict, total: int, top: int = 8) -> dict:
    """{function: percent of open roles}, top N only, so the jsonb stays small."""
    if not total:
        return {}
    ranked = sorted(by_function.items(), key=lambda kv: -int(kv[1] or 0))[:top]
    return {k: round(100.0 * int(v or 0) / total, 1) for k, v in ranked if v}


def to_rows(symbol: str, asof: _dt.date, features: dict, knowledge_ts: _dt.datetime) -> dict:
    """The row exactly as it is written. `backfilled` is set whenever the asof day is over."""
    asof_ts = _dt.datetime.combine(asof, _dt.time(23, 59, 59), tzinfo=_dt.timezone.utc)
    f = dict(features)
    if knowledge_ts.date() > asof:
        f["backfilled"] = True
    return {"symbol": symbol, "asof_ts": asof_ts, "knowledge_ts": knowledge_ts,
            "family": FAMILY, "features": f}


_UPSERT = """
INSERT INTO features (symbol, asof_ts, knowledge_ts, family, features)
VALUES (%s, %s, %s, %s, %s::jsonb)
ON CONFLICT (symbol, asof_ts, family) DO UPDATE
   SET features = EXCLUDED.features, knowledge_ts = EXCLUDED.knowledge_ts
 WHERE features.family = %s;
"""


def delete_stale(conn, asof_ts, keep_symbols: list, schema: str = "marketos") -> int:
    """Remove OUR rows for this asof day whose symbol is no longer exported (it was
    suppressed by a quality rule). Family-scoped; never touches another family."""
    with conn.cursor() as cur:
        cur.execute(f"SET LOCAL search_path TO {schema}, public;")
        cur.execute("DELETE FROM features WHERE family = %s AND asof_ts = %s "
                    "AND NOT (symbol = ANY(%s));", (FAMILY, asof_ts, list(keep_symbols)))
        return cur.rowcount


def write_features(conn, rows: Iterable[dict], schema: str = "marketos") -> int:
    """Upsert rows into `<schema>.features`. Refuses any family but `employed_hiring`."""
    n = 0
    with conn.cursor() as cur:
        cur.execute(f"SET LOCAL search_path TO {schema}, public;")
        for r in rows:
            if r["family"] != FAMILY:
                raise ValueError(f"market_export only writes family {FAMILY!r}, got {r['family']!r}")
            cur.execute(_UPSERT, (r["symbol"], r["asof_ts"], r["knowledge_ts"], r["family"],
                                  json.dumps(r["features"], sort_keys=True), FAMILY))
            n += 1
    return n


BROADCAST_SYMBOL = "_employed"
# Keys are the panel's own lowercase vocabulary (company_daily.by_country / by_function).
BROADCAST_SLICES = (("all", None, ""), ("us", "country", "us"), ("in", "country", "india"),
                    ("eng", "function", "engineering"))


def broadcast_features(series_by_slice: dict) -> Optional[dict]:
    """Market-level hiring indices as one flat dict: `<slice>_idx`, `<slice>_chg_7d_pct`,
    `<slice>_chg_28d_pct`, `<slice>_open_roles`. Slices that cannot be built are left out.
    market-os merges `_hiring` the same way into every symbol's composite."""
    out: dict[str, Any] = {}
    for name, ser in series_by_slice.items():
        f = build_feature_row(ser, None, 0)
        if f is None:
            continue
        out[f"{name}_idx"] = f["idx_same_store"]
        out[f"{name}_open_roles"] = f["open_roles"]
        out[f"{name}_chg_7d_pct"] = f["chg_7d_pct"]
        out[f"{name}_chg_28d_pct"] = f["chg_28d_pct"]
    return out or None


def export_all(src_conn, dst_conn, days: int = 35, now: Optional[_dt.datetime] = None,
               dry_run: bool = True, history: bool = False) -> dict:
    """Build one row per exportable ticker for the latest snapshot and (optionally) write it.

    `src_conn` is the job_alerts database, `dst_conn` the marketos one. dry_run defaults to
    True so a first run only reports what it would write. `history=True` emits a row for
    every observed day in the window (a backfill; rows are flagged `backfilled`) instead of
    only the latest one, and never deletes anything.
    """
    import intel
    now = now or _dt.datetime.now(_dt.timezone.utc)
    listing = intel.tickers(src_conn, 7)
    out, skipped = [], []
    for t in listing.get("tickers", []):
        sym = to_market_symbol(t["ticker"])
        if not sym:
            skipped.append(t["ticker"])
            continue
        ent = intel.resolve_entity(src_conn, "T:" + t["ticker"])
        ser = intel.series(src_conn, ent["companies"], 180 if history else days)["series"]
        mix = intel.mix(src_conn, ent["companies"])
        feat = build_feature_row(ser, function_shares(mix.get("function", {}), mix["open_roles"]),
                                 t.get("companies", 0))
        if feat is None:
            continue
        observed = [r for r in ser if r.get("level") is not None]
        if history:
            for i in range(len(observed)):
                hist = build_feature_row(observed[:i + 1], None, t.get("companies", 0))
                if hist is not None:
                    out.append(to_rows(sym, _dt.date.fromisoformat(observed[i]["d"]), hist, now))
            continue
        out.append(to_rows(sym, _dt.date.fromisoformat(observed[-1]["d"]), feat, now))
    if not history:
        sl = {}
        for name, dim, key in BROADCAST_SLICES:
            try:
                sl[name] = intel.series(src_conn, None, days, dim, key)["series"]
            except Exception:           # a slice must never block the ticker rows
                continue
        bf = broadcast_features(sl)
        if bf is not None:
            last = [r for r in sl.get("all", []) if r.get("level") is not None]
            if last:
                out.append(to_rows(BROADCAST_SYMBOL, _dt.date.fromisoformat(last[-1]["d"]), bf, now))
    written = removed = 0
    if not dry_run:
        written = write_features(dst_conn, out)
        # Only the NEWEST exported day can be stale: a straggler whose last observation was
        # earlier writes that earlier day, and pruning there would delete other tickers'
        # (backfilled) history for that day.
        if out and not history:
            newest = max(r["asof_ts"] for r in out)
            removed = delete_stale(dst_conn, newest,
                                   [r["symbol"] for r in out if r["asof_ts"] == newest])
    return {"rows": len(out), "written": written, "removed_stale": removed, "skipped_symbols": len(skipped),
            "dry_run": dry_run}


# --------------------------------------------------------------------------------------
# Backtest: does the signal rank forward returns? (pure; the runner supplies the data)
# --------------------------------------------------------------------------------------

def clean_closes(raw: dict) -> tuple[dict, dict]:
    """{date: (close, volume)} -> ({date: close}, {"carry": n, "spike": n}).

    The market-os price store writes a row every calendar day, so weekends and holidays
    repeat the last session's bar (same close and volume), and some rows are plainly another
    instrument or a partial bar. Neither is a trading day: carried bars are dropped, and a
    close more than 30% off the median of its four nearest neighbours is dropped as a spike.
    Reported, never written back: the price store is not ours.
    """
    import statistics
    days = sorted(raw)
    kept, carry = [], 0
    for d in days:
        c, v = raw[d]
        if c is None or c <= 0:
            continue
        if kept and raw[kept[-1]] == (c, v):
            carry += 1
            continue
        kept.append(d)
    out, spikes = {}, 0
    for i, d in enumerate(kept):
        nb = [raw[kept[j]][0] for j in range(max(0, i - 2), min(len(kept), i + 3)) if j != i]
        if len(nb) >= 2 and abs(raw[d][0] / statistics.median(nb) - 1) > 0.30:
            spikes += 1
            continue
        out[d] = raw[d][0]
    return out, {"carry": carry, "spike": spikes}


def forward_spread(signal: dict, closes: dict, horizon: int = 5, min_names: int = 6) -> dict:
    """Top-third minus bottom-third mean forward return, by signal, per date, then averaged.

    signal: {date: {symbol: value}}; closes: {symbol: {date: close}}. The forward return
    runs from the signal date's close to the close `horizon` TRADING days later in that
    symbol's own series, so a date with no later price contributes nothing. Dates with fewer
    than `min_names` priced names are skipped. Overlapping windows make the t-stat generous;
    treat it as a ranking sanity check, not significance.
    """
    import statistics
    days = {s: sorted(c) for s, c in closes.items()}
    per_date = []
    for d in sorted(signal):
        rows = []
        for sym, v in signal[d].items():
            ds = days.get(sym)
            if v is None or not ds or d not in closes[sym]:
                continue
            i = ds.index(d)
            if i + horizon >= len(ds) or not closes[sym][d]:
                continue
            rows.append((v, closes[sym][ds[i + horizon]] / closes[sym][d] - 1.0))
        if len(rows) < min_names:
            continue
        rows.sort(key=lambda r: r[0])
        k = max(1, len(rows) // 3)
        lo = statistics.mean(r[1] for r in rows[:k])
        hi = statistics.mean(r[1] for r in rows[-k:])
        per_date.append({"d": d, "n": len(rows), "spread": hi - lo})
    if not per_date:
        return {"horizon": horizon, "dates": 0, "mean_spread_pct": None, "t_stat": None,
                "names_per_date": 0}
    sp = [r["spread"] for r in per_date]
    sd = statistics.pstdev(sp) if len(sp) > 1 else 0.0
    t = (statistics.mean(sp) / (sd / len(sp) ** 0.5)) if sd else None
    return {"horizon": horizon, "dates": len(per_date),
            "mean_spread_pct": round(100 * statistics.mean(sp), 3),
            "hit_rate": round(sum(1 for x in sp if x > 0) / len(sp), 3),
            "t_stat": round(t, 2) if t is not None else None,
            "names_per_date": round(statistics.mean(r["n"] for r in per_date), 1)}


def upcoming_reports(dst_conn, today: Optional[_dt.date] = None, within_days: int = 45) -> list[dict]:
    """Tickers reporting within `within_days`, with their latest hiring features.

    Reads market-os only: the latest `earnings_calendar` row per symbol whose report date is
    still ahead, joined to the newest `employed_hiring` row. The hiring panel is weeks old,
    so no z-score is claimed; the change figures are the same-store ones the workspace shows.
    A report date that moved between snapshots is reported as the latest one known.
    """
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    horizon = today + _dt.timedelta(days=within_days)
    with dst_conn.cursor() as cur:
        cur.execute("""
            WITH cal AS (
                SELECT DISTINCT ON (symbol) symbol, features
                FROM marketos.features WHERE family = 'earnings_calendar'
                ORDER BY symbol, asof_ts DESC),
            hire AS (
                SELECT DISTINCT ON (symbol) symbol, asof_ts, features
                FROM marketos.features WHERE family = %s
                ORDER BY symbol, asof_ts DESC)
            SELECT c.symbol, c.features ->> 'report_date', c.features ->> 'eps_estimated',
                   h.asof_ts::date, h.features
            FROM cal c LEFT JOIN hire h USING (symbol)
            WHERE (c.features ->> 'report_date')::date BETWEEN %s AND %s
            ORDER BY (c.features ->> 'report_date')::date, c.symbol;
        """, (FAMILY, today, horizon))
        rows = cur.fetchall()
    out = []
    for sym, rd, eps, asof, f in rows:
        f = f or {}
        out.append({"symbol": sym, "report_date": rd,
                    "days_to_report": (_dt.date.fromisoformat(rd) - today).days,
                    "eps_estimated": float(eps) if eps not in (None, "") else None,
                    "hiring_asof": asof.isoformat() if asof else None,
                    "open_roles": f.get("open_roles"), "chg_7d_pct": f.get("chg_7d_pct"),
                    "chg_28d_pct": f.get("chg_28d_pct"),
                    "coverage_events_28d": f.get("coverage_events_28d")})
    return out


def marketos_url(database_url: str, explicit: Optional[str] = None) -> str:
    """The marketos database lives in the same Postgres instance, so with no explicit URL it
    is DATABASE_URL pointed at database `marketos` (same host, same role)."""
    if explicit:
        return explicit
    from urllib.parse import urlsplit, urlunsplit
    u = urlsplit(database_url)
    return urlunsplit((u.scheme, u.netloc, "/marketos", u.query, u.fragment))


def main() -> None:
    """Daily job. DATABASE_URL is the source. The target is MARKETOS_DATABASE_URL, else the
    same instance's `marketos` database. MARKETOS_EXPORT=0 turns the write off (dry-run)."""
    import os
    import psycopg2
    db = os.getenv("DATABASE_URL")
    src = psycopg2.connect(db)
    src.autocommit = True
    history = "--backfill" in __import__("sys").argv
    if os.getenv("MARKETOS_EXPORT", "1") == "0":
        print(export_all(src, None, dry_run=True, history=history))
        return
    dst = psycopg2.connect(marketos_url(db, os.getenv("MARKETOS_DATABASE_URL")))
    try:
        print(export_all(src, dst, dry_run=False, history=history))
        dst.commit()
    finally:
        dst.close()


if __name__ == "__main__":
    main()
