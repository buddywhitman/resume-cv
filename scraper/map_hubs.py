"""Public job maps: /map, /map/<country>, /map/<country>/<city>, /map/<country>/<field>,
/map/<country>/<city>/<field>, /map/visa-sponsorship/<country>, /map/entry-level/<country>.

The shareable, visual twin of the /jobs hubs (job_hubs.py). Each page is a server-rendered SVG
map of where the live roles are, built from the same rules as the feed's map view (geo.py):
a role is placed only when its location names a city that resolves to one country, and that
country agrees with the row's stored scope. Remote, several-city and street-address roles stay
off the map, and every page says how many roles it could place. No third-party tiles, no
client JavaScript: the page is a link a reel or a chat can carry, and a crawler can read.

The listing layer stays with /jobs (each map page links its /jobs twin), so the two sets of
pages do not compete for the same query with the same content.

Everything comes from one aggregate, rebuilt every few hours off the request path; a page
render does no SQL.
"""
import datetime
import json
import os
import threading
import time
from collections import Counter

import geo
import job_hubs
import links
from job_hubs import (FIELDS, LIVE_DIRECT, PLACES, PLACE_BY_SLUG, _e, fit_description,
                      fit_title, slugify)

MAP_MIN_COUNTRY = 30      # placed roles before a country gets a map
# D6 (#448): a signed-out visitor signs in before a map role's employer page opens. "0" turns
# the gate off on the /map pages (the app reads the PostHog flag apply-signin-gate instead).
APPLY_SIGNIN_GATE = os.getenv("APPLY_SIGNIN_GATE", "1") != "0"
MAP_MIN_CITY = 15         # ... before a city does
MAP_MIN_CELL = 10         # ... before a country x field or city x field does
MAP_MIN_SPECIAL = 10      # stated-sponsorship / entry-level roles before those maps exist
INDEX_TTL_S = 6 * 3600
TOP_COMPANIES = 10
LABELS = 8                # city names drawn on a map; the rest are dots with a title

# Field maps are depth-1 only: a map of 9 cardiology roles is not a map.
ROOTS = {p: v for p, v in FIELDS.items() if "/" not in p and not p.startswith("set:")}
ROOT_BY_SLUG = {slug: p for p, (slug, _n) in ROOTS.items()}
SPECIAL = {"visa-sponsorship": "visa", "entry-level": "entry"}

INDEX_SQL = f"""
SELECT location, location_scope, split_part(category_path, '/', 1), company,
       COUNT(*),
       COUNT(*) FILTER (WHERE visa_supported IS TRUE),
       COUNT(*) FILTER (WHERE role_type IN ('internship', 'new_grad')),
       MAX(COALESCE(last_seen_at, scraped_at))
FROM jobs
WHERE {LIVE_DIRECT} AND location IS NOT NULL AND location <> ''
GROUP BY 1, 2, 3, 4
"""


def _bucket() -> dict:
    return {"n": 0, "visa": 0, "entry": 0, "seen": None, "co": Counter(), "fields": Counter()}


def _add(b: dict, n, visa, entry, seen, company, root):
    b["n"] += n
    b["visa"] += visa
    b["entry"] += entry
    if company:
        b["co"][company] += n
    if root:
        b["fields"][root] += n
    if seen and (b["seen"] is None or seen > b["seen"]):
        b["seen"] = seen


def _city_label(seg: str, state) -> str:
    name = " ".join(w.capitalize() for w in seg.split())
    return f"{name}, {state.upper()}" if state else name


