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
Rows computed for days that already passed carry `"backfilled": true`. A row is settled the
morning after its day: later runs leave it alone, and a deliberate rewrite (`--backfill --revise`)
raises its `revision` and keeps `first_knowledge_ts`. A ticker that shrinks under MIN_ROLES keeps
its row (`below_floor`, no percentages), so the panel is not made of survivors.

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


CHANGE_RULE = "same_store_2026_12"      # hiring_signals.change; rows without it used the chained index


def build_feature_row(series: list[dict], shares: Optional[dict] = None,
                      n_companies: int = 0, changes: Optional[dict] = None) -> Optional[dict]:
    """Features for the LAST day of `series` (`intel.series(...)["series"]`, oldest first).

    Returns None when the entity is too small or there is no history to chain. Changes use
    `hiring_signals.change` when given ({7: ..., 28: ...}), so a stored feature is the number
    the Screener and Signals show for that name and day; the market-wide slices, which leave
    employers out one day at a time, use the chained same-store index.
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
    if changes:
        c7, c28 = changes[_WEEK], changes[_MONTH]
        f.update({"chg_7d_pct": c7["chg_pct"], "chg_28d_pct": c28["chg_pct"], "change_rule": CHANGE_RULE,
                  "before_7d": c7["before"], "after_7d": c7["after"], "mark_7d": c7["mark"],
                  "before_28d": c28["before"], "after_28d": c28["after"], "mark_28d": c28["mark"],
                  "opened_7d": c7["opened"], "closed_7d": c7["closed"]})
    for k, v in sorted((shares or {}).items()):
        f[f"share_{k}"] = v
    return f


def floor_row(series: list[dict], n_companies: int = 0) -> Optional[dict]:
    """The row of a published ticker whose last observed day is under MIN_ROLES: the count, and no
    percentage. None when it is not under the floor."""
    seen = [r for r in series if r.get("level") is not None]
    if not seen or seen[-1]["level"] >= MIN_ROLES:
        return None
    idx = seen[-1].get("index")
    return {"open_roles": int(seen[-1]["level"]), "below_floor": True, "idx_same_store": idx if idx and idx > 1 else None,
            "chg_7d_pct": None, "chg_28d_pct": None, "n_companies": int(n_companies), "history_days": len(seen)}


def changes_for(conn, panel, companies: list, day: _dt.date) -> dict:
    import hiring_signals
    import intel
    return {n: hiring_signals.change(panel, companies, day, n, shared=intel.shared_moves(conn, day, n)["ratios"])
            for n in (_WEEK, _MONTH)}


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


# A day's row may be replaced until the day after it is over; from then on only on purpose.
_OPEN = "EXCLUDED.knowledge_ts < features.asof_ts + interval '1 day 1 second'"
_UPSERT = f"""
INSERT INTO features (symbol, asof_ts, knowledge_ts, family, features)
VALUES (%s, %s, %s, %s, %s::jsonb)
ON CONFLICT (symbol, asof_ts, family) DO UPDATE
   SET knowledge_ts = EXCLUDED.knowledge_ts,
       features = CASE WHEN {_OPEN} THEN EXCLUDED.features ELSE EXCLUDED.features || jsonb_build_object(
           'revision', COALESCE((features.features ->> 'revision')::int, 1) + 1,
           'first_knowledge_ts', COALESCE(features.features ->> 'first_knowledge_ts', features.knowledge_ts::text)) END
 WHERE ({_OPEN} OR %s) AND features.family = %s;
