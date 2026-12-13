"""Every named office, campus, plant and tech park of a country, from one OpenStreetMap extract.

Overpass cannot do this: a country-wide name scan times out on every public mirror, and the per-city
script is capped at the top 300 employers of 27 cities. A Geofabrik extract is the whole country in one
file, read locally with pyosmium, so there is no rate limit and nothing is sampled. Run it where bulk
work is allowed (a hosted runner via .github/workflows/campus-extract.yml, or the laptop), never on the
edge node.

  python scripts/maintenance/extract_osm_campuses.py --pbf india-latest.osm.pbf --country india \
      --offices data/offices_in.json.gz --parks data/parks_in.json.gz

Two outputs (both gzip JSON, ODbL: OpenStreetMap contributors):

  offices  {company, label, lat, lng, city, kind, osm}: an OSM object that is an office, an office /
           commercial / industrial building, a commercial or industrial landuse area, a works or a
           coworking space AND whose name, operator or brand starts with a known employer's name (from
           scraper/targets.json) followed by a word break. Same shape as data/offices_osm.json, so
           map_pins.py reads it next to that file and the company_offices table.
  parks    {name, lat, lng, city, kind, osm}: named tech parks, IT parks, SEZs, industrial estates and
           business parks, whoever occupies them. map_pins.py matches these names in a posting's location
           text ("Prestige Tech Park, Outer Ring Road") to put the pin on the park, not the city centre.

A way's point is the mean of its nodes (a campus outline), never a guess: an object without a usable
location is dropped. Relations (multipolygons) are skipped; a few very large campuses are mapped that
way and are picked up by their node/way parts or by the park list.
"""
import argparse
import gzip
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from scripts.maintenance.fetch_osm_city_offices import stem   # noqa: E402  (legal-suffix stripping)

NAME_KEYS = ("name", "name:en", "operator", "brand", "official_name", "short_name", "alt_name")
BUILDINGS = {"office", "offices", "commercial", "industrial"}
LANDUSE = {"commercial", "industrial"}
# Words that are names of things as often as of employers: a stem that is only one of these would
# match half the map ("National ...", "City ..."), so it never matches on its own.
GENERIC_STEMS = {
    "global", "national", "united", "first", "india", "indian", "international", "general", "city", "state",
    "royal", "prime", "star", "smart", "new", "best", "great", "grand", "central", "south", "north", "east",
    "west", "modern", "digital", "systems", "solutions", "services", "group", "tech", "technologies",
    "software", "industries", "enterprises", "trading", "construction", "engineering", "consulting", "capital",
    "bank", "finance", "foods", "labs", "research", "institute", "university", "college", "school", "hospital",
}
MIN_STEM = 4
PARK_RE = re.compile(
    r"tech(nology)? ?parks?|\bit ?parks?|software ?(technology )?parks?|technopark|infopark|info ?city|tech ?village"
    r"|cyber ?(city|park|tower|towers|hub|gateway)|special economic zone|\bsez\b|\bstpi\b|tidel|biotech ?park"
    r"|business ?(park|district|hub|centre|center)|knowledge ?(park|city|corridor)|science ?park|innovation ?park"
    r"|industrial ?(estate|area|park|zone)|electronic ?(city|estate)|export ?processing|\bmidc\b|\bsidco\b|\bsipcot\b"
    r"|\bkiadb\b|\bkssidc\b|\bgidc\b|\bhsiidc\b|\bepip\b|\bipark\b|\bcommerce zone\b|\bcorporate park\b", re.I)
CITY_KM = 40.0
# Words that every park name shares: a name made only of these ("Industrial Area", "IT Park") names
# nothing in particular, so it is not listed. Keep in step with map_pins._PARK_GENERIC.
PARK_GENERIC = {"industrial", "area", "estate", "park", "zone", "tech", "technology", "it", "business", "sez",
                "software", "the", "of", "and", "phase", "sector", "road", "city", "hub", "centre", "center",
                "corporate", "special", "economic", "export", "processing", "cyber", "bio", "info"}


def norm(s: str) -> str:
    """Lowercase words only: 'Bosch Global Software Technologies Pvt. Ltd.' -> 'bosch global software ...'."""
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


LEGAL_WORDS = {"inc", "llc", "ltd", "limited", "pvt", "private", "corp", "corporation", "plc", "gmbh", "sa", "ag",
               "co", "lp", "llp", "the"}
