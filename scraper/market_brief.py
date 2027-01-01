"""The public-markets Brief: what happened to a reader's own names this week, and the postings behind it.

    build(conn, keys)      one answer for up to MAX_NAMES entities: four numbers, the names with the strongest
                           evidence first, what could not be measured and why, dated events, coming reports and
                           the headlines we already hold
    postings(conn, key)    the drawer behind a row: roles opened, closed or open in that row's own window, the
                           reads it rests on, and a sentence that ties the two together
    lists                  a watchlist one organisation shares (intel_lists)

Every change comes from hiring_signals.change on the same universe the Screen uses, so a name has one number.
A list is resolved to its names by the browser through /api/intel/lists, which checks the seat; build() itself
only sees names, so its answer can be cached for everyone and a link never has to carry a ticker.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import secrets
from typing import Optional

import city_resolver
import hiring_signals as hs
import intel
from market_panel import OUR_CLOSE_REASONS

MAX_NAMES = 50
WINDOWS = (7, 28, 90)
EVENT_DAYS = 28            # events listed; the week itself is what makes a week quiet
REPORT_DAYS = 45
MIX_DAYS = hs.MIX_WINDOW + 10
WITHHELD = ("partial", "our_change", "checking", "no_history")
NOT_LISTED = "not a listed name, so it is not tested against the others"

LISTS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS intel_lists (
    id          TEXT PRIMARY KEY,              -- random; it is what a link carries
    scope       TEXT NOT NULL,                 -- org:<organizations.id>
    name        TEXT NOT NULL,
    entities    JSONB NOT NULL,
    created_by  TEXT,                          -- Clerk id of the seat that shared it
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_intel_lists_scope ON intel_lists (scope);
"""
MAX_LISTS = 100            # per organisation


# ------------------------------------------------------------------------------- names
def window(days, cap: Optional[int] = None) -> int:
    """The nearest window we measure, within a trial's `cap`."""
    try:
        d = int(days or 7)
    except (TypeError, ValueError):
        raise ValueError("days must be 7, 28 or 90.") from None
    return min([w for w in WINDOWS if not cap or w <= cap] or WINDOWS[:1], key=lambda w: abs(w - d))


def _resolve(conn, u: dict, keys: list) -> tuple[list, list]:
    """([{key, ticker, name, companies}], [{key, why}]), in the order given and once each."""
    found, missing, seen = [], [], set()
    names: dict = {}
    with conn.cursor() as cur:
        cur.execute("SELECT upper(ticker), MIN(canonical) FROM company_entities WHERE ticker IS NOT NULL GROUP BY 1")
        names = dict(cur.fetchall())
    for k in keys:
        if k[:2].upper() == "T:":
            t = intel.E.resolve_symbol(k[2:]) or k[2:].strip().upper()
            e = {"key": "T:" + t, "ticker": t, "name": names.get(t) or t, "companies": u["groups"].get(t, [])}
            if not e["companies"]:
                missing.append({"key": k, "name": t, "mark": "unknown", "why": "we read no careers board for this ticker"})
                continue
        else:
            try:
                r = intel.resolve_entity(conn, k)
            except (LookupError, ValueError):
                missing.append({"key": k, "name": k.partition(":")[2] or k, "mark": "unknown", "why": "no employer of that name in the index"})
                continue
            e = {"key": k, "ticker": None, "name": r["label"], "companies": r["companies"]}
        if e["key"].lower() not in seen:
            seen.add(e["key"].lower())
            found.append(e)
    return found, missing


def _shared(conn):
    return lambda end, n: intel.shared_moves(conn, end, n)["ratios"]


