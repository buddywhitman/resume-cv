"""Public, server-rendered job-market pages: /jobs, /jobs/<place>, /jobs/<place>/<field>,
/jobs/visa-sponsorship/<place>, /jobs/visa-sponsorship/<place>/<field>, /jobs/entry-level/<place>, /jobs/at/<employer>.

Why these exist: the index holds ~480k live roles, and none of them was reachable by a
search engine or an AI answer engine. The sitemap listed 13 URLs. Someone asking "nursing
jobs in the UK that sponsor visas" got cited sources listing real roles, and none were ours.

What a hub is, and why it isn't a doorway page: every number on it is computed from the
live index at render time (role count, employers, how many roles STATE sponsorship, how
many are remote, entry-level, show pay), the FAQ answers come from those numbers, and the
listing is the newest roles with a direct link to the employer's own application page.
Only direct-from-employer rows count (no aggregator re-posts), and a hub exists only when
it has enough roles to say something (HUB_MIN_*). An estimated value is never presented
as a stated one: sponsorship hubs list only roles whose posting says so.

No per-job pages, deliberately: descriptions are not stored, so a page per role would be
thin, and Google's JobPosting markup requires the full description.
"""
from __future__ import annotations

import datetime
import html
import json
import logging
import re
import threading
import time
from collections import OrderedDict

import links
import taxonomy

# A page exists while its place, field or employer has one live role, so an address Google knows does not turn
# into a 404 when a few postings close (444 had, 2026-12-26). With none today it sends the visitor to its parent.
# Pages with fewer than HUB_LIST_MIN roles are served and may be indexed, but are not put forward in the sitemap.
HUB_MIN = 1
HUB_LIST_MIN = 5
# Enough to show the page is real and current, and to be cited; the full, filtered list is the product.
LISTING_SIZE = 25
INDEX_TTL_S = 6 * 3600
PAGE_TTL_S = 3600

# Direct-from-employer, live. Aggregator re-posts are a lower-trust copy of a role we
# usually also hold directly, so they never count toward a public number.
LIVE_DIRECT = "is_active AND is_aggregator IS NOT TRUE"


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


# --- places -----------------------------------------------------------------------------
def _places() -> dict:
    """location_scope -> (slug, display name)."""
    out = {"remote": ("remote", "Remote")}
    for scope, code in taxonomy.SCOPE_TO_COUNTRY.items():
        name = taxonomy.COUNTRY_NAME.get(code)
        if name and scope not in out:
            out[scope] = (slugify(name), name)
    return out


PLACES = _places()
PLACE_BY_SLUG = {slug: scope for scope, (slug, _n) in PLACES.items()}


# --- fields -----------------------------------------------------------------------------
# Depth-3 specialties that get their own worldwide hub (/jobs/<slug>) and country cells.
# A shareable link to one specialty ("every geospatial role we hold") needs a stable URL; the
# depth-1/2 hubs are too coarse for it. Slug is fixed so the link survives a rename.
TOPICS = {"engineering/core_eng/geospatial": "geospatial-gis-surveying"}

# Employer-set topics: a hub for every role at a curated list of firms, whichever category the
# role is tagged in (a quant developer at Citadel is "engineering", not "finance"). `firms` match
# at any category; `scoped` firms (universal banks, Big 4, MBB) only count in `scope_cats`, so a
# bank's facilities or retail roles do not drown the hub. `cats` count at any employer.
SETS = {
    "set:high-finance": {
        "slug": "high-finance", "name": "High finance and consulting",
        "cats": ["finance/ib", "finance/markets", "finance/pe_vc", "finance/research_fin"],
        "firms": r"^(jane street|point72|imc( trading)?|drw|tower research|jump trading|squarepoint|hudson river|"
                 r"worldquant|schonfeld|man group|flow traders|virtu|aqr|quadeye|graviton|nk securities|alphagrep|"
                 r"bridgewater|de shaw|d\. ?e\. shaw|quantbox|exodus ?point|susquehanna|optiver|millennium management|"
                 r"citadel|two sigma|xtx|akuna|blackstone|carlyle|kkr|apollo global|tpg|general atlantic|warburg|"
                 r"bain capital|lazard|evercore|moelis|pjt|centerview|houlihan|jefferies|rothschild|alliancebernstein|"
                 r"estee advisors|traders cafe|maverick trading)\y",
        "scoped": r"^(jpmorgan|goldman sachs|morgan stanley|nomura|bank of america|barclays|ubs|deutsche bank|citi(group|bank)?|"
                  r"credit suisse|wells fargo|hsbc|blackrock|mckinsey|boston consulting|bain & company|deloitte|pwc|"
                  r"pricewaterhousecoopers|ernst & young|ey|kpmg|oliver wyman|roland berger|kearney|a\.t\. kearney|"
                  r"fti consulting|alvarez)\y",
        "scope_cats": ["finance", "business/consulting", "business/bd_strategy", "product/biz_analysis", "data_ai/research"],
    },
    "set:new-grad": {
        "slug": "new-grad", "name": "New grad", "cats": [], "firms": "", "scoped": "", "scope_cats": [],
        "sql": "role_type = 'new_grad'",
    },
    "set:big-law": {
        "slug": "big-law", "name": "Big law", "cats": [],
        "firms": r"^(kirkland|skadden|latham|clifford chance|linklaters|freshfields|a&o shearman|allen (&|and) overy|"
                 r"gibson,? dunn|dla piper|baker mckenzie|white & case|sullivan & cromwell|cravath|davis polk|"
                 r"paul,? weiss|simpson thacher|sidley|weil,? gotshal|cooley|wilson sonsini|hogan lovells|norton rose|"
                 r"herbert smith|slaughter and may|cyril amarchand|khaitan|trilegal|shardul|j\. sagar|luthra|akin|"
                 r"ropes & gray|jones day|mayer brown|morgan,? lewis|orrick|covington|debevoise|cleary gottlieb|"
                 r"milbank|proskauer|o'melveny|quinn emanuel|king & spalding|shearman|paul hastings|davis wright)\y",
        "scoped": "", "scope_cats": [],
    },
}


def set_where(path: str) -> tuple[str, list]:
    """SQL condition + params for an employer-set topic."""
    c = SETS[path]
    if c.get("sql"):
        return "(" + c["sql"] + ")", []
    parts, params = [], []
    if c["cats"]:
        parts.append("category_path = ANY(%s)")
        params.append(c["cats"])
    parts.append("company ~* %s")
    params.append(c["firms"])
    if c["scoped"]:
        like = " OR ".join(["category_path = %s OR category_path LIKE %s"] * len(c["scope_cats"]))
        parts.append(f"(company ~* %s AND ({like}))")
        params.append(c["scoped"])
        for k in c["scope_cats"]:
            params += [k, k + "/%"]
    return "(" + " OR ".join(parts) + ")", params


def _fields() -> dict:
    """category path (depth 1 and 2, plus TOPICS) -> (slug, display name). Readable slugs from
    the name; the path's own slug only where two names would collide."""
    out, used = {}, set()
    for path, node in taxonomy.CATEGORY_INDEX.items():
        if node.get("depth") not in (1, 2) and path not in TOPICS:
            continue
        slug = TOPICS.get(path) or slugify(node["name"])
        if slug in used or slug in PLACE_BY_SLUG:
            slug = slugify(path)
        used.add(slug)
        out[path] = (slug, node["name"])
    for path, c in SETS.items():
        out[path] = (c["slug"], c["name"])
    return out


FIELDS = _fields()


def _cta_link(spec: dict) -> str:
    """The hub's sign-up link: search attribution plus the hub's own intent (D3, #445), so the
    first feed after sign-up opens on this page's place, field and level."""
    q = links.intent_query(spec, PLACES, FIELDS)
    return "/?utm_source=seo&utm_medium=hub&utm_campaign=jobs" + ("&" + q if q else "")
FIELD_BY_SLUG = {slug: path for path, (slug, _n) in FIELDS.items()}
TOPIC_BY_SLUG = {**{slug: path for path, slug in TOPICS.items()}, **{c["slug"]: p for p, c in SETS.items()}}
SPECIAL = {"visa-sponsorship": "Visa-sponsored", "entry-level": "Entry-level"}


