"""Dated hiring events for every employer worth watching, computed once a day and read by requests.

    python company_events.py            # the last fortnight (daily, ops/edge-node/bin/maintenance.sh)
    python company_events.py --rebuild  # every event the panel can support

The detectors are the pure functions below. Running them inside a request would mean one daily
series per company, so the job streams `company_daily` once, ordered by company and day, and stores what it
finds in `company_events`. `lm_changes` then answers "what changed in these companies" from that table.

Rules: no event is raised across a change on our side (a board added, a reader step). A removed posting may
have been filled, cancelled or moved, so mass removal is never called a layoff. When a reader breaks, many
employers lose postings on the same day: a day with too many removals is dropped, not reported.
"""
from __future__ import annotations

import datetime as _dt
import json
import logging
import re
import statistics
import sys
import time
from typing import Optional

import intel
from db_schema import COMPANY_EVENTS_SQL

log = logging.getLogger("job_scraper.company_events")

VERSION = 1
MIN_ROLES = 20         # an employer is watched when it held this many open roles lately, or someone follows it
RECENT = 14            # days re-read each run: a missed run is made good, and an event is stored once
HISTORY = 100          # days of panel an event's own baseline may use
CROWD = 0.02           # share of watched employers losing postings on one day above which it is our reader
CROWD_MIN = 20         # and never fewer employers than this
GROUPS = {"freeze": "question", "mass_removal": "question", "surge": "expansion", "new_geography": "expansion",
          "leadership_hiring": "expansion"}