# ------------------------------------------------------------------------------- the brief
def build(conn, keys: list, days=7, history_days: Optional[int] = None, reports=None) -> dict:
    """`reports`: callable(symbols) -> [{symbol, report_date, days_to_report}] or None when the calendar cannot
    be read. `history_days` is a trial's limit: nothing older is shown."""
    days = window(days, history_days)
    keys = list(dict.fromkeys(k.strip() for k in keys if k.strip()))
    if not keys:
        raise ValueError("Give at least one entity (a ticker as T:NVDA or a company name).")
    if len(keys) > MAX_NAMES:
        raise ValueError(f"A brief covers {MAX_NAMES} names at most.")
    u = intel.universe(conn)
    day = u["day"]
    if not day:
        return {"as_of": None, "days": days, "rows": [], "not_measured": [], "events": [], "reports": [], "headlines": []}
    ents, missing = _resolve(conn, u, keys)
    listed = {e["key"] for e in ents if e["ticker"]}
    other = sorted({c for e in ents if e["key"] not in listed for c in e["companies"]})
    # Employers outside the listed universe get the same change from a panel of their own.
    panel2 = intel.load_panel(conn, other, max(days, 7 * intel.SPARK_WEEKS), day) if other else None
    shared, d0 = _shared(conn), day.toordinal()
    ratios = shared(day, days)
    tested = {r["name"]: r for r in (u["now"] or {}).get("rows", [])}
    stopped = (u["now"] or {}).get("stopped", {})
    rows = []
    for e in ents:
        p = u["panel"] if e["key"] in listed else panel2
        s = tested.get(e["ticker"]) or {}
        c = hs.change(p, e["companies"], day, days, shared=ratios)
        if e["ticker"]:
            hist = u["weekly"]["history"].get(e["ticker"], [])
        else:
            hist = [hs.change(p, e["companies"], day - _dt.timedelta(days=7 * k), 7) for k in range(intel.SPARK_WEEKS - 1, -1, -1)]
        if history_days:
            cut = (day - _dt.timedelta(days=history_days)).isoformat()
            hist = [w for w in hist if w["base"] >= cut]
        rows.append({"key": e["key"], "ticker": e["ticker"], "name": e["name"], "sector": u["sectors"].get(e["ticker"]),
                     "open_roles": sum((p.reading(co, d0) or (0, 0))[1] for co in e["companies"]),
                     "change": c, "chg_pct": c["chg_pct"], "mark": c["mark"], "z": s.get("z"), "q": s.get("q"),
                     "unusual": bool(s.get("unusual")), "openings_stopped": e["ticker"] in stopped,
                     "stopped_q": (stopped.get(e["ticker"]) or {}).get("q"), "spark": intel._spark(hist),
                     "untested": None if e["ticker"] else NOT_LISTED})
    rows.sort(key=hs._evidence)
    off = [{"key": r["key"], "name": r["ticker"] or r["name"], "mark": r["mark"], "why": r["change"]["mark_text"]}
           for r in rows if r["mark"] in WITHHELD] + missing
    events = _events(conn, u, ents, listed, day, history_days)
    week = (day - _dt.timedelta(days=7)).isoformat()
    flagged = [r for r in rows if r["unusual"] or r["openings_stopped"]]
    recent = [e for e in events if e["date"] > week]
    total = _total(u["panel"], panel2, ents, listed, day, days)
    syms = sorted(e["ticker"] for e in ents if e["ticker"])
    cal = reports(syms) if reports and syms else []
    return {"as_of": day.isoformat(), "days": days, "names": len(ents) + len(missing), "rows": rows, "not_measured": off,
            "numbers": {"open_roles": sum(r["open_roles"] for r in rows), "change": total,
                        "measured": len(ents) - sum(r["mark"] in WITHHELD for r in rows),
                        "unusual": len(flagged), "tested": sum(r["q"] is not None for r in rows)},
            "quiet": not flagged and not recent, "events": events, "events_days": EVENT_DAYS,
            "reports": cal or [], "reports_available": cal is not None, "headlines": _headlines(conn, rows),
            "note": (f"Each change compares the same employers {days} days apart. `unusual` is this week tested against every listed "
                     f"name we read at a false discovery rate of {hs.Q_FLAG:.0%}, not only against this list. Under {hs.MIN_BASE} "
                     "roles at the start a change is given as two counts.")}


def _total(panel, panel2, ents, listed, day, days) -> dict:
    """The whole list on the same employers at both dates; an employer in two names counts once, and one we
    could not compare is left out of both sides."""
    at = {co: panel2 for e in ents if e["key"] not in listed for co in e["companies"]}
    at.update({co: panel for e in ents if e["key"] in listed for co in e["companies"]})
    wins = [w for co, p in at.items() for w in [_window(p, co, day, days)] if w]
    before, after = sum(w["before"] for w in wins), sum(w["after"] for w in wins)
    return {"before": before if wins else None, "after": after if wins else None, "net": after - before if wins else None,
            "employers": len(wins), "of": len(at), "chg_pct": hs._pct(before, after) if before >= hs.MIN_BASE else None}