def build_index(rows) -> dict:
    """rows: (location, scope, root, company, n, n_visa, n_entry, seen). Pure, so it is
    testable without a database."""
    total = 0
    unplaced = Counter()
    point_of = {}                      # (scope, round pt) -> city key
    names = {}                         # city key -> Counter(label)
    cities, country, cell, ccell = {}, {}, {}, {}
    cache = {}
    for loc, sc, root, company, n, visa, entry, seen in rows:
        total += n
        key = (loc, sc)
        if key not in cache:
            cache[key] = geo.job_place(loc, sc)
        hit = cache[key]
        if not hit:
            if sc in PLACES and sc != "remote":
                unplaced[sc] += n
            continue
        csc, seg, state, pt = hit
        if csc not in PLACES:
            continue
        pkey = (csc, round(pt[0], 2), round(pt[1], 2))
        ck = point_of.setdefault(pkey, pkey)
        names.setdefault(ck, Counter())[_city_label(seg, state)] += n
        c = cities.setdefault(ck, _bucket())
        c["pt"] = pt
        _add(c, n, visa, entry, seen, company, root)
        _add(country.setdefault(csc, _bucket()), n, visa, entry, seen, company, root)
        if root in ROOTS:
            _add(cell.setdefault((csc, root), _bucket()), n, visa, entry, seen, company, None)
            _add(ccell.setdefault((ck, root), _bucket()), n, visa, entry, seen, company, None)

    # Name each city by what its postings most often call it ("Bengaluru" over "Bangalore"),
    # then give it a slug unique within its country. On a clash the bigger city keeps it.
    by_slug, city_of = {}, {}
    for ck in sorted(cities, key=lambda k: -cities[k]["n"]):
        c = cities[ck]
        if c["n"] < MAP_MIN_CITY:
            continue
        label = names[ck].most_common(1)[0][0]
        slug = slugify(label)
        if not slug or (ck[0], slug) in by_slug or slug in ROOT_BY_SLUG:
            continue
        c["name"], c["slug"], c["scope"] = label, slug, ck[0]
        by_slug[(ck[0], slug)] = ck
        city_of[ck] = slug

    def trim(b):
        out = {k: v for k, v in b.items() if k not in ("co", "fields")}
        out["top"] = b["co"].most_common(TOP_COMPANIES)
        out["companies"] = len(b["co"])
        out["fields"] = [(f, k) for f, k in b["fields"].most_common() if f in ROOTS]
        return out

    # Every other spelling the postings use ("bengaluru" when the page is /bangalore) is a
    # permanent redirect, so a link written either way lands on one page.
    aliases = {}
    for (sc, slug), ck in by_slug.items():
        for label in names[ck]:
            a = slugify(label)
            if a and a != slug and (sc, a) not in by_slug and a not in ROOT_BY_SLUG:
                aliases.setdefault((sc, a), slug)
    countries = {sc: trim(b) for sc, b in country.items() if b["n"] >= MAP_MIN_COUNTRY}
    city_out = {}
    for (sc, slug), ck in by_slug.items():
        if sc in countries:
            city_out[(sc, slug)] = {**trim(cities[ck]), "name": cities[ck]["name"], "pt": cities[ck]["pt"]}
    for sc, b in countries.items():
        b["cities"] = sorted((s for (c2, s) in city_out if c2 == sc), key=lambda s: -city_out[(sc, s)]["n"])
        b["unplaced"] = unplaced.get(sc, 0)
    return {
        "countries": countries,
        "cities": city_out,
        "cell": {k: trim(b) for k, b in cell.items() if b["n"] >= MAP_MIN_CELL and k[0] in countries},
        "ccell": {(ck[0], city_of[ck], f): trim(b) for (ck, f), b in ccell.items()
                  if b["n"] >= MAP_MIN_CELL and ck in city_of and (ck[0], city_of[ck]) in city_out},
        "aliases": {k: v for k, v in aliases.items() if (k[0], v) in city_out},
        "visa": {sc: b["visa"] for sc, b in countries.items() if b["visa"] >= MAP_MIN_SPECIAL},
        "entry": {sc: b["entry"] for sc, b in countries.items() if b["entry"] >= MAP_MIN_SPECIAL},
        "total": total,
        "placed": sum(b["n"] for b in countries.values()),
        "built_at": datetime.datetime.now(datetime.timezone.utc),
    }


# --- the index (every few hours, off the request path) ------------------------------------
_INDEX: dict = {"data": None, "at": 0.0}
_index_lock = threading.Lock()


def _build_from_db(pool) -> dict:
    conn = pool.getconn()
    try:
        # Server-side cursor: a few hundred thousand groups stream through instead of
        # landing in memory at once.
        with conn.cursor(name="map_hubs_index") as cur:
            cur.itersize = 20000
            cur.execute(INDEX_SQL)
            data = build_index(cur)
        conn.rollback()
    finally:
        pool.putconn(conn)
    return data


def get_index(pool) -> dict | None:
    """Cached; a stale index is served while a refresh runs in the background."""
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
                _INDEX["data"], _INDEX["at"] = _build_from_db(pool), time.time()
                if INDEXNOW_TARGET and job_hubs._indexnow_enabled():
                    submit_indexnow(_INDEX["data"], INDEXNOW_TARGET["base"], INDEXNOW_TARGET["key"])
            except Exception:
                pass
            finally:
                _index_lock.release()
        if data is None:
            refresh()
        else:
            threading.Thread(target=refresh, daemon=True).start()
    return _INDEX["data"]


# --- routing ------------------------------------------------------------------------------
def resolve(path: str, index: dict) -> dict | None:
    """Spec for a /map path, or None (404) when it doesn't exist or is too thin today."""
    parts = [p for p in path.split("/") if p][1:]   # drop "map"
    if not parts:
        return {"kind": "root"}
    if len(parts) == 2 and parts[0] in SPECIAL:
        sc, kind = PLACE_BY_SLUG.get(parts[1]), SPECIAL[parts[0]]
        return {"kind": kind, "scope": sc} if sc and sc in index[kind] else None
    sc = PLACE_BY_SLUG.get(parts[0])
    if not sc or sc not in index["countries"]:
        return None
    if len(parts) == 1:
        return {"kind": "country", "scope": sc}
    field = ROOT_BY_SLUG.get(parts[1])
    if len(parts) == 2 and field:
        return {"kind": "cell", "scope": sc, "field": field} if (sc, field) in index["cell"] else None
    if len(parts) == 3 and parts[2] == "entry-level" and (sc, parts[1]) in index["cities"]:
        if index["cities"][(sc, parts[1])]["entry"] >= MAP_MIN_SPECIAL:
            return {"kind": "centry", "scope": sc, "city": parts[1]}
        return None
    if (sc, parts[1]) not in index["cities"]:
        to = index.get("aliases", {}).get((sc, parts[1]))
        if to and len(parts) <= 3:
            target = {"kind": "city", "scope": sc, "city": to}
            if len(parts) == 3:
                f = ROOT_BY_SLUG.get(parts[2])
                if not (f and (sc, to, f) in index["ccell"]):
                    return None
                target = {"kind": "ccell", "scope": sc, "city": to, "field": f}
            return {"kind": "redirect", "to": url_for(target)}
        return None
    if len(parts) == 2:
        return {"kind": "city", "scope": sc, "city": parts[1]}
    if len(parts) == 3:
        f = ROOT_BY_SLUG.get(parts[2])
        if f and (sc, parts[1], f) in index["ccell"]:
            return {"kind": "ccell", "scope": sc, "city": parts[1], "field": f}
    return None


