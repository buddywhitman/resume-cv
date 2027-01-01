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
import zlib
from array import array
from collections import Counter, defaultdict

import geo
import job_hubs
from functools import lru_cache

INDEX_TTL_S = 6 * 3600
LOGO_TOP = 3
SEG_MIN_CITY = 3          # a city this small has no breakdown worth the bytes; the client counts it as all-or-nothing
MAX_LOCS_PER_CITY = 400
_SPLIT = re.compile(r"\s*[;|]\s*|\s+/\s+")

INDEX_SQL = f"""
SELECT company, location, location_scope, COUNT(*), industry_domain, work_arrangement, role_type,
       replace(employment_type, '-', '_'), visa_supported IS TRUE,
       CASE WHEN scraped_at > NOW() - INTERVAL '1 day' THEN 1 WHEN scraped_at > NOW() - INTERVAL '7 days' THEN 7
            WHEN scraped_at > NOW() - INTERVAL '30 days' THEN 30 ELSE 0 END
FROM jobs
WHERE {job_hubs.LIVE_DIRECT} AND location IS NOT NULL AND location <> ''
GROUP BY 1, 2, 3, 5, 6, 7, 8, 9, 10
"""
OFFICES_SQL = "SELECT company, label, lat, lng FROM company_offices"

_LOCALITIES = None
_PARK_KEYS = set()      # the names in _LOCALITIES that came from a parks file (a building cluster)

# "What can I apply for?": every city carries its role counts split by how the work is done and by
# experience level, so the map re-counts itself in the browser from the one shared payload (no query
# per visitor). A role whose posting does not say is counted under "unknown", never guessed.
WORK = ("onsite", "hybrid", "remote")
LEVEL_OF = {"internship": 0, "new_grad": 0, "junior": 1}      # everything else with a type is 2


def segment(arrangement, role_type) -> tuple:
    """(work code 0-3, level code 0-3); 3 means the posting does not say."""
    a = (arrangement or "").strip().lower()
    w = WORK.index(a) if a in WORK else 3
    r = (role_type or "").strip().lower()
    return w, (LEVEL_OF.get(r, 2) if r else 3)


# The signed-in map's extra filters, beyond work and level. Closed vocabularies: a value outside
# them is dropped, so nothing typed reaches the SQL or the cache key.
LEVEL_ROLES = (("internship", "new_grad"), ("junior",))      # level 2 is every other stated type
FIELDS = ("tech", "data", "ai_ml", "devops_cloud", "security", "embedded", "hardware_engineering", "product",
          "design_media", "business", "marketing", "finance", "consulting", "operations", "hr_people",
          "law_policy", "life_sciences", "research")
ROLES = ("internship", "new_grad", "junior", "mid", "senior", "lead_exec", "founding_engineer")
JOB_TYPES = ("full_time", "part_time", "contract", "internship", "apprenticeship", "trainee", "fellowship", "freelance")
AGES = (1, 7, 30)
EXTRA = ("field", "role", "type", "visa", "age", "skill")    # offered to signed-in people only
MAX_SKILLS = 12
_SKILL = re.compile(r"[a-z0-9][a-z0-9 .+#/&()-]{0,39}")


def parse_filters(query: dict) -> dict:
    """{} when nothing is asked. query is parse_qs output: w=0..2, l=0..2, field/role/type=a,b,
    visa=1, age=1|7|30, skill=python,sql (any of them)."""
    out = {}
    for k in ("w", "l"):
        v = (query.get(k) or [""])[0]
        if v in ("0", "1", "2"):
            out[k] = int(v)
    for k, allowed in (("field", FIELDS), ("role", ROLES), ("type", JOB_TYPES)):
        picked = tuple(sorted(set((query.get(k) or [""])[0].split(",")) & set(allowed)))
        if picked:
            out[k] = picked
    if (query.get("visa") or [""])[0] == "1":
        out["visa"] = True
    age = (query.get("age") or [""])[0]
    if age in ("1", "7", "30"):
        out["age"] = int(age)
    skills = {x.strip().lower() for x in (query.get("skill") or [""])[0].split(",")}
    skills = tuple(sorted(x for x in skills if _SKILL.fullmatch(x)))[:MAX_SKILLS]
    if skills:
        out["skill"] = skills
    return out


def where(filters: dict) -> tuple:
    """(SQL to append to a jobs WHERE, its parameters)."""
    sql, args = [], []
    if "w" in filters:
        sql.append("work_arrangement = %s"); args.append(WORK[filters["w"]])
    if "l" in filters:
        if filters["l"] < 2:
            sql.append("role_type = ANY(%s)"); args.append(list(LEVEL_ROLES[filters["l"]]))
        else:
            sql.append("role_type <> '' AND role_type <> ALL(%s)"); args.append([r for g in LEVEL_ROLES for r in g])
    for key, column in (("field", "industry_domain"), ("role", "role_type"),
                        ("type", "replace(employment_type, '-', '_')")):
        if key in filters:
            sql.append(f"{column} = ANY(%s)"); args.append(list(filters[key]))
    if filters.get("visa"):
        sql.append("visa_supported IS TRUE")
    if "age" in filters:
        sql.append("scraped_at > NOW() - make_interval(days => %s)"); args.append(filters["age"])
    if "skill" in filters:      # stored as written ("Python"), so each value is compared in lower case
        sql.append("EXISTS (SELECT 1 FROM unnest(tech_stack) AS sk WHERE LOWER(sk) = ANY(%s))"); args.append(list(filters["skill"]))
    return "".join(f" AND {c}" for c in sql), args


