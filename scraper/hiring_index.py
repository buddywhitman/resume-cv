"""The Employed Hiring Index: a public, daily-refreshed market page at /index.

Built from the same company_daily panel and intel.py functions the B2B portal uses, so a
number here is never different from the one a customer sees. Everything is same-store (only
employers read on both dates), says "advertised roles" and never "layoffs" or "predicts",
and carries its method. Commentary is deterministic text over the numbers, no LLM.

The snapshot is built off the request path (get_snapshot, stale-while-refresh) and the page
renders from it, so a crawler never waits on an aggregation.
"""
from __future__ import annotations

import html
import json
import logging
import os
import threading
import time

import intel
import job_hubs

log = logging.getLogger("job_scraper.hiring_index")

REFRESH_HOUR_UTC = int(os.getenv("HIRING_INDEX_REFRESH_HOUR_UTC", "3"))
HISTORY_DAYS = 90
WINDOWS = (7, 30)
_SNAP = {"data": None, "at": 0.0}
_lock = threading.Lock()


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _safe(fn, default):
    try:
        return fn()
    except Exception:
        return default


# --------------------------------------------------------------------------- data
def build_snapshot(conn) -> dict | None:
    """Every number the page and its feeds show, from one consistent read."""
    ser = intel.series(conn, days=HISTORY_DAYS)
    points = ser.get("series") or []
    if len(points) < 2:
        return None
    last = points[-1]

    def change(days):
        base = next((p for p in reversed(points[:-1]) if _gap(p["d"], last["d"]) >= days - 7), None)
        if not base or not base["index"]:
            return None
        return round((last["index"] / base["index"] - 1) * 100, 2)

    snap = {
        "as_of": str(last["d"]), "index": last["index"], "level": last["level"],
        "chg": {str(w): change(w) for w in WINDOWS + (90,)},
        "series": [{"d": str(p["d"]), "index": p["index"], "level": p["level"]} for p in points],
        "method": ser.get("method"),
        "companies_movers": {}, "sectors": {}, "countries": {}, "cities": {}, "skills": {}, "vendors": {},
    }
    for w in WINDOWS:
        m = _safe(lambda: intel.movers(conn, days=w, group="company", min_base=25, limit=10), {})
        snap["companies_movers"][str(w)] = {"surges": m.get("surges", []), "declines": m.get("declines", [])}
        c = _safe(lambda: intel.movers(conn, kind="country", days=w, group="market", min_base=50, limit=10), {})
        snap["countries"][str(w)] = {"surges": c.get("surges", []), "declines": c.get("declines", [])}
        ct = _safe(lambda: intel.movers(conn, kind="city", days=w, group="market", min_base=40, limit=10), {})
        snap["cities"][str(w)] = {"surges": ct.get("surges", []), "declines": ct.get("declines", []),
                                  "appeared": ct.get("appeared", [])[:8]}
        sk = _safe(lambda: intel.skill_trends(conn, days=w, limit=40, min_mentions=150), {})
        snap["skills"][str(w)] = {
            "emerging": sorted(sk.get("emerging", []), key=lambda r: -r["share_change_pts"])[:12],
            "declining": sorted(sk.get("declining", []), key=lambda r: r["share_change_pts"])[:12],
            "new": sk.get("new", [])[:12]}
        snap["skills"][str(w)]["warning"] = sk.get("warning")
    snap["sectors"] = (_safe(lambda: intel.sectors(conn, days=30), {}) or {}).get("rows", [])[:40]
    try:
        from vendors import CATEGORY_MEMBERS
        for cat in list(CATEGORY_MEMBERS)[:12]:
            v = _safe(lambda: intel.skill_trends(conn, days=30, category=cat, min_mentions=20), {})
            if v.get("vendors"):
                snap["vendors"][cat] = v["vendors"][:6]
    except Exception:
        pass
    snap["built_at"] = int(time.time())
    return snap


def _gap(d0, d1) -> int:
    from datetime import date
    a = d0 if isinstance(d0, date) else date.fromisoformat(str(d0))
    b = d1 if isinstance(d1, date) else date.fromisoformat(str(d1))
    return (b - a).days


