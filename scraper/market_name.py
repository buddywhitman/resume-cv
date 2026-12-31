"""The public-markets Name page: one company, everything we can say about its hiring, on one screen.

    build(conn, key, days)   the same-store line against the median of its sector, the days we did not read
                             it completely, our own changes, dated events and report dates; what it is hiring
                             for, where, in which tools; growth against replacement (our proxy); and the
                             employers and boards behind the ticker, with a flag when most of the roles belong
                             to an entity that is not the issuer

Every figure on it is a list of postings: market_brief.postings(key, only={...}) counts them by the same rule.
"""
from __future__ import annotations

import datetime as _dt
import statistics
from typing import Optional

import city_resolver
import hiring_signals as hs
import intel
import market_brief as mb
import vendors

DAYS = 90
SPLIT_DAYS = 28            # window of the growth proxy; the drawer behind it uses the same one
MIN_PEERS = 5              # names a sector median needs
TOP = 6
ROTATES, MIN_CLOSED = 0.3, 10      # lm_company's rule: a feed that rotates postings says nothing about filling a role
_LINES: dict = {}


# ------------------------------------------------------------------------------- the line
def chained(panel, cos: list, days: list) -> list[Optional[float]]:
    """The same-store index of a set of employers on each of these ordinal days (100 on the first), by the rule of
    intel.series: both days read completely, no overnight jump, no change on our side between them. None on a day
    none of them was read."""
    at = {co: dict(zip(panel.cos[co][0], panel.cos[co][1])) for co in cos if co in panel.cos}
    skip = {co: set(panel.steps(co)) | set(panel.boards.get(co, [])) for co in at}
    out, idx, prev = [], 100.0, None
    for d in days:
        if prev is not None:
            before = after = 0
            for co, r in at.items():
                if d in r and prev in r and not any(x in skip[co] for x in range(prev + 1, d + 1)):
                    before, after = before + r[prev], after + r[d]
            idx = intel._chain_step(idx, before, after)
        out.append(round(idx, 2) if any(d in r for r in at.values()) else None)
        prev = d
    return out


def sector_median(u: dict, sector: Optional[str], but: str, days: list) -> dict:
    """The median, day by day, of the same-store index of every other listed name in the sector that had enough
    roles when the window opened: {"names", "index": [...] or None, "why"}."""
    if not sector:
        return {"names": 0, "index": None, "why": "we hold no sector for this name"}
    key = (u["day"], id(u["panel"]), sector, days[0], days[-1], len(days))
    lines = _LINES.get(key)
    if lines is None:
        lines = {}
        for t, cos in u["groups"].items():
            if u["sectors"].get(t) == sector and sum((u["panel"].reading(c, days[0]) or (0, 0))[1] for c in cos) >= hs.MIN_BASE:
                lines[t] = chained(u["panel"], cos, days)
        if len(_LINES) > 24:
            _LINES.clear()
        _LINES[key] = lines
    peers = [v for t, v in lines.items() if t != but]
    if len(peers) < MIN_PEERS:
        return {"names": len(peers), "index": None, "why": f"fewer than {MIN_PEERS} other names in the sector had {hs.MIN_BASE} roles when the window opened"}
    out = []
    for i in range(len(days)):
        got = [p[i] for p in peers if p[i] is not None]
        out.append(round(statistics.median(got), 2) if len(got) >= MIN_PEERS else None)
    return {"names": len(peers), "index": out, "why": None}