# --- the index (hourly, off the request path) ---------------------------------------------
_INDEX: dict = {"data": None, "at": 0.0}
_index_lock = threading.Lock()

INDEX_SQL = f"""
SELECT sc, split_part(category_path, '/', 1),
       split_part(category_path, '/', 1) || '/' || split_part(category_path, '/', 2),
       category_path,
       COUNT(*),
       COUNT(*) FILTER (WHERE visa_supported IS TRUE),
       COUNT(*) FILTER (WHERE role_type IN ('internship', 'new_grad')),
       MAX(COALESCE(last_seen_at, scraped_at))
FROM jobs_now, unnest(CASE WHEN cardinality(location_scopes) > 0 THEN location_scopes
                       ELSE ARRAY[location_scope] END) AS sc
WHERE {LIVE_DIRECT} AND category_path IS NOT NULL
  AND sc IS NOT NULL AND sc NOT IN ('unspecified', 'multiple', '')
GROUP BY 1, 2, 3, 4
"""


def build_index(cur) -> dict:
    cur.execute(INDEX_SQL)
    place, cell, visa, entry, fresh, vcell = {}, {}, {}, {}, {}, {}
    for sc, root, l2, l3, n, n_visa, n_entry, seen in cur.fetchall():
        if sc not in PLACES:
            continue
        place[sc] = place.get(sc, 0) + n
        visa[sc] = visa.get(sc, 0) + n_visa
        entry[sc] = entry.get(sc, 0) + n_entry
        if seen and (sc not in fresh or seen > fresh[sc]):
            fresh[sc] = seen
        for path in (root, l2, l3):
            if path in FIELDS:
                cell[(sc, path)] = cell.get((sc, path), 0) + n
                if n_visa:
                    vcell[(sc, path)] = vcell.get((sc, path), 0) + n_visa
    cur.execute(f"SELECT category_path, COUNT(*) FROM jobs WHERE {LIVE_DIRECT} "
                "AND category_path = ANY(%s) GROUP BY 1", (list(TOPICS),))
    topic = {p: n for p, n in cur.fetchall() if n >= HUB_MIN}
    cur.execute(f"SELECT category_path, COUNT(*) FROM jobs WHERE {LIVE_DIRECT} AND role_type = 'new_grad' "
                "AND category_path IS NOT NULL GROUP BY 1")
    gfield = {}
    for cp, k in cur.fetchall():
        parts = cp.split("/")
        for path in (parts[0], "/".join(parts[:2]), cp):
            if path in FIELDS and path not in SETS:
                gfield[path] = gfield.get(path, 0) + k
    for path in SETS:
        cond, prm = set_where(path)
        cur.execute(f"SELECT COUNT(*) FROM jobs WHERE {LIVE_DIRECT} AND {cond}", prm)
        n = cur.fetchone()[0]
        if n >= HUB_MIN:
            topic[path] = n
        # Country x set cells (/jobs/<country>/<slug>), same scope rule as INDEX_SQL.
        cur.execute(f"""SELECT sc, COUNT(*) FROM jobs,
                   unnest(CASE WHEN cardinality(location_scopes) > 0 THEN location_scopes
                               ELSE ARRAY[location_scope] END) AS sc
                   WHERE {LIVE_DIRECT} AND {cond} AND sc IS NOT NULL
                     AND sc NOT IN ('unspecified', 'multiple', '') GROUP BY 1""", prm)
        for sc, k in cur.fetchall():
            if sc in PLACES:
                cell[(sc, path)] = k
    # Employers (/jobs/at/<slug>): "<employer> jobs" is the commonest job search there is, and
    # the answer is the employer's own board, which is exactly what we hold.
    cur.execute(f"""SELECT company, COUNT(*), MAX(COALESCE(last_seen_at, scraped_at)) FROM jobs_now
                    WHERE {LIVE_DIRECT} AND company IS NOT NULL AND company <> ''
                    GROUP BY 1 HAVING COUNT(*) >= %s""", (HUB_MIN,))
    company = {}
    for name, n, seen in cur.fetchall():
        slug = slugify(name)
        # Two spellings can share a slug; the bigger board keeps it, the other has no page.
        if slug and (slug not in company or n > company[slug]["n"]):
            company[slug] = {"name": name, "n": n, "seen": seen}
    return {
        "company": company,
        "topic": topic,
        "gfield": {f: n for f, n in gfield.items() if n >= HUB_MIN and f.count("/") < 2},
        "place": {s: n for s, n in place.items() if n >= HUB_MIN},
        "cell": {k: n for k, n in cell.items() if n >= HUB_MIN and place.get(k[0], 0) >= HUB_MIN},
        "visa": {s: n for s, n in visa.items() if n >= HUB_MIN},
        # A field's sponsored roles in one place (/jobs/visa-sponsorship/<place>/<field>): "data
        # science jobs with visa sponsorship in Germany" is what a person needing a visa searches.
        "vcell": {k: n for k, n in vcell.items() if n >= HUB_MIN and visa.get(k[0], 0) >= HUB_MIN},
        "entry": {s: n for s, n in entry.items() if n >= HUB_MIN},
        "fresh": fresh,
        "built_at": datetime.datetime.now(datetime.timezone.utc),
    }


# --- IndexNow (Bing, Yandex, Seznam) ------------------------------------------------------
# Bing's index is what ChatGPT search and Copilot answer from, and IndexNow is how a site
# tells it what changed instead of waiting to be recrawled. Hubs change every rebuild, so
# they are submitted at most once a day, from the dashboard itself (no extra cron, no
# extra deployed script). Only the production database submits: staging, CI and local
# runs build the same URLs from different data and must stay quiet.
INDEXNOW_EVERY_S = 23 * 3600
_indexnow = {"at": 0.0}


def _indexnow_enabled() -> bool:
    import os
    dsn = os.getenv("DATABASE_URL", "")
    return (dsn.rstrip("/").endswith("/job_alerts") and os.path.exists("/.dockerenv")
            and not os.getenv("TESTING") and os.getenv("INDEXNOW_DISABLED", "") == "")


def submit_indexnow(index: dict, base: str, key: str, post=None) -> int:
    """POST every hub URL (10k per request). Returns how many were submitted."""
    import urllib.request
    if time.time() - _indexnow["at"] < INDEXNOW_EVERY_S:
        return 0
    _indexnow["at"] = time.time()
    host = base.split("://", 1)[-1].split("/", 1)[0]
    urls = [base + u for u, _m in all_urls(index)]
    sent = 0
    for i in range(0, len(urls), 10000):
        body = json.dumps({"host": host, "key": key, "keyLocation": f"{base}/{key}.txt",
                           "urlList": urls[i:i + 10000]}).encode("utf-8")
        req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body, method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8"})
        try:
            (post or urllib.request.urlopen)(req, timeout=30)
            sent += len(urls[i:i + 10000])
        except Exception:
            pass
    return sent


INDEXNOW_TARGET: dict = {}   # {"base": ..., "key": ...}, set by dashboard.py


def get_index(pool) -> dict | None:
    """The cached index. A stale one is served while a refresh runs in the background, so
    no request (and no crawler) ever waits on the full aggregation."""
    data, age = _INDEX["data"], time.time() - _INDEX["at"]
    if data is not None and age < INDEX_TTL_S:
        return data
    if _index_lock.acquire(blocking=data is None):
        # Re-check under the lock. Callers that queued behind a cold build used to rebuild the
        # whole index again, one after another (each waiter 10-20 s more than the last: 30 s to
        # 150 s per request after every restart on 2026-12-10, starving the feed's connections).
        if _INDEX["data"] is not None and time.time() - _INDEX["at"] < INDEX_TTL_S:
            _index_lock.release()
            return _INDEX["data"]
        def refresh():
            try:
                conn = pool.getconn()
                try:
                    with conn.cursor() as cur:
                        _INDEX["data"], _INDEX["at"] = build_index(cur), time.time()
                    conn.rollback()
                finally:
                    pool.putconn(conn)
                if INDEXNOW_TARGET and _indexnow_enabled():
                    submit_indexnow(_INDEX["data"], INDEXNOW_TARGET["base"], INDEXNOW_TARGET["key"])
            except Exception as e:
                logging.getLogger("job_scraper.dashboard").warning("the list of /jobs pages was not rebuilt: %s", e)
            finally:
                _index_lock.release()
        if data is None:
            refresh()
        else:
            threading.Thread(target=refresh, daemon=True).start()
    return _INDEX["data"]