# Real-estate developers that name the buildings and parks they build after themselves ("Prestige Tech
# Park", "Embassy Golf Links", "DLF Cyber City"): an object with their name is a building other
# employers occupy, not the developer's office. Their parks reach the map through the park gazetteer.
DEVELOPERS = {"prestige", "lodha", "brigade", "sobha", "dlf", "embassy", "rmz", "mantri", "salarpuria",
              "divyasree", "hiranandani", "puravankara", "raheja", "k raheja", "oberoi realty", "godrej properties",
              "phoenix mills", "bhartiya", "vatika", "unitech", "m3m", "omaxe", "ireo", "bptp", "ambience"}
COMMON_RATIO = 0.5   # a one-word stem found this often mid-name, per time it leads a name, is an ordinary word
_DESIGNATION = re.compile(r"^(\d+[a-z]?|[a-z]|[ivx]+|no \d+|block [a-z0-9]+|phase [a-z0-9]+)$")


def common_words(names) -> set:
    """Words that are ordinary words in this corpus of object names, not brands: found after the first
    word at least COMMON_RATIO times as often as first. Measured on India's 205k named offices and
    campuses (2026-12-13): tower 4.2, network 6.8, urban 2.0, safe 1.1, rise 1.0, lodha 0.7; brands
    Infosys 0.03, Wipro 0.06, Accenture 0, Bosch 0.33."""
    first, later = {}, {}
    for n in names:
        w = norm(n).split()
        if not w:
            continue
        first[w[0]] = first.get(w[0], 0) + 1
        for x in set(w[1:]):
            later[x] = later.get(x, 0) + 1
    return {w for w, f in first.items() if later.get(w, 0) >= COMMON_RATIO * f and later.get(w, 0) >= 3}


def build_stems(names, common=frozenset()) -> dict:
    """{first word: [(normalised stem, display name), ...]} for every employer. A stem needs MIN_STEM
    letters and must not be a generic word on its own. Longer stems come first so 'Tata Consultancy
    Services' wins over 'Tata'.

    A one-word stem is where false matches come from. When stem() left one word of a longer name ("Safe
    Software" -> "safe", "Beta Technologies" -> "beta"), the stem is the whole name less legal words, so
    "Safe Express" and "Beta Computronics" do not match. A one-word name that is an ordinary word in the
    corpus (`common`, from common_words) and a real-estate developer's name match nothing."""
    out = {}
    for display in names:
        st = norm(stem(display))
        if len(st.replace(" ", "")) < MIN_STEM or st in GENERIC_STEMS:
            continue
        if " " not in st:
            full = [w for w in norm(display).split() if w not in LEGAL_WORDS]
            if len(full) > 1:
                st = " ".join(full)
            elif st in common:
                continue
        if st in DEVELOPERS:
            continue
        out.setdefault(st.split(" ", 1)[0], []).append((st, display))
    for lst in out.values():
        lst.sort(key=lambda x: -len(x[0]))
    return out


def employer_for(tags: dict, stems: dict):
    """The employer an OSM object belongs to, or None: name, operator or brand starts with the
    employer's stem and then ends or breaks at a word."""
    for key in NAME_KEYS:
        v = norm(tags.get(key, ""))
        if not v:
            continue
        for st, display in stems.get(v.split(" ", 1)[0], ()):
            if v == st or (v.startswith(st + " ") and not _DESIGNATION.match(v[len(st) + 1:])):
                return display
    return None


def safe_label(label: str, company: str) -> str:
    """The office's label, or the employer's name when the label does not start with it. map_pins puts a
    posting at an office whose label its location text contains, so a label such as "Bangalore" or
    "Building 5" (an operator-matched object's own name) would pull unrelated postings onto it."""
    if norm(label).startswith(norm(stem(company))):
        return label
    return company


OUTLET_CELLS = 6      # one label in more separate ~2 km spots within OUTLET_KM than this is a chain of outlets
OUTLET_KM = 30
METRO_POP = 1_000_000
METRO_KM = 25
CHAIN_REGIONS = 15    # ...and in more separate ~50 km cells of a country than this, a national chain


NETWORK_METRO_SHARE = 0.65   # an employer with fewer of its places near a metro than this is a branch network
NETWORK_MIN = 8              # ...judged only once its places sit in this many separate ~2 km spots
OFFICE_WORDS = re.compile(r"\b(office|offices|head ?quarters?|hq|corporate|bhavan|bhawan|house|tower|towers|campus|"
                          r"park|plant|factory|works|terminal|depot|refinery|installation|r ?& ?d|research|"
                          r"technolog(y|ies) cent(re|er)|tech cent(re|er)|innovation|development cent(re|er)|"
                          r"delivery cent(re|er)|global|labs?|zonal|regional|division|mills?|mines?)\b", re.I)