def _matches(facet: tuple, filters: dict) -> bool:
    w, l, field, role, kind, visa, age = facet
    return (("w" not in filters or w == filters["w"]) and ("l" not in filters or l == filters["l"])
            and ("field" not in filters or field in filters["field"])
            and ("role" not in filters or role in filters["role"])
            and ("type" not in filters or kind in filters["type"])
            and (not filters.get("visa") or visa)
            and ("age" not in filters or 0 < age <= filters["age"]))


_COUNTS = {}
_WANTED = {}


def _wanted(index: dict, filters: dict) -> list:
    """For each facet number: does it match? Remembered, because every city in view asks again."""
    key = (index.get("built"), tuple(sorted(filters.items())))
    hit = _WANTED.get(key)
    if hit is None:
        hit = [_matches(f, filters) for f in index.get("facet_list", ())]
        if len(_WANTED) >= 40:
            _WANTED.clear()
        _WANTED[key] = hit
    return hit


def _skill_groups(ix, filters: dict) -> list:
    """[(company, location, scope, roles)] asking for one of the skills and passing the other filters,
    read from the feed's in-memory index: a skill is on no facet, and asking the database would read
    every role."""
    import numpy as np
    import feed_index
    keep = ix.alive & (ix.agg == 0) & feed_index._csr_any(ix.skills_ptr, ix.skills_codes, ix.v_skill.mask(filters["skill"]))
    if "w" in filters:
        keep &= ix.v_arr.mask([WORK[filters["w"]]])[ix.arr]
    if "l" in filters:
        if filters["l"] < 2:
            keep &= ix.v_rt.mask(LEVEL_ROLES[filters["l"]])[ix.rt]
        else:
            keep &= ~ix.v_rt.mask([feed_index.NULL, "", *(r for g in LEVEL_ROLES for r in g)])[ix.rt]
    if "role" in filters:
        keep &= ix.v_rt.mask(filters["role"])[ix.rt]
    if "field" in filters:
        keep &= ix.v_dom.mask(filters["field"])[ix.dom]
    if "type" in filters:
        keep &= ix.v_emp.mask([v for t in filters["type"] for v in (t, t.replace("_", "-"))])[ix.emp]
    if filters.get("visa"):
        keep &= ix.visa == 1
    if "age" in filters:
        keep &= ix.scraped > time.time() - filters["age"] * 86400
    rows = np.flatnonzero(keep)
    if not len(rows):
        return []
    trio = np.stack((ix.company[rows].astype(np.int64), ix.loc[rows].astype(np.int64), ix.scope[rows].astype(np.int64)), axis=1)
    uniq, n = np.unique(trio, axis=0, return_counts=True)
    co, loc, scope = ix.v_company.values, ix.v_loc.values, ix.v_scope.values
    return [(co[a], loc[b], "" if scope[c] == feed_index.NULL else scope[c], int(k))
            for (a, b, c), k in zip(uniq.tolist(), n.tolist()) if loc[b]]


_SKILL_CITIES = {}


def _skill_cities(index: dict, filters: dict, ix) -> dict:
    """{city key: {(company, point): roles}} for a skill filter. Points are the pins of build()."""
    key = (index.get("built"), ix.loaded_at, tuple(sorted(filters.items())))
    hit = _SKILL_CITIES.get(key)
    if hit is None:
        hit, places, homes = {}, {}, index.get("homes", {})
        for company, loc, scope, n in _skill_groups(ix, filters):
            seen, placed = set(), False
            for part in [x for x in _SPLIT.split(loc) if x] or [loc]:
                if (part, scope) not in places:
                    places[(part, scope)] = geo.job_place(part, scope)
                at = places[(part, scope)]
                if at:
                    placed = True
                    seen.update((_key(at[0], at[3]), _pt4(t[1])) for t in _targets(index["by_company"], company, part, loc, at[3]))
            if not placed and geo.names_only_a_country(loc):
                seen.update((homes[tuple(t[1])][1], _pt4(t[1])) for t in _country_targets(index["by_company"], homes, company, scope)
                            if tuple(t[1]) in homes)
            for city in {c for c, _ in seen}:
                pins = hit.setdefault(city, {"n": 0, "pins": Counter()})
                pins["n"] += n
                for c, pt in seen:
                    if c == city:
                        pins["pins"][(company, pt)] += n
        if len(_SKILL_CITIES) >= 20:
            _SKILL_CITIES.clear()
        _SKILL_CITIES[key] = hit
    return hit


