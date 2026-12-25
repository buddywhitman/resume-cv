"""States and union territories of India, and the states of the United States, as regions.

`state_of(location, scope)` reads a posting's location text and says which state it is in, as an id
like "in-ka" or "us-tx", or None. Two sources, in order:

1. A state written in the text, by name or code: "Karnataka, India", "Bengaluru, KA", "Austin, TX".
2. Otherwise the city's GeoNames admin-1 code (data/states.json, built by
   scripts/maintenance/build_states.py from GeoNames cities15000, CC BY 4.0). A name that exists in
   two states goes to the larger only at ten times the population of the next.

Anything else stays unplaced and is counted as such: a state total never contains a guess. A posting
that lists several places ("Pune; Bengaluru") counts once, at the first that can be placed, as
city_resolver does for cities.
"""
from __future__ import annotations

import functools
import json
import os
import re
from typing import Optional

import city_resolver

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
PREFIX = {"india": "in", "us": "us"}               # location_scope -> id prefix
SCOPES = {v: k for k, v in PREFIX.items()}
SOURCE = "State from the location text, else the city's GeoNames admin-1 code (geonames.org, CC BY 4.0)."
# On their own these name a place in another state, or an area that crosses state lines.
UNPLACED = {"us": {"washington"}, "india": {"ncr", "delhi ncr", "delhi-ncr", "national capital region"}}
_MULTI = re.compile(r"\s*[;|/\n]\s*|\s+or\s+|\s+and\s+(?=[a-z .]+,)")
_SEG = re.compile(r"\s*[,()]\s*|\s+[-–—]\s+")
_ADDRESS = re.compile(r"^(?:in|ind|india|us|usa)-[a-z]{2,}(?:-|$)")
_ZIP = re.compile(r"^(?P<city>.*?)\s*\b(?P<st>[a-z]{2})(?P<zip>\s+\d{5}(?:-\d{4})?)?$")
# A state's name that is also a country or another country's province: a panel key, which has lost
# its country, cannot be read as the state.
_AMBIGUOUS = {"punjab", "georgia"}


@functools.lru_cache(maxsize=1)
def _data() -> dict:
    with open(os.path.join(DATA, "states.json"), encoding="utf-8") as f:
        d = json.load(f)
    d["by_name"] = {s: {n.lower(): k for k, names in st.items() for n in names} for s, st in d["states"].items()}
    return d


@functools.lru_cache(maxsize=1)
def _world() -> dict:
    """city name -> location_scope, for names that mean one country (data/world_cities.json)."""
    with open(os.path.join(DATA, "world_cities.json"), encoding="utf-8") as f:
        return {n: v[0] for n, v in json.load(f)["cities"].items()}


def label(state_id: str) -> str:
    p, _, k = (state_id or "").partition("-")
    names = _data()["states"].get(SCOPES.get(p, ""), {}).get(k)
    return names[0] if names else state_id


def country_of(state_id: str) -> Optional[str]:
    return SCOPES.get((state_id or "").partition("-")[0])


def known(state_id: str) -> bool:
    return label(state_id) != state_id


def find(text: str) -> Optional[str]:
    """A state id from what a person or an API caller typed: "in-ka", "Karnataka", "texas"."""
    t = city_resolver._fold(city_resolver._norm(text))
    if known(t):
        return t
    hits = [f"{PREFIX[s]}-{names[t]}" for s, names in _data()["by_name"].items() if t in names]
    return hits[0] if len(hits) == 1 else None


def _code(scope: str, seg: str) -> Optional[str]:
    d = _data()
    c = d["codes"][scope].get(seg, seg)
    return c if c in d["states"][scope] else None


def _place(scope: str, name: str) -> Optional[str]:
    v = _data()["cities"][scope].get(name)
    return v if v and "," not in v else None


def _one(scope: str, text: str) -> Optional[str]:
    d = _data()
    names = d["by_name"][scope]
    segs = [s.strip(" .") for s in _SEG.split(text) if s and s.strip(" .")]
    if len(segs) == 1 and _ADDRESS.match(text):    # "in-ka-bengaluru-northgate", "us-missouri-liberty"
        segs = [s for s in text.split("-") if s]
    # 1. a state in the text. Read from the end: "Delaware, Ohio" is in Ohio. A code never counts
    #    as the first part, where "or", "in" and "la" are words.
    for i in range(len(segs) - 1, -1, -1):
        s = segs[i]
        if s in UNPLACED[scope] and i == 0:
            continue
        if s in names:
            return names[s]
        if i > 0 and _code(scope, s):
            return _code(scope, s)
        if scope == "us":
            m = _ZIP.match(s)
            if m and _code(scope, m.group("st")):
                cand = d["cities"][scope].get(m.group("city").strip(), "")
                if m.group("zip") or m.group("st") in cand.split(","):
                    return m.group("st")
    if segs and segs[0] in UNPLACED[scope]:
        return None
    # 2. the city
    for s in segs:
        hit = _place(scope, s)
        if hit:
            return hit
    r = city_resolver.resolve(text)
    if r["city"] and r["country"] == scope:
        return _place(scope, city_resolver._fold(r["city"].lower()))
    return None


@functools.lru_cache(maxsize=300_000)
def state_of(location: str, scope: str) -> Optional[str]:
    """The state id of one posting location in the country `scope` ("india" or "us"), or None."""
    if scope not in PREFIX or not location:
        return None
    text = city_resolver._fold(city_resolver._norm(location))
    for part in _MULTI.split(text):
        part = part.strip(" .,-")
        hit = _one(scope, part) if part else None
        if hit:
            return f"{PREFIX[scope]}-{hit}"
    return None


@functools.lru_cache(maxsize=300_000)
def place_of(key: str, company: Optional[str] = None) -> tuple:
    """(country, state id) of a daily-panel city key. The panel keeps only the city text, not the
    posting's country, so the country has to come from the name itself: a name that means cities in
    two countries is left unplaced."""
    r = city_resolver.resolve(key, company)
    country = r["country"] or _world().get(city_resolver._fold(city_resolver._norm(key)))
    text = city_resolver._fold(city_resolver._norm(key))
    if not country and text not in _AMBIGUOUS:
        hits = [s for s, names in _data()["by_name"].items() if text in names]
        country = hits[0] if len(hits) == 1 else None
    return country, (state_of(key, country) if country in PREFIX else None)