def drop_outlet_networks(rows: list, cities=None) -> list:
    """Drop an employer's same-named places spread over more than OUTLET_CELLS separate spots of one
    city, or over more than CHAIN_REGIONS separate ~50 km regions of the country: fuel pumps, branches,
    dealers and stores all called "Indian Oil Corporation Ltd." (868 such points across India in the
    2026-11-18 Overture release), not offices. One campus's buildings share a label too but sit in one or
    two cells, and an employer's real offices with one name sit in a handful of cities, so they stay.

    With `cities` (a Cities that knows populations), an employer whose places, whatever their labels,
    cover more than CHAIN_REGIONS regions, or NETWORK_MIN separate ~2 km spots or more of which fewer
    than NETWORK_METRO_SHARE sit near a metro (a campus's ten buildings are one spot), is a branch or dealer network (Hero MotoCorp, Shriram Finance,
    IIFL in India: 18-29% and 28 regions, where Accenture, Infosys and Wipro are 73-94% and at most 13
    regions): only its places whose label names an office ("Regional Office", "Bhavan", "Terminal",
    "Plant") stay."""
    spots, regions, emp_regions, emp_metro = {}, {}, {}, {}

    def region(r):
        return round(r["lat"] / 0.5), round(r["lng"] / 0.5)

    def spot(r):
        return round(r["lat"] / 0.02), round(r["lng"] / 0.02)

    for r in rows:
        co = r["company"].lower()
        k = (co, norm(r["label"]))
        spots.setdefault(k, set()).add(spot(r))
        regions.setdefault(k, set()).add(region(r))
        emp_regions.setdefault(co, set()).add(region(r))
        if cities is not None and cities.metros:
            emp_metro.setdefault(co, {}).setdefault(spot(r), cities.metro(r["lat"], r["lng"]))

    def _near(a, b):
        return _km((a[0] * 0.02, a[1] * 0.02), (b[0] * 0.02, b[1] * 0.02)) <= OUTLET_KM

    # A label with more than OUTLET_CELLS separate spots within OUTLET_KM of one of them is an outlet
    # chain, and so is every spot of it within OUTLET_KM of such a one (a chain's ends see fewer
    # neighbours than its middle). Counted around places, not per nearest town or grid cell: a metro's
    # outlets are filed under its suburbs (Anekal, Hoskote, Yelahanka for Bengaluru) and straddle any line.
    chain = set()
    for k, ss in spots.items():
        if len(ss) <= OUTLET_CELLS:
            continue
        hubs = [p for p in ss if sum(1 for q in ss if _near(p, q)) > OUTLET_CELLS]
        chain.update((k, p) for p in ss if any(_near(p, h) for h in hubs))

    def crowded(r):
        return ((r["company"].lower(), norm(r["label"])), spot(r)) in chain

    def network(co):
        if cities is None or not cities.metros:     # populations unknown: no basis to judge
            return False
        near = list(emp_metro[co].values())
        return len(emp_regions[co]) > CHAIN_REGIONS or (
            len(near) >= NETWORK_MIN and sum(near) / len(near) < NETWORK_METRO_SHARE)

    nets = {co for co in emp_regions if network(co)}
    return [r for r in rows
            if len(regions[(r["company"].lower(), norm(r["label"]))]) <= CHAIN_REGIONS
            and not crowded(r)
            and (r["company"].lower() not in nets or OFFICE_WORDS.search(r["label"]))]


# Places no employer posts a job "at" under its own name: a school, showroom, godown or dark store named
# "Milan", "Yamaha" or "Blinkit" is a homonym's or a franchisee's, never the employer's office.
NOT_AN_OFFICE = re.compile(r"\b(school|college|academy|playground|ground|court|showroom|godown|kiln|hostel|"
                           r"guest ?house|church|temple|mosque|convent|tours|travels|sweets|restaurant|hotel|"
                           r"hospital|clinic|pharmacy|dark ?store|petrol ?pump|service ?(centre|center)|"
                           r"care|showroom|shopping|apartments?|residency|enclave)\b", re.I)
NOT_WORKS = {"brickworks", "brick_kiln", "kiln", "quarry", "mine_shaft"}


