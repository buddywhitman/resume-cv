#!/usr/bin/env python3
"""Employers' head offices from official company registries, for the job map.

Sources (each a public filing the company itself made, never a guess):

  sec   United States. EDGAR's company lookup gives the filer whose name, less legal words, equals the
        employer's; its filing record (data.sec.gov submissions) gives the business address, which the
        filer states as its principal executive office or, on a Form D, its principal place of business:
        the route by which privately held startups raising money show up. Public domain. The address is
        placed by the US Census geocoder (public domain).

  ch    United Kingdom. Companies House's bulk register (OGL): an active company with the employer's
        name whose registered office is its own premises (not dormant, no care-of, no PO box, not an
        address more than CH_MASS active companies share, premises named or full/medium accounts),
        placed at its postcode (postcodes.io, ONS Postcode Directory, OGL).

  gleif Worldwide. The LEI Golden Copy (CC0): an active entity (never a fund, trust or person) with the
        employer's legal name, placed by the tech park or business district its headquarters address
        names (map_pins.locality_for over localities.json and the parks files), else in the US by the
        Census geocoder and in the UK by postcode. Elsewhere an address without a known park or
        district is left out, never geocoded by guess.

A filer is kept only when all of these hold, so a homonym, a fund or a person's home never becomes an
office:
  - its name, less legal words, equals the employer's (Stripe, Inc. for "Stripe"; never Stripes V, LP);
  - EDGAR records it as an operating company (pooled funds, SPVs and trusts named after a startup,
    such as "Hiive Anthropic Series VII", are "other");
  - its business address is not an apartment, and the geocoder matched it;
  - it lies within NEAR_KM of a city where the employer has at least MIN_ROLES live roles (from a
    presence file built off the public map API), so the map only ever gains a building for postings
    it already shows there;
  - exactly one filer passes, else the employer is left alone (ambiguous).

  python scripts/maintenance/harvest_registry_offices.py sec --presence presence_us.json \
      --out data/offices_sec.json.gz

The presence file is {"companies": {company: [[city, lat, lng, roles], ...]}}; build it with
--from-map BASE --country us (reads /api/map/pins and /api/map/place, one request a second).

Rows: {company, label "<company> head office", lat, lng, city, kind "office", ev "sec", cik}. No street
address is stored; the CIK lets anyone check the filing.
"""
import argparse
import csv
import io
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from scripts.maintenance.extract_osm_campuses import LEGAL_WORDS, norm, write_gz  # noqa: E402
from scripts.maintenance.fetch_osm_city_offices import stem  # noqa: E402

UA = "Employed job map research (jobs.guaqai.me)"   # a client name, no personal contact
SEC_PAUSE = 0.15          # SEC fair access: at most 10 requests a second
NEAR_KM = 40
MIN_ROLES = 3
CENSUS_BATCH = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
_APARTMENT = re.compile(r"\b(apt|apartment|residence|flat)\b", re.I)
_MAILBOX = re.compile(r"\b(pmb|p\.?\s?o\.?\s?box|post office box|box \d+)\b", re.I)
# A private filer's address names premises (a suite, floor, building), not a house: a startup that files
# only Form D may list a director's home, which must never become a pin.
_PREMISES = re.compile(r"(\b(suite|ste|floor|fl|unit|building|bldg|tower|plaza|center|centre|park|campus|"
                       r"office|offices)\b|#\s?\d|\d+(st|nd|rd|th) (fl|floor))", re.I)
_REPORTING = {"10-K", "10-Q", "20-F", "40-F", "8-K", "S-1", "F-1", "DRS", "10-K/A", "S-1/A", "DRS/A"}
_EXTRA_LEGAL = {"pbc", "incorporated", "company", "holdings", "group", "lllp", "na", "n a", "com"}   # "Amazon.com"


def name_key(name: str) -> str:
    """'Stripe, Inc.' -> 'stripe'; 'Anthropic, PBC' -> 'anthropic'. Legal words only are dropped."""
    name = re.sub(r"\(.*?\)", " ", name or "")
    words = [w for w in norm(name).split() if w not in LEGAL_WORDS and w not in _EXTRA_LEGAL]
    return " ".join(words)


