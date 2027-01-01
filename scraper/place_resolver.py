"""Country for the locations the plain classifier cannot place (feed-eligibility accuracy audit).

`sector_adapters.classify_market_location_scope` answers from the text alone and, by design,
refuses to guess a bare ambiguous name ("Manchester", "Cambridge", "Stafford"). About 7% of
live rows stay 'unspecified' that way, plus feed codes ("IND-BLR-Divyasree Technopolis",
"US FL JAX 347") and campus names ("Penn State University Park"). This module adds the
evidence sources that are NOT the text and says which one it used:

  * feed prefixes: country codes the ATS writes in front (ISO-2/ISO-3 + state/airport code);
  * the posting's own link, when the location says nothing ("2 Locations", blank): see url_place;
  * the employer's other postings: a company whose resolved rows are >= 90% one country
    (at least 5 of them) almost certainly posts its unplaced rows there too. An ambiguous
    city name resolves to whichever candidate country the employer is in.

A resolution from the employer is a DEDUCTION, not a fact: the backfill records it in
`inferred_signals` ('location_scope') and the feed ranks such rows as "same country", never
as an exact place match. Genuinely unknown rows (no prefix, no employer evidence) stay
'unspecified'.
"""
import re

# A bare name that points at several countries, most prominent first.
AMBIGUOUS_PLACES = {
    "manchester": ("uk", "us"), "cambridge": ("uk", "us", "ca"), "birmingham": ("uk", "us"),
    "stafford": ("uk", "us"), "newcastle": ("uk", "au"), "richmond": ("us", "uk", "ca"),
    "glasgow": ("uk", "us"), "bristol": ("uk", "us"), "oxford": ("uk", "us"), "reading": ("uk", "us"),
    "plymouth": ("uk", "us"), "portsmouth": ("uk", "us"), "boston": ("us", "uk"), "durham": ("us", "uk"),
    "perth": ("au", "uk"), "victoria": ("ca", "au"), "hamilton": ("ca", "nz", "us", "bm"),
    "dublin": ("ie", "us"), "valencia": ("es", "ve", "us"), "santiago": ("cl", "es", "do"),
    "vienna": ("at", "us"), "paris": ("fr", "us"), "london": ("uk", "ca"), "brest": ("fr", "by"),
    "orleans": ("fr", "us"), "alexandria": ("eg", "us"), "athens": ("gr", "us"), "lancaster": ("uk", "us"),
    "salem": ("us", "india"), "aurora": ("us", "ca"), "springfield": ("us", "uk"), "kingston": ("jm", "ca", "uk"),
    "hyderabad": ("india", "pk"), "lyon": ("fr", "us"), "naples": ("it", "us"), "rochester": ("us", "uk"),
    "windsor": ("uk", "ca"), "cork": ("ie",), "toledo": ("us", "es"), "córdoba": ("ar", "es"),
    "cordoba": ("ar", "es"), "mercedes": ("ar", "uy"), "granada": ("es", "ni"), "melbourne": ("au", "us"),
    "sydney": ("au", "ca"), "adelaide": ("au",), "dover": ("uk", "us"), "lincoln": ("us", "uk"),
}

# Feed prefixes: "US FL JAX 347", "USA MD Annapolis Junction", "IND-BLR-...", "GBR-LON-...".
_PREFIX_SCOPES = {
    "us": "us", "usa": "us", "ind": "india", "in": "india", "gbr": "uk", "gb": "uk", "uk": "uk",
    "deu": "de", "ger": "de", "fra": "fr", "can": "ca", "aus": "au", "sgp": "sg", "irl": "ie",
    "esp": "es", "ita": "it", "nld": "nl", "mex": "mx", "bra": "br", "jpn": "jp", "chn": "cn",
    "mys": "my", "phl": "ph", "pol": "pl", "che": "ch", "swe": "se", "are": "ae", "zaf": "za",
    "kor": "kr", "twn": "tw", "tha": "th", "vnm": "vn", "idn": "id", "tur": "tr", "cze": "cz", "rou": "ro",
    "hun": "hu", "prt": "pt", "aut": "at", "bel": "be", "dnk": "dk", "nor": "no", "fin": "fi", "nzl": "nz",
    "arg": "ar", "chl": "cl", "col": "co", "per": "pe", "isr": "il", "sau": "sa", "egy": "eg", "hkg": "hk",
}
# "CHN-Xinjiang-Urumqi", "CAN - Hamilton ON L8H 7P5": three capitals and a dash, whatever follows.
_DASH_PREFIX_RE = re.compile(r"^\s*([A-Z]{3})\s*[-_]\s*\w")
_PREFIX_RE = re.compile(r"^\s*([a-z]{2,3})(?:\s*[-_/]\s*|\s+)(?=[a-z0-9]{2,4}\b)", re.I)
# "In" and "Us" are ordinary words: only trust 2-letter prefixes when followed by a state/city
# code in capitals, as feeds write them.
_STRICT_PREFIX_RE = re.compile(r"^\s*(US|IN|UK|GB)(?:\s*[-_]\s*|\s+)[A-Z]{2,4}\b")


