"""Who just started hiring for a tool: employers whose live roles name a product today and named it
in none of their roles over the window before (the GTM trigger list, docs/b2b-personas.md).

Same-store, like every other read of company_daily: an employer counts only when it was observed
both today and at the start of the window, and a board we only just added cannot read as a new
adopter (intel._new_board_companies). A tool the tagger learned inside the window has no "before",
so it returns a note instead of a list. Nothing here is estimated: a row is an employer whose own
postings name the tool.

Public pages, /intel/adopters/<tool>, name the first PUBLIC_ROWS employers and gate the rest; the
admin CSV (/api/admin/adopters.csv) has the full list for outbound.
"""
from __future__ import annotations

import csv
import datetime
import html
import io
import json
import logging
import threading
import time

import demo_videos
import vendors

DAYS = 14            # "just started": the tool appears within this many days
LOOKBACK = 60        # and in none of the employer's roles for this many days before that
PUBLIC_ROWS = 5
TTL_S = 3600           # in-process copy of the stored result
RETRY_S = 600          # minimum gap between background refreshes

TOOLS = list(vendors.VENDOR_DEFS)
_CACHE: dict = {}
_LOCK = threading.Lock()
_TRIED = 0.0
log = logging.getLogger(__name__)


def slug(tool: str) -> str:
    return tool.lower().replace("c++", "cpp").replace("c#", "csharp").replace(" ", "-")


SLUG_TO_TOOL = {slug(t): t for t in TOOLS}


def label(tool: str) -> str:
    return vendors.skill_label(tool)


def _days(cur):
    cur.execute("SELECT MAX(snapshot_date) FROM company_daily WHERE observed")
    d1 = cur.fetchone()[0]
    if not d1:
        return None, None
    cur.execute("SELECT MAX(snapshot_date) FROM company_daily WHERE observed AND snapshot_date <= %s",
                (d1 - datetime.timedelta(days=DAYS),))
    return d1, cur.fetchone()[0]


def compute_all(conn) -> dict:
    """{tool: {"tool", "as_of", "since", "rows", "total", "note", "country"}} for every tool in one
    pass over the panel: one short indexed query per snapshot day, so no statement runs long
    on the box that also serves users. rows: {company, mentions, open_roles, first_seen, countries}."""
    import intel
    with conn.cursor() as cur:
        cur.execute("SET statement_timeout = '30s'")
        d1, d0 = _days(cur)
        out = {t: {"tool": t, "as_of": d1.isoformat() if d1 else None, "since": d0.isoformat() if d0 else None,
                   "rows": [], "total": 0, "note": None if d0 else "Not enough history yet.", "country": None}
               for t in TOOLS}
        if not d0:
            return out
        cur.execute("""SELECT company, by_skill, open_roles, by_country FROM company_daily
                       WHERE snapshot_date = %s AND observed AND by_skill IS NOT NULL""", (d1,))
        now = cur.fetchall()
        cur.execute("SELECT company FROM company_daily WHERE snapshot_date = %s AND observed", (d0,))
        seen = {r[0] for r in cur.fetchall()}
        before: dict = {}     # company -> tools it named in the window up to d0
        first: dict = {}      # (company, tool) -> first day after d0 that names it
        known: set = set()    # tools the tagger produced anywhere before d0
        lo = d0 - datetime.timedelta(days=LOOKBACK)
        for day in (lo + datetime.timedelta(days=i) for i in range((d1 - lo).days + 1)):
            cur.execute("""SELECT company, ARRAY(SELECT jsonb_object_keys(by_skill)) FROM company_daily
                           WHERE snapshot_date = %s AND by_skill IS NOT NULL""", (day,))
            for company, tools in cur.fetchall():
                if day <= d0:
                    known.update(tools)
                    before.setdefault(company, set()).update(tools)
                else:
                    for t in tools:
                        first.setdefault((company, t), day.isoformat())
    excl = set(intel._new_board_companies(conn, d0, d1))
    for t in TOOLS:
        if t not in known:
            out[t]["note"] = (f"{label(t)} was not tagged anywhere before {d0.isoformat()}, so a new mention "
                              "cannot be told apart from a new word in the tagger.")
    for company, skills, open_roles, by_country in now:
        if company not in seen or company in excl:
            continue
        had = before.get(company, ())
        for t, k in skills.items():
            if t in out and t in known and t not in had and int(k) > 0:
                out[t]["rows"].append({
                    "company": company, "mentions": int(k), "open_roles": open_roles,
                    "first_seen": first.get((company, t)),
                    "countries": [c for c, n in (by_country or {}).items() if int(n) > 0]})
    for res in out.values():
        res["rows"].sort(key=lambda r: (-r["mentions"], -r["open_roles"], r["company"]))
        res["total"] = len(res["rows"])
    return out