def _window(panel, co: str, day: _dt.date, days: int) -> Optional[dict]:
    """The two reads one employer's change rests on, or None when it was left out of it."""
    c = hs.change(panel, [co], day, days)
    if not c["employers"]:
        return None
    lo, hi = panel.reading(co, day.toordinal() - days), panel.reading(co, day.toordinal())
    return {"from": _dt.date.fromordinal(lo[0]), "to": _dt.date.fromordinal(hi[0]), "before": lo[1], "after": hi[1]}


def _events(conn, u, ents, listed, day, history_days) -> list:
    """Dated observations of the last weeks, newest first: tested weekly moves for listed names, and new places
    and leadership hiring for every name."""
    cut = (day - _dt.timedelta(days=min(EVENT_DAYS, history_days or EVENT_DAYS))).isoformat()
    out = [dict(e, key=x["key"], name=x["ticker"] or x["name"]) for x in ents if x["key"] in listed
           for e in u["weekly"]["events"].get(x["ticker"], [])]
    if history_days and history_days < MIX_DAYS:
        return sorted((e for e in out if e["date"] >= cut), key=lambda e: e["date"], reverse=True)
    of: dict = {}
    for x in ents:
        for co in x["companies"]:
            of.setdefault(co, []).append(x["key"])
    mix: dict = {}
    with conn.cursor() as cur:
        cur.execute("""SELECT snapshot_date, company, by_country, by_city, by_seniority FROM company_daily
                       WHERE company = ANY(%s) AND observed AND snapshot_date > %s::date - %s AND snapshot_date <= %s""",
                    (sorted(of), day, MIX_DAYS, day))
        for d, co, country, city, level in cur.fetchall():
            for k in of[co]:
                row = mix.setdefault(k, {}).setdefault(d, {"d": d.isoformat(), "observed": True, "by_country": {}, "by_city": {}, "by_seniority": {}})
                for name, val in (("by_country", country), ("by_city", city), ("by_seniority", level)):
                    for key, n in (val or {}).items():
                        key = city_resolver.label(key, co) if name == "by_city" else key
                        row[name][key] = row[name].get(key, 0) + int(n or 0)
    for x in ents:
        if x["key"] not in mix:
            continue
        panel = u["panel"] if x["key"] in listed else intel.load_panel(conn, x["companies"], MIX_DAYS, day)
        for e in hs.mix_events([mix[x["key"]][d] for d in sorted(mix[x["key"]])], intel._ours(conn, x["companies"], panel)):
            if e["type"] == "new_geography":
                e["basis"]["distinct_titles"] = intel._distinct_titles(conn, x["companies"], e)
                if e["basis"]["distinct_titles"] < hs.NEW_GEO_MIN:
                    continue
            out.append(dict(e, key=x["key"], name=x["ticker"] or x["name"]))
    return sorted((e for e in out if e["date"] >= cut), key=lambda e: (e["date"], e["name"]), reverse=True)


def _headlines(conn, rows: list, limit: int = 8) -> list:
    """What the News tab has already fetched for these names. The brief itself never waits for a news site."""
    keys = {f"workforce:{intel._clean_query(r['name']).lower()}": r for r in rows}
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('intel_news_cache')")
        if not cur.fetchone()[0]:
            return []
        cur.execute("SELECT cache_key, fetched_at, items FROM intel_news_cache WHERE cache_key = ANY(%s) AND fetched_at > NOW() - INTERVAL '3 days'",
                    (list(keys),))
        got = cur.fetchall()
    return [{"key": keys[k]["key"], "name": keys[k]["ticker"] or keys[k]["name"], "fetched_at": at.isoformat(), **i}
            for k, at, items in got for i in (items or [])[:2]][:limit]


# ------------------------------------------------------------------------------- the drawer
STATES = ("opened", "closed", "open")
_IN = {"opened": "j.scraped_at >= w.lo + 1 AND j.scraped_at < w.hi + 1",
       "closed": "NOT j.is_active AND j.closed_at >= w.lo + 1 AND j.closed_at < w.hi + 1 AND j.closed_reason IS NOT NULL "
                 "AND j.closed_reason NOT LIKE ALL(%(ours)s)",
       "ours": "NOT j.is_active AND j.closed_at >= w.lo + 1 AND j.closed_at < w.hi + 1 AND j.closed_reason LIKE ANY(%(ours)s)",
       "open": "j.is_active"}


