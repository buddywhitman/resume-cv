"""Raw posting location text -> the city (or country) it means.

WHY
---
`company_daily.by_city` keys are the first comma segment of whatever an employer typed:
"greater seattle area; space coast", "mexico city - paseo", "london - the river building hq
(remote)". Read as-is, one office shows up as ten "new" and ten "gone" places and the
Geography tab reports expansions that are only spelling. This module resolves each key to the
place it means, deterministically, and says how sure it is.

RULES (accuracy first)
----------------------
- The vocabulary is `taxonomy.CITIES_BY_COUNTRY` and its aliases (788 cards). A segment is
  resolved only by an EXACT alias match or an alias found on word boundaries; short aliases
  (under 4 letters) only ever match a whole segment.
- A key with several locations ("a; b", "a / b") resolves to the FIRST one and is marked
  `multi`: attributing the roles to every location would count them twice.
- "uk wide" and "usa wide" are countries, not cities: they resolve to kind `country`.
- Office, building, street and plant suffixes ("- main office", "(remote)", "hq") never
  decide the city. A resort, villa or hotel name is a property, not a place: `property`.
- Anything the rules and the curated table cannot place is returned as `unresolved` with the
  cleaned text. It is never guessed.
"""
from __future__ import annotations

import functools
import re
import unicodedata
from typing import Optional

import taxonomy

# Location strings that are not places ("2 Locations" from Workday, empty, "multiple", "n/a").
# Anchored at both ends: an open-ended "n/?a" dropped every city whose name starts with "na"
# (Nashik, Nagpur, Navi Mumbai, Nairobi, Nashville). One copy, used by intel and labour_market.
NOT_A_PLACE = re.compile(r"^(?:\d+\s+locations?|multiple(?: locations?)?|various(?: locations?)?|n/?a|unspecified|)$", re.I)

# Tokens that describe a building or arrangement, never the place.
_NOISE = re.compile(
    r"\b(?:main office|head ?office|headquarters|hq|corporate|office|campus|plant|facility|"
    r"remote|hybrid|on-?site|field|branch|store|warehouse|distribution cent(?:er|re)|"
    r"business park|industrial estate|poligono industrial|building|tower|hub)\b", re.I)
_PROPERTY = re.compile(r"\b(?:resort|hotel|spa|residence|suites?|lodge|inn)\b", re.I)
_COUNTRY_WIDE = re.compile(r"^(?P<c>[a-z .]+?)\s*(?:-\s*)?(?:wide|nationwide|national|country[- ]?wide)$")
_SEP = re.compile(r"\s*[;/|>]\s*|\s+-\s+|\s+–\s+|\s+—\s+")

# Names people type for a whole country, mapped to taxonomy scope keys.
_COUNTRY_NAMES = {
    "usa": "us", "us": "us", "u.s.": "us", "u.s.a.": "us", "united states": "us", "america": "us",
    "uk": "uk", "u.k.": "uk", "united kingdom": "uk", "britain": "uk", "great britain": "uk",
    "india": "india", "canada": "canada", "australia": "australia", "germany": "germany",
    "france": "france", "ireland": "ireland", "singapore": "singapore", "uae": "uae",
}

# City-states: the vocabulary has them as countries; for hiring they are cities.
_CITY_STATES = {"singapore": ("Singapore", "singapore"), "hong kong": ("Hong Kong", "hong kong"),
                "monaco": ("Monaco", "monaco")}

# US "country - state - city" address grammar ("usa - va - roanoke",
# "us-missouri-liberty-3160 west heartland drive").
_US_STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa",
    "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan",
    "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada", "new hampshire",
    "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota",
    "tennessee", "texas", "utah", "vermont", "virginia", "washington", "west virginia",
    "wisconsin", "wyoming", "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi",
    "id", "il", "in", "ia", "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt",
    "ne", "nv", "nh", "nj", "nm", "ny", "nc", "nd", "oh", "ok", "or", "pa", "ri", "sc", "sd",
    "tn", "tx", "ut", "vt", "va", "wa", "wv", "wi", "wy"}