def known_before(conn, tools: list, d0) -> set:
    """Which of `tools` the tagger already produced in the LOOKBACK days up to `d0`, sampled weekly.
    One it learned later has no "before", so its first mention proves nothing."""
    days = [d0 - datetime.timedelta(days=i) for i in range(0, LOOKBACK + 1, 7)]
    out: set = set()
    with conn.cursor() as cur:
        for t in tools:
            cur.execute("SELECT EXISTS (SELECT 1 FROM company_daily WHERE snapshot_date = ANY(%s) AND by_skill ? %s)", (days, t))
            if cur.fetchone()[0]:
                out.add(t)
    return out


def named_before(conn, companies: list, tools: list, d0) -> set:
    """Of `companies`, those with a role naming any of `tools` on any day of the LOOKBACK days up to
    `d0`, whether or not that role is still open. The rule compute_all applies to every tool."""
    if not companies or not tools:
        return set()
    with conn.cursor() as cur:
        cur.execute("""SELECT DISTINCT company FROM company_daily WHERE company = ANY(%s)
                       AND snapshot_date BETWEEN %s AND %s AND by_skill ?| %s""",
                    (companies, d0 - datetime.timedelta(days=LOOKBACK), d0, tools))
        return {r[0] for r in cur.fetchall()}


class Unavailable(Exception):
    """No result for this tool yet: the route answers 503 with Retry-After, never 404."""


def refresh(conn) -> None:
    """Recompute every tool and store it, unless the panel has no newer day than what is stored."""
    with conn.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS adopters_cache "
                    "(tool TEXT PRIMARY KEY, as_of DATE, payload JSONB NOT NULL)")
        d1, _ = _days(cur)
        cur.execute("SELECT COUNT(*), MIN(as_of) FROM adopters_cache")
        n, stored = cur.fetchone()
    conn.commit()
    if n >= len(TOOLS) and stored == d1:
        return
    res = compute_all(conn)
    with conn.cursor() as cur:
        for t, r in res.items():
            cur.execute("""INSERT INTO adopters_cache (tool, as_of, payload) VALUES (%s, %s, %s)
                           ON CONFLICT (tool) DO UPDATE SET as_of = EXCLUDED.as_of, payload = EXCLUDED.payload""",
                        (t, r["as_of"], json.dumps(r)))
        cur.execute("RESET statement_timeout")
    conn.commit()


def refresh_async(pool) -> None:
    """refresh() in a background thread: one at a time, and at most once per RETRY_S."""
    global _TRIED
    with _LOCK:
        if time.time() - _TRIED < RETRY_S:
            return
        _TRIED = time.time()

    def run():
        try:
            conn = pool.getconn()
            try:
                refresh(conn)
            except Exception:
                conn.rollback()
                raise
            finally:
                pool.putconn(conn)
        except Exception as e:
            log.warning("adopters refresh failed: %s", e)

    threading.Thread(target=run, name="adopters-refresh", daemon=True).start()


def cached(pool, tool: str, country: str | None = None) -> dict:
    """The stored result for a tool; a failed or slow read serves the last good one. Never runs the
    panel scan in the request: a stale or missing result starts refresh_async()."""
    hit = _CACHE.get(tool)
    if not hit or time.time() - hit[0] >= TTL_S:
        refresh_async(pool)
        try:
            conn = pool.getconn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL statement_timeout = '5s'")
                    cur.execute("SELECT payload FROM adopters_cache WHERE tool = %s", (tool,))
                    row = cur.fetchone()
            finally:
                conn.rollback()
                pool.putconn(conn)
            if row:
                hit = _CACHE[tool] = (time.time(), row[0])
        except Exception as e:
            log.warning("adopters read failed for %s: %s", tool, e)
    if not hit:
        raise Unavailable(tool)
    res = hit[1]
    if country:
        rows = [r for r in res["rows"] if country in r.get("countries", ())]
        res = {**res, "rows": rows, "total": len(rows), "country": country}
    return res


