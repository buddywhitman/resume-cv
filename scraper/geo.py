"""Where a posting is, as a point on the feed's map.

A role gets coordinates only when its location names a city the location classifier already
resolves to one country (sector_adapters.world_city, GeoNames) AND that country agrees with
the row's stored location_scope. Anything else - "Remote", "3 Locations", a street address
with no city, a city name shared by two countries - gets None and stays off the map rather
than being pinned somewhere plausible. A role offered in several cities is placed at the
first one it names.

Data: data/city_coords.json, built by scripts/maintenance/build_city_coords.py.
"""
import json
import os
import re
from functools import lru_cache

import sector_adapters

_DATA = None
_SEG_SPLIT = re.compile(r"[,/|;•·\n()]+")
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
        # points at a different country is a homonym ("Paris, TX") - leave it off.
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
    return None


def job_geo(location, scope):
    """[lat, lng] for a posting's location, or None (see job_place)."""
    hit = job_place(location, scope)
    return hit[3] if hit else None


def land() -> dict:
    """The map background: a bitmap of where people live (see build_city_coords.py)."""
    d = _data()
    return {k: d.get(k) for k in ("land", "land_w", "land_h", "land_deg", "source")}
