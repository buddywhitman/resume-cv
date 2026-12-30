"""One-page shareable briefs: /brief/vc/<slug>, /brief/uni/<slug> and /brief/gov/<slug>.

A brief is a stored question, not a stored answer. The `briefs` row holds who it is for and
which employers or programme it covers; the page reads the same cached intel endpoints the
workspace uses (`dashboard.intel_cached`) every time it opens, so a link sent on Monday still
shows Friday's numbers when the partner opens it on Friday.

Unlisted, not secret: the slug carries 8 random hex characters so nobody can walk the list,
and every page is noindex. A brief shows only market data we already publish to seat holders
(same-store index, posting lifecycle, skill share, stated-sponsorship breaks), never a user's
data, so a forwarded link leaks nothing private.

A regional brief (gov) can also be frozen: a second row holds the figures themselves with their date, so
a number quoted in a legislature is still there months later. A frozen page is drawn from that row and
never reads the index again; it links to the live one. Analysts and admins of a government organisation
make, freeze and revoke their own (`POST /api/intel/brief`); a revoked link answers 404.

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
    kind           TEXT NOT NULL CHECK (kind IN ('vc', 'uni', 'gov')),
    title          TEXT NOT NULL,
    spec           JSONB NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by     TEXT,
    views          INTEGER NOT NULL DEFAULT 0,
    last_viewed_at TIMESTAMPTZ
);
ALTER TABLE briefs ADD COLUMN IF NOT EXISTS org_key    TEXT;         -- who may freeze and revoke it (gov)
ALTER TABLE briefs ADD COLUMN IF NOT EXISTS snapshot   JSONB;        -- the figures of a frozen brief
ALTER TABLE briefs ADD COLUMN IF NOT EXISTS frozen_at  TIMESTAMPTZ;
ALTER TABLE briefs ADD COLUMN IF NOT EXISTS live_slug  TEXT;         -- the live brief a frozen one was taken from
ALTER TABLE briefs ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMPTZ;
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'briefs_kind_check'
               AND conrelid = 'briefs'::regclass AND position('gov' in pg_get_constraintdef(oid)) = 0) THEN
        ALTER TABLE briefs DROP CONSTRAINT briefs_kind_check;
        ALTER TABLE briefs ADD CONSTRAINT briefs_kind_check CHECK (kind IN ('vc', 'uni', 'gov'));
    END IF;
END $$;
"""

KINDS = ("vc", "uni", "gov")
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
    elif kind == "gov":
        import labour_market as lm
        for key, cap in (("region", 30), ("peers", MAX_PEERS)):
            regs, bad = lm.region_param({"region": _names(body.get(key), 30)})
            if bad:
                errs.append(f"{key}: {', '.join(bad)} is not a place like state:in-ka, city:pune or country:india")
            spec[key] = [f"{k}:{v}" for k, v in regs][:cap]
        if not spec["region"]:
            errs.append("region needs at least one place")
        spec["region_name"] = re.sub(r"\s+", " ", str(body.get("region_name") or "")).strip()[:80]
        spec["sector"] = [s.lower() for s in _names(body.get("sector"), 10)]
        spec["level"] = [v for v in _names(body.get("level"), 3) if v in lm.LEVELS]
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


def create(conn, kind: str, body: dict, created_by: str = "", org_key: Optional[str] = None) -> dict:
    spec, errs = normalise(kind, body)
    if errs:
        raise ValueError("; ".join(errs))
    slug = slugify(spec["title"])
    with conn.cursor() as cur:
        cur.execute("INSERT INTO briefs (slug, kind, title, spec, created_by, org_key) VALUES (%s, %s, %s, %s, %s, %s);",
                    (slug, kind, spec["title"], json.dumps(spec), created_by or None, org_key))
    conn.commit()
    return {"slug": slug, "kind": kind, "url": f"/brief/{kind}/{slug}", "spec": spec}


def load(conn, kind: str, slug: str, count_view: bool = True) -> Optional[dict]:
    if kind not in KINDS or not SLUG_RE.match(slug or ""):
        return None
    with conn.cursor() as cur:
        if count_view:
            cur.execute("""UPDATE briefs SET views = views + 1, last_viewed_at = NOW()
                           WHERE slug = %s AND kind = %s AND revoked_at IS NULL
                           RETURNING spec, created_at, views, snapshot, frozen_at, live_slug;""", (slug, kind))
        else:
            cur.execute("""SELECT spec, created_at, views, snapshot, frozen_at, live_slug FROM briefs
                           WHERE slug = %s AND kind = %s AND revoked_at IS NULL;""", (slug, kind))
        row = cur.fetchone()
    conn.commit()
    if not row:
        return None
    spec = row[0] if isinstance(row[0], dict) else json.loads(row[0])
    return {"slug": slug, "kind": kind, "spec": spec, "created_at": row[1], "views": row[2],
            "snapshot": row[3], "frozen_at": row[4], "live_slug": row[5]}


