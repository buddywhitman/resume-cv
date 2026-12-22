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
import threading
import time

import vendors

DAYS = 14            # "just started": the tool appears within this many days
LOOKBACK = 60        # and in none of the employer's roles for this many days before that
LIMIT = 20
PUBLIC_ROWS = 5
TTL_S = 6 * 3600

TOOLS = list(vendors.VENDOR_DEFS)
_CACHE: dict = {}
_LOCK = threading.Lock()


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


def find(conn, tool: str, country: str | None = None, limit: int = LIMIT) -> dict:
    """{"tool", "as_of", "since", "rows": [{company, mentions, open_roles, first_seen}], "total", "note"}."""
    import intel
    with conn.cursor() as cur:
        d1, d0 = _days(cur)
        out = {"tool": tool, "as_of": d1.isoformat() if d1 else None, "since": d0.isoformat() if d0 else None,
               "rows": [], "total": 0, "note": None, "country": country}
        if not d0:
            out["note"] = "Not enough history yet."
            return out
        lo = d0 - datetime.timedelta(days=LOOKBACK)
        cur.execute("""SELECT 1 FROM company_daily WHERE snapshot_date BETWEEN %s AND %s
                       AND by_skill ? %s LIMIT 1""", (lo, d0, tool))
        if not cur.fetchone():
            out["note"] = (f"{label(tool)} was not tagged anywhere before {d0.isoformat()}, so a new mention "
                           "cannot be told apart from a new word in the tagger.")
            return out
        excl = intel._new_board_companies(conn, d0, d1)
        ctry = "AND (n.by_country->>%(c)s) ~ '^[0-9]+$' AND (n.by_country->>%(c)s)::int > 0" if country else ""
        cur.execute(f"""
            WITH now_ AS (
                SELECT company, (by_skill->>%(t)s)::int AS k, open_roles, by_country
                FROM company_daily
                WHERE snapshot_date = %(d1)s AND observed AND (by_skill->>%(t)s) ~ '^[0-9]+$'
                  AND (by_skill->>%(t)s)::int > 0),
            before AS (
                SELECT DISTINCT company FROM company_daily
                WHERE snapshot_date BETWEEN %(lo)s AND %(d0)s AND by_skill ? %(t)s),
            seen AS (SELECT company FROM company_daily WHERE snapshot_date = %(d0)s AND observed)
            SELECT n.company, n.k, n.open_roles, COUNT(*) OVER () AS total
            FROM now_ n JOIN seen USING (company)
            WHERE n.company NOT IN (SELECT company FROM before) AND n.company <> ALL(%(excl)s) {ctry}
            ORDER BY n.k DESC, n.open_roles DESC, n.company
            LIMIT %(lim)s""", {"t": tool, "d1": d1, "d0": d0, "lo": lo, "excl": excl, "c": country,
                               "lim": limit})
        rows = cur.fetchall()
        out["total"] = rows[0][3] if rows else 0
        names = [r[0] for r in rows]
        first = {}
        if names:
            cur.execute("""SELECT company, MIN(snapshot_date) FROM company_daily
                           WHERE snapshot_date > %s AND snapshot_date <= %s AND company = ANY(%s)
                             AND by_skill ? %s GROUP BY 1""", (d0, d1, names, tool))
            first = {c: d.isoformat() for c, d in cur.fetchall()}
        out["rows"] = [{"company": c, "mentions": k, "open_roles": n, "first_seen": first.get(c)}
                       for c, k, n, _t in rows]
    return out


def cached(pool, tool: str, country: str | None = None) -> dict | None:
    """find() at most once per TTL_S per (tool, country); one reader per key, others wait for it."""
    key = (tool, country)
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < TTL_S:
        return hit[1]
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < TTL_S:
            return hit[1]
        conn = pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '15s'")
            res = find(conn, tool, country)
            conn.rollback()
        finally:
            pool.putconn(conn)
        _CACHE[key] = (time.time(), res)
        return res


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
        shown, locked = res["rows"][:PUBLIC_ROWS], res["rows"][PUBLIC_ROWS:]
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


def render_index(base: str) -> dict:
    groups: dict = {}
    for t in TOOLS:
        groups.setdefault(vendors.VENDOR_CATEGORY.get(t, ""), []).append(t)
    blocks = "".join(
        f"<h2>{_e(vendors.category_label(c)[:1].upper() + vendors.category_label(c)[1:])}</h2>"
        f'<ul class="ad-tools">' + "".join(f'<li><a href="/intel/adopters/{_e(slug(t))}">{_e(label(t))}</a></li>' for t in ts)
        + "</ul>" for c, ts in groups.items())
    body = (f"<style>{CSS}</style>"
            '<nav class="hub-crumbs"><a href="/intel">Hiring intelligence</a> / New adopters</nav>'
            "<h1>Who just started hiring for a tool</h1>"
            f'<p class="hub-lede">Employers whose live roles name a product they did not name in the {LOOKBACK} days before. '
            "A role that asks for a tool is a budget already spent on it.</p>" + blocks)
    body = body.replace("</style>", '</style><div class="ad-wrap">', 1) + "</div>"
    return {"title": "Who just started hiring for a tool", "canonical": f"{base}/intel/adopters", "body": body,
            "jsonld": [], "description": "Employers that newly named a product in their live job postings, by tool, "
                                         "read from their own job boards."}


def urls() -> list:
    return ["/intel/adopters"] + [f"/intel/adopters/{slug(t)}" for t in TOOLS]
