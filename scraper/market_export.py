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


def link_index(prev_idx, prev_day: _dt.date, series: list[dict], day: _dt.date) -> Optional[float]:
    """Carry the stored index forward: prev_idx x (index[day] / index[prev_day]) from ONE chain.

    Each daily run chains a fresh window that starts at 100, so its raw index is not on the
    same base as yesterday's stored row (AMD read 100.3, 127.5, 97.4 on three days with 294
    roles throughout). Linking keeps `idx_same_store` one continuous series across rows.
    None when the window does not reach back to prev_day (the caller keeps the raw value)."""
    at = {r["d"]: r.get("index") for r in series}
    a, b = at.get(prev_day.isoformat()), at.get(day.isoformat())
    if prev_idx is None or not a or b is None:
        return None
    return round(float(prev_idx) * float(b) / float(a), 2)


def previous_rows(dst_conn, days: int = 45, schema: str = "marketos") -> dict:
    """{symbol: {date: features}} for our family over the last `days` days."""
    with dst_conn.cursor() as cur:
        cur.execute(f"SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date, features FROM {schema}.features "
                    "WHERE family = %s AND asof_ts > now() - %s * interval '1 day'", (FAMILY, days))
        out: dict = {}
        for sym, d, f in cur.fetchall():
            out.setdefault(sym, {})[d] = f
    return out


def link_rows(rows: list[dict], series_of: dict, prev: dict) -> int:
    """Rewrite each row's index keys (`series_of[symbol]` = {feature key: chain}) onto the
    base of that symbol's newest earlier stored row. Returns how many keys were linked."""
    n = 0
    for r in rows:
        day = r["asof_ts"].date()
        hist = prev.get(r["symbol"], {})
        earlier = [d for d in hist if d < day]
        if not earlier:
            continue
        pd = max(earlier)
        for key, ser in series_of.get(r["symbol"], {}).items():
            v = link_index(hist[pd].get(key), pd, ser, day)
            if v is not None and key in r["features"]:
                r["features"][key] = v
                n += 1
    return n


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
    out, skipped, series_of = [], [], {}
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
        series_of[sym] = {"idx_same_store": observed}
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
                series_of[BROADCAST_SYMBOL] = {f"{n}_idx": ser for n, ser in sl.items()}
        if dst_conn is not None:
            link_rows(out, series_of, previous_rows(dst_conn))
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