# ---- An organisation's own regional briefs. org_key None = our staff, who see and manage every one. ----
def _own(conn, slug: str, org_key: Optional[str]) -> dict:
    """The live-or-frozen gov brief `slug` if this organisation may change it; LookupError otherwise,
    which reads the same whether it belongs to somebody else or does not exist."""
    b = load(conn, "gov", slug, count_view=False)
    if b and org_key:
        with conn.cursor() as cur:
            cur.execute("SELECT org_key FROM briefs WHERE slug = %s;", (slug,))
            if (cur.fetchone() or [None])[0] != org_key:
                b = None
        conn.commit()
    if not b:
        raise LookupError("No such brief in your organisation.")
    return b


def freeze(conn, slug: str, fetch: Fetch, created_by: str = "", org_key: Optional[str] = None) -> dict:
    """A copy of a live brief that keeps today's figures for good."""
    b = _own(conn, slug, org_key)
    if b["snapshot"]:
        raise ValueError("This brief is already frozen.")
    data = gov_data(fetch, b["spec"])
    if not data["ok"]:
        raise RuntimeError("The figures are not ready right now. Try again in a minute.")
    new = slugify(b["spec"]["title"])
    with conn.cursor() as cur:
        cur.execute("""INSERT INTO briefs (slug, kind, title, spec, created_by, org_key, snapshot, frozen_at, live_slug)
                       VALUES (%s, 'gov', %s, %s, %s, %s, %s, NOW(), %s);""",
                    (new, b["spec"]["title"], json.dumps(b["spec"]), created_by or None, org_key, json.dumps(data), slug))
    conn.commit()
    return {"slug": new, "kind": "gov", "url": f"/brief/gov/{new}", "frozen": True}


def revoke(conn, slug: str, org_key: Optional[str] = None) -> dict:
    _own(conn, slug, org_key)
    with conn.cursor() as cur:
        cur.execute("UPDATE briefs SET revoked_at = NOW() WHERE slug = %s;", (slug,))
    conn.commit()
    return {"slug": slug, "revoked": True}


def org_list(conn, org_key: Optional[str], limit: int = 50) -> list:
    with conn.cursor() as cur:
        cur.execute("""SELECT slug, title, created_at, frozen_at, live_slug, views FROM briefs
                       WHERE kind = 'gov' AND revoked_at IS NULL AND (%s::text IS NULL OR org_key = %s)
                       ORDER BY created_at DESC LIMIT %s;""", (org_key, org_key, limit))
        rows = cur.fetchall()
    conn.commit()
    return [{"slug": s, "title": t, "url": f"/brief/gov/{s}", "created_at": c.isoformat(),
             "frozen_at": f.isoformat() if f else None, "live_slug": lv, "views": v} for s, t, c, f, lv, v in rows]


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
    # Rising means a measured increase: a skill with no figure is not ranked as if it had one.
    rising = sorted((r for r in missing if (r.get("growth_4w") or 0) > 0), key=lambda r: (-r["growth_4w"], -r["roles"]))[:5]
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
            "total": cur.get("total"), "half_covered": cur.get("half_covered") or {},
            "demand_weighted_coverage": cur.get("demand_weighted_coverage"),
            "rising": rising, "low_demand": (cur.get("low_demand") or [])[:5],
            "breaks": breaks, "employers": emp, "ok": bool(cur)}


MAX_PEERS = 3
MIN_HQ_KNOWN = 0.2      # as GOV_MIN_KNOWN in app.js: under this, a foreign share says who we know, not who is there
GOV_WITHHELD = {"thin_base": "too few roles or employers to give a change",
                "place_unreadable": "our daily record cannot place enough of these roles",
                "short_history": "needs 30 days of history"}


