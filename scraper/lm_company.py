"""One company's record for a private-markets seat (`lm_company`): what is open, how it moved, what
happened, what is stuck, who it compares with, and the postings behind each of those numbers.

It wraps readers that already exist (intel.series, intel.lifecycle, company_events' detectors,
labour_market.lm_peers, adopters) so a private-markets seat needs no access to the public-markets
endpoints they also serve. Rules:
  * A day we did not read every one of the company's boards is a gap (level None), never a zero.
  * The line starts at the first well-read panel day.
  * A change across a source change on our side is blank and says why (labour_market.growth_for).
  * Days open and reposts are withheld when the employer's feed rotates: postings that appear and
    vanish between reads say nothing about how hard a role is to fill.
  * Every number a page may open carries a `postings` query; the answer to that query has a `total`
    counted by the same rule, over closed postings too.
"""
from __future__ import annotations

import datetime as _dt

import numpy as np

import company_events
import hiring_signals
import intel
import labour_market as lm

DAYS = 180
ROTATES = 0.3          # share of closed postings that were gone the day they appeared
MIN_CLOSED = 10        # closed postings needed before a median is worth reading
STUCK_DAYS = 60
SETS = ("open", "stuck", "opened", "closed", "moved")
PAGE = 50


def _date(v):
    try:
        return _dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        raise ValueError(f"{v!r} is not a date like 2026-12-18.")


def find(ctx, conn, name: str) -> dict:
    """The employer a name or picker key stands for: {label, value, names, codes, status}. Several or
    only near matches raise LookupError naming them: this never picks one for the reader."""
    import lm_pf
    import lm_search
    r = lm_pf.resolve_one(ctx, conn, name)
    if r["status"] in ("matched", "no_open_roles"):
        rec = next((x for x, s in lm_search.lookup(ctx, r["label"] or name, 3)
                    if r["label"] in (x["label"], *[ctx.ix.v_company.values[c] for c in x["codes"]])), None)
        codes = list(rec["codes"]) if rec else lm.entity_codes(ctx, conn, r["value"] or name)
        names = [ctx.ix.v_company.values[c] for c in codes]
        if not names and conn is not None:            # known to us, nothing open: the panel still has its past
            try:
                names = intel.resolve_entity(conn, r["label"] or name)["companies"]
            except LookupError:
                names = [r["label"] or name]
        return {"label": rec["label"] if rec else r["label"], "value": rec["value"] if rec else r["value"], "names": names,
                "codes": codes, "status": r["status"]}
    near = [c["label"] for c in r["candidates"]]
    raise LookupError(f"No employer called {name!r} in our records." + (f" Did you mean {', '.join(near)}?" if near else ""))


def line(series: list, since) -> list:
    """[{d, level, index}] from intel.series rows: a day on which not every board was read is a gap."""
    out = []
    for r in series:
        if since and r["d"] < since:
            continue
        ok = r.get("level") is not None and (r.get("coverage") or 0) >= 0.999
        out.append({"d": r["d"], "level": int(r["level"]) if ok else None, "index": r["index"] if ok else None})
    while out and out[0]["level"] is None:
        out.pop(0)
    base = out[0]["index"] if out else None
    for p in out:
        p["index"] = round(100.0 * p["index"] / base, 1) if base and p["index"] is not None else None
    return out


def source_marks(series: list, since) -> list:
    return [{"d": r["d"], "kind": "new_board" if r["new_boards"] else "reader_step"} for r in series
            if (r["new_boards"] or r["coverage_steps"] or r.get("reader_changes")) and (not since or r["d"] > since)]


def mix_rows(conn, companies: list, days: int) -> list[dict]:
    """The entity's observed `company_daily` mix per day, summed over its companies, oldest first."""
    mix: dict = {}
    with conn.cursor() as cur:
        cur.execute("""SELECT snapshot_date, by_country, by_city, by_seniority, by_function, by_skill FROM company_daily
                       WHERE company = ANY(%s) AND observed AND snapshot_date >= CURRENT_DATE - %s""",
                    (companies, days))
        for d, *cols in cur.fetchall():
            row = mix.setdefault(d.isoformat(), {"d": d.isoformat(), "observed": True,
                                                 "by_country": {}, "by_city": {}, "by_seniority": {},
                                                 "by_function": {}, "by_skill": {}})
            for name, val in zip(("by_country", "by_city", "by_seniority", "by_function", "by_skill"), cols):
                for k, n in (val or {}).items():
                    row[name][k] = row[name].get(k, 0) + int(n or 0)
    return sorted(mix.values(), key=lambda r: r["d"])


