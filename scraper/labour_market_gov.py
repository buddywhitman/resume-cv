"""Government workspace: how a region changed (from the daily panel), and what its figures rest on.

    region_change()   same-store 30-day change of a region, employers that arrived and that went quiet
    lm_coverage       the Evidence tab: what we read there, what is known about it, what broke

The live index holds open postings only, so it cannot say that an employer is new to a region (its
older roles may simply have closed) or that one has stopped. The daily panel can: company_daily keeps
one row per employer per day with its open roles by place. Every rule below errs towards saying nothing:

  * a day an employer was not read is unknown, never zero;
  * an employer whose board is new to us inside the window, or whose count stepped because our
    reading changed (intel._new_board_companies), is in no list and no sum;
  * the panel keeps the first part of the location text only. Place names are read through
    city_resolver in the employer's context, and a name that could be two places is not counted.
"""
from __future__ import annotations

import datetime as _dt
import threading
import time
from typing import Optional

import numpy as np

import city_resolver
import intel
import labour_market as lm
import official_stats
import state_regions

WINDOW = 30
MIN_BASELINE_DAYS = 21          # observed days without the region before an employer can be an arrival
MIN_QUIET_ROLES = 5
MIN_CHANGE_ROLES, MIN_CHANGE_EMPLOYERS = 50, 10
NEAR_DAYS = 6                   # an employer's last reading must be this close to the window's edge
MIN_PLACED = 0.6                # panel roles we can place in the region / its live roles
TTL = 1800
_CACHE: dict = {"at": 0.0, "panel": None}
_LOCK = threading.Lock()
_PLACES: dict = {}
EMPLOYER_DIMS = ("sector", "industry", "funding_stage", "listed", "hq", "cap_band", "employee_band")


def place(key: str, company: str) -> tuple:
    """(city label, state id, country) of a panel location key; each None when it is not known."""
    ck = (company.lower(), city_resolver._norm(key)) if company else None
    ctx = company if ck in city_resolver.CURATED_BY_COMPANY else None
    memo = (key, ctx and company.lower())
    hit = _PLACES.get(memo)
    if hit is None:
        r = city_resolver.resolve(key, ctx)
        lab = city_resolver.label(key, ctx) if r["kind"] in ("city", "region") else None
        if lab and city_resolver.NOT_A_PLACE.match(lab):
            lab = None
        country, state = state_regions.place_of(key, ctx)
        if len(_PLACES) > 400_000:
            _PLACES.clear()
        hit = _PLACES[memo] = (lab, state, country)
    return hit


def count_in(regions: list, company: str, by_city: Optional[dict], by_country: Optional[dict]) -> int:
    """One employer's open roles in any of the regions on one panel day; a role counts once."""
    countries = {k for kd, k in regions if kd == "country"}
    cities = {k for kd, k in regions if kd == "city"}
    states = {k for kd, k in regions if kd == "state"}
    n = sum(int(v or 0) for k, v in (by_country or {}).items() if str(k).lower() in countries)
    if cities or states:
        for k, v in (by_city or {}).items():
            lab, st, ctry = place(k, company)
            if (lab in cities or st in states) and ctry not in countries:
                n += int(v or 0)
    return n