# --- routing ------------------------------------------------------------------------------
def resolve(path: str, index: dict) -> dict | None:
    """Hub spec for a /jobs path; {"kind": "redirect", "to": url} for one we know that has no live role today;
    None (404) for an address that means nothing."""
    spec = _resolve(path, index)
    if spec is None:
        to = parent(path, index)
        return {"kind": "redirect", "to": to} if to else None
    return spec


def parent(path: str, index: dict) -> str | None:
    """Where an address we know goes while it has no live role: the same place, else the same field."""
    parts = [p for p in path.split("/") if p][1:]
    if len(parts) == 2 and parts[0] == "at" and parts[1] in index.get("company", {}):
        return "/jobs"
    if not 1 <= len(parts) <= 3:
        return None
    head, rest = (parts[0], parts[1:]) if parts[0] in (*SPECIAL, "new-grad") else (None, parts)
    scope = PLACE_BY_SLUG.get(rest[0]) if rest else None
    field = FIELD_BY_SLUG.get(rest[-1]) if rest and (len(rest) == 2 or not scope) else None
    if len(rest) > 2 or (len(rest) == 2 and not (scope and field)) or not (scope or field):
        return None
    ups = []
    if not head and scope and field == "set:new-grad" and (scope, field) in index["cell"]:
        return url_for({"kind": "cell", "scope": scope, "field": field})        # its one address is /jobs/new-grad/<place>
    if head and scope and len(rest) == 2 and scope in index.get("visa", {}):
        ups.append(url_for({"kind": "visa", "scope": scope}))
    if scope and scope in index["place"]:
        ups.append(url_for({"kind": "place", "scope": scope}))
    if field and field in index.get("topic", {}):
        ups.append(url_for({"kind": "topic", "field": field}))
    return next((u for u in ups if u != path.rstrip("/")), "/jobs")         # never to itself


def _resolve(path: str, index: dict) -> dict | None:
    parts = [p for p in path.split("/") if p][1:]   # drop "jobs"
    if not parts:
        return {"kind": "root"}
    if len(parts) == 2 and parts[0] == "at":
        c = index.get("company", {}).get(parts[1])
        return {"kind": "company", "slug": parts[1], "company": c["name"]} if c else None
    if len(parts) == 3 and parts[0] == "visa-sponsorship":
        scope, field = PLACE_BY_SLUG.get(parts[1]), FIELD_BY_SLUG.get(parts[2])
        if scope and field and (scope, field) in index.get("vcell", {}):
            return {"kind": "vfield", "scope": scope, "field": field}
        return None
    if len(parts) == 2 and parts[0] in SPECIAL:
        scope = PLACE_BY_SLUG.get(parts[1])
        key = "visa" if parts[0] == "visa-sponsorship" else "entry"
        if scope and scope in index[key]:
            return {"kind": key, "scope": scope}
        return None
    if len(parts) == 1 and parts[0] in TOPIC_BY_SLUG:
        path_ = TOPIC_BY_SLUG[parts[0]]
        return {"kind": "topic", "field": path_} if path_ in index.get("topic", {}) else None
    if len(parts) == 2 and parts[0] == "new-grad":
        sc = PLACE_BY_SLUG.get(parts[1])
        if sc and (sc, "set:new-grad") in index["cell"]:
            return {"kind": "cell", "scope": sc, "field": "set:new-grad"}
        f = FIELD_BY_SLUG.get(parts[1])
        if f and f in index.get("gfield", {}):
            return {"kind": "gfield", "field": f}
        return None
    scope = PLACE_BY_SLUG.get(parts[0])
    if not scope or scope not in index["place"]:
        return None
    if len(parts) == 1:
        return {"kind": "place", "scope": scope}
    if len(parts) == 2:
        field = FIELD_BY_SLUG.get(parts[1])
        if field != "set:new-grad" and field and (scope, field) in index["cell"]:
            return {"kind": "cell", "scope": scope, "field": field}
    return None


def url_for(spec: dict) -> str:
    k = spec["kind"]
    if k == "root":
        return "/jobs"
    if k == "topic":
        return f"/jobs/{FIELDS[spec['field']][0]}"
    if k == "gfield":
        return f"/jobs/new-grad/{FIELDS[spec['field']][0]}"
    if k == "company":
        return f"/jobs/at/{spec['slug']}"
    place = PLACES[spec["scope"]][0]
    if k == "place":
        return f"/jobs/{place}"
    if k == "cell" and spec["field"] == "set:new-grad":
        return f"/jobs/new-grad/{place}"
    if k == "cell":
        return f"/jobs/{place}/{FIELDS[spec['field']][0]}"
    if k == "vfield":
        return f"/jobs/visa-sponsorship/{place}/{FIELDS[spec['field']][0]}"
    return f"/jobs/{'visa-sponsorship' if k == 'visa' else 'entry-level'}/{place}"


def size(spec: dict, index: dict) -> int:
    k = spec["kind"]
    if k in ("cell", "vfield"):
        return index.get("cell" if k == "cell" else "vcell", {}).get((spec["scope"], spec["field"]), 0)
    if k in ("place", "visa", "entry"):
        return index.get(k, {}).get(spec["scope"], 0)
    if k == "company":
        return index.get("company", {}).get(spec["slug"], {}).get("n", 0)
    if k in ("topic", "gfield"):
        return index.get(k, {}).get(spec["field"], 0)
    return HUB_LIST_MIN


def listed(spec: dict, index: dict) -> bool:
    """Whether the sitemap and IndexNow put a page forward."""
    return size(spec, index) >= HUB_LIST_MIN


def all_urls(index: dict) -> list:
    """(url, lastmod) for every listed hub, for the sitemap and IndexNow."""
    out = [("/jobs", index["built_at"])]
    for sc in index["place"]:
        out.append((url_for({"kind": "place", "scope": sc}), index["fresh"].get(sc)))
    for (sc, field) in index["cell"]:
        if listed({"kind": "cell", "scope": sc, "field": field}, index):
            out.append((url_for({"kind": "cell", "scope": sc, "field": field}), index["fresh"].get(sc)))
    for path_ in index.get("topic", {}):
        out.append((url_for({"kind": "topic", "field": path_}), index["built_at"]))
    for f in index.get("gfield", {}):
        out.append((url_for({"kind": "gfield", "field": f}), index["built_at"]))
    for kind in ("visa", "entry"):
        for sc in index[kind]:
            if listed({"kind": kind, "scope": sc}, index):
                out.append((url_for({"kind": kind, "scope": sc}), index["fresh"].get(sc)))
    for (sc, field) in index.get("vcell", {}):
        if listed({"kind": "vfield", "scope": sc, "field": field}, index):
            out.append((url_for({"kind": "vfield", "scope": sc, "field": field}), index["fresh"].get(sc)))
    for slug, c in index.get("company", {}).items():
        if listed({"kind": "company", "slug": slug}, index):
            out.append((url_for({"kind": "company", "slug": slug}), c["seen"]))
    return out


# --- page data ----------------------------------------------------------------------------
_LISTING_COLS = ("title, company, location, '/go/' || id || '?s=hub' AS apply, scraped_at, work_arrangement, "
                 "visa_supported, salary_min, salary_max, salary_currency, salary_period, role_type")


def _where(spec: dict) -> tuple[str, list]:
    # `location_scope = 'multiple'` arm: lets the planner BitmapOr two scans of the
    # location_scope btree instead of reading the whole table for location_scopes.
    conds, params = [LIVE_DIRECT], []
    if spec.get("company"):
        conds.append("company = %s")
        params.append(spec["company"])
    if spec.get("scope"):
        conds.append("(location_scope = %s OR (location_scope = 'multiple' AND location_scopes @> ARRAY[%s]))")
        params += [spec["scope"], spec["scope"]]
    if spec["kind"] == "gfield":
        conds.append("role_type = 'new_grad'")
    if spec.get("field") in SETS:
        cond, prm = set_where(spec["field"])
        conds.append(cond)
        params += prm
    elif spec.get("field"):
        conds.append("(category_path = %s OR category_path LIKE %s)")
        params += [spec["field"], spec["field"] + "/%"]
    if spec["kind"] in ("visa", "vfield"):
        conds.append("visa_supported IS TRUE")
    if spec["kind"] == "entry":
        conds.append("role_type IN ('internship', 'new_grad')")
    return " AND ".join(conds), params