def _line(conn, u: dict, ent: dict, days: int, day: _dt.date) -> tuple[list, dict]:
    """One point per calendar day, so a day without a read is a hole and not a shorter axis."""
    cos = ent["companies"]
    rows = {r["d"]: r for r in intel.series(conn, cos, days)["series"]}
    with conn.cursor() as cur:
        cur.execute("SELECT snapshot_date, COUNT(*) FILTER (WHERE observed AND " + intel.WHOLE_READ + "), COUNT(*) FROM company_daily "
                    "WHERE company = ANY(%s) AND snapshot_date > %s::date - %s AND snapshot_date <= %s GROUP BY 1", (cos, day, days, day))
        reads = {d.isoformat(): (w, n) for d, w, n in cur.fetchall()}
        cur.execute("SELECT DISTINCT snapshot_date FROM panel_coverage WHERE snapshot_date > %s::date - %s AND snapshot_date <= %s ORDER BY 1", (day, days, day))
        grid = [r[0] for r in cur.fetchall()]
    if not reads:
        return [], {"names": 0, "index": None, "why": "no measured day in this window"}
    first = _dt.date.fromisoformat(min(reads))
    grid = [d for d in grid if d >= first] or [first]
    med = sector_median(u, ent.get("sector"), ent.get("ticker") or "", [d.toordinal() for d in grid])
    by = dict(zip((d.isoformat() for d in grid), med["index"] or []))
    out = []
    for k in range((day - first).days + 1):
        d = (first + _dt.timedelta(days=k)).isoformat()
        r, (whole, of) = rows.get(d) or {}, reads.get(d, (0, 0))
        out.append({"d": d, "index": r.get("index") if whole else None, "level": r.get("level") if whole and whole == of else None,
                    "median": by.get(d), "read": "all" if of and whole == of else "part" if whole else "none", "whole": whole, "of": of})
    return out, {k: v for k, v in med.items() if k != "index"}


# ------------------------------------------------------------------------------- the cards
def _counts(conn, cos: list) -> dict:
    """Open roles now by function, country, city and skill: the counts the drawer behind each will show."""
    out: dict = {"function": {}, "country": {}, "city": {}, "skill": {}}
    with conn.cursor() as cur:
        cur.execute("""SELECT split_part(category_path, '/', 1), COALESCE(NULLIF(location_scope, ''), 'unspecified'), company,
                              LOWER(TRIM(split_part(COALESCE(location, ''), ',', 1))), COUNT(*)
                       FROM jobs WHERE company = ANY(%s) AND is_active GROUP BY 1, 2, 3, 4""", (cos,))
        rows = cur.fetchall()
        cur.execute("SELECT s, COUNT(*) FROM jobs, LATERAL unnest(COALESCE(tech_stack, ARRAY[]::text[])) AS s "
                    "WHERE company = ANY(%s) AND is_active GROUP BY 1", (cos,))
        out["skill"] = {s: int(n) for s, n in cur.fetchall() if s}
    for fn, country, co, city, n in rows:
        for k, v in (("function", fn), ("country", country), ("city", city and city_resolver.label(city, co))):
            if v:
                out[k][v] = out[k].get(v, 0) + int(n)
    return out


def _why(reason: Optional[str]) -> Optional[str]:
    if not reason:
        return None
    if reason.startswith("source_change:"):
        return f"no shift is shown: our own reading or tagging changed on {reason[14:]}"
    return "no shift is shown: too few read days yet"


def _card(counts: dict, mix: list, col: str, ours: list, total: int, floor: float) -> dict:
    m = hs.mix_shift(mix, col, top=10_000, min_share=floor, ours=ours)
    by = {s["key"]: s for s in m["shifts"]}
    rows = [{"key": k, "roles": n, "share": round(100.0 * n / total, 1) if total else None, "shift_pp": (by.get(k) or {}).get("shift_pp")}
            for k, n in counts.items() if col not in ("by_country", "by_city") or hs.is_place(k)]
    top = sorted(rows, key=lambda r: (-r["roles"], r["key"]))[:TOP]
    # A group that moved a lot and is no longer large is the point of the card, so it joins the largest.
    moved = [r for r in sorted(rows, key=lambda r: -abs(r["shift_pp"] or 0)) if r not in top and abs(r["shift_pp"] or 0) >= 1][:2]
    return {"rows": top + moved, "groups": len(rows), "why": _why(m["reason"])}