def counts(index: dict, filters: dict, ix=None) -> dict:
    """{city key: matching roles}, cities with none left out. Cached per index build. A skill filter
    needs `ix`, the feed's index; without one it matches nothing rather than everything."""
    if "skill" in filters:
        return {k: v["n"] for k, v in _skill_cities(index, filters, ix).items()} if ix is not None else {}
    key = (index.get("built"), tuple(sorted(filters.items())))
    hit = _COUNTS.get(key)
    if hit is None:
        hit = {}
        wanted = _wanted(index, filters)
        for k, (which, how_many) in index.get("facets", {}).items():
            n = sum(v for f, v in zip(which, how_many) if wanted[f])
            if n:
                hit[k] = n
        if len(_COUNTS) >= 200:
            _COUNTS.clear()
        _COUNTS[key] = hit
    return hit


def _words(text: str) -> list:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


_PARK_GENERIC = {"industrial", "area", "estate", "park", "zone", "tech", "technology", "it", "business", "sez",
                 "software", "the", "of", "and", "phase", "sector", "road", "city", "hub", "centre", "center",
                 "corporate", "special", "economic", "export", "processing", "cyber", "bio", "info"}


def _localities():
    """({name words: [(lat, lng), ...]}, max_km, longest name in words). The named business districts
    of data/localities.json plus the tech parks, SEZs and industrial estates of data/parks_*.json.gz
    (scripts/maintenance/extract_osm_campuses.py). A park name needs two words with at least one that
    is not generic ("Tech Park" alone names nothing), and one name may sit in several cities."""
    global _LOCALITIES
    if _LOCALITIES is None:
        names, max_km = {}, 45.0
        try:
            with open(os.path.join(os.path.dirname(__file__), "data", "localities.json"), encoding="utf-8") as f:
                d = json.load(f)
            max_km = float(d.get("max_km", 45))
            for k, v in d["areas"].items():
                names.setdefault(tuple(_words(k)), []).append(tuple(v))
        except Exception:
            pass
        import glob
        for path in sorted(glob.glob(os.path.join(os.path.dirname(__file__), "data", "parks_*.json.gz"))):
            try:
                with gzip.open(path, "rt", encoding="utf-8") as f:
                    for p in json.load(f).get("parks", []):
                        w = tuple(_words(p.get("name", "")))
                        if len(w) >= 2 and any(x not in _PARK_GENERIC for x in w):
                            names.setdefault(w, []).append((float(p["lat"]), float(p["lng"])))
                            _PARK_KEYS.add(w)
            except Exception:
                continue
        for park in park_tenants():                 # a tenant list's park the OSM files do not name
            w = tuple(_words(park["park"]))
            if w and w not in names:
                names[w] = [(float(park["lat"]), float(park["lng"]))]
                _PARK_KEYS.add(w)
        _LOCALITIES = (names, max_km, max((len(k) for k in names), default=0))
    return _LOCALITIES


def is_park(name: str) -> bool:
    """True when a name locality_for() returned is a tech park, SEZ or estate from the parks files: a
    cluster of buildings, unlike a district's centroid ("Whitefield"), which can be kilometres away from
    any one office in it."""
    _localities()
    return tuple(_words(name)) in _PARK_KEYS


def _km(a, b) -> float:
    dlat = math.radians(b[0] - a[0])
    dlng = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371.0 * math.hypot(dlat, dlng)


DISTRICT_KM = 25        # a suburb belongs to the city the text resolved to when this close to its point
DISTRICT_SPREAD_KM = 3  # copies of one suburb name further apart than this within a city: ambiguous
_DISTRICTS = None


def _districts():
    """({name words: [(lat, lng), ...]}, longest name in words): the named suburbs, quarters and
    neighbourhoods of data/districts_*.json.gz (extract_osm_campuses.py --districts). Names that are
    a city, a state or only generic words were left out when the file was built."""
    global _DISTRICTS
    if _DISTRICTS is None:
        import glob
        names = {}
        for path in sorted(glob.glob(os.path.join(os.path.dirname(__file__), "data", "districts_*.json.gz"))):
            try:
                with gzip.open(path, "rt", encoding="utf-8") as f:
                    for d in json.load(f).get("districts", []):
                        w = tuple(_words(d.get("name", "")))
                        if w:
                            names.setdefault(w, []).append((float(d["lat"]), float(d["lng"])))
            except Exception:
                continue
        _DISTRICTS = (names, max((len(k) for k in names), default=0))
    return _DISTRICTS


def _district_for(words: list, city_pt):
    """The suburb the words name in the city at city_pt, when exactly one place of that name (copies
    within DISTRICT_SPREAD_KM count as one) lies within DISTRICT_KM. "Gandhi Nagar" exists in 42
    places in India; two of them in one city leave the role at the city point."""
    names, longest = _districts()
    for n in range(min(longest, len(words)), 0, -1):
        for i in range(len(words) - n + 1):
            pts = [p for p in names.get(tuple(words[i:i + n]), ()) if _km(city_pt, p) <= DISTRICT_KM]
            if not pts:
                continue
            if all(_km(p, q) <= DISTRICT_SPREAD_KM for p in pts for q in pts):
                lat = sum(p[0] for p in pts) / len(pts)
                lng = sum(p[1] for p in pts) / len(pts)
                return " ".join(words[i:i + n]), [round(lat, 5), round(lng, 5)]
    return None


