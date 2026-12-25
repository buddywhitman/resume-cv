"""One-page investment memos: /brief/memo/<slug>, made by an analyst seat from one company or a list.

A memo keeps a dated SNAPSHOT of what it said when it was made, and the same page can show the live figures
(`?view=live`); each view is labelled. The snapshot never changes. Whoever made it, or an admin of the same
organisation, can revoke the link or move its expiry; a revoked or expired link answers 410 and no memo is
ever indexed. A company memo names no other company from the maker's portfolio unless it was picked as a peer.
Everything on the page is a count, a date, a title or the maker's own note: nothing is a generated opinion.
"""
from __future__ import annotations

import datetime as _dt
import html
import json
import re
import secrets
from typing import Callable, Optional

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS memos (
    slug        TEXT PRIMARY KEY,
    clerk_id    TEXT NOT NULL,
    org_key     TEXT,
    title       TEXT NOT NULL,
    spec        JSONB NOT NULL,
    snapshot    JSONB NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ,
    views       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_memos_owner ON memos (clerk_id, created_at DESC);
"""
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{6,80}$")
EXPIRY_DAYS = (7, 30, 90)
MAX_PEERS, MAX_LIST = 5, 14
E = html.escape
Fetch = Callable[[str, dict], tuple]          # (sub, query) -> (status, payload), as dashboard.intel_cached
CANNOT = ("Headcount, people who left, hires made, revenue or valuation. A closed posting may have been filled, cancelled or "
          "moved. Roles never posted on the company's own board are not here. Daily history starts on 6 September 2026.")


class Refused(PermissionError):
    pass


class Busy(RuntimeError):
    """The figures cannot be read this moment (the index is building, or too many reads at once)."""


def _get(fetch: Fetch, sub: str, query: dict) -> dict:
    status, payload = fetch(sub, {k: [str(v)] for k, v in query.items() if v not in (None, "")})
    if status != 200:
        raise (Busy if status >= 429 else LookupError)((payload or {}).get("message") or (payload or {}).get("error") or "The figures could not be read. Try again.")
    return payload


def gather(fetch: Fetch, spec: dict, avoid=frozenset()) -> dict:
    """The figures a memo prints. `avoid`: lower-case names left out of suggested peers (the maker's portfolio)."""
    hist = {"_hist": spec["hist"]} if spec.get("hist") else {}
    if spec["kind"] == "company":
        q = {"company": spec["company"], **hist}
        peers = {"peers_nl": "\n".join(spec["peers"])} if spec.get("peers") else {"peers_off": "1"} if spec.get("peers") == [] else {}
        d = _get(fetch, "lm_company", {**q, **peers})
        today = _dt.date.fromisoformat(d["last_read"] or _dt.date.today().isoformat())
        new = _get(fetch, "lm_company", {**q, "postings": "opened", "from": today - _dt.timedelta(days=30), "to": today, "limit": 6})["postings"]
        lead = _get(fetch, "lm_company", {**q, "postings": "open", "role_type": "lead_exec", "limit": 6})["postings"]
        keep = ("company", "roles", "listed", "ticker", "sector", "funding_stage", "reading_since", "last_read", "change_30d", "change_90d",
                "days_open", "line", "source_marks", "mix_shift", "method")
        out = {k: d.get(k) for k in keep}
        ps = [p for p in d["peers"] if spec.get("peers") or p["company"].lower() not in avoid][:MAX_PEERS]
        out["peers"] = [{k: p.get(k) for k in ("company", "roles", "growth_30d", "growth_flag", "peer_source", "shared_skill_city_pairs")} for p in ps]
        out["events"] = d["events"][:4]
        st = d["stuck"]
        out["stuck"] = {"withheld": st["withheld"], "over_60d": st.get("over_60d"), "rows": (st.get("rows") or [])[:5]}
        out["newest"], out["leadership"] = new, lead
        return out
    q = {"companies_nl": "\n".join(spec["companies"]), **hist}
    ch = _get(fetch, "lm_changes", {**q, "days": 30})
    pf = _get(fetch, "lm_portfolio", {**q, "page_size": MAX_LIST, "competitors": "0"})
    return {"last_read": ch["as_of"], "roles": ch["roles"], "growth_30d": ch["growth_30d"], "growth_30d_flag": ch["growth_30d_flag"],
            "counts": ch["companies"], "names": ch["names"], "events": ch["events"][:6], "events_total": len(ch["events"]),
            "rows": [{k: r.get(k) for k in ("company", "roles", "new_30d", "growth_30d", "growth_flag", "growth_90d", "growth_90d_flag")}
                     | {"function": (r["functions"] or [{}])[0].get("key")} for r in pf["companies"]], "method": ch["method"]}


def _names(raw, limit) -> list:
    out = []
    for v in raw if isinstance(raw, list) else []:
        v = re.sub(r"\s+", " ", str(v)).strip()[:120]
        if v and v.lower() not in {x.lower() for x in out}:
            out.append(v)
    return out[:limit]


def create(conn, fetch: Fetch, clerk_id: str, body: dict, org_key: Optional[str] = None, hist: int = 0, avoid=frozenset(),
           now: Optional[_dt.datetime] = None) -> dict:
    note = re.sub(r"[ \t]+", " ", str(body.get("note") or "")).strip()[:400]
    company, companies = str(body.get("company") or "").strip()[:120], _names(body.get("companies"), 500)
    if bool(company) == bool(companies):
        raise ValueError("Give one company, or a list of companies.")
    try:
        days = int(body.get("days") or 30)
    except (TypeError, ValueError):
        days = 0
    if days not in EXPIRY_DAYS:
        raise ValueError(f"days must be one of {', '.join(map(str, EXPIRY_DAYS))}.")
    spec = {"kind": "company" if company else "list", "note": note, "hist": hist or 0}
    if company:
        spec.update(company=company, peers=_names(body.get("peers"), MAX_PEERS) if body.get("peers") is not None else None)
    else:
        spec.update(companies=companies)
    snap = gather(fetch, spec, avoid)
    if company:
        spec["peers"] = [p["company"] for p in snap["peers"]]          # the live view compares with the same peers
    title = snap["company"] if company else (re.sub(r"\s+", " ", str(body.get("title") or "")).strip()[:80] or f"{len(companies)} companies")
    # The company's name is not in the address: a link is pasted into chats and shows up in logs.
    slug = f"memo-{secrets.token_hex(10)}"
    now = now or _dt.datetime.now(_dt.timezone.utc)
    exp = now + _dt.timedelta(days=days)
    with conn.cursor() as cur:
        cur.execute("INSERT INTO memos (slug, clerk_id, org_key, title, spec, snapshot, created_at, expires_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (slug, clerk_id, org_key, title, json.dumps(spec), json.dumps(snap), now, exp))
    conn.commit()
    return {"slug": slug, "title": title, "url": f"/brief/memo/{slug}", "expires_at": exp.isoformat()}


def listing(conn, clerk_id: str, org_key: Optional[str], admin: bool) -> list:
    with conn.cursor() as cur:
        cur.execute("""SELECT slug, title, created_at, expires_at, revoked_at, views, clerk_id FROM memos
                       WHERE clerk_id = %s OR (%s AND org_key IS NOT NULL AND org_key = %s) ORDER BY created_at DESC LIMIT 100""",
                    (clerk_id, admin, org_key))
        rows = cur.fetchall()
    conn.commit()
    now = _dt.datetime.now(_dt.timezone.utc)
    return [{"slug": s, "title": t, "url": f"/brief/memo/{s}", "created_at": c.date().isoformat(), "expires_at": x.date().isoformat(),
             "state": "revoked" if r else "expired" if x <= now else "open", "views": v, "mine": who == clerk_id} for s, t, c, x, r, v, who in rows]


def change(conn, slug: str, clerk_id: str, org_key: Optional[str], admin: bool, revoke: bool = False, days=None) -> None:
    """Revoke a link, or set its expiry to `days` from now. The maker or an admin of the same organisation only."""
    with conn.cursor() as cur:
        cur.execute("SELECT clerk_id, org_key FROM memos WHERE slug = %s", (str(slug or ""),))
        row = cur.fetchone()
        if not row or not (row[0] == clerk_id or (admin and row[1] and row[1] == org_key)):
            conn.rollback()
            raise Refused("Only the person who made this link, or an admin of their organisation, can change it.")
        if revoke:
            cur.execute("UPDATE memos SET revoked_at = COALESCE(revoked_at, NOW()) WHERE slug = %s", (slug,))
        else:
            if days not in EXPIRY_DAYS:
                conn.rollback()
                raise ValueError(f"days must be one of {', '.join(map(str, EXPIRY_DAYS))}.")
            cur.execute("UPDATE memos SET expires_at = NOW() + %s * INTERVAL '1 day' WHERE slug = %s", (days, slug))
    conn.commit()


def load(conn, slug: str) -> tuple:
    """(memo or None, state): state is open, revoked, expired or missing."""
    if not SLUG_RE.match(slug or ""):
        return None, "missing"
    with conn.cursor() as cur:
        cur.execute("""UPDATE memos SET views = views + (revoked_at IS NULL AND expires_at > NOW())::int WHERE slug = %s
                       RETURNING title, spec, snapshot, created_at, expires_at, revoked_at, expires_at <= NOW()""", (slug,))
        r = cur.fetchone()
    conn.commit()
    if not r:
        return None, "missing"
    if r[5] or r[6]:
        return None, "revoked" if r[5] else "expired"
    return {"slug": slug, "title": r[0], "spec": r[1], "snapshot": r[2], "created_at": r[3], "expires_at": r[4]}, "open"


# --- page -----------------------------------------------------------------------------------------------------
CSS = """
.memo{max-width:860px;margin:0 auto;padding:28px 24px 64px;color:var(--text);font-size:14px;line-height:1.45}
.memo .mh{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
.memo h1{font:800 30px/1.1 'Bricolage Grotesque',sans-serif;margin:4px 0}
.memo h2{font:800 14px/1.2 'Bricolage Grotesque',sans-serif;margin:0 0 6px}
.memo .stamp{display:inline-block;border:2px solid var(--text);padding:3px 9px;font-weight:700}
.memo .stamp.live{background:var(--lime);color:#14110F;border-color:#14110F}
.memo .acts{display:flex;gap:8px}.memo .acts a,.memo .acts button{font:700 14px/1 'Hanken Grotesk',sans-serif;padding:11px 14px;border:2px solid var(--text);background:var(--surface);color:var(--text);cursor:pointer;text-decoration:none}
.memo .sub{color:var(--muted);margin:4px 0 0}
.memo .note{border-left:4px solid var(--violet);padding:4px 0 4px 12px;margin:12px 0;white-space:pre-wrap}
.memo .figs{display:grid;grid-template-columns:repeat(4,1fr);border:2px solid var(--text);margin:14px 0;background:var(--surface)}
.memo .figs div{padding:8px 12px;border-left:1px solid var(--border,rgba(127,127,127,.35))}.memo .figs div:first-child{border-left:0}
.memo .figs b{display:block;font:800 21px/1.15 'Bricolage Grotesque',sans-serif;font-variant-numeric:tabular-nums}
.memo .figs span{color:var(--muted);font-size:12px}
.memo .two{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:14px 0}.memo .two>div{min-width:0}
.memo section{margin:14px 0}
.memo table{width:100%;min-width:0;border-collapse:collapse;font-size:13px}
.memo th{text-align:left;font-weight:600;color:var(--muted);font-size:12px;border-bottom:1px solid var(--text);padding:3px 6px 3px 0}
.memo td{padding:3px 6px 3px 0;border-bottom:1px solid var(--border,rgba(127,127,127,.3));vertical-align:top;overflow-wrap:anywhere}
.memo .n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.memo ul{margin:0;padding:0;list-style:none}.memo li{padding:2px 0}
.memo a{color:inherit}
.memo svg{display:block;width:100%;height:auto}
.memo .cant{border:2px solid var(--text);padding:10px 12px;background:var(--surface)}
.memo .foot{color:var(--muted);font-size:12px}
@media (max-width:640px){.memo{padding:18px 16px 48px}.memo .n{white-space:normal}.memo table{font-size:12px}.memo .figs{grid-template-columns:1fr 1fr}.memo .figs div:nth-child(3){border-left:0}.memo .figs div:nth-child(n+3){border-top:1px solid var(--border,rgba(127,127,127,.35))}.memo .two{grid-template-columns:1fr}}
@media print{
  @page{size:A4 portrait;margin:11mm}
  header,footer,nav,.site-header,.site-footer,.memo .acts,#cookie-banner,#consentBanner,#guaq-consent,.consent,.skip-link{display:none!important}
  html,body{background:#fff!important;margin:0!important}main{padding:0!important;margin:0!important}
  .memo{--text:#14110F;--muted:#4A453E;--surface:#fff;--border:rgba(20,17,15,.25);max-width:none;padding:0;font-size:10.5px;line-height:1.32;color:#14110F}
  .memo h1{font-size:21px}.memo h2{font-size:11.5px;margin-bottom:3px}.memo .figs{margin:7px 0}.memo .figs div{padding:4px 8px}.memo .figs b{font-size:15px}
  .memo .figs{grid-template-columns:repeat(4,1fr)}.memo .two{grid-template-columns:1fr 1fr;gap:14px;margin:7px 0}
  .memo .figs span,.memo th,.memo .foot{font-size:9px}.memo table{font-size:9.8px}.memo td,.memo th{padding:1.5px 5px 1.5px 0}
  .memo section{margin:7px 0;break-inside:avoid}.memo tr{break-inside:avoid}.memo .cant{padding:5px 8px;border-width:1px}.memo .note{margin:6px 0}
}
"""
FLAG = {"new_board": "a board new to us", "thin_base": "base too small", "unobserved": "not read on both days",
        "short_history": "history too short", "plan_window": "outside the plan's history", "retagged": "tags changed", "rotates": "its feed rotates"}
MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _day(iso, year=False) -> str:
    if not iso:
        return "–"
    d = _dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} {MON[d.month - 1]}" + (f" {d.year}" if year else "")


def _chg(v, flag=None) -> str:
    return f"– <small>{E(FLAG.get(flag, flag or ''))}</small>" if v is None else f"{'▲ ' if v > 0 else '▼ ' if v < 0 else ''}{100 * v:+.1f}%"


def _nice(s) -> str:
    return str(s or "").replace("_", " ").replace("-", " ").strip().capitalize()


def _title(s) -> str:
    s = str(s or "")
    return s.title() if s == s.lower() else s


def _svg(line: list, marks: list) -> str:
    pts = [p for p in line if p["level"] is not None]
    if len(pts) < 2:
        return "<p class='sub'>Not enough read days for a line.</p>"
    W, H, L, B = 800, 150, 34, 18
    n, hi = len(line), max(p["level"] for p in pts) * 1.08 or 1
    x = lambda i: L + i * (W - L - 6) / max(1, n - 1)      # noqa: E731
    y = lambda v: 6 + (1 - v / hi) * (H - B - 6)      # noqa: E731
    path, on = "", False
    for i, p in enumerate(line):          # a day we did not read breaks the line
        if p["level"] is None:
            on = False
            continue
        path += f"{'L' if on else 'M'}{x(i):.1f},{y(p['level']):.1f}"
        on = True
    at = {p["d"]: i for i, p in enumerate(line)}
    dash = "".join(f"<line x1='{x(at[m]):.1f}' x2='{x(at[m]):.1f}' y1='6' y2='{H - B}' stroke='currentColor' stroke-dasharray='3 3' opacity='.55'/>" for m in marks if m in at)
    grid = "".join(f"<line x1='{L}' x2='{W - 6}' y1='{y(v):.1f}' y2='{y(v):.1f}' stroke='currentColor' opacity='.16'/><text x='{L - 5}' y='{y(v) + 3.5:.1f}' font-size='11' text-anchor='end' fill='currentColor'>{round(v)}</text>" for v in (0, hi / 2.16, hi / 1.08))
    return (f"<svg viewBox='0 0 {W} {H}' role='img' aria-label='Open roles by day'>{grid}{dash}<path d='{path}' fill='none' stroke='#2a78d6' stroke-width='2'/>"
            f"<text x='{L}' y='{H - 4}' font-size='11' fill='currentColor'>{_day(line[0]['d'])}</text><text x='{W - 6}' y='{H - 4}' font-size='11' text-anchor='end' fill='currentColor'>{_day(line[-1]['d'])}</text></svg>")


def _event(e: dict, who: bool = False) -> str:
    import intel_alerts
    label = intel_alerts.PORTFOLIO_LABEL.get(e["type"], _nice(e["type"]))
    return (f"<li><b>{_day(e['date'])}</b> {E(e['company']) + ': ' if who else ''}{E(label)}, {E(intel_alerts.describe(e))} "
            f"<span class='sub'>({E(e['confidence'])} confidence)</span></li>")


def _table(heads: list, rows: list, empty: str) -> str:
    if not rows:
        return f"<p class='sub'>{E(empty)}</p>"
    return ("<table><thead><tr>" + "".join(f"<th{' class=n' if h[1] else ''}>{E(h[0])}</th>" for h in heads) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f"<td{' class=n' if h[1] else ''}>{c}</td>" for h, c in zip(heads, r)) + "</tr>" for r in rows) + "</tbody></table>")