MIN_MONTH_DAYS = 20


def month_issue(series: list, month: str) -> dict | None:
    """The frozen issue for a completed month ('2026-11') from the index series alone: opening
    and closing value, change, high and low, and the days we have. None under MIN_MONTH_DAYS."""
    days = [p for p in series if str(p["d"]).startswith(month)]
    if len(days) < MIN_MONTH_DAYS:
        return None
    prior = [p for p in series if str(p["d"]) < month + "-01"]
    base = (prior[-1] if prior else days[0])["index"]
    close = days[-1]["index"]
    hi = max(days, key=lambda p: p["index"])
    lo = min(days, key=lambda p: p["index"])
    chg = round((close / base - 1) * 100, 2) if base else None
    word = "rose" if chg is not None and chg > 0.2 else "fell" if chg is not None and chg < -0.2 else "was flat"
    return {"month": month, "days": len(days), "open": base, "close": close, "change_pct": chg,
            "high": {"d": str(hi["d"]), "index": hi["index"]}, "low": {"d": str(lo["d"]), "index": lo["index"]},
            "commentary": (f"Advertised roles on the same employers {word} in {month} ({_signed(chg)}): the "
                           f"index went from {base:.1f} to {close:.1f}, between a low of {lo['index']:.1f} on "
                           f"{lo['d']} and a high of {hi['index']:.1f} on {hi['d']}. {len(days)} days of data."),
            "series": [{"d": str(p["d"]), "index": p["index"]} for p in days]}


def publish(conn, snap: dict) -> None:
    """Write today's headline and every completed month's issue, once each (never rewritten),
    then load the published record back into the snapshot."""
    import datetime as _dt
    this_month = snap["as_of"][:7]
    months = sorted({str(p["d"])[:7] for p in snap["series"]} - {this_month})
    with conn.cursor() as cur:
        cur.execute("INSERT INTO hiring_index_published (kind, key, payload) VALUES ('daily', %s, %s) "
                    "ON CONFLICT DO NOTHING;",
                    (snap["as_of"], json.dumps({"as_of": snap["as_of"], "index": snap["index"],
                                                "change_pct": snap["chg"], "commentary": commentary(snap)})))
        for m in months:
            issue = month_issue(snap["series"], m)
            if issue:
                cur.execute("INSERT INTO hiring_index_published (kind, key, payload) VALUES ('month', %s, %s) "
                            "ON CONFLICT DO NOTHING;", (m, json.dumps(issue)))
        cur.execute("SELECT kind, key, payload FROM hiring_index_published ORDER BY key DESC;")
        rows = cur.fetchall()
    conn.commit()
    snap["issues"] = {r[1]: (r[2] if isinstance(r[2], dict) else json.loads(r[2])) for r in rows if r[0] == "month"}
    snap["daily"] = [(r[1], (r[2] if isinstance(r[2], dict) else json.loads(r[2]))) for r in rows if r[0] == "daily"][:60]


def _jsonable(o):
    import decimal
    import datetime as _dt
    if isinstance(o, decimal.Decimal):
        return float(o)
    if isinstance(o, (_dt.date, _dt.datetime)):
        return o.isoformat()
    return str(o)


def _refresh_moment(now: float | None = None) -> float:
    """The most recent REFRESH_HOUR_UTC o'clock, as epoch seconds: the page changes once a day,
    at this hour, when traffic is lowest."""
    import datetime as _dt
    n = _dt.datetime.fromtimestamp(now or time.time(), tz=_dt.timezone.utc)
    m = n.replace(hour=REFRESH_HOUR_UTC, minute=0, second=0, microsecond=0)
    if m > n:
        m -= _dt.timedelta(days=1)
    return m.timestamp()


def _due(snap: dict, now: float | None = None) -> bool:
    return snap.get("built_at", 0) < _refresh_moment(now)


