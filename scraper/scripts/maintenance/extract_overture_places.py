"""Employer offices from Overture Maps places, for one country.

Overture places (CDLA-Permissive 2.0; Meta, Microsoft, Foursquare and other sources merged) list tens of
millions of businesses with a name, brand, website and category. Unlike OpenStreetMap they carry a
website, so an office can be tied to an employer by its domain, not only by its name. Read with DuckDB
straight from the public release on S3 on a hosted runner (.github/workflows/campus-extract.yml);
never on the edge node.

  python scripts/maintenance/extract_overture_places.py --country IN --scope india --out data/offices_ov_in.json.gz

A place is an employer's office when its name or brand starts with the employer's stem (the same rule as
extract_osm_campuses.py) AND one of these holds:
  site   its website's registrable name is the employer's: its own careers site, its name run together
         ("tataconsultancyservices") or its initials ("tcs");
  brand  Overture's brand name for it starts with the employer's stem;
  office its category path says office, corporate, industrial, factory, coworking, IT, software,
         engineering, research or similar, and nothing consumer-facing.
A name alone is never enough: "Apple Medical Store" is not Apple. Output rows carry which rule matched.
"""
import argparse
import json
import os
import re
import sys
import time
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from scripts.maintenance.extract_osm_campuses import (  # noqa: E402
    Cities, build_stems, load_cities, norm, write_gz)
from scripts.maintenance.fetch_osm_city_offices import stem  # noqa: E402
from scripts.maintenance.fetch_osm_techparks import COUNTRY_BBOX  # noqa: E402

OFFICE_WORDS = ("office", "corporate", "headquarter", "industrial", "factory", "manufactur", "coworking",
                "information_technology", "software", "it_service", "engineering", "research", "laboratory",
                "business_service", "professional_service", "consult", "bpo", "call_center", "data_center",
                "warehouse", "logistics", "plant", "technology")
# Whole words of the category path ("storage_facility" is not a "store").
CONSUMER_WORDS = {"restaurant", "cafe", "store", "shop", "retail", "atm", "fuel", "gas", "salon", "bar", "food",
                  "grocery", "pharmacy", "school", "hospital", "clinic", "hotel", "religious", "showroom",
                  "dealer", "dealership", "repair", "outlet", "eatery", "bakery", "supermarket"}
MIN_CONFIDENCE = 0.6
_ATS_HOSTS = ("greenhouse.io", "lever.co", "myworkdayjobs.com", "workday.com", "smartrecruiters.com",
              "ashbyhq.com", "icims.com", "successfactors.com", "successfactors.eu", "taleo.net", "darwinbox.in",
              "jobvite.com", "workable.com", "breezy.hr", "recruitee.com", "bamboohr.com", "teamtailor.com",
              "zohorecruit.com", "zohorecruit.in", "phenompeople.com", "oraclecloud.com", "jazzhr.com",
              "personio.de", "pinpointhq.com", "eightfold.ai", "avature.net", "keka.com", "freshteam.com")


def site_label(url: str) -> str:
    """'https://careers.infosys.com/x' -> 'infosys'; 'tcs.co.in' -> 'tcs'. '' when unreadable."""
    host = urlparse(url if "//" in (url or "") else "//" + (url or "")).hostname or ""
    parts = [p for p in host.lower().split(".") if p and p != "www"]
    if len(parts) < 2:
        return ""
    if len(parts) >= 3 and parts[-2] in ("co", "com", "net", "org", "ac", "gov", "edu") and len(parts[-1]) == 2:
        return parts[-3]
    return parts[-2]


def employer_labels(targets) -> dict:
    """{employer display name: {site labels that are that employer's}}: its careers host when that is
    not an ATS, its stem run together, and its initials when they are three letters or more."""
    out = {}
    for t in targets:
        name = t.get("name") or ""
        if not name:
            continue
        labels = set()
        host = (urlparse(t.get("careers_url") or "").hostname or "").lower()
        if host and not any(host == h or host.endswith("." + h) for h in _ATS_HOSTS):
            lab = site_label(host)
            if lab:
                labels.add(lab)
        words = norm(stem(name)).split()
        if words:
            labels.add("".join(words))
            if len(words) >= 3:
                labels.add("".join(w[0] for w in words))
        out.setdefault(name, set()).update(labels)
    return out


def _starts(value: str, stems: dict):
    v = norm(value)
    if not v:
        return None
    for st, display in stems.get(v.split(" ", 1)[0], ()):
        if v == st or v.startswith(st + " "):
            return display
    return None