def counts(pool) -> dict:
    """How many employers newly named each tool, from the stored results; {} if unreadable."""
    hit = _CACHE.get("*counts")
    if hit and time.time() - hit[0] < TTL_S:
        return hit[1]
    refresh_async(pool)
    try:
        conn = pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '5s'")
                cur.execute("SELECT tool, (payload->>'total')::int FROM adopters_cache")
                out = {t: n for t, n in cur.fetchall() if n}
        finally:
            conn.rollback()
            pool.putconn(conn)
    except Exception as e:
        log.warning("adopters counts read failed: %s", e)
        return hit[1] if hit else {}
    _CACHE["*counts"] = (time.time(), out)
    return out


def to_csv(res: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["company", "roles_naming_tool", "open_roles", "first_seen", "tool", "as_of", "since"])
    for r in res["rows"]:
        w.writerow([r["company"], r["mentions"], r["open_roles"], r["first_seen"] or "",
                    res["tool"], res["as_of"], res["since"]])
    return buf.getvalue()


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


CSS = """
.ad-t{width:100%;border-collapse:collapse;font-size:15px;margin:10px 0 6px}
.ad-t th,.ad-t td{padding:9px 10px;border-bottom:1px solid var(--line-soft,rgba(127,127,127,.35));text-align:left}
.ad-t td.n,.ad-t th.n{text-align:right}.ad-t td.n{white-space:nowrap}.ad-wrap .ad-t thead th{white-space:normal;line-height:1.25}.ad-wrap .ad-t{min-width:0}
.ad-lock td{color:var(--muted)}
.ad-lock .bar{display:inline-block;height:12px;border-radius:3px;background:var(--surface-2,rgba(127,127,127,.18));vertical-align:middle}
.ad-gate{border:2px solid var(--text);background:var(--surface);padding:16px 18px;margin:14px 0 22px;display:flex;
  gap:14px;align-items:center;justify-content:space-between;flex-wrap:wrap}
.ad-gate p{margin:0;max-width:60ch}
.ad-tools{display:flex;flex-wrap:wrap;gap:8px;padding:0;list-style:none}
.ad-tools a b{margin-left:6px;padding:0 6px;background:#CCFF33;color:#14110F}
.ad-tools a{display:inline-block;padding:6px 10px;border:1px solid color-mix(in srgb,currentColor 35%,transparent);text-decoration:none}
.ad-scroll{overflow-x:auto;max-width:100%}
.ad-wrap{padding-top:28px}.ad-wrap .ad-tools{margin:0 0 22px}.ad-wrap .hub-lede{max-width:80ch}
@media (max-width:640px){.ad-t th,.ad-t td{padding:8px 6px}.ad-t .ad-open{display:none}}
"""


def _gate_link(tool: str, total: int, sales_email: str) -> str:
    from urllib.parse import quote
    subj = quote(f"Full list: companies that started hiring for {label(tool)}")
    body = quote(f"Send me all {total} companies and a weekly alert for {label(tool)}.\n\nCompany:\nRole:\n")
    return f"mailto:{sales_email}?subject={subj}&body={body}"


