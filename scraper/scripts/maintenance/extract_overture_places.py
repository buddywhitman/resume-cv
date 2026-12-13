"""Employer offices from Overture Maps places, for one country.

Overture places (CDLA-Permissive 2.0; Meta, Microsoft, Foursquare and other sources merged) list tens of
millions of businesses with a name, brand, website and category. Unlike OpenStreetMap they carry a
website, so an office can be tied to an employer by its domain, not only by its name. Read with DuckDB
straight from the public release on S3 on a hosted runner (.github/workflows/campus-extract.yml);
never on the edge node.

  python scripts/maintenance/extract_overture_places.py --country IN          # data/offices_ov_in.json.gz
  python scripts/maintenance/extract_overture_places.py --country US,GB,DE    # one file per country
  python scripts/maintenance/extract_overture_places.py --country ALL         # every country with a box

A place is an employer's office when its name or brand starts with the employer's stem (the same rule as
extract_osm_campuses.py), it is a workplace (is_workplace: a corporate office, B2B, technical or
professional service, never an ATM, branch, store, fuel pump, franchise agent or anything else
consumer-facing) AND one of these holds:
  site   its website's registrable name is the employer's: its own careers site, its name run together
         ("tataconsultancyservices") or its initials ("tcs");
  brand  Overture's brand name for it starts with the employer's stem, and the stem has two words or more;
  office the employer's stem has two words or more and the place lists no other website.
A name alone is never enough for a one-word employer: "Apple Medical Store" is not Apple. Output rows
carry which rule matched. Measured on Bengaluru before shipping; see docs/ingestion.md.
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
    LEGAL_WORDS, Cities, build_stems, drop_outlet_networks, load_cities, norm, safe_label, write_gz)
from scripts.maintenance.fetch_osm_city_offices import stem  # noqa: E402
from scripts.maintenance.fetch_osm_techparks import COUNTRY_BBOX  # noqa: E402

# A workplace, by Overture's category path. Measured on 95k Bengaluru places (2026-11-18 release): a
# name and website alone also return ATMs, bank branches, fuel pumps, stores and franchise agents, so
# every rule also needs the place to sit under services_and_business in one of these branches, and
# nothing consumer-facing anywhere in its path.
WORK_BRANCHES = {"corporate_or_business_office", "b2b_service", "technical_service", "professional_service",
                 "telecommunications_service", "research_institute", "commercial_industrial"}
CONSUMER_WORDS = {"restaurant", "cafe", "store", "shop", "retail", "atm", "fuel", "gas", "salon", "bar", "food",
                  "grocery", "pharmacy", "school", "hospital", "clinic", "hotel", "religious", "showroom",
                  "dealer", "dealership", "repair", "outlet", "eatery", "bakery", "supermarket", "charging",
                  "bank", "credit", "insurance", "agent", "broker", "rental", "lodging", "gym", "tutoring"}
# A place name with one of these is an outlet, a franchise or a person, not the employer's own site
# ("HDFC ERGO Insurance Agent: <name>", "Angel One Ltd. - <name>", "Samsung SmartPlaza - ABM").
NAME_BLOCK = re.compile(r"\b(atm|store|shop|agent|agency|dealer|dealers|distributor|franchise|showroom|outlet|"
                        r"branch|charging|station|pump|smart ?plaza|smart ?cafe|service (centre|center)|"
                        r"exclusive|authori[sz]ed|reseller|stockist|kiosk|packers|movers|arena|nexa|workshop)\b|:| - ", re.I)
# Words that, after the employer's own name, make a place a dealer's or franchisee's shop: "Panasonic India
# Karwa Enterprises", "Tata Motors VST Motors", "Bajaj Finserv- Kun Motorcycles". Matched only in what
# follows the employer's name, since "Tata Motors" itself says "motors".
DEALER_WORDS = re.compile(r"\b(enterprises?|motors?|motorcycles?|automobiles?|autos?|automotive|electronics|"
                          r"electricals|agencies|traders?|trading|sales|udyog|cools|furniture|partner|bros|"
                          r"brothers|gold loan|express|broadband|relationship|wheels|cars|marketing|associates)\b", re.I)
_SITE_TLDS = {"com", "in", "co", "io", "ai", "net", "org", "tech", "dev", "app", "global", "group"}
MIN_CONFIDENCE = 0.6
_ATS_HOSTS = ("greenhouse.io", "lever.co", "myworkdayjobs.com", "workday.com", "smartrecruiters.com",
              "ashbyhq.com", "icims.com", "successfactors.com", "successfactors.eu", "taleo.net", "darwinbox.in",
              "jobvite.com", "workable.com", "breezy.hr", "recruitee.com", "bamboohr.com", "teamtailor.com",
              "zohorecruit.com", "zohorecruit.in", "phenompeople.com", "oraclecloud.com", "jazzhr.com",
              "personio.de", "pinpointhq.com", "eightfold.ai", "avature.net", "keka.com", "freshteam.com")


def site_label(url: str) -> str:
    """'https://careers.infosys.com/x' -> 'infosys'; 'tcs.co.in' -> 'tcs'. '' when unreadable or when the
    domain is not a company's (an .edu, .gov or .ac domain, or an unusual TLD such as bolt.earth)."""
    host = urlparse(url if "//" in (url or "") else "//" + (url or "")).hostname or ""
    parts = [p for p in host.lower().split(".") if p and p != "www"]
    if len(parts) < 2:
        return ""
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "net", "org", "ac", "gov", "edu", "res", "nic"):
        return parts[-3] if parts[-2] in ("co", "com", "net", "org") else ""
    return parts[-2] if parts[-1] in _SITE_TLDS or len(parts[-1]) == 2 else ""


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


