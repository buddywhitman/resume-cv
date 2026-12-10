"""Hiring momentum, baseline z-scores and dated events for one entity. Pure functions, no I/O.

Input is `intel.series(...)["series"]` (oldest first: d, index, level, opened, closed,
new_boards, coverage_steps) and, for mix events, `company_daily`-shaped rows
(d, by_country, by_city, by_seniority).

HONESTY RULES (docs/signals.md)
-------------------------------
* A change whose window holds a source event (a board we added or a reader that changed:
  `new_boards`, `coverage_steps`) is left blank, and an event in that window is not emitted.
  That is our crawler moving, not the employer.
* A z-score needs history. Below MIN_Z_SAMPLES prior weekly changes it is None and says why.
  The samples are overlapping 7-day windows, so the z-score ranks how unusual a week is
  against the company's own past. It is not a p-value.
* An event carries `confidence` (high, medium, low) and the `basis` numbers it came from, so a
  consumer can re-derive it. No event is ever a forecast.
"""
from __future__ import annotations

import datetime as _dt
import statistics
from typing import Any, Optional

MIN_ROLES = 10            # below this a percentage change is mostly noise
MIN_Z_SAMPLES = 8         # prior weekly changes needed before a z-score is published
Z_STD_FLOOR = 1.0         # percentage points; stops a very quiet history inflating z
SURGE_PCT, FREEZE_RATIO, REMOVAL_SHARE = 20.0, 0.2, 0.30
COOLDOWN_DAYS = 14        # one event of a type per fortnight, so a ramp is one surge, not seven
NEW_GEO_MIN = 3           # roles in a country or city never seen before to call it new
LEAD_KEY = "lead_exec"
MIN_GROUP = 8             # smallest group a percentile is published for
EVENT_TYPES = ("surge", "freeze", "mass_removal", "new_geography", "leadership_hiring")


def _d(s) -> _dt.date:
    return s if isinstance(s, _dt.date) else _dt.date.fromisoformat(str(s)[:10])


def _pct(then, now) -> Optional[float]:
    if then is None or now is None or not then:
        return None
    return round(100.0 * (float(now) - float(then)) / float(then), 2)


def _at(series: list[dict], day: _dt.date) -> Optional[dict]:
    """Newest point on or before `day`."""
    best = None
    for r in series:
        if _d(r["d"]) <= day:
            best = r
        else:
            break
    return best


def _source_events(series: list[dict], lo: _dt.date, hi: _dt.date) -> int:
    """Crawler events in (lo, hi]."""
    return sum(int(r.get("coverage_steps") or 0) + int(r.get("new_boards") or 0)
               for r in series if lo < _d(r["d"]) <= hi)


def _change(series: list[dict], day: _dt.date, days: int) -> Optional[float]:
    """Chained-index % change over `days` ending `day`; None across a source event or a gap."""
    now, then = _at(series, day), _at(series, day - _dt.timedelta(days=days))
    if not now or not then or now is then or _d(now["d"]) != day:
        return None
    if (day - _d(then["d"])).days > days + 1:        # history does not reach back that far
        return None
    if _source_events(series, _d(then["d"]), day):
        return None
    return _pct(then.get("index"), now.get("index"))


def weekly_baseline(series: list[dict], upto: _dt.date) -> list[float]:
    """Every 7-day change that ENDED on or before `upto`, source events excluded."""
    out = []
    for r in series:
        t = _d(r["d"])
        if t > upto:
            break
        c = _change(series, t, 7)
        if c is not None:
            out.append(c)
    return out


def zscore(value: Optional[float], base: list[float]) -> tuple[Optional[float], Optional[str]]:
    """(z, reason). Reason is set exactly when z is None."""
    if value is None:
        return None, "no_current_change"
    if len(base) < MIN_Z_SAMPLES:
        return None, f"history_short:{len(base)}_of_{MIN_Z_SAMPLES}"
    sd = max(statistics.pstdev(base), Z_STD_FLOOR)
    return round((value - statistics.fmean(base)) / sd, 2), None


