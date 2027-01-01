"""/now: the no-onboarding landing for people who tap a link in Instagram (reel, story, DM, bio).

They arrive on a phone, inside an app's browser, from a video. So the page asks nothing: it
takes the city and country the edge reports, lists fresh early-career roles near them, and
every Apply goes straight to the employer with no account. When the nearest match is thin the
search widens step by step (city, country, remote, then beyond), each step under its own
heading, so the page never shows fewer than MIN_ROLES while the index has them.

Device and operating system say nothing about which jobs suit someone, so only location (and
the one-tap field chips) changes what is listed.
"""
from __future__ import annotations

import html
import logging
import os
import re
from datetime import datetime, timezone

import job_hubs
import taxonomy

log = logging.getLogger("job_scraper.instant_feed")
# Sending "/" visitors here is off until the owner has tried the page: NOW_REDIRECT=1 turns it on.
REDIRECT_ON = os.getenv("NOW_REDIRECT", "") == "1"
MIN_ROLES = 10          # keep widening until there are at least this many
WANT_ROLES = 20         # stop adding steps once there are this many
PER_COMPANY = 3
STATEMENT_TIMEOUT_MS = 4000

# chip slug -> (label, category path)
FIELDS = {
    "software": ("Software", "engineering/software"),
    "data": ("Data & AI", "data_ai"),
    "design": ("Design", "design"),
    "business": ("Sales & marketing", "business"),
    "finance": ("Finance", "finance"),
    "operations": ("Operations", "operations"),
    "hr": ("HR", "people"),
    "core": ("Core engineering", "engineering/core_eng"),
    "health": ("Healthcare", "healthcare"),
}
EARLY = ("internship", "new_grad", "junior")
# Cloudflare sends ISO codes; the index calls the United Kingdom "uk".
_ISO_ALIASES = {"gb": "uk"}
_CITY_RE = re.compile(r"^[^\W\d_][\w .'-]{1,48}$")

_COLS = ("id, title, company, location, work_arrangement, role_type, "
         "scraped_at, COALESCE(last_seen_at, scraped_at)")


def visitor(country_header: str, city_header: str) -> tuple[str | None, str | None]:
    """(country scope, city name) from the edge's headers; None for whatever is unknown."""
    cc = (country_header or "").strip().lower()
    scope = taxonomy.COUNTRY_TO_SCOPE.get(_ISO_ALIASES.get(cc, cc))
    city = (city_header or "").strip()
    try:
        city = city.encode("latin-1").decode("utf-8")    # headers arrive as latin-1 bytes
    except (UnicodeDecodeError, UnicodeEncodeError):
        pass
    return scope, (city if scope and _CITY_RE.match(city) else None)


def params(query: dict) -> tuple[str, bool]:
    """(field slug or "", early career only) from a parsed query string."""
    field = (query.get("field", [""])[0] or "").lower()
    return (field if field in FIELDS else ""), (query.get("level", [""])[0] or "") != "any"


def country_name(scope: str | None) -> str:
    return job_hubs.PLACES[scope][1] if scope in job_hubs.PLACES else ""


STEP_ROWS = 120          # read per step: enough to fill the page after repeats and one employer's flood are dropped


def _city_patterns(city: str) -> list:
    low = city.lower()
    names = {low}
    for group in taxonomy.CITY_ALIASES.values():
        if low in group:
            names.update(group)
    return [f"%{n}%" for n in sorted(names)]


