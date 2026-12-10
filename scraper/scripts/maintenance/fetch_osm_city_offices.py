"""Every office, campus and plant of the employers on the job map, city by city, from OpenStreetMap.

Writes scraper/data/offices_osm.json, which map_pins.py loads next to the company_offices table, so
pins land on real buildings instead of the city centre. No database is needed: the employers per
city come from the public map API (/api/map/pins and /api/map/place) of a running deployment.

  python scripts/maintenance/fetch_osm_city_offices.py --cities 150 --out data/offices_osm.json
  python scripts/maintenance/fetch_osm_city_offices.py --base https://jobs.guaqai.me --only "Bangalore,Pune"

One Overpass request per city (polite: a few seconds apart) for every named office and industrial
site around the city's point; employers are matched locally. An element is kept only when its name, operator or brand starts with the employer's
name (or its name without legal suffixes such as "Pvt Ltd" or "Technologies") followed by a word
break, and it is an office, an office/industrial building, a works or an industrial site. Resumable:
cities already in --out are skipped. Run it off the edge node (laptop, hosted runner or a cloud
session). Data (c) OpenStreetMap contributors, ODbL.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

# Public Overpass mirrors, tried in turn: any one of them can be down or answer with an HTML error page.
MIRRORS = [m for m in os.environ.get("OVERPASS_URL", "").split(",") if m] or [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
UA = "employed-office-import/1.1 (contact via jobs.guaqai.me/support)"
_SUFFIX = re.compile(
    r"[\s,]+(inc|incorporated|llc|l\.l\.c|ltd|limited|pvt|private|plc|gmbh|ag|sa|s\.a|bv|b\.v|nv|"
    r"co|corp|corporation|company|group|holdings|india|technologies|technology|tech|labs|"
    r"solutions|services|software|systems|global|international)\.?$", re.I)
_RX_SPECIAL = re.compile(r'([\\.^$|?*+()\[\]{}"])')
MIN_STEM = 3


def stem(company: str) -> str:
    """'Infosys Limited' -> 'Infosys'; 'Bosch Global Software Technologies Pvt Ltd' -> 'Bosch'."""
    s = re.sub(r"\(.*?\)", "", company or "").strip()
    prev = None
    while prev != s:
        prev, s = s, _SUFFIX.sub("", s).strip(" ,.-")
    return s


def names_for(company: str) -> list:
    out = []
    for n in (company.strip(), stem(company)):
        if len(n) >= MIN_STEM and n.lower() not in [x.lower() for x in out]:
            out.append(n)
    return out


def _alt(names) -> str:
    return "|".join(_RX_SPECIAL.sub(r"\\\1", n) for n in names)


def query(lat, lng, radius_km) -> str:
    """Every named office, office/industrial building, works and industrial site around a city.
    One request per city; employers are matched locally (owner()), which is far lighter on
    Overpass than a regex per employer and matches every employer in the city, not a sample."""
    dlat = radius_km / 111.0
    dlng = radius_km / (111.0 * max(0.2, __import__("math").cos(__import__("math").radians(lat))))
    bb = f"{lat - dlat:.4f},{lng - dlng:.4f},{lat + dlat:.4f},{lng + dlng:.4f}"
    sel = ['nwr["office"]["name"]', 'nwr["office"]["operator"]', 'nwr["building"~"^(office|industrial|commercial)$"]["name"]',
           'nwr["man_made"="works"]["name"]', 'nwr["landuse"="industrial"]["name"]', 'nwr["industrial"]["name"]']
    return f"[out:json][timeout:240][maxsize:536870912][bbox:{bb}];(" + "".join(x + ";" for x in sel) + ");out center tags;"


def owner(tags: dict, companies) -> str:
    """Which employer an element belongs to: the longest name that its name/operator/brand starts with."""
    best, best_len = "", 0
    # name:en / brand:en carry the Latin-script name where the local one is in another script
    # (Tokyo, Shanghai, Seoul, ...), which is how our employer names are spelled.
    for key in ("name", "operator", "brand", "name:en", "operator:en", "brand:en", "official_name:en"):
        v = (tags.get(key) or "").strip().lower()
        if not v:
            continue
        for c in companies:
            for n in names_for(c):
                nl = n.lower()
                if v.startswith(nl) and (len(v) == len(nl) or not v[len(nl)].isalnum()) and len(nl) > best_len:
                    best, best_len = c, len(nl)
    return best


_NOT_WORKPLACE_OFFICE = {"courier", "estate_agent", "travel_agent", "employment_agency", "insurance", "telecommunication"}
_NOT_WORKPLACE_NAME = re.compile(r"\b(courier|store|showroom|plaza|service cent(er|re)|experience cent(er|re)|outlet|atm|"
                                 r"dealer|franchise|kiosk|pick ?up|drop ?off)\b", re.I)


def is_workplace(tags: dict) -> bool:
    """Retail counters, couriers and showrooms carry a brand's name but are not where its job
    postings work; leave them off."""
    if any(tags.get(k) for k in ("shop", "amenity", "tourism", "leisure", "craft")):
        return False
    if tags.get("office") in _NOT_WORKPLACE_OFFICE:
        return False
    return not _NOT_WORKPLACE_NAME.search(" ".join(tags.get(k) or "" for k in ("name", "name:en")))


def parse(data: dict, companies, city: str) -> list:
    out, seen = [], set()
    for el in (data or {}).get("elements", []):
        tags = el.get("tags") or {}
        lat = el.get("lat", (el.get("center") or {}).get("lat"))
        lng = el.get("lon", (el.get("center") or {}).get("lon"))
        co = owner(tags, companies) if is_workplace(tags) else ""
        if lat is None or lng is None or not co:
            continue
        name = (tags.get("name:en") or tags.get("name") or tags.get("operator") or co).strip()
        street = " ".join(x for x in (tags.get("addr:housenumber"), tags.get("addr:street")) if x)
        area = tags.get("addr:suburb") or tags.get("addr:district") or tags.get("addr:place") or ""
        place = area or street
        label = ", ".join(x for x in (name, place) if x and x.lower() not in name.lower()) or name
        key = (co.lower(), round(float(lat), 3), round(float(lng), 3))
        if key in seen:
            continue
        seen.add(key)
        kind = "plant" if (tags.get("man_made") == "works" or tags.get("landuse") == "industrial"
                           or tags.get("building") == "industrial") else "office"
        out.append({"company": co, "label": label[:90], "lat": round(float(lat), 6), "lng": round(float(lng), 6),
                    "city": city, "kind": kind, "osm": f"{el.get('type', '')[:1]}{el.get('id', '')}"})
    return out


def get_json(url: str, data: bytes = None, timeout: int = 150):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default="https://jobs.guaqai.me")
    ap.add_argument("--cities", type=int, default=150, help="the N cities with the most live roles")
    ap.add_argument("--only", default="", help="comma-separated city names instead of --cities")
    ap.add_argument("--redo", action="store_true", help="fetch the --only cities again even if the store has them")
    ap.add_argument("--min-roles", type=int, default=2, help="skip employers with fewer roles in the city")
    ap.add_argument("--per-city", type=int, default=300, help="employers per city, biggest first")
    ap.add_argument("--radius-km", type=float, default=30)
    ap.add_argument("--delay", type=float, default=4.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    store = {"source": "OpenStreetMap contributors (ODbL)", "cities": {}, "offices": []}
    if os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as f:
            store = json.load(f)
    cities = get_json(a.base.rstrip("/") + "/api/map/pins")["cities"]
    if a.only:
        want = {x.strip().lower() for x in a.only.split(",") if x.strip()}
        cities = [c for c in cities if c["name"].lower() in want]
    else:
        cities = cities[:a.cities]
    for c in cities:
        if c["k"] in store["cities"] and not (a.redo and a.only):
            continue
        try:
            place = get_json(a.base.rstrip("/") + "/api/map/place?k=" + urllib.parse.quote(c["k"]))
        except Exception as e:
            print(f"{c['name']}: place failed: {e}", file=sys.stderr)
            continue
        cos = [p["co"] for p in place.get("pins", []) if p.get("n", 0) >= a.min_roles and p.get("co")]
        cos = list(dict.fromkeys(cos))[:a.per_city]
        found, failed = [], True
        print(f"{c['name']}: asking Overpass for {len(cos)} employers ...", file=sys.stderr, flush=True)
        body = urllib.parse.urlencode({"data": query(c["lat"], c["lng"], a.radius_km)}).encode()
        for attempt, mirror in enumerate(MIRRORS * 2):
            try:
                data = get_json(mirror, body, timeout=200)
                found, failed = parse(data, cos, c["name"]), False
                break
            except Exception as e:
                print(f"{c['name']}: {mirror.split('/')[2]}: {str(e)[:120]}", file=sys.stderr, flush=True)
                time.sleep(a.delay * (1 + attempt))
        time.sleep(a.delay)
        if failed:
            continue                        # retried on the next run
        store["offices"] = [o for o in store["offices"] if o.get("ck") != c["k"]] + [dict(o, ck=c["k"]) for o in found]
        store["cities"][c["k"]] = {"name": c["name"], "employers": len(cos), "offices": len(found),
                                   "at": time.strftime("%Y-%m-%d")}
        with open(a.out + ".tmp", "w", encoding="utf-8") as f:
            json.dump(store, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(a.out + ".tmp", a.out)
        print(f"{c['name']}: {len(cos)} employers -> {len(found)} offices "
              f"({len({o['company'] for o in found})} employers placed)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