def prefix_scope(location: str):
    """Country from a feed prefix ("IND-BLR-Divyasree Technopolis" -> india), else None."""
    s = location or ""
    m = _STRICT_PREFIX_RE.match(s)
    if m:
        return _PREFIX_SCOPES[m.group(1).lower()]
    m = _DASH_PREFIX_RE.match(s)
    if m and m.group(1).lower() in _PREFIX_SCOPES:
        return _PREFIX_SCOPES[m.group(1).lower()]
    m = _PREFIX_RE.match(s)
    if m and len(m.group(1)) == 3 and m.group(1).lower() in _PREFIX_SCOPES and s[:3].isupper():
        return _PREFIX_SCOPES[m.group(1).lower()]
    return None


_WORKDAY_JOB_RE = re.compile(r"\.myworkday(?:jobs|site)\.com/.*?/job/([^/]+)/[^/]+_[^/]+/?$", re.I)
_STATE_ZIP_RE = re.compile(r"/job/([^/]+)-([A-Z]{2})-\d{5}/\d+/?$")


def url_place(url: str, title: str = "") -> str:
    """The place a posting's own link names, for a posting whose location says nothing ("2 Locations", blank), else "".

    Workday puts the main place in the path (/job/Stevenage/Head-of-Commercial_R39679). SuccessFactors writes
    city, title, state and postcode (/job/Los-Angeles-Senior-Manager-CA-90038/1446945700/)."""
    from urllib.parse import unquote
    import sector_adapters as sa
    path = unquote((url or "").split("?")[0].split("#")[0])
    m = _WORKDAY_JOB_RE.search(path)
    if m:
        place = re.sub(r"\s+", " ", m.group(1).replace("-", " ")).strip()
        return "" if sa.is_location_placeholder(place) else place
    m = _STATE_ZIP_RE.search(path)
    if m and m.group(2).lower() in sa.US_STATE_CODES:
        words = lambda s: re.findall(r"[a-z0-9]+", s.lower())   # noqa: E731
        slug, want = m.group(1), words(title)
        for cut in [0] + [x.start() for x in re.finditer("-", slug)]:
            if want and words(slug[cut:]) == want:
                city = slug[:cut].replace("-", " ").strip()
                return f"{city}, {m.group(2)}" if city else ""
        return f"{m.group(2)}, United States"      # the title was reworded: the state is still a fact
    return ""


def company_scopes(rows, min_rows: int = 5, share: float = 0.9) -> dict:
    """{company: scope} for employers with >= `share` of >= `min_rows` placed rows in one country.
    `rows` is an iterable of (company, scope) for rows whose scope is a single country."""
    from collections import Counter, defaultdict
    by = defaultdict(Counter)
    for company, scope in rows:
        if scope and scope not in ("unspecified", "multiple", "remote"):
            by[company][scope] += 1
    out = {}
    for company, cnt in by.items():
        total = sum(cnt.values())
        scope, n = cnt.most_common(1)[0]
        if total >= min_rows and n >= share * total:
            out[company] = scope
    return out


def infer_scope(location: str, company_scope=None, url: str = "", title: str = ""):
    """(scope, basis) for a location the text classifier left 'unspecified', else (None, None).
    basis: 'prefix' or 'link' (a fact the feed or the posting's own link wrote), 'ambiguous' (a bare name settled by the employer's
    country) or 'company' (nothing in the text; the employer's country). The last two are
    deductions."""
    import sector_adapters as sa
    loc = (location or "").strip()
    if sa.is_location_placeholder(loc):
        linked = sa.classify_market_location_scope(url_place(url, title))
        if linked not in ("unspecified", "remote", "multiple"):
            return linked, "link"
    if not loc:
        return (company_scope, "company") if company_scope else (None, None)
    pre = prefix_scope(loc)
    if pre:
        return pre, "prefix"
    key = sa._fold(loc).lower().strip()
    cands = AMBIGUOUS_PLACES.get(key)
    if cands:
        if company_scope in cands:
            return company_scope, "ambiguous"
        return None, None          # genuinely unknown: stays unspecified
    if company_scope and key not in ("remote", "hybrid", "international", "worldwide", "global",
                                     "multiple countries", "varios"):
        return company_scope, "company"
    return None, None
