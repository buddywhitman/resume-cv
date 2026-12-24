"""One-page shareable briefs: /brief/vc/<slug> and /brief/uni/<slug>.

A brief is a stored question, not a stored answer. The `briefs` row holds who it is for and
which employers or programme it covers; the page reads the same cached intel endpoints the
workspace uses (`dashboard.intel_cached`) every time it opens, so a link sent on Monday still
shows Friday's numbers when the partner opens it on Friday.

Unlisted, not secret: the slug carries 8 random hex characters so nobody can walk the list,
and every page is noindex. A brief shows only market data we already publish to seat holders
(same-store index, posting lifecycle, skill share, stated-sponsorship breaks), never a user's
data, so a forwarded link leaks nothing private.

Created by an admin (`POST /api/admin/briefs`) or from the shell:

    python briefs.py vc  --title "Accel India" --portfolio "Razorpay,Zepto" --peers "Cashfree,Blinkit"
    python briefs.py uni --title "MAHE Manipal" --programme cse_it --country india,us,uk \
                         --companies "Infosys,Bosch"
"""
from __future__ import annotations

import html
import json
import re
import secrets
from datetime import date
from typing import Callable, Optional

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS briefs (
    slug           TEXT PRIMARY KEY,
    kind           TEXT NOT NULL CHECK (kind IN ('vc', 'uni')),
    title          TEXT NOT NULL,
    spec           JSONB NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by     TEXT,
    views          INTEGER NOT NULL DEFAULT 0,
    last_viewed_at TIMESTAMPTZ
);
"""

KINDS = ("vc", "uni")
MAX_COMPANIES = 8            # one printed page; intel.compare caps a chart at 8 too
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,80}$")
# Countries as the panel keys them (jobs.location_scope).
COUNTRIES = {"india": "India", "us": "United States", "uk": "United Kingdom", "de": "Germany",
             "ca": "Canada", "au": "Australia", "sg": "Singapore", "ie": "Ireland", "nl": "Netherlands",
             "fr": "France", "ae": "UAE", "jp": "Japan"}

Fetch = Callable[[str, dict], tuple]   # (sub, query) -> (status, payload), as dashboard.intel_cached


# --------------------------------------------------------------------------------------
# Spec: what the creator typed, cleaned
# --------------------------------------------------------------------------------------
def _names(raw, limit: int = MAX_COMPANIES) -> list:
    if isinstance(raw, str):
        raw = raw.split(",")
    out = []
    for v in raw or []:
        v = re.sub(r"\s+", " ", str(v)).strip()[:80]
        if v and v.lower() not in {x.lower() for x in out}:
            out.append(v)
    return out[:limit]


def slugify(title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:48] or "brief"
    return f"{base}-{secrets.token_hex(4)}"


def normalise(kind: str, body: dict) -> tuple:
    """(spec, errors). The spec is what the page needs and nothing else."""
    errs = []
    if kind not in KINDS:
        return None, [f"kind must be one of {', '.join(KINDS)}"]
    title = re.sub(r"\s+", " ", str(body.get("title") or "")).strip()[:120]
    if not title:
        errs.append("title is required")
    spec = {"title": title, "note": str(body.get("note") or "").strip()[:400]}
    if kind == "vc":
        spec["portfolio"] = _names(body.get("portfolio"))
        spec["peers"] = _names(body.get("peers"), MAX_COMPANIES - len(spec["portfolio"]))
        if not spec["portfolio"]:
            errs.append("portfolio needs at least one company")
    else:
        import labour_market as lm
        prog = str(body.get("programme") or "").strip().lower()
        if prog not in lm.PROGRAMME_BY_ID:
            errs.append(f"programme must be one of {', '.join(lm.PROGRAMME_BY_ID)}")
        spec["programme"] = prog
        spec["city"] = str(body.get("city") or "").strip()[:60]
        ctry = [c.lower() for c in _names(body.get("country") or body.get("countries"), 4)]
        bad = [c for c in ctry if c not in COUNTRIES]
        if bad:
            errs.append(f"unknown country {', '.join(bad)}; use {', '.join(COUNTRIES)}")
        spec["countries"] = [c for c in ctry if c in COUNTRIES] or ["india"]
        spec["companies"] = _names(body.get("companies"))
        spec["taught"] = [t.lower() for t in _names(body.get("taught"), 60)]
    return spec, errs


def create(conn, kind: str, body: dict, created_by: str = "") -> dict:
    spec, errs = normalise(kind, body)
    if errs:
        raise ValueError("; ".join(errs))
    slug = slugify(spec["title"])
    with conn.cursor() as cur:
        cur.execute("INSERT INTO briefs (slug, kind, title, spec, created_by) VALUES (%s, %s, %s, %s, %s);",
                    (slug, kind, spec["title"], json.dumps(spec), created_by or None))
    conn.commit()
    return {"slug": slug, "kind": kind, "url": f"/brief/{kind}/{slug}", "spec": spec}


def load(conn, kind: str, slug: str, count_view: bool = True) -> Optional[dict]:
    if kind not in KINDS or not SLUG_RE.match(slug or ""):
        return None
    with conn.cursor() as cur:
        if count_view:
            cur.execute("""UPDATE briefs SET views = views + 1, last_viewed_at = NOW()
                           WHERE slug = %s AND kind = %s RETURNING spec, created_at, views;""", (slug, kind))
        else:
            cur.execute("SELECT spec, created_at, views FROM briefs WHERE slug = %s AND kind = %s;", (slug, kind))
        row = cur.fetchone()
    conn.commit()
    if not row:
        return None
    spec = row[0] if isinstance(row[0], dict) else json.loads(row[0])
    return {"slug": slug, "kind": kind, "spec": spec, "created_at": row[1], "views": row[2]}


def admin_list(conn, limit: int = 200) -> dict:
    with conn.cursor() as cur:
        cur.execute("""SELECT slug, kind, title, created_at, created_by, views, last_viewed_at
                       FROM briefs ORDER BY created_at DESC LIMIT %s;""", (max(1, min(int(limit), 1000)),))
        rows = cur.fetchall()
    return {"briefs": [{"slug": s, "kind": k, "title": t, "url": f"/brief/{k}/{s}",
                        "created_at": c.isoformat() if c else None, "created_by": by, "views": v,
                        "last_viewed_at": lv.isoformat() if lv else None}
                       for s, k, t, c, by, v, lv in rows]}


# --------------------------------------------------------------------------------------
# Data: one fetch per endpoint, through the intel cache
# --------------------------------------------------------------------------------------
def _ok(fetch: Fetch, sub: str, query: dict) -> Optional[dict]:
    try:
        status, payload = fetch(sub, query)
    except Exception:
        return None
    return payload if status == 200 and isinstance(payload, dict) else None


def _delta(series: list, back: int) -> Optional[float]:
    """Percent change of the same-store index over the last `back` days of `series`."""
    pts = [p for p in series or [] if p.get("index") is not None]
    if len(pts) < 2:
        return None
    end = pts[-1]
    target = date.fromisoformat(str(end["d"])[:10]).toordinal() - back
    base = next((p for p in pts if date.fromisoformat(str(p["d"])[:10]).toordinal() >= target), pts[0])
    if base is end or not base["index"]:
        return None
    return round(100.0 * (end["index"] / base["index"] - 1.0), 1)


def vc_data(fetch: Fetch, spec: dict) -> dict:
    rows = []
    for role, names in (("portfolio", spec.get("portfolio", [])), ("peer", spec.get("peers", []))):
        for name in names:
            cmp_ = _ok(fetch, "compare", {"entity": [name], "days": ["60"]}) or {}
            ent = (cmp_.get("entities") or [None])[0]
            if not ent:
                rows.append({"name": name, "role": role, "found": False})
                continue
            life = _ok(fetch, "lifecycle", {"entity": [name], "days": ["90"]}) or {}
            sk = _ok(fetch, "skill_trends", {"entity": [name], "days": ["30"], "limit": ["5"],
                                              "min_mentions": ["2"]}) or {}
            new_skills = [r["skill"] for r in (sk.get("new") or [])][:5]
            new_skills += [r["skill"] for r in (sk.get("emerging") or []) if r["skill"] not in new_skills]
            closed, open_ = life.get("closed") or {}, life.get("open") or {}
            rows.append({
                "name": name, "role": role, "found": True,
                "label": ent.get("label") or name,
                "open_roles": (ent.get("mix") or {}).get("open_roles"),
                "d30": _delta(ent.get("series"), 30), "d60": _delta(ent.get("series"), 60),
                "repost_rate": closed.get("repost_rate"), "closed_n": closed.get("n"),
                "median_days_open": closed.get("median_days_open"),
                "old_share": open_.get("share_older_than_60d"),
                "new_skills": new_skills[:5],
            })
    found = [r for r in rows if r["found"]]
    headline = []
    moved = [r for r in found if r["d30"] is not None]
    if moved:
        up = max(moved, key=lambda r: r["d30"])
        down = min(moved, key=lambda r: r["d30"])
        if up["d30"] > 0:
            headline.append(f"{up['label']} grew same-store hiring {up['d30']:+.1f}% in 30 days.")
        if down is not up and down["d30"] < 0:
            headline.append(f"{down['label']} cut it {down['d30']:+.1f}%.")
    rep = [r for r in found if r["repost_rate"] is not None and (r["closed_n"] or 0) >= 20]
    if rep:
        worst = max(rep, key=lambda r: r["repost_rate"])
        if worst["repost_rate"] >= 0.1:
            headline.append(f"{worst['label']} reposts {round(100 * worst['repost_rate'])}% of the roles it closes.")
    return {"rows": rows, "headline": headline}


def uni_data(fetch: Fetch, spec: dict) -> dict:
    import labour_market as lm
    prog = lm.PROGRAMME_BY_ID.get(spec.get("programme")) or lm.PROGRAMMES[0]
    q = {"programme": [prog[0]], "level": ["entry"], "country": [",".join(spec.get("countries") or ["india"])],
         "limit": ["25"]}
    if spec.get("city"):
        q["city"] = [spec["city"].lower()]
    if spec.get("taught"):
        q["taught"] = [",".join(spec["taught"])]
    cur = _ok(fetch, "lm_curriculum", q) or {}
    if not cur.get("total") and spec.get("city"):
        # A city with too few entry roles: answer for the countries rather than show zeros.
        q.pop("city")
        cur = _ok(fetch, "lm_curriculum", q) or {}
    missing = [r for r in (cur.get("missing") or []) if (r.get("roles") or 0) >= 5]
    rising = sorted(missing, key=lambda r: (r.get("growth_4w") is None, -(r.get("growth_4w") or 0),
                                            -(r.get("roles") or 0)))[:5]
    breaks = []
    for c in spec.get("countries") or []:
        vb = _ok(fetch, "visa_breaks", {"country": [c], "min_roles": ["50"]}) or {}
        for r in vb.get("rows") or []:
            if (r.get("p_value") or 1) <= 0.1:
                breaks.append({"country": c, **{k: r.get(k) for k in ("break_date", "before", "after",
                                                                       "shift_pp", "p_value", "coverage")}})
    emp = []
    for name in spec.get("companies") or []:
        cmp_ = _ok(fetch, "compare", {"entity": [name], "days": ["30"], "dim": ["seniority"],
                                      "key": ["new_grad"]}) or {}
        ent = (cmp_.get("entities") or [None])[0]
        if ent:
            sen = (ent.get("mix") or {}).get("seniority") or {}
            emp.append({"name": ent.get("label") or name,
                        "entry_open": int(sen.get("new_grad", 0)) + int(sen.get("intern", 0)) + int(sen.get("junior", 0)),
                        "d30": _delta(ent.get("series"), 30)})
    return {"programme": {"id": prog[0], "name": prog[1]},
            "total": cur.get("total"), "coverage": cur.get("coverage"),
            "demand_weighted_coverage": cur.get("demand_weighted_coverage"),
            "rising": rising, "low_demand": (cur.get("low_demand") or [])[:5],
            "breaks": breaks, "employers": emp, "ok": bool(cur)}


# --------------------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------------------
E = html.escape

PAGE_CSS = """
.brief{max-width:1100px;margin:0 auto;padding:32px 24px 64px;color:var(--text)}
.brief .k{font:700 12px/1.2 'JetBrains Mono',monospace;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.brief h1{font:800 clamp(28px,3.4vw,44px)/1.08 'Bricolage Grotesque',sans-serif;margin:8px 0 6px;letter-spacing:-.01em}
.brief .sub{color:var(--muted);margin:0 0 20px;font-size:15px}
.brief .head{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;margin-bottom:18px}
.brief .acts{display:flex;gap:8px}
.brief .acts a,.brief .acts button{font:700 14px/1 'Hanken Grotesk',sans-serif;padding:11px 16px;border:2px solid var(--text);
  background:var(--surface);color:var(--text);cursor:pointer;text-decoration:none}
.brief .acts .go{background:var(--lime);color:#14110F;border-color:#14110F}
.brief .bk-hl{list-style:none;color:var(--text);padding:16px 18px;margin:0 0 22px;border:2px solid var(--text);background:var(--surface)}
.brief .bk-hl li{color:var(--text);font-weight:700;font-size:17px;line-height:1.4;padding:3px 0}
.brief .bk-hl li::before{content:"→ ";color:var(--violet)}
.brief table{width:100%;border-collapse:collapse;font-size:14px;background:var(--surface);color:var(--text)}
.brief th{font:700 11px/1.2 'JetBrains Mono',monospace;text-transform:uppercase;letter-spacing:.05em;text-align:left;
  padding:10px 8px;border-bottom:2px solid var(--text);color:var(--muted);white-space:nowrap}
.brief td{padding:10px 8px;border-bottom:1px solid var(--border,rgba(20,17,15,.14));vertical-align:top}
.brief td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
.brief tr.peer td:first-child{color:var(--muted)}
.brief .tag{display:inline-block;font:700 10px/1 'JetBrains Mono',monospace;padding:3px 5px;margin-left:6px;
  border:1px solid currentColor;text-transform:uppercase;vertical-align:1px}
.brief .up{color:#11823B}.brief .dn{color:#C2261C}
.brief .bk-sk{white-space:normal;min-width:180px}
.brief .bk-sk span{display:inline-block;padding:2px 7px;margin:0 4px 4px 0;border:1px solid var(--border,rgba(20,17,15,.2));font-size:12.5px}
.brief .grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:0 0 22px}
.brief .tile{border:2px solid var(--text);background:var(--surface);padding:14px 16px}
.brief .tile b{display:block;font:800 30px/1.1 'Bricolage Grotesque',sans-serif}
.brief .tile span{color:var(--muted);font-size:13px}
.brief h2{font:800 20px/1.2 'Bricolage Grotesque',sans-serif;margin:26px 0 10px}
.brief .cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px}
.brief .cols>div{min-width:0}
.brief .foot{margin-top:24px;color:var(--muted);font-size:12.5px;line-height:1.5}
.brief .empty{color:var(--muted);padding:12px 0}
.brief .scroll{overflow-x:auto;max-width:100%}
.brief .scroll table{min-width:520px}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .brief .up{color:#5FE08C}:root:not([data-theme=light]) .brief .dn{color:#FF8078}}
:root[data-theme=dark] .brief .up{color:#5FE08C}:root[data-theme=dark] .brief .dn{color:#FF8078}
@media (max-width:760px){.brief .grid,.brief .cols{grid-template-columns:1fr}.brief{padding:20px 16px 48px}}
@media print{
  @page{size:A4 landscape;margin:12mm}
  header,footer,nav,.site-header,.site-footer,.brief .acts,#cookie-banner,#consentBanner,.consent{display:none!important}
  .brief{font-size:12px;--text:#14110F;--muted:#4A453E;--surface:#fff;--border:rgba(20,17,15,.2)}.brief h1{font-size:28px}.brief .bk-hl li{color:var(--text);font-size:13px}.brief td,.brief th{padding:5px 6px}
  .brief .tile b{font-size:22px}.brief .grid{margin-bottom:10px}
  body{background:#fff!important}
  .brief{padding:0;max-width:none;color:#000}
  .brief table,.brief .tile,.brief .bk-hl{background:#fff}
  .brief h2{margin-top:14px}
}
"""


def _pct(v, signed=False) -> str:
    if v is None:
        return "–"
    return f"{v:+.1f}%" if signed else f"{v:.1f}%"


def _pts(v) -> str:
    return "–" if v is None else f"{v:+.1f} pts"


def _share(v) -> str:
    return "–" if v is None else f"{round(100 * v)}%"


def _cls(v) -> str:
    return "" if v is None else (" up" if v > 0 else " dn" if v < 0 else "")


def _shell(kicker: str, title: str, sub: str, inner: str, kind: str) -> str:
    cta = ("mailto:hello@guaqai.me?subject=" + E(f"Walkthrough: {title}"))
    return (f'<div class="brief" data-brief="{kind}"><div class="head"><div>'
            f'<div class="k">{E(kicker)}</div><h1>{E(title)}</h1><p class="sub">{sub}</p></div>'
            f'<div class="acts"><button type="button" onclick="window.print()">Save as PDF</button>'
            f'<a class="go" href="{cta}">Book a 20-minute walkthrough</a></div></div>{inner}'
            '<p class="foot">Live from employers\' own hiring systems, read daily by Employed (jobs.guaqai.me). '
            'Same-store: only employers we read on both days, so a board we add never reads as growth. '
            'Reposts and days open are lower bounds set by how often we read each board.</p></div>')


def render_vc(brief: dict, data: dict, today: Optional[date] = None) -> str:
    spec = brief["spec"]
    today = today or date.today()
    trs = []
    for r in data["rows"]:
        tag = '<span class="tag">peer</span>' if r["role"] == "peer" else ""
        if not r["found"]:
            trs.append(f'<tr class="{r["role"]}"><td>{E(r["name"])}{tag}</td>'
                       '<td colspan="7" class="empty">Not in the index yet: we add employers on request.</td></tr>')
            continue
        chips = "".join(f"<span>{E(s)}</span>" for s in r["new_skills"]) or '<span>none new</span>'
        trs.append(
            f'<tr class="{r["role"]}"><td><b>{E(r["label"])}</b>{tag}</td>'
            f'<td class="n">{r["open_roles"] if r["open_roles"] is not None else "–"}</td>'
            f'<td class="n{_cls(r["d30"])}">{_pct(r["d30"], True)}</td>'
            f'<td class="n{_cls(r["d60"])}">{_pct(r["d60"], True)}</td>'
            f'<td class="n">{_share(r["repost_rate"])}</td>'
            f'<td class="n">{"–" if r["median_days_open"] is None else r["median_days_open"]}</td>'
            f'<td class="n">{_share(r["old_share"])}</td>'
            f'<td class="bk-sk">{chips}</td></tr>')
    hl = "".join(f"<li>{E(h)}</li>" for h in data.get("headline") or [])
    inner = ((f'<ul class="bk-hl">{hl}</ul>' if hl else "") +
             '<div class="scroll"><table><thead><tr><th>Company</th><th>Open roles</th><th>30d</th><th>60d</th>'
             '<th>Repost rate</th><th>Median days open</th><th>Open &gt; 60d</th><th>New skills in postings</th>'
             f'</tr></thead><tbody>{"".join(trs)}</tbody></table></div>')
    if spec.get("note"):
        inner = f'<p class="sub">{E(spec["note"])}</p>' + inner
    sub = f"Portfolio hiring against peers · {today.strftime('%-d %B %Y')}"
    return _shell("Hiring brief", spec["title"], E(sub), inner, "vc")


def render_uni(brief: dict, data: dict, today: Optional[date] = None) -> str:
    spec = brief["spec"]
    today = today or date.today()
    where = ", ".join([spec["city"]] if spec.get("city") else []) or ", ".join(COUNTRIES[c] for c in spec["countries"])
    tiles = (f'<div class="grid"><div class="tile"><b>{data["total"] if data["total"] is not None else "–"}</b>'
             f'<span>entry-level roles open for {E(data["programme"]["name"])} graduates</span></div>'
             f'<div class="tile"><b>{_share(data["coverage"])}</b><span>of those roles name a skill the syllabus teaches</span></div>'
             f'<div class="tile"><b>{_share(data["demand_weighted_coverage"])}</b><span>of all skill demand the syllabus covers</span></div></div>')
    rising = "".join(
        f'<tr><td><b>{E(r["skill"])}</b></td><td class="n">{r.get("roles", "–")}</td>'
        f'<td class="n{_cls(r.get("growth_4w"))}">{_pct(None if r.get("growth_4w") is None else 100 * r["growth_4w"], True)}</td>'
        f'<td class="n">{r.get("new_30d", "–")}</td></tr>' for r in data["rising"])
    rising_t = (f'<div class="scroll"><table><thead><tr><th>Skill</th><th>Entry roles</th><th>4-week growth</th><th>New in 30d</th></tr></thead>'
                f'<tbody>{rising}</tbody></table></div>' if rising else '<p class="empty">No untaught skill clears five open roles yet.</p>')
    low = "".join(f'<tr><td>{E(r["skill"])}</td><td class="n">{r.get("roles", 0)}</td></tr>' for r in data["low_demand"])
    low_t = (f'<div class="scroll"><table><thead><tr><th>Taught skill</th><th>Entry roles</th></tr></thead><tbody>{low}</tbody></table></div>'
             if low else '<p class="empty">Every taught skill has live demand.</p>')
    br = "".join(
        f'<tr><td>{E(COUNTRIES.get(b["country"], b["country"]))}</td><td class="n">{E(str(b["break_date"]))}</td>'
        f'<td class="n">{_pct(b["before"])} → {_pct(b["after"])}</td>'
        f'<td class="n{_cls(b["shift_pp"])}">{_pts(b["shift_pp"])}</td>'
        f'<td class="n">{"" if not (b.get("coverage") or {}).get("coincides") else "near a coverage change"}</td></tr>'
        for b in data["breaks"])
    br_t = (f'<div class="scroll"><table><thead><tr><th>Country</th><th>Since</th><th>Roles stating sponsorship</th><th>Shift</th><th></th></tr></thead>'
            f'<tbody>{br}</tbody></table></div>' if br else
            '<p class="empty">No significant change in stated sponsorship in the last 120 days.</p>')
    emp = "".join(f'<tr><td><b>{E(e["name"])}</b></td><td class="n">{e["entry_open"]}</td>'
                  f'<td class="n{_cls(e["d30"])}">{_pct(e["d30"], True)}</td></tr>' for e in data["employers"])
    emp_t = (f'<h2>Your recruiters, entry-level</h2><div class="scroll"><table><thead><tr><th>Employer</th><th>Entry roles open</th>'
             f'<th>30d (new grad)</th></tr></thead><tbody>{emp}</tbody></table></div>') if emp else ""
    inner = (tiles +
             '<div class="cols"><div><h2>Rising skills the syllabus does not teach</h2>' + rising_t + '</div>'
             '<div><h2>Taught skills employers barely ask for</h2>' + low_t + '</div></div>'
             '<h2>Visa sponsorship: what changed</h2>' + br_t + emp_t)
    if spec.get("note"):
        inner = f'<p class="sub">{E(spec["note"])}</p>' + inner
    sub = f"{data['programme']['name']} · entry-level demand in {where} · {today.strftime('%-d %B %Y')}"
    return _shell("Placement brief", spec["title"], E(sub), inner, "uni")


def render(brief: dict, fetch: Fetch, today: Optional[date] = None) -> tuple:
    """(title, description, body) for the site shell."""
    if brief["kind"] == "vc":
        body = render_vc(brief, vc_data(fetch, brief["spec"]), today)
        desc = "Portfolio hiring against peers, from employers' own hiring systems."
    else:
        body = render_uni(brief, uni_data(fetch, brief["spec"]), today)
        desc = "Entry-level skill demand against the syllabus, from employers' own hiring systems."
    return brief["spec"]["title"] + " · Employed brief", desc, body


if __name__ == "__main__":       # pragma: no cover - a shell wrapper around create()
    import argparse
    import os

    import psycopg2
    ap = argparse.ArgumentParser(description="Create a shareable brief and print its URL.")
    ap.add_argument("kind", choices=KINDS)
    ap.add_argument("--title", required=True)
    ap.add_argument("--note", default="")
    ap.add_argument("--portfolio", default="")
    ap.add_argument("--peers", default="")
    ap.add_argument("--programme", default="cse_it")
    ap.add_argument("--city", default="")
    ap.add_argument("--country", default="india")
    ap.add_argument("--companies", default="")
    ap.add_argument("--taught", default="")
    ap.add_argument("--base", default=os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me"))
    a = ap.parse_args()
    with psycopg2.connect(os.environ["DATABASE_URL"]) as c:
        with c.cursor() as cur:
            cur.execute(SCHEMA_SQL)
        out = create(c, a.kind, vars(a), created_by="cli")
    print(a.base.rstrip("/") + out["url"])