def page_data(cur, spec: dict, ix=None, listed=None) -> dict:
    """What one page shows. With the feed index (`ix`) the counts and the choice of roles come
    from memory (live_query.py) and only the listed rows are read, by primary key, unless `listed`
    (ListedRows) holds them. Then only an employer's page needs `cur`."""
    if ix is not None:
        import live_query
        out = live_query.hub_data(ix, spec, SETS, LISTING_SIZE)
        if not out["n"]:
            return out
        out["rows"] = read_rows(listed or cur, out.pop("ids"))
        if spec["kind"] == "company":
            out.update(live_query.company_flow(ix, spec["company"], PLACES, FIELDS))
            # The one number the index cannot have: it holds open roles only.
            cur.execute(CLOSED_7D_SQL, (spec["company"],))
            out["closed_7d"] = cur.fetchone()[0] or 0
        return out
    where, params = _where(spec)
    cur.execute(f"""
        SELECT COUNT(*), COUNT(DISTINCT company),
               COUNT(*) FILTER (WHERE visa_supported IS TRUE),
               COUNT(*) FILTER (WHERE visa_supported IS FALSE),
               COUNT(*) FILTER (WHERE work_arrangement = 'remote'
                                  AND NOT 'work_arrangement' = ANY(COALESCE(inferred_signals, '{{}}'))),
               COUNT(*) FILTER (WHERE work_arrangement = 'hybrid'),
               COUNT(*) FILTER (WHERE role_type IN ('internship', 'new_grad')),
               COUNT(*) FILTER (WHERE salary_min IS NOT NULL OR salary_max IS NOT NULL),
               MAX(COALESCE(last_seen_at, scraped_at))
        FROM jobs_now WHERE {where}""", params)
    (n, companies, visa_yes, visa_no, remote, hybrid, entry, paid, seen) = cur.fetchone()
    cur.execute(f"SELECT company, COUNT(*) FROM jobs WHERE {where} GROUP BY 1 ORDER BY 2 DESC LIMIT 8", params)
    top = cur.fetchall()
    cur.execute(f"""
        SELECT {_LISTING_COLS}
        FROM jobs WHERE {where} ORDER BY scraped_at DESC, id DESC LIMIT {LISTING_SIZE}""", params)
    rows = cur.fetchall()
    out = {"n": n, "companies": companies, "visa_yes": visa_yes, "visa_no": visa_no,
           "remote": remote, "hybrid": hybrid, "entry": entry, "paid": paid,
           "seen": seen, "top": top, "rows": rows}
    if spec["kind"] == "company":
        out.update(company_flow(cur, spec["company"]))
    return out


CLOSED_7D_SQL = ("SELECT COUNT(*) FROM jobs WHERE company = %s AND closed_at >= NOW() - INTERVAL '7 days' "
                 "AND is_aggregator IS NOT TRUE")


def company_flow(cur, company: str) -> dict:
    """What an employer's board did this week, and where and in what it is hiring. Opened is
    first seen on the employer's own board; closed is taken down there (docs/liveness.md)."""
    cur.execute(f"""SELECT COUNT(*) FILTER (WHERE scraped_at >= NOW() - INTERVAL '7 days' AND is_active),
                           COUNT(*) FILTER (WHERE closed_at >= NOW() - INTERVAL '7 days')
                    FROM jobs WHERE company = %s AND is_aggregator IS NOT TRUE""", (company,))
    opened, closed = cur.fetchone()
    cur.execute(f"""SELECT sc, COUNT(*) FROM jobs,
                   unnest(CASE WHEN cardinality(location_scopes) > 0 THEN location_scopes
                               ELSE ARRAY[location_scope] END) AS sc
                   WHERE {LIVE_DIRECT} AND company = %s AND sc IS NOT NULL
                     AND sc NOT IN ('unspecified', 'multiple', '') GROUP BY 1 ORDER BY 2 DESC LIMIT 6""", (company,))
    places = [(sc, k) for sc, k in cur.fetchall() if sc in PLACES]
    cur.execute(f"""SELECT split_part(category_path, '/', 1), COUNT(*) FROM jobs
                    WHERE {LIVE_DIRECT} AND company = %s AND category_path IS NOT NULL
                    GROUP BY 1 ORDER BY 2 DESC LIMIT 6""", (company,))
    fields = [(f, k) for f, k in cur.fetchall() if f in FIELDS]
    return {"opened_7d": opened or 0, "closed_7d": closed or 0, "places": places, "fields": fields}


# --- rendering ----------------------------------------------------------------------------
def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _pct(a, b) -> str:
    return f"{round(100 * a / b)}%" if b else "0%"


def subject(spec: dict) -> tuple[str, str]:
    """(what, where) in words: ("Nursing jobs", "the United Kingdom")."""
    k = spec["kind"]
    if k == "topic":
        return f"{FIELDS[spec['field']][1]} jobs", "worldwide"
    if k == "gfield":
        return f"New grad {FIELDS[spec['field']][1]} jobs", "worldwide"
    if k == "company":
        return f"{spec['company']} jobs", ""
    place = PLACES[spec["scope"]][1] if spec.get("scope") else ""
    where = "remote" if spec.get("scope") == "remote" else f"in {place}"
    if k == "cell":
        return f"{FIELDS[spec['field']][1]} jobs", where
    if k == "visa":
        return "Jobs with visa sponsorship", where
    if k == "vfield":
        return f"{FIELDS[spec['field']][1]} jobs with visa sponsorship", where
    if k == "entry":
        return "Entry-level jobs and internships", where
    return "Jobs", where


# Search engines show about 60 characters of a <title> and 155-160 of a meta description;
# Bing Webmaster's Site Scan flags anything longer (and a description under 25). Every
# public page builds both through these two, most specific candidate first.
TITLE_MAX = 60
DESC_MIN, DESC_MAX = 25, 160
TITLE_SUFFIX = " | Employed"


def fit_title(*candidates: str, suffix: str = TITLE_SUFFIX) -> str:
    """The most specific candidate that fits: with the site suffix if there is room, else
    on its own. Only when none fits is the last one cut at a word boundary."""
    for c in candidates:
        if len(c) + len(suffix) <= TITLE_MAX:
            return c + suffix
        if len(c) <= TITLE_MAX:
            return c
    return _clip(candidates[-1], TITLE_MAX)


def fit_description(*sentences: str) -> str:
    """As many leading sentences as fit in DESC_MAX characters (at least the first, cut at a
    word boundary if it alone is too long)."""
    out = ""
    for s in sentences:
        nxt = (out + " " + s).strip()
        if len(nxt) > DESC_MAX:
            break
        out = nxt
    return out or _clip(sentences[0], DESC_MAX)


def _clip(text: str, n: int) -> str:
    if len(text) <= n:
        return text
    cut = text[: n - 1].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + "\u2026"


def _fmt_pay(lo, hi, cur, per) -> str:
    if not (lo or hi):
        return ""
    def f(v):
        return f"{v / 1000:.0f}k" if v and v >= 10000 else (f"{v:,.0f}" if v else "")
    rng = f(lo) if lo and (not hi or hi == lo) else f"{f(lo)}–{f(hi)}" if lo else f(hi)
    return f"{(cur or '').upper()} {rng}{('/' + per) if per else ''}".strip()


LIST_BREAK = 8          # roles shown before the first Pro call to action


def _cta_band(spec: dict, placement: str) -> str:
    """The free sign-up and the Pro plans, side by side. `plans=1` opens the pricing table."""
    link = _cta_link(spec)
    return ('<aside class="hub-band"><p><b>Free shows your top 15 matches, with 10 applications a day.</b> Pro shows every role you\'re '
            'eligible for and tells you when a company you follow posts.</p><p class="hub-band-btns">'
            f'<a class="btn primary" href="{_e(link)}" data-carry data-cta="free" data-placement="{placement}">Start free</a>'
            f'<a class="btn" href="{_e(link + "&plans=1")}" data-carry data-cta="plans" data-placement="{placement}">See Pro plans</a>'
            '</p></aside>')