def _link(r: dict) -> str:
    t = E(_title(r["title"]))
    return f"<a href='{E(r['url'], quote=True)}' rel='noopener nofollow'>{t}</a>" if re.match(r"https?://", r.get("url") or "", re.I) else t


def _figs(items: list) -> str:
    return "<div class='figs'>" + "".join(f"<div><span>{E(k)}</span><b>{v}</b><span>{E(s)}</span></div>" for k, v, s in items) + "</div>"


def _company(d: dict) -> str:
    c30, c90, dn, st = d["change_30d"], d["change_90d"], d["days_open"], d["stuck"]
    span = lambda c: f"{c['before']} to {c['after']} since {_day(c['since'])}" if c["change"] is not None else FLAG.get(c["flag"], "")      # noqa: E731
    marks = [e["date"] for e in d["events"]] + [m["d"] for m in d["source_marks"]]
    shifts = (d["mix_shift"] or {}).get("shifts") or []
    out = _figs([("Open roles", d["roles"], "live on its own board"), ("30-day change", "–" if c30["change"] is None else _chg(c30["change"]), span(c30)),
                 ("90-day change", "–" if c90["change"] is None else _chg(c90["change"]), span(c90)),
                 ("Median days open", "–" if dn["median"] is None else f"{dn['median']:g}", FLAG["rotates"] if dn["withheld"] == "rotates" else f"{dn['closed']} closed in 90 days")])
    out += ("<section><h2>Open roles by day</h2>" + _svg(d["line"], marks) + ("<p class='foot'>Dashed: the events below" + (", and days our own reading changed" if d["source_marks"] else "") + ". A gap is a day we did not read.</p>" if marks else "") +
            (f"<ul>{''.join(_event(e) for e in d['events'])}</ul>" if d["events"] else "<p class='sub'>No jump, stop, removal or new place in this period.</p>") + "</section>")
    lead = d["leadership"]
    out += ("<div class='two'><div><h2>What it is hiring for</h2>" + _table([("Function", 0), ("Share now", 1), ("Points", 1)], [[E(_nice(r["key"])), f"{r['share_now']:.0f}%", f"{r['shift_pp']:+.1f}"] for r in shifts[:6]], "Not enough read days yet.") +
            "<p class='foot'>Last 7 days against the 28 before.</p></div><div><h2>Lead and executive roles open" + (f" ({lead['total']})" if lead["total"] else "") + "</h2>" +
            _table([("Role", 0), ("First seen", 1)], [[_link(r), _day(r["first_seen"])] for r in lead["rows"]], "None open now.") + "</div></div>")
    stuck = "<p class='sub'>Not shown: its feed drops and re-adds postings between reads.</p>" if st["withheld"] else _table(
        [("Role", 0), ("Place", 0), ("Days", 1)], [[_link(r), E(r["location"] or ""), f"{r['days_open']}{'+' if r.get('at_least') else ''}"] for r in st["rows"]], "Nothing open for more than 60 days.")
    why = lambda p: f"{p['shared_skill_city_pairs']} skill and city matches" if p.get("shared_skill_city_pairs") else "chosen" if p.get("peer_source") == "given" else "same sector"      # noqa: E731
    out += ("<div class='two'><div><h2>Open longest</h2>" + stuck + "</div><div><h2>Peers</h2>" +
            _table([("Company", 0), ("Open roles", 1), ("30-day", 1), ("Why", 0)], [[E(p["company"]), p["roles"], _chg(p["growth_30d"], p["growth_flag"]), E(why(p))] for p in d["peers"]], "No peers chosen.") + "</div></div>")
    new = d["newest"]
    out += "<section><h2>Newest postings" + (f" ({new['total']} first seen in 30 days)" if new["total"] else "") + "</h2>" + _table(
        [("Role", 0), ("Place", 0), ("First seen", 1)], [[_link(r), E(r["location"] or ""), _day(r["first_seen"])] for r in new["rows"]], "None in the last 30 days.") + "</section>"
    return out


