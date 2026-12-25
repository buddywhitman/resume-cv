"""Build data/states.json: which state a city name in India or the United States belongs to.

Run by hand (needs `pip install geonamescache==2.0.0`, which the app itself does not). Source:
GeoNames cities15000 and its admin-1 codes via geonamescache, CC BY 4.0 (geonames.org), the same
source as data/city_coords.json. State names, codes and aliases are the reviewed table below.

    cities: {"india": {"<folded name>": "ka"}, "us": {"<folded name>": "tx"}}

A name that means cities in several states is given to the largest only when it has at least ten
times the people of the largest one in any other state; otherwise the value lists the candidates
("me,or") and the name on its own stays unplaced. state_regions.py reads this file.
"""
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "..", "data", "states.json"))
# GeoNames admin-1 code -> ISO 3166-2:IN code (lower case).
IN_ADMIN1 = {"01": "an", "02": "ap", "03": "as", "05": "ch", "07": "dl", "09": "gj", "10": "hr", "11": "hp", "12": "jk",
             "13": "kl", "14": "ld", "16": "mh", "17": "mn", "18": "ml", "19": "ka", "20": "nl", "21": "od", "22": "py",
             "23": "pb", "24": "rj", "25": "tn", "26": "tr", "28": "wb", "29": "sk", "30": "ar", "31": "mz", "33": "ga",
             "34": "br", "35": "mp", "36": "up", "37": "cg", "38": "jh", "39": "uk", "40": "ts", "41": "la", "52": "dh"}
STATES = {
    "india": {
        "an": ("Andaman and Nicobar Islands", ["andaman & nicobar islands", "andaman and nicobar"]),
        "ap": ("Andhra Pradesh", []), "ar": ("Arunachal Pradesh", []), "as": ("Assam", []), "br": ("Bihar", []),
        "ch": ("Chandigarh", []), "cg": ("Chhattisgarh", ["chattisgarh"]),
        "dh": ("Dadra and Nagar Haveli and Daman and Diu", ["dadra and nagar haveli", "daman and diu", "dadra & nagar haveli"]),
        "dl": ("Delhi", ["nct of delhi", "national capital territory of delhi", "new delhi"]), "ga": ("Goa", []),
        "gj": ("Gujarat", []), "hr": ("Haryana", []), "hp": ("Himachal Pradesh", []),
        "jk": ("Jammu and Kashmir", ["jammu & kashmir"]), "jh": ("Jharkhand", []), "ka": ("Karnataka", []),
        "kl": ("Kerala", []), "la": ("Ladakh", []), "ld": ("Lakshadweep", []), "mp": ("Madhya Pradesh", []),
        "mh": ("Maharashtra", ["maharastra"]), "mn": ("Manipur", []), "ml": ("Meghalaya", []), "mz": ("Mizoram", []),
        "nl": ("Nagaland", []), "od": ("Odisha", ["orissa"]), "py": ("Puducherry", ["pondicherry"]), "pb": ("Punjab", []),
        "rj": ("Rajasthan", []), "sk": ("Sikkim", []), "tn": ("Tamil Nadu", ["tamilnadu"]),
        "ts": ("Telangana", ["telengana"]), "tr": ("Tripura", []), "up": ("Uttar Pradesh", []),
        "uk": ("Uttarakhand", ["uttaranchal"]), "wb": ("West Bengal", []),
    },
    "us": {k: (v, []) for k, v in {
        "al": "Alabama", "ak": "Alaska", "az": "Arizona", "ar": "Arkansas", "ca": "California", "co": "Colorado",
        "ct": "Connecticut", "de": "Delaware", "dc": "District of Columbia", "fl": "Florida", "ga": "Georgia",
        "hi": "Hawaii", "id": "Idaho", "il": "Illinois", "in": "Indiana", "ia": "Iowa", "ks": "Kansas", "ky": "Kentucky",
        "la": "Louisiana", "me": "Maine", "md": "Maryland", "ma": "Massachusetts", "mi": "Michigan", "mn": "Minnesota",
        "ms": "Mississippi", "mo": "Missouri", "mt": "Montana", "ne": "Nebraska", "nv": "Nevada", "nh": "New Hampshire",
        "nj": "New Jersey", "nm": "New Mexico", "ny": "New York", "nc": "North Carolina", "nd": "North Dakota",
        "oh": "Ohio", "ok": "Oklahoma", "or": "Oregon", "pa": "Pennsylvania", "ri": "Rhode Island",
        "sc": "South Carolina", "sd": "South Dakota", "tn": "Tennessee", "tx": "Texas", "ut": "Utah", "vt": "Vermont",
        "va": "Virginia", "wa": "Washington", "wv": "West Virginia", "wi": "Wisconsin", "wy": "Wyoming"}.items()},
}
# Older or common codes people still write.
CODES = {"india": {"or": "od", "ct": "cg", "tg": "ts", "ut": "uk"}, "us": {}}
RATIO = 10
# Places our taxonomy names that GeoNames cities15000 does not, or not as one city. Reviewed by hand.
EXTRA = {"india": {"manesar": "hr", "mihan": "mh", "sri city": "ap"}, "us": {"bay area": "ca", "silicon valley": "ca"}}


def fold(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", s.replace("’", "'")).strip()


def main() -> int:
    try:
        import geonamescache
    except ImportError:
        print("pip install geonamescache==2.0.0 first", file=sys.stderr)
        return 1
    pops: dict = {"india": {}, "us": {}}
    for c in geonamescache.GeonamesCache().get_cities().values():
        scope = {"IN": "india", "US": "us"}.get(c["countrycode"])
        if not scope:
            continue
        adm = c.get("admin1code") or ""
        st = IN_ADMIN1.get(adm) if scope == "india" else adm.lower()
        if st not in STATES[scope]:
            print("no state for", c["name"], adm, file=sys.stderr)
            continue
        names = {fold(c["name"])}
        if scope == "india":                       # Bangalore, Mysore, Trivandrum: old spellings are in daily use
            names |= {fold(a) for a in c.get("alternatenames") or []}
        names |= {n.replace("saint ", "st. ") for n in names if n.startswith("saint ")}
        for n in names:
            if len(n) < 4 or not re.fullmatch(r"[a-z][a-z .'\-]+", n):      # Latin spellings; no airport codes
                continue
            by = pops[scope].setdefault(n, {})
            by[st] = max(by.get(st, 0), c["population"])
    cities: dict = {}
    for scope, names in pops.items():
        out = cities[scope] = {}
        for n, by in sorted(names.items()):
            r = sorted(by.items(), key=lambda kv: -kv[1])
            out[n] = r[0][0] if len(r) == 1 or r[0][1] >= RATIO * r[1][1] else ",".join(sorted(by))
        out.update(EXTRA[scope])
    doc = {"source": "GeoNames cities15000 and admin-1 codes via geonamescache (CC BY 4.0, geonames.org)",
           "note": "Built by scripts/maintenance/build_states.py; read by state_regions.py.",
           "states": {s: {k: [v[0]] + v[1] for k, v in d.items()} for s, d in STATES.items()},
           "codes": CODES, "cities": cities}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    print({s: len(c) for s, c in cities.items()}, os.path.getsize(OUT) // 1024, "KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