def _persist(conn, snap: dict) -> None:
    """The latest snapshot, kept in the database so a restart serves it at once instead of
    rebuilding. The one row that is overwritten; daily and month rows never are."""
    with conn.cursor() as cur:
        cur.execute("INSERT INTO hiring_index_published (kind, key, payload) VALUES ('snapshot', 'latest', %s) "
                    "ON CONFLICT (kind, key) DO UPDATE SET payload = EXCLUDED.payload, published_at = NOW();",
                    (json.dumps(snap, default=_jsonable),))
    conn.commit()


def _load(conn) -> dict | None:
    with conn.cursor() as cur:
        cur.execute("SELECT payload FROM hiring_index_published WHERE kind = 'snapshot' AND key = 'latest';")
        row = cur.fetchone()
    if not row:
        return None
    return row[0] if isinstance(row[0], dict) else json.loads(row[0])


_FAILED_AT = {"t": 0.0}
RETRY_AFTER_S = 300      # a failed build is not retried by every request, only every few minutes


def _load_or_build(pool, force: bool = False) -> None:
    """Fill the in-memory snapshot: from the database if it has one (serving it even when it is
    due), then rebuild if due. The caller holds _lock; it is released here."""
    t0 = time.time()
    try:
        conn = pool.getconn()
        try:
            if not force:
                saved = _load(conn)
                if saved:
                    _SNAP["data"], _SNAP["at"] = saved, time.time()
                    log.info("hiring index: loaded the saved snapshot built %s", saved.get("as_of"))
                    if not _due(saved):
                        return
            snap = build_snapshot(conn)
            conn.rollback()
            if not snap:
                log.warning("hiring index: no snapshot (the panel has fewer than 2 days)")
                _FAILED_AT["t"] = time.time()
            else:
                try:
                    publish(conn, snap)
                    _persist(conn, snap)
                except Exception as e:      # noqa: BLE001
                    conn.rollback()
                    log.warning("hiring index: could not save the snapshot: %s", e)
                _SNAP["data"], _SNAP["at"] = snap, time.time()
                log.info("hiring index: built %s in %.1fs", snap.get("as_of"), time.time() - t0)
        finally:
            pool.putconn(conn)
    except Exception as e:      # noqa: BLE001
        _FAILED_AT["t"] = time.time()
        log.warning("hiring index: build failed after %.1fs: %s", time.time() - t0, e)
    finally:
        _lock.release()


def get_snapshot(pool, wait: bool = True) -> dict | None:
    """The in-memory snapshot. Never refreshes it (refresh_if_due does, once a day, from the cache
    warmer). Cold: wait=False (request handlers) starts a background load and returns None, so
    a request right after a restart gets a 503 with Retry-After instead of hanging."""
    data = _SNAP["data"]
    if data is not None:
        return data
    if not wait:
        if time.time() - _FAILED_AT["t"] < RETRY_AFTER_S:
            return None
        if _lock.acquire(blocking=False):
            threading.Thread(target=_load_or_build, args=(pool,), daemon=True).start()
        return None
    if _lock.acquire(blocking=True):
        if _SNAP["data"] is None:
            _load_or_build(pool)
        else:
            _lock.release()
    return _SNAP["data"]


def refresh_if_due(pool) -> None:
    """Rebuild once a day after REFRESH_HOUR_UTC. Called from the cache warmer, never a request."""
    data = _SNAP["data"]
    if data is not None and not _due(data):
        return
    if _lock.acquire(blocking=False):
        _load_or_build(pool, force=data is not None)


# --------------------------------------------------------------------------- commentary
def _signed(p) -> str:
    return "n/a" if p is None else f"{p:+.1f}%"


def place(key) -> str:
    """'us' -> 'United States'; anything that is not a known scope is shown as is."""
    hit = job_hubs.PLACES.get(str(key or "").strip().lower())
    return hit[1] if hit else str(key or "")


def _name(r) -> str:
    return str(r.get("key") or r.get("group") or "").strip()