def event_postings(ev: dict) -> dict:
    """The postings query behind one event, with the count its basis states."""
    b, day = ev["basis"], _dt.date.fromisoformat(ev["date"])
    wk = {"from": (day - _dt.timedelta(days=6)).isoformat(), "to": ev["date"]}
    t = ev["type"]
    if t == "mass_removal":
        return {"set": "closed", **wk, "n": b["closed_7d"]}
    if t == "freeze":
        return {"set": "opened", "from": (day - _dt.timedelta(days=34)).isoformat(), "to": ev["date"], "n": None}
    if t == "new_geography":
        return {"set": "opened", "from": (day - _dt.timedelta(days=27)).isoformat(), "to": ev["date"], b["scope"]: b["place"], "n": b["roles"]}
    if t == "leadership_hiring":
        return {"set": "opened", "from": (day - _dt.timedelta(days=27)).isoformat(), "to": ev["date"], "role_type": company_events.LEAD_KEY, "n": None}
    return {"set": "opened", **wk, "n": None}


_COLS = """id, title, location, url, scraped_at::date, last_seen_at::date, is_active, split_part(category_path, '/', 1),
           EXTRACT(EPOCH FROM (CASE WHEN is_active THEN NOW() ELSE last_seen_at END - scraped_at)) / 86400.0"""


def _posting(r) -> dict:
    return {"id": r[0], "title": r[1], "location": r[2], "url": r[3], "first_seen": r[4].isoformat() if r[4] else None,
            "last_seen": r[5].isoformat() if r[5] else None, "open": bool(r[6]), "function": r[7] or None,
            "days_open": max(0, int(r[8] or 0))}


def postings(ctx, conn, names: list, codes: list, query: dict) -> dict:
    """{set, total, open, closed, rows} for one number on the record, newest first, PAGE at a time."""
    q1 = lambda k, d="": lm._q1(query, k, d)      # noqa: E731
    which = q1("postings")
    if which not in SETS:
        raise ValueError("postings must be one of: " + ", ".join(SETS) + ".")
    offset = lm._int(q1("offset"), 0, 0, 100000)
    limit = lm._int(q1("limit"), PAGE, 1, 200)
    where, args = ["company = ANY(%s)", "NOT COALESCE(is_aggregator, FALSE)"], [names]
    order = "scraped_at DESC, id DESC"
    if which in ("open", "stuck"):
        # The rows the count came from: the live index, not a second definition of "open".
        rows = np.flatnonzero(ctx.live() & np.isin(ctx.ix.company, codes)) if codes else np.zeros(0, dtype=np.int64)
        where, args = ["id = ANY(%s)"], [[int(i) for i in ctx.ix.id[rows]]]
        if which == "stuck":
            where.append("scraped_at < NOW() - %s * INTERVAL '1 day'")
            args.append(STUCK_DAYS)
            order = "scraped_at, id"
    else:
        lo, hi = _date(q1("from")), _date(q1("to") or _dt.date.today())
        cap = lm.hist_cap(query)
        if cap:
            lo = max(lo, _dt.date.today() - _dt.timedelta(days=cap))
        op, cl = "scraped_at::date BETWEEN %s AND %s", "(NOT is_active AND last_seen_at::date BETWEEN %s AND %s)"
        where.append({"opened": op, "closed": cl, "moved": f"({op} OR {cl})"}[which])
        args += [lo, hi] * (2 if which == "moved" else 1)
    for key, col in (("function", "split_part(category_path, '/', 1)"), ("country", "location_scope"),
                     ("city", "LOWER(TRIM(split_part(COALESCE(location, ''), ',', 1)))"), ("role_type", "role_type")):
        if q1(key):
            where.append(f"{col} = %s")
            args.append(q1(key).lower())
    w = " AND ".join(where)
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*), COUNT(*) FILTER (WHERE is_active) FROM jobs_now WHERE {w}", args)
        total, opn = cur.fetchone()
        cur.execute(f"SELECT {_COLS} FROM jobs_now WHERE {w} ORDER BY {order} LIMIT %s OFFSET %s", args + [limit, offset])
        rows = [_posting(r) for r in cur.fetchall()]
    conn.commit()
    return {"set": which, "total": int(total), "open": int(opn), "closed": int(total - opn), "offset": offset, "limit": limit,
            "rows": rows}