def stem_key(name: str) -> str:
    """name_key after stem() has also dropped descriptive words: 'Cisco Systems, Inc.' -> 'cisco'."""
    return name_key(stem(re.sub(r"\(.*?\)", " ", name or "")))


def canonical_key(name: str) -> str:
    """name_key of entities.resolve()'s canonical name: the reviewed alias table turns "Meta" into
    "meta platforms" and "Jpmc" into "jpmorgan chase", which then meet the filers' legal names."""
    try:
        import entities
        return name_key(entities.resolve(name).get("canonical") or "")
    except Exception:
        return ""


_US_EXCHANGES = {"NASDAQ", "NYSE", "NYSE AMERICAN", "NYSEARCA", "AMEX", "CBOE"}


def us_ticker(name: str) -> str:
    """The US ticker of a listed employer from entities' reviewed issuer table, else ''."""
    try:
        import entities
        r = entities.resolve(name)
    except Exception:
        return ""
    if (r.get("exchange") or "").upper() in _US_EXCHANGES and r.get("ticker"):
        return r["ticker"].upper()
    return ""


def filer_tickers(display: str) -> set:
    """'Meta Platforms, Inc. (META, METAM)' -> {'META', 'METAM'}."""
    m = re.search(r"\(([A-Z0-9.\-, ]+)\)\s*$", display or "")
    return {t.strip() for t in m.group(1).split(",") if t.strip()} if m else set()


def candidates(company: str, hits) -> list:
    """CIKs of the EDGAR entities (from the keysTyped lookup) that carry the employer's US ticker (a
    listed employer: "Meta" and "Meta Platforms, Inc. (META, METAM)"); failing that, whose name equals
    the employer's, less legal words; failing that, whose stem of two words or more equals the
    employer's ("Beta Technologies" and "Beta Technologies Holdings"). The city check and the one-filer rule in decide() keep the looser
    passes safe."""
    names = [(str(h["_id"]).zfill(10), (h.get("_source") or {}).get("entity", "")) for h in hits]
    tick = us_ticker(company)
    if tick:
        found = [cik for cik, n in names if tick in filer_tickers(n)]
        if found:
            return found
    for key in (name_key, stem_key, canonical_key):
        want = key(company)
        if not want or (key is stem_key and len(want.split()) < 2):
            continue        # a one-word stem ("Temporal Technologies" -> "temporal") is too common to trust
        found = [cik for cik, n in names if key(n) == want]
        if found:
            return found
    return []


def business_address(sub: dict):
    """(street, city, state, zip) from a data.sec.gov submissions record, or None when EDGAR does not
    record an operating company with a US business address that is not an apartment or a mailbox. A
    filer with no periodic or registration filing (a private company known only from Form D) must also
    name premises (a suite, floor or building) so a home address is never used."""
    if (sub.get("entityType") or "").lower() != "operating":
        return None
    a = (sub.get("addresses") or {}).get("business") or {}
    if a.get("isForeignLocation") or not a.get("street1") or not a.get("city") or not a.get("zipCode"):
        return None
    street = " ".join(x for x in (a.get("street1"), a.get("street2")) if x)
    if _APARTMENT.search(street) or _MAILBOX.search(street):
        return None
    forms = set(((sub.get("filings") or {}).get("recent") or {}).get("form") or [])
    if not forms & _REPORTING and not _PREMISES.search(street):
        return None
    st = a.get("stateOrCountry") or ""
    if not re.fullmatch(r"[A-Z]{2}", st):
        return None
    return street, a["city"], st, a["zipCode"][:5]


def _km(a, b) -> float:
    dlat = math.radians(b[0] - a[0])
    dlng = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371 * math.hypot(dlat, dlng)