def commentary(s: dict) -> list[str]:
    """Plain sentences over the numbers. Advertised roles, never layoffs; no forecasts."""
    out = []
    c7, c30 = s["chg"].get("7"), s["chg"].get("30")
    if c7 is not None:
        tone = "rose" if c7 > 0.2 else "fell" if c7 < -0.2 else "was flat"
        out.append(f"Advertised roles on the same employers {tone} over the last 7 days "
                   f"({_signed(c7)}) and moved {_signed(c30)} over 30 days. The index reads "
                   f"{s['index']:.1f} against a base of 100.")
    cm = s["companies_movers"].get("7", {})
    if cm.get("surges"):
        t = cm["surges"][0]
        out.append(f"{t['group']} added the most advertised roles by weight: {t['before']:,} to "
                   f"{t['after']:,} ({_signed(t.get('pct'))}).")
    if cm.get("declines"):
        t = cm["declines"][0]
        out.append(f"{t['group']} advertised the fewest: {t['before']:,} to {t['after']:,} "
                   f"({_signed(t.get('pct'))}). A lower count of advertised roles is not a layoff.")
    sk = s["skills"].get("30", {})
    if sk.get("emerging"):
        names = ", ".join(r["skill"] for r in sk["emerging"][:3])
        out.append(f"Skills gaining share of job-post mentions over 30 days: {names}.")
    if sk.get("declining"):
        names = ", ".join(r["skill"] for r in sk["declining"][:3])
        out.append(f"Skills losing share: {names}.")
    co = s["countries"].get("30", {})
    if co.get("surges"):
        out.append(f"{place(co['surges'][0]['key'])} saw the largest rise in advertised roles by country "
                   f"over 30 days ({_signed(co['surges'][0].get('pct'))}).")
    return out


# --------------------------------------------------------------------------- rendering
def _spark(points, w=640, h=140) -> str:
    vals = [p["index"] for p in points]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    xs = [i * (w - 8) / max(len(vals) - 1, 1) + 4 for i in range(len(vals))]
    ys = [h - 14 - (v - lo) / span * (h - 28) for v in vals]
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    return (f'<svg class="ix-chart" viewBox="0 0 {w} {h}" role="img" aria-label="Hiring index, last '
            f'{len(vals)} days: {vals[0]:.1f} to {vals[-1]:.1f}"><polyline points="{pts}" fill="none" '
            f'stroke="currentColor" stroke-width="2.5"/>'
            f'<text x="4" y="12" font-size="11" fill="currentColor">{hi:.1f}</text>'
            f'<text x="4" y="{h-2}" font-size="11" fill="currentColor">{lo:.1f}</text></svg>')


def _mover_table(rows, label="Employer", key="group", names=False) -> str:
    if not rows:
        return '<p class="hub-meta">No qualifying moves in this window.</p>'
    body = "".join(
        f'<tr><td>{_e(place(r.get(key) or r.get("key")) if names else (r.get(key) or r.get("key")))}</td><td class="n">{r["before"]:,}</td>'
        f'<td class="n">{r["after"]:,}</td><td class="n">{_signed(r.get("pct"))}</td></tr>' for r in rows)
    return (f'<table class="ix-t"><thead><tr><th>{label}</th><th class="n">Then</th><th class="n">Now</th>'
            f'<th class="n">Change</th></tr></thead><tbody>{body}</tbody></table>')


def _skill_table(rows) -> str:
    if not rows:
        return '<p class="hub-meta">Nothing clears the minimum volume today.</p>'
    body = "".join(
        f'<tr><td>{_e(r["skill"])}</td><td class="n">{r["share_now_pct"]:.2f}%</td>'
        f'<td class="n">{r["share_change_pts"]:+.2f} pts</td></tr>' for r in rows)
    return ('<table class="ix-t"><thead><tr><th>Skill</th><th class="n">Share of mentions</th>'
            f'<th class="n">Change</th></tr></thead><tbody>{body}</tbody></table>')


IX_CSS = """
.ix-chart{width:100%;height:auto;color:var(--accent,#0B5FFF)}
.ix-t{width:100%;border-collapse:collapse;font-size:14px;margin:8px 0 18px}
.ix-t th,.ix-t td{padding:6px 8px;border-bottom:1px solid rgba(127,127,127,.3);text-align:left}
.ix-t .n{text-align:right;font-variant-numeric:tabular-nums}
.ix-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:18px}
.ix-tldr{border-left:4px solid currentColor;padding:6px 14px;margin:14px 0}
"""