def load_panel(conn, days: int = WINDOW) -> Optional[dict]:
    """The panel's two ends for every employer: the last reading before the window and the last two
    readings in it. Read once per snapshot, shared by every region."""
    with _LOCK:
        if _CACHE["panel"] is not None and time.time() - _CACHE["at"] < TTL:
            return _CACHE["panel"]
        g = lm.growth_map(conn, days)
        if not g.get("since"):
            return None
        d1, d0 = _dt.date.fromisoformat(g["as_of"]), _dt.date.fromisoformat(g["since"])
        start = lm.well_read_since(conn) or d0
        ends: dict = {}
        with conn.cursor() as cur:
            cur.execute("""
                WITH k AS (
                    SELECT company, snapshot_date, snapshot_date > %(d0)s AS recent,
                           ROW_NUMBER() OVER (PARTITION BY company, snapshot_date > %(d0)s ORDER BY snapshot_date DESC) AS rn
                    FROM company_daily
                    WHERE observed AND (snapshot_date BETWEEN %(d1)s::date - %(near)s AND %(d1)s
                                        OR snapshot_date BETWEEN %(d0)s::date - %(near)s AND %(d0)s))
                SELECT d.company, d.snapshot_date, k.recent, d.by_city, d.by_country
                FROM k JOIN company_daily d USING (company, snapshot_date)
                WHERE k.rn <= CASE WHEN k.recent THEN 2 ELSE 1 END
                ORDER BY d.company, d.snapshot_date;""", {"d0": d0, "d1": d1, "near": NEAR_DAYS})
            for co, day, recent, city, country in cur.fetchall():
                ends.setdefault(co, ([], []))[1 if recent else 0].append((day, city, country))
            cur.execute("SELECT COUNT(*) FROM panel_coverage WHERE snapshot_date BETWEEN %s AND %s "
                        "AND companies_observed >= 0.4 * (SELECT MAX(companies_observed) FROM panel_coverage "
                        "WHERE snapshot_date > %s::date - 14);", (start, d0, d1))
            baseline_days = int(cur.fetchone()[0])
        conn.commit()
        _CACHE["panel"] = {"d0": d0, "d1": d1, "start": start, "baseline_days": baseline_days, "ends": ends,
                           "excl": set(g["excl"]), "days": days}
        _CACHE["at"] = time.time()
        return _CACHE["panel"]


def _history(conn, companies: list, start, d1) -> dict:
    out: dict = {}
    if companies:
        with conn.cursor() as cur:
            cur.execute("SELECT company, snapshot_date, by_city, by_country FROM company_daily WHERE company = ANY(%s) "
                        "AND observed AND snapshot_date BETWEEN %s AND %s ORDER BY snapshot_date;", (companies, start, d1))
            for co, day, city, country in cur.fetchall():
                out.setdefault(co, []).append((day, city, country))
        conn.commit()
    return out


def measure(conn, panel: dict, regions: list, allowed=None) -> dict:
    """before, after and the two employer lists for a region. `allowed(company)` narrows employers."""
    d0, d1, excl = panel["d0"], panel["d1"], panel["excl"]
    before = after = started = compared = placed = 0
    cand, quiet = [], []
    for co, (old, new) in panel["ends"].items():
        if allowed and not allowed(co):
            continue
        n_new = [count_in(regions, co, c, k) for _d, c, k in new]
        if new and new[-1][0] == d1:
            placed += n_new[-1]
        if co in excl or not new:
            continue
        n_old = count_in(regions, co, old[0][1], old[0][2]) if old else None
        if old and old[0][0] == d0 and new[-1][0] == d1:       # read on both days: comparable
            before, after = before + n_old, after + n_new[-1]
            compared += 1
            started += n_old > 0
        if len(new) == 2 and old:
            if n_old == 0 and all(n_new):
                cand.append((co, n_new[-1]))
            elif n_old >= MIN_QUIET_ROLES and not any(n_new):
                quiet.append({"company": co, "roles_before": n_old, "last_seen": old[0][0].isoformat()})
    hist = _history(conn, [c for c, _ in cand] + [q["company"] for q in quiet], panel["start"], d1)
    arrived = []
    for co, n in cand:
        rows = [(d, count_in(regions, co, c, k)) for d, c, k in hist.get(co, [])]
        base = [v for d, v in rows if d <= d0]
        if len(base) >= MIN_BASELINE_DAYS and not any(base):
            first = next((d for d, v in rows if d > d0 and v), None)
            arrived.append({"company": co, "roles": n, "first_seen": first.isoformat() if first else None,
                            "days_read_before": len(base)})
    for q in quiet:
        seen = [d for d, c, k in hist.get(q["company"], []) if count_in(regions, q["company"], c, k)]
        if seen:
            q["last_seen"] = seen[-1].isoformat()
    arrived.sort(key=lambda r: (-r["roles"], r["company"]))
    quiet.sort(key=lambda r: (-r["roles_before"], r["company"]))
    return {"before": before, "after": after, "employers_start": int(started), "employers_compared": compared,
            "placed": placed, "arrived": arrived, "quiet": quiet}