def match(place: dict, stems: dict, labels: dict):
    """(employer, rule) for one place, else None. place: {name, brand, websites, hierarchy, confidence}.
    Pure, so it is testable without DuckDB."""
    if (place.get("confidence") or 0) < MIN_CONFIDENCE:
        return None
    brand = place.get("brand") or ""
    company = _starts(place.get("name") or "", stems) or _starts(brand, stems)
    if not company:
        return None
    sites = {site_label(w) for w in (place.get("websites") or []) if w}
    if sites & labels.get(company, set()):
        return company, "site"
    if brand and _starts(brand, stems) == company:
        return company, "brand"
    path = " ".join(place.get("hierarchy") or []).lower()
    words = set(re.findall(r"[a-z]+", path))
    if any(w in path for w in OFFICE_WORDS) and not (words & CONSUMER_WORDS):
        return company, "office"
    return None


def collect(places, stems, labels, cities: Cities, country: str = ""):
    """places: iterable of dicts as match() takes, plus lat, lng, country. One row per employer per ~100 m."""
    out = {}
    for p in places:
        if country and p.get("country") and p["country"].upper() != country.upper():
            continue
        m = match(p, stems, labels)
        if not m:
            continue
        company, rule = m
        lat, lng = round(float(p["lat"]), 5), round(float(p["lng"]), 5)
        key = (company.lower(), round(lat, 3), round(lng, 3))
        row = {"company": company, "label": (p.get("name") or company).strip(), "lat": lat, "lng": lng,
               "city": cities.near(lat, lng), "kind": "office", "ev": rule, "ov": p.get("id", "")}
        old = out.get(key)
        if old is None or ("site", "brand", "office").index(rule) < ("site", "brand", "office").index(old["ev"]):
            out[key] = row
    return sorted(out.values(), key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))


SQL = """
SELECT id, names.primary AS name, brand.names.primary AS brand, websites, taxonomy.hierarchy AS hierarchy,
       confidence, addresses[1].country AS country,
       (bbox.ymin + bbox.ymax) / 2 AS lat, (bbox.xmin + bbox.xmax) / 2 AS lng
FROM read_parquet(?, hive_partitioning = 1)
WHERE bbox.xmin BETWEEN ? AND ? AND bbox.ymin BETWEEN ? AND ? AND confidence >= ?
"""


def read_places(source: str, bbox, batch: int = 100_000):
    """Yield place dicts from Overture parquet (an s3:// release glob or a local file). Needs duckdb."""
    import duckdb
    con = duckdb.connect()
    if source.startswith("s3://"):
        con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    s, w, n, e = bbox
    cur = con.execute(SQL, [source, w, e, s, n, MIN_CONFIDENCE])
    cols = [d[0] for d in cur.description]
    while True:
        rows = cur.fetchmany(batch)
        if not rows:
            break
        for r in rows:
            yield dict(zip(cols, r))


def latest_release() -> str:
    import duckdb
    return duckdb.sql("SELECT latest FROM 'https://stac.overturemaps.org/catalog.json'").fetchone()[0]


def main(argv=None) -> int:
    root = os.path.dirname(os.path.dirname(HERE))
    ap = argparse.ArgumentParser()
    ap.add_argument("--country", default="IN", help="ISO code with a box in fetch_osm_techparks.COUNTRY_BBOX")
    ap.add_argument("--scope", default="india", help="location scope, as in data/city_coords.json")
    ap.add_argument("--source", default="", help="parquet path or glob; default: the latest Overture release on S3")
    ap.add_argument("--targets", default=os.path.join(root, "targets.json"))
    ap.add_argument("--cities", default=os.path.join(root, "data", "city_coords.json"))
    ap.add_argument("--out", default="data/offices_ov_in.json.gz")
    a = ap.parse_args(argv)
    bbox = COUNTRY_BBOX[a.country.upper()]
    release = ""
    source = a.source
    if not source:
        release = latest_release()
        source = f"s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"
    targets = json.load(open(a.targets, encoding="utf-8"))
    names = [t["name"] for t in targets if t.get("name")]
    t0 = time.time()
    offices = collect(read_places(source, bbox), build_stems(names), employer_labels(targets),
                      Cities(load_cities(a.scope, a.cities)), a.country)
    n = write_gz(a.out, {"source": "Overture Maps Foundation places (CDLA-Permissive 2.0)", "release": release,
                         "country": a.scope, "at": time.strftime("%Y-%m-%d"), "offices": offices})
    by = {}
    for o in offices:
        by[o["ev"]] = by.get(o["ev"], 0) + 1
    print(f"{len(offices)} offices for {len({o['company'] for o in offices})} employers {by} "
          f"({n // 1024} KB raw), {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