"""


def delete_stale(conn, asof_ts, keep_symbols: list, schema: str = "marketos") -> int:
    """Remove OUR rows for this asof day whose symbol is no longer exported (it was
    suppressed by a quality rule). Family-scoped; never touches another family."""
    with conn.cursor() as cur:
        cur.execute(f"SET LOCAL search_path TO {schema}, public;")
        cur.execute("DELETE FROM features WHERE family = %s AND asof_ts = %s "
                    "AND NOT (symbol = ANY(%s));", (FAMILY, asof_ts, list(keep_symbols)))
        return cur.rowcount


def write_features(conn, rows: Iterable[dict], schema: str = "marketos", revise: bool = False) -> int:
    """Upsert rows into `<schema>.features`. Refuses any family but `employed_hiring`. A settled
    row is replaced only with `revise`."""
    n = 0
    with conn.cursor() as cur:
        cur.execute(f"SET LOCAL search_path TO {schema}, public;")
        for r in rows:
            if r["family"] != FAMILY:
                raise ValueError(f"market_export only writes family {FAMILY!r}, got {r['family']!r}")
            cur.execute(_UPSERT, (r["symbol"], r["asof_ts"], r["knowledge_ts"], r["family"],
                                  json.dumps(r["features"], sort_keys=True), revise, FAMILY))
            n += cur.rowcount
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


def published_symbols(dst_conn, schema: str = "marketos") -> set:
    """Every symbol that ever had a row of ours."""
    with dst_conn.cursor() as cur:
        cur.execute(f"SELECT DISTINCT symbol FROM {schema}.features WHERE family = %s", (FAMILY,))
        return {s for (s,) in cur.fetchall()}


def link_rows(rows: list[dict], series_of: dict, prev: dict) -> int:
    """Rewrite each row's index keys (`series_of[symbol]` = {feature key: chain}) onto the
    base of that symbol's newest earlier stored row. Returns how many keys were linked."""
    n = 0
    for r in rows:
        day = r["asof_ts"].date()
        hist = prev.get(r["symbol"], {})
        for key, ser in series_of.get(r["symbol"], {}).items():
            pd = max((d for d in hist if d < day and hist[d].get(key) is not None), default=None)
            if pd is None:
                continue
            v = link_index(hist[pd].get(key), pd, ser, day)
            if v is not None and key in r["features"]:
                r["features"][key] = v
                n += 1
    return n


def export_all(src_conn, dst_conn, days: int = 35, now: Optional[_dt.datetime] = None,
               dry_run: bool = True, history: bool = False, revise: bool = False) -> dict:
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
    published = published_symbols(dst_conn) if dst_conn is not None else set()
    for t in listing.get("tickers", []):
        sym = to_market_symbol(t["ticker"])
        if not sym:
            skipped.append(t["ticker"])
            continue
        ent = intel.resolve_entity(src_conn, "T:" + t["ticker"])
        ser = intel.series(src_conn, ent["companies"], 180 if history else days)["series"]
        mix = intel.mix(src_conn, ent["companies"])
        observed = [r for r in ser if r.get("level") is not None]
        if not observed:
            continue
        day = _dt.date.fromisoformat(observed[-1]["d"])
        panel = intel.load_panel(src_conn, ent["companies"], intel.MAX_DAYS if history else _MONTH, day)
        feat = build_feature_row(ser, function_shares(mix.get("function", {}), mix["open_roles"]),
                                 t.get("companies", 0), changes_for(src_conn, panel, ent["companies"], day))
        if feat is None and (sym in published or history):
            feat = floor_row(ser, t.get("companies", 0))
        if feat is None:
            continue
        if history:
            started = sym in published
            for i in range(len(observed)):
                hist = build_feature_row(observed[:i + 1], None, t.get("companies", 0),
                                         changes_for(src_conn, panel, ent["companies"], _dt.date.fromisoformat(observed[i]["d"])))
                started = started or hist is not None
                if hist is None and started:
                    hist = floor_row(observed[:i + 1], t.get("companies", 0))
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
        written = write_features(dst_conn, out, revise=revise)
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
# Price tests: does a hiring signal rank forward returns? (pure; the runner supplies the data)
#
# The bar is the one we ask a buyer to hold us to. A position is entered at the first session
# open (else close) after the row existed, never on its as-of day. Rows we back-filled are left out.
# Signal dates are weekly and a horizon's windows never overlap. Every signal, horizon and event
# type of the run is corrected together, and the run says how small an effect it could have seen.
# --------------------------------------------------------------------------------------

# exchange -> (time zone, open, close). Entry times are compared in UTC, daylight saving included.
SESSIONS = {"US": ("America/New_York", _dt.time(9, 30), _dt.time(16, 0)),
            "IN": ("Asia/Kolkata", _dt.time(9, 15), _dt.time(15, 30))}
MIN_DATES = 20            # independent signal dates below which nothing is called an effect
MIN_EVENTS = 8
ALPHA = 0.05              # on the q-value, across the whole run
POWER_Z = 2.8             # 80% power at 5% two-sided: z(0.975) + z(0.8)


