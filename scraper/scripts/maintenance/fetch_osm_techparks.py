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
COUNTRY_BBOX = {"IN": (6.5, 68.0, 35.7, 97.5), "GB": (49.8, -8.7, 60.9, 1.8),
                "SG": (1.15, 103.6, 1.5, 104.1), "AE": (22.5, 51.5, 26.2, 56.5)}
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
