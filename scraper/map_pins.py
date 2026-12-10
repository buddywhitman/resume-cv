"""The interactive job map's data: where live roles are, by city and by employer.

Two levels, both built once per few hours off the request path and then served from memory:

  cities()   one pin per city: point, name, role count and the logos of its biggest employers.
             Small enough to send once to every visitor (cached hard at the edge).
  place()    the employer pins inside one city (what the map shows when zoomed in), so the
             client only fetches the cities in view.
  jobs()     the roles behind one pin, from the database, a page at a time.

A role with several locations ("Bengaluru; Mumbai") appears at every one it names. An employer
can register named offices in `company_offices` (see scripts/maintenance/import_offices.py);
a posting whose location text contains an office's label is placed at that office, which is how
"Microsoft Research, Lavelle Road" and the other Microsoft Bengaluru campuses become different
pins. Without offices the pin is the employer in the city.

Nothing here is per-user. Free and logged-out limits are applied where the roles are listed
(dashboard.py), never in the pins, so the whole map can be public and cacheable.
"""
import gzip
import json
import math
import os
import re
import threading
import time
from collections import Counter, defaultdict

import geo
import job_hubs

INDEX_TTL_S = 6 * 3600
LOGO_TOP = 3
MAX_LOCS_PER_CITY = 400
_SPLIT = re.compile(r"\s*[;|]\s*|\s+/\s+")

INDEX_SQL = f"""
SELECT company, location, location_scope, COUNT(*), MAX(industry_domain)
FROM jobs
WHERE {job_hubs.LIVE_DIRECT} AND location IS NOT NULL AND location <> ''
GROUP BY 1, 2, 3
"""
OFFICES_SQL = "SELECT company, label, lat, lng FROM company_offices"

_LOCALITIES = None


def _localities():
    """data/localities.json: ([(name, (lat, lng))], max_km). Longest names first so
    "electronic city phase 2" cannot lose to a shorter area."""
    global _LOCALITIES
    if _LOCALITIES is None:
        try:
            with open(os.path.join(os.path.dirname(__file__), "data", "localities.json"), encoding="utf-8") as f:
                d = json.load(f)
            areas = sorted(((k, tuple(v)) for k, v in d["areas"].items()), key=lambda kv: -len(kv[0]))
            _LOCALITIES = (areas, float(d.get("max_km", 45)))
        except Exception:
            _LOCALITIES = ([], 0.0)
    return _LOCALITIES


def _km(a, b) -> float:
    dlat = math.radians(b[0] - a[0])
    dlng = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371.0 * math.hypot(dlat, dlng)


def locality_for(text: str, city_pt):
    """(area name, [lat, lng]) when the location text names a known business district that is
    near the city it resolved to, else None."""
    areas, max_km = _localities()
    low = (text or "").lower()
    for name, pt in areas:
        if re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", low) and _km(city_pt, pt) <= max_km:
            return name, list(pt)
    return None


OFFICE_CITY_KM = 40      # an office belongs to a city when it is this close to the city's point
OFFICE_AREA_KM = 6       # ...and to a named district when this close to the district's point


def osm_offices():
    """data/offices_osm.json (scripts/maintenance/fetch_osm_city_offices.py): (company, label, lat, lng)
    rows from OpenStreetMap, used alongside the company_offices table."""
    try:
        with open(os.path.join(os.path.dirname(__file__), "data", "offices_osm.json"), encoding="utf-8") as f:
            d = json.load(f)
        return [(o["company"], o["label"], o["lat"], o["lng"]) for o in d.get("offices", [])]
    except Exception:
        return []


_INDEX: dict = {"data": None, "at": 0.0}
_lock = threading.Lock()


def _key(csc: str, pt) -> str:
    return f"{csc}:{pt[0]:.2f}:{pt[1]:.2f}"