def reason(code: Optional[str]) -> Optional[str]:
    """Why a posting is closed, in words."""
    if not code:
        return None
    if code == "board_diff":
        return "gone from the employer's board"
    if re.search(r"(404|410)", code):
        return "its page is gone"
    if "wording" in code:
        return "its page says it is closed"
    if code.startswith("cleanup:duplicate"):
        return "removed by us: a second copy"
    if code.startswith(("cleanup:", "unconfirmed_")):
        return "removed by us"
    return "the employer's system says it is closed"


def _spans(panel, cos: list, day: _dt.date, days: int) -> tuple[dict, dict]:
    """({employer: the two reads its change rests on}, the same with the plain window for one that was left out)."""
    wins = {co: w for co in cos for w in [_window(panel, co, day, days)] if w}
    return wins, {co: wins.get(co) or {"from": day - _dt.timedelta(days=days), "to": day} for co in cos}


_FROM = "FROM unnest(%(cos)s::text[], %(lo)s::date[], %(hi)s::date[]) AS w(company, lo, hi) JOIN jobs_now j ON j.company = w.company"


def _args(use: dict) -> dict:
    return {"cos": list(use), "lo": [w["from"] for w in use.values()], "hi": [w["to"] for w in use.values()], "ours": list(OUR_CLOSE_REASONS)}


# ---- Growth against replacement: our proxy, and the only place its rule is written.
AGAIN_DAYS = 60
KINDS = {"replacement": f"The same employer closed a posting with the same title and place in the {AGAIN_DAYS} days before",
         "growth": f"No posting with that title and place had closed at that employer in the {AGAIN_DAYS} days before"}


def split_opened(conn, use: dict) -> dict:
    """The postings opened in each employer's window, as {"replacement": [ids], "growth": [ids]}. One we removed
    ourselves is in neither."""
    with conn.cursor() as cur:
        # One pass over these employers' rows; a lookup per posting took minutes on a large name (intel.lifecycle).
        cur.execute("""
            WITH x AS MATERIALIZED (
                SELECT j.id, j.company, lower(trim(j.title)) AS t, lower(trim(COALESCE(j.location, ''))) AS l, j.scraped_at,
                       CASE WHEN NOT j.is_active THEN COALESCE(j.closed_at, j.last_seen_at) END AS gone,
                       (""" + _IN["opened"] + """) AS fresh
                """ + _FROM + """
                WHERE COALESCE(j.closed_reason, '') NOT LIKE ALL(%(ours)s)
                  AND (""" + _IN["opened"] + """ OR (NOT j.is_active AND COALESCE(j.closed_at, j.last_seen_at) >= w.lo + 1 - %(again)s)))
            SELECT n.id, EXISTS (SELECT 1 FROM x p WHERE p.company = n.company AND p.t = n.t AND p.l = n.l AND p.id <> n.id
                                 AND p.gone <= n.scraped_at AND p.gone >= n.scraped_at - %(again)s * INTERVAL '1 day')
            FROM x n WHERE n.fresh""", dict(_args(use), again=AGAIN_DAYS))
        out: dict = {"replacement": [], "growth": []}
        for i, again in cur.fetchall():
            out["replacement" if again else "growth"].append(i)
    return out


FIELDS = {"function": "split_part(j.category_path, '/', 1) = %(function)s",
          "country": "COALESCE(NULLIF(j.location_scope, ''), 'unspecified') = %(country)s",
          "skill": "%(skill)s = ANY(j.tech_stack)"}
_CITY = "LOWER(TRIM(split_part(COALESCE(j.location, ''), ',', 1)))"


def _narrow(conn, use: dict, only: dict) -> tuple[str, dict]:
    """SQL and arguments for a card's own postings: function, country, city, skill, or a side of the proxy (kind)."""
    sql, args = [], {}
    for k, v in only.items():
        if k in FIELDS:
            sql.append(FIELDS[k])
            args[k] = v
        elif k == "city":                       # as the panel names it: every spelling that resolves to this city
            with conn.cursor() as cur:
                cur.execute(f"SELECT DISTINCT j.company, {_CITY} FROM jobs_now j WHERE j.company = ANY(%s) AND COALESCE(j.location, '') <> ''", (list(use),))
                hits = [(co, c) for co, c in cur.fetchall() if city_resolver.label(c, co) == v]
            sql.append(f"(j.company, {_CITY}) IN (SELECT * FROM unnest(%(city_co)s::text[], %(city)s::text[]))")
            args.update(city_co=[h[0] for h in hits], city=[h[1] for h in hits])
        elif k == "kind":
            if v not in KINDS:
                raise ValueError("kind must be growth or replacement.")
            sql.append("j.id = ANY(%(ids)s)")
            args["ids"] = split_opened(conn, use)[v]
        else:
            raise ValueError(f"Unknown filter {k}.")
    return "".join(" AND " + x for x in sql), args