_ADDRESS_GRAMMAR = re.compile(
    r"^(?:usa|us|u\.s\.a?\.?|united states)\s*-\s*(?P<st>[a-z ]+?)\s*-\s*"
    r"(?P<city>[a-z .']+?)(?:-\d.*)?$")

# Reviewed one-offs the vocabulary cannot reach: exact normalised key -> (name, country, kind).
# Only places that are unambiguous. Names that are ambiguous without the employer (a street,
# "queenstown") are left out on purpose and stay unresolved.
CURATED: dict[str, tuple[str, str, str]] = {
    "ras al-khaimah": ("Ras Al Khaimah", "uae", "city"),
    "billund": ("Billund", "denmark", "city"),
    "imo state": ("Imo State", "nigeria", "region"),
    "phu quoc": ("Phu Quoc", "vietnam", "city"),
    "office - israel - petach tikva": ("Petah Tikva", "israel", "city"),
    "kohala coast": ("Kohala Coast", "us", "region"),
    "khavda": ("Khavda", "india", "city"),
    "red sea": ("Red Sea", "saudi arabia", "region"),
    "haina (kloster)": ("Haina (Kloster)", "germany", "city"),
    "umluj": ("Umluj", "saudi arabia", "city"),
    "satara": ("Satara", "india", "city"),
    "lengnau": ("Lengnau", "switzerland", "city"),
    "spain office": ("Spain", "spain", "country"),
    "spittal a.d. drau plant": ("Spittal an der Drau", "austria", "city"),
    "sankt gallen metropolitan area": ("St. Gallen", "switzerland", "city"),
    "saint helier": ("Saint Helier", "jersey", "city"),
    "fort gordon": ("Augusta", "us", "city"),                      # Fort Eisenhower, GA
    "narciso monturiol poligono industrial llanos de jarata s/n": ("Montilla", "spain", "city"),
    "nebraska city": ("Nebraska City", "us", "city"),
    "kutna hora": ("Kutna Hora", "czechia", "city"),
    "sysco allentown - main office": ("Allentown", "us", "city"),
    "cienega de flores-facility 6": ("Ciénega de Flores", "mexico", "city"),
    "veliki crljeni": ("Veliki Crljeni", "serbia", "city"),
    "barnoldswick": ("Barnoldswick", "uk", "city"),
    "15 tran bach dang an khanh ward": ("Ho Chi Minh City", "vietnam", "city"),
    "29 lieu giai street": ("Hanoi", "vietnam", "city"),
}


# The same words name different places for different employers. Keyed by (employer, key),
# both lowercase; read from those employers' own full location strings on production
# (2026-10-16), e.g. "Villa Haven, South Ari Atoll, Maldives", "Queenstown, Otago Region,
# New Zealand", "Villa Park, IL". Without the employer these keys stay unresolved.
CURATED_BY_COMPANY: dict[tuple[str, str], tuple[str, str, str]] = {
    ("villa group", "villa haven"): ("South Ari Atoll", "maldives", "region"),
    ("villa group", "villa nautica"): ("North Male Atoll", "maldives", "region"),
    ("villa group", "royal island resort & spa"): ("Baa Atoll", "maldives", "region"),
    # "Villa Park, , Maldives": the atoll is not stated, so only the country is known.
    ("villa group", "villa park"): ("Maldives", "maldives", "country"),
    ("accorhotel", "queenstown"): ("Queenstown", "new zealand", "city"),
    ("minor international", "queenstown"): ("Queenstown", "new zealand", "city"),
    ("the warehouse group", "queenstown"): ("Queenstown", "new zealand", "city"),
    ("trojan holdings ltd", "queenstown"): ("Queenstown", "new zealand", "city"),
    ("tapestry", "queenstown"): ("Queenstown", "us", "city"),
    ("queenstown harbor golf resort", "queenstown"): ("Queenstown", "us", "city"),
    ("jpmorgan chase", "villa park"): ("Villa Park", "us", "city"),
    ("mint cannabis", "villa park"): ("Villa Park", "us", "city"),
    ("transchicago truck group", "villa park"): ("Villa Park", "us", "city"),
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "").replace("–", "-").replace("—", "-")
    s = re.sub(r"\s+", " ", s.strip().lower())
    return s


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _narrowest(cards) -> Optional[str]:
    """The one card whose spellings are all spellings of every other card too (a city inside a
    metro card), or None."""
    sets = {c: {p.strip("%").lower() for p in taxonomy.city_patterns(c)} for c in cards}
    for c, sc in sets.items():
        if all(sc < other for o, other in sets.items() if o != c):
            return c
    return None