def _hero(spec: dict, label: str) -> str:
    """The first sign-up button, under the lede: most visitors arrive from search or an AI answer
    on a phone and leave without scrolling to the listing."""
    return (f'<div class="hub-hero"><a class="btn primary" href="{_e(_cta_link(spec))}" data-carry data-cta="free" '
            f'data-placement="top">{_e(label)} →</a>'
            '<p>Filtered by your work authorisation, location and level. Free, no card.</p></div>')


# A phone-width bar that appears once the first button has scrolled away, and a follow-on link under
# the role a visitor has just opened (it opens in a new tab, so this page is still here afterwards).
HUB_NUDGE_JS = """(function(){var h=document.querySelector('.hub-hero'),s=document.querySelector('.hub-sticky');if(!h||!s)return;
if(window.IntersectionObserver)new IntersectionObserver(function(e){s.hidden=e[0].isIntersecting||e[0].boundingClientRect.top>0}).observe(h);
document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('.hub-job a:not(.hub-after)');if(!a)return;
var n=document.querySelector('.hub-after');if(!n){n=s.querySelector('a').cloneNode(true);n.className='hub-after';n.setAttribute('data-placement','after_role');n.textContent='Get more like this, matched to you →'}
a.parentNode.appendChild(n)});})();"""


def _sticky(spec: dict) -> str:
    return (f'<div class="hub-sticky" hidden><a class="btn primary" href="{_e(_cta_link(spec))}" data-carry data-cta="free" '
            f'data-placement="sticky">Show my matches →</a></div><script>{HUB_NUDGE_JS}</script>')


def _listing(items: list, spec: dict) -> str:
    """The role list with a call to action after the first few and another at the end."""
    out = f'<ol class="hub-list">{"".join(items[:LIST_BREAK])}</ol>'
    if len(items) > LIST_BREAK:
        out += (_cta_band(spec, "middle")
                + f'<ol class="hub-list" start="{LIST_BREAK + 1}">{"".join(items[LIST_BREAK:])}</ol>')
    return out + _cta_band(spec, "end")


def analytics_tag(key: str, host: str) -> str:
    """PostHog for the public hub pages: the same loader and consent rule as the app (nothing
    past the tab, and no replay, until the banner is accepted). Empty without a key."""
    if not key:
        return ""
    return ("<script>" + HUB_ANALYTICS_JS.replace("__K__", json.dumps(key)).replace("__H__", json.dumps(host))
            + "</script>")


HUB_ANALYTICS_JS = """(function(){
var K=__K__,H=__H__,q=[],ready=false,ok=false;
try{ok=localStorage.getItem('guaq.consent')==='granted'}catch(e){}
function ev(n,p){if(ready)window.posthog.capture(n,p);else q.push([n,p])}
(function(h,o){var p=h.posthog=h.posthog||[];p._i=[];p.init=function(k,c,n){var s=o.createElement('script');s.type='text/javascript';s.async=true;s.src=c.api_host+'/static/array.js';o.head.appendChild(s);p._i.push([k,c,n]);};})(window,document);
function start(){
  window.posthog.init(K,{api_host:H,ui_host:'https://us.posthog.com',defaults:'2026-05-30',persistence:ok?'localStorage+cookie':'sessionStorage',
    disable_session_recording:!ok,session_recording:{maskAllInputs:true},capture_pageview:true,capture_pageleave:true,
    capture_performance:true,autocapture:{dom_event_allowlist:['click']},
    loaded:function(ph){ready=true;q.forEach(function(e){ph.capture(e[0],e[1])});q=[];
      window.addEventListener('guaq:consent',function(){try{ph.set_config({persistence:'localStorage+cookie',disable_session_recording:false});ph.startSessionRecording()}catch(e){}})}});
}
function page(){var m=document.getElementById('hubMeta');return{hub_path:location.pathname.slice(0,120),hub_type:m?m.dataset.type:'other',open_roles:m?+m.dataset.roles||0:0}}
function ready_(){
  document.addEventListener('click',function(e){
    var a=e.target.closest&&e.target.closest('a');if(!a)return;var p=page();
    if(a.dataset.cta){p.cta=a.dataset.cta;p.placement=a.dataset.placement||'';ev('hub_cta_clicked',p)}
    else if(a.closest('.hub-job')){ev('hub_role_clicked',p)}
  },true);
}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready_);else ready_();
if(window.requestIdleCallback)window.requestIdleCallback(start,{timeout:4000});else setTimeout(start,1500);
})();"""


def render(spec: dict, data: dict, index: dict, base: str) -> dict:
    """Title, description, canonical URL, body HTML and JSON-LD for one hub."""
    return (render_company if spec["kind"] == "company" else _render_place)(spec, data, index, base)


def low(what: str) -> str:
    """"Communications & PR jobs" inside a sentence: "communications & PR jobs"."""
    return " ".join(w if len(w) > 1 and w.strip(",").isupper() else w.lower() for w in what.split(" "))


def count(n: int, what: str) -> str:
    """"1 live nursing job", "40 live nursing jobs"."""
    w = low(what)
    return f"{n:,} live {re.sub(r'jobs(?= |$)', 'job', w, count=1) if n == 1 else w}"


def _join(items: list) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def facts(what: str, where: str, data: dict) -> str:
    """The page in two or three sentences, from its own numbers. What is zero is left out."""
    n = data["n"]
    out = [f"{count(n, what)} {where} from {data['companies']:,} employer{'s' if data['companies'] != 1 else ''}."]
    top = [(c, k) for c, k in data["top"][:3] if k > 1]
    if top and data["companies"] > 1:
        out.append(f"{_join([f'{c} ({k:,})' for c, k in top])} {'has' if len(top) == 1 else 'have'} the most open.")
    said = [f"{data[k]:,} {'is' if data[k] == 1 else 'are'} {text}" for k, text in (
        ("entry", "entry-level"), ("remote", "fully remote"), ("hybrid", "hybrid")) if data[k]]
    if said and n > 1:
        out.append(f"{_join(said)}.")
    also = [f"{data[k]:,} state{'s' if data[k] == 1 else ''} {text}" for k, text in (
        ("visa_yes", "visa sponsorship"), ("paid", "pay")) if data[k]]
    if also:
        out.append(f"{_join(also)} in the posting.")
    return " ".join(out)


def questions(what: str, where: str, data: dict, as_of: str, kind: str) -> list:
    n, w = data["n"], low(what)
    faq = [(f"How many {w} are open {where}?",
            f"{n:,} role{'s' if n != 1 else ''} from {data['companies']:,} employer{'s' if data['companies'] != 1 else ''}, as of {as_of}. "
            f"Each is listed on the employer's own careers site or applicant-tracking system and re-checked there, "
            f"so closed roles drop out.")]
    if data["top"]:
        faq.append((f"Who is hiring for {w} {where}?",
                    f"By open roles: {', '.join(f'{c} ({k:,})' for c, k in data['top'][:6])}."))
    if kind not in ("visa", "vfield"):
        yes, no = data["visa_yes"], data["visa_no"]
        faq.append((f"Do {w} {where} offer visa sponsorship?",
                    (f"{yes:,} of {n:,} ({_pct(yes, n)}) say in the posting that they sponsor a visa"
                     if yes else "None of these postings says that it sponsors a visa")
                    + (f", and {no:,} say they do not" if no else "")
                    + (". The rest do not say." if yes + no < n else ".")
                    + " Employed shows which is which, and never presents an estimate as a stated fact."))
    if data["remote"] or data["hybrid"]:
        faq.append((f"How many {w} {where} are remote or hybrid?",
                    _join([f"{data[k]:,} {'is' if data[k] == 1 else 'are'} stated as {t}" for k, t in
                           (("remote", "fully remote"), ("hybrid", "hybrid")) if data[k]]) + "."))
    if data["entry"] and kind not in ("entry", "centry"):
        faq.append((f"Are there entry-level {w} {where}?",
                    f"Yes: {data['entry']:,} {'are' if data['entry'] != 1 else 'is'} internships, graduate or entry-level roles."
                    if data["entry"] != 1 else "Yes: one is an internship, graduate or entry-level role."))
    if data["paid"]:
        faq.append((f"Do these postings show pay?", f"{data['paid']:,} of {n:,} state{'s' if data['paid'] == 1 else ''} pay in the posting."))
    return faq