def _growth(conn, ent: dict, panel, day: _dt.date) -> dict:
    """Growth against replacement in the last weeks: a proxy, labelled as one, with its rule and both counts."""
    cos = ent["companies"]
    out = {"proxy": True, "days": SPLIT_DAYS, "rule": f"{mb.KINDS['replacement']}: replacement. Everything else opened in the window: growth.",
           "replacement": None, "growth": None, "why": None}
    first, need = panel.first_day(cos), SPLIT_DAYS + mb.AGAIN_DAYS
    if first is None or first > day.toordinal() - need:
        on = _dt.date.fromordinal(first + need) if first else None
        out["why"] = f"we have read this name for less than {need} days" + (f"; possible from {on.isoformat()}" if on else "")
        return out
    with conn.cursor() as cur:
        cur.execute("""SELECT COUNT(*), COUNT(*) FILTER (WHERE last_seen_at - scraped_at < INTERVAL '1 day') FROM jobs_now
                       WHERE company = ANY(%s) AND NOT is_active AND last_seen_at >= NOW() - INTERVAL '90 days'
                         AND COALESCE(closed_reason, '') NOT LIKE ALL(%s)""", (cos, list(mb.OUR_CLOSE_REASONS)))
        n, fast = cur.fetchone()
    if n >= MIN_CLOSED and fast / n >= ROTATES:
        out["why"] = "its feed takes postings down and puts them back between reads, so a repeat says nothing about a seat"
        return out
    ids = mb.split_opened(conn, mb._spans(panel, cos, day, SPLIT_DAYS)[1])
    out.update({k: len(v) for k, v in ids.items()})
    return out


def _entities(conn, u: dict, ent: dict, panel, day: _dt.date) -> dict:
    """Who is behind the ticker. An employer with a `parent` in the entity map is a subsidiary, not the issuer."""
    src, cos = intel.employer_sources(conn), ent["companies"]
    with conn.cursor() as cur:
        cur.execute("SELECT raw_company, canonical, parent, method FROM company_entities WHERE raw_company = ANY(%s)", (cos,))
        of = {r[0]: r[1:] for r in cur.fetchall()}
        cur.execute("SELECT company, MAX(snapshot_date) FILTER (WHERE observed AND " + intel.WHOLE_READ + "), MIN(snapshot_date) FILTER (WHERE observed) "
                    "FROM company_daily WHERE company = ANY(%s) GROUP BY 1", (cos,))
        reads = {co: (last, first) for co, last, first in cur.fetchall()}
        cur.execute("SELECT company, COUNT(*) FROM jobs WHERE company = ANY(%s) AND is_active GROUP BY 1", (cos,))
        live = dict(cur.fetchall())
    total = sum(live.values())
    rows = []
    for co in cos:
        _canon, parent, method = of.get(co) or (None, None, None)
        last, first = reads.get(co) or (None, None)
        rows.append({"company": co, "roles": int(live.get(co, 0)), "share": round(live.get(co, 0) / total, 3) if total else None,
                     "issuer": not parent, "parent": parent, "matched_by": method,
                     "boards": sorted({intel.source_label(conn, s) for _t, _m, s in src.get(co, ()) if s}), "board_count": len({b[0] for b in src.get(co, ())}),
                     "last_complete_read": last.isoformat() if last else None, "since": first.isoformat() if first else None})
    rows.sort(key=lambda r: (-r["roles"], r["company"]))
    other = round(sum(r["roles"] for r in rows if not r["issuer"]) / total, 3) if total and ent.get("ticker") else None
    return {"rows": rows, "open_roles": total, "not_issuer_share": other, "mostly_not_issuer": bool(other and other > 0.5)}