def corroborating_city(pt, presence_rows, km: float = NEAR_KM, min_roles: int = MIN_ROLES):
    """The employer's city (name) within km of pt where it has min_roles roles or more, else None."""
    best = None
    for city, lat, lng, n in presence_rows:
        if n >= min_roles:
            d = _km(pt, (lat, lng))
            if d <= km and (best is None or d < best[0]):
                best = (d, city)
    return best[1] if best else None


def parse_census(text: str) -> dict:
    """{id: (lat, lng)} from the Census batch geocoder's CSV reply; only 'Match' rows."""
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 6 and row[2] == "Match":
            try:
                lng, lat = (float(x) for x in row[5].split(","))
            except ValueError:
                continue
            out[row[0]] = (round(lat, 5), round(lng, 5))
    return out


def decide(company: str, filers: list, presence_rows, ev: str = "sec", what: str = "head office",
           id_key: str = "cik") -> dict:
    """filers: [(registry id, (lat, lng) or None)]. The one row to keep, or None when zero or several
    pass."""
    passing = []
    for cik, pt in filers:
        if pt is None:
            continue
        city = corroborating_city(pt, presence_rows)
        # Two registrations at one address (an old and a new registrant, a parent and its operating
        # company) are one office, not an ambiguity.
        if city and not any(_km(pt, q) <= 0.5 for _c, q, _x in passing):
            passing.append((cik, pt, city))
    if len(passing) != 1:
        return None
    cik, pt, city = passing[0]
    return {"company": company, "label": f"{company} {what}", "lat": pt[0], "lng": pt[1],
            "city": city, "kind": "office", "ev": ev, id_key: cik}


# Registry entities a review found are not the employer, though every rule passed: same exact name, a
# real trading company, the right city. Keyed by (source, registry id); each with the reason.
REVIEWED_NOT = {
    ("ch", "03419641"): "Axon Group Limited, a UK IT consultancy, not Axon Enterprise",
    ("ch", "00814361"): "Vanguard Holdings Limited (1964), not The Vanguard Group",
    ("ch", "06262884"): "Reach Holdings Limited in Woking; no link to Reach plc found",
    ("gleif", "2138006BYMEHE5XNVK08"): "Unity (Services) Limited, Knightsbridge; not Unity Technologies",
}


def reviewed_out(rows: list) -> list:
    keep = []
    for r in rows:
        rid = r.get("cik") or r.get("ch") or r.get("lei")
        if (r.get("ev"), rid) not in REVIEWED_NOT:
            keep.append(r)
    return keep


# --- network ---------------------------------------------------------------------------------------

def _get(url: str, timeout: int = 60):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def lookup(company: str) -> list:
    q = urllib.parse.quote(stem_key(company) or name_key(company))
    time.sleep(SEC_PAUSE)
    return _get(f"https://efts.sec.gov/LATEST/search-index?keysTyped={q}").get("hits", {}).get("hits", [])


def submissions(cik: str) -> dict:
    time.sleep(SEC_PAUSE)
    return _get(f"https://data.sec.gov/submissions/CIK{cik}.json")


def geocode(addresses: dict) -> dict:
    """{id: (street, city, state, zip)} -> {id: (lat, lng)} through the Census batch geocoder."""
    out = {}
    items = list(addresses.items())
    for i in range(0, len(items), 5000):
        buf = io.StringIO()
        w = csv.writer(buf)
        for k, (street, city, state, z) in items[i:i + 5000]:
            w.writerow([k, street, city, state, z])
        boundary = "----employedmap"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"benchmark\"\r\n\r\nPublic_AR_Current\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"addressFile\"; filename=\"a.csv\"\r\n"
                f"Content-Type: text/csv\r\n\r\n{buf.getvalue()}\r\n--{boundary}--\r\n").encode()
        req = urllib.request.Request(CENSUS_BATCH, data=body, headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=600) as r:
            out.update(parse_census(r.read().decode("utf-8", "replace")))
    return out