def locality_for(text: str, city_pt, districts: bool = True):
    """(area name, [lat, lng]) when the location text names a known business district or tech park
    that is near the city it resolved to, else None. The longest name wins ("electronic city phase 2"
    over "electronic city"); a name that exists in several cities resolves to the copy nearest the city.
    The curated districts and the parks come first; an OSM suburb or neighbourhood only when neither
    names anything (_district_for), and only when districts is true: a suburb's centroid places a role
    in its part of the city but is too coarse to stand for one building."""
    names, max_km, longest = _localities()
    words = _words(text)
    for n in range(min(longest, len(words)), 0, -1):
        for i in range(len(words) - n + 1):
            pts = names.get(tuple(words[i:i + n]))
            if not pts:
                continue
            best = min(pts, key=lambda p: _km(city_pt, p))
            if _km(city_pt, best) <= max_km:
                return " ".join(words[i:i + n]), list(best)
    return _district_for(words, city_pt) if districts else None


OFFICE_CITY_KM = 40      # an office belongs to a city when it is this close to the city's point
OFFICE_AREA_KM = 6       # ...and to a named district when this close to the district's point


def osm_offices():
    """(company, label, lat, lng) rows from OpenStreetMap, used alongside the company_offices table:
    data/offices_osm.json (per-city Overpass, scripts/maintenance/fetch_osm_city_offices.py) and
    data/offices_*.json.gz (whole-country extracts, scripts/maintenance/extract_osm_campuses.py)."""
    import glob
    here = os.path.join(os.path.dirname(__file__), "data")
    out = []
    try:
        with open(os.path.join(here, "offices_osm.json"), encoding="utf-8") as f:
            out += [(o["company"], o["label"], o["lat"], o["lng"]) for o in json.load(f).get("offices", [])]
    except Exception:
        pass
    for path in sorted(glob.glob(os.path.join(here, "offices_*.json.gz"))):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                out += [(o["company"], o["label"], o["lat"], o["lng"]) for o in json.load(f).get("offices", [])]
        except Exception:
            continue
    return out


def park_tenants() -> list:
    """The parks of data/park_tenants.json, each with the employers a published list places there."""
    try:
        with open(os.path.join(os.path.dirname(__file__), "data", "park_tenants.json"), encoding="utf-8") as f:
            return json.load(f).get("parks", [])
    except Exception:
        return []


def tenant_offices(offices) -> list:
    """(company, park, lat, lng) rows from the tenant lists, the weakest evidence there is: only for
    an employer with no office of its own within OFFICE_CITY_KM of that park. A stated address or a
    mapped building always wins over "a list says they are in this park"."""
    known = defaultdict(list)
    for company, _label, lat, lng in offices:
        known[employer_key(company)].append((float(lat), float(lng)))
    out = []
    for park in park_tenants():
        pt = (float(park["lat"]), float(park["lng"]))
        for company in park.get("tenants", []):
            if not any(_km(pt, o) <= OFFICE_CITY_KM for o in known.get(employer_key(company), ())):
                out.append((company, park["park"], pt[0], pt[1]))
    return out


_INDEX: dict = {"data": None, "at": 0.0}
_lock = threading.Lock()


SPREAD_MAX = 6      # an employer with more campuses than this in one city: a posting with no evidence is "somewhere in the city", not a pin on every one
CAMPUS_KM = 1.2     # one employer's buildings this close are one campus, so one pin


@lru_cache(maxsize=65536)
def employer_key(company: str) -> str:
    """The key that joins a posting's employer to its offices. A board names its employer one way
    ("Qualcomm India (QNN/ADAS)", "The Cigna Group", "Jpmc") and an office source another ("Qualcomm",
    "Cigna", "JPMorgan Chase"); entities.resolve() maps both to one canonical name through the reviewed
    alias table, and leaves an unknown name merely normalised, never guessed."""
    try:
        import entities
        return entities.resolve(company or "").get("canonical") or (company or "").lower()
    except Exception:
        return (company or "").lower()