def _list(d: dict) -> str:
    c = d["counts"]
    out = _figs([("Open roles", d["roles"], f"in {c['matched']} companies"), ("30-day change", "–" if d["growth_30d"] is None else _chg(d["growth_30d"]), "same boards on both days" if d["growth_30d"] is not None else FLAG.get(d["growth_30d_flag"], "")),
                 ("Up, down, flat", f"{c['up']}, {c['down']}, {c['flat']}", "companies, 30 days"), ("Measured", f"{c['measured']} of {c['matched']}", f"{c['read']} read in the last 7 days")])
    out += "<section><h2>What happened in 30 days</h2>" + (f"<ul>{''.join(_event(e, True) for e in d['events'])}</ul>" if d["events"] else "<p class='sub'>No jump, stop, removal or new place.</p>") + (
        f"<p class='foot'>{d['events_total'] - len(d['events'])} more not shown.</p>" if d["events_total"] > len(d["events"]) else "") + "</section>"
    out += "<section><h2>Companies" + (f" (the {len(d['rows'])} with most open roles, of {c['matched']})" if c["matched"] > len(d["rows"]) else "") + "</h2>" + _table(
        [("Company", 0), ("Open roles", 1), ("New 30d", 1), ("30-day", 1), ("90-day", 1), ("Hires most in", 0)],
        [[E(r["company"]), r["roles"], r["new_30d"], _chg(r["growth_30d"], r["growth_flag"]), _chg(r["growth_90d"], r["growth_90d_flag"]), E(_nice(r["function"]))] for r in d["rows"]], "None matched.") + "</section>"
    return out