@functools.lru_cache(maxsize=1)
def _alias_index() -> dict[str, list[tuple[str, str]]]:
    """alias (folded, lowercase) -> [(card, scope)]. An alias on two different cards inside
    the same country is dropped as ambiguous; the same name in two countries is kept (the
    caller can disambiguate by country when it knows one)."""
    idx: dict[str, set] = {}
    for scope, cards in taxonomy.CITIES_BY_COUNTRY.items():
        for card in cards:
            for pat in taxonomy.city_patterns(card):
                a = _fold(pat.strip("%").lower()).strip()
                if a:
                    idx.setdefault(a, set()).add((card, scope))
    out = {}
    for a, hits in idx.items():
        per_scope: dict[str, set] = {}
        for card, scope in hits:
            per_scope.setdefault(scope, set()).add(card)
        if any(len(v) > 1 for v in per_scope.values()):
            # An alias two cards share is ambiguous, with one exception: a card's own name
            # beats another card's alias for it. "Delhi" lists gurgaon, gurugram and noida as
            # spellings (the feed filter means the whole NCR), which made every "Gurugram"
            # and "Noida" string ambiguous and so unresolved (prod 2026-12-06: ~2,900 live
            # roles in Gurugram alone, none of them in any city count).
            keep = set()
            for scope, cards in per_scope.items():
                own = {c for c in cards if c.lower() == a}
                narrow = _narrowest(cards)
                if len(cards) == 1:
                    keep |= {(c, scope) for c in cards}
                elif len(own) == 1:
                    keep |= {(c, scope) for c in own}
                elif narrow:
                    keep.add((narrow, scope))      # Gurugram's {gurugram, gurgaon} sits inside Delhi's
                else:
                    keep = None
                    break
            if keep:
                out[a] = sorted(keep)
            continue
        out[a] = sorted(hits)
    return out


_WORD = re.compile(r"[a-z0-9]+(?:['-][a-z0-9]+)*")
_TOKEN = re.compile(r"[a-z0-9]+")


@functools.lru_cache(maxsize=1)
def _max_alias_words() -> int:
    return max((len(a.split()) for a in _alias_index()), default=1)


def _lookup(text: str) -> Optional[tuple[str, str]]:
    """Best vocabulary hit for one cleaned segment, or None.

    The whole segment first; then every run of words up to the longest alias, leftmost then
    longest. Dictionary lookups only (O(words^2)), because a scan of all ~2,000 aliases per
    key cost 240 ms and the panel has 100k+ distinct keys. Aliases under 4 letters match only
    a whole segment.
    """
    idx = _alias_index()
    t = _fold(text).strip(" .,-")
    if not t:
        return None
    if t in idx and len(idx[t]) == 1:
        return idx[t][0]
    # First as the text is written; then with hyphens as separators, because ATS address codes
    # chain the city to its neighbours ("ind-bangalore electronic city", "in-ka-bengaluru-
    # northgate", "bengaluru-epip industrial area") and _WORD keeps such a chain as one word.
    # The second pass only runs when the first found nothing, so a vocabulary entry that
    # contains a hyphen ("wilkes-barre") still wins as written.
    for words in (_WORD.findall(t), _TOKEN.findall(t) if "-" in t else None):
        if not words:
            continue
        longest = min(len(words), _max_alias_words())
        for start in range(len(words)):
            for n in range(min(longest, len(words) - start), 0, -1):
                cand = " ".join(words[start:start + n])
                hits = idx.get(cand)
                if hits and len(hits) == 1 and len(cand) >= 4:
                    return hits[0]
    return None