def build(rows, offices=(), logo_for=None) -> dict:
    """rows: (company, location, scope, n, domain). Pure, so it is testable without a database.
    offices: (company, label, lat, lng). logo_for(company) -> domain or ""."""
    logo_for = logo_for or (lambda c: "")
    by_company = defaultdict(list)
    for company, label, lat, lng in offices:
        if label:
            by_company[(company or "").lower()].append((label.lower(), (float(lat), float(lng)), label))
    cities, name_votes, cache = {}, defaultdict(Counter), {}
    for company, loc, sc, n, domain in rows:
        parts = [p for p in _SPLIT.split(loc) if p] or [loc]
        seen = set()
        for part in parts:
            ck = (part, sc)
            if ck not in cache:
                cache[ck] = geo.job_place(part, sc)
            hit = cache[ck]
            if not hit:
                continue
            csc, seg, state, pt = hit
            city_key = _key(csc, pt)
            # Where this posting's roles go, best evidence first:
            # 1. an office whose label the location text names ("Microsoft Research, Lavelle Road");
            # 2. the employer's offices near a district the text names ("Whitefield");
            # 3. every office the employer has in this city (we cannot tell which team sits where,
            #    so each of its real buildings shows all of its roles in the city);
            # 4. the named district, else the city itself.
            low = part.lower()
            near = [(lab, opt, original) for lab, opt, original in by_company.get((company or "").lower(), ())
                    if _km(pt, opt) <= OFFICE_CITY_KM]
            targets = [(original, list(opt), None) for lab, opt, original in near if lab in low][:1]
            loc_hit = None
            if not targets:
                loc_hit = locality_for(part, pt) or locality_for(loc, pt)
                if loc_hit and near:
                    targets = [(original, list(opt), None) for lab, opt, original in near
                               if _km(loc_hit[1], opt) <= OFFICE_AREA_KM]
            if not targets and near:
                targets = [(original, list(opt), None) for lab, opt, original in near]
            if not targets:
                targets = [(None, loc_hit[1], loc_hit[0]) if loc_hit else (None, pt, None)]
            # An office is its label AND its point: OSM often names several of a company's buildings
            # with just the company name, and those must stay separate pins, not one pin counted twice.
            idents = [(city_key, company, t[0] or t[2], tuple(t[1])) for t in targets]
            if idents[0] in seen:
                continue
            seen.update(idents)
            c = cities.setdefault(city_key, {"k": city_key, "pt": pt, "scope": csc, "n": 0,
                                             "cos": {}, "locs": Counter()})
            name_votes[city_key][seg.title()] += n
            c["n"] += n
            c["locs"][loc] += n
            for pin_name, pin_pt, area in targets:
                co_key = (company, pin_name or area, tuple(pin_pt))
                co = c["cos"].setdefault(co_key, {"co": company, "n": 0, "w": 0.0, "pt": pin_pt,
                                                  "office": pin_name, "area": area, "of": len(targets)})
                co["n"] += n
                co["w"] += n / len(targets)     # clusters add weights, so a role counts once
                co["of"] = max(co["of"], len(targets))
    out_cities, by_city = [], {}
    for ck, c in cities.items():
        top = sorted(c["cos"].values(), key=lambda x: -x["n"])
        name = name_votes[ck].most_common(1)[0][0]
        out_cities.append({
            "k": ck, "lat": round(c["pt"][0], 3), "lng": round(c["pt"][1], 3), "name": name,
            "cc": c["scope"], "n": c["n"],
            "top": [[x["co"], logo_for(x["co"])] for x in top[:LOGO_TOP]],
        })
        by_city[ck] = {
            "k": ck, "name": name, "cc": c["scope"], "n": c["n"],
            "pins": [{"co": x["co"], "logo": logo_for(x["co"]), "n": x["n"],
                      "lat": round(x["pt"][0], 4), "lng": round(x["pt"][1], 4),
                      **({"office": x["office"]} if x["office"] else {}),
                      **({"w": round(x["w"], 2), "of": x["of"]} if x.get("of", 1) > 1 else {}),
                      **({"area": x["area"]} if x.get("area") else {})} for x in top[:600]],
            "locs": [l for l, _ in c["locs"].most_common(MAX_LOCS_PER_CITY)],
        }
    out_cities.sort(key=lambda x: -x["n"])
    payload = json.dumps({"cities": out_cities, "total": sum(c["n"] for c in out_cities)},
                         ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    top_cc = {}
    for c in out_cities:            # out_cities is sorted by roles, so the first per country is its densest
        top_cc.setdefault(c["cc"], c)
    return {"pins": payload, "pins_gz": gzip.compress(payload, compresslevel=9),
            "by_city": by_city, "top_cc": top_cc, "cities": out_cities, "built": time.time()}


def _build_from_db(pool, logo_for=None) -> dict:
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute(INDEX_SQL)
            rows = cur.fetchall()
        offices = []
        try:
            with conn.cursor() as cur:
                cur.execute(OFFICES_SQL)
                offices = cur.fetchall()
        except Exception:
            conn.rollback()          # the table is optional
        conn.rollback()
    finally:
        pool.putconn(conn)
    return build(rows, list(offices) + osm_offices(), logo_for)


def get_index(pool, logo_for=None):
    """Cached; a stale index is served while a refresh runs in the background."""
    data, age = _INDEX["data"], time.time() - _INDEX["at"]
    if data is not None and age < INDEX_TTL_S:
        return data
    if _lock.acquire(blocking=data is None):
        def refresh():
            try:
                _INDEX["data"], _INDEX["at"] = _build_from_db(pool, logo_for), time.time()
            except Exception:
                pass
            finally:
                _lock.release()
        if data is None:
            refresh()
        else:
            threading.Thread(target=refresh, daemon=True).start()
    return _INDEX["data"]


def home(index: dict, country: str = "", lat=None, lng=None):
    """Where a visitor's map should open when they have not shared a location: the densest city
    within ~200 km of their IP position when the edge gave us one, else the densest city in their
    IP country. None when nothing is known (the map then stays on the world view)."""
    idx = index or {}
    if lat is not None and lng is not None:
        near = [c for c in idx.get("cities", ()) if _km((lat, lng), (c["lat"], c["lng"])) <= 200]
        if near:
            c = max(near, key=lambda x: x["n"])
            return {"lat": c["lat"], "lng": c["lng"], "z": 8, "name": c["name"], "src": "ip"}
        return {"lat": lat, "lng": lng, "z": 6, "name": "", "src": "ip"}
    cc = (country or "").lower()
    cc = {"gb": "uk", "in": "india"}.get(cc, cc)      # the job scopes are not all ISO codes
    c = idx.get("top_cc", {}).get(cc)
    if c:
        return {"lat": c["lat"], "lng": c["lng"], "z": 6, "name": c["name"], "src": "country"}
    return None


def place(index: dict, key: str):
    return (index or {}).get("by_city", {}).get(key)


JOBS_SQL = f"""
SELECT id, title, company, location, role_type, COALESCE(posted_at, ''),
       EXTRACT(EPOCH FROM (NOW() - COALESCE(last_seen_at, scraped_at)))::int / 60
FROM jobs
WHERE {job_hubs.LIVE_DIRECT} AND location = ANY(%s) {{co}}
ORDER BY COALESCE(last_seen_at, scraped_at) DESC, id DESC
LIMIT %s OFFSET %s
"""


def jobs(pool, index: dict, key: str, company: str = "", limit: int = 20, offset: int = 0):
    """The roles at one city (optionally one employer). Rows for the client to draw as cards."""
    p = place(index, key)
    if not p:
        return None
    limit = max(1, min(int(limit), 50))
    sql = JOBS_SQL.format(co="AND company = %s" if company else "")
    args = [p["locs"]] + ([company] if company else []) + [limit, max(0, int(offset))]
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        conn.rollback()
    finally:
        pool.putconn(conn)
    return [{"id": r[0], "role": r[1], "co": r[2], "city": r[3], "type": r[4], "mins": r[6]} for r in rows]