def faq_html(faq: list) -> str:
    return "<h2>Questions</h2>" + "".join(f"<h3>{_e(q)}</h3><p>{_e(a)}</p>" for q, a in faq)


def list_jsonld(name: str, url: str, rows: list, faq: list, crumbs: list, base: str) -> list:
    return [
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": l, "item": base + u} for i, (u, l) in enumerate(crumbs)]},
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        {"@context": "https://schema.org", "@type": "ItemList", "name": name, "numberOfItems": len(rows), "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": f"{r[0]} at {r[1]}", "url": f"{url}#r{i + 1}"} for i, r in enumerate(rows)]},
    ]


def distinct(rows: list) -> list:
    """One row for a role an employer's board lists twice ("ABB" and "Abb")."""
    seen, out = set(), []
    for r in rows:
        key = tuple(re.sub(r"\W+", " ", str(x or "").lower()).strip() for x in r[:3])
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


class ListedRows:
    """The listed columns of roles, kept in memory: the same newest roles head a city's page, its field pages, its
    entry-level page and its country's, so a page seldom has to ask Postgres for one. `fetch(ids)` reads the missing
    ones ({id: row}). Which roles are open comes from the feed index, so a closed role is never listed from here."""

    def __init__(self, fetch, size: int = 30_000, ttl_s: float = 6 * 3600):
        self.fetch, self.size, self.ttl_s = fetch, size, ttl_s
        self._rows, self._lock = OrderedDict(), threading.Lock()

    def rows(self, ids: list) -> list:
        now = time.time()
        with self._lock:
            got = {i: self._rows[i][0] for i in ids if i in self._rows and now - self._rows[i][1] < self.ttl_s}
        missing = [i for i in ids if i not in got]
        if missing:
            new = self.fetch(missing)
            got.update(new)
            with self._lock:
                for i, row in new.items():
                    self._rows[i] = (row, now)
                    self._rows.move_to_end(i)
                while len(self._rows) > self.size:
                    self._rows.popitem(last=False)
        return [got[i] for i in ids if i in got]

    @staticmethod
    def read(cur, ids: list) -> dict:
        cur.execute(f"SELECT id, {_LISTING_COLS} FROM jobs WHERE id = ANY(%s) AND is_active", (list(ids),))
        return {r[0]: tuple(r[1:]) for r in cur.fetchall()}


def read_rows(cur, ids: list) -> list:
    """The listed columns of these roles, newest first."""
    if not ids:
        return []
    if isinstance(cur, ListedRows):
        return cur.rows(ids)
    cur.execute(f"""SELECT {_LISTING_COLS} FROM jobs WHERE id = ANY(%s) AND is_active
                    ORDER BY scraped_at DESC, id DESC""", (list(ids),))
    return cur.fetchall()


def _render_place(spec: dict, data: dict, index: dict, base: str) -> dict:
    what, where = subject(spec)
    import hub_alerts                   # imports this module
    n, seen, rows = data["n"], data["seen"], distinct(data["rows"])
    ref = seen or index["built_at"]
    as_of, month = f"{ref.day} {ref:%B %Y}", f"{ref:%B %Y}"
    url = base + url_for(spec)
    title = fit_title(f"{what} {where}: {n:,} open roles ({month})",
                      f"{what} {where}: {n:,} open roles", f"{what} {where}")
    text = facts(what, where, data)
    meta_desc = fit_description(*re.split(r"(?<=\.) (?=[A-Z0-9])", text), f"Updated {as_of}.")
    faq = questions(what, where, data, as_of, spec["kind"])
    # Design brief P3: three tiles written as phrases; the rest is in the lede and the questions.
    stats = [(f"{n:,}", "open roles"), (f"{data['companies']:,}", "employers")] + ([(f"{data['paid']:,}", "show pay")] if data["paid"] else [])
    related = _related(spec, index)
    rel_html = ("<h2>Related</h2><ul class=\"hub-links\">" +
                "".join(f'<li><a href="{_e(u)}">{_e(label)}</a> <span>{c:,}</span></li>' for u, label, c in related)
                + "</ul>") if related else ""
    shown = f"Newest {len(rows)} of {n:,} roles" if n > len(rows) else "Open roles"
    body = f"""
<div id="hubMeta" hidden data-type="{_e(spec["kind"])}" data-roles="{n}"></div>
<nav class="hub-crumbs"><a href="/jobs">Jobs</a>{''.join(f' › <a href="{_e(u)}">{_e(l)}</a>' for u, l in _crumbs(spec)[1:])}</nav>
<h1>{_e(what)} {_e(where)}</h1>
<p class="hub-lede">{_e(text)} Each links to the employer's own application page. Updated {as_of}.</p>
{_hero(spec, "Show roles I can apply to")}
{hub_alerts.form(spec)}
<div class="hub-stats">{stat_tiles(stats)}</div>
<h2>{shown}</h2>
{_listing(_job_items(rows, company=True), spec)}
{faq_html(faq)}
{rel_html}
{_sticky(spec)}
<p class="hub-meta">Source: Employed's index of live roles on employers' own career sites and applicant-tracking systems. Last checked {as_of}.</p>
"""
    return {"title": title, "description": meta_desc, "canonical": url, "body": body,
            "jsonld": list_jsonld(f"{what} {where}", url, rows, faq, _crumbs(spec), base), "modified": seen}


def _job_items(rows, company: bool = False) -> list:
    items = []
    for (t, co, loc, link, when, wa, visa, lo, hi, curcy, per, rt) in rows:
        tags = []
        if wa in ("remote", "hybrid"):
            tags.append(wa.title())
        if visa is True:
            tags.append("Sponsors visa (stated)")
        if rt in ("internship", "new_grad"):
            tags.append("Entry-level" if rt == "new_grad" else "Internship")
        pay = _fmt_pay(lo, hi, curcy, per)
        if pay:
            tags.append(pay)
        day = f"{when.day} {when:%b}" if hasattr(when, "strftime") else ""
        items.append(
            f'<li class="hub-job" id="r{len(items) + 1}"><a href="{_e(link)}" rel="nofollow noopener" target="_blank">{_e(t)}</a>'
            f'<span class="hub-co">{_e(co) + " · " if company else ""}{_e(loc)}{" · " + day if day else ""}</span>'
            + (f'<span class="hub-tags">{" · ".join(_e(x) for x in tags)}</span>' if tags else "")
            + "</li>")
    return items