def url_for(spec: dict) -> str:
    k = spec["kind"]
    if k == "root":
        return "/map"
    if k in ("visa", "entry"):
        return f"/map/{'visa-sponsorship' if k == 'visa' else 'entry-level'}/{PLACES[spec['scope']][0]}"
    out = f"/map/{PLACES[spec['scope']][0]}"
    if spec.get("city"):
        out += f"/{spec['city']}"
    if k == "centry":
        return out + "/entry-level"
    if spec.get("field"):
        out += f"/{ROOTS[spec['field']][0]}"
    return out


def all_specs(index: dict) -> list:
    out = [{"kind": "root"}]
    out += [{"kind": "country", "scope": sc} for sc in index["countries"]]
    out += [{"kind": "city", "scope": sc, "city": c} for (sc, c) in index["cities"]]
    out += [{"kind": "cell", "scope": sc, "field": f} for (sc, f) in index["cell"]]
    out += [{"kind": "ccell", "scope": sc, "city": c, "field": f} for (sc, c, f) in index["ccell"]]
    out += [{"kind": k, "scope": sc} for k in ("visa", "entry") for sc in index[k]]
    out += [{"kind": "centry", "scope": sc, "city": c} for (sc, c), v in index["cities"].items()
            if v["entry"] >= MAP_MIN_SPECIAL]
    return out


# Field and level slices of a place (cell, ccell, centry) list the same roles as a /jobs hub
# and carry little text of their own, so search engines are asked not to index them. They stay
# linked and usable; only the place-level and visa / entry-level maps compete in search.
INDEXED_KINDS = frozenset({"root", "country", "city", "visa", "entry"})
# And of those, only a city or a sponsorship / entry-level map with enough on it (2026-12-24).
MAP_INDEX_MIN_CITY = 200
MAP_INDEX_MIN_SPECIAL = 50


def indexable(spec: dict, index: dict) -> bool:
    k = spec["kind"]
    if k not in INDEXED_KINDS:
        return False
    if k == "city":
        return index["cities"][(spec["scope"], spec["city"])]["n"] >= MAP_INDEX_MIN_CITY
    if k in ("visa", "entry"):
        return index[k].get(spec["scope"], 0) >= MAP_INDEX_MIN_SPECIAL
    return True


def all_urls(index: dict) -> list:
    """(url, lastmod) for every indexable map page, for the sitemap and IndexNow."""
    return [(url_for(s), _bucket_for(s, index).get("seen") or index["built_at"])
            for s in all_specs(index) if indexable(s, index)]


def _bucket_for(spec: dict, index: dict) -> dict:
    k = spec["kind"]
    if k == "root":
        return {"n": index["placed"], "seen": index["built_at"]}
    if k in ("country", "visa", "entry"):
        return index["countries"][spec["scope"]]
    if k in ("city", "centry"):
        return index["cities"][(spec["scope"], spec["city"])]
    if k == "cell":
        return index["cell"][(spec["scope"], spec["field"])]
    return index["ccell"][(spec["scope"], spec["city"], spec["field"])]


# --- the map ------------------------------------------------------------------------------
FINE_MAX_W = 120          # frames up to this many degrees wide draw 0.5-degree land, wider 2
_RUNS: dict = {}


def _land_runs(fine: bool = False) -> list:
    """(x0, y, length, deg) runs of the land bitmap, in degrees from 180W / 90N."""
    if fine not in _RUNS:
        import base64
        d = geo.land(fine)
        runs = []
        if d.get("land"):
            bits, w, h, deg = base64.b64decode(d["land"]), d["land_w"], d["land_h"], d["land_deg"]
            for y in range(h):
                x = 0
                while x < w:
                    if (bits[(y * w + x) >> 3] >> ((y * w + x) & 7)) & 1:
                        x0 = x
                        while x < w and (bits[(y * w + x) >> 3] >> ((y * w + x) & 7)) & 1:
                            x += 1
                        runs.append((x0 * deg, y * deg, (x - x0) * deg, deg))
                    else:
                        x += 1
        _RUNS[fine] = runs
    return _RUNS[fine]