def render(memo: dict, live: Optional[dict] = None) -> tuple:
    """(title, description, body). `live` is a fresh gather(); without it the stored snapshot is printed."""
    d, slug = live or memo["snapshot"], memo["slug"]
    # The day the figures are for, not the day the button was pressed.
    made = memo["snapshot"].get("last_read") or memo["created_at"].date().isoformat()
    stamp = (f"<span class='stamp live'>Live, last read {_day(d['last_read'], True)}</span>" if live else f"<span class='stamp'>As of {_day(made, True)}</span>")
    swap = f"<a href='/brief/memo/{slug}'>As of {_day(made)}</a>" if live else f"<a href='/brief/memo/{slug}?view=live'>Live figures</a>"
    facts = ""
    if memo["spec"]["kind"] == "company":
        facts = " · ".join(x for x in ("Listed" + (f" ({d['ticker']})" if d.get("ticker") else "") if d.get("listed") == "listed" else "No listing on record",
                                       _nice(d.get("sector")), _nice(d.get("funding_stage")), f"board read since {_day(d['reading_since'], True)}" if d.get("reading_since") else "") if x)
    body = (f"<div class='memo'><div class='mh'><div><span class='sub'>Hiring memo</span><h1>{E(memo['title'])}</h1><p class='sub'>{E(facts)}</p></div><div>{stamp}</div>"
            f"<div class='acts'><button type='button' onclick='window.print()'>Print or save</button>{swap}</div></div>" +
            (f"<div class='note'>{E(memo['spec']['note'])}</div>" if memo["spec"].get("note") else "") + (_company(d) if memo["spec"]["kind"] == "company" else _list(d)) +
            f"<section class='cant'><h2>What this cannot tell you</h2>{E(CANNOT)}</section>"
            f"<p class='foot'>{'Figures as of ' + _day(made, True) if not live else 'Live figures, last read ' + _day(d['last_read'], True)}. Source: each employer's own careers board, read daily by Employed (jobs.guaqai.me). Changes are same-store: only boards read on both days, blank across a change on our side.</p></div>")
    return f"{memo['title']} · hiring memo", "A dated one-page hiring memo from employers' own boards.", body


def gone(state: str) -> tuple:
    """(status, title, body) for a link that no longer opens. It says nothing about what it held."""
    if state == "missing":
        return 404, "Memo not found", "<div class='memo'><h1>This link is not valid.</h1><p class='sub'>Ask whoever sent it for a new one.</p></div>"
    why = "This link was withdrawn." if state == "revoked" else "This link has expired."
    return 410, "Memo no longer available", f"<div class='memo'><h1>{why}</h1><p class='sub'>Ask whoever sent it for a new one.</p></div>"