def render(res: dict, base: str, sales_email: str) -> dict:
    tool, lab = res["tool"], label(res["tool"])
    url = f"{base}/intel/adopters/{slug(tool)}"
    h1 = f"Companies that just started hiring for {lab}"
    if res["note"]:
        lede, table, gate = res["note"], "", ""
    else:
        n = res["total"]
        lede = (f"{n} employer{'s' if n != 1 else ''} named {lab} in a live role between {res['since']} and "
                f"{res['as_of']}, after none of their roles named it in the {LOOKBACK} days before. "
                "Read from each employer's own job board; same employers on both dates.") if n else (
                f"No employer newly named {lab} between {res['since']} and {res['as_of']}.")
        shown, locked = res["rows"][:PUBLIC_ROWS], res["rows"][PUBLIC_ROWS:20]
        body_rows = "".join(
            f'<tr><td>{_e(r["company"])}</td><td class="n">{r["mentions"]}</td><td class="n ad-open">{r["open_roles"]}</td>'
            f'<td class="n">{_e(r["first_seen"] or "")}</td></tr>' for r in shown)
        # Gated rows carry no names, not even hidden ones: a blur over a real name is not a gate.
        body_rows += "".join(
            f'<tr class="ad-lock"><td><span class="bar" style="width:{90 + (i * 37) % 80}px" aria-hidden="true"></span>'
            f'<span class="sr-only">Hidden employer</span></td><td class="n">{r["mentions"]}</td>'
            f'<td class="n ad-open">{r["open_roles"]}</td><td class="n">{_e(r["first_seen"] or "")}</td></tr>'
            for i, r in enumerate(locked))
        table = ('<div class="ad-scroll"><table class="ad-t"><thead><tr><th>Employer</th><th class="n">Roles naming it</th>'
                 f'<th class="n ad-open">Open roles</th><th class="n">First seen</th></tr></thead><tbody>{body_rows}</tbody></table></div>'
                 ) if shown else ""
        gate = (f'<div class="ad-gate"><p><b>{n - len(shown)} more</b> employers on the full list, '
                f'sent as a CSV with roles and first-seen dates.</p>'
                f'<a class="btn primary" href="{_e(_gate_link(tool, n, sales_email))}">Get the full list</a></div>'
                ) if n > len(shown) else ""
    others = "".join(f'<li><a href="/intel/adopters/{_e(slug(t))}">{_e(label(t))}</a></li>'
                     for t in TOOLS if vendors.VENDOR_CATEGORY.get(t) == vendors.VENDOR_CATEGORY.get(tool) and t != tool)
    cat = vendors.category_label(vendors.VENDOR_CATEGORY.get(tool, ""))
    body = (f"<style>{CSS}</style>"
            '<nav class="hub-crumbs"><a href="/intel">Hiring intelligence</a> / '
            f'<a href="/intel/adopters">New adopters</a> / {_e(lab)}</nav>'
            f"<h1>{_e(h1)}</h1><p class=\"hub-lede\">{_e(lede)}</p>{table}{gate}"
            + (f"<h2>Other {_e(cat)} tools</h2><ul class=\"ad-tools\">{others}</ul>" if others else "")
            + '<p class="hub-meta">Share of the category over time is on <a href="/index/vendors">the vendor index</a>. '
              'Counts are live roles on each employer\'s own board on the day shown.</p>')
    body = body.replace("</style>", '</style><div class="ad-wrap">', 1) + "</div>"
    ld = [{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Hiring intelligence", "item": f"{base}/intel"},
        {"@type": "ListItem", "position": 2, "name": "New adopters", "item": f"{base}/intel/adopters"},
        {"@type": "ListItem", "position": 3, "name": lab, "item": url}]}]
    return {"title": f"Who just started hiring for {lab}", "canonical": url, "body": body, "jsonld": ld,
            "thin": bool(res["note"]) or not res["total"],
            "description": (f"Employers that newly named {lab} in their live job postings in the last {DAYS} days, "
                            "read from their own job boards.")[:160]}


def render_index(base: str, counts: dict | None = None) -> dict:
    counts = counts or {}

    def item(t):
        n = counts.get(t)
        badge = f' <b>{n:,}</b>' if n else ""
        return f'<li><a href="/intel/adopters/{_e(slug(t))}">{_e(label(t))}{badge}</a></li>'

    groups: dict = {}
    for t in TOOLS:
        groups.setdefault(vendors.VENDOR_CATEGORY.get(t, ""), []).append(t)
    top = sorted((t for t in TOOLS if counts.get(t)), key=lambda t: -counts[t])[:8]
    blocks = (f'<h2>Most new employers now</h2><ul class="ad-tools">{"".join(map(item, top))}</ul>' if top else "")
    blocks += "".join(
        f"<h2>{_e(vendors.category_label(c)[:1].upper() + vendors.category_label(c)[1:])}</h2>"
        f'<ul class="ad-tools">{"".join(map(item, ts))}</ul>' for c, ts in groups.items())
    # The list first: the film is there for whoever wants the why.
    body = (f"<style>{CSS}</style>"
            '<nav class="hub-crumbs"><a href="/intel">Hiring intelligence</a> / New adopters</nav>'
            "<h1>Who just started hiring for a tool</h1>"
            f'<p class="hub-lede">Employers whose live roles name a product they did not name in the {LOOKBACK} days before. '
            "A role that asks for a tool is a budget already spent on it. Pick a tool to see who.</p>"
            + blocks + demo_videos.film_html("adopters"))
    body = body.replace("</style>", '</style><div class="ad-wrap">', 1) + "</div>"
    return {"title": "Who just started hiring for a tool", "canonical": f"{base}/intel/adopters", "body": body,
            "jsonld": demo_videos.film_meta("adopters", base)[0], "description": "Employers that newly named a product in their live job postings, by tool, "
                                         "read from their own job boards."}


def urls() -> list:
    return ["/intel/adopters"] + [f"/intel/adopters/{slug(t)}" for t in TOOLS]