def resolve(raw: str, company: Optional[str] = None) -> dict:
    """{city, country, kind, multi, via} for one raw location key. `kind` is one of
    city | region | country | property | unresolved. `company` (the employer the key came
    from) disambiguates names that mean different places for different employers."""
    n = _norm(raw)
    base = {"raw": raw, "city": None, "country": None, "kind": "unresolved", "multi": False,
            "via": None}
    if not n:
        return base
    if company:
        hit = CURATED_BY_COMPANY.get((_norm(company), n))
        if hit:
            c, k, kind = hit
            return {**base, "city": c if kind != "country" else None, "country": k,
                    "kind": kind, "via": "company_context"}
    if n in CURATED:
        c, k, kind = CURATED[n]
        return {**base, "city": c if kind != "country" else None, "country": k, "kind": kind,
                "via": "curated"}
    for cs, (cname, ccountry) in _CITY_STATES.items():
        if n == cs or n.startswith(cs + " - "):
            return {**base, "city": cname, "country": ccountry, "kind": "city",
                    "via": "city_state"}
    m = _ADDRESS_GRAMMAR.match(n)
    if m and m.group("st").strip() in _US_STATES:
        return {**base, "city": m.group("city").strip().title(), "country": "us",
                "kind": "city", "via": "address_grammar"}
    m = _COUNTRY_WIDE.match(n)
    if m and _COUNTRY_NAMES.get(m.group("c").strip()):
        return {**base, "country": _COUNTRY_NAMES[m.group("c").strip()], "kind": "country",
                "via": "country_wide"}
    if n in _COUNTRY_NAMES:
        return {**base, "country": _COUNTRY_NAMES[n], "kind": "country", "via": "country_name"}
    parts = [p for p in _SEP.split(n) if p]
    multi_sep = bool(re.search(r"[;/|]", n)) and len(parts) > 1
    country_hit = None
    for p in parts:
        p = re.sub(r"\([^)]*\)", " ", p)                   # (remote), (usdalfri), (kloster)
        if _PROPERTY.search(p) and not _lookup(p):
            return {**base, "kind": "property", "via": "property"}
        cleaned = _NOISE.sub(" ", p)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,-")
        if p in _COUNTRY_NAMES or cleaned in _COUNTRY_NAMES:
            country_hit = country_hit or _COUNTRY_NAMES.get(p) or _COUNTRY_NAMES.get(cleaned)
            continue
        hit = _lookup(cleaned) or _lookup(p)
        if hit:
            # Several locations only when another part is a real place too: "tel aviv/
            # hybrid" is one place and an arrangement.
            others = sum(1 for q in parts if q != p
                         and _lookup(_NOISE.sub(" ", re.sub(r"\([^)]*\)", " ", q))))
            return {**base, "city": hit[0], "country": hit[1], "kind": "city",
                    "multi": multi_sep and others > 0, "via": "vocabulary"}
    if country_hit:
        return {**base, "country": country_hit, "kind": "country", "via": "country_only"}
    return base


def label(raw: str, company: Optional[str] = None) -> str:
    """The key to aggregate under: the resolved city (lowercase, like the panel's keys), the
    country for country-wide strings, otherwise the original key unchanged."""
    r = resolve(raw, company)
    if r["kind"] in ("city", "region"):
        # A name that two countries share is qualified, or Queenstown NZ and Queenstown MD
        # would be summed into one place.
        if r["via"] == "company_context":
            return f"{r['city']}, {r['country']}".lower()
        return r["city"].lower()
    if r["kind"] == "country":
        return f"{r['country']} (country-wide)"
    return (raw or "").strip().lower()