# ---- Detectors -------------------------------------------------------------------------------------------------
# Pure functions over one employer's daily series. They compare an employer with its OWN past, so they work for the
# unlisted companies this workspace is about; the public-markets workspace tests listed names against each other
# instead (hiring_signals.py). A change across a source event on our side is blank and raises nothing.
MIN_LEVEL = 10            # below this a percentage change is mostly noise
MIN_Z_SAMPLES = 8         # prior weekly changes needed before a z-score is given; without one, confidence is low
Z_STD_FLOOR = 1.0         # percentage points; stops a very quiet history inflating z
SURGE_PCT, FREEZE_RATIO, REMOVAL_SHARE = 20.0, 0.2, 0.30
COOLDOWN_DAYS = 14        # one event of a type per fortnight, so a ramp is one jump, not seven
NEW_GEO_MIN = 3           # roles in a country or city never seen before to call it new
LEAD_KEY = "lead_exec"
# by_country and by_city hold what the posting said, which is not always a place ("2 locations").
_NOT_A_PLACE = re.compile(r"^(?:\d+\s+locations?|multiple.*|various|n/?a|unspecified|remote|global|worldwide|anywhere|)$", re.I)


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
    return sum(int(r.get("coverage_steps") or 0) + int(r.get("new_boards") or 0) + int(r.get("reader_changes") or 0)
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


def _event(kind: str, day: _dt.date, magnitude: float, confidence: str, **basis) -> dict:
    return {"type": kind, "date": day.isoformat(), "magnitude": round(magnitude, 2),
            "confidence": confidence, "basis": basis}


def flow_events(series: list[dict], start: Optional[_dt.date] = None) -> list[dict]:
    """surge, freeze, mass_removal, dated on the day the condition first holds.

    `start` skips the days that cannot matter to an event on or after it: one cooldown before is
    still read, so an event that began earlier is not dated again. Drop what comes back before it."""
    out, last_at = [], {}
    warm = start - _dt.timedelta(days=COOLDOWN_DAYS) if start else None
    for r in series:
        t = _d(r["d"])
        if warm and t < warm:
            continue
        lvl = r.get("level")
        if lvl is None:
            continue
        lo7 = t - _dt.timedelta(days=7)
        if _source_events(series, lo7, t):                    # our crawler moved: no employer event
            continue
        found = []
        c7 = _change(series, t, 7)
        if c7 is not None and c7 >= SURGE_PCT and lvl >= MIN_LEVEL:
            z, _ = zscore(c7, weekly_baseline(series, lo7))
            conf = "low" if z is None else "high" if z >= 3 else "medium" if z >= 2 else None
            if conf:
                found.append(_event("surge", t, c7, conf, chg_7d_pct=c7, z_7d=z, open_roles=int(lvl)))
        win = [x for x in series if lo7 < _d(x["d"]) <= t]
        prior = [x for x in series if t - _dt.timedelta(days=35) < _d(x["d"]) <= lo7]
        if len(win) >= 6 and len(prior) >= 24 and lvl >= 20:
            o7 = sum(x.get("opened") or 0 for x in win)
            wk_avg = sum(x.get("opened") or 0 for x in prior) / (len(prior) / 7.0)
            # A board added inside the baseline fills it with roles that were not opened then.
            if wk_avg >= 5 and o7 <= FREEZE_RATIO * wk_avg and not _source_events(series, t - _dt.timedelta(days=35), t):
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


def mix_events(rows: list[dict], min_history_days: int = 28, start: Optional[_dt.date] = None) -> list[dict]:
    """new_geography (country or city) and leadership_hiring from observed `company_daily` rows.

    A place is new when it held zero roles on every observed day of the prior `min_history_days`
    and holds NEW_GEO_MIN or more now. Leadership: today's `lead_exec` count is at least three
    above, and at least double, the prior-window median. Needs a full prior window of observed
    days; before that nothing is emitted."""
    rows = sorted((r for r in rows if r.get("observed", True)), key=lambda r: _d(r["d"]))
    out, last_at = [], {}
    warm = start - _dt.timedelta(days=COOLDOWN_DAYS) if start else None
    for i, r in enumerate(rows):
        t = _d(r["d"])
        if warm and t < warm:
            continue
        prior = [x for x in rows[:i] if t - _dt.timedelta(days=min_history_days) <= _d(x["d"]) < t]
        if len(prior) < min_history_days // 2 or (t - _d(prior[0]["d"])).days < min_history_days - 3:
            continue
        for col, label in (("by_country", "country"), ("by_city", "city")):
            seen = set().union(*[{k for k, n in _keys(x, col).items() if n} for x in prior])
            for k, n in _keys(r, col).items():
                if n >= NEW_GEO_MIN and not _NOT_A_PLACE.match(k) and k not in seen and (label, k) not in last_at:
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


def detect_events(series: list[dict], mix_rows: Optional[list[dict]] = None, start: Optional[_dt.date] = None) -> list[dict]:
    ev = flow_events(series, start)
    # The rule flow_events applies, kept for the mix events: a place that appears with a board we just added,
    # or a leadership count above a median taken before it, is our reading and not their hiring.
    for e in mix_events(mix_rows, start=start) if mix_rows else []:
        t = _d(e["date"])
        if not _source_events(series, t - _dt.timedelta(days=28 if e["type"] == "leadership_hiring" else 7), t):
            ev.append(e)
    if start:
        ev = [e for e in ev if e["date"] >= start.isoformat()]
    return sorted(ev, key=lambda e: (e["date"], e["type"]))


def one_place_a_day(events: list[dict]) -> list[dict]:
    """A new office shows up as a country and a city on the same day: one event for the reader, named
    by the largest country (else city), with its `city` and any other places in `also`."""
    out, geo = [], {}
    for e in events:
        if e["type"] == "new_geography":
            geo.setdefault(e["date"], []).append(e)
        else:
            out.append(e)
    for es in geo.values():
        es.sort(key=lambda e: (e["basis"]["scope"] != "country", -e["basis"]["roles"], e["basis"]["place"]))
        top, b = es[0], dict(es[0]["basis"])
        cities = [e["basis"]["place"] for e in es if e["basis"]["scope"] == "city"]
        if b["scope"] == "country":
            if len(cities) == 1:
                b["city_name"] = cities[0]
            also = [e["basis"]["place"] for e in es[1:] if e["basis"]["scope"] == "country"]
        else:
            also = [c for c in cities if c != b["place"]]
        if also:
            b["also"] = also[:5]
        out.append({**top, "basis": b})
    return sorted(out, key=lambda e: (e["date"], e["type"]))


def build_series(rows: list, board_days: set) -> list:
    """intel.series for ONE company from its own (day, open_roles, opened, closed, observed, reader_changed) rows."""
    out, idx, prev = [], 100.0, None
    for d, tot, opened, closed, observed, *changed in rows:
        tot = int(tot or 0)
        step = board = 0
        if prev is not None:
            pd, ptot, pobs = prev
            board = int(any(pd < b <= d for b in board_days))
            if observed and pobs:
                hi, lo = max(tot, ptot), min(tot, ptot)
                step = int((hi >= 2 * lo and hi - lo >= intel.STEP_MIN) or (hi * 2 >= 3 * lo and hi - lo >= intel.BIG_STEP_MIN))
                if not step and not board:
                    idx = intel._chain_step(idx, ptot, tot)
        out.append({"d": d.isoformat(), "index": round(idx, 2), "level": tot if observed else None,
                    "opened": opened if observed else None, "closed": closed if observed else None,
                    "new_boards": board, "coverage_steps": step,
                    "reader_changes": int(bool(changed and changed[0])), "coverage": 1.0 if observed else 0.0})
        prev = (d, tot, observed)
    return out


def _followed(conn) -> list:
    """Raw employer names somebody has in a portfolio or a watchlist, whatever their size."""
    import intel_alerts
    with conn.cursor() as cur:
        cur.execute(intel.SETTINGS_SCHEMA_SQL)
        cur.execute("SELECT settings FROM intel_user_settings")
        docs = [r[0] for r in cur.fetchall()]
    conn.commit()
    keys = set()
    for d in docs:
        keys.update(intel_alerts.portfolio_of(d))
        for w in (d or {}).get("watchlists") or []:
            keys.update(w.get("entities") or [])
    if not keys:
        return []
    names = intel_alerts.Names(conn)
    return sorted({n for k in keys for n in names.resolve(k)})


def refresh(conn, rebuild: bool = False) -> dict:
    """Detect and store. Returns {companies, rows, found, stored, dropped, from, to, seconds}."""
    t0 = time.time()
    with conn.cursor() as cur:
        cur.execute(COMPANY_EVENTS_SQL)
        cur.execute(intel.LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]
        cur.execute("SELECT EXISTS (SELECT 1 FROM company_events)")
        rebuild = rebuild or not cur.fetchone()[0]
    conn.commit()
    if not d1:
        return {"companies": 0, "rows": 0, "found": 0, "stored": 0, "dropped": 0, "seconds": round(time.time() - t0, 1)}
    start = d1 - _dt.timedelta(days=intel.MAX_DAYS if rebuild else RECENT)
    since = d1 - _dt.timedelta(days=intel.MAX_DAYS if rebuild else HISTORY)
    mix_from = since if rebuild else start - _dt.timedelta(days=COOLDOWN_DAYS + 35)
    followed = _followed(conn)
    boards: dict = {}
    with conn.cursor() as cur:
        cur.execute("""SELECT company, MIN(scraped_at)::date FROM jobs WHERE target_id IS NOT NULL
                       GROUP BY company, target_id HAVING MIN(scraped_at) >= %s""", (since,))
        for co, d in cur.fetchall():
            boards.setdefault(co, set()).add(d)
    found, companies, nrows = [], 0, 0

    def one(co, rows):
        series = build_series([(*r[:5], r[8]) for r in rows], boards.get(co, set()))
        mix = [{"d": r[0], "observed": True, "by_country": r[5], "by_city": r[6],
                "by_seniority": {LEAD_KEY: r[7] or 0}} for r in rows if r[4] and r[0] >= mix_from]
        ev = detect_events(series, mix, None if rebuild else start)
        found.extend((co, e) for e in one_place_a_day(ev))
    # A server-side cursor: the panel is read once, one company in memory at a time.
    with conn.cursor(name="company_events") as cur:
        cur.itersize = 5000
        cur.execute("""
            WITH w AS (SELECT company FROM company_daily WHERE snapshot_date > %(d1)s::date - 40
                       GROUP BY company HAVING MAX(open_roles) >= %(min)s OR company = ANY(%(who)s))
            SELECT company, snapshot_date, open_roles, opened, closed, observed,
                   CASE WHEN snapshot_date >= %(mix)s THEN by_country END, CASE WHEN snapshot_date >= %(mix)s THEN by_city END,
                   CASE WHEN snapshot_date >= %(mix)s THEN (by_seniority ->> %(lead)s)::int END,
                   COALESCE(reader_changed, FALSE)
            FROM company_daily JOIN w USING (company)
            WHERE snapshot_date BETWEEN %(since)s AND %(d1)s ORDER BY company, snapshot_date""",
                    {"d1": d1, "min": MIN_ROLES, "who": followed, "mix": mix_from, "lead": LEAD_KEY, "since": since})
        co, rows = None, []
        for r in cur:
            nrows += 1
            if r[0] != co:
                if rows:
                    one(co, rows)
                co, rows = r[0], []
                companies += 1
            rows.append(r[1:])
        if rows:
            one(co, rows)
    lost: dict = {}
    for _co, e in found:
        if e["type"] == "mass_removal":
            lost[e["date"]] = lost.get(e["date"], 0) + 1
    bad = {d for d, n in lost.items() if n > max(CROWD_MIN, CROWD * companies)}
    keep = [(co, e) for co, e in found if not (e["type"] == "mass_removal" and e["date"] in bad)]
    stored = 0
    with conn.cursor() as cur:
        if rebuild:
            cur.execute("DELETE FROM company_events")
        for co, e in keep:
            # Stored once: the condition can hold again a day later on a re-read.
            cur.execute("""INSERT INTO company_events (company, event_date, type, magnitude, confidence, basis, detector_version)
                           SELECT %s, %s, %s, %s, %s, %s, %s WHERE NOT EXISTS
                             (SELECT 1 FROM company_events WHERE company = %s AND type = %s AND ABS(event_date - %s::date) < %s)
                           ON CONFLICT DO NOTHING""",
                        (co, e["date"], e["type"], e["magnitude"], e["confidence"], json.dumps(e["basis"]), VERSION,
                         co, e["type"], e["date"], COOLDOWN_DAYS))
            stored += cur.rowcount
    conn.commit()
    out = {"companies": companies, "rows": nrows, "found": len(found), "stored": stored, "dropped": len(found) - len(keep),
           "from": start.isoformat(), "to": d1.isoformat(), "seconds": round(time.time() - t0, 1)}
    log.info("company_events: %s", out)
    if bad:
        log.warning("company_events: removals dropped on %s, too many employers at once", sorted(bad))
    return out


def recent(conn, companies: list, since, until=None) -> list:
    """Stored events of these raw employer names after `since`, newest first; None when the job has never run."""
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('company_events')")
            if cur.fetchone()[0] is None:
                return None
            cur.execute("""SELECT company, event_date, type, magnitude, confidence, basis FROM company_events
                           WHERE company = ANY(%s) AND event_date > %s AND event_date <= COALESCE(%s, 'infinity'::date)
                           ORDER BY event_date DESC, type, company""", (companies, since, until))
            rows = cur.fetchall()
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return [{"company": c, "date": d.isoformat(), "type": t, "magnitude": round(float(m), 2), "confidence": cf, "basis": b}
            for c, d, t, m, cf, b in rows]


METHOD = ("Events are found once a day from the daily read of each employer's own board and compare it with its own past: "
          "open roles up 20% or more in 7 days (jump), openings down to a fifth of the four weeks before (stop), 30% or more of "
          "postings gone in 7 days (removed), 3 or more roles in a place not seen for 28 days, or 3 or more extra lead and "
          "executive roles. None is raised when our own reading changed. An event is an observation, not a forecast; removed "
          "postings may have been filled, cancelled or moved.")


def lm_changes(ctx, conn, query):
    """What changed in a list of companies: dated events, movers and how many we could read."""
    import labour_market as lm
    import lm_company
    import lm_pf
    names = lm_pf.parse_names(query)
    if not names:
        raise ValueError("companies= (comma list) or companies_nl= (one per line) is required.")
    cap = lm.hist_cap(query)
    days = lm._int(lm._q1(query, "days"), 7, 1, 90)
    back = min(90, cap or 90)
    days = min(days, back)
    res = lm_pf.resolve_all(ctx, conn, names)
    vals = ctx.ix.v_company.values
    groups: dict = {}                    # picker value -> {label, value, names, roles}
    for r in res:
        if r["status"] != "matched":
            continue
        codes = lm.entity_codes(ctx, conn, r["value"])
        g = groups.setdefault(r["value"], {"company": r["label"], "value": r["value"], "names": [vals[c] for c in codes], "roles": r["roles"]})
        g["roles"] = max(g["roles"], r["roles"])
    of = {n: g for g in groups.values() for n in g["names"]}
    raw = sorted(of)
    g30 = lm.growth_window(conn, query, 30)
    with conn.cursor() as cur:
        cur.execute(intel.LATEST_OBSERVED_SQL)
        d1 = cur.fetchone()[0]
        read = {}
        if d1 and raw:
            cur.execute("""SELECT company, MAX(snapshot_date) FROM company_daily WHERE company = ANY(%s) AND observed
                           AND snapshot_date > %s::date - 60 GROUP BY 1""", (raw, d1))
            read = dict(cur.fetchall())
    conn.commit()
    up = down = flat = 0
    movers, unread = [], []
    for g in groups.values():
        last = max((read[n] for n in g["names"] if n in read), default=None)
        g["last_read"] = last
        if d1 and (last is None or (d1 - last).days > 7):
            unread.append({"company": g["company"], "value": g["value"], "last_read": last.isoformat() if last else None})
        gr, _fl = lm.growth_for(g30, g["names"]) if g30 else (None, None)
        if gr is None:
            continue
        up, down, flat = up + (gr > 0), down + (gr < 0), flat + (gr == 0)
        pairs = [g30["map"][n] for n in g["names"] if n in g30["map"] and n not in g30["excl"]]
        movers.append({"company": g["company"], "value": g["value"], "change": lm._r(gr), "before": sum(p[0] for p in pairs), "after": sum(p[1] for p in pairs)})
    movers.sort(key=lambda m: -m["change"])
    ups = [m for m in movers if m["change"] > 0][:5]
    downs = [m for m in reversed(movers) if m["change"] < 0][:5]
    stored = recent(conn, raw, d1 - _dt.timedelta(days=back)) if d1 and raw else []
    events, seen = [], set()
    for e in stored or []:
        g = of[e["company"]]
        k = (g["value"], e["type"], e["date"])
        if k not in seen:
            seen.add(k)
            events.append({**e, "company": g["company"], "value": g["value"],
                           "group": "worth_knowing" if e["confidence"] == "low" else GROUPS.get(e["type"], "worth_knowing"),
                           "postings": lm_company.event_postings(e)})
    floor = (d1 - _dt.timedelta(days=days)).isoformat() if d1 else ""
    fresh = [e for e in events if e["date"] > floor]
    show = {e["value"] for e in fresh} | {m["value"] for m in ups + downs}
    lines = {}
    if d1 and show:
        dates = [d1 - _dt.timedelta(days=7 * i) for i in range(8)][::-1]
        want = [n for v in show for n in groups[v]["names"]]
        with conn.cursor() as cur:
            cur.execute("SELECT company, snapshot_date, open_roles FROM company_daily WHERE company = ANY(%s) AND snapshot_date = ANY(%s) AND observed",
                        (want, dates))
            at = {(c, d): n for c, d, n in cur.fetchall()}
        conn.commit()
        for v in show:
            ns = groups[v]["names"]
            lines[v] = [{"d": d.isoformat(), "v": sum(at[(n, d)] for n in ns) if all((n, d) in at for n in ns) else None} for d in dates]
    for x in fresh + ups + downs:
        x["weekly"] = lines.get(x["value"])
    gr = lm.growth_for(g30, raw) if g30 else (None, "unobserved")
    fortnight = (d1 - _dt.timedelta(days=14)).isoformat() if d1 else ""
    counts = {}
    for r in res:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return {"as_of": d1.isoformat() if d1 else None, "days": days, "names": len(res), "counts": counts,
            "companies": {"matched": len(groups), "read": len(groups) - len(unread), "measured": up + down + flat, "up": up, "down": down,
                          "flat": flat, "with_event_14d": len({e["value"] for e in events if e["date"] > fortnight})},
            "roles": int(sum(g["roles"] for g in groups.values())), "growth_30d": lm._r(gr[0]), "growth_30d_flag": gr[1],
            "events": fresh, "events_blank": "not_built" if stored is None else None, "last_event": None if fresh else (events or [None])[0],
            "movers": {"up": ups, "down": downs}, "unread": unread[:50], "method": METHOD}


if __name__ == "__main__":
    import os
    import psycopg2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    c = psycopg2.connect(os.getenv("DATABASE_URL"))
    try:
        print(json.dumps(refresh(c, rebuild="--rebuild" in sys.argv)))
    finally:
        c.close()
