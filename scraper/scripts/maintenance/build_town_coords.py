"""Build data/town_coords.txt.gz: the towns too small for data/city_coords.json (GeoNames cities1000, CC BY 4.0).

Run by hand, in an empty directory holding three files from
https://download.geonames.org/export/dump/ : cities1000.txt (from cities1000.zip), admin1CodesASCII.txt, admin2Codes.txt.

    python scripts/maintenance/build_town_coords.py <directory>

One line per town, "<group>|<name>|<lat>|<lng>", grouped: "us:fl" for a US state, else the country's location_scope.
geo.town() reads it. The city list resolves a name with no country beside it, so it holds only names that mean one
country; a town is looked up only once the posting's country is known, and in the US its state too. A name is kept when
it means one place there (one town, several within 15 km, or one ten times the size of the next) and is not also the
name of a region ("Bretagne") or of a district it is not in ("Poitou, Vienne" is not the town of Vienne).
"""
import gzip
import math
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
SCOPE_OF = {"in": "india", "gb": "uk"}
# Parts of a city, historical and abandoned places.
SKIP = {"PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH", "PPLR"}


def _km(a, b):
    return math.hypot((a[0] - b[0]) * 111.2, (a[1] - b[1]) * 111.2 * math.cos(math.radians(a[0])))


def main(src: str) -> int:
    import geo
    import sector_adapters
    regions = set()
    with open(os.path.join(src, "admin1CodesASCII.txt"), encoding="utf-8") as f:
        for line in f:
            code, name, ascii_name, _ = line.rstrip("\n").split("\t")
            iso = code.split(".")[0].lower()
            regions |= {(iso, geo.town_key(name)), (iso, geo.town_key(ascii_name))}
    districts = defaultdict(set)             # (country, name) -> the districts called that
    with open(os.path.join(src, "admin2Codes.txt"), encoding="utf-8") as f:
        for line in f:
            code, name, ascii_name, _ = line.rstrip("\n").split("\t")
            for n in (name, ascii_name):
                districts[(code.split(".")[0].lower(), geo.town_key(n))].add(code)
    at = defaultdict(set)
    with open(os.path.join(src, "cities1000.txt"), encoding="utf-8") as f:
        for line in f:
            c = line.split("\t")
            iso, state, pop = c[8].lower(), c[10].lower(), int(c[14] or 0)
            if c[7] in SKIP:
                continue
            group = f"us:{state}" if iso == "us" else SCOPE_OF.get(iso, iso)
            for name in {geo.town_key(c[1]), geo.town_key(c[2])}:
                if (len(name) >= 3 and (iso == "us" or (iso, name) not in regions) and name not in sector_adapters.COUNTRY_ALIASES
                        and not set(name.split()) <= geo._ANYWHERE_WORDS):
                    there = districts.get((iso, name)) if iso != "us" else None
                    elsewhere = bool(there) and f"{c[8]}.{c[10]}.{c[11]}" not in there
                    at[(group, name)].add((pop, round(float(c[4]), 2), round(float(c[5]), 2), elsewhere))
    lines = []
    for (group, name), found in at.items():
        found = sorted(found, reverse=True)
        top = found[0]
        if not top[3] and all(top[0] >= 10 * max(p[0], 1) or _km(top[1:3], p[1:3]) <= 15 for p in found[1:]):
            lines.append(f"{group}|{name}|{top[1]:g}|{top[2]:g}")
    out = os.path.join(ROOT, "data", "town_coords.txt.gz")
    with open(out, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, compresslevel=9) as f:
        f.write(("\n".join(sorted(lines)) + "\n").encode("utf-8"))
    print(f"{len(lines)} towns, {os.path.getsize(out) // 1024} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