def postings(conn, key: str, days=7, state: str = "opened", limit=25, offset=0, history_days: Optional[int] = None,
             only: Optional[dict] = None) -> dict:
    """The postings and the reads behind one row of the brief, over the same employers and the same two reads.
    `only` keeps the ones behind one figure of the Name page: {function, country, city, skill, kind: value}."""
    if state not in STATES:
        raise ValueError("state must be opened, closed or open.")
    try:
        limit, offset = max(1, min(int(limit or 25), 100)), max(0, min(int(offset or 0), 5000))
    except (TypeError, ValueError):
        raise ValueError("limit and offset must be numbers.") from None
    days, u = window(days, history_days), intel.universe(conn)
    day = u["day"]
    if not day:
        raise LookupError("No measured day yet.")
    ents, _missing = _resolve(conn, u, [key])
    if not ents:
        raise LookupError(f"No employer in the index matches {key}.")
    e = ents[0]
    panel = u["panel"] if e["ticker"] else intel.load_panel(conn, e["companies"], days, day)
    c = hs.change(panel, e["companies"], day, days, shared=_shared(conn)(day, days))
    # An employer that was left out has no pair of reads: it is listed over the plain window, and said so.
    wins, every = _spans(panel, e["companies"], day, days)
    only = {k: v for k, v in (only or {}).items() if v}
    if "kind" in only:
        state = "opened"
    use = wins if state != "open" and wins and "kind" not in only else every
    more, extra = _narrow(conn, use, only)
    args, frm = {**_args(use), **extra}, _FROM + more
    with conn.cursor() as cur:
        cur.execute("SELECT " + ", ".join(f"COUNT(*) FILTER (WHERE {_IN[s]})" for s in ("opened", "closed", "ours", "open")) + " " + frm, args)
        n = dict(zip(("opened", "closed", "ours", "open"), cur.fetchone()))
        order = "j.closed_at" if state == "closed" else "j.scraped_at"
        cur.execute(f"""SELECT j.id, j.title, j.company, j.url, j.location, j.role_type, j.scraped_at::date, j.last_seen_at::date,
                               j.is_active, j.closed_at::date, j.closed_reason
                        {frm} WHERE {_IN[state]} ORDER BY {order} DESC, j.id DESC LIMIT %(limit)s OFFSET %(offset)s""",
                    dict(args, limit=limit, offset=offset))
        rows = [{"id": r[0], "title": r[1], "company": r[2], "url": r[3], "location": r[4], "level": (r[5] or "").replace("_", " ") or None,
                 "first_seen": r[6].isoformat() if r[6] else None, "last_seen": r[7].isoformat() if r[7] else None, "open": r[8],
                 "closed_on": r[9].isoformat() if r[9] else None, "reason": reason(r[10])} for r in cur.fetchall()]
        cur.execute("""SELECT snapshot_date, COUNT(*) FILTER (WHERE observed AND COALESCE(read_state, 'complete') = 'complete'),
                              COUNT(*) FILTER (WHERE read_state = 'partial'), COUNT(*)
                       FROM company_daily WHERE company = ANY(%s) AND snapshot_date >= %s::date - %s AND snapshot_date <= %s
                       GROUP BY 1 ORDER BY 1""", (e["companies"], day, days, day))
        reads = [{"date": d.isoformat(), "complete": full, "partial": part, "employers": tot} for d, full, part, tot in cur.fetchall()]
    total = int(n[state])
    return {"key": e["key"], "name": e["name"], "ticker": e["ticker"], "as_of": day.isoformat(), "days": days, "state": state, "change": c,
            "counts": {k: int(v) for k, v in n.items()}, "only": only, "tie": part(only, n[state], state) if only else tie(c, n), "total": total, "offset": offset,
            "has_more": offset + len(rows) < total, "roles": rows, "reads": reads,
            "employers": [{"company": co, "from": w["from"].isoformat(), "to": w["to"].isoformat(), "compared": co in wins,
                           "before": w.get("before"), "after": w.get("after")} for co, w in every.items()]}