def render_company(spec: dict, data: dict, index: dict, base: str) -> dict:
    """/jobs/at/<employer>: the employer's open roles, what its board did this week, where and
    in what it hires. Every number is read from the employer's own board at render time."""
    name, n, seen = spec["company"], data["n"], data["seen"]
    ref = seen or index["built_at"]
    as_of, month = f"{ref.day} {ref:%B %Y}", f"{ref:%B %Y}"
    url = base + url_for(spec)
    opened, closed = data.get("opened_7d", 0), data.get("closed_7d", 0)
    where = ", ".join(PLACES[sc][1] for sc, _k in data.get("places", [])[:3])
    fields = ", ".join(FIELDS[f][1] for f, _k in data.get("fields", [])[:3])
    title = fit_title(f"{name} jobs: {n:,} open roles ({month})", f"{name} jobs: {n:,} open roles", f"{name} jobs")
    lede = (f"{name} has {n:,} open roles on its own careers site"
            + (f", mostly in {where}" if where else "") + ". "
            + f"{opened:,} opened and {closed:,} closed in the last 7 days. "
            + f"{data['visa_yes']:,} say they sponsor a visa; {data['remote']:,} are remote. Updated {as_of}.")
    meta_desc = fit_description(f"{n:,} open {name} roles, each linked to {name}'s own application page.",
                                f"{opened:,} opened in the last 7 days.", f"Updated {as_of}.")
    faq = [(f"How many jobs is {name} hiring for?",
            f"{n:,} open roles on {name}'s own careers site as of {as_of}. Each is re-checked there, so a role "
            f"{name} takes down leaves this page."),
           (f"Is {name} hiring more or less right now?",
            f"In the last 7 days, {opened:,} opened and {closed:,} closed on {name}'s board.")]
    if where:
        faq.append((f"Where is {name} hiring?", f"By open roles: {where}."))
    if fields:
        faq.append((f"What kinds of roles is {name} hiring for?", f"Mostly {fields}."))
    faq.append((f"Does {name} sponsor visas?",
                f"{data['visa_yes']:,} of {n:,} open roles ({_pct(data['visa_yes'], n)}) say in the posting that "
                f"{name} sponsors a visa, and {data['visa_no']:,} say it does not. The rest do not say."))
    faq.append((f"Does {name} hire graduates or interns?",
                f"{data['entry']:,} open roles are internships, graduate or entry-level."))
    stats = stat_tiles([(f"{n:,}", "open roles"), (f"{opened:,}", "opened this week"), (f"{closed:,}", "closed this week")])
    chips = "".join(f'<a href="{_e(url_for({"kind": "place", "scope": sc}))}">{_e(PLACES[sc][1])} ({k:,})</a>'
                    if sc in index.get("place", {}) else f"<span>{_e(PLACES[sc][1])} ({k:,})</span>"
                    for sc, k in data.get("places", []))
    others = sorted(((s_, c) for s_, c in index.get("company", {}).items() if s_ != spec["slug"]),
                    key=lambda x: -x[1]["n"])[:16]
    rel = "".join(f'<li><a href="{_e(url_for({"kind": "company", "slug": s_}))}">{_e(c["name"])}</a> <span>{c["n"]:,}</span></li>'
                  for s_, c in others)
    body = f"""
<div id="hubMeta" hidden data-type="company" data-roles="{n}"></div>
<nav class="hub-crumbs"><a href="/jobs">Jobs</a> › {_e(name)}</nav>
<h1>{_e(name)} jobs</h1>
<p class="hub-lede">{_e(lede)}</p>
{_hero(spec, "Which of these can I apply to?")}
<div class="hub-stats">{stats}</div>
{f'<p class="hub-chips">{chips}</p>' if chips else ''}
<h2>Newest {min(LISTING_SIZE, n)} of {n:,} roles</h2>
{_listing(_job_items(data["rows"]), spec)}
{faq_html(faq)}
{f'<h2>Other employers hiring now</h2><ul class="hub-links">{rel}</ul>' if rel else ''}
<p class="hub-meta">Source: {_e(name)}'s own careers site, read by Employed. Last checked {as_of}.</p>
{_sticky(spec)}
"""
    jsonld = [
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Jobs", "item": base + "/jobs"},
            {"@type": "ListItem", "position": 2, "name": name, "item": url}]},
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]},
        {"@context": "https://schema.org", "@type": "ItemList", "name": f"{name} jobs",
         "numberOfItems": len(data["rows"]), "itemListElement": [
             {"@type": "ListItem", "position": i + 1, "name": r[0], "url": f"{url}#r{i + 1}"} for i, r in enumerate(data["rows"])]},
    ]
    return {"title": title, "description": meta_desc, "canonical": url, "body": body,
            "jsonld": jsonld, "modified": seen}


def _crumbs(spec: dict) -> list:
    out = [("/jobs", "Jobs")]
    k = spec["kind"]
    if k == "company":
        return out + [(url_for(spec), spec["company"])]
    if k == "topic":
        out.append((url_for(spec), FIELDS[spec["field"]][1]))
    if k == "gfield":
        out.append(("/jobs/new-grad", "New grad"))
        out.append((url_for(spec), FIELDS[spec["field"]][1]))
    if k == "cell" and spec["field"] == "set:new-grad":
        out.append(("/jobs/new-grad", "New grad"))
        out.append((url_for(spec), PLACES[spec["scope"]][1]))
        return out
    if k in ("place", "cell"):
        out.append((url_for({"kind": "place", "scope": spec["scope"]}), PLACES[spec["scope"]][1]))
    if k == "cell":
        out.append((url_for(spec), FIELDS[spec["field"]][1]))
    if k in ("visa", "entry", "vfield"):
        v = {"kind": "visa", "scope": spec["scope"]} if k == "vfield" else spec
        out.append((url_for(v), f"{SPECIAL['visa-sponsorship' if k != 'entry' else 'entry-level']} · {PLACES[spec['scope']][1]}"))
    if k == "vfield":
        out.append((url_for(spec), FIELDS[spec["field"]][1]))
    return out


def _related(spec: dict, index: dict) -> list:
    """Internal links: the biggest sibling hubs, so every hub is reachable in a few hops."""
    sc, k = spec.get("scope"), spec["kind"]
    out = []
    if k == "topic":
        out = [(url_for({"kind": "cell", "scope": s, "field": spec["field"]}),
                f"{FIELDS[spec['field']][1]} · {PLACES[s][1]}", n)
               for (s, f), n in sorted(index["cell"].items(), key=lambda x: -x[1]) if f == spec["field"]][:12]
        if spec["field"] == "set:new-grad":
            out += [(url_for({"kind": "gfield", "field": f}), f"New grad {FIELDS[f][1]}", n)
                    for f, n in sorted(index.get("gfield", {}).items(), key=lambda x: -x[1])[:30]]
        return out
    if k == "gfield":
        return ([("/jobs/new-grad", "All new grad roles", index["topic"].get("set:new-grad", 0))]
                + [(url_for({"kind": "gfield", "field": f}), f"New grad {FIELDS[f][1]}", n)
                   for f, n in sorted(index.get("gfield", {}).items(), key=lambda x: -x[1])
                   if f != spec["field"]][:20]
                + [(url_for({"kind": "cell", "scope": s, "field": "set:new-grad"}), f"New grad · {PLACES[s][1]}", n)
                   for (s, f), n in sorted(index["cell"].items(), key=lambda x: -x[1]) if f == "set:new-grad"][:10])
    vcell = index.get("vcell", {})
    if k in ("visa", "vfield"):
        # The sponsored roles in this place by field, then this field's sponsored roles elsewhere.
        out = [(url_for({"kind": "vfield", "scope": sc, "field": f}), f"{FIELDS[f][1]} · visa sponsorship", n)
               for (s, f), n in sorted(vcell.items(), key=lambda x: -x[1])
               if s == sc and f != spec.get("field")][:12]
        if k == "vfield":
            f = spec["field"]
            out.append((url_for({"kind": "visa", "scope": sc}), f"All visa-sponsored roles · {PLACES[sc][1]}",
                        index["visa"].get(sc, 0)))
            if (sc, f) in index["cell"]:
                out.append((url_for({"kind": "cell", "scope": sc, "field": f}), f"All {FIELDS[f][1]} · {PLACES[sc][1]}",
                            index["cell"][(sc, f)]))
            out += [(url_for({"kind": "vfield", "scope": s, "field": f}), f"{FIELDS[f][1]} · {PLACES[s][1]}", n)
                    for (s, ff), n in sorted(vcell.items(), key=lambda x: -x[1]) if ff == f and s != sc][:8]
            return out
    if sc:
        fields = sorted(((f, n) for (s, f), n in index["cell"].items() if s == sc and f != spec.get("field")),
                        key=lambda x: -x[1])[:12]
        out += [(url_for({"kind": "cell", "scope": sc, "field": f}), f"{FIELDS[f][1]} · {PLACES[sc][1]}", n)
                for f, n in fields]
        if k != "visa" and sc in index["visa"]:
            out.append((url_for({"kind": "visa", "scope": sc}), f"Visa sponsorship · {PLACES[sc][1]}", index["visa"][sc]))
        if k != "entry" and sc in index["entry"]:
            out.append((url_for({"kind": "entry", "scope": sc}), f"Entry-level · {PLACES[sc][1]}", index["entry"][sc]))
        if k == "cell" and (sc, spec["field"]) in vcell:
            out.append((url_for({"kind": "vfield", "scope": sc, "field": spec["field"]}),
                        f"{FIELDS[spec['field']][1]} with visa sponsorship · {PLACES[sc][1]}", vcell[(sc, spec["field"])]))
        if k == "cell":
            others = sorted(((s, n) for (s, f), n in index["cell"].items() if f == spec["field"] and s != sc),
                            key=lambda x: -x[1])[:8]
            out += [(url_for({"kind": "cell", "scope": s, "field": spec["field"]}),
                     f"{FIELDS[spec['field']][1]} · {PLACES[s][1]}", n) for s, n in others]
    return out