def region_change(ctx, conn, query: dict, regions: list, live_total: int, limit: int) -> Optional[dict]:
    """The change block of a region, or None when there is no panel to read (no database, or a trial
    whose history window is shorter than ours)."""
    cap = lm.hist_cap(query)
    if conn is None or (cap and cap < WINDOW):
        return None
    try:
        panel = load_panel(conn)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return None
    if panel is None:
        return {"withheld": "short_history", "change": None, "arrived": [], "arrived_total": None, "quiet": [], "quiet_total": None}
    sel = lm.parse_filters(ctx, conn, {k: v for k, v in query.items() if k not in lm.GEO_PARAMS})
    dims = [d for d in EMPLOYER_DIMS if sel.applied.get(d)]
    agg = set(np.unique(ctx.ix.company[ctx.ix.alive & ~ctx.noagg]).tolist()) - \
        set(np.unique(ctx.ix.company[ctx.ix.alive & ctx.noagg]).tolist())
    codes = ctx.ix.v_company.codes
    ok = np.ones(ctx.C + 1, dtype=bool)
    for d in dims:
        tbl, keys = ctx.co_attr(d)
        ok &= np.isin(tbl, [i for i, k in enumerate(keys) if k.lower() in sel.applied[d]])

    def allowed(co):
        c = codes.get(co)
        if c is None:
            return not dims
        return c not in agg and bool(ok[c])
    m = measure(conn, panel, regions, allowed)
    why = None
    if not dims and live_total and m["placed"] < MIN_PLACED * live_total:
        why = "place_unreadable"
    elif m["before"] < MIN_CHANGE_ROLES or m["employers_start"] < MIN_CHANGE_EMPLOYERS:
        why = "thin_base"
    blind = why == "place_unreadable" and not m["placed"]       # a small town: nobody could be seen to arrive or leave
    for r in m["arrived"] + m["quiet"]:
        c = codes.get(r["company"])
        r["hq"] = lm.hq_obj(ctx, c) if c is not None else {"value": None, "basis": "sourced"}
        r["home"] = lm.home_obj(ctx, c) if c is not None else {"value": None, "basis": "inferred_from_postings"}
        r["sector"] = lm._attr(ctx, "sector", c) if c is not None else None
        r["roles_everywhere"] = int(lm.co_roles(ctx)[c]) if c is not None else 0
    return {"since": panel["d0"].isoformat(), "as_of": panel["d1"].isoformat(), "days": (panel["d1"] - panel["d0"]).days,
            "before": m["before"], "after": m["after"], "withheld": why,
            "change": None if why else lm._r((m["after"] - m["before"]) / m["before"]),
            "employers_start": m["employers_start"], "employers_compared": m["employers_compared"],
            "baseline": {"from": panel["start"].isoformat(), "to": panel["d0"].isoformat(), "days": panel["baseline_days"]},
            "arrived": m["arrived"][:limit], "arrived_total": None if blind else len(m["arrived"]),
            "quiet": m["quiet"][:limit], "quiet_total": None if blind else len(m["quiet"]),
            "filters_not_applied": sorted(k for k in sel.applied if k not in EMPLOYER_DIMS + ("exclude_aggregators",)),
            "method": "Same employers on both days, boards new to us left out. arrived: no role here on every day we read "
                      f"the employer before the window (at least {MIN_BASELINE_DAYS}), and roles here on its last two readings. "
                      f"quiet: {MIN_QUIET_ROLES} or more roles here before, none on its last two readings; it may have filled "
                      "them, paused or moved its board. Function, level and education filters are not applied: the daily "
                      "record does not split a place by them."}


# ---------------------------------------------------------------------------------------
# Skill growth: is it demand, or our tagger?
# ---------------------------------------------------------------------------------------
STEP_RATIO = 1.8                # a skill's share of all mentions, after against before
MIN_STEP_MENTIONS = 40