def render(s: dict, base_url: str) -> dict:
    url = f"{base_url}/index"
    c7, c30 = s["chg"].get("7"), s["chg"].get("30")
    lines = commentary(s)
    title = job_hubs.fit_title("Hiring Index: advertised roles, daily")
    desc = job_hubs.fit_description(
        f"The Employed Hiring Index reads {s['index']:.1f} ({_signed(c30)} in 30 days), "
        "built from live employer job boards.",
        "Biggest movers, skills and countries, updated daily.")
    tldr = lines[0] if lines else "Same-store index of advertised roles on employer career boards."
    cm7, cm30 = s["companies_movers"]["7"], s["companies_movers"]["30"]
    sk = s["skills"]["30"]
    body = f"""
<nav class="hub-crumbs"><a href="/">Employed</a> / Hiring Index</nav>
<h1>Hiring Index: what employers are advertising, daily</h1>
<p class="ix-tldr"><b>As of {_e(s['as_of'])}:</b> {_e(tldr)}</p>
<div class="hub-stats">
<div class="hub-stat"><b>{s['index']:.1f}</b><span>Index (base 100)</span></div>
<div class="hub-stat"><b>{_signed(c7)}</b><span>7 days</span></div>
<div class="hub-stat"><b>{_signed(c30)}</b><span>30 days</span></div>
<div class="hub-stat"><b>{_signed(s['chg'].get('90'))}</b><span>90 days</span></div>
</div>
{_spark(s['series'])}
<h2>What changed</h2>
{''.join(f'<p class="hub-lede">{_e(x)}</p>' for x in lines)}
<div class="ix-grid">
<section><h2>Employers adding roles, 7 days</h2>{_mover_table(cm7['surges'])}</section>
<section><h2>Employers advertising fewer, 7 days</h2>{_mover_table(cm7['declines'])}</section>
<section><h2>Employers adding roles, 30 days</h2>{_mover_table(cm30['surges'])}</section>
<section><h2>Employers advertising fewer, 30 days</h2>{_mover_table(cm30['declines'])}</section>
<section><h2>Countries rising, 30 days</h2>{_mover_table(s['countries']['30']['surges'], 'Country', 'key', True)}</section>
<section><h2>Countries falling, 30 days</h2>{_mover_table(s['countries']['30']['declines'], 'Country', 'key', True)}</section>
<section><h2>Skills gaining share, 30 days</h2>{_skill_table(sk['emerging'])}</section>
<section><h2>Skills losing share, 30 days</h2>{_skill_table(sk['declining'])}</section>
</div>
<h2>Method</h2>
<p class="hub-lede">{_e(s.get('method') or '')} Counts are advertised roles on employers' own applicant-tracking
systems, not headcount; a drop is fewer postings, never a layoff. Skill shares are of all skill mentions on employers
read on both dates. The panel started on 2026-09-06; see <a href="/intel">hiring intelligence</a> for the API and datasets.</p>
<p class="hub-meta">Data: <a href="/index.json">/index.json</a> · <a href="/index.md">/index.md</a> · <a href="/index/feed.xml">RSS</a> · <a href="/index/archive">Archive of monthly issues</a> · <a href="/index/skills">Skills</a> · <a href="/index/sectors">Sectors</a> · <a href="/index/vendors">Vendors</a>.</p>
"""
    faq = [("What is the Employed Hiring Index?",
            "A same-store index (base 100) of advertised roles on employers' career boards, refreshed daily."),
           ("Does a falling index mean layoffs?",
            "No. It counts advertised roles. A lower count means fewer postings, which is not a headcount measure.")]
    jsonld = [
        {"@context": "https://schema.org", "@type": "Dataset", "name": "Employed Hiring Index",
         "description": desc, "url": url, "dateModified": s["as_of"],
         "creator": {"@type": "Organization", "name": "Employed by Guaq AI"},
         "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json",
                           "contentUrl": f"{base_url}/index.json"}]},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
            {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": url}]},
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
    ]
    return {"title": title, "description": desc, "canonical": url, "jsonld": jsonld,
            "body": f"<style>{IX_CSS}</style>" + body}