def _line(fetch: Fetch, places: list, level: list) -> list:
    """[(week, index)]: roles seen for the first time each week, first four weeks = 100. [] on a thin base."""
    q = {"region": [",".join(places)], "weeks": ["26"], "forecast": ["0"]}
    if level:
        q["level"] = [",".join(level)]
    d = _ok(fetch, "lm_flow", q) or {}
    vals = ((d.get("series") or [{}])[0]).get("values") or []
    pts = [(w, v) for w, v in zip(d.get("weeks") or [], vals) if w >= (d.get("history_starts") or "")]
    base = sum(v for _w, v in pts[:4]) / 4
    return [[w, round(100 * v / base)] for w, v in pts] if len(pts) >= 6 and base >= 10 else []


def gov_data(fetch: Fetch, spec: dict) -> dict:
    """Every figure on the page and nothing else: this dict is what a frozen brief stores."""
    flt = {k: [",".join(spec[k])] for k in ("sector", "level") if spec.get(k)}
    region = ",".join(spec["region"])
    r = _ok(fetch, "lm_region", {"region": [region], "limit": ["10"], **flt})
    if not r:
        return {"ok": False}
    base, ch, f = r["base"], r.get("change") or {}, (r.get("foreign") or {}).get("sourced") or {}
    label = spec.get("region_name") or r["region"]["label"]
    out = {"ok": True, "as_of": r["as_of"][:10], "region": label, "total": r["total"], "employers": base["employers"],
           "grade": base["grade"], "shares_ok": base["shares_ok"], "top_employer_share": (base.get("top_employer") or {}).get("share"),
           "sector_known_share": base.get("sector_known_share"), "read_since": r.get("read_since"),
           "foreign_share": f.get("foreign_share"), "foreign_known": round(f.get("known_roles", 0) / r["total"], 4) if r["total"] else None,
           "sectors": spec.get("sector") or [], "levels": spec.get("level") or [],
           "change": {k: ch.get(k) for k in ("before", "after", "change", "withheld", "since", "as_of", "filters_not_applied")} if ch else None,
           "top_employers": [{"company": e["company"], "roles": e["roles"]} for e in r.get("top_employers", [])[:6]],
           "peers": [], "lines": [], "arrived": [], "quiet": [], "absent": [], "absent_total": 0}
    ok = base["shares_ok"]
    if not ok:
        out["change"] = dict(out["change"] or {}, change=None, withheld=(ch.get("withheld") or "thin_base"))
    out["arrived"] = [{"company": e["company"], "roles": e["roles"], "first_seen": e["first_seen"]} for e in ch.get("arrived", [])[:3]]
    out["quiet"] = [{"company": e["company"], "before": e["roles_before"], "last_seen": e["last_seen"]} for e in ch.get("quiet", [])[:3]]
    out["arrived_total"], out["quiet_total"] = ch.get("arrived_total"), ch.get("quiet_total")
    for p in spec.get("peers") or []:
        pr = _ok(fetch, "lm_region", {"region": [p], "limit": ["10"], **flt})
        if not pr:
            continue
        pc = pr.get("change") or {}
        good = pr["base"]["shares_ok"] and not pc.get("withheld")
        out["peers"].append({"region": pr["region"]["label"], "total": pr["total"], "employers": pr["base"]["employers"],
                             "before": pc.get("before"), "after": pc.get("after"), "change": pc.get("change") if good else None})
        if ok and pr["base"]["shares_ok"]:
            pts = _line(fetch, [p], spec.get("level"))
            if pts:
                out["lines"].append({"region": pr["region"]["label"], "points": pts})
    if ok:
        pts = _line(fetch, spec["region"], spec.get("level"))
        out["lines"] = ([{"region": label, "points": pts, "home": True}] + out["lines"]) if pts else []
    if spec.get("peers"):
        fdi = _ok(fetch, "lm_fdi", {"region": [region], "peers": [",".join(spec["peers"])], "limit": ["6"], **flt}) or {}
        out["absent"] = [{"company": e["company"], "peer_roles": e["peer_roles"]} for e in fdi.get("prospects", [])[:6]]
        out["absent_total"] = fdi.get("prospects_total") or 0
    return out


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
             f'<div class="tile"><b>{_share(data["half_covered"].get("share"))}</b><span>of the {data["half_covered"].get("n_scored") or 0} roles naming two or more skills have at least half of them taught</span></div>'
             f'<div class="tile"><b>{_share(data["demand_weighted_coverage"])}</b><span>of all skill demand the syllabus covers</span></div></div>')
    rising = "".join(
        f'<tr><td><b>{E(r["skill"])}</b></td><td class="n">{r.get("roles", "–")}</td>'
        f'<td class="n{_cls(r.get("growth_4w"))}">{_pct(None if r.get("growth_4w") is None else 100 * r["growth_4w"], True)}</td>'
        f'<td class="n">{r.get("new_30d", "–")}</td></tr>' for r in data["rising"])
    rising_t = (f'<div class="scroll"><table><thead><tr><th>Skill</th><th>Entry roles</th><th>4-week growth</th><th>New in 30d</th></tr></thead>'
                f'<tbody>{rising}</tbody></table></div>' if rising else '<p class="empty">No untaught skill with at least five open roles is measurably rising.</p>')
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


