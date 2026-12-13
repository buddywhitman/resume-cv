"""Employer offices from the coordinates applicant-tracking systems publish with each posting.

Some job board APIs give a posting's street address and its latitude and longitude (SmartRecruiters
does for many postings: "7501 Foothills Boulevard, Roseville" with 38.777, -121.311). That is the
employer's own statement of where the job sits, so it is the best office evidence there is. This script
reads every SmartRecruiters employer in targets.json and keeps each distinct geocoded street address as
an office of that employer (a point with no street address is the board's geocode of the city centre,
not a building, and is dropped):

  python scripts/maintenance/harvest_ats_offices.py --out data/offices_ats.json.gz [--limit 20]

Output rows: {company, label, lat, lng, city, kind: "ats", ev: "smartrecruiters", n: postings there},
the same shape map_pins.osm_offices() reads. Run on a hosted runner (.github/workflows/ats-offices.yml)
or the laptop, never on the edge node. Polite: one request at a time, a pause between them, at most
MAX_PAGES pages per employer.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from scripts.maintenance.extract_osm_campuses import drop_outlet_networks, write_gz  # noqa: E402
from scripts.maintenance.fetch_osm_techparks import COUNTRY_BBOX  # noqa: E402

UA = "GuaqJobsBot/1.0 (+https://jobs.guaqai.me/bot)"
PAUSE = 0.4
MAX_PAGES = 10            # 1,000 postings per employer is plenty to find its addresses


def _sr_id(target: dict) -> str:
    if target.get("smartrecruiters_id"):
        return target["smartrecruiters_id"]
    m = re.search(r"api\.smartrecruiters\.com/v1/companies/([^/?#]+)", target.get("scrape_url") or "") or \
        re.search(r"(?:careers|jobs)\.smartrecruiters\.com/([^/?#]+)", target.get("scrape_url") or "")
    return m.group(1) if m else ""


def is_sr(target: dict) -> bool:
    return target.get("scrape_method") == "smartrecruiters_api" or target.get("ats") == "smartrecruiters"


def point_of(loc: dict):
    """(lat, lng) from a SmartRecruiters location, or None when it has none, it is (0, 0), or it falls
    outside the country the posting names (a geocoder that put a Pune office in the sea)."""
    try:
        lat, lng = float(loc.get("latitude")), float(loc.get("longitude"))
    except (TypeError, ValueError):
        return None
    if abs(lat) < 0.01 and abs(lng) < 0.01 or not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    box = COUNTRY_BBOX.get((loc.get("country") or "").upper())
    if box and not (box[0] <= lat <= box[2] and box[1] <= lng <= box[3]):
        return None
    return lat, lng


def offices_from_postings(company: str, company_id: str, postings) -> list:
    """Distinct geocoded addresses of one employer's postings. Pure over the API's JSON. A posting
    filed under another SmartRecruiters company (the API serves some) is not this employer's."""
    seen = {}
    for p in postings:
        ident = ((p.get("company") or {}).get("identifier") or company_id).lower()
        if ident != company_id.lower():
            continue
        loc = p.get("location") or {}
        if loc.get("remote"):
            continue
        street = (loc.get("address") or "").strip()
        if len(street) < 5:
            continue        # a point with no street is the board's geocode of the city, not a building
        pt = point_of(loc)
        if not pt:
            continue
        key = (round(pt[0], 3), round(pt[1], 3))         # ~100 m: one building
        label = f"{company} {street}"
        row = seen.setdefault(key, {"company": company, "label": label, "lat": round(pt[0], 5),
                                    "lng": round(pt[1], 5), "city": (loc.get("city") or "").strip(),
                                    "kind": "ats", "ev": "smartrecruiters", "n": 0})
        row["n"] += 1
    return list(seen.values())


def _street_key(row: dict) -> str:
    street = row["label"][len(row["company"]):] if row["label"].startswith(row["company"]) else row["label"]
    return " ".join(re.findall(r"[a-z0-9]+", street.lower()))


def drop_coarse_geocodes(rows: list) -> list:
    """Drop rows whose point is the board's geocode of something bigger than a building, although a
    street was given: a "street" that is only the city's name ("Continental Taguig"), and every row at a
    point that carries two or more different streets (the 2026-12-13 run put "14, rue Pergolese", "73 rue
    Anatole France" and "82 rue Henri Farman" of three employers on Paris's centre, 48.8566, 2.3522).
    Several employers at one point with one street are a shared building or a mall and stay."""
    streets = {}
    for r in rows:
        streets.setdefault((round(r["lat"], 4), round(r["lng"], 4)), set()).add(_street_key(r))
    out = []
    for r in rows:
        city = " ".join(re.findall(r"[a-z0-9]+", (r.get("city") or "").lower()))
        if city and _street_key(r) == city:
            continue
        if len(streets[(round(r["lat"], 4), round(r["lng"], 4))]) > 1:
            continue
        out.append(r)
    return out


def fetch_sr(company_id: str):
    out = []
    for page in range(MAX_PAGES):
        url = f"https://api.smartrecruiters.com/v1/companies/{company_id}/postings?limit=100&offset={page * 100}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                d = json.loads(r.read().decode("utf-8"))
        except Exception as e:
            print(f"  {company_id}: {e}", file=sys.stderr)
            break
        batch = d.get("content") or []
        out += batch
        time.sleep(PAUSE)
        if len(batch) < 100 or len(out) >= (d.get("totalFound") or 0):
            break
    return out


def main(argv=None) -> int:
    root = os.path.dirname(os.path.dirname(HERE))
    ap = argparse.ArgumentParser()
    ap.add_argument("--targets", default=os.path.join(root, "targets.json"))
    ap.add_argument("--out", default=os.path.join(root, "data", "offices_ats.json.gz"))
    ap.add_argument("--limit", type=int, default=0, help="only the first N employers (a dry check)")
    a = ap.parse_args(argv)
    targets = [t for t in json.load(open(a.targets, encoding="utf-8")) if is_sr(t) and _sr_id(t)]
    if a.limit:
        targets = targets[:a.limit]
    rows, done = [], set()
    t0 = time.time()
    for i, t in enumerate(targets):
        cid = _sr_id(t)
        if cid.lower() in done:
            continue
        done.add(cid.lower())
        found = offices_from_postings(t["name"], cid, fetch_sr(cid))
        rows += found
        if found:
            print(f"[{i + 1}/{len(targets)}] {t['name']}: {len(found)} addresses", flush=True)
    rows = sorted(drop_outlet_networks(drop_coarse_geocodes(rows)), key=lambda o: (o["company"].lower(), o["lat"], o["lng"]))
    n = write_gz(a.out, {"source": "SmartRecruiters posting locations (employer-published)",
                         "at": time.strftime("%Y-%m-%d"), "offices": rows})
    print(f"{len(rows)} offices for {len({o['company'] for o in rows})} employers from {len(done)} boards "
          f"({n // 1024} KB raw), {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