def kind_of(tags: dict):
    """'office' | 'works' | 'campus' | 'cowork' | None."""
    if tags.get("industrial") in NOT_WORKS:
        return None
    if tags.get("office") and tags["office"] not in ("government", "ngo", "association", "religion", "political_party"):
        return "office"
    if tags.get("building") in BUILDINGS:
        return "office"
    if tags.get("man_made") == "works" or tags.get("industrial"):
        return "works"
    if tags.get("landuse") in LANDUSE:
        return "campus"
    if tags.get("amenity") == "coworking_space" or tags.get("office") == "coworking":
        return "cowork"
    return None


def is_park(tags: dict) -> str:
    """The park's display name when the object is a named tech/IT/business park, SEZ or industrial estate."""
    name = (tags.get("name:en") or tags.get("name") or "").strip()
    if len(name) >= 5 and PARK_RE.search(name) and any(w not in PARK_GENERIC for w in norm(name).split()):
        return name
    return ""


def load_cities(country: str, path: str) -> list:
    """[(display name, lat, lng, population)] for a country, one name per point (population 0 if unknown). data/city_coords.json lists every
    spelling of a city at the same point ("bengaluru", "bangalore", "baeng-geollo", ...); the name shown
    is the one data/world_cities.json knows for this country with the largest population, so a row reads
    "Bengaluru", not a transliteration. A point none of whose spellings are known keeps its shortest one."""
    try:
        d = json.load(open(path, encoding="utf-8"))["places"]
    except Exception:
        return []
    try:
        known = json.load(open(os.path.join(os.path.dirname(path), "world_cities.json"), encoding="utf-8"))["cities"]
    except Exception:
        known = {}
    by_pt = {}
    for k, v in d.items():
        parts = k.split("|")
        if parts[0] != country or len(parts) < 2:
            continue
        name = parts[1]
        w = known.get(name)
        rank = (1, w[2] or 0, 0) if w and w[0] == country else (0, 0, -len(name))
        disp = w[1] if w and w[0] == country else name.title()
        pt = (float(v[0]), float(v[1]))
        if pt not in by_pt or rank > by_pt[pt][0]:
            by_pt[pt] = (rank, disp)
    return [(disp, pt[0], pt[1], r[1]) for pt, (r, disp) in by_pt.items()]


def _km(a, b) -> float:
    dlat = math.radians(b[0] - a[0])
    dlng = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371.0 * math.hypot(dlat, dlng)


class Cities:
    """Nearest named city within CITY_KM, on a 1-degree grid so a million lookups stay fast. Rows are
    (name, lat, lng) or (name, lat, lng, population); metro() asks whether a point lies within METRO_KM
    of a city of METRO_POP people or more."""

    def __init__(self, rows):
        self.grid, self.metros = {}, {}
        for row in rows:
            name, la, lo = row[:3]
            self.grid.setdefault((int(la), int(lo)), []).append((name, la, lo))
            if len(row) > 3 and (row[3] or 0) >= METRO_POP:
                self.metros.setdefault((int(la), int(lo)), []).append((la, lo))

    def metro(self, lat, lng) -> bool:
        return any(_km((lat, lng), pt) < METRO_KM
                   for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                   for pt in self.metros.get((int(lat) + dy, int(lng) + dx), ()))

    def near(self, lat, lng):
        best, bd = "", CITY_KM
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for name, la, lo in self.grid.get((int(lat) + dy, int(lng) + dx), ()):
                    d = _km((lat, lng), (la, lo))
                    if d < bd:
                        best, bd = name, d
        return best