def steps(scope: str | None, city: str | None, field: str, early: bool) -> list:
    """(heading, always, conditions, parameters, the same in words for live_query.place_rows) from the nearest match to the widest. A step
    with always=False only runs while the page is still short of MIN_ROLES."""
    place = country_name(scope)
    label = FIELDS[field][0] if field else ""
    lvl = [("role_type IN %s", [EARLY], {"levels": EARLY})] if early else []
    cat = []
    if field:
        path = FIELDS[field][1]
        cat = [("(category_path = %s OR category_path LIKE %s)", [path, path + "/%"], {"category": path})]
    here = []
    if scope:
        here = [("(location_scope = %s OR (location_scope = 'multiple' AND location_scopes @> ARRAY[%s]))",
                 [scope, scope], {"scope": scope})]
    remote = [("location_scope = 'remote'", [], {"own_scope": "remote"})]

    def step(heading, always, *groups):
        conds = [c for g in groups for c, _p, _w in g]
        prm = [p for g in groups for _c, ps, _w in g for p in ps]
        return heading, always, conds, prm, {k: v for g in groups for _c, _p, w in g for k, v in w.items()}

    out = []
    if scope and city:
        out.append(step(f"In {city}", True, here, lvl, cat,
                        [("location ILIKE ANY(%s)", [_city_patterns(city)], {"places": [p.strip("%") for p in _city_patterns(city)]})]))
    if scope:
        heading = f"Elsewhere in {place}" if city else f"In {place}"
        out.append(step(heading if place else "Near you", True, here, lvl, cat))
    out.append(step("Remote", True, remote, lvl, cat))
    if field and scope:
        out.append(step(f"Outside {label}, in {place}", False, here, lvl))
    if early:
        if scope:
            out.append(step(f"More experience asked, in {place}", False, here, cat))
    out.append(step("Newest elsewhere (check the location)", False, lvl, cat))
    out.append(step("Newest elsewhere (check the location)", False, []))
    return out


def fetch(cur, scope: str | None, city: str | None, field: str, early: bool, ix=None) -> list:
    """[(heading, [row, ...]), ...], newest first within a step, no role or employer flood twice. With the feed index
    (`ix`) the roles are chosen in memory and read by id: a reel lands here, and each place was a walk over every role."""
    cur.execute("SET LOCAL statement_timeout = %s", (f"{STATEMENT_TIMEOUT_MS}ms",))
    seen_ids, seen_titles, per_company, sections, total, slow = set(), set(), {}, [], 0, 0
    for heading, always, conds, prm, what in steps(scope, city, field, early):
        if total >= WANT_ROLES or (not always and total >= MIN_ROLES):
            break
        where = " AND ".join([job_hubs.LIVE_DIRECT] + conds)
        if ix is not None:
            import live_query
            ids = live_query.newest_of(ix, live_query.place_rows(ix, **what), STEP_ROWS)
            if not ids:
                continue
            where, prm = "is_active AND id = ANY(%s)", [ids]
        cur.execute("SAVEPOINT step")
        try:
            cur.execute(f"SELECT {_COLS} FROM jobs_now WHERE {where} ORDER BY scraped_at DESC, id DESC LIMIT {STEP_ROWS}",
                        prm)
        except Exception as e:  # noqa: BLE001 - one slow step costs its own section, never the page
            cur.execute("ROLLBACK TO SAVEPOINT step")
            log.warning("/now skipped a step for %s: %s", scope, type(e).__name__)
            slow += 1
            if slow > 1:
                break           # the database is struggling: show what there is
            continue
        picked = []
        for row in cur.fetchall():
            jid, title, company = row[0], (row[1] or "").strip().lower(), (row[2] or "").strip().lower()
            if jid in seen_ids or (company, title) in seen_titles or per_company.get(company, 0) >= PER_COMPANY:
                continue
            seen_ids.add(jid)
            seen_titles.add((company, title))
            per_company[company] = per_company.get(company, 0) + 1
            picked.append(row)
            total += 1
            if total >= WANT_ROLES:
                break
        if picked:
            if sections and sections[-1][0] == heading:
                sections[-1][1].extend(picked)
            else:
                sections.append((heading, picked))
    if slow and not sections:
        raise TimeoutError("no step answered")      # not an empty place: the caller must not keep this answer
    return sections