def clean_bars(raw: dict) -> tuple[dict, dict]:
    """{date: (open, close, volume)} -> ({date: (open, close)}, {"carry": n, "spike": n}).

    The market-os price store writes a row every calendar day, so weekends and holidays
    repeat the last session's bar (same close and volume), and some rows are plainly another
    instrument or a partial bar. Neither is a trading day: carried bars are dropped, and a
    close more than 30% off the median of its four nearest neighbours is dropped as a spike.
    Reported, never written back: the price store is not ours.
    """
    import statistics
    kept, carry = [], 0
    for d in sorted(raw):
        _o, c, v = raw[d]
        if c is None or c <= 0:
            continue
        if kept and raw[kept[-1]][1:] == (c, v):
            carry += 1
            continue
        kept.append(d)
    out, spikes = {}, 0
    for i, d in enumerate(kept):
        nb = [raw[kept[j]][1] for j in range(max(0, i - 2), min(len(kept), i + 3)) if j != i]
        if len(nb) >= 2 and abs(raw[d][1] / statistics.median(nb) - 1) > 0.30:
            spikes += 1
            continue
        o = raw[d][0]
        # An open far from its own close is a bad print; the close is used instead.
        out[d] = (o if o and abs(o / raw[d][1] - 1) <= 0.30 else None, raw[d][1])
    return out, {"carry": carry, "spike": spikes}


def clean_closes(raw: dict) -> tuple[dict, dict]:
    """clean_bars for callers that only have (close, volume)."""
    bars, dropped = clean_bars({d: (None, c, v) for d, (c, v) in raw.items()})
    return {d: b[1] for d, b in bars.items()}, dropped


def forward_return(bars: dict, known: _dt.datetime, horizon: int, market: str = "US") -> Optional[float]:
    """Return from the first price a reader could have traded at after `known` to the close
    `horizon` sessions on. None when the later price does not exist yet."""
    from zoneinfo import ZoneInfo
    tz, t_open, t_close = SESSIONS.get(market, SESSIONS["US"])
    zone, days = ZoneInfo(tz), sorted(bars)
    here = known.astimezone(zone).date()
    for i, d in enumerate(days):
        if d < here:
            continue
        if bars[d][0] and _dt.datetime.combine(d, t_open, zone) > known:
            j = i + horizon - 1
            return bars[days[j]][1] / bars[d][0] - 1.0 if j < len(days) else None
        if _dt.datetime.combine(d, t_close, zone) > known:
            j = i + horizon
            return bars[days[j]][1] / bars[d][1] - 1.0 if j < len(days) else None
    return None


def _week(d: _dt.date) -> int:
    """Weeks ending Wednesday, numbered."""
    return (d.toordinal() + 3) // 7