def percentile(value: Optional[float], population: list[float]) -> Optional[float]:
    """Share of `population` at or below `value`, 0-100. None when either side is missing."""
    pop = [p for p in population if p is not None]
    if value is None or not pop:
        return None
    return round(100.0 * sum(1 for p in pop if p <= value) / len(pop), 1)


def momentum(series: list[dict]) -> Optional[dict]:
    """Features for the LAST day of the series, or None when it is too small to read."""
    s = list(series)
    while s and s[-1].get("level") is None:        # a day the scrape had not touched yet
        s.pop()
    if not s or (s[-1].get("level") or 0) < MIN_ROLES:
        return None
    day = _d(s[-1]["d"])
    c7, c28, c90 = (_change(s, day, n) for n in (7, 28, 90))
    base = weekly_baseline(s, day - _dt.timedelta(days=7))      # prior weeks only: no self-reference
    z, why = zscore(c7, base)
    wk = [r for r in s if day - _dt.timedelta(days=7) < _d(r["d"]) <= day]
    return {
        "as_of": day.isoformat(),
        "open_roles": int(s[-1]["level"]),
        "chg_7d_pct": c7, "chg_28d_pct": c28, "chg_90d_pct": c90,
        "z_7d": z, "z_samples": len(base), "z_blank_reason": why,
        "net_openings_7d": int(sum(r.get("opened") or 0 for r in wk) - sum(r.get("closed") or 0 for r in wk)),
        "opened_7d": int(sum(r.get("opened") or 0 for r in wk)),
        "closed_7d": int(sum(r.get("closed") or 0 for r in wk)),
        "source_events_28d": _source_events(s, day - _dt.timedelta(days=28), day),
        "history_days": len(s),
    }


def _event(kind: str, day: _dt.date, magnitude: float, confidence: str, **basis) -> dict:
    return {"type": kind, "date": day.isoformat(), "magnitude": round(magnitude, 2),
            "confidence": confidence, "basis": basis}


def flow_events(series: list[dict]) -> list[dict]:
    """surge, freeze, mass_removal, dated on the day the condition first holds."""
    out, last_at = [], {}
    for r in series:
        t = _d(r["d"])
        lvl = r.get("level")
        if lvl is None:
            continue
        lo7 = t - _dt.timedelta(days=7)
        if _source_events(series, lo7, t):                    # our crawler moved: no employer event
            continue
        found = []
        c7 = _change(series, t, 7)
        if c7 is not None and c7 >= SURGE_PCT and lvl >= MIN_ROLES:
            z, _ = zscore(c7, weekly_baseline(series, lo7))
            conf = "low" if z is None else "high" if z >= 3 else "medium" if z >= 2 else None
            if conf:
                found.append(_event("surge", t, c7, conf, chg_7d_pct=c7, z_7d=z, open_roles=int(lvl)))
        win = [x for x in series if lo7 < _d(x["d"]) <= t]
        prior = [x for x in series if t - _dt.timedelta(days=35) < _d(x["d"]) <= lo7]
        if len(win) >= 6 and len(prior) >= 24 and lvl >= 20:
            o7 = sum(x.get("opened") or 0 for x in win)
            wk_avg = sum(x.get("opened") or 0 for x in prior) / (len(prior) / 7.0)
            if wk_avg >= 5 and o7 <= FREEZE_RATIO * wk_avg:
                found.append(_event("freeze", t, -100.0 * (1 - o7 / wk_avg), "medium",
                                    opened_7d=int(o7), prior_weekly_opened=round(wk_avg, 1), open_roles=int(lvl)))
        then = _at(series, lo7)
        if then and then is not r and (then.get("level") or 0) >= 20:
            c7n = sum(x.get("closed") or 0 for x in win)
            share = c7n / float(then["level"])
            if share >= REMOVAL_SHARE:
                o7n = sum(x.get("opened") or 0 for x in win)
                found.append(_event("mass_removal", t, -100.0 * share,
                                    "high" if o7n <= c7n * 0.25 else "medium",
                                    closed_7d=int(c7n), opened_7d=int(o7n), open_roles_start=int(then["level"])))
        for e in found:
            prev = last_at.get(e["type"])
            if prev is None or (t - prev).days >= COOLDOWN_DAYS:
                out.append(e)
                last_at[e["type"]] = t
    return out


