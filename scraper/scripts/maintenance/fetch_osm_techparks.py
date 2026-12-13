"""Collect tech parks, IT parks and SEZs from OpenStreetMap into data/techparks_osm.json.

Run it where outbound HTTPS to Overpass is allowed (a hosted runner via .github/workflows/techparks-fetch.yml,
or the laptop), never on the edge node: it is polite but slow and the edge node does not do bulk work.

  python scripts/maintenance/fetch_osm_techparks.py --countries IN,US,GB --out data/techparks_osm.json
  python scripts/maintenance/fetch_osm_techparks.py --dry-run          # print the query only

A park is any OSM object whose name says so (tech park, IT park, software park, technopark, infopark,
cyber city/park/tower, SEZ, special economic zone, business park) and that is tagged landuse=commercial|industrial,
office=*, or place=*. Each keeps its name, centre point and, when OSM has them, the city and operator.
Rows carry source=osm (ODbL: attribute OpenStreetMap contributors). Resumable: a country already present in
--out is skipped unless --redo.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

OVERPASS = os.environ.get("OVERPASS_URL", "https://overpass-api.de/api/interpreter")
MIRRORS = [OVERPASS, "https://overpass.kumi.systems/api/interpreter",
           "https://overpass.private.coffee/api/interpreter"]
UA = "employed-techpark-import/1.0 (contact via jobs.guaqai.me/support)"
NAME_RE = (r"(tech|technology|software|it|info|science|research|business|knowledge) ?parks?|technopark|infopark"
           r"|cyber ?(city|park|tower|towers|hub)|special economic zone|\bSEZ\b|tidel|\bstpi\b")


# A whole-country name-regex scan over every landuse, office and place object times out on the public
# Overpass servers (all three mirrors, 2026-12-11), so a country is fetched in bounding-box tiles instead.
# The country area filter stays, so a tile that overlaps a neighbour never returns the neighbour's parks.
# (south, west, north, east); a country absent here is fetched whole.
# (south, west, north, east). Generous: callers also check the country (Overture's address, OSM's area).
# The US box is the contiguous states only.
COUNTRY_BBOX = {"IN": (6.5, 68.0, 35.7, 97.5), "GB": (49.8, -8.7, 60.9, 1.8),
                "SG": (1.15, 103.6, 1.5, 104.1), "AE": (22.5, 51.5, 26.2, 56.5),
                "US": (24.4, -125.0, 49.5, -66.9), "CA": (41.6, -141.0, 70.0, -52.6), "DE": (47.2, 5.8, 55.1, 15.1),
                "FR": (41.3, -5.2, 51.1, 9.6), "NL": (50.7, 3.3, 53.6, 7.3), "IE": (51.4, -10.7, 55.5, -5.9),
                "ES": (35.9, -9.4, 43.8, 4.4), "IT": (36.6, 6.6, 47.1, 18.6), "PL": (49.0, 14.1, 54.9, 24.2),
                "SE": (55.3, 10.9, 69.1, 24.2), "CH": (45.8, 5.9, 47.9, 10.5), "AU": (-43.7, 113.1, -10.6, 153.7),
                "NZ": (-47.3, 166.4, -34.4, 178.6), "JP": (24.2, 122.9, 45.6, 145.9), "KR": (33.1, 124.6, 38.7, 131.0),
                "HK": (22.15, 113.8, 22.6, 114.45), "PH": (4.6, 116.9, 21.2, 126.6), "VN": (8.4, 102.1, 23.4, 109.5),
                "ID": (-11.0, 95.0, 6.1, 141.0), "MY": (0.85, 99.6, 7.4, 119.3), "TH": (5.6, 97.3, 20.5, 105.6),
                "BR": (-33.8, -74.0, 5.3, -34.8), "MX": (14.5, -118.4, 32.7, -86.7), "ZA": (-34.9, 16.4, -22.1, 32.9),
                "NG": (4.2, 2.7, 13.9, 14.7), "KE": (-4.7, 33.9, 5.0, 41.9), "EG": (22.0, 24.7, 31.7, 36.9),
                "IL": (29.5, 34.2, 33.4, 35.9), "SA": (16.3, 34.5, 32.2, 55.7), "QA": (24.4, 50.7, 26.2, 51.7),
                "PK": (23.6, 60.8, 37.1, 77.8), "BD": (20.6, 88.0, 26.7, 92.7), "LK": (5.9, 79.5, 9.9, 81.9)}
TILE_DEG = 3.0


def tiles_for(country: str, step: float = TILE_DEG) -> list:
    """[(south, west, north, east), ...] covering the country's box, or [None] to fetch it whole. Pure."""
    box = COUNTRY_BBOX.get(country.upper())
    if not box:
        return [None]
    s, w, n, e = box
    out, la = [], s
    while la < n:
        lo = w
        while lo < e:
            out.append((round(la, 3), round(lo, 3), round(min(la + step, n), 3), round(min(lo + step, e), 3)))
            lo += step
        la += step
    return out