def render_root(index: dict, base: str) -> dict:
    places = sorted(index["place"].items(), key=lambda x: -x[1])
    total = sum(n for _s, n in places)
    blocks = []
    for sc, n in places:
        name = PLACES[sc][1]
        fields = sorted(((f, c) for (s, f), c in index["cell"].items() if s == sc and "/" not in f),
                        key=lambda x: -x[1])[:8]
        flinks = "".join(f'<a href="{_e(url_for({"kind": "cell", "scope": sc, "field": f}))}">{_e(FIELDS[f][1])} ({c:,})</a>'
                        for f, c in fields)
        blocks.append(f'<section class="hub-place"><h2><a href="{_e(url_for({"kind": "place", "scope": sc}))}">'
                      f'{_e(name)}</a> <span>{n:,}</span></h2><p>{flinks}</p></section>')
    month = index["built_at"].strftime("%B %Y")
    title = fit_title(f"Jobs by country and field: {total:,} live roles ({month})",
                      f"Jobs by country and field: {total:,} live roles",
                      "Jobs by country and field")
    desc = (f"{total:,} live roles in {len(places)} countries, straight from employers' own career sites. "
            f"Browse by country, field, visa sponsorship and entry level.")
    topics = "".join(f'<a href="{_e(url_for({"kind": "topic", "field": f}))}">{_e(FIELDS[f][1])} ({n:,})</a>'
                     for f, n in sorted(index.get("topic", {}).items(), key=lambda x: -x[1]))
    topic_html = (f'<section class="hub-place"><h2>Specialties worldwide</h2><p>{topics}</p></section>'
                  if topics else "")
    cos = sorted(index.get("company", {}).items(), key=lambda x: -x[1]["n"])[:60]
    co_html = ('<section class="hub-place"><h2>Employers hiring the most</h2><ul class="hub-cos">'
               + "".join(f'<li><a href="{_e(url_for({"kind": "company", "slug": s_}))}">{_e(c["name"])}</a> <span>{c["n"]:,}</span></li>'
                         for s_, c in cos) + "</ul></section>") if cos else ""
    body = (f'<div id="hubMeta" hidden data-type="root" data-roles="{total}"></div>'
            f'<h1>Jobs by country and field</h1><p class="hub-lede">{_e(desc)}</p>'
            + _cta_band({"kind": "root"}, "top") + topic_html + co_html + "".join(blocks))
    jsonld = [{"@context": "https://schema.org", "@type": "CollectionPage", "name": title,
               "description": desc, "url": base + "/jobs"}]
    return {"title": title, "description": desc, "canonical": base + "/jobs", "body": body,
            "jsonld": jsonld, "modified": index["built_at"]}


HUB_CSS = """
/* Phone header (same rules as the blog's): the full nav does not fit under 900px, and
   without this every site page scrolled sideways at 390px. The footer keeps the links. */
@media(max-width:900px){
  .site-header .links{display:none !important}
  .site-header .wrap.nav{padding:0 12px}
  .site-header .logo-by{display:none}
  .site-header .btn.primary{padding:8px 12px;font-size:13px}
}
.hub-doc{max-width:1180px;margin:0 auto;padding:24px 24px 64px}
.hub-doc h1{font-size:clamp(26px,4vw,40px);line-height:1.1;margin:10px 0 12px}
.hub-doc h2{margin:30px 0 10px;font-size:22px}.hub-doc h3{font-size:16px;margin:16px 0 4px}
.hub-crumbs{font-size:13px;opacity:.8}.hub-crumbs a{color:inherit}
.hub-lede{font-size:16px;line-height:1.55;max-width:110ch}
.hub-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin:18px 0}
.hub-stat{margin:0;border:1.5px solid var(--line,#14110F);padding:10px 12px;background:var(--surface,#fff);font-size:15px}
.hub-stat b{font-size:22px;margin-right:4px}
.hub-cta a{font-weight:700}
.hub-hero{margin:16px 0}.hub-hero .btn{display:inline-block;text-decoration:none;padding:13px 20px;font-size:16px}
.hub-hero p{margin:10px 0 0;font-size:13px;opacity:.85}
.hub-sticky{display:none}
.hub-mail{margin:16px 0;max-width:560px}.hub-mail label{display:block;font-weight:700;margin:0 0 6px}
.hub-mail-row{display:flex;gap:8px}.hub-mail input[type=email]{flex:1 1 auto;min-width:0;padding:11px 12px;font:inherit;font-size:16px;
  color:inherit;background:var(--surface,#fff);border:2px solid var(--line,#14110F)}
.hub-mail .btn{flex:none;padding:11px 16px}.hub-mail small{display:block;margin-top:6px;font-size:13px}.hub-mail small a{color:inherit}
.hub-mail-h{position:absolute;left:-9999px;width:1px}
.hub-after{display:block;margin-top:6px;font-size:14px;font-weight:700}
@media(max-width:640px){
.hub-hero .btn{display:block;text-align:center}
.hub-stats{grid-template-columns:repeat(3,1fr);gap:6px;margin:14px 0}
.hub-stat{padding:8px;font-size:12px;line-height:1.3}.hub-stat b{display:block;font-size:19px}
.hub-sticky:not([hidden]){display:block;position:fixed;left:0;right:0;bottom:0;z-index:40;padding:10px 14px calc(10px + env(safe-area-inset-bottom));background:var(--surface,#fff);border-top:2px solid var(--line,#14110F)}
.hub-sticky .btn{display:block;text-align:center;text-decoration:none;padding:12px}
body{padding-bottom:76px}
}
.hub-band{margin:22px 0;padding:14px 16px;border:2px solid var(--line,#14110F);background:var(--surface,#fff);
  display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center;justify-content:space-between}
.hub-band p{margin:0}.hub-band>p:first-child{flex:1 1 320px;line-height:1.5}
.hub-band-btns{display:flex;flex-wrap:wrap;gap:10px}
.hub-band .btn{text-decoration:none;padding:10px 16px}
.hub-list{padding-left:20px}.hub-job{margin:0 0 12px}.hub-job a{font-weight:600}
.hub-co,.hub-tags{display:block;font-size:13px;opacity:.85}
.hub-links{columns:2;padding-left:18px}.hub-links span{opacity:.7;font-size:12px}
.hub-place h2{font-size:19px}.hub-place h2 span{font-size:13px;opacity:.7}
.hub-place p a{display:inline-block;margin:0 12px 6px 0;font-size:14px}
.hub-meta{font-size:13px;opacity:.75;margin-top:28px}
.hub-chips a,.hub-chips span{display:inline-block;margin:0 12px 6px 0;font-size:14px}
.hub-cos{columns:4;padding-left:18px}.hub-cos span{opacity:.7;font-size:12px}
@media (max-width:900px){.hub-cos{columns:2}}
@media (max-width:640px){.hub-links{columns:1}}
/* Design brief P3: 994 links on the jobs hub were under 24px tall. Dense link lists get 32px rows on touch. */
@media (pointer:coarse){
.hub-links li{display:flex;align-items:center;gap:6px;min-height:32px;break-inside:avoid}
.hub-links a,.hub-place p a,.hub-crumbs a{display:inline-flex;align-items:center;min-height:32px}
.hub-place p a{margin:0 14px 4px 0}
.hub-job a,.hub-cta a{display:inline-block;padding:6px 0}
.hub-job a.hub-after{display:flex;align-items:center;min-height:32px}
}
"""


def stat_tiles(stats: list) -> str:
    """(number, phrase) pairs as tiles that read as one phrase: "3,896 show pay"."""
    return "".join(f'<p class="hub-stat"><b>{_e(v)}</b> {_e(k)}</p>' for v, k in stats)


def jsonld_tags(blocks: list) -> str:
    # </ inside JSON in a <script> would end the element; escape it.
    return "".join('<script type="application/ld+json">' + json.dumps(b, ensure_ascii=False).replace("</", "<\\/")
                   + "</script>" for b in blocks)