def _keys(row: dict, col: str) -> dict:
    v = row.get(col) or {}
    return {k: int(n or 0) for k, n in v.items()}


def mix_events(rows: list[dict], min_history_days: int = 28) -> list[dict]:
    """new_geography (country or city) and leadership_hiring from observed `company_daily` rows.

    A place is new when it held zero roles on every observed day of the prior `min_history_days`
    and holds NEW_GEO_MIN or more now. Leadership: today's `lead_exec` count is at least three
    above, and at least double, the prior-window median. Needs a full prior window of observed
    days; before that nothing is emitted."""
    rows = sorted((r for r in rows if r.get("observed", True)), key=lambda r: _d(r["d"]))
    out, last_at = [], {}
    for i, r in enumerate(rows):
        t = _d(r["d"])
        prior = [x for x in rows[:i] if t - _dt.timedelta(days=min_history_days) <= _d(x["d"]) < t]
        if len(prior) < min_history_days // 2 or (t - _d(prior[0]["d"])).days < min_history_days - 3:
            continue
        for col, label in (("by_country", "country"), ("by_city", "city")):
            seen = set().union(*[{k for k, n in _keys(x, col).items() if n} for x in prior])
            for k, n in _keys(r, col).items():
                if n >= NEW_GEO_MIN and k not in seen and (label, k) not in last_at:
                    out.append(_event("new_geography", t, n, "medium", scope=label, place=k, roles=n))
                    last_at[(label, k)] = t
        now = _keys(r, "by_seniority").get(LEAD_KEY, 0)
        med = statistics.median(_keys(x, "by_seniority").get(LEAD_KEY, 0) for x in prior)
        if now - med >= 3 and now >= 2 * max(med, 1):
            prev = last_at.get("lead")
            if prev is None or (t - prev).days >= COOLDOWN_DAYS:
                out.append(_event("leadership_hiring", t, now - med, "medium", lead_exec_now=now, prior_median=med))
                last_at["lead"] = t
    return out


def mix_shift(rows: list[dict], col: str, recent_days: int = 7, base_days: int = 28, top: int = 5,
              min_share: float = 5.0, min_days: int = 4) -> dict:
    """How the entity's role mix on `col` (by_function, by_skill, by_country, ...) moved.

    Share = key's roles over all roles in that dimension, pooled over the observed days of each
    window: the last `recent_days` against the `base_days` before them. Shift = recent share minus
    base share in percentage points. Keys under `min_share` percent in both windows are ignored; a
    window with fewer than `min_days` observed days returns no shift (`reason` says so). This is
    descriptive: a skill column counts roles mentioning the skill, so shares do not sum to 100."""
    rows = sorted((r for r in rows if r.get("observed", True) and r.get(col)), key=lambda r: _d(r["d"]))
    if not rows:
        return {"col": col, "shifts": [], "reason": "no_observed_days"}
    last = _d(rows[-1]["d"])
    rec = [r for r in rows if last - _dt.timedelta(days=recent_days) < _d(r["d"]) <= last]
    base = [r for r in rows if last - _dt.timedelta(days=recent_days + base_days) < _d(r["d"]) <= last - _dt.timedelta(days=recent_days)]
    if len(rec) < min_days or len(base) < min_days:
        return {"col": col, "shifts": [], "reason": f"history_short:{len(rec)}_recent_{len(base)}_base_days"}

    def share(win):
        tot, agg = 0, {}
        for r in win:
            for k, n in (r.get(col) or {}).items():
                n = int(n or 0)
                agg[k] = agg.get(k, 0) + n
                tot += n
        return {k: 100.0 * n / tot for k, n in agg.items()} if tot else {}

    a, b = share(rec), share(base)
    out = []
    for k in set(a) | set(b):
        ra, rb = a.get(k, 0.0), b.get(k, 0.0)
        if max(ra, rb) >= min_share:
            out.append({"key": k, "share_now": round(ra, 1), "share_before": round(rb, 1), "shift_pp": round(ra - rb, 1)})
    out.sort(key=lambda x: -abs(x["shift_pp"]))
    return {"col": col, "recent_days": recent_days, "base_days": base_days, "shifts": out[:top], "reason": None}