def presence_from_map(base: str, country: str, top: int) -> dict:
    cities = [c for c in _get(f"{base}/api/map/pins")["cities"] if c["cc"] == country][:top]
    out = {}
    for c in cities:
        try:
            p = _get(f"{base}/api/map/place?k={urllib.parse.quote(c['k'])}")
        except Exception:
            continue
        agg = {}
        for pin in p.get("pins", []):
            agg[pin["co"]] = agg.get(pin["co"], 0) + pin["n"]
        for co, n in agg.items():
            out.setdefault(co, []).append([c["name"], c["lat"], c["lng"], n])
        time.sleep(1)
    return out


def run_sec(presence: dict, limit: int = 0, log=print) -> list:
    companies = [c for c, rows in presence.items() if any(r[3] >= MIN_ROLES for r in rows)]
    companies.sort(key=lambda c: -sum(r[3] for r in presence[c]))
    if limit:
        companies = companies[:limit]
    filers, addresses = {}, {}
    for i, company in enumerate(companies):
        try:
            ciks = candidates(company, lookup(company))
        except Exception as e:
            log(f"lookup {company}: {e}")
            continue
        filers[company] = ciks
        for cik in ciks:
            if cik in addresses:
                continue
            try:
                addr = business_address(submissions(cik))
            except Exception:
                addr = None
            if addr:
                addresses[cik] = addr
        if i % 200 == 0:
            log(f"{i}/{len(companies)} looked up, {len(addresses)} addresses")
    points = geocode(addresses) if addresses else {}
    rows = []
    for company, ciks in filers.items():
        row = decide(company, [(c, points.get(c)) for c in ciks], presence[company])
        if row:
            rows.append(row)
    rows = reviewed_out(rows)
    rows.sort(key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))
    log(f"{len(companies)} employers, {sum(1 for v in filers.values() if v)} with a same-named filer, "
        f"{len(addresses)} operating US addresses, {len(points)} geocoded, {len(rows)} kept")
    return rows


# --- UK: Companies House ---------------------------------------------------------------------------

CH_MASS = 10    # more active companies than this at one address: a formation agent, accountant or virtual office
CH_SIZED = {"FULL", "GROUP", "MEDIUM", "AUDITED ABRIDGED", "AUDIT EXEMPTION SUBSIDIARY"}

def ch_fields(row: dict) -> dict:
    g = lambda k: (row.get(k) or "").strip()
    return {"name": g("CompanyName"), "number": g("CompanyNumber"), "careof": g("RegAddress.CareOf"),
            "pobox": g("RegAddress.POBox"), "line1": g("RegAddress.AddressLine1"),
            "line2": g("RegAddress.AddressLine2"), "postcode": g("RegAddress.PostCode").upper(),
            "status": g("CompanyStatus"), "accounts": g("Accounts.AccountCategory").upper(),
            "sic": g("SICCode.SicText_1")}


def ch_ok(r: dict) -> bool:
    """An active trading company big enough to file full, group or medium accounts, whose registered
    office is its own premises as far as the register shows: no care-of, no PO box, no apartment, a
    postcode, not dormant. A micro or small company is left out even when it names premises: in the
    first run every one of those matched an employer's name by chance ("Adobe Group Limited", a 2023
    micro holding company; "Ramp Technologies Ltd"; "Clay International Ltd")."""
    if r["status"] != "Active" or r["careof"] or r["pobox"] or not r["postcode"]:
        return False
    if r["accounts"] not in CH_SIZED or r.get("sic", "").startswith("99999"):
        return False
    return not (_MAILBOX.search(r["line1"] + " " + r["line2"]) or _APARTMENT.search(r["line1"] + " " + r["line2"]))


def _address_key(r: dict) -> str:
    return norm(r["line1"]) + "|" + r["postcode"].replace(" ", "")