def reposts(conn, names: list, days: int = 90, limit: int = 10) -> list:
    """Roles that closed and came back within 30 days (intel.lifecycle's rule), by title and place."""
    with conn.cursor() as cur:
        cur.execute("""
            WITH j AS (SELECT id, title, location, lower(title) AS t, lower(COALESCE(location, '')) AS l, scraped_at, last_seen_at, is_active
                       FROM jobs_now WHERE company = ANY(%s) AND (is_active OR last_seen_at >= NOW() - (%s + 30) * INTERVAL '1 day'))
            SELECT MIN(a.title), MIN(a.location), COUNT(DISTINCT b.id), MAX(b.scraped_at)::date, BOOL_OR(b.is_active)
            FROM j a JOIN j b ON b.t = a.t AND b.l = a.l AND b.id <> a.id AND b.scraped_at > a.last_seen_at
                 AND b.scraped_at <= a.last_seen_at + INTERVAL '30 days'
            WHERE NOT a.is_active AND a.last_seen_at >= NOW() - %s * INTERVAL '1 day'
            GROUP BY a.t, a.l ORDER BY 3 DESC, 4 DESC LIMIT %s""", (names, days, days, limit))
        rows = cur.fetchall()
    conn.commit()
    return [{"title": t, "location": loc, "times": int(n), "last_reposted": d.isoformat(), "open": bool(o)} for t, loc, n, d, o in rows]


def product(ctx, conn, ent: dict):
    """Demand for this company's own product, when it sells a tool we track (vendors.VENDOR_DEFS): who
    names it, its share of employers in the category, and who named it for the first time lately."""
    import entities
    import vendors
    keys = {ent["label"].lower(), entities.normalize(ent["label"])}
    tool = next((v for v in vendors.VENDOR_DEFS if v in keys), None)
    if tool is None:
        return None
    cat = vendors.VENDOR_DEFS[tool][0]
    live = ctx.live()

    def employers(skill):
        r = ctx.skill_rows(skill)
        r = r[live[r] & ~np.isin(ctx.ix.company[r], ent["codes"])]
        return r, set(np.unique(ctx.ix.company[r]).tolist())
    rows, mine = employers(tool)
    any_ = set().union(*(employers(v)[1] for v in vendors.CATEGORY_MEMBERS.get(cat, [tool])))
    top = lm.top_counts(ctx.ix.company[rows], ctx.ix.v_company.values, 8, ctx.C + 1) if len(rows) else []
    out = {"tool": tool, "label": vendors.skill_label(tool), "category": vendors.category_label(cat), "employers": len(mine),
           "roles": int(len(rows)), "category_employers": len(any_), "category_share": lm._r(len(mine) / len(any_)) if any_ else None,
           "top": [{"company": c, "roles": n} for c, n in top], "adopters": None}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT payload FROM adopters_cache WHERE tool = %s", (tool,))
            hit = cur.fetchone()
        conn.commit()
        if hit and not hit[0].get("note"):
            ad = [r for r in hit[0]["rows"] if r["company"] not in ent["names"]]
            two = [r for r in ad if r["mentions"] >= 2]
            out["adopters"] = {"since": hit[0]["since"], "as_of": hit[0]["as_of"], "total": len(ad), "two_or_more": len(two),
                               "rows": [{"company": r["company"], "roles": r["mentions"], "first_seen": r["first_seen"]} for r in (two or ad)[:8]]}
    except Exception:
        conn.rollback()
    return out


METHOD = ("Open roles are live postings on the employer's own board. Changes are same-store and blank across a source "
          "change on our side. The line is the daily count of open roles; a day on which we did not read every board is "
          "a gap. Events are dated observations, never forecasts, and removed postings may have been filled, cancelled or "
          "moved. Days open is last seen minus first seen over postings that closed in 90 days: a lower bound.")


