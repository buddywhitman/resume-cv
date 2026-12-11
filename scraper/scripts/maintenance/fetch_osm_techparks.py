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


def query_for(country: str) -> str:
    cc = re.sub(r"[^A-Za-z]", "", country).upper()[:2]
    return ('[out:json][timeout:300][maxsize:1073741824];'
            f'area["ISO3166-1"="{cc}"][admin_level=2]->.a;('
            f'nwr(area.a)["landuse"~"^(commercial|industrial)$"]["name"~"{NAME_RE}",i];'
            f'nwr(area.a)["office"]["name"~"{NAME_RE}",i];'
            f'nwr(area.a)["place"]["name"~"{NAME_RE}",i];'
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


def fetch(country: str, url: str = OVERPASS) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": query_for(country)}).encode(),
                                 headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=330) as r:
        data = json.load(r)
    # Overpass answers 200 with an empty element list and a "remark" when the query timed out or ran out
    # of memory. That is a failure, not "no parks": never record it as a country with zero rows.
    remark = str(data.get("remark") or "")
    if remark and re.search(r"error|timed out|out of memory|runtime", remark, re.I):
        raise RuntimeError(f"overpass remark: {remark[:200]}")
    if not data.get("elements"):
        raise RuntimeError("overpass returned no elements")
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
    doc = {"source": "OpenStreetMap contributors (ODbL)", "countries": {}, "parks": []}
    if os.path.exists(a.out):
        doc = json.load(open(a.out))
    failed = []
    for c in countries:
        if c in doc["countries"] and not a.redo:
            print(f"{c}: already fetched, skipping")
            continue
        for attempt in range(len(MIRRORS) * 2):
            url = MIRRORS[attempt % len(MIRRORS)]
            try:
                rows = parse_elements(c, fetch(c, url))
                break
            except Exception as e:
                print(f"{c}: attempt {attempt + 1} ({url}) failed: {e}", file=sys.stderr)
                time.sleep(15 * (attempt + 1))
        else:
            failed.append(c)
            continue
        doc["parks"] = [p for p in doc["parks"] if p["country"] != c] + rows
        doc["countries"][c] = {"n": len(rows), "at": time.strftime("%Y-%m-%d")}
        json.dump(doc, open(a.out, "w"), ensure_ascii=False, indent=1)
        print(f"{c}: {len(rows)} parks")
        time.sleep(10)
    if failed:
        print(f"FAILED: {','.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
