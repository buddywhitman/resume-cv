"""Where a posting is, as a point on the feed's map.

A role gets coordinates only when its location names a city the location classifier already
resolves to one country (sector_adapters.world_city, GeoNames) AND that country agrees with
the row's stored location_scope. Anything else - "Remote", "3 Locations", a street address
with no city, a city name shared by two countries - gets None and stays off the map rather
than being pinned somewhere plausible. A role offered in several cities is placed at the
first one it names.

Smaller towns are read once the country is known, and in the US the state too ("Selah, WA").

Data: data/city_coords.json, built by scripts/maintenance/build_city_coords.py;
data/town_coords.txt.gz, built by scripts/maintenance/build_town_coords.py; and
data/land_mask.json (Natural Earth land), built by scripts/maintenance/build_land_mask.py.
"""
import gzip
import json
import os
import re
from functools import lru_cache

import sector_adapters

_DATA = None
_LAND = None
_SEG_SPLIT = re.compile(r"[,/|;•·\n()]+")
_STATE_FIRST = re.compile(r"^(?:u\.?s\.?a?\.?\s*[-\u2013:]\s*)?([a-z]{2})\s*[-\u2013:]\s*(.+)$")
_TRIM = re.compile(r"^[\W\d_]+|[\W\d_]+$")


def _data() -> dict:
    global _DATA
    if _DATA is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "city_coords.json")
        try:
            with open(path, encoding="utf-8") as f:
                _DATA = json.load(f)
        except (OSError, ValueError):
            _DATA = {"places": {}}
    return _DATA


_US_STATES = {
    "alabama": "al", "alaska": "ak", "arizona": "az", "arkansas": "ar", "california": "ca",
    "colorado": "co", "connecticut": "ct", "delaware": "de", "florida": "fl", "georgia": "ga",
    "hawaii": "hi", "idaho": "id", "illinois": "il", "indiana": "in", "iowa": "ia", "kansas": "ks",
    "kentucky": "ky", "louisiana": "la", "maine": "me", "maryland": "md", "massachusetts": "ma",
    "michigan": "mi", "minnesota": "mn", "mississippi": "ms", "missouri": "mo", "montana": "mt",
    "nebraska": "ne", "nevada": "nv", "new hampshire": "nh", "new jersey": "nj",
    "new mexico": "nm", "new york": "ny", "north carolina": "nc", "north dakota": "nd",
    "ohio": "oh", "oklahoma": "ok", "oregon": "or", "pennsylvania": "pa", "rhode island": "ri",
    "south carolina": "sc", "south dakota": "sd", "tennessee": "tn", "texas": "tx", "utah": "ut",
    "vermont": "vt", "virginia": "va", "washington": "wa", "west virginia": "wv",
    "wisconsin": "wi", "wyoming": "wy", "district of columbia": "dc",
}
_US_CODES = set(_US_STATES.values())


def _us_state(segments: list, city_index: int):
    """The state a US location names after its city ("Pasadena, MD", "Austin, Texas"), else None."""
    for seg in segments[city_index + 1:]:
        if seg in _US_CODES:
            return seg
        if seg in _US_STATES:
            return _US_STATES[seg]
    return None


def _city_scope(seg: str):
    hit = sector_adapters.world_city(seg)
    if hit:
        return hit[0]
    return sector_adapters.UNAMBIGUOUS_CITIES.get(seg)


@lru_cache(maxsize=65536)
def job_place(location, scope):
    """(country scope, folded city name, US state or None, [lat, lng]) for a posting's
    location, or None. job_geo's rules exactly; the public map pages (map_hubs.py) need the
    city's name as well as its point. Cached: a few thousand distinct strings cover almost
    every live row."""
    if not location:
        return None
    places = _data().get("places", {})
    scope = (scope or "").lower()
    segs = [_TRIM.sub("", sector_adapters._fold(x).lower()).strip()
            for x in _SEG_SPLIT.split(location)]
    segs = [x for x in segs if x]
    for i, seg in enumerate(segs):
        city_scope = _city_scope(seg)
        if not city_scope:
            continue
        # The stored scope is the classifier's reading of the whole string. A city that
        # points at a different country is a homonym ("Paris, TX"): not this one.
        if scope and scope not in ("all", "remote", "multiple", "unspecified") and city_scope != scope:
            continue
        if city_scope == "us":
            st = _us_state(segs, i)
            if st:
                # A named state decides it: that state's city, or nothing.
                pt = places.get(f"us|{seg}|{st}")
                return (city_scope, seg, st, pt) if pt else None
        pt = places.get(f"{city_scope}|{seg}")
        if pt:
            return (city_scope, seg, None, pt)
    if scope in ("", "all", "remote", "multiple", "unspecified"):
        return None
    # Now the smaller towns, which need the country known (it is: the scope) and in the US the state as well.
    if scope != "us":
        for seg in segs:
            if _city_scope(seg):
                continue            # a city of another country: in "London; Toronto" the row is Canadian, London is not
            pt = town(scope, seg)
            if pt:
                return (scope, seg, None, pt)
        return None
    for i, seg in enumerate(segs):
        st, tries = _us_state(segs, i), (seg,)
        m = _STATE_FIRST.match(seg)
        if m and m.group(1) in _US_CODES:       # "FL - Jacksonville", "US-TX-Austin"
            st, tries = m.group(1), (m.group(2), re.split(r"\s*[-\u2013]\s*", m.group(2))[0])
        for city in tries if st else ():
            pt = places.get(f"us|{city}|{st}") or town(f"us:{st}", city)
            if pt:
                return ("us", city, st, pt)
    return None