def collect(objects, stems: dict, cities: Cities, bbox=None):
    """objects: iterable of (osm id, tags dict, (lat, lng)). Pure over its input, so it is testable
    without a PBF. Returns (offices, parks), each de-duplicated: an employer's same-kind objects within
    ~100 m are one row, a park name within ~1 km is one row."""
    offices, parks = {}, {}
    for osm_id, tags, pt in objects:
        if pt is None or not (-90 <= pt[0] <= 90 and -180 <= pt[1] <= 180):
            continue
        if bbox and not (bbox[0] <= pt[0] <= bbox[2] and bbox[1] <= pt[1] <= bbox[3]):
            continue
        lat, lng = round(pt[0], 5), round(pt[1], 5)
        kind = kind_of(tags)
        company = employer_for(tags, stems) if kind else None
        if company and NOT_AN_OFFICE.search(tags.get("name:en") or tags.get("name") or ""):
            company = None
        if company:
            label = safe_label((tags.get("name:en") or tags.get("name") or tags.get("operator") or company).strip(), company)
            ok = (company.lower(), kind, round(lat, 3), round(lng, 3))     # ~100 m
            offices.setdefault(ok, {"company": company, "label": label, "lat": lat, "lng": lng,
                                    "city": cities.near(lat, lng) or (tags.get("addr:city") or "").strip(),
                                    "kind": kind, "osm": osm_id})
            continue    # one employer's campus ("Infosys Electronic City Campus") is not a park
        pname = is_park(tags)
        if pname:
            pk = (norm(pname), round(lat, 2), round(lng, 2))
            parks.setdefault(pk, {"name": pname, "lat": lat, "lng": lng, "city": cities.near(lat, lng),
                                  "kind": "sez" if re.search(r"\bsez\b|special economic", pname, re.I) else "park",
                                  "osm": osm_id})
    return drop_outlet_networks(list(offices.values()), cities), list(parks.values())


# --- districts: suburbs, quarters and neighbourhoods -----------------------------------------------

DISTRICT_PLACES = {"suburb": 1, "quarter": 2, "neighbourhood": 3}    # bigger first when names collide
DISTRICT_GENERIC = {"nagar", "colony", "road", "layout", "sector", "phase", "block", "stage", "main", "cross",
                    "east", "west", "north", "south", "new", "old", "extension", "area", "town", "city",
                    "village", "market", "bazaar", "station", "camp", "gate", "park", "estate", "industrial",
                    "the", "of", "and", "street", "circle", "chowk", "bus", "stand", "railway", "office",
                    "remote", "hybrid", "onsite", "head", "quarters", "centre", "center"}
REGION_NAMES = {
    "india": {"india", "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat",
              "haryana", "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra",
              "manipur", "meghalaya", "mizoram", "nagaland", "odisha", "orissa", "punjab", "rajasthan", "sikkim",
              "tamil nadu", "telangana", "tripura", "uttar pradesh", "uttarakhand", "west bengal",
              "andaman and nicobar", "chandigarh", "dadra and nagar haveli", "daman and diu", "delhi", "ncr",
              "jammu and kashmir", "ladakh", "lakshadweep", "puducherry", "pondicherry", "ka", "mh", "tn",
              "ts", "ap", "up", "hr", "dl", "wb", "gj", "rj", "kl"},
}


def is_district(tags: dict):
    """(name, rank) for a named suburb, quarter or neighbourhood node, else None."""
    rank = DISTRICT_PLACES.get(tags.get("place", ""))
    name = (tags.get("name:en") or tags.get("name") or "").strip()
    return (name, rank) if rank and name else None


def districts(objects, cities, country: str, city_names=()) -> list:
    """Named districts a posting's location text may give ("Koramangala", "Sector 62"), for
    map_pins.locality_for: area-level points, never buildings. Left out: a name made only of generic
    words ("Main Road", "Industrial Area"; a numbered "Sector 62" is kept), shorter than 4 letters, or equal to a city, state or country
    name (a neighbourhood called "Karnataka" must not catch every "Bengaluru, Karnataka" posting).
    One row per name per ~1 km."""
    bad = set(REGION_NAMES.get(country, ())) | {norm(n) for n in city_names}
    out = {}
    for osm_id, tags, pt in objects:
        d = is_district(tags)
        if not d or pt is None:
            continue
        name, rank = d
        n = norm(name)
        words = n.split()
        sector = re.fullmatch(r"sector \d{1,3}[a-z]?", n)      # Noida's, Gurugram's and Navi Mumbai's grid
        if not sector and (len(n.replace(" ", "")) < 4 or n in bad
                           or all(w in DISTRICT_GENERIC or w.isdigit() for w in words) or not re.search(r"[a-z]", n)):
            continue
        lat, lng = round(pt[0], 5), round(pt[1], 5)
        k = (n, round(lat, 2), round(lng, 2))
        if k not in out or rank < out[k]["rank"]:
            out[k] = {"name": name, "lat": lat, "lng": lng, "city": cities.near(lat, lng), "rank": rank,
                      "osm": osm_id}
    return sorted(({k: v for k, v in r.items() if k != "rank"} for r in out.values()),
                  key=lambda r: (norm(r["name"]), r["lat"]))