# A regional brief is one A4 page upright; the others print on their side.
GOV_CSS = PAGE_CSS.replace("size:A4 landscape", "size:A4 portrait") + """
.gov-br{max-width:860px}
.gov-br .grid{grid-template-columns:repeat(4,minmax(0,1fr))}
.gov-br .tile b{font-size:26px;font-variant-numeric:tabular-nums}
.gov-br .tile .h{display:block;color:var(--text);font-weight:700;font-size:13px}
.gov-br .bk-ch{margin:0;padding-left:18px;font-size:14px;line-height:1.5}
.gov-br .bk-ch li+li{margin-top:5px}
.gov-br svg{display:block;width:100%;height:auto;color:var(--text)}
.gov-br svg text{font:600 11px 'Hanken Grotesk',sans-serif;fill:currentColor}
.gov-br .thin{border:2px dashed var(--text);padding:12px 14px;font-weight:700;margin:0 0 18px}
.gov-br .frz{display:inline-block;border:2px solid var(--text);padding:6px 10px;font-weight:700;font-size:13px;margin:0 0 14px}
.gov-br .frz a{text-decoration:underline;text-underline-offset:3px}
.gov-br .cols .scroll table{min-width:0}
.gov-br td.n,.gov-br th.n{text-align:right}
.gov-br h2{margin:20px 0 8px;font-size:17px}
@media (max-width:760px){.gov-br .scroll svg{min-width:560px}.gov-br .grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media print{.gov-br .grid{grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}.gov-br .cols{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
  .gov-br .tile{padding:8px 10px}.gov-br .tile b{font-size:20px}.gov-br .tile span{font-size:10.5px}.gov-br h2{margin:10px 0 5px;font-size:14px}
  .gov-br .bk-ch{font-size:11.5px;line-height:1.4}.gov-br table{font-size:11px}.gov-br td,.gov-br th{padding:3px 5px}.gov-br .foot{margin-top:10px;font-size:10px}
  .gov-br .scroll table{min-width:0}.gov-br svg{max-height:52mm}}
"""


def _n(v) -> str:
    return "–" if v is None else f"{v:,}"


def _day(iso: Optional[str], year: bool = False) -> str:
    return date.fromisoformat(iso[:10]).strftime("%-d %b %Y" if year else "%-d %b") if iso else ""


def _lines_svg(lines: list) -> str:
    """The region in full ink, its peers dashed: it has to read on a black-and-white printer."""
    weeks = sorted({w for ln in lines for w, _v in ln["points"]})
    hi = max(110, max(v for ln in lines for _w, v in ln["points"])) * 1.05
    W, H, ML, MR, MT, MB = 760, 210, 34, 120, 8, 22
    x = lambda w: ML + weeks.index(w) * (W - ML - MR) / max(1, len(weeks) - 1)
    y = lambda v: MT + (H - MT - MB) * (1 - v / hi)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="New roles seen each week, first four weeks = 100">',
           f'<line x1="{ML}" x2="{W - MR}" y1="{y(0):.1f}" y2="{y(0):.1f}" stroke="currentColor" stroke-width="1"/>',
           f'<line x1="{ML}" x2="{W - MR}" y1="{y(100):.1f}" y2="{y(100):.1f}" stroke="currentColor" stroke-width=".6" opacity=".45"/>',
           f'<text x="{ML - 6}" y="{y(100) + 4:.1f}" text-anchor="end">100</text><text x="{ML - 6}" y="{y(0) + 4:.1f}" text-anchor="end">0</text>',
           f'<text x="{ML}" y="{H - 6}">{_day(weeks[0])}</text><text x="{W - MR}" y="{H - 6}" text-anchor="end">{_day(weeks[-1])}</text>']
    ends = []
    for i, ln in enumerate(lines):
        d = " ".join(f"{'M' if j == 0 else 'L'}{x(w):.1f},{y(v):.1f}" for j, (w, v) in enumerate(ln["points"]))
        style = 'stroke-width="3"' if ln.get("home") else f'stroke-width="1.6" stroke-dasharray="{("6 3", "2 3", "9 3 2 3")[(i - 1) % 3]}" opacity=".75"'
        out.append(f'<path d="{d}" fill="none" stroke="currentColor" {style}/>')
        ends.append([y(ln["points"][-1][1]), ln["region"], ln.get("home")])
    ends.sort()
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 13)
    for yy, name, home in ends:
        out.append(f'<text x="{W - MR + 8}" y="{yy + 4:.1f}"{" font-weight=" + chr(34) + "800" + chr(34) if home else ""}>{E(name[:17])}</text>')
    return "".join(out) + "</svg>"