def _frame_runs(vb: tuple) -> list:
    """The land runs inside a frame (x0, y0, w, h in map degrees), cut at cell edges: a
    country frame gets the fine grid and only its own part of the world, so the page carries
    a few KB of land, not the whole planet at four times the detail."""
    x0, y0, w, h = vb
    runs = _land_runs(w <= FINE_MAX_W)
    if w > FINE_MAX_W and x0 <= 0 and x0 + w >= 360:
        return runs
    out = []
    for rx, ry, ln, deg in runs:
        if ry + deg < y0 or ry > y0 + h:
            continue
        a = max(rx, (x0 // deg) * deg)
        b = min(rx + ln, -(-(x0 + w) // deg) * deg)
        if b > a:
            out.append((a, ry, b - a, deg))
    return out


def land_path(vb: tuple = (0, 0, 360, 180)) -> tuple:
    """(path, deg): the frame's land as one SVG path, horizontal runs merged."""
    runs = _frame_runs(vb)
    deg = runs[0][3] if runs else 2

    def n(v):
        return f"{v:g}"
    return "".join(f"M{n(x)} {n(y)}h{n(ln)}v{n(d)}h-{n(ln)}z" for x, y, ln, d in runs), deg


def _view_box(points: list) -> tuple:
    if not points:
        return (0, 6, 360, 142)
    xs = [p[1] + 180 for p in points]
    ys = [90 - p[0] for p in points]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = max(x1 - x0, 36), max(y1 - y0, 22)
    x0, y0 = x0 - (w - (x1 - x0)) / 2, y0 - (h - (y1 - y0)) / 2
    pad = max(w, h) * 0.18
    x0, y0, w, h = x0 - pad, y0 - pad, w + 2 * pad, h + 2 * pad
    if w / h < 1.6:   # keep a landscape frame so phones don't get a tall sliver
        x0 -= (1.6 * h - w) / 2
        w = 1.6 * h
    return (round(x0, 2), round(y0, 2), round(w, 2), round(h, 2))


def map_svg(dots: list, title: str, focus=None) -> str:
    """dots: (lat, lng, n, label, href). focus: [lat, lng] to frame instead of the dots."""
    pts = [focus] if focus else [(d[0], d[1]) for d in dots]
    vb = _view_box(pts)
    if focus:
        x0, y0, w, h = vb
        vb = (x0 - 14, y0 - 9, w + 28, h + 18)
    scale = vb[2] / 360
    land, deg = land_path(vb)
    top = max((d[2] for d in dots), default=1) or 1
    circles, labels, boxes = [], [], []
    for i, (lat, lng, n, label, href) in enumerate(sorted(dots, key=lambda d: -d[2])):
        x, y = round(lng + 180, 2), round(90 - lat, 2)
        r = round(max(0.6, 7 * (n / top) ** 0.5) * max(scale, 0.05), 3)
        dot = f'<circle cx="{x}" cy="{y}" r="{r}"><title>{_e(label)}: {n:,} roles</title></circle>'
        circles.append(f'<a href="{_e(href)}">{dot}</a>' if href else dot)
        if len(labels) < LABELS:
            # Greedy: a label is drawn only where it overlaps no bigger city's label.
            fs = round(4.4 * max(scale, 0.05), 3)
            lx, ly = x + r + fs * 0.3, y + fs * 0.35
            box = (lx, ly - fs, lx + 0.55 * fs * len(label), ly + 0.2 * fs)
            if not any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in boxes):
                boxes.append(box)
                labels.append(f'<text x="{round(lx, 2)}" y="{round(ly, 2)}" font-size="{fs}">{_e(label)}</text>')
    return (f'<svg class="mh-svg" viewBox="{" ".join(str(v) for v in vb)}" role="img" '
            f'aria-label="{_e(title)}" preserveAspectRatio="xMidYMid meet">'
            f'<defs><pattern id="mapdots" width="{deg:g}" height="{deg:g}" patternUnits="userSpaceOnUse">'
            f'<circle cx="{deg / 2:g}" cy="{deg / 2:g}" r="{0.275 * deg:g}"/></pattern></defs>'
            f'<path class="mh-land" d="{land}"/>'
            f'<g class="mh-dots">{"".join(circles)}</g><g class="mh-labels">{"".join(labels)}</g></svg>')


# --- rendering ----------------------------------------------------------------------------
def subject(spec: dict, index: dict) -> tuple[str, str]:
    k = spec["kind"]
    if k == "root":
        return "Job map", "worldwide"
    country = PLACES[spec["scope"]][1]
    where = country
    if spec.get("city"):
        where = f"{index['cities'][(spec['scope'], spec['city'])]['name']}, {country}"
    what = "Jobs"
    if spec.get("field"):
        what = f"{ROOTS[spec['field']][1]} jobs"
    if k == "visa":
        what = "Visa-sponsored jobs"
    if k in ("entry", "centry"):
        what = "Entry-level jobs and internships"
    return what, where


def _crumbs(spec: dict, index: dict) -> list:
    out = [("/map", "Job map")]
    if spec["kind"] == "root":
        return out
    sc = spec["scope"]
    out.append((url_for({"kind": "country", "scope": sc}), PLACES[sc][1]))
    if spec["kind"] in ("visa", "entry"):
        out.append((url_for(spec), "Visa sponsorship" if spec["kind"] == "visa" else "Entry-level"))
    if spec.get("city"):
        out.append((url_for({"kind": "city", "scope": sc, "city": spec["city"]}),
                    index["cities"][(sc, spec["city"])]["name"]))
    if spec["kind"] == "centry":
        out.append((url_for(spec), "Entry-level"))
    if spec.get("field"):
        out.append((url_for(spec), ROOTS[spec["field"]][1]))
    return out


def _dots(spec: dict, index: dict) -> list:
    """The dots a page draws: cities (with their count for this page's field, if any)."""
    k, sc, f = spec["kind"], spec.get("scope"), spec.get("field")
    out = []
    for (csc, slug), c in index["cities"].items():
        if sc and csc != sc:
            continue
        if k == "centry":
            if slug == spec["city"]:
                out.append((c["pt"][0], c["pt"][1], c["entry"], c["name"], url_for({"kind": "city", "scope": csc, "city": slug})))
            continue
        if f:
            cc = index["ccell"].get((csc, slug, f))
            n = cc["n"] if cc else dict(c["fields"]).get(f, 0)
            href = url_for({"kind": "ccell", "scope": csc, "city": slug, "field": f}) if cc else None
        elif k == "visa":
            n, href = c["visa"], url_for({"kind": "city", "scope": csc, "city": slug})
        elif k == "entry":
            n, href = c["entry"], url_for({"kind": "city", "scope": csc, "city": slug})
        else:
            n, href = c["n"], url_for({"kind": "city", "scope": csc, "city": slug})
        if n:
            out.append((c["pt"][0], c["pt"][1], n, c["name"], href))
    return out


def _jobs_twin(spec: dict) -> str | None:
    """The /jobs hub that lists the roles behind this map, when one can exist."""
    k, sc = spec["kind"], spec.get("scope")
    if k == "root":
        return "/jobs"
    if k in ("visa", "entry"):
        return job_hubs.url_for({"kind": k, "scope": sc})
    if k == "centry":
        return job_hubs.url_for({"kind": "cell", "scope": sc, "field": "set:new-grad"})
    if k in ("country", "city"):
        return job_hubs.url_for({"kind": "place", "scope": sc})
    return job_hubs.url_for({"kind": "cell", "scope": sc, "field": spec["field"]})


def _live_focus(spec: dict, index: dict, dots: list):
    """(lat, lng, zoom) the interactive map opens on: the city, the middle of a country's
    cities, or nothing for the world map (the browser then asks where the visitor is)."""
    if spec.get("city"):
        pt = index["cities"][(spec["scope"], spec["city"])]["pt"]
        return (pt[0], pt[1], 9.6)
    if spec["kind"] != "root" and dots:
        tot = sum(d[2] for d in dots) or 1
        return (sum(d[0] * d[2] for d in dots) / tot, sum(d[1] * d[2] for d in dots) / tot, 4.5)
    return ("", "", 1)


def _feed_link(spec: dict) -> str:
    """The app's map view, carrying this page's place, city, field, level and visa (D3, #445):
    sign-up lands on the roles the page showed, not on a blank feed."""
    q = links.intent_query(spec, PLACES, FIELDS)
    return "/feed?view=map" + ("&" + q if q else "")


def _js(value: str) -> str:
    """A string literal that is safe inside an inline <script>."""
    return json.dumps(value).replace("<", "\\u003c")


def render(spec: dict, index: dict, base: str, jobs_index: dict | None = None, script_url: str = "") -> dict:
    what, where = subject(spec, index)
    b = _bucket_for(spec, index)
    k = spec["kind"]
    n = b["n"] if k not in ("visa", "entry", "centry") else (b["entry"] if k == "centry" else index[k][spec["scope"]])
    ref = b.get("seen") or index["built_at"]
    as_of, month = f"{ref.day} {ref:%B %Y}", f"{ref:%B %Y}"
    url = base + url_for(spec)
    h1 = f"{what} map: {where}" if k != "root" else "Job map: where the live roles are"
    title = fit_title(f"{what} in {where} on a map: {n:,} roles ({month})",
                      f"{what} in {where} on a map: {n:,} roles", f"{what} in {where} map",
                      ) if k != "root" else fit_title(f"Job map: {n:,} live roles worldwide ({month})",
                                                      "Job map: live roles worldwide")
    dots = _dots(spec, index)
    focus = index["cities"][(spec["scope"], spec["city"])]["pt"] if spec.get("city") else None
    svg = map_svg(dots, f"{what} in {where}", focus=focus)

    unplaced = index["countries"][spec["scope"]]["unplaced"] if k == "country" else 0
    lede = (f"{n:,} live {what.lower()} in {where}, placed on the map by the city each posting names. "
            f"Every one links to the employer's own application page. Updated {as_of}.")
    if k == "root":
        lede = (f"{index['placed']:,} live roles in {len(index['countries'])} countries, placed by the city each "
                f"posting names, straight from employers' own career sites. Updated {as_of}.")
    meta_desc = fit_description(
        f"Map of {n:,} live {what.lower()} in {where} from employers' own career sites." if k != "root"
        else f"Map of {index['placed']:,} live roles in {len(index['countries'])} countries.",
        f"{b.get('visa', 0):,} state visa sponsorship; {b.get('entry', 0):,} are entry-level.",
        f"Updated {as_of}.")

    stats = [(f"{n:,}", "on this map")]
    if k != "root":   # three phrase tiles, as on the /jobs pages (design brief P3)
        stats += [(f"{b.get('companies', 0):,}", "employers"), (f"{b.get('visa', 0):,}", "state visa sponsorship")]
    stat_html = job_hubs.stat_tiles(stats)

    # City / country list: the crawlable twin of the dots.
    if k == "root":
        rows = sorted(index["countries"].items(), key=lambda x: -x[1]["n"])
        places_html = "".join(
            f'<li><a href="{_e(url_for({"kind": "country", "scope": sc}))}">{_e(PLACES[sc][1])}</a> '
            f'<span>{c["n"]:,}</span></li>' for sc, c in rows)
        list_h2 = "Countries"
    else:
        rows = sorted(dots, key=lambda d: -d[2])[:60]
        places_html = "".join(
            (f'<li><a href="{_e(h)}">{_e(lbl)}</a> ' if h else f"<li>{_e(lbl)} ") + f"<span>{c:,}</span></li>"
            for _a, _b, c, lbl, h in rows)
        list_h2 = "Cities"

    top = b.get("top") or []
    top_html = ("<h2>Hiring the most here</h2><ul class=\"hub-links\">" +
                "".join(f"<li>{_e(co)} <span>{c:,}</span></li>" for co, c in top) + "</ul>") if top else ""

    related = _related(spec, index)
    rel_html = ("<h2>More maps</h2><ul class=\"hub-links\">" +
                "".join(f'<li><a href="{_e(u)}">{_e(lbl)}</a> <span>{c:,}</span></li>' for u, lbl, c in related)
                + "</ul>") if related else ""
    twin = _jobs_twin(spec)
    if twin and jobs_index is not None and twin != "/jobs":
        if job_hubs.resolve(twin, jobs_index) is None:
            twin = None
    twin_html = f'<a class="mh-btn alt" href="{_e(twin)}">See the roles as a list</a>' if twin else ""
    note = ("Roles that are remote, offered in several cities, or whose location names no city we can "
            "place unambiguously are not drawn on the map")
    note += f" ({unplaced:,} in {PLACES[spec['scope']][1]})." if unplaced else "."

    live = _live_focus(spec, index, dots)
    live_js = (f'<script src="{_e(script_url)}" defer></script><script>'
               "addEventListener('DOMContentLoaded',function(){var h=document.getElementById('jmhost');"
               "if(!h||!window.JobMap)return;var la=h.dataset.lat,ln=h.dataset.lng;"
               f"JobMap.mount(h,{{signinHref:{_js(_feed_link(spec))},"
               "focus:la?{lat:+la,lng:+ln,z:+h.dataset.z}:null,geolocate:!la,auth:{state:'anon'},float:true,"
               f"applyGate:{'true' if APPLY_SIGNIN_GATE else 'false'}}});}});"
               "</script>") if script_url else ""
    share_js = ("<script>document.addEventListener('click',function(e){var b=e.target.closest('[data-mapshare]');if(!b)return;"
                "var u=b.getAttribute('data-mapshare');if(navigator.share){navigator.share({title:document.title,url:u}).catch(function(){});return;}"
                "if(navigator.clipboard)navigator.clipboard.writeText(u).then(function(){b.textContent='Link copied';},function(){b.textContent=u;});"
                "else b.textContent=u;});</script>")
    # With the interactive map coming, the box shows a quiet placeholder until the street map is
    # drawn; the dotted sketch is for visitors without JavaScript only (and crawlers), never a
    # stand-in someone tries to zoom.
    host_html = (f'<div class="mh-skel" role="status"><span>Loading the street map…</span></div><noscript>{svg}</noscript>'
                 if script_url else svg)
    body = f"""
<div class="mh-stage"><div class="mh-head">
<nav class="hub-crumbs">{' › '.join(f'<a href="{_e(u)}">{_e(lbl)}</a>' for u, lbl in _crumbs(spec, index))}</nav>
<h1>{_e(h1)}</h1>
<p class="hub-lede">{_e(lede)}</p>
<div class="mh-acts"><a class="mh-btn" href="{_e(_feed_link(spec))}" data-carry>See jobs for you →</a><button type="button" class="mh-btn alt" data-mapshare="{_e(url)}?utm_source=share&amp;utm_medium=map">Share</button></div></div>
<figure class="mh-fig"><div id="jmhost" class="mh-live" data-lat="{live[0]}" data-lng="{live[1]}" data-z="{live[2]}">{host_html}</div><figcaption>{_e(note)}</figcaption></figure></div>{live_js}{share_js}
<div class="hub-stats">{stat_html}</div>
<div class="mh-cta"><a class="mh-btn" href="{_e(_feed_link(spec))}" data-carry>See jobs for you →</a>{twin_html}</div>
<p class="mh-share">Share this map: <a href="{_e(url)}">{_e(url.split('://', 1)[-1])}</a></p>
<h2>{list_h2}</h2>
<ul class="hub-links">{places_html}</ul>
{top_html}
{rel_html}
<p class="hub-meta">Source: Employed's index of live roles on employers' own career sites and applicant-tracking systems. City coordinates: GeoNames (CC BY 4.0). Last checked {as_of}.</p>
"""
    jsonld = [
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": lbl, "item": base + u}
            for i, (u, lbl) in enumerate(_crumbs(spec, index))]},
        {"@context": "https://schema.org", "@type": "CollectionPage", "name": h1,
         "description": meta_desc, "url": url, "dateModified": ref.isoformat()},
    ]
    page = {"title": title, "description": meta_desc, "canonical": url, "body": body,
            "jsonld": jsonld, "modified": ref, "og_image": base + og_path(spec)}
    if not indexable(spec, index):
        page["head_extra"] = '<meta name="robots" content="noindex, follow">'
    return page


def _related(spec: dict, index: dict) -> list:
    k, sc = spec["kind"], spec.get("scope")
    out = []
    if k == "root":
        return [(url_for({"kind": "city", "scope": s, "city": c}), f"{v['name']}, {PLACES[s][1]}", v["n"])
                for (s, c), v in sorted(index["cities"].items(), key=lambda x: -x[1]["n"])[:24]]
    b = index["countries"][sc]
    if k != "visa" and sc in index["visa"]:
        out.append((url_for({"kind": "visa", "scope": sc}), f"Visa sponsorship · {PLACES[sc][1]}", index["visa"][sc]))
    if k != "entry" and sc in index["entry"]:
        out.append((url_for({"kind": "entry", "scope": sc}), f"Entry-level · {PLACES[sc][1]}", index["entry"][sc]))
    if spec.get("city"):
        c = index["cities"][(sc, spec["city"])]
        if k == "city" and c["entry"] >= MAP_MIN_SPECIAL:
            out.append((url_for({"kind": "centry", "scope": sc, "city": spec["city"]}),
                        f"Entry-level · {c['name']}", c["entry"]))
        out += [(url_for({"kind": "ccell", "scope": sc, "city": spec["city"], "field": f}),
                 f"{ROOTS[f][1]} · {c['name']}", index["ccell"][(sc, spec["city"], f)]["n"])
                for f, _n in c["fields"] if f != spec.get("field") and (sc, spec["city"], f) in index["ccell"]][:12]
    else:
        out += [(url_for({"kind": "cell", "scope": sc, "field": f}), f"{ROOTS[f][1]} · {PLACES[sc][1]}",
                 index["cell"][(sc, f)]["n"])
                for f, _n in b["fields"] if f != spec.get("field") and (sc, f) in index["cell"]][:12]
    if spec.get("field"):
        others = sorted(((s, v["n"]) for (s, f), v in index["cell"].items() if f == spec["field"] and s != sc),
                        key=lambda x: -x[1])[:8]
        out += [(url_for({"kind": "cell", "scope": s, "field": spec["field"]}),
                 f"{ROOTS[spec['field']][1]} · {PLACES[s][1]}", n) for s, n in others]
    return out


MAP_CSS = """
.mh-fig{margin:18px 0 6px;border:2px solid var(--line,#14110F);background:var(--surface,#fff)}
.mh-svg{display:block;width:100%;height:auto;max-height:70vh}
.mh-land{fill:url(#mapdots)}.mh-svg pattern circle{fill:#D8D0BC}
.mh-dots circle{fill:#14110F;fill-opacity:.72;stroke:#CCFF33;stroke-width:.15}
.mh-dots a:hover circle,.mh-dots a:focus circle{fill:#4B3FFF;fill-opacity:1}
.mh-labels text{fill:#14110F;font-family:inherit;font-weight:700;paint-order:stroke;stroke:#fff;stroke-width:.4px}
.mh-fig figcaption{font-size:12px;opacity:.8;padding:6px 10px;border-top:1px solid var(--line-soft,#E0DACB)}
.mh-share{font-size:14px;margin:6px 0 0;overflow-wrap:anywhere}
.mh-cta{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0 10px}
.mh-btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:10px 18px;border:2px solid var(--line,#14110F);background:var(--lime,#CCFF33);color:#14110F;font-weight:800;text-decoration:none;box-shadow:3px 3px 0 var(--line,#14110F)}
.mh-btn.alt{background:var(--surface,#fff);color:var(--text,#14110F);font-weight:700}
.mh-btn:hover,.mh-btn:focus-visible{transform:translate(-1px,-1px);box-shadow:4px 4px 0 var(--line,#14110F)}
@media (max-width:560px){.mh-cta{flex-direction:column}.mh-btn{width:100%}}
/* The map is edge to edge and, on a wide screen, the height of the window, with the title as a
   card over its lower left (the widget's own panels sit above that card). */
html{overflow-x:clip}
.mh-stage{position:relative;width:100vw;margin-left:calc(50% - 50vw)}
.mh-head{padding:0 24px}
.mh-stage .mh-fig{margin:10px 0 6px;border-width:2px 0}
.mh-acts{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.mh-acts .mh-btn{min-height:40px;padding:6px 14px;font:800 14px/1.2 inherit;font-family:inherit;cursor:pointer}
/* Phones: the map takes the screen. The heading is a short strip above it, and the sign-up
   button is the one docked over the map. */
@media (max-width:900px){
  .hub-doc:has(.mh-stage){padding-top:0}
  .mh-stage{display:flex;flex-direction:column;height:calc(100dvh - 66px);min-height:520px}
  .mh-head{padding:6px 16px 8px}
  .mh-head .hub-crumbs{display:none}
  .mh-head h1{font-size:18px;margin:4px 0}
  .mh-head .hub-lede{font-size:13px;line-height:1.4;margin:0;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  .mh-head .mh-acts{display:none}
  .mh-stage .mh-fig{flex:1;min-height:0;display:flex;flex-direction:column;margin:0}
  .mh-stage .mh-live{flex:1;height:auto;min-height:0}
  .mh-stage figcaption{display:none}
}
@media (min-width:901px){
  .hub-doc:has(.mh-stage){padding-top:0}
  .mh-stage .mh-fig{margin-top:0}
  .mh-stage .mh-live{height:calc(100dvh - 66px);min-height:520px}
  .mh-head{position:absolute;left:12px;top:calc(100dvh - 66px - 12px);transform:translateY(-100%);z-index:6;box-sizing:border-box;width:min(380px,32vw);padding:10px 14px 12px;background:var(--surface,#fff);border:2px solid var(--line,#14110F);box-shadow:4px 4px 0 var(--line,#14110F)}
  .mh-head h1{font-size:22px;margin:6px 0}
  .mh-head .hub-lede{font-size:13px;line-height:1.45;margin:0}
  /* The card already has the sign-up button. */
  .mh-stage .jm-dock{display:none}
}
.mh-live{height:min(72vh,640px);min-height:420px;position:relative;--jm-bg:#dfe8ec;--jm-land:#faf7ee;--jm-coast:#b9b19a;--jm-line:var(--line,#14110F);--jm-ink:var(--text,#14110F);--jm-surface:var(--surface,#fff);--jm-muted:var(--muted,#5b554f)}
.mh-live>svg,.mh-live>noscript>svg{position:absolute;inset:0;width:100%;height:100%;max-height:none}
.mh-skel{position:absolute;inset:0;display:grid;place-items:center;border:2px solid var(--line,#14110F);background:linear-gradient(100deg,var(--jm-bg) 30%,var(--jm-land) 50%,var(--jm-bg) 70%) 0 0/300% 100%;animation:mhsk 1.6s linear infinite}
.mh-skel span{font:600 13px system-ui,sans-serif;color:var(--muted,#5b554f);background:var(--bg,#FFF9EC);padding:6px 10px;border:1.5px solid var(--line,#14110F)}
@keyframes mhsk{to{background-position:-300% 0}}@media (prefers-reduced-motion:reduce){.mh-skel{animation:none}}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .mh-dots circle{fill:#CCFF33;stroke:#14110F}
 :root:not([data-theme=light]) .mh-labels text{fill:#F5F1E6;stroke:#14110F}}
:root[data-theme=dark] .mh-dots circle{fill:#CCFF33;stroke:#14110F}
:root[data-theme=dark] .mh-labels text{fill:#F5F1E6;stroke:#14110F}
"""


# --- share image (og:image) ---------------------------------------------------------------
# Link previews (WhatsApp, Instagram DMs, X, LinkedIn, Slack) show a raster image, never an
# SVG, and a map of the place someone was sent to is what makes the link get opened. Drawn
# with the standard library only (zlib + struct): the image needs no new dependency, and
# no text, since the preview card already prints og:title under it.
OG_W, OG_H = 1200, 630
_BG, _LAND, _DOT, _RING, _BAR = (b"\xff\xf9\xec", b"\xd8\xd0\xbc", b"\x14\x11\x0f", b"\xcc\xff\x33", b"\x14\x11\x0f")
_PNG_CACHE: dict = {}
PNG_CACHE_MAX = 400


def map_png(dots: list, focus=None) -> bytes:
    import struct
    import zlib
    w, h = OG_W, OG_H
    bar = 14
    pts = [focus] if focus else [(d[0], d[1]) for d in dots]
    vx, vy, vw, vh = _view_box(pts)
    if focus:
        vx, vy, vw, vh = vx - 14, vy - 9, vw + 28, vh + 18
    ih = h - bar
    s = min(w / vw, ih / vh)
    ox, oy = (w - vw * s) / 2, (ih - vh * s) / 2
    row = w * 3
    buf = bytearray(_BG * (w * h))
    buf[ih * row:] = _BAR * (w * bar)

    def span(y, xa, xb, color):
        if 0 <= y < ih:
            xa, xb = max(0, xa), min(w, xb)
            if xb > xa:
                buf[y * row + xa * 3: y * row + xb * 3] = color * (xb - xa)

    def disc(cx, cy, rad, color):
        for y in range(int(cy - rad), int(cy + rad) + 1):
            dy = y + 0.5 - cy
            if dy * dy <= rad * rad:
                dx = (rad * rad - dy * dy) ** 0.5
                span(y, int(cx - dx), int(cx + dx) + 1, color)

    # Land as a grid of dots, one per bitmap cell: reads as a deliberate dotted map at any
    # zoom, where filled cells would turn into blocks on a country page.
    for x0, y0, ln, deg in _frame_runs((vx, vy, vw, vh)):
        cy = oy + (y0 + deg / 2 - vy) * s
        if cy < -deg * s or cy > ih + deg * s:
            continue
        for k in range(int(ln // deg)):
            cx = ox + (x0 + k * deg + deg / 2 - vx) * s
            if -deg * s < cx < w + deg * s:
                disc(cx, cy, max(0.8, 0.36 * deg * s), _LAND)

    top = max((d[2] for d in dots), default=1) or 1
    for lat, lng, n, _label, _href in sorted(dots, key=lambda d: d[2]):
        cx, cy = ox + (lng + 180 - vx) * s, oy + (90 - lat - vy) * s
        r = max(4.0, (46 if s < 5 else 30) * (n / top) ** 0.5)
        disc(cx, cy, r + 3, _RING)
        disc(cx, cy, r, _DOT)

    raw = b"".join(b"\x00" + bytes(buf[y * row:(y + 1) * row]) for y in range(h))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def og_path(spec: dict) -> str:
    return "/og" + url_for(spec) + ".png"


def render_png(path: str, index: dict) -> bytes | None:
    """The share image for /og/map[/...].png, or None. Cached per index build."""
    if not (path.startswith("/og/map") and path.endswith(".png")):
        return None
    spec = resolve(path[3:-4], index)
    if spec is None:
        return None
    key = (url_for(spec), index["built_at"])
    if key in _PNG_CACHE:
        return _PNG_CACHE[key]
    focus = index["cities"][(spec["scope"], spec["city"])]["pt"] if spec.get("city") else None
    png = map_png(_dots(spec, index), focus=focus)
    if len(_PNG_CACHE) >= PNG_CACHE_MAX:
        _PNG_CACHE.pop(next(iter(_PNG_CACHE)))
    _PNG_CACHE[key] = png
    return png


# --- IndexNow -----------------------------------------------------------------------------
INDEXNOW_TARGET: dict = {}   # {"base": ..., "key": ...}, set by dashboard.py
_indexnow = {"at": 0.0}


def submit_indexnow(index: dict, base: str, key: str, post=None) -> int:
    """Same contract as job_hubs.submit_indexnow, for the map pages; at most once a day."""
    import json
    import urllib.request
    if time.time() - _indexnow["at"] < job_hubs.INDEXNOW_EVERY_S:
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