def detect_events(series: list[dict], mix_rows: Optional[list[dict]] = None) -> list[dict]:
    ev = flow_events(series) + (mix_events(mix_rows) if mix_rows else [])
    return sorted(ev, key=lambda e: (e["date"], e["type"]))


def screen(rows: list[dict], days: int = 30, min_roles: int = 10, sector: Optional[str] = None,
           country: Optional[str] = None, index: Optional[str] = None, sort: str = "chg_7_pct",
           limit: int = 50, indices: Optional[dict] = None) -> dict:
    """Cross-section of `intel.tickers()` rows: rank each ticker's same-store change against the
    whole screened universe and against its own sector. Pure.

    A percentile is only published inside a group of at least MIN_GROUP names with a change; a
    thin ticker (under `min_roles` open roles) is not ranked and not counted in anyone's rank.
    `index` filters on registry index tags ("Nifty 50", "Nifty 500", ...), exact, case-blind."""
    chg_n = f"chg_{days}_pct"
    indices = indices or {}
    base = []
    for r in rows:
        if (r.get("open_roles") or 0) < min_roles:
            continue
        if country and str(r.get("country") or "").lower() != country.lower():
            continue
        tags = indices.get(str(r.get("local_ticker") or r.get("ticker") or "").upper(), [])
        if index and not any(index.strip().lower() == t.lower() for t in tags):
            continue
        base.append({**r, "indices": tags})
    pool7 = [r["chg_7_pct"] for r in base if r.get("chg_7_pct") is not None]
    pooln = [r[chg_n] for r in base if r.get(chg_n) is not None]
    by_sector: dict = {}
    for r in base:
        by_sector.setdefault(r.get("sector") or "", []).append(r)
    for r in base:
        peers = by_sector[r.get("sector") or ""] if r.get("sector") else []
        p7 = [x["chg_7_pct"] for x in peers if x.get("chg_7_pct") is not None]
        r["universe_pctile_7d"] = percentile(r.get("chg_7_pct"), pool7) if len(pool7) >= MIN_GROUP else None
        r["universe_pctile_n"] = percentile(r.get(chg_n), pooln) if len(pooln) >= MIN_GROUP else None
        r["sector_pctile_7d"] = percentile(r.get("chg_7_pct"), p7) if len(p7) >= MIN_GROUP else None
    if sector:
        base = [r for r in base if str(r.get("sector") or "").lower() == sector.lower()]
    key = sort if sort in ("chg_7_pct", chg_n, "open_roles", "universe_pctile_7d", "sector_pctile_7d") else "chg_7_pct"
    base.sort(key=lambda r: (r.get(key) is None, -(r.get(key) or 0)))
    return {"days": days, "min_roles": min_roles, "universe": len(pool7), "sort": key, "rows": base[:max(1, min(limit, 500))],
            "note": ("Same-store hiring change ranked within the screened universe and within sector "
                     "(groups under %d names get no percentile). Hiring moves over weeks: a screen is a "
                     "watchlist and regime filter, not a short-horizon trading signal." % MIN_GROUP)}


def signals(series: list[dict], mix_rows: Optional[list[dict]] = None, as_of_events_days: int = 90) -> dict[str, Any]:
    """Everything for one entity: latest momentum plus recent dated events."""
    m = momentum(series)
    ev = detect_events(series, mix_rows)
    if m:
        cut = (_d(m["as_of"]) - _dt.timedelta(days=as_of_events_days)).isoformat()
        ev = [e for e in ev if e["date"] >= cut]
    shifts = {c: mix_shift(mix_rows, c) for c in ("by_function", "by_skill", "by_country")} if mix_rows else {}
    return {"momentum": m, "events": ev, "mix_shift": shifts,
            "note": ("Hiring data moves over weeks. Weekly z-scores compare a week with this "
                     "entity's own history (overlapping windows, ordinal not a p-value). Events "
                     "are dated observations, never forecasts; changes spanning a source "
                     "change on our side are left blank.")}