def is_workplace(place: dict) -> bool:
    """Under services_and_business in a work branch, nothing consumer-facing in the path or the name."""
    path = [x.lower() for x in (place.get("hierarchy") or [])]
    if len(path) < 2 or path[0] != "services_and_business" or path[1] not in WORK_BRANCHES:
        return False
    if set(re.findall(r"[a-z]+", " ".join(path))) & CONSUMER_WORDS:
        return False
    return not NAME_BLOCK.search(place.get("name") or "")


# What may follow the employer's whole name in a place that the office rule accepts on its name alone.
OFFICE_REST = {"office", "offices", "headquarters", "hq", "corporate", "campus", "head", "regional", "global",
               "center", "centre", "india", "usa", "us", "uk", "america", "north", "canada", "singapore",
               "inc", "llc", "ltd", "pvt"}


def names_the_employer(name: str, company: str) -> bool:
    """The place's name is the employer's whole name, less legal words, followed by nothing but office
    words ("Refresh of Cleveland LLC", "T-Mobile Corporate Office"). In the US, the office rule taking
    any place that only started with a two-word stem kept "Red Hawk Midstream" for Red Hawk
    Technologies, "Royal Oaks Energy Services" for Royal Oaks and "Lone Star House of Quilts" for Lone
    Star Ag: 14 of a sample of 20 were other businesses."""
    n = [w for w in norm(name).split() if w not in LEGAL_WORDS]
    c = [w for w in norm(company).split() if w not in LEGAL_WORDS]
    return bool(c) and n[:len(c)] == c and set(n[len(c):]) <= OFFICE_REST


def match(place: dict, stems: dict, labels: dict):
    """(employer, rule) for one place, else None. place: {name, brand, websites, hierarchy, confidence}.
    Pure, so it is testable without DuckDB. Every rule needs is_workplace(); on top of that:
      site   the website is the employer's;
      brand  Overture's brand is the employer;
      office the name alone, only for an employer whose stem has two words or more ("Tonbo Imaging"),
             since one-word stems ("Quantum", "Third") collide with other businesses' names, and only
             when the name is the employer's whole name and office words (names_the_employer)."""
    if (place.get("confidence") or 0) < MIN_CONFIDENCE or not is_workplace(place):
        return None
    brand = place.get("brand") or ""
    company = _starts(place.get("name") or "", stems) or _starts(brand, stems)
    if not company:
        return None
    sites = {site_label(w) for w in (place.get("websites") or []) if w} - {""}
    if sites & labels.get(company, set()):
        return company, "site"
    two_words = len(norm(stem(company)).split()) >= 2
    if brand and _starts(brand, stems) == company and two_words:
        return company, "brand"     # a one-word brand alone ("Honda") is a dealer as often as an office
    if two_words and not sites and names_the_employer(place.get("name") or "", company):
        return company, "office"
    return None