def campuses(offices):
    """Merge each employer's offices that sit within CAMPUS_KM of each other (single link) into one
    campus. Pin = the member with the most neighbours inside 0.6 km, i.e. the heart of the
    campus rather than whichever small annex was listed first. Fixes a main campus pinned at its
    annex across the road, and two adjacent pins listing the same roles.
    offices: (company, label, lat, lng) -> same shape, one row per campus."""
    groups = defaultdict(list)
    for company, label, lat, lng in offices:
        if label:
            groups[employer_key(company)].append((company, label, float(lat), float(lng)))
    out = []
    for rows in groups.values():
        parent = list(range(len(rows)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                if _km(rows[i][2:], rows[j][2:]) <= CAMPUS_KM:
                    parent[find(i)] = find(j)
        clusters = defaultdict(list)
        for i in range(len(rows)):
            clusters[find(i)].append(i)
        for idx in clusters.values():
            best = max(idx, key=lambda i: (sum(1 for j in idx if _km(rows[i][2:], rows[j][2:]) <= 0.6), -i))
            out.append(rows[best])
    return out


def _key(csc: str, pt) -> str:
    return f"{csc}:{pt[0]:.2f}:{pt[1]:.2f}"


_ANY_SCOPE = ("", "all", "remote", "multiple", "unspecified")


def _targets(by_company, company, part, loc, pt):
    """Where one placed posting's roles go, most specific evidence first, most general last:
    1. an office whose label the location text names ("Microsoft Research, Lavelle Road");
    2. the employer's offices near a district the text names ("Whitefield");
    3. every office the employer has in this city (we cannot tell which team sits where, so each
       of its real buildings shows the roles that are not tied to another building), but only up
       to SPREAD_MAX campuses: past that a pin on each would be a guess repeated, not evidence;
    4. the named district, else the city itself.
    Returns [(office label or None, [lat, lng], area or None)]."""
    low = part.lower()
    near = [(lab, opt, original) for lab, opt, original in by_company.get(employer_key(company), ())
            if _km(pt, opt) <= OFFICE_CITY_KM]
    targets = [(original, list(opt), None) for lab, opt, original in near if lab in low][:1]
    loc_hit = None
    if not targets:
        loc_hit = locality_for(part, pt) or locality_for(loc, pt)
        if loc_hit and near:
            targets = [(original, list(opt), None) for lab, opt, original in near
                       if _km(loc_hit[1], opt) <= OFFICE_AREA_KM]
    if not targets and near and len(near) <= SPREAD_MAX:
        targets = [(original, list(opt), None) for lab, opt, original in near]
    if not targets:
        targets = [(None, loc_hit[1], loc_hit[0]) if loc_hit else (None, pt, None)]
    return targets


def _office_homes(by_company, cities):
    """{office point: (country scope, city key)}: the nearest placed city within OFFICE_CITY_KM.
    A grid keeps it fast (thousands of cities x thousands of offices)."""
    grid = defaultdict(list)
    for ck, c in cities.items():
        grid[(int(c["pt"][0]), int(c["pt"][1]))].append((ck, c))
    homes = {}
    for offs in by_company.values():
        for _lab, opt, _orig in offs:
            if opt in homes:
                continue
            best, bd = None, OFFICE_CITY_KM + 1
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    for ck, c in grid.get((int(opt[0]) + dy, int(opt[1]) + dx), ()):
                        d = _km(opt, c["pt"])
                        if d < bd:
                            best, bd = (c["scope"], ck), d
            if best:
                homes[opt] = best
    return homes


def _country_targets(by_company, homes, company, scope):
    """A posting that names only a country is for the whole of it: every office the employer has there."""
    scope = (scope or "").lower()
    if scope in _ANY_SCOPE:
        return []
    return [(orig, list(opt), None) for _lab, opt, orig in by_company.get(employer_key(company), ())
            if homes.get(opt, ("",))[0] == scope]


def build(rows, offices=(), logo_for=None) -> dict:
    """rows: (company, location, scope, n, domain). Pure, so it is testable without a database.
    offices: (company, label, lat, lng). logo_for(company) -> domain or ""."""
    logo_for = logo_for or (lambda c: "")
    by_company = defaultdict(list)
    for company, label, lat, lng in campuses(offices):
        if label:
            by_company[employer_key(company)].append((label.lower(), (float(lat), float(lng)), label))
    cities, name_votes, cache, pending = {}, defaultdict(Counter), {}, []
    wide_locs = defaultdict(set)
    facet_no = {}                           # distinct facet -> its number; cities count by number
    for row in rows:
        company, loc, sc, n, domain = row[:5]
        sg = segment(row[5], row[6]) if len(row) > 6 else (3, 3)
        facet = sg + ((domain or "", row[6] or "", row[7] or "", bool(row[8]), row[9]) if len(row) > 9
                      else (domain or "", (row[6] or "") if len(row) > 6 else "", "", False, 0))
        facet = facet_no.setdefault(facet, len(facet_no))
        parts = [p for p in _SPLIT.split(loc) if p] or [loc]
        seen, placed = set(), False
        for part in parts:
            ck = (part, sc)
            if ck not in cache:
                cache[ck] = geo.job_place(part, sc)
            hit = cache[ck]
            if not hit:
                continue
            placed = True
            csc, seg, state, pt = hit
            city_key = _key(csc, pt)
            targets = _targets(by_company, company, part, loc, pt)
            idents = [(city_key, company, t[0] or t[2], tuple(t[1])) for t in targets]
            if idents[0] in seen:
                continue
            seen.update(idents)
            c = cities.setdefault(city_key, {"k": city_key, "pt": pt, "scope": csc, "n": 0,
                                             "cos": {}, "locs": Counter(), "seg": Counter(),
                                             "facets": Counter(),
                                             # [pin, facet, roles, ...] flat: an array per pin was 95 MB
                                             "pf": array("I")})
            c["seg"][sg] += n
            c["facets"][facet] += n
            name_votes[city_key][seg.title()] += n
            c["n"] += n
            c["locs"][loc] += n
            for pin_name, pin_pt, area in targets:
                co_key = (company, pin_name or area, tuple(pin_pt))
                co = c["cos"].setdefault(co_key, {"co": company, "n": 0, "w": 0.0, "pt": pin_pt,
                                                  "office": pin_name, "area": area, "of": len(targets), "i": len(c["cos"])})
                co["n"] += n
                c["pf"].extend((co["i"], facet, n))
                co["w"] += n / len(targets)     # clusters add weights, so a role counts once
                co["of"] = max(co["of"], len(targets))
        if not placed and geo.names_only_a_country(loc):
            pending.append((company, sc, n, sg, facet))
            wide_locs[(sc or "").lower()].add(loc)
    # Country-wide postings (the text names a country and no place in it): the employer's every office in
    # that country, after all the specific placements above. A town we have no point for is not that: it is
    # left off. Until Dec 2026 it was counted here, and one shop chain put 3,400 far-away roles on each of
    # its shops: Saint-Malo stood ahead of London.
    homes = _office_homes(by_company, cities)
    wide = {}
    for company, sc, n, sg, facet in pending:
        key = (employer_key(company), (sc or "").lower())
        if key not in wide:
            wide[key] = (company, _country_targets(by_company, homes, company, sc), Counter(), Counter())
        wide[key][2]["n"] += n
        wide[key][2][sg] += n
        wide[key][3][facet] += n
    for company, targets, cnt, facets in wide.values():
        n = cnt["n"]
        segs = {k: v for k, v in cnt.items() if k != "n"}
        for pin_name, pin_pt, _area in targets:
            ck = homes[tuple(pin_pt)][1]
            c = cities[ck]
            co = c["cos"].setdefault((company, pin_name, tuple(pin_pt)), {"co": company, "n": 0, "w": 0.0, "pt": pin_pt,
                                                                        "office": pin_name, "area": None, "of": len(targets), "i": len(c["cos"])})
            co["n"] += n
            for facet, v in facets.items():
                c["pf"].extend((co["i"], facet, v))
            co["w"] += n / len(targets)
            co["of"] = max(co["of"], len(targets))
            c["n"] += n
            for sg, v in segs.items():
                c["seg"][sg] += v
            c["facets"].update(facets)
    out_cities, by_city = [], {}
    for ck, c in cities.items():
        top = sorted(c["cos"].values(), key=lambda x: -x["n"])
        split = [[] for _ in top]
        pf = c["pf"]
        for i, facet, v in zip(pf[::3], pf[1::3], pf[2::3]):
            split[i] += (facet, v)
        name = name_votes[ck].most_common(1)[0][0]
        out_cities.append({
            "k": ck, "lat": round(c["pt"][0], 3), "lng": round(c["pt"][1], 3), "name": name,
            "cc": c["scope"], "n": c["n"],
            "top": [[x["co"], logo_for(x["co"])] for x in top[:LOGO_TOP]],
            # [work, level, roles] for each non-empty combination (see segment())
            **({"s": [[w, l, v] for (w, l), v in sorted(c["seg"].items())]} if c["seg"] and c["n"] >= SEG_MIN_CITY else {}),
        })
        by_city[ck] = _pack({
            "k": ck, "name": name, "cc": c["scope"], "n": c["n"],
            "pins": [{"co": x["co"], "logo": logo_for(x["co"]), "n": x["n"],
                      "lat": round(x["pt"][0], 4), "lng": round(x["pt"][1], 4),
                      **({"office": x["office"]} if x["office"] else {}),
                      **({"w": round(x["w"], 2), "of": x["of"]} if x.get("of", 1) > 1 else {}),
                      **({"area": x["area"]} if x.get("area") else {}),
                      "f": split[x["i"]]} for x in top],      # [facet number, roles, ...], for place()'s filters
            "locs": [l for l, _ in c["locs"].most_common(MAX_LOCS_PER_CITY)],
        })
        c["cos"] = c["locs"] = c["pf"] = None         # packed above: let go of it before the next city is built
    out_cities.sort(key=lambda x: -x["n"])
    payload = json.dumps({"cities": out_cities, "total": sum(c["n"] for c in out_cities)},
                         ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    top_cc = {}
    for c in out_cities:            # out_cities is sorted by roles, so the first per country is its densest
        top_cc.setdefault(c["cc"], c)
    return {"pins": payload, "pins_gz": gzip.compress(payload, compresslevel=9),
            "by_city": by_city, "facet_list": list(facet_no),
            "facets": {k: (array("I", c["facets"].keys()), array("I", c["facets"].values())) for k, c in cities.items()},
            "top_cc": top_cc, "by_company": by_company, "homes": homes, "wide_locs": {k: sorted(v) for k, v in wide_locs.items()}, "cities": out_cities, "built": time.time()}


def _build_from_db(pool, logo_for=None) -> dict:
    conn = pool.getconn()
    try:
        offices = []
        try:
            with conn.cursor() as cur:
                cur.execute(OFFICES_SQL)
                offices = cur.fetchall()
        except Exception:
            conn.rollback()          # the table is optional
        offices = list(offices) + osm_offices()
        # A server-side cursor: half a million rows at once were memory the process never gave back.
        with conn.cursor(name="map_pins_index") as cur:
            cur.itersize = 20_000
            cur.execute(INDEX_SQL)
            index = build(cur, offices + tenant_offices(offices), logo_for)
        conn.rollback()
    finally:
        pool.putconn(conn)
    import feed_index
    feed_index.release_memory(collect=True)
    return index


def get_index(pool, logo_for=None):
    """Cached; a stale index is served while a refresh runs in the background."""
    data, age = _INDEX["data"], time.time() - _INDEX["at"]
    if data is not None and age < INDEX_TTL_S:
        return data
    if _lock.acquire(blocking=data is None):
        # Re-check under the lock. Callers that queued behind a cold build used to rebuild the
        # whole index again, one after another (each waiter 10-20 s more than the last: 30 s to
        # 150 s per request after every restart on 2026-12-10, starving the feed's connections).
        if _INDEX["data"] is not None and time.time() - _INDEX["at"] < INDEX_TTL_S:
            _lock.release()
            return _INDEX["data"]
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


def _pack(entry: dict) -> bytes:
    """One city's pins, kept compressed: as Python objects the 24,000 cities were 1.2 GB of a server
    with 3, and a visitor opens one of them."""
    return zlib.compress(json.dumps(entry, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 1)


PINS_PER_CITY = 600


def place(index: dict, key: str, filters: dict = None, ix=None):
    """One city and its employers' pins, busiest first. With filters, every count is of the roles that
    match and an employer with none has no pin."""
    packed = (index or {}).get("by_city", {}).get(key)
    if not packed:
        return None
    p = json.loads(zlib.decompress(packed))
    pins = p["pins"]
    if filters:
        by_skill = None
        if "skill" in filters:
            by_skill = (_skill_cities(index, filters, ix).get(key) or {}).get("pins", {}) if ix is not None else {}
        else:
            wanted = _wanted(index, filters)
        for x in pins:
            f = x["f"]
            n = (by_skill.get((x["co"], (x["lat"], x["lng"])), 0) if by_skill is not None
                 else sum(v for i, v in zip(f[::2], f[1::2]) if wanted[i]))
            if "w" in x:
                x["w"] = round(x["w"] * n / x["n"], 2)
            x["n"] = n
        pins = sorted((x for x in pins if x["n"]), key=lambda x: -x["n"])
        p["n"] = counts(index, filters, ix).get(key, 0)
    p["pins"] = pins[:PINS_PER_CITY]
    for x in p["pins"]:
        del x["f"]
    return p


# A whole city, newest listed first. Each location string gives at most offset+limit rows straight
# off idx_jobs_live_loc_recent, so a city of 18,000 roles costs about the same as a village.
CITY_JOBS_SQL = f"""
SELECT j.id, j.title, j.company, j.location, j.role_type, COALESCE(j.posted_at, ''),
       EXTRACT(EPOCH FROM (NOW() - j.scraped_at))::int / 60, NULL, j.work_arrangement
FROM unnest(%s::text[]) AS l(loc)
CROSS JOIN LATERAL (
    SELECT id, title, company, location, role_type, posted_at, scraped_at, work_arrangement
    FROM jobs WHERE {job_hubs.LIVE_DIRECT} AND location = l.loc{{extra}}
    ORDER BY scraped_at DESC, id DESC LIMIT %s
) AS j
ORDER BY j.scraped_at DESC, j.id DESC
LIMIT %s OFFSET %s
"""
# One employer in a city: the employer is the selective side.
JOBS_SQL = f"""
SELECT id, title, company, location, role_type, COALESCE(posted_at, ''),
       EXTRACT(EPOCH FROM (NOW() - scraped_at))::int / 60, NULL, work_arrangement
FROM jobs
WHERE {job_hubs.LIVE_DIRECT} AND location = ANY(%s) AND company = %s{{extra}}
ORDER BY scraped_at DESC, id DESC
LIMIT %s OFFSET %s
"""
ONE_JOB_SQL = f"""
SELECT id, title, company, location, role_type, COALESCE(posted_at, ''),
       EXTRACT(EPOCH FROM (NOW() - scraped_at))::int / 60, NULL, work_arrangement
FROM jobs
WHERE {job_hubs.LIVE_DIRECT} AND id = %s AND location = ANY(%s)
"""
# One employer's roles in a city plus its country-wide ones, for filtering down to one office.
OFFICE_JOBS_SQL = f"""
SELECT id, title, company, location, role_type, COALESCE(posted_at, ''),
       EXTRACT(EPOCH FROM (NOW() - scraped_at))::int / 60, location_scope, work_arrangement
FROM jobs
WHERE {job_hubs.LIVE_DIRECT} AND company = %s AND location IS NOT NULL AND location <> ''
  AND location = ANY(%s){{extra}}
ORDER BY scraped_at DESC, id DESC
LIMIT 3000
"""


def nearest_pin(p: dict, company: str, at):
    """The employer's pin in this city closest to the point someone clicked. A pin without a street
    address is drawn a little beside its city's point, and a map reports points rounded, so a point
    compared as it came matched no pin and the list opened empty."""
    own = [x for x in p["pins"] if x["co"] == company]
    return min(own, key=lambda x: _km((x["lat"], x["lng"]), at), default=None)


def _pt4(pt):
    return (round(float(pt[0]), 4), round(float(pt[1]), 4))


def row_targets(index: dict, company: str, location: str, scope: str) -> set:
    """The pins (rounded points) one posting appears at - the same rule build() applies."""
    bc, homes = index.get("by_company", {}), index.get("homes", {})
    out, placed = set(), False
    for part in [x for x in _SPLIT.split(location or "") if x] or [location or ""]:
        hit = geo.job_place(part, scope)
        if not hit:
            continue
        placed = True
        for t in _targets(bc, company, part, location, hit[3]):
            out.add(_pt4(t[1]))
    if not placed and geo.names_only_a_country(location):
        out.update(_pt4(t[1]) for t in _country_targets(bc, homes, company, scope))
    return out


_JOBS_CACHE = {}          # (key, company, limit, offset, at) -> (expires, rows); the rows are public
_JOBS_LOCKS = {}
_JOBS_TTL_S = 300
_JOBS_MAX = 600
_jobs_guard = threading.Lock()


def jobs(pool, index: dict, key: str, company: str = "", limit: int = 20, offset: int = 0, at=None,
         filters=None):
    """Cached five minutes and single-flight per pin: a viral link sends hundreds of people to the
    same few pins, and each used to run its own query (the office query reads up to 3,000 rows).
    The free-tier gate is applied by the caller after this, so the cache holds no per-visitor data."""
    filters = filters or {}
    ck = (key, company, int(limit), int(offset), _pt4(at) if at is not None else None, tuple(sorted(filters.items())))
    now = time.time()
    hit = _JOBS_CACHE.get(ck)
    if hit and hit[0] > now:
        return hit[1]
    with _jobs_guard:
        lk = _JOBS_LOCKS.setdefault(ck, threading.Lock())
    with lk:
        hit = _JOBS_CACHE.get(ck)
        if hit and hit[0] > time.time():
            return hit[1]
        out = _jobs_uncached(pool, index, key, company, limit, offset, at, filters)
        if out is not None:
            with _jobs_guard:
                if len(_JOBS_CACHE) >= _JOBS_MAX:
                    for k in sorted(_JOBS_CACHE, key=lambda x: _JOBS_CACHE[x][0])[:_JOBS_MAX // 4]:
                        _JOBS_CACHE.pop(k, None)
                        _JOBS_LOCKS.pop(k, None)
                _JOBS_CACHE[ck] = (time.time() + _JOBS_TTL_S, out)
        return out


def one_job(pool, index: dict, key: str, job_id: int):
    """The one live role a shared map link names, if it is still at that city. Same row shape as jobs()."""
    p = place(index, key)
    if not p:
        return None
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            cur.execute(ONE_JOB_SQL, [job_id, p["locs"] + index.get("wide_locs", {}).get(p["cc"], [])])
            r = cur.fetchone()
        conn.rollback()
    finally:
        pool.putconn(conn)
    return _card(r) if r else None


def _card(r) -> dict:
    return {"id": r[0], "role": r[1], "co": r[2], "city": r[3], "type": r[4], "mins": r[6], "arr": r[8] if len(r) > 8 else None}


def _jobs_uncached(pool, index: dict, key: str, company: str = "", limit: int = 20, offset: int = 0, at=None,
                   filters=None):
    """The roles at one city (optionally one employer, optionally one office pin `at` = (lat, lng)).
    At an office pin: the roles tied to that building plus the general ones (city or country
    only), never another building's. Rows for the client to draw as cards."""
    p = place(index, key)
    if not p:
        return None
    limit = max(1, min(int(limit), 50))
    offset = max(0, int(offset))
    extra, args = where(filters or {})
    conn = pool.getconn()
    try:
        with conn.cursor() as cur:
            if company and at is not None:
                cur.execute(OFFICE_JOBS_SQL.format(extra=extra), [company, p["locs"] + index.get("wide_locs", {}).get(p["cc"], []), *args])
            elif company:
                cur.execute(JOBS_SQL.format(extra=extra), [p["locs"], company, *args, limit, offset])
            else:
                cur.execute(CITY_JOBS_SQL.format(extra=extra), [p["locs"], *args, offset + limit, limit, offset])
            rows = cur.fetchall()
        conn.rollback()
    finally:
        pool.putconn(conn)
    if company and at is not None:
        want = _pt4(at)
        rows = [r for r in rows if want in row_targets(index, r[2], r[3], r[7])][offset:offset + limit]
    return [_card(r) for r in rows]
