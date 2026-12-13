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


def build_stems(names) -> dict:
    """{first word: [(normalised stem, display name), ...]} for every employer. A stem needs MIN_STEM
    letters and must not be a generic word on its own. Longer stems come first so 'Tata Consultancy
    Services' wins over 'Tata'."""
    out = {}
    for display in names:
        st = norm(stem(display))
        if len(st.replace(" ", "")) < MIN_STEM or st in GENERIC_STEMS:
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
            if v == st or v.startswith(st + " "):
                return display
    return None


def safe_label(label: str, company: str) -> str:
    """The office's label, or the employer's name when the label does not start with it. map_pins puts a
    posting at an office whose label its location text contains, so a label such as "Bangalore" or
    "Building 5" (an operator-matched object's own name) would pull unrelated postings onto it."""
    if norm(label).startswith(norm(stem(company))):
        return label
    return company


OUTLET_CELLS = 6      # one label in more separate ~2 km cells of a city than this is a chain of outlets


def drop_outlet_networks(rows: list) -> list:
    """Drop an employer's same-named places spread over more than OUTLET_CELLS separate spots of one
    city: fuel pumps, branches and stores all called "Indian Oil Corporation Ltd.", not offices. One
    campus's many buildings share a label too, but sit in one or two cells, so they stay."""
    cells = {}
    for r in rows:
        k = (r["company"].lower(), norm(r["label"]), r.get("city") or "")
        cells.setdefault(k, set()).add((round(r["lat"] / 0.02), round(r["lng"] / 0.02)))
    return [r for r in rows if len(cells[(r["company"].lower(), norm(r["label"]), r.get("city") or "")]) <= OUTLET_CELLS]


def kind_of(tags: dict):
    """'office' | 'works' | 'campus' | 'cowork' | None."""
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
    """[(name, lat, lng)] for a country from data/city_coords.json ('<scope>|<name>' keys)."""
    try:
        d = json.load(open(path, encoding="utf-8"))["places"]
    except Exception:
        return []
    out = []
    for k, v in d.items():
        parts = k.split("|")
        if parts[0] == country and len(parts) >= 2:
            out.append((parts[1].title(), float(v[0]), float(v[1])))
    return out


def _km(a, b) -> float:
    dlat = math.radians(b[0] - a[0])
    dlng = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371.0 * math.hypot(dlat, dlng)


class Cities:
    """Nearest named city within CITY_KM, on a 1-degree grid so a million lookups stay fast."""

    def __init__(self, rows):
        self.grid = {}
        for name, la, lo in rows:
            self.grid.setdefault((int(la), int(lo)), []).append((name, la, lo))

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
    return drop_outlet_networks(list(offices.values())), list(parks.values())


def read_pbf(path: str):
    """Yield (osm id, tags, (lat, lng)) for every named node and closed or open way. Needs pyosmium."""
    import osmium
    fp = (osmium.FileProcessor(path)
          .with_locations()
          .with_filter(osmium.filter.EntityFilter(osmium.osm.NODE | osmium.osm.WAY))
          .with_filter(osmium.filter.KeyFilter(*NAME_KEYS)))
    for o in fp:
        tags = {t.k: t.v for t in o.tags}
        if not (kind_of(tags) or is_park(tags)):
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
    a = ap.parse_args(argv)
    names = [t.get("name", "") for t in json.load(open(a.targets, encoding="utf-8")) if t.get("name")]
    stems = build_stems(names)
    cities = Cities(load_cities(a.country, a.cities))
    t0 = time.time()
    objects = read_osm_xml(a.pbf) if a.pbf.endswith(".osm") else read_pbf(a.pbf)
    offices, parks = collect(objects, stems, cities)
    offices.sort(key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))
    parks.sort(key=lambda p: (p["name"].lower(), p["lat"]))
    today = time.strftime("%Y-%m-%d")
    src = "OpenStreetMap contributors (ODbL), Geofabrik extract"
    b1 = write_gz(a.offices, {"source": src, "country": a.country, "at": today, "offices": offices})
    b2 = write_gz(a.parks, {"source": src, "country": a.country, "at": today, "parks": parks})
    print(f"{len(offices)} offices for {len({o['company'] for o in offices})} employers ({b1 // 1024} KB raw), "
          f"{len(parks)} parks ({b2 // 1024} KB raw), {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