def is_dealer(name: str, company: str) -> bool:
    """Whether what a place's name says after the employer's name marks it a dealer or franchisee."""
    n, c = norm(name), norm(company)
    for lead in (c, norm(stem(company))):
        if lead and n.startswith(lead):
            return bool(DEALER_WORDS.search(n[len(lead):]))
    return False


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
        if is_dealer(p.get("name") or "", company):
            continue
        lat, lng = round(float(p["lat"]), 5), round(float(p["lng"]), 5)
        key = (company.lower(), round(lat, 3), round(lng, 3))
        row = {"company": company, "label": safe_label((p.get("name") or company).strip(), company), "lat": lat, "lng": lng,
               "city": cities.near(lat, lng), "kind": "office", "ev": rule, "ov": p.get("id", "")}
        old = out.get(key)
        if old is None or ("site", "brand", "office").index(rule) < ("site", "brand", "office").index(old["ev"]):
            out[key] = row
    return sorted(drop_outlet_networks(list(out.values()), cities), key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))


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
        con.execute("INSTALL httpfs; LOAD httpfs;")
        # The release is public: read it anonymously, so AWS credentials in the environment (a CI
        # runner's, a proxy's) are never sent and never make the read fail.
        con.execute("CREATE OR REPLACE SECRET overture (TYPE s3, KEY_ID '', SECRET '', REGION 'us-west-2', "
                    "SCOPE 's3://overturemaps-us-west-2')")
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
    return duckdb.connect().execute("SELECT latest FROM 'https://stac.overturemaps.org/catalog.json'").fetchone()[0]


SCOPE_OF = {"IN": "india", "GB": "uk"}     # data/city_coords.json scopes; every other country is its ISO code


def run_country(iso: str, source: str, release: str, targets, stems, labels, cities_path: str, out: str) -> dict:
    scope = SCOPE_OF.get(iso, iso.lower())
    t0 = time.time()
    offices = collect(read_places(source, COUNTRY_BBOX[iso]), stems, labels,
                      Cities(load_cities(scope, cities_path)), iso)
    n = write_gz(out, {"source": "Overture Maps Foundation places (CDLA-Permissive 2.0)", "release": release,
                       "country": scope, "at": time.strftime("%Y-%m-%d"), "offices": offices})
    by = {}
    for o in offices:
        by[o["ev"]] = by.get(o["ev"], 0) + 1
    print(f"{iso}: {len(offices)} offices for {len({o['company'] for o in offices})} employers {by} "
          f"({n // 1024} KB raw), {time.time() - t0:.0f}s", flush=True)
    return {"offices": len(offices), "employers": len({o["company"] for o in offices}), **by}


def main(argv=None) -> int:
    root = os.path.dirname(os.path.dirname(HERE))
    ap = argparse.ArgumentParser()
    ap.add_argument("--country", default="IN", help="ISO code(s), comma separated, each with a box in "
                    "fetch_osm_techparks.COUNTRY_BBOX; ALL runs every country there")
    ap.add_argument("--scope", default="", help="ignored (kept for old callers); the scope follows the country")
    ap.add_argument("--source", default="", help="parquet path or glob; default: the latest Overture release on S3")
    ap.add_argument("--targets", default=os.path.join(root, "targets.json"))
    ap.add_argument("--cities", default=os.path.join(root, "data", "city_coords.json"))
    ap.add_argument("--out", default="", help="output file for one country; default data/offices_ov_<iso>.json.gz")
    a = ap.parse_args(argv)
    isos = sorted(COUNTRY_BBOX) if a.country.strip().upper() == "ALL" else \
        [c.strip().upper() for c in a.country.split(",") if c.strip()]
    release, source = "", a.source
    if not source:
        release = latest_release()
        source = f"s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"
    targets = json.load(open(a.targets, encoding="utf-8"))
    stems = build_stems([t["name"] for t in targets if t.get("name")])
    labels = employer_labels(targets)
    for iso in isos:
        out = a.out if (a.out and len(isos) == 1) else os.path.join(root, "data", f"offices_ov_{iso.lower()}.json.gz")
        run_country(iso, source, release, targets, stems, labels, a.cities, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