def ch_scan(zip_path: str, wanted: dict) -> dict:
    """wanted: {name key: [employer, ...]}. Two passes over the bulk file (streamed, never unzipped):
    collect the active companies whose name key an employer has, then count the active companies at
    each of their addresses. Returns {employer: [(company number, postcode)]} with mass addresses gone
    and, when any company has the employer's exact name, only those."""
    import zipfile
    found, addr_keys = {}, set()

    def rows():
        with zipfile.ZipFile(zip_path) as z:
            with z.open(z.namelist()[0]) as f:
                rd = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))
                rd.fieldnames = [x.strip() for x in rd.fieldnames]
                for row in rd:
                    yield ch_fields(row)
    for r in rows():
        if r["status"] != "Active":
            continue
        nk, sk = name_key(r["name"]), stem_key(r["name"])
        for key in {nk, sk}:
            for employer in wanted.get(key, ()):
                exact = nk == name_key(employer)
                # A brand whose stem is one word ("Block", "Ramp", "Temporal Technologies") meets only a
                # company of exactly its name: the stem is shared by too many unrelated companies
                # ("Block Solutions Holdings Limited", "Temporal Systems Limited").
                if (exact or len(stem_key(employer).split()) > 1) and ch_ok(r):
                    found.setdefault(employer, {})[r["number"]] = (r, exact)
                    addr_keys.add(_address_key(r))
    counts = {}
    for r in rows():
        if r["status"] == "Active":
            k = _address_key(r)
            if k in addr_keys:
                counts[k] = counts.get(k, 0) + 1
    out = {}
    for e, rs in found.items():
        kept = [(n, r["postcode"], exact) for n, (r, exact) in rs.items()
                if counts.get(_address_key(r), 0) <= CH_MASS]
        # A company with the employer's exact name beats ones that only share its stem, as in candidates().
        if any(x for _n, _p, x in kept):
            kept = [k for k in kept if k[2]]
        if kept:
            out[e] = [(n, pc) for n, pc, _x in kept]
    return out