def _ranks(xs: list) -> list:
    """Average ranks (ties share), 1-based."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    out = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return out


def _block_bootstrap_ci(vals: list, block: int, n_boot: int = 2000, seed: int = 7) -> tuple:
    """95% percentile CI of the mean, resampling consecutive blocks of `block` observations so
    the overlap between neighbouring forward windows does not shrink the interval."""
    import random
    import statistics
    n = len(vals)
    if n < 2:
        return None, None
    block = max(1, min(block, n))
    rng = random.Random(seed)
    means = []
    for _ in range(n_boot):
        pick = []
        while len(pick) < n:
            st = rng.randrange(0, n - block + 1)
            pick.extend(vals[st:st + block])
        means.append(statistics.fmean(pick[:n]))
    means.sort()
    return means[int(0.025 * n_boot)], means[int(0.975 * n_boot) - 1]


def information_coefficient(signal: dict, closes: dict, horizon: int = 5, min_names: int = 6) -> dict:
    """Rank IC: per signal date, the Spearman correlation between the signal and the forward
    return `horizon` trading days ahead; then the mean across dates with a block-bootstrap 95% CI.

    Same inputs and date rules as `forward_spread`. `verdict` is deliberately conservative: it
    only says "positive"/"negative" when the whole CI sits on one side of zero AND there are at
    least MIN_IC_DATES dates; otherwise "not distinguishable from zero". Overlapping forward
    windows mean the dates are not independent; the block bootstrap accounts for that, a plain
    t-stat would not."""
    import statistics
    days = {s: sorted(c) for s, c in closes.items()}
    ics, names = [], []
    for d in sorted(signal):
        rows = []
        for sym, v in signal[d].items():
            ds = days.get(sym)
            if v is None or not ds or d not in closes[sym]:
                continue
            i = ds.index(d)
            if i + horizon >= len(ds) or not closes[sym][d]:
                continue
            rows.append((float(v), closes[sym][ds[i + horizon]] / closes[sym][d] - 1.0))
        if len(rows) < min_names:
            continue
        a, b = _ranks([r[0] for r in rows]), _ranks([r[1] for r in rows])
        if len(set(a)) < 2 or len(set(b)) < 2:
            continue
        ics.append(statistics.correlation(a, b))
        names.append(len(rows))
    out = {"horizon": horizon, "dates": len(ics), "names_per_date": round(statistics.mean(names), 1) if names else 0}
    if len(ics) < 2:
        return {**out, "mean_ic": None, "ci95": [None, None], "verdict": "not enough dates"}
    lo, hi = _block_bootstrap_ci(ics, block=max(horizon, 1))
    m = statistics.fmean(ics)
    if len(ics) < MIN_IC_DATES:
        verdict = f"not distinguishable from zero: only {len(ics)} dates (need {MIN_IC_DATES})"
    elif lo > 0:
        verdict = "positive: CI above zero (in-sample, one panel; not evidence of alpha)"
    elif hi < 0:
        verdict = "negative: CI below zero (in-sample, one panel)"
    else:
        verdict = "not distinguishable from zero"
    return {**out, "mean_ic": round(m, 4), "ci95": [round(lo, 4), round(hi, 4)], "verdict": verdict}


MIN_IC_DATES = 20


def event_study(events: list, closes: dict, horizon: int = 5, min_events: int = 8) -> dict:
    """Abnormal forward return after dated events.

    events: [{"symbol", "date", "type"}]. For each event the stock's forward return over
    `horizon` trading days from the event date's close, minus the median forward return of every
    other priced symbol over the same dates (a market proxy that excludes the event name).
    Reported per event type: n, mean abnormal return in percent, 95% block-bootstrap CI and a
    verdict. Fewer than `min_events` events per type gives no verdict, only the count."""
    import statistics
    days = {s: sorted(c) for s, c in closes.items()}

    def fwd(sym, d):
        ds = days.get(sym)
        if not ds or d not in closes[sym]:
            return None
        i = ds.index(d)
        if i + horizon >= len(ds) or not closes[sym][d]:
            return None
        return closes[sym][ds[i + horizon]] / closes[sym][d] - 1.0

    by_type: dict = {}
    for ev in events:
        r = fwd(ev["symbol"], ev["date"])
        if r is None:
            continue
        mkt = [x for s in closes if s != ev["symbol"] for x in [fwd(s, ev["date"])] if x is not None]
        if len(mkt) < 3:
            continue
        by_type.setdefault(ev["type"], []).append((ev["date"], r - statistics.median(mkt)))
    out = {}
    for t, rows in sorted(by_type.items()):
        rows.sort()
        vals = [x for _d, x in rows]
        if len(vals) < min_events:
            out[t] = {"n": len(vals), "mean_abnormal_pct": None, "ci95_pct": [None, None],
                      "verdict": f"too few events ({len(vals)} of {min_events} needed)"}
            continue
        lo, hi = _block_bootstrap_ci(vals, block=3)
        m = statistics.fmean(vals)
        v = ("positive: CI above zero" if lo > 0 else "negative: CI below zero" if hi < 0
             else "not distinguishable from zero")
        out[t] = {"n": len(vals), "mean_abnormal_pct": round(100 * m, 3),
                  "ci95_pct": [round(100 * lo, 3), round(100 * hi, 3)], "verdict": v}
    return {"horizon": horizon, "by_type": out,
            "note": "Descriptive. Abnormal = own return minus the median of the other priced names. "
                    "Events cluster in time and the panel is short, so intervals are wide on purpose."}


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
                   (h.asof_ts AT TIME ZONE 'UTC')::date, h.features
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


# --------------------------------------------------------------------------------------
# Earnings event study (#78 item 3): hiring before each report, against the panel.
# Descriptive only: a handful of reports and a panel that started 2026-09-06.
# --------------------------------------------------------------------------------------

PRE_FIELDS = ("chg_7d_pct", "chg_28d_pct")
_SLACK_DAYS = 3          # the row read for "the day before" may be this many days older


def report_events(cal_rows: Iterable[tuple]) -> dict:
    """[(symbol, asof_date, report_date)] -> {symbol: [report_date, ...]} (oldest first).

    Every calendar snapshot repeats the next report, and a date can move between snapshots
    (LMT 10-20 -> 10-22). Dates within 45 days of each other are one report; the date in
    the newest snapshot wins.
    """
    by_sym: dict = {}
    for sym, asof, rd in cal_rows:
        if rd is not None:
            by_sym.setdefault(sym, []).append((rd, asof))
    out = {}
    for sym, rows in by_sym.items():
        rows.sort()
        groups, cur = [], [rows[0]]
        for r in rows[1:]:
            if (r[0] - cur[-1][0]).days <= 45:
                cur.append(r)
            else:
                groups.append(cur)
                cur = [r]
        groups.append(cur)
        out[sym] = [max(g, key=lambda r: (r[1], r[0]))[0] for g in groups]
    return out


def _row_at_or_before(rows: dict, day: _dt.date) -> Optional[dict]:
    """rows: {date: features}. The newest row on or before `day`, within the slack."""
    best = None
    for d in sorted(rows):
        if d <= day:
            best = d
        else:
            break
    if best is None or (day - best).days > _SLACK_DAYS:
        return None
    return rows[best]


def pre_report_hiring(sym: str, day: _dt.date, rows_by_sym: dict) -> dict:
    """What the export said about `sym` on `day` (the day before a report, or today for an
    upcoming one), next to the median of every other exported ticker on the same day.

    Uses each row's own 7d/28d change, never differences of `idx_same_store` across rows:
    every row is computed from its own chain, so these are point-in-time numbers a fund
    could have read that morning. A 28d change the export suppressed for a coverage event
    stays None here."""
    own = _row_at_or_before(rows_by_sym.get(sym, {}), day) or {}
    out = {"coverage_events_28d": own.get("coverage_events_28d"),
           "open_roles": own.get("open_roles")}
    peers = [r for s, rows in rows_by_sym.items() if s != sym and not s.startswith("_")
             for r in [_row_at_or_before(rows, day)] if r]
    for k in PRE_FIELDS:
        vals = [float(r[k]) for r in peers if r.get(k) is not None]
        bench = round(_median(vals), 2) if vals else None
        mine = own.get(k)
        out[k] = {"own": mine, "panel_median": bench, "n_peers": len(vals),
                  "abnormal": (round(float(mine) - bench, 2)
                               if mine is not None and bench is not None else None)}
    return out


def _median(xs: list) -> float:
    import statistics
    return statistics.median(xs)


def price_reaction(closes: dict, report: _dt.date) -> dict:
    """Close before the report day to the first close after it (covers both a pre-market and
    an after-close report), and to the fifth close after it. `closes` is cleaned
    ({date: close}, see `clean_closes`)."""
    days = sorted(closes)
    before = [d for d in days if d < report]
    after = [d for d in days if d > report]
    if not before or not after:
        return {"px_reaction_pct": None, "px_5d_pct": None}
    base = closes[before[-1]]
    return {"px_reaction_pct": _pct(base, closes[after[0]]),
            "px_5d_pct": _pct(base, closes[after[4]]) if len(after) >= 5 else None}


def earnings_study(dst_conn, today: Optional[_dt.date] = None) -> dict:
    """Hiring momentum before every report market-os knows about that falls inside our
    panel, with the price reaction next to it, plus upcoming reports with momentum to date.
    Read-only. Descriptive: a handful of reports, never a statistical claim."""
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    with dst_conn.cursor() as cur:
        cur.execute("SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date, (features ->> 'report_date')::date "
                    "FROM marketos.features WHERE family = 'earnings_calendar'")
        cal = report_events(cur.fetchall())
        cur.execute("SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date, features FROM marketos.features "
                    "WHERE family = %s", (FAMILY,))
        rows_by_sym: dict = {}
        for sym, d, f in cur.fetchall():
            rows_by_sym.setdefault(sym, {})[d] = f
        cur.execute("SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date, (features ->> 'close')::float, "
                    "(features ->> 'volume')::float FROM marketos.features "
                    "WHERE family = 'ohlcv' AND symbol = ANY(%s)", (sorted(cal),))
        raw: dict = {}
        for sym, d, px, vol in cur.fetchall():
            if px is not None:
                raw.setdefault(sym, {})[d] = (px, vol)
    closes = {s: clean_closes(r)[0] for s, r in raw.items()}
    starts = [min(r) for s, r in rows_by_sym.items() if r and not s.startswith("_")]
    panel_start = min(starts) if starts else None
    past, upcoming, not_in_panel = [], [], set()
    for sym, dates in sorted(cal.items()):
        if sym not in rows_by_sym:
            not_in_panel.add(sym)
            continue
        for rd in dates:
            if panel_start is None or rd <= panel_start + _dt.timedelta(days=_WEEK):
                continue          # no hiring history before this report
            row = {"symbol": sym, "report_date": rd.isoformat()}
            if rd <= today:
                row.update(pre=pre_report_hiring(sym, rd - _dt.timedelta(days=1), rows_by_sym),
                           **price_reaction(closes.get(sym, {}), rd))
                past.append(row)
            else:
                row.update(days_to_report=(rd - today).days,
                           pre=pre_report_hiring(sym, today, rows_by_sym))
                upcoming.append(row)
    past.sort(key=lambda r: r["report_date"], reverse=True)
    upcoming.sort(key=lambda r: r["report_date"])
    return {"asof": today.isoformat(), "panel_start": panel_start.isoformat() if panel_start else None,
            "fields": list(PRE_FIELDS), "past": past, "upcoming": upcoming,
            "calendar_symbols": sorted(cal), "not_in_panel": sorted(not_in_panel),
            "note": "Descriptive only: too few reports for any statistical claim."}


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