_TOWNS = None
_SHORT = {"st": "saint", "ste": "sainte", "mt": "mount", "ft": "fort"}


def town_key(name: str) -> str:
    """One spelling for a town: "St. Cloud" and "Saint Cloud", "L'Isle-Jourdain" and "L Isle Jourdain"."""
    words = re.sub(r"[^\w]+", " ", sector_adapters._fold(name or "").lower()).split()
    return " ".join(_SHORT.get(w, w) for w in words)


def town(group: str, name: str):
    """[lat, lng] of a town named `name` in `group` ("fr", "us:fl"), or None. scripts/maintenance/build_town_coords.py
    says which names are kept. Held as one block of text per group: 100,000 towns as Python objects are 40 MB."""
    global _TOWNS
    if _TOWNS is None:
        towns = {}
        try:
            with gzip.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "town_coords.txt.gz")) as f:
                text = b"\n" + f.read()
            at = 0
            while at + 1 < len(text):
                g = text[at + 1:text.index(b"|", at)]
                end = text.rindex(b"\n" + g + b"|")
                end = text.index(b"\n", end + 1)
                towns[g.decode()] = text[at:end + 1]
                at = end
        except OSError:
            pass
        _TOWNS = towns
    block, key = _TOWNS.get(group), town_key(name)
    if not block or len(key) < 3:
        return None
    needle, lo, hi = f"{group}|{key}|".encode("utf-8"), 0, len(block) - 1
    while lo < hi:                          # the lines are sorted, and block[lo] and block[hi] are line ends
        start = block.rindex(b"\n", lo, (lo + hi + 1) // 2 + 1)
        end = block.index(b"\n", start + 1)
        line = block[start + 1:end]
        if line.startswith(needle):
            lat, lng = line[len(needle):].split(b"|")
            return [float(lat), float(lng)]
        if line < needle:
            lo = end
        else:
            hi = start
    return None


@lru_cache(maxsize=1)
def shared_town_names() -> frozenset:
    """Town names that more than one country has, outside the US (a US town is always told with its state)."""
    town("fr", "paris")                     # loads the blocks
    seen, twice = {}, set()
    for group, block in _TOWNS.items():
        if not group.startswith("us:"):
            for line in block.split(b"\n"):
                name = line.split(b"|", 2)[1:2]
                if name and seen.setdefault(name[0], group) != group:
                    twice.add(name[0].decode("utf-8"))
    return frozenset(twice)


# What people write around a country's name when a role is for all of it.
_ANYWHERE_WORDS = frozenset("remote anywhere any all location locations nationwide national various multiple several pan across in "
                            "within the of hybrid onsite on site virtual home based work from office offices field country wide "
                            "countrywide flexible cities sites and or republic".split())

_ISO3 = frozenset("ind gbr deu fra can aus sgp nld esp ita pol bra mex jpn irl che swe".split()) | {"united states america"}


@lru_cache(maxsize=65536)
def names_only_a_country(location) -> bool:
    """Whether a posting is for a whole country: its text holds a country's name and nothing that could be
    a place in it. "Foix, Occitanie, France" names a town we have no point for, which is not that."""
    found = False
    known = sector_adapters.COUNTRY_ALIASES.keys() | sector_adapters._OFFICIAL_COUNTRY_NAMES.keys() | _ISO3
    for seg in re.split(r"[,/|;•·\n()]+|\s[-\u2013:]\s", sector_adapters._fold(location or "").lower().replace(".", "")):
        words = [w for w in re.findall(r"[^\s\-\u2013]+", _TRIM.sub("", seg)) if w not in _ANYWHERE_WORDS]
        if not words:
            continue
        if " ".join(words) not in known and _TRIM.sub("", seg).strip() not in known:
            return False
        found = True
    return found


def job_geo(location, scope):
    """[lat, lng] for a posting's location, or None (see job_place)."""
    hit = job_place(location, scope)
    return hit[3] if hit else None


def land_mask() -> dict:
    """data/land_mask.json: {"source", "fine": {deg, w, h, land}, "coarse": {...}}, or {}."""
    global _LAND
    if _LAND is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "land_mask.json")
        try:
            with open(path, encoding="utf-8") as f:
                _LAND = json.load(f)
        except (OSError, ValueError):
            _LAND = {}
    return _LAND


def land(fine: bool = False) -> dict:
    """The map background: a bitmap of land, 2-degree cells (or 0.5 with fine=True), from
    Natural Earth coastlines (see build_land_mask.py)."""
    m = land_mask()
    g = m.get("fine" if fine else "coarse") or {}
    return {"land": g.get("land"), "land_w": g.get("w"), "land_h": g.get("h"),
            "land_deg": g.get("deg"), "source": m.get("source")}