def lm_company(ctx, conn, query):
    name = lm._q1(query, "company")
    if not name:
        raise ValueError("company= is required (a name or a picker key).")
    ent = find(ctx, conn, name)
    names, codes = ent["names"], ent["codes"]
    head = {"company": ent["label"], "value": ent["value"], "spellings": names[:12]}
    if lm._q1(query, "postings"):
        return {**head, "as_of": lm._iso(ctx.ix.loaded_at), "postings": postings(ctx, conn, names, codes, query)}
    cap = lm.hist_cap(query)
    days = min(lm._int(lm._q1(query, "days"), DAYS, 7, intel.MAX_DAYS), cap or intel.MAX_DAYS)
    c0 = codes[0] if codes else None
    at = (lambda k: lm._attr(ctx, k, c0)) if c0 is not None else (lambda k: None)
    since = lm.well_read_since(conn)
    since = since.isoformat() if since else None
    if cap:
        since = max(since or "", (_dt.date.today() - _dt.timedelta(days=cap)).isoformat())
    with conn.cursor() as cur:
        cur.execute("SELECT MIN(snapshot_date), MAX(snapshot_date) FROM company_daily WHERE company = ANY(%s) AND observed", (names,))
        first, last = cur.fetchone()
    # Events need their own baseline, so they are found on the whole window and shown within the plan's.
    full = intel.series(conn, names, intel.MAX_DAYS)["series"]
    mix = mix_rows(conn, names, intel.MAX_DAYS)
    floor = max(since or "", (_dt.date.today() - _dt.timedelta(days=days)).isoformat())
    events = [{**e, "postings": event_postings(e)} for e in reversed(
        company_events.one_place_a_day(company_events.detect_events(full, mix))) if e["date"] >= floor]
    gs = lm._windows(conn, query)
    change = {}
    for d in (30, 90):
        g = gs[d]
        gr, fl = lm.growth_for(g, names) if g else (None, "unobserved")
        pairs = [g["map"][n] for n in names if n in g["map"] and n not in g["excl"]] if g else []
        change[d] = {"change": lm._r(gr), "flag": fl, "before": sum(p[0] for p in pairs) if pairs else None,
                     "after": sum(p[1] for p in pairs) if pairs else None, "since": g.get("since") if g else None,
                     "as_of": g.get("as_of") if g else None}
    life = intel.lifecycle(conn, names, 90)
    c = life["closed"]
    rotates = c["n"] >= MIN_CLOSED and (c["share_closed_same_day"] or 0) >= ROTATES
    why = "rotates" if rotates else "thin_base" if c["n"] < MIN_CLOSED else None
    roles = int(sum(lm.co_roles(ctx)[x] for x in codes))
    stuck = {"withheld": "rotates"} if rotates else {"withheld": None, "over_60d": None, "rows": [], "reposts": reposts(conn, names)}
    if not rotates:
        p = postings(ctx, conn, names, codes, {"postings": ["stuck"], "limit": ["10"]})
        stuck.update(over_60d=p["total"], rows=p["rows"])
        for r in p["rows"]:          # already up when our reading began: open at least this long
            r["at_least"] = bool(first) and (_dt.date.fromisoformat(r["first_seen"]) - first).days <= lm.GRACE_DAYS
    peers, bench = [], []
    if codes and lm._q1(query, "peers_off") != "1":
        try:
            pr = lm.lm_peers(ctx, conn, {"company": [ent["value"]], "limit": ["5"], **({"_hist": [str(cap)]} if cap else {}),
                                         **{k: query[k] for k in ("peers", "peers_nl") if lm._q1(query, k)}})
            bench = pr["benchmarks"]
            for x in pr["peers"][:8]:
                peers.append({k: x.get(k) for k in ("company", "roles", "new_30d", "growth_30d", "growth_flag", "growth_90d",
                                                    "growth_90d_flag", "peer_source", "shared_skill_city_pairs", "size_ratio")}
                             | {"names": x["matched"]})
            for x in peers[:3]:
                x["line"] = [{"d": q["d"], "v": q["index"]} for q in line(intel.series(conn, x["names"], days)["series"], since)]
        except LookupError:
            pass
        for x in peers:
            x.pop("names")
    return {**head, "as_of": lm._iso(ctx.ix.loaded_at), "status": ent["status"], "roles": roles,
            "listed": at("listed"), "ticker": at("ticker"), "sector": at("sector"), "funding_stage": at("funding_stage"),
            "hq": lm.hq_obj(ctx, c0) if c0 is not None else None, "home": lm.home_obj(ctx, c0) if c0 is not None else None,
            "reading_since": first.isoformat() if first else None, "last_read": last.isoformat() if last else None,
            "change_30d": change[30], "change_90d": change[90],
            "days_open": {"median": None if why else c["median_days_open"], "closed": c["n"], "withheld": why},
            "line": line([r for r in full if r["d"] >= floor], since), "source_marks": source_marks(full, floor), "events": events,
            "mix_shift": hiring_signals.mix_shift(mix, "by_function", top=6), "stuck": stuck, "peers": peers, "benchmarks": bench,
            "product": product(ctx, conn, ent), "method": METHOD}