def tagging_step(vec, total, end: int) -> bool:
    """True when a skill's share of all skill mentions moved to a new level in one week of the eight
    compared, and stayed there. Demand drifts; a new word in our dictionary steps. Shares, not counts,
    so a busy week for every skill is not a step. ("safe" more than doubled on 24 Dec 2026: our reader.)"""
    v, t = np.asarray(vec, dtype=float)[end - 8:end], np.asarray(total, dtype=float)[end - 8:end]
    if len(v) < 8 or v.sum() < MIN_STEP_MENTIONS or (t <= 0).any():
        return False
    s = v / t
    for k in range(2, 7):
        a, b = s[:k], s[k:]
        lo, hi = (a, b) if b.mean() >= a.mean() else (b, a)
        if hi.mean() >= STEP_RATIO * max(lo.mean(), 1e-9) and hi.min() >= 1.3 * lo.max():
            return True
    return False


def _tag_days() -> set:
    """Days a bulk re-tag changed what skills say, detected (intel.tagging_breaks, by the warm loop) or known."""
    events, _complete = _breaks()
    days = {e["d"] for e in events if "tagging" in e["kinds"]} - set(intel.VISA_RETAG_DAYS)
    return {_dt.date.fromisoformat(d) for d in days | set(intel.RETAG_DAYS)}


def mark_growth(ctx, conn, sel, rows: list) -> Optional[dict]:
    """Fills growth_4w and growth_flag on lm_skills rows and returns what the growth was measured over.
    The weekly skill table splits by country, level and field only, so for a state or a city the figure is
    its country's, and growth_scope says so. A skill whose tagging stepped inside the window has none."""
    flow = lm.flow_or_none(conn)
    if flow is None or flow.complete < 8:
        for r in rows:
            r["growth_flag"] = "short_history"
        return None
    place = any(sel.applied.get(k) for k in lm.GEO_PARAMS)
    regions = [(k, v) for k in lm.REGION_KINDS for v in sel.applied.get(k, [])] + \
        [tuple(x.split(":", 1)) for x in sel.applied.get("region", [])]
    here = sel.rows if len(sel.rows) else np.zeros(0, dtype=np.int64)
    countries = sorted(lm.region_countries(ctx, regions, here)) if place else []
    levels = sel.applied.get("level", [])
    # A function is the prefix of its categories; a leaf reads its parent, as the table stops there.
    field = sorted({"/".join(v.split("/")[:2]) for k in ("function", "category") for v in sel.applied.get(k, [])})
    mat, idx = flow.skill_matrix(countries, levels, field)
    total, end = mat.sum(axis=0), flow.complete
    since = flow.weeks[end - 8]
    retag = any(since <= d < flow.weeks[end] for d in _tag_days())
    for r in rows:
        i = idx.get(r["skill"])
        if i is None:
            r["growth_4w"], r["growth_flag"] = None, "thin_base"
        elif retag or tagging_step(mat[i], total, end):
            r["growth_4w"], r["growth_flag"] = None, "tagging_step"
        else:
            r["growth_4w"] = lm._r(flow.growth_4w(mat[i]))
            r["growth_flag"] = None if r["growth_4w"] is not None else \
                "thin_base" if float(np.sum(mat[i][end - 8:end - 4])) < 10 else "tagging_step"
    return {"country": countries, "level": levels, "field": field, "from": since.isoformat(), "to": flow.weeks[end].isoformat()}


# ---------------------------------------------------------------------------------------
# lm_coverage: the Evidence tab
# ---------------------------------------------------------------------------------------
KNOWN = (("city", "City"), ("state", "State"), ("function", "Function"), ("sector", "Employer's sector"),
         ("hq", "Employer's headquarters"), ("pay", "Pay"), ("yoe", "Years of experience"), ("education", "Education"))