def postcode_points(postcodes) -> dict:
    """{postcode: (lat, lng)} from postcodes.io (open data: ONS Postcode Directory, OGL)."""
    out, pcs = {}, sorted(set(postcodes))
    for i in range(0, len(pcs), 100):
        body = json.dumps({"postcodes": pcs[i:i + 100]}).encode()
        req = urllib.request.Request("https://api.postcodes.io/postcodes", data=body,
                                     headers={"Content-Type": "application/json", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            for res in json.load(r).get("result") or []:
                p = res.get("result")
                if p and p.get("latitude") is not None:
                    out[res["query"]] = (round(p["latitude"], 5), round(p["longitude"], 5))
        time.sleep(0.2)
    return out


def run_ch(presence: dict, zip_path: str, log=print) -> list:
    employers = [c for c, rows in presence.items() if any(r[3] >= MIN_ROLES for r in rows)]
    wanted = {}
    for e in employers:
        for key in {name_key(e), stem_key(e)}:
            if key and len(key.replace(" ", "")) >= 4:
                wanted.setdefault(key, []).append(e)
    found = ch_scan(zip_path, wanted)
    points = postcode_points(pc for cos in found.values() for _n, pc in cos)
    rows = []
    for e, cos in found.items():
        row = decide(e, [(n, points.get(pc)) for n, pc in cos], presence[e], ev="ch",
                     what="registered office", id_key="ch")
        if row:
            rows.append(row)
    rows = reviewed_out(rows)
    rows.sort(key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))
    log(f"{len(employers)} employers, {len(found)} with a same-named active company on its own premises, "
        f"{len(points)} postcodes placed, {len(rows)} kept")
    return rows


# --- Worldwide: GLEIF (LEI Golden Copy) -------------------------------------------------------------

GLEIF_KEEP = {"GENERAL", "BRANCH", ""}   # never FUND or SOLE_PROPRIETOR (a person)
_GLEIF_COLS = {
    "lei": "LEI", "name": "Entity.LegalName", "status": "Entity.EntityStatus", "category": "Entity.EntityCategory",
    "line1": "Entity.HeadquartersAddress.FirstAddressLine", "num": "Entity.HeadquartersAddress.AddressNumber",
    "add1": "Entity.HeadquartersAddress.AdditionalAddressLine.1",
    "add2": "Entity.HeadquartersAddress.AdditionalAddressLine.2",
    "add3": "Entity.HeadquartersAddress.AdditionalAddressLine.3",
    "city": "Entity.HeadquartersAddress.City", "region": "Entity.HeadquartersAddress.Region",
    "country": "Entity.HeadquartersAddress.Country", "postcode": "Entity.HeadquartersAddress.PostalCode",
}


_COUNTRY_WORDS = {"india", "indian", "uk", "usa", "us", "america", "americas", "britain", "england"}


def gleif_ok(r: dict) -> bool:
    return (r["status"] == "ACTIVE" and r["category"] in GLEIF_KEEP
            and not re.search(r"\b(trust|fund|gratuity|provident|superannuation|pension|welfare|employees)\b",
                              r["name"], re.I))


def gleif_text(r: dict) -> str:
    return ", ".join(x for x in (r["num"], r["line1"], r["add1"], r["add2"], r["add3"], r["city"], r["postcode"]) if x)


def gleif_scan(zip_path: str, wanted: dict, countries: set) -> dict:
    """{employer: [(LEI, entity dict, exact)]} for active, non-fund entities headquartered in one of
    `countries` whose name key an employer has (streamed from the Golden Copy zip)."""
    import zipfile
    found = {}
    with zipfile.ZipFile(zip_path) as z:
        with z.open(z.namelist()[0]) as f:
            rd = csv.reader(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))
            head = next(rd)
            ix = {k: head.index(v) for k, v in _GLEIF_COLS.items()}
            for row in rd:
                if row[ix["country"]] not in countries:
                    continue
                r = {k: row[i].strip() for k, i in ix.items()}
                nk, sk = name_key(r["name"]), stem_key(r["name"])
                for key in {nk, sk}:
                    for employer in wanted.get(key, ()):
                        ek = name_key(employer)
                        exact = nk == ek
                        # A brand whose stem is one word meets a longer name only when the extra words say which
                        # country's arm it is ("Marvell Technology India Private Limited"), never on
                        # a shared first word alone ("Axon Solutions Limited" is not Axon).
                        if (exact or len(stem_key(employer).split()) > 1 or _COUNTRY_WORDS & set(nk.split())) \
                                and gleif_ok(r):
                            found.setdefault(employer, {})[r["lei"]] = (r, exact)
    out = {}
    for e, rs in found.items():
        # The exact name wins over a stem within each country: an exact US parent must not hide the
        # employer's Indian subsidiary ("Marvell Technology India Private Limited").
        for iso in {r["country"] for r, _x in rs.values()}:
            kept = [(lei, r, x) for lei, (r, x) in rs.items() if r["country"] == iso]
            if any(x for *_r, x in kept):
                kept = [k for k in kept if k[2]]
            out.setdefault(e, []).extend(kept)
    return out


def place_by_locality(text: str, presence_rows):
    """(point, park name) when the address names a tech park, SEZ or industrial estate (the parks files
    map_pins reads) near one of the employer's cities, else None. A district ("Whitefield", "Andheri") is
    not enough: its centroid can be kilometres from the building, and this row is labelled an office."""
    import map_pins
    for _city, lat, lng, _n in sorted(presence_rows, key=lambda r: -r[3]):
        hit = map_pins.locality_for(text, (lat, lng), districts=False)
        if hit and map_pins.is_park(hit[0]):
            return (round(hit[1][0], 5), round(hit[1][1], 5)), hit[0].title()
    return None