# ------------------------------------------------------------------------------- the page
def build(conn, key: str, days=DAYS, history_days: Optional[int] = None, reports=None, mkt=None) -> dict:
    """`reports`: callable(symbol) -> [ISO dates] or None when the calendar cannot be read. `history_days` is a
    trial's limit. `mkt` is a marketos connection for the change log, or None."""
    try:
        days = max(14, min(int(days or DAYS), intel.MAX_DAYS, history_days or intel.MAX_DAYS))
    except (TypeError, ValueError):
        raise ValueError("days must be a number.") from None
    u = intel.universe(conn)
    day = u["day"]
    if not day:
        raise LookupError("No measured day yet.")
    found, missing = mb._resolve(conn, u, [key])
    if not found:
        raise LookupError(f"{missing[0]['name']}: {missing[0]['why']}." if missing else "Give a ticker or an employer.")
    ent = found[0]
    listed = bool(ent["ticker"])
    with conn.cursor() as cur:
        cur.execute("SELECT sector, industry, exchange, country FROM company_entities WHERE raw_company = ANY(%s) ORDER BY sector IS NULL, parent IS NOT NULL LIMIT 1",
                    (ent["companies"],))
        sector, industry, exchange, country = cur.fetchone() or (None,) * 4
    ent["sector"] = u["sectors"].get(ent["ticker"]) if listed else sector
    panel = u["panel"] if listed else intel.load_panel(conn, ent["companies"], intel.MAX_DAYS, day)
    line, med = _line(conn, u, ent, days, day)
    start = line[0]["d"] if line else day.isoformat()
    log = [{"date": d.isoformat(), "kind": k, "affects": a, "what": w, "in_window": d.isoformat() >= start} for d, k, a, w in intel.change_log(conn, mkt)]
    ours = intel._ours(conn, ent["companies"], panel)
    named = {x["date"] for x in log}
    boards = [{"date": d.isoformat(), "what": "Our reading of one of its boards changed"} for d in ours if start <= d.isoformat() and d.isoformat() not in named]
    # Mix events need more days before them than a trial may see.
    sig = {"events": []} if history_days and history_days < mb.MIX_DAYS else intel.signals(conn, ent["companies"], days=max(days, 60), ticker=ent["ticker"])
    dates = reports(ent["ticker"]) if reports and listed else []
    counts, mix = _counts(conn, ent["companies"]), intel.mix_rows(conn, ent["companies"], mb.MIX_DAYS)
    people, skills = _entities(conn, u, ent, panel, day), sum(counts["skill"].values())
    total = people["open_roles"]
    shared = mb._shared(conn)
    skill_card = _card(counts["skill"], mix, "by_skill", ours, skills, 1.0)
    for r in skill_card["rows"]:
        v = vendors.VENDOR_DEFS.get(r["key"])
        r.update(label=vendors.skill_label(r["key"]), category=vendors.category_label(v[0]) if v else None)
    return {
        "key": ent["key"], "name": ent["name"], "ticker": ent["ticker"], "sector": ent["sector"], "industry": industry, "exchange": exchange, "country": country,
        "indices": intel.E.INDEX_TAGS.get(ent["ticker"], []) if listed else [], "as_of": day.isoformat(), "days": days,
        "changes": {str(n): hs.change(panel, ent["companies"], day, n, shared=shared(day, n)) for n in mb.WINDOWS if not history_days or n <= history_days},
        "line": line, "sector_line": med, "unread_days": sum(p["read"] != "all" for p in line),
        "change_log": log, "board_changes": boards, "events": sorted((e for e in sig["events"] if e["date"] >= start), key=lambda e: e["date"], reverse=True),
        "reports": [{"date": d, "past": d <= day.isoformat()} for d in (dates or []) if d >= start], "reports_available": dates is not None,
        "functions": _card(counts["function"], mix, "by_function", ours, total, 1.0),
        "countries": _card(counts["country"], mix, "by_country", ours, total, 1.0), "cities": _card(counts["city"], mix, "by_city", ours, total, 1.0),
        "skills": skill_card, "growth": _growth(conn, ent, panel, day), "entities": people,
        "note": ("The line starts at 100 and compares the same employers from one day to the next; a day on which one of our own changes would show "
                 "is left out of it. The sector line is the median of the other listed names in the sector. Shares are of open roles (skills: of all "
                 "skill mentions); a shift is the last 7 days against the 28 before."),
    }