def to_json(s: dict) -> str:
    return json.dumps({"as_of": s["as_of"], "index": s["index"], "change_pct": s["chg"],
                       "series": s["series"], "commentary": commentary(s),
                       "movers": s["companies_movers"], "countries": s["countries"],
                       "skills": s["skills"], "method": s.get("method")}, default=str)


def to_markdown(s: dict) -> str:
    out = [f"# Employed Hiring Index ({s['as_of']})", "",
           f"Index {s['index']:.1f} (base 100). 7d {_signed(s['chg'].get('7'))}, "
           f"30d {_signed(s['chg'].get('30'))}, 90d {_signed(s['chg'].get('90'))}.", ""]
    out += [f"- {x}" for x in commentary(s)]
    out += ["", "Advertised roles on employer career boards; a drop is not a layoff.", s.get("method") or ""]
    return "\n".join(out) + "\n"


def llms_lines(base_url: str) -> str:
    return (f"- [Employed Hiring Index]({base_url}/index.md): daily same-store index of advertised roles "
            f"on employer career boards, with movers, countries and skills ({base_url}/index.json)\n")


def to_rss(s: dict, base_url: str) -> str:
    """One item per build day is enough for a reader; the body is today's commentary."""
    from email.utils import format_datetime
    import datetime as _dt
    d = _dt.datetime.fromisoformat(s["as_of"]).replace(tzinfo=_dt.timezone.utc)
    items = (f"<item><title>Hiring Index {_e(s['as_of'])}: {s['index']:.1f}</title>"
             f"<link>{base_url}/index</link><guid isPermaLink=\"false\">hiring-index-{_e(s['as_of'])}</guid>"
             f"<pubDate>{format_datetime(d)}</pubDate>"
             f"<description>{_e(' '.join(commentary(s)))}</description></item>")
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
            f"<title>Employed Hiring Index</title><link>{base_url}/index</link>"
            "<description>Daily same-store index of advertised roles.</description>" + items +
            "</channel></rss>")


def teaser(s: dict) -> str:
    """A compact live block for /intel: the index, its changes and a sparkline, linking to /index."""
    c7, c30 = s["chg"].get("7"), s["chg"].get("30")
    return (f'<section class="hx-teaser"><h2>The Employed Hiring Index, today</h2>'
            f'<p><b>{s["index"]:.1f}</b> (base 100) &middot; 7 days {_signed(c7)} &middot; 30 days {_signed(c30)} '
            f'&middot; as of {_e(s["as_of"])}</p>{_spark(s["series"][-60:], 640, 90)}'
            f'<p><a href="/index">Movers, countries, skills and commentary &rarr;</a></p></section>')


# --------------------------------------------------------------------------- archive pages
SECTIONS = ("skills", "sectors", "vendors")


def issue_urls(s: dict) -> list:
    return ["/index/archive"] + [f"/index/{x}" for x in SECTIONS] + [f"/index/{m}" for m in sorted((s.get("issues") or {}), reverse=True)]