def _e(s) -> str:
    return html.escape(str(s or ""), quote=True)


def _ago(when, now: datetime) -> str:
    if not hasattr(when, "tzinfo"):
        return ""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    mins = max(0, int((now - when).total_seconds() // 60))
    if mins < 60:
        return "just now"
    if mins < 1440:
        return f"{mins // 60}h ago"
    return f"{mins // 1440}d ago"


def _card(row, now: datetime) -> str:
    jid, title, company, location, arrangement, level, first_seen, checked = row
    tags = []
    if level == "internship":
        tags.append("Internship")
    elif level == "new_grad":
        tags.append("Entry level")
    if arrangement in ("remote", "hybrid"):
        tags.append(arrangement.title())
    listed, ago = _ago(first_seen, now), _ago(checked, now)
    if listed:
        tags.append(f"Listed {listed}")
    if ago:
        tags.append(f"Checked {ago}")
    return (f'<li class="now-card"><div class="now-txt"><h3>{_e(title)}</h3>'
            f'<p>{_e(company)}{" · " + _e(location) if location else ""}</p>'
            f'<p class="now-tags">{" · ".join(_e(t) for t in tags)}</p></div>'
            f'<a class="btn primary now-apply" href="/go/{int(jid)}?s=instant" rel="nofollow noopener" '
            f'target="_blank" data-cta="apply" data-placement="now">Apply<span class="now-sr"> to {_e(title)} at {_e(company)}</span></a></li>')


def _href(field: str, early: bool, carried: str) -> str:
    parts = ([f"field={field}"] if field else []) + ([] if early else ["level=any"])
    if carried:
        parts.append(carried)
    return "/now" + ("?" + "&".join(parts) if parts else "")


CSS = """
.now{max-width:680px;margin:0 auto;padding:0 0 96px}
.now h1{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(28px,8vw,40px);line-height:1.08;margin:8px 0}
.now .now-lede{margin:0 0 16px;font-size:16px}
.now-chips{display:flex;gap:8px;overflow-x:auto;padding:2px 0 10px;scrollbar-width:none}
.now-chips a{flex:none;display:inline-flex;align-items:center;min-height:40px;padding:0 14px;border:2px solid var(--line,#14110F);border-radius:999px;text-decoration:none;color:var(--text);font-weight:600;font-size:14px;white-space:nowrap}
.now-chips a[aria-current="true"]{background:var(--text);color:var(--bg)}
.now h2{font-size:14px;text-transform:uppercase;letter-spacing:.06em;margin:22px 0 8px}
.now ol{list-style:none;margin:0;padding:0;display:grid;gap:10px}
.now-card{display:flex;gap:12px;align-items:center;border:2px solid var(--line,#14110F);border-radius:14px;padding:14px;background:var(--surface,transparent)}
.now-txt{flex:1;min-width:0}
.now-card h3{font-size:16px;line-height:1.3;margin:0 0 4px;overflow-wrap:anywhere}
.now-card p{margin:0;font-size:14px;line-height:1.4;overflow-wrap:anywhere}
.now-card .now-tags{font-size:12px;opacity:.75;margin-top:4px}
.now-apply{flex:none;min-height:44px;display:inline-flex;align-items:center}
.now-sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.now-more{margin-top:28px;text-align:center}
.now-more p{margin:8px 0 0;font-size:14px}
.now-bar{position:fixed;left:0;right:0;bottom:0;padding:10px 16px calc(10px + env(safe-area-inset-bottom));background:var(--bg);border-top:2px solid var(--line,#14110F);z-index:20;text-align:center}
body:has(#guaq-consent) .now-bar{display:none}
.now-bar .btn{display:flex;justify-content:center;min-height:48px;align-items:center;max-width:648px;margin:0 auto}
"""


def render(sections: list, scope: str | None, city: str | None, field: str, early: bool,
           base: str, carried: str = "", now: datetime | None = None) -> dict:
    """The page as job hubs hand it to the shell. `carried` is the cleaned UTM and intent query
    of the link the person tapped, kept on the chips and the sign-up link."""
    now = now or datetime.now(timezone.utc)
    place = country_name(scope)
    where = f"near {city}" if city else (f"in {place}" if place else "open now")
    # The headline only claims "near" or "in" when the first roles listed really are there.
    first = sections[0][0] if sections else ""
    if city and first != f"In {city}":
        where = f"in {place}" if place else "open now"
    if first == "Remote":
        where = "you can do remotely"
    what = "Fresh early-career jobs" if early else "Fresh jobs"
    n = sum(len(rows) for _h, rows in sections)
    chips = [("", "All")] + [(slug, label) for slug, (label, _p) in FIELDS.items()]
    current = ' aria-current="true"'
    chip_html = "".join(
        f'<a href="{_e(_href(slug, early, carried))}" data-cta="field" data-placement="now"{current if slug == field else ""}>'
        f'{_e(label)}</a>' for slug, label in chips)
    level_html = (f'<a href="{_e(_href(field, not early, carried))}" data-cta="level" data-placement="now">'
                  f'{"Show experienced roles too" if early else "Only early-career roles"}</a>')
    feed = "/feed?" + "&".join(([f"place={job_hubs.PLACES[scope][0]}"] if scope in job_hubs.PLACES else [])
                               + (["level=entry"] if early else []) + ([carried] if carried else []))
    feed = feed.rstrip("?")
    body = [f'<style>{CSS}</style><div class="now">',
            f'<h1>{what} {_e(where)}</h1>',
            f'<p class="now-lede">{n} {"role" if n == 1 else "roles"} from employers\' own career pages. '
            'Tap Apply. No account needed.</p>',
            f'<nav class="now-chips" aria-label="Field">{chip_html}</nav>',
            f'<span id="hubMeta" data-type="now" data-roles="{n}" hidden></span>']
    for heading, rows in sections:
        body.append(f'<h2>{_e(heading)}</h2><ol>{"".join(_card(r, now) for r in rows)}</ol>')
    if not sections:
        body.append('<p>We could not load roles just now. <a href="/jobs">Browse jobs by country</a>.</p>')
    body.append(f'<div class="now-more"><p>{level_html}</p>'
                f'<p><a href="/?full=1">What is Employed?</a></p></div></div>')
    body.append(f'<div class="now-bar"><a class="btn primary" href="{_e(feed)}" data-cta="free" data-placement="now_bar">'
                f'Get new ones like these</a></div>')
    title = job_hubs.fit_title(f"{what} {where}", what)
    return {"title": title,
            "description": job_hubs.fit_description(
                f"{what} {where}, read from employers' own career pages.", "Apply without an account."),
            "canonical": f"{base}/now", "jsonld": [], "body": "".join(body),
            # What is listed depends on where the visitor is, so there is no one page to index.
            "head_extra": '<meta name="robots" content="noindex, follow">'}


def wants_now(query: dict, user_agent: str, referer: str, cookie: str, is_reel) -> bool:
    """Whether a visit to "/" should open /now: signed-out, from a short video or Instagram,
    with no deeper intent of its own. `is_reel` is links.is_reel."""
    flat = {k: (v[0] if v else "") for k, v in query.items()}
    if flat.get("full") or flat.get("view") or flat.get("ref") or flat.get("plans"):
        return False
    if re.search(r"(?:^|;)\s*(?:__session[^=]*=[^;\s]|__client_uat[^=]*=[1-9])", cookie or ""):
        return False
    if is_reel(flat):
        return True
    if flat.get("utm_source") or flat.get("utm_medium"):
        return False
    ref = re.match(r"https?://(?:l\.|www\.)?instagram\.com(?:[/?]|$)", referer or "")
    return bool(ref) or " Instagram " in (user_agent or "")