def query_for(country: str, bbox=None) -> str:
    cc = re.sub(r"[^A-Za-z]", "", country).upper()[:2]
    box = "(%s,%s,%s,%s)" % tuple(bbox) if bbox else ""
    return ('[out:json][timeout:120][maxsize:536870912];'
            f'area["ISO3166-1"="{cc}"][admin_level=2]->.a;('
            f'nwr(area.a){box}["landuse"~"^(commercial|industrial)$"]["name"~"{NAME_RE}",i];'
            f'nwr(area.a){box}["office"]["name"~"{NAME_RE}",i];'
            f'nwr(area.a){box}["place"]["name"~"{NAME_RE}",i];'
            ');out center 3000;')


def parse_elements(country: str, data: dict) -> list:
    """Overpass JSON -> one row per distinct park name within ~1 km. Pure."""
    out, seen = [], []
    for el in (data or {}).get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name:en") or tags.get("name") or "").strip()
        lat = el.get("lat", (el.get("center") or {}).get("lat"))
        lng = el.get("lon", (el.get("center") or {}).get("lon"))
        if not name or lat is None or lng is None:
            continue
        if any(n == name.lower() and abs(la - lat) < 0.01 and abs(lo - lng) < 0.01 for n, la, lo in seen):
            continue
        seen.append((name.lower(), lat, lng))
        out.append({"name": name, "lat": round(lat, 5), "lng": round(lng, 5), "country": country.upper(),
                    "city": (tags.get("addr:city") or "").strip(), "operator": (tags.get("operator") or "").strip(),
                    "kind": "sez" if re.search(r"\bSEZ\b|special economic", name, re.I) else "park",
                    "osm": f'{el.get("type", "")}/{el.get("id", "")}', "source": "osm"})
    return out


def fetch(country: str, url: str = OVERPASS, bbox=None) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": query_for(country, bbox)}).encode(),
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=150) as r:
        data = json.load(r)
    # Overpass answers 200 with an empty element list and a "remark" when the query timed out or ran out
    # of memory. That is a failure, not "no parks": never record it as a country with zero rows.
    remark = str(data.get("remark") or "")
    if remark and re.search(r"error|timed out|out of memory|runtime", remark, re.I):
        raise RuntimeError(f"overpass remark: {remark[:200]}")
    if not data.get("elements") and bbox is None:
        raise RuntimeError("overpass returned no elements")   # a whole country with no park is a failure; an empty tile is just sea
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--countries", default="IN")
    ap.add_argument("--out", default="data/techparks_osm.json")
    ap.add_argument("--redo", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    countries = [c.strip().upper() for c in a.countries.split(",") if c.strip()]
    if a.dry_run:
        for c in countries:
            print(query_for(c))
        return 0
    doc = {"source": "OpenStreetMap contributors (ODbL)", "countries": {}, "parks": [], "tiles": {}}
    if os.path.exists(a.out):
        doc = json.load(open(a.out))
    doc.setdefault("tiles", {})
    failed = []
    for c in countries:
        if c in doc["countries"] and not a.redo:
            print(f"{c}: already fetched, skipping")
            continue
        if a.redo:
            doc["tiles"][c] = []
        done = doc["tiles"].setdefault(c, [])
        todo = tiles_for(c)
        bad = 0
        for tile in todo:
            tkey = ",".join(map(str, tile)) if tile else "all"
            if tkey in done:
                continue
            for attempt in range(len(MIRRORS) * 2):
                url = MIRRORS[attempt % len(MIRRORS)]
                try:
                    rows = parse_elements(c, fetch(c, url, tile))
                    break
                except Exception as e:
                    print(f"{c} {tkey}: attempt {attempt + 1} ({url}) failed: {e}", file=sys.stderr)
                    time.sleep(8 * (attempt % len(MIRRORS) + 1))
            else:
                bad += 1
                continue
            have = {(p["name"].lower(), round(p["lat"], 2), round(p["lng"], 2)) for p in doc["parks"] if p["country"] == c}
            doc["parks"] += [r for r in rows if (r["name"].lower(), round(r["lat"], 2), round(r["lng"], 2)) not in have]
            done.append(tkey)
            json.dump(doc, open(a.out, "w"), ensure_ascii=False, indent=1)   # resumable tile by tile
            print(f"{c} {tkey}: {len(rows)} parks")
            time.sleep(5)
        if bad:
            failed.append(c)
            continue
        doc["countries"][c] = {"n": sum(1 for p in doc["parks"] if p["country"] == c), "at": time.strftime("%Y-%m-%d")}
        json.dump(doc, open(a.out, "w"), ensure_ascii=False, indent=1)
        print(f"{c}: {doc['countries'][c]['n']} parks")
    if failed:
        print(f"FAILED: {','.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