def render_archive(s: dict, base_url: str) -> dict:
    issues = s.get("issues") or {}
    rows = "".join(
        f'<tr><td><a href="/index/{_e(m)}">{_e(m)}</a></td><td class="n">{i["open"]:.1f}</td>'
        f'<td class="n">{i["close"]:.1f}</td><td class="n">{_signed(i.get("change_pct"))}</td></tr>'
        for m, i in sorted(issues.items(), reverse=True))
    daily = "".join(
        f'<tr><td>{_e(d)}</td><td class="n">{p["index"]:.1f}</td></tr>' for d, p in (s.get("daily") or []))
    body = (f"<style>{IX_CSS}</style>"
            '<nav class="hub-crumbs"><a href="/">Employed</a> / <a href="/index">Hiring Index</a> / Archive</nav>'
            "<h1>Hiring Index archive: every published issue</h1>"
            '<p class="hub-lede">Each month is published once, after it ends, and never rewritten. '
            "Each day's headline is the value we published that day.</p>"
            "<h2>Monthly issues</h2>"
            + (f'<table class="ix-t"><thead><tr><th>Month</th><th class="n">Open</th><th class="n">Close</th>'
               f'<th class="n">Change</th></tr></thead><tbody>{rows}</tbody></table>' if rows else
               '<p class="hub-meta">The first monthly issue is published when a full month of data exists.</p>')
            + "<h2>Daily headlines</h2>"
            + (f'<table class="ix-t"><thead><tr><th>Date</th><th class="n">Index</th></tr></thead>'
               f"<tbody>{daily}</tbody></table>" if daily else ""))
    url = f"{base_url}/index/archive"
    return {"title": job_hubs.fit_title("Hiring Index archive: monthly issues"),
            "description": job_hubs.fit_description(
                "Every published issue of the Employed Hiring Index, one per month, never rewritten.",
                "Daily headline values included."),
            "canonical": url, "body": body,
            "jsonld": [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
                {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": base_url + "/index"},
                {"@type": "ListItem", "position": 3, "name": "Archive", "item": url}]}]}