def part(only: dict, n: int, state: str) -> dict:
    """What a list narrowed to one figure holds. It is a part of the name's roles, so it is never tied to the change."""
    if "kind" in only:
        text = f"{KINDS[only['kind']]}. This is our proxy, not something the employer states."
    else:
        text = f"Roles in this group {'open now' if state == 'open' else state + ' in the window'}: {n:,}."
    return {"net": None, "listed": None, "gap": None, "text": text}


def tie(c: dict, n: dict) -> dict:
    """How the postings add up to the change on the row, or by how much they do not and why."""
    if c.get("net") is None:
        return {"net": None, "listed": None, "gap": None, "text": f"No change is shown: {c.get('mark_text') or 'it was not measured'}. "
                "These are the postings we have for the window."}
    listed = int(n["opened"]) - int(n["closed"]) - int(n["ours"])
    gap = c["net"] - listed
    text = f"{n['opened']:,} opened less {n['closed']:,} closed" + (f" and {n['ours']:,} removed by us" if n["ours"] else "")
    text += f" is {listed:+,}, " + ("the change shown." if not gap else f"and the change shown is {c['net']:+,}.")
    if gap:
        text += (f" {abs(gap):,} {'is' if abs(gap) == 1 else 'are'} not in the list: a role that closed and came back keeps one entry, "
                 "and a count is taken at the hour a board was read.")
    return {"net": c["net"], "listed": listed, "gap": gap, "text": text}


# ------------------------------------------------------------------------------- shared lists
def _clean(name, entities) -> tuple[str, list]:
    name = intel._s(name, 60)
    ents = list(dict.fromkeys(x for x in (intel._s(e, 120) for e in (entities or [])[:MAX_NAMES] if isinstance(e, str)) if x))
    if not name:
        raise ValueError("Give the list a name.")
    if not ents:
        raise ValueError("A shared list needs at least one name.")
    return name, ents


def lists(cur, scope: str) -> list:
    cur.execute("SELECT id, name, entities, updated_at FROM intel_lists WHERE scope = %s ORDER BY lower(name), id", (scope,))
    return [{"id": i, "name": n, "entities": e, "updated_at": at.isoformat(), "shared": True} for i, n, e, at in cur.fetchall()]


def save_list(cur, scope: str, clerk_id: str, name, entities, list_id: str = "") -> dict:
    """Share a list, or change one the organisation already shares."""
    name, ents = _clean(name, entities)
    if list_id:
        cur.execute("UPDATE intel_lists SET name = %s, entities = %s, updated_at = NOW() WHERE id = %s AND scope = %s",
                    (name, json.dumps(ents), list_id, scope))
        if not cur.rowcount:
            raise LookupError("That list is private or no longer shared.")
        return {"id": list_id, "name": name, "entities": ents, "shared": True}
    cur.execute("SELECT COUNT(*) FROM intel_lists WHERE scope = %s", (scope,))
    if cur.fetchone()[0] >= MAX_LISTS:
        raise ValueError(f"An organisation can share {MAX_LISTS} lists.")
    new = secrets.token_urlsafe(9)
    cur.execute("INSERT INTO intel_lists (id, scope, name, entities, created_by) VALUES (%s, %s, %s, %s, %s)",
                (new, scope, name, json.dumps(ents), clerk_id))
    return {"id": new, "name": name, "entities": ents, "shared": True}


def remove_list(cur, scope: str, list_id: str) -> bool:
    cur.execute("DELETE FROM intel_lists WHERE id = %s AND scope = %s", (list_id, scope))
    return cur.rowcount == 1


def export(cur, clerk_id: str) -> list:
    cur.execute("SELECT id, name, entities, updated_at FROM intel_lists WHERE created_by = %s", (clerk_id,))
    return [dict(zip(("id", "name", "entities", "updated_at"), r)) for r in cur.fetchall()]


def forget(cur, clerk_id: str) -> int:
    """The list belongs to the organisation; the person's name comes off it."""
    cur.execute("UPDATE intel_lists SET created_by = NULL WHERE created_by = %s", (clerk_id,))
    return cur.rowcount