def signal_weeks(rows: Iterable[dict], horizon: int = 5) -> dict:
    """{week: {symbol: row}}: each name's newest row of the week, for weeks far enough apart that
    windows of `horizon` sessions cannot overlap."""
    step = max(1, -(-horizon // 5))
    out: dict = {}
    for r in sorted(rows, key=lambda r: r["asof"]):
        out.setdefault(_week(r["asof"]), {})[r["symbol"]] = r
    if not out:
        return {}
    first = min(out)
    return {w: v for w, v in out.items() if (w - first) % step == 0}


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


MIN_FOR_INTERVAL = 8          # dates


def block_bootstrap(vals: list, block: int = 2, n_boot: int = 2000, seed: int = 7) -> dict:
    """Mean of a dated series with a studentised circular block bootstrap: {"mean", "ci95", "p"}.

    Blocks wrap around, so the first and last weeks are drawn as often as the rest. Studentised
    because with twenty-odd weeks a plain bootstrap calls noise significant too often."""
    import numpy as np
    x = np.asarray(vals, dtype=float)
    n = len(x)
    if n < 3 or float(x.std()) == 0.0:
        return {"mean": float(x.mean()) if n else None, "ci95": [None, None], "p": None}
    block = max(1, min(block, n // 2))
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n, size=(n_boot, -(-n // block)))
    idx = ((starts[:, :, None] + np.arange(block)) % n).reshape(n_boot, -1)[:, :n]
    pick = x[idx]
    m, se = float(x.mean()), float(x.std(ddof=1)) / n ** 0.5
    sd = pick.std(axis=1, ddof=1)
    t = (pick.mean(axis=1) - m) / (np.where(sd > 0, sd, np.inf) / n ** 0.5)
    lo, hi = np.quantile(t, [0.025, 0.975])
    # With a handful of dates some draws have no spread at all, and an interval built on them says nothing (the first run,
    # on 3 dates, printed trillions for a correlation).
    return {"mean": m, "ci95": [m - float(hi) * se, m - float(lo) * se] if n >= MIN_FOR_INTERVAL else [None, None],
            "p": float((1 + np.sum(np.abs(t) >= abs(m / se))) / (n_boot + 1))}


def rank_ic(rows: Iterable[dict], bars: dict, horizon: int, min_names: int = 6, markets: Optional[dict] = None) -> dict:
    """Per signal week, the Spearman correlation between the signal and what the names then did."""
    import statistics
    ics, names = [], []
    for w, by_sym in sorted(signal_weeks(rows, horizon).items()):
        pts = []
        for sym, r in by_sym.items():
            if r["value"] is None or sym not in bars:
                continue
            f = forward_return(bars[sym], r["known"], horizon, (markets or {}).get(sym, "US"))
            if f is not None:
                pts.append((float(r["value"]), f))
        if len(pts) < min_names:
            continue
        a, b = _ranks([p[0] for p in pts]), _ranks([p[1] for p in pts])
        if len(set(a)) > 1 and len(set(b)) > 1:
            ics.append(statistics.correlation(a, b))
            names.append(len(pts))
    n = statistics.fmean(names) if names else 0.0
    b = block_bootstrap(ics)
    return {"test": "rank_ic", "horizon": horizon, "dates": len(ics), "names_per_date": round(n, 1),
            "effect": b["mean"], "ci95": b["ci95"], "p": b["p"],
            # The smallest true correlation this many weeks and names would have found.
            "detectable": round(POWER_Z / (len(ics) * (n - 1)) ** 0.5, 3) if len(ics) and n > 1 else None}


def event_returns(events: Iterable[dict], bars: dict, horizon: int, markets: Optional[dict] = None) -> list[dict]:
    """Per event type: the name's forward return less the median of the other priced names from the
    same moment, averaged within each week (events cluster), then tested across weeks."""
    import statistics
    by: dict = {}
    mk = markets or {}
    for ev in events:
        own = forward_return(bars.get(ev["symbol"], {}), ev["known"], horizon, mk.get(ev["symbol"], "US"))
        rest = [f for s, b in bars.items() if s != ev["symbol"]
                for f in [forward_return(b, ev["known"], horizon, mk.get(s, "US"))] if f is not None]
        if own is None or len(rest) < 3:
            continue
        by.setdefault(ev["type"], {}).setdefault(_week(ev["asof"]), []).append(own - statistics.median(rest))
    out = []
    for kind, weeks in sorted(by.items()):
        step = max(1, -(-horizon // 5))
        used = [w for w in sorted(weeks) if (w - min(weeks)) % step == 0]
        n = sum(len(weeks[w]) for w in used)
        vals = [statistics.fmean(weeks[w]) for w in used]
        b = block_bootstrap(vals) if n >= MIN_EVENTS else {"mean": None, "ci95": [None, None], "p": None}
        sd = statistics.stdev(vals) if len(vals) > 1 else None
        out.append({"test": "event:" + kind, "horizon": horizon, "dates": len(vals), "events": n, "effect": b["mean"],
                    "ci95": b["ci95"], "p": b["p"],
                    "detectable": round(POWER_Z * sd / len(vals) ** 0.5, 4) if sd else None})
    return out


def price_tests(signals: dict, bars: dict, events: Iterable[dict] = (), horizons=(1, 5, 10), min_names: int = 6,
                markets: Optional[dict] = None) -> dict:
    """Every test of one run, corrected together.

    signals: {name: [{"symbol", "asof", "known", "value", "backfilled"}]}; bars: {symbol: clean
    bars}; events: [{"symbol", "asof", "known", "type"}]. `known` is the row's knowledge_ts."""
    from hiring_signals import bh_q
    live, dropped = {}, 0
    for name, rows in signals.items():
        live[name] = [r for r in rows if not r.get("backfilled")]
        dropped = max(dropped, len(rows) - len(live[name]))
    tests = [{"signal": n, **rank_ic(rows, bars, h, min_names, markets)} for n, rows in live.items() for h in horizons]
    events = [e for e in events if not e.get("backfilled")]
    tests += [{"signal": "events", **t} for h in horizons for t in event_returns(events, bars, h, markets)]
    judged = [t for t in tests if t["p"] is not None]
    for t, q in zip(judged, bh_q([t["p"] for t in judged])):
        t["q"] = round(q, 4)
    for t in tests:
        t.setdefault("q", None)
        if t["p"] is None:
            t["verdict"] = "not enough data"
        elif t["dates"] < MIN_DATES:
            t["verdict"] = f"not distinguishable from zero: {t['dates']} independent dates, {MIN_DATES} needed"
        elif t["q"] <= ALPHA:
            t["verdict"] = ("positive" if t["effect"] > 0 else "negative") + " (in-sample, one panel; not evidence of alpha)"
        else:
            t["verdict"] = "not distinguishable from zero"
    return {"tests": tests, "n_tests": len(judged), "backfilled_rows_left_out": dropped, "alpha": ALPHA,
            "effects": sum(1 for t in tests if t["verdict"].startswith(("positive", "negative"))),
            "method": ("Entry at the first session open, else close, after the row was computed. Weekly signal dates whose "
                       "windows do not overlap. Studentised circular block bootstrap; Benjamini-Hochberg over every test "
                       "listed. `detectable` is the true effect this sample would find four times in five.")}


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
    every row carries its own change. `reconstructed` is true when the row was back-filled
    after the fact: nobody could have read it that morning. A change the export withheld
    stays None here."""
    own = _row_at_or_before(rows_by_sym.get(sym, {}), day) or {}
    out = {"coverage_events_28d": own.get("coverage_events_28d"),
           "open_roles": own.get("open_roles"), "reconstructed": bool(own.get("backfilled"))}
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


def next_reports(dst_conn, symbols: list, days: int, today: Optional[_dt.date] = None) -> list[dict]:
    """The next report of each symbol that falls within `days`, soonest first."""
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    with dst_conn.cursor() as cur:
        cur.execute("SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date, (features ->> 'report_date')::date FROM marketos.features "
                    "WHERE family = 'earnings_calendar' AND symbol = ANY(%s)", (symbols,))
        cal = report_events(cur.fetchall())
    out = [{"symbol": s, "report_date": d.isoformat(), "days_to_report": (d - today).days}
           for s, ds in cal.items() for d in ds[-1:] if today <= d <= today + _dt.timedelta(days=days)]
    return sorted(out, key=lambda r: (r["report_date"], r["symbol"]))


def report_dates(dst_conn, symbol: str) -> list[str]:
    """Every report date we hold for one symbol, oldest first, the next one included."""
    with dst_conn.cursor() as cur:
        cur.execute("SELECT symbol, (asof_ts AT TIME ZONE 'UTC')::date, (features ->> 'report_date')::date FROM marketos.features "
                    "WHERE family = 'earnings_calendar' AND symbol = %s", (to_market_symbol(symbol),))
        cal = report_events(cur.fetchall())
    return [d.isoformat() for ds in cal.values() for d in ds]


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
            "reconstructed_reports": sorted(f"{r['symbol']} {r['report_date']}" for r in past if r["pre"]["reconstructed"]),
            "note": "Descriptive only: too few reports for any statistical claim. Reports marked reconstructed use "
                    "hiring rows we computed later, not numbers anyone could have read before the report."}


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
    import sys
    import psycopg2
    db = os.getenv("DATABASE_URL")
    src = psycopg2.connect(db)
    src.autocommit = True
    history, revise = ("--backfill" in sys.argv), ("--revise" in sys.argv)
    if os.getenv("MARKETOS_EXPORT", "1") == "0":
        print(export_all(src, None, dry_run=True, history=history))
        return
    dst = psycopg2.connect(marketos_url(db, os.getenv("MARKETOS_DATABASE_URL")))
    try:
        print(export_all(src, dst, dry_run=False, history=history, revise=revise))
        dst.commit()
    finally:
        dst.close()


if __name__ == "__main__":
    main()
