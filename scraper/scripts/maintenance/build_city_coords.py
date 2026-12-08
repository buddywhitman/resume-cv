"""Build data/city_coords.json: coordinates for the cities in data/world_cities.json, plus the
land mask the feed's map view draws as its background.

Run by hand when world_cities.json changes (needs `pip install geonamescache==2.0.0`, which the
app itself does not). Same source as world_cities.json - GeoNames cities15000 via
geonamescache, CC BY 4.0 - so a city is placed only when the location classifier already
resolves it to one country.

    places: "<location_scope>|<folded name>" -> [lat, lng], two decimals (about 1 km), for a
            name that means one city in that country (one GeoNames city, or one at least ten
            times the size of the next); US cities also as "us|<name>|<state code>", so a
            location that names its state is placed in that state or not at all
    land:   base64 bitmap, LAND_W x LAND_H cells of LAND_DEG degrees, row 0 at 90N, column 0
            at 180W; a cell is set when a GeoNames city lies in it or a neighbouring cell.
            No coastline data and no third-party map tiles: the dots are where people live.
"""
import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.normpath(os.path.join(HERE, "..", "..", "data"))
LAND_DEG = 2
LAND_W, LAND_H = 360 // LAND_DEG, 180 // LAND_DEG
# world_cities.json stores location_scope values; GeoNames uses ISO country codes.
SCOPE_TO_ISO = {"india": "in", "uk": "gb"}


def main() -> int:
    try:
        import geonamescache
    except ImportError:
        print("pip install geonamescache==2.0.0 first", file=sys.stderr)
        return 1
    with open(os.path.join(DATA, "world_cities.json"), encoding="utf-8") as f:
        world = json.load(f)["cities"]
    cities = list(geonamescache.GeonamesCache().get_cities().values())
    sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..")))
    import sector_adapters

    def fold(t):
        return sector_adapters._fold(t or "").lower().strip()

    # Every name a GeoNames city answers to (its name, ASCII name and alternate names), per
    # country: folded name -> [(lat, lng, population, admin1)].
    by_name = {}
    for c in cities:
        iso = c["countrycode"].lower()
        pt = (round(c["latitude"], 2), round(c["longitude"], 2), c["population"], c.get("admin1code") or "")
        names = {fold(c["name"]), fold(c.get("asciiname"))} | {fold(a) for a in (c.get("alternatenames") or [])}
        for n in names:
            if n:
                by_name.setdefault((n, iso), []).append(pt)

    # The names the classifier resolves, with the country it resolves them to.
    wanted = {n: v[0] for n, v in world.items()}
    wanted.update(sector_adapters.UNAMBIGUOUS_CITIES)
    places = {}
    for name, scope in wanted.items():
        iso = SCOPE_TO_ISO.get(scope, scope)
        cands = sorted(set(by_name.get((fold(name), iso), [])), key=lambda p: -p[2])
        if not cands:
            continue
        if iso == "us":
            # Per state: "Pasadena, MD" must never land on Pasadena, Texas.
            for st in {p[3] for p in cands}:
                top = [p for p in cands if p[3] == st]
                places[f"us|{name}|{st.lower()}"] = [top[0][0], top[0][1]]
        # Without a state (or outside the US), only a name that clearly means one place:
        # a single city, or one at least ten times the size of the next.
        if len(cands) == 1 or cands[0][2] >= 10 * cands[1][2]:
            places[f"{scope}|{name}"] = [cands[0][0], cands[0][1]]

    cells = set()
    for c in cities:
        x = int((c["longitude"] + 180) // LAND_DEG) % LAND_W
        y = min(LAND_H - 1, max(0, int((90 - c["latitude"]) // LAND_DEG)))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if 0 <= y + dy < LAND_H:
                    cells.add(((x + dx) % LAND_W, y + dy))
    bits = bytearray((LAND_W * LAND_H + 7) // 8)
    for x, y in cells:
        i = y * LAND_W + x
        bits[i >> 3] |= 1 << (i & 7)

    out = {"source": "GeoNames cities15000 via geonamescache (CC BY 4.0, geonames.org)",
           "note": "places: '<location_scope>|<folded name>[|<us state>]' -> [lat, lng]. land: base64 bitmap, "
                   f"{LAND_W}x{LAND_H} cells of {LAND_DEG} degrees from 90N/180W, row-major, "
                   "LSB first. Built by scripts/maintenance/build_city_coords.py.",
           "land_w": LAND_W, "land_h": LAND_H, "land_deg": LAND_DEG,
           "land": base64.b64encode(bytes(bits)).decode("ascii"),
           "places": dict(sorted(places.items()))}
    path = os.path.join(DATA, "city_coords.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(places):,} places, {len(cells):,} land cells -> {path} "
          f"({os.path.getsize(path) / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