def render_issue(s: dict, month: str, base_url: str) -> dict | None:
    i = (s.get("issues") or {}).get(month)
    if not i:
        return None
    url = f"{base_url}/index/{month}"
    body = (f"<style>{IX_CSS}</style>"
            f'<nav class="hub-crumbs"><a href="/">Employed</a> / <a href="/index">Hiring Index</a> / '
            f'<a href="/index/archive">Archive</a> / {_e(month)}</nav>'
            f"<h1>Hiring Index, {_e(month)}: advertised roles {_signed(i.get('change_pct'))}</h1>"
            f'<p class="ix-tldr">{_e(i["commentary"])}</p>'
            f'<div class="hub-stats"><div class="hub-stat"><b>{i["open"]:.1f}</b><span>Open</span></div>'
            f'<div class="hub-stat"><b>{i["close"]:.1f}</b><span>Close</span></div>'
            f'<div class="hub-stat"><b>{i["high"]["index"]:.1f}</b><span>High, {_e(i["high"]["d"])}</span></div>'
            f'<div class="hub-stat"><b>{i["low"]["index"]:.1f}</b><span>Low, {_e(i["low"]["d"])}</span></div></div>'
            f"{_spark(i['series'])}"
            '<p class="hub-lede">This issue was published once after the month ended and is not revised. '
            'It counts advertised roles on the same employers, not headcount; a fall is not a layoff. '
            'See <a href="/blogs/how-the-employed-hiring-index-works">how the index works</a>.</p>')
    return {"title": job_hubs.fit_title(f"Hiring Index {month}: monthly issue"),
            "description": job_hubs.fit_description(
                f"Employed Hiring Index for {month}: {_signed(i.get('change_pct'))}, from {i['open']:.1f} to "
                f"{i['close']:.1f}.", "Same-store advertised roles on employer career boards."),
            "canonical": url, "body": body,
            "jsonld": [{"@context": "https://schema.org", "@type": "Article",
                        "headline": f"Employed Hiring Index, {month}", "url": url,
                        "datePublished": i["series"][-1]["d"],
                        "author": {"@type": "Organization", "name": "Employed by Guaq AI"}},
                       {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                           {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
                           {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": base_url + "/index"},
                           {"@type": "ListItem", "position": 3, "name": month, "item": url}]}]}


# --------------------------------------------------------------------------- section pages
def _sector_table(rows) -> str:
    if not rows:
        return '<p class="hub-meta">No sector data today.</p>'
    body = "".join(
        f'<tr><td>{_e(r.get("name") or "")}</td><td class="n">{int(r.get("open_roles") or 0):,}</td>'
        f'<td class="n">{_signed(r.get("chg_7_pct"))}</td><td class="n">{_signed(r.get("chg_30_pct"))}</td></tr>'
        for r in rows)
    return ('<table class="ix-t"><thead><tr><th>Sector</th><th class="n">Open roles</th>'
            '<th class="n">7 days</th><th class="n">30 days</th></tr></thead>'
            f"<tbody>{body}</tbody></table>")


def _vendor_table(rows) -> str:
    body = "".join(
        f'<tr><td>{_e(r["skill"])}</td><td class="n">{r["share_now_pct"]:.1f}%</td>'
        f'<td class="n">{r["share_change_pts"]:+.2f} pts</td></tr>' for r in rows)
    return ('<table class="ix-t"><thead><tr><th>Product</th><th class="n">Share of category</th>'
            f'<th class="n">Change, 30 days</th></tr></thead><tbody>{body}</tbody></table>')


def render_section(s: dict, kind: str, base_url: str) -> dict | None:
    if kind not in SECTIONS:
        return None
    url = f"{base_url}/index/{kind}"
    if kind == "skills":
        h1 = "Skills employers are asking for more and less"
        k7, k30 = s["skills"]["7"], s["skills"]["30"]
        main = (f'<div class="ix-grid"><section><h2>Gaining share, 30 days</h2>{_skill_table(k30["emerging"])}</section>'
                f'<section><h2>Losing share, 30 days</h2>{_skill_table(k30["declining"])}</section>'
                f'<section><h2>Gaining share, 7 days</h2>{_skill_table(k7["emerging"])}</section>'
                f'<section><h2>Losing share, 7 days</h2>{_skill_table(k7["declining"])}</section></div>'
                f'<h2>Newly appearing in postings, 30 days</h2>{_skill_table(k30.get("new") or [])}')
        lede = ("Share of all skill mentions in advertised roles, on the employers we read on both dates. "
                "A rising share means employers are naming the skill more often relative to everything else.")
        desc = job_hubs.fit_description("Which skills employers are asking for more and less, by share of mentions.",
                                        "Daily from live job boards.")
    elif kind == "sectors":
        h1 = "Hiring by sector: where advertised roles are rising and falling"
        main = (_sector_table(s.get("sectors") or [])
                + '<p class="hub-meta">Same-store change in advertised roles. A sector whose employers are '
                  "classified by a name or role-mix rule rather than a published index is marked inferred in the API.</p>")
        lede = "Open roles and same-store change over 7 and 30 days for each sector."
        desc = job_hubs.fit_description("Advertised roles by sector with 7 and 30 day same-store change.",
                                        "Updated daily from employer career boards.")
    else:
        h1 = "Vendor and product share of hiring demand"
        cats = s.get("vendors") or {}
        main = "".join(f"<section><h2>{_e(c.replace('_', ' ').title())}</h2>{_vendor_table(v)}</section>"
                       for c, v in cats.items()) or '<p class="hub-meta">No vendor categories clear the minimum volume today.</p>'
        lede = ("How often job postings name each product within its category, and how that share moved over 30 days. "
                "This is share of hiring demand, not of revenue.")
        desc = job_hubs.fit_description("Which products employers name in job postings, by share within category.",
                                        "30 day change, updated daily.")
    nav = " · ".join(f'<a href="/index/{x}">{x.title()}</a>' for x in SECTIONS)
    body = (f"<style>{IX_CSS}</style>"
            '<nav class="hub-crumbs"><a href="/">Employed</a> / <a href="/index">Hiring Index</a> / '
            f"{_e(kind.title())}</nav><h1>{_e(h1)}</h1>"
            f'<p class="hub-lede">As of {_e(s["as_of"])}. {_e(lede)}</p>{main}'
            f'<p class="hub-meta">More: {nav} · <a href="/index">Index</a> · <a href="/index.json">JSON</a></p>')
    return {"title": job_hubs.fit_title(f"Hiring Index: {kind} trends"), "description": desc,
            "canonical": url, "body": body,
            "jsonld": [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Employed", "item": base_url + "/"},
                {"@type": "ListItem", "position": 2, "name": "Hiring Index", "item": base_url + "/index"},
                {"@type": "ListItem", "position": 3, "name": kind.title(), "item": url}]}]}