def _then_now(name: str, before, after, change) -> str:
    return f"<b>{E(name)}</b>: {_n(before)} to {_n(after)} roles at the same employers" + \
        (f' <span class="n{_cls(change)}">({100 * change:+.1f}%)</span>' if change is not None else "") + "."


def render_gov(brief: dict, d: dict) -> str:
    spec, frozen = brief["spec"], brief.get("frozen_at")
    if not d.get("ok"):
        return ('<div class="brief gov-br" data-brief="gov"><h1>' + E(spec["title"]) + '</h1><p class="sub">The figures are being '
                'read. Reload this page in a minute.</p></div>')
    on, ch, ok = _day(d["as_of"], True), d.get("change") or {}, d["shares_ok"]
    span = f"{_day(ch.get('since'))} to {_day(ch.get('as_of'))}" if ch.get("since") else ""
    not_by = ch.get("filters_not_applied") or []
    if ok and ch.get("change") is not None:
        c_big, c_sub = f"{100 * ch['change']:+.1f}%", f"{_n(ch['before'])} to {_n(ch['after'])} roles at the same employers, {span}" + \
            (", all levels" if "level" in not_by else "")
    else:
        c_big, c_sub = "–", GOV_WITHHELD.get(ch.get("withheld") or "", "no daily record yet")
    what = "advertised roles we read"
    known = (d["foreign_known"] or 0) >= MIN_HQ_KNOWN
    unseen = ch.get("withheld") == "place_unreadable" and not ch.get("before") and not ch.get("after")      # a small town
    tiles = [("Advertised roles", _n(d["total"]), f"{what}, {on}"), ("30-day change", c_big, f"{c_sub}. {what.capitalize()}."),
             ("Employers hiring", _n(d["employers"]), f"with {what}, {on}"),
             ("At foreign employers", _share(d["foreign_share"]) if ok and known else "–",
              f"of {what}, {on}, where headquarters is on record ({_share(d['foreign_known'])})" if ok and known else
              f"headquarters is on record for only {_share(d['foreign_known'])} of these roles" if ok else "too few roles to give a share")]
    grid = "".join(f'<div class="tile"><span class="h">{E(a)}</span><b>{E(b)}</b><span>{E(c)}</span></div>' for a, b, c in tiles)
    who = {"thin": "Few independent employers stand behind this region, so the page gives counts and names, no shares and no trend.",
           "too_few": f"Only {_n(d['total'])} roles. Too few to sum up: read the postings themselves."}.get(d["grade"], "")
    changes = []
    if ch.get("before") is not None and ok and not unseen:
        changes.append(_then_now(d["region"], ch["before"], ch["after"], ch.get("change")))
    changes += [f"<b>{E(e['company'])}</b> arrived: 0 to {_n(e['roles'])} roles here, first seen {_day(e['first_seen'])}." for e in d["arrived"][:2]]
    changes += [f"<b>{E(e['company'])}</b> went quiet: {_n(e['before'])} to 0 roles here, none seen since {_day(e['last_seen'])}." for e in d["quiet"][:2]]
    ch_html = f'<ul class="bk-ch">{"".join(f"<li>{c}</li>" for c in changes[:5])}</ul>' if changes else \
        '<p class="empty">Our daily record does not name places this small, so it cannot say who arrived or went quiet.</p>' if unseen else \
        f'<p class="empty">No employer arrived or went quiet{" between " + span.replace(" to ", " and ") if span else ""}.</p>'
    if d["absent"]:
        side_h = f"Hiring in the peer regions, no roles seen here ({_n(d['absent_total'])} in all)"
        side = "".join(f'<tr><td>{E(e["company"])}</td><td class="n">{_n(e["peer_roles"])}</td></tr>' for e in d["absent"])
        side_t = f'<table><thead><tr><th>Employer</th><th class="n">Roles in peers</th></tr></thead><tbody>{side}</tbody></table>'
    else:
        side_h = "Largest employers"
        side = "".join(f'<tr><td>{E(e["company"])}</td><td class="n">{_n(e["roles"])}</td></tr>' for e in d["top_employers"])
        side_t = f'<table><thead><tr><th>Employer</th><th class="n">Roles</th></tr></thead><tbody>{side}</tbody></table>'
    peers = ""
    if d["peers"]:
        rows = [dict(region=d["region"], total=d["total"], employers=d["employers"], before=ch.get("before"), after=ch.get("after"),
                     change=ch.get("change") if ok else None, home=True)] + d["peers"]
        peers = ('<h2>Beside its peers</h2><div class="scroll"><table><thead><tr><th>Region</th><th class="n">Advertised roles</th><th class="n">Employers</th>'
                 '<th class="n">Same employers, 30 days</th><th class="n">Change</th></tr></thead><tbody>' + "".join(
                     f'<tr><td>{"<b>" if p.get("home") else ""}{E(p["region"])}{"</b>" if p.get("home") else ""}</td><td class="n">{_n(p["total"])}</td>'
                     f'<td class="n">{_n(p["employers"])}</td><td class="n">{_n(p["before"])} to {_n(p["after"])}</td>'
                     f'<td class="n{_cls(p["change"])}">{"not given" if p["change"] is None else "%+.1f%%" % (100 * p["change"])}</td></tr>' for p in rows) +
                 '</tbody></table></div>')
    chart = ""
    if ok:
        chart = "<h2>New roles seen each week, first four weeks = 100</h2>" + (
            f'<div class="scroll">{_lines_svg(d["lines"])}</div>' if d["lines"] else '<p class="empty">Too few weekly roles to draw a line.</p>')
    flt = [", ".join(s.title() for s in d["sectors"]), ", ".join({"entry": "entry level", "mid": "mid level", "experienced": "experienced"}[v] for v in d["levels"])]
    flt = "; ".join(x for x in flt if x)
    top = (f'<p class="frz">Figures of {on}, kept as they were.' + (f' <a href="/brief/gov/{E(brief["live_slug"])}">See today\'s version</a>' if brief.get("live_slug") else "") + "</p>") if frozen else ""
    basis = [f"{_n(d['total'])} roles", f"{_n(d['employers'])} employers"] + ([f"largest employer {_share(d['top_employer_share'])}"] if ok else []) + \
        ([f"sector known for {_share(d['sector_known_share'])}"] if d["sector_known_share"] is not None and ok else []) + ([f"read since {_day(d['read_since'], True)}"] if d["read_since"] else [])
    return (f'<div class="brief gov-br" data-brief="gov"><div class="head"><div><div class="k">Regional brief</div><h1>{E(spec["title"])}</h1>'
            f'<p class="sub">{E(d["region"])}{" · " + E(flt) if flt else ""} · {on}</p></div><div class="acts"><button type="button" onclick="window.print()">Save as PDF</button></div></div>'
            f'{top}{f"<p class=thin>{E(who)}</p>" if who else ""}{"<p class=sub>" + E(spec["note"]) + "</p>" if spec.get("note") else ""}<div class="grid">{grid}</div>{chart}'
            f'<div class="cols"><div><h2>What changed in 30 days</h2>{ch_html}</div><div><h2>{E(side_h)}</h2><div class="scroll">{side_t}</div></div></div>{peers}'
            f'<p class="foot"><b>What this rests on:</b> {E(" · ".join(basis))}. Advertised roles we read on employers\' own careers pages; not vacancies, hires or jobs created, and '
            'not a count of the labour market. Changes compare the same employers on both days and leave out boards new to us; "no roles seen" means none on the boards we read. '
            'Source: Employed by Guaq AI, jobs.guaqai.me.</p></div>')


def css_for(kind: str) -> str:
    return GOV_CSS if kind == "gov" else PAGE_CSS


def render(brief: dict, fetch: Fetch, today: Optional[date] = None) -> tuple:
    """(title, description, body) for the site shell."""
    if brief["kind"] == "gov":        # a frozen brief is drawn from its own row and never asks the index
        body = render_gov(brief, brief.get("snapshot") or gov_data(fetch, brief["spec"]))
        return brief["spec"]["title"] + " · Employed brief", "Advertised roles in one region, from employers' own careers pages.", body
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
    ap.add_argument("--region", default="", help="gov: state:in-ka,city:hosur")
    ap.add_argument("--sector", default="")
    ap.add_argument("--level", default="")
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