def run_gleif(presence_by_iso: dict, zip_path: str, log=print) -> list:
    wanted = {}
    for iso, presence in presence_by_iso.items():
        for e, rows in presence.items():
            if any(r[3] >= MIN_ROLES for r in rows):
                for key in {name_key(e), stem_key(e)}:
                    if key and len(key.replace(" ", "")) >= 4:
                        wanted.setdefault(key, []).append(e)
    found = gleif_scan(zip_path, wanted, set(presence_by_iso))
    us_addr, uk_pc, placed = {}, {}, {}
    for e, ents in found.items():
        for lei, r, _x in ents:
            pres = presence_by_iso.get(r["country"], {}).get(e)
            if not pres:
                continue
            loc = place_by_locality(gleif_text(r), pres)
            if loc:
                placed[(e, lei)] = loc
            elif r["country"] == "US" and r["line1"] and r["postcode"]:
                st = (r["region"] or "").replace("US-", "")
                us_addr[lei] = (" ".join(x for x in (r["num"], r["line1"]) if x), r["city"], st, r["postcode"][:5])
            elif r["country"] == "GB" and r["postcode"]:
                uk_pc[lei] = r["postcode"].upper()
    us_pts = geocode(us_addr) if us_addr else {}
    uk_pts = postcode_points(uk_pc.values()) if uk_pc else {}
    rows = []
    for e, ents in found.items():
        for iso in {r["country"] for _l, r, _x in ents}:
            pres = presence_by_iso.get(iso, {}).get(e)
            if not pres:
                continue
            cands, area = [], {}
            for lei, r, _x in ents:
                if r["country"] != iso:
                    continue
                if (e, lei) in placed:
                    pt, area[lei] = placed[(e, lei)]
                else:
                    pt = us_pts.get(lei) or uk_pts.get(uk_pc.get(lei, ""))
                cands.append((lei, pt))
            row = decide(e, cands, pres, ev="gleif", what="head office", id_key="lei")
            if row:
                if row["lei"] in area:
                    row["label"] = f"{e}, {area[row['lei']]}"
                rows.append(row)
    rows = reviewed_out(rows)
    rows.sort(key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))
    log(f"{sum(len(v) for v in presence_by_iso.values())} employer-countries, {len(found)} with a same-named "
        f"active entity, {len(placed)} placed by park or district, {len(us_pts)} US addresses and "
        f"{len(uk_pts)} UK postcodes placed, {len(rows)} kept")
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", choices=["sec", "ch", "gleif"])
    ap.add_argument("--gleif-zip", help="GLEIF LEI2 Golden Copy CSV zip (for gleif)")
    ap.add_argument("--presence-by-iso", nargs="*", default=[],
                    help="for gleif: ISO=presence.json pairs, e.g. IN=presence_india.json US=presence_us.json")
    ap.add_argument("--ch-zip", help="Companies House BasicCompanyDataAsOneFile zip (for ch)")
    ap.add_argument("--presence", help="presence JSON ({companies: {name: [[city, lat, lng, roles]]}})")
    ap.add_argument("--from-map", help="build presence from this map API base URL instead")
    ap.add_argument("--country", default="us")
    ap.add_argument("--top", type=int, default=200, help="cities to read with --from-map")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="data/offices_sec.json.gz")
    a = ap.parse_args(argv)
    if a.source == "gleif":
        by_iso = {p.split("=", 1)[0]: json.load(open(p.split("=", 1)[1], encoding="utf-8"))["companies"]
                  for p in a.presence_by_iso}
        t0 = time.time()
        rows = run_gleif(by_iso, a.gleif_zip)
        b = write_gz(a.out, {"source": "GLEIF LEI Golden Copy (CC0); US Census geocoder; postcodes.io (OGL); "
                                       "park and district gazetteer (OSM, ODbL)",
                             "countries": sorted(by_iso), "at": time.strftime("%Y-%m-%d"), "offices": rows})
        print(f"{len(rows)} offices ({b // 1024} KB raw), {time.time() - t0:.0f}s")
        return 0
    if a.from_map:
        presence = presence_from_map(a.from_map, a.country, a.top)
    else:
        presence = json.load(open(a.presence, encoding="utf-8"))["companies"]
    t0 = time.time()
    if a.source == "sec":
        rows = run_sec(presence, a.limit)
        src = "SEC EDGAR filings (public domain); US Census geocoder"
    else:
        rows = run_ch(presence, a.ch_zip)
        src = "Companies House basic company data (OGL); postcodes.io / ONS Postcode Directory (OGL)"
    b = write_gz(a.out, {"source": src, "country": a.country, "at": time.strftime("%Y-%m-%d"), "offices": rows})
    print(f"{len(rows)} offices ({b // 1024} KB raw), {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