def _known(ctx, rows: np.ndarray, countries: set) -> list:
    out, n = [], len(rows)
    for key, label in KNOWN:
        if key == "state" and not (countries and countries <= set(state_regions.PREFIX)):
            continue
        if key == "pay":
            k = int((ctx.ix.paid[rows] == 1).sum())
        else:
            codes, keys = ctx.dim(key)
            c = codes[rows]
            blank = [i for i, v in enumerate(keys) if v in ("unknown", "unspecified")]
            k = int(((c >= 0) & ~np.isin(c, blank)).sum())
        out.append({"key": key, "label": label, "roles": k, "share": lm._r(k / n) if n else None})
    return out


def _safe(conn, fn, default=None):
    if conn is None:
        return default
    try:
        return fn()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return default


def _boards(conn, names: list) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(DISTINCT target_id) FROM jobs WHERE is_active AND target_id IS NOT NULL AND company = ANY(%s);",
                    (names,))
        n = cur.fetchone()[0]
    conn.commit()
    return int(n)


def _panel_days(conn, start) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*), MIN(snapshot_date), MAX(snapshot_date) FROM panel_coverage WHERE snapshot_date >= %s "
                    "AND companies_observed >= 0.4 * (SELECT MAX(companies_observed) FROM panel_coverage "
                    "WHERE snapshot_date > CURRENT_DATE - 14);", (start,))
        n, a, b = cur.fetchone()
    conn.commit()
    return {"days": int(n), "first": a.isoformat() if a else None, "last": b.isoformat() if b else None}


def _breaks() -> tuple:
    """Days our own reading changed for many employers at once. The full list takes about a minute to
    compute and the warm loop does it; until it has, the re-tag days we know by hand are returned."""
    memo = next(iter(intel._COVERAGE_MEMO.values()), None)
    if memo:
        return memo[1][0], True
    days = sorted(set(intel.RETAG_DAYS) | set(intel.VISA_RETAG_DAYS))
    return [{"d": d, "new_boards": None, "coverage_steps": None, "kinds": ["tagging"]} for d in days], False


def lm_coverage(ctx, conn, query):
    regions = lm.regions_from_query(query)
    sel = lm.parse_filters(ctx, conn, query)
    rows = sel.rows[ctx.noagg[sel.rows]]
    countries = lm.region_countries(ctx, regions, rows) if regions else set()
    base = lm.base_of(ctx, rows)
    cnt = np.bincount(ctx.ix.company[rows], minlength=ctx.C + 1) if len(rows) else np.zeros(ctx.C + 1, dtype=np.int64)
    names = ctx.ix.v_company.values
    order = [int(i) for i in np.argsort(-cnt, kind="stable")[:10] if cnt[i] > 0]
    flow = lm.flow_or_none(conn) if conn is not None else None
    week = None
    if flow is not None:
        week = flow.weeks[min(flow.region_start(regions) if regions else flow.first_valid, flow.complete)].isoformat()
    start = lm.well_read_since(conn)
    if week and start:
        week = max(week, start.isoformat())
    events, complete = _breaks()
    n = len(rows)
    return sel.env(
        region=lm.region_obj(regions) if regions else None, base=base,
        boards=_safe(conn, lambda: _boards(conn, [names[int(c)] for c in np.flatnonzero(cnt)])),
        panel=_safe(conn, lambda: _panel_days(conn, start)) if start else None, first_week=week,
        known=_known(ctx, rows, countries),
        largest=[{"company": names[i], "roles": int(cnt[i]), "share": lm._r(cnt[i] / n)} for i in order],
        breaks=events, breaks_complete=complete,
        official=_safe(conn, lambda: official_stats.for_regions(conn, regions, countries)) if regions else None,
        grades=[{"grade": g, "roles": r, "employers": e, "effective_employers": x} for g, r, e, x in lm.GRADES],
        method=lm.METHOD_ROLES + " boards: careers boards behind the employers with a role here, wherever those boards post. "
               "first_week: the first week this region was read at scale. effective_employers = 1 / the sum of squared employer "
               "shares: 100 roles from one employer count as one employer, not a hundred observations. " + state_regions.SOURCE)


lm.ENDPOINTS["lm_coverage"] = lm_coverage