def read_pbf(path: str):
    """Yield (osm id, tags, (lat, lng)) for every named node and closed or open way. Needs pyosmium."""
    import osmium
    fp = (osmium.FileProcessor(path)
          .with_locations()
          .with_filter(osmium.filter.EntityFilter(osmium.osm.NODE | osmium.osm.WAY))
          .with_filter(osmium.filter.KeyFilter(*NAME_KEYS)))
    for o in fp:
        tags = {t.k: t.v for t in o.tags}
        if not (kind_of(tags) or is_park(tags) or is_district(tags)):
            continue
        if o.is_node():
            loc = o.location
            pt = (loc.lat, loc.lon) if loc.valid() else None
            yield f"n{o.id}", tags, pt
        else:
            lats, lngs = [], []
            nds = list(o.nodes)
            if len(nds) > 1 and nds[0].ref == nds[-1].ref:
                nds = nds[:-1]          # a closed outline repeats its first node: count it once
            for n in nds:
                if n.location.valid():
                    lats.append(n.location.lat)
                    lngs.append(n.location.lon)
            pt = (sum(lats) / len(lats), sum(lngs) / len(lngs)) if lats else None
            yield f"w{o.id}", tags, pt


def read_osm_xml(path: str):
    """Same as read_pbf for a small .osm XML file (tests and spot checks); no pyosmium needed."""
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    nodes = {n.get("id"): (float(n.get("lat")), float(n.get("lon"))) for n in root.iter("node")}
    for n in root.iter("node"):
        tags = {t.get("k"): t.get("v") for t in n.iter("tag")}
        if tags:
            yield f"n{n.get('id')}", tags, nodes[n.get("id")]
    for w in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in w.iter("tag")}
        refs = [r.get("ref") for r in w.iter("nd")]
        if len(refs) > 1 and refs[0] == refs[-1]:
            refs = refs[:-1]
        pts = [nodes[r] for r in refs if r in nodes]
        if tags and pts:
            yield f"w{w.get('id')}", tags, (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def write_gz(path: str, doc: dict) -> int:
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(path, "wb") as fh, gzip.GzipFile(fileobj=fh, mode="wb", compresslevel=9, mtime=0) as f:
        f.write(raw)    # mtime=0: the same data gives the same bytes, so a rerun is no diff
    return len(raw)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbf", required=True, help="a Geofabrik .osm.pbf (or a small .osm XML for a dry check)")
    ap.add_argument("--country", default="india", help="location scope, as in data/city_coords.json")
    ap.add_argument("--targets", default=os.path.join(os.path.dirname(os.path.dirname(HERE)), "targets.json"))
    ap.add_argument("--cities", default=os.path.join(os.path.dirname(os.path.dirname(HERE)), "data", "city_coords.json"))
    ap.add_argument("--offices", default="data/offices_in.json.gz")
    ap.add_argument("--parks", default="data/parks_in.json.gz")
    ap.add_argument("--districts", default="", help="also write named suburbs/neighbourhoods here")
    a = ap.parse_args(argv)
    names = [t.get("name", "") for t in json.load(open(a.targets, encoding="utf-8")) if t.get("name")]
    cities = Cities(load_cities(a.country, a.cities))
    t0 = time.time()
    objects = list(read_osm_xml(a.pbf) if a.pbf.endswith(".osm") else read_pbf(a.pbf))
    stems = build_stems(names, common_words(t.get("name", "") for _i, t, _p in objects))
    offices, parks = collect(objects, stems, cities)
    offices.sort(key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))
    parks.sort(key=lambda p: (p["name"].lower(), p["lat"]))
    today = time.strftime("%Y-%m-%d")
    src = "OpenStreetMap contributors (ODbL), Geofabrik extract"
    b1 = write_gz(a.offices, {"source": src, "country": a.country, "at": today, "offices": offices})
    b2 = write_gz(a.parks, {"source": src, "country": a.country, "at": today, "parks": parks})
    print(f"{len(offices)} offices for {len({o['company'] for o in offices})} employers ({b1 // 1024} KB raw), "
          f"{len(parks)} parks ({b2 // 1024} KB raw), {time.time() - t0:.0f}s")
    if a.districts:
        try:
            spellings = [k.split("|", 1)[1] for k in json.load(open(a.cities, encoding="utf-8"))["places"]
                         if k.split("|", 1)[0] == a.country]
        except Exception:
            spellings = []
        ds = districts(objects, cities, a.country, spellings)
        b3 = write_gz(a.districts, {"source": src, "country": a.country, "at": today, "districts": ds})
        print(f"{len(ds)} districts ({b3 // 1024} KB raw)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
