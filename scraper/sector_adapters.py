import re
from typing import Dict, Any, Tuple, List

# ---------------------------------------------------------------------------
# UNIVERSAL OFF-CAMPUS PLUGGABLE SECTOR ADAPTERS ENGINE
# ---------------------------------------------------------------------------

INTERN_KEYWORDS = re.compile(r"\b(intern|internship|co-op|placement|trainee|apprentice|summer|fellow)\b", re.IGNORECASE)
FOUNDING_KEYWORDS = re.compile(r"\b(founding)\b", re.IGNORECASE)


# Company Name Cleaning Function
COMPANY_SUFFIX_RE = re.compile(
    r"\s+\b(india|pvt\s+ltd|private\s+limited|llc|inc|gmbh|corp|corporation|ltd|limited|co|technologies|solutions|services|group|holdings)\b.*$",
    re.IGNORECASE
)

def clean_company_name(company: str) -> str:
    """Cleans geographical and legal suffixes from company names (e.g. 'Qualcomm India' -> 'Qualcomm')."""
    if not company or company == "Unknown":
        return company
    cleaned = COMPANY_SUFFIX_RE.sub("", company).strip()
    return cleaned if cleaned else company

# Domain-specific priority keyword matchers
DOMAIN_MATCHERS = {
    "tech": re.compile(r"\b(software|swe|sde|systems|embedded|firmware|backend|frontend|fullstack|ml|ai|data\s+engineer|data\s+science|compiler|kernel|infrastructure|devops|cloud|security|fpga|hdl|robotics|developer|programmer|cybersecurity|digital\s+verification|asic|rtl)\b", re.IGNORECASE),
    "finance": re.compile(r"\b(quant|quantitative|trader|trading|hft|derivatives|portfolio|equity\s+research|fixed\s+income|investment\s+banking|m&a|valuation|market\s+maker|finance|financial|accounting|accountant|audit|auditor|tax|treasury|controller|banking|banker|risk|underwriter|credit|actuary)\b", re.IGNORECASE),
    # Hands-on clinical job titles were missing entirely, so "Registered Nurse - ICU",
    # "Physician, Radiologist" and "Behavioral Health Clinician" all fell through to the
    # tech default. These are the titles that actually appear on hospital/pharma careers
    # pages, not just the research-side terms.
    "life_sciences": re.compile(r"\b(bioinformatics|computational\s+biology|genomics|clinical|clinician|medical|pharma|pharmaceutical|biotech|drug\s+discovery|biostatistician|microbiology|chemistry|chemist|biologist|laboratory|lab\s+technician|regulatory\s+affairs|healthcare|nurse|nursing|physician|surgeon|dentist|dental|pharmacist|therapist|therapy|radiolog\w*|paramedic|veterinar\w*|midwife|phlebotom\w*|sonograph\w*|dietitian|nutritionist|oncolog\w*|cardiolog\w*|neurolog\w*|pediatric\w*|psychiatr\w*|anesthe\w*|patient\s+care|caregiver|medical\s+assistant|epidemiolog\w*)\b", re.IGNORECASE),
    "law_policy": re.compile(r"\b(legal|paralegal|law|public\s+policy|legislative|regulatory|compliance|counsel|patent|attorney|litigation|contracts|privacy|ethics)\b", re.IGNORECASE),
    "design_media": re.compile(r"\b(ui/ux|ux|product\s+design|visual\s+design|graphic\s+design|motion\s+design|animator|copywriter|video\s+producer|3d\s+artist|designer|creative|content|brand|art\s+director)\b", re.IGNORECASE),
    "consulting": re.compile(r"\b(management\s+consulting|strategy|corporate\s+strategy|advisory|engagement\s+manager|restructuring|consultant|consulting|transformation|business\s+analyst)\b", re.IGNORECASE),
    # Frontline/warehouse titles were the single biggest miscategorisation into tech
    # (~400 live rows: "Packer", "Material Handler", "Fleet Driver & Transportation").
    # NB "driver" is deliberately only matched in multi-word transport senses — a bare
    # \bdriver\b also matches "Linux Device Driver Engineer" (measured: 23% of titles
    # containing "driver" are the tech sense).
    "operations": re.compile(r"\b(supply\s+chain|logistics|procurement|inventory|fulfillment|manufacturing|plant\s+operations|qa/qc|facility|facilities|buyer|warehouse|operations|ops|ehs|quality\s+assurance|material\s+handler|forklift|picker|packer|palletiz\w*|loader|dispatcher|courier|(?:delivery|truck|cdl|fleet|bus|van|forklift|route)\s+driver|driver\s*&\s*transport\w*|millwright|assembler|fabricator|machinist|welder|maintenance\s+technician|janitor|custodian|housekeep\w*|groundskeep\w*)\b", re.IGNORECASE),
    # Marketing had no matcher at all, so ~1,100 live marketing roles scattered into
    # business/tech and the UI's "Marketing" filter chip could never match anything.
    "marketing": re.compile(r"\b(marketing|seo|sem|growth\s+marketing|demand\s+gen\w*|brand\s+manager|content\s+strateg\w*|social\s+media|communications|copywrit\w*|public\s+relations|pr\s+manager|campaign\s+manager)\b", re.IGNORECASE),
    "business": re.compile(r"\b(growth|business\s+ops|product\s+marketing|account\s+executive|bdr|sdr|revops|sales|account\s+manager|commercial|customer\s+success|business\s+development|product\s+manager)\b", re.IGNORECASE),
}

def classify_primary_domain(title: str, description: str = "") -> str:
    """Classifies a job title into a SINGLE primary domain with accurate tech/non-tech detection."""
    text = f"{title} {description}".lower()
    
    # Check domain matchers in priority order
    for domain_id, pattern in DOMAIN_MATCHERS.items():
        if pattern.search(text):
            return domain_id
            
    return "business"  # Non-tech default fallback for general business roles


SENIOR_EXCLUDES = re.compile(
    r"\b("
    r"senior|sr|staff|principal|lead|director|manager|mgr|vp|vice\s+president|head\s+of|chief|"
    r"managing\s+director|partner|global\s+head|executive|controller|expert|architect|"
    r"5\+?\s*years?|6\+?\s*years?|7\+?\s*years?|8\+?\s*years?|10\+?\s*years?"
    r")\b",
    re.IGNORECASE,
)

JUNIOR_KEYWORDS = re.compile(r"\b(junior|jr|entry|associate|graduate|1-2\s*years?|0-2\s*years?|1-3\s*years?|level\s*1|level\s*i|analyst\s*1|engineer\s*1|specialist\s*1)\b", re.IGNORECASE)
MID_KEYWORDS = re.compile(r"\b(mid|level\s*2|level\s*ii|level\s*3|level\s*iii|sde\s*2|swe\s*ii|3-5\s*years?|4-6\s*years?|experienced|specialist\s*2|analyst\s*2|engineer\s*2)\b", re.IGNORECASE)

def classify_role_level(title: str) -> str:
    """Classifies role level into internship, new_grad, or founding_engineer."""
    if INTERN_KEYWORDS.search(title):
        return "internship"
    if FOUNDING_KEYWORDS.search(title):
        return "founding_engineer"
    return "new_grad"

def classify_exp_level(title: str) -> str:
    """Classifies experience level into internship, new_grad, junior, mid, senior."""
    if INTERN_KEYWORDS.search(title):
        return "internship"
    if SENIOR_EXCLUDES.search(title):
        return "senior"
    if MID_KEYWORDS.search(title):
        return "mid"
    if JUNIOR_KEYWORDS.search(title):
        return "junior"
    return "new_grad"


# Comprehensive Top 100 Global Economies Location Classification Engine
TOP_100_COUNTRY_MATCHERS = {
    "us": re.compile(r"\b(us|usa|united\s+states|san\s+francisco|sf|new\s+york|nyc|austin|seattle|boston|chicago|los\s+angeles|la|san\s+jose|sunnyvale|santa\s+clara|palo\s+alto|mountain\s+view|atlanta|dallas|denver|california|texas|washington|massachusetts|virginia|georgia|florida)\b", re.I),
    "india": re.compile(r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|noida|gurugram|gurgaon|delhi|ncr|kolkata|ahmedabad|gift\s+city)\b", re.I),
    "uk": re.compile(r"\b(uk|united\s+kingdom|london|cambridge|oxford|edinburgh|manchester|bristol|birmingham|leeds|glasgow|england|scotland)\b", re.I),
    "ca": re.compile(r"\b(canada|toronto|vancouver|montreal|ottawa|calgary|waterloo)\b", re.I),
    "de": re.compile(r"\b(germany|berlin|munich|frankfurt|hamburg|cologne|stuttgart)\b", re.I),
    "fr": re.compile(r"\b(france|paris|lyon|marseille|toulouse)\b", re.I),
    "jp": re.compile(r"\b(japan|tokyo|osaka|kyoto|yokohama)\b", re.I),
    "au": re.compile(r"\b(australia|sydney|melbourne|brisbane|perth|canberra)\b", re.I),
    "sg": re.compile(r"\b(singapore|sg)\b", re.I),
    "ch": re.compile(r"\b(switzerland|zurich|geneva|basel|lausanne)\b", re.I),
    "nl": re.compile(r"\b(netherlands|amsterdam|rotterdam|utrecht|eindhoven)\b", re.I),
    "se": re.compile(r"\b(sweden|stockholm|gothenburg|malmo)\b", re.I),
    "kr": re.compile(r"\b(south\s+korea|korea|seoul|busan|incheon)\b", re.I),
    "ae": re.compile(r"\b(uae|united\s+arab\s+emirates|dubai|abu\s+dhabi)\b", re.I),
    "sa": re.compile(r"\b(saudi\s+arabia|riyadh|jeddah)\b", re.I),
    "br": re.compile(r"\b(brazil|sao\s+paulo|rio\s+de\s+janeiro)\b", re.I),
    "mx": re.compile(r"\b(mexico|mexico\s+city|monterrey|guadalajara)\b", re.I),
    "es": re.compile(r"\b(spain|madrid|barcelona|valencia)\b", re.I),
    "it": re.compile(r"\b(italy|milan|rome|turin)\b", re.I),
    "ie": re.compile(r"\b(ireland|dublin|cork|galway)\b", re.I),
    "pl": re.compile(r"\b(poland|warsaw|krakow|wroclaw)\b", re.I),
    "il": re.compile(r"\b(israel|tel\s+aviv|jerusalem|haifa)\b", re.I),
    "dk": re.compile(r"\b(denmark|copenhagen|aarhus)\b", re.I),
    "no": re.compile(r"\b(norway|oslo|bergen)\b", re.I),
    "fi": re.compile(r"\b(finland|helsinki|espoo)\b", re.I),
    "at": re.compile(r"\b(austria|vienna|salzburg)\b", re.I),
    "be": re.compile(r"\b(belgium|brussels|antwerp)\b", re.I),
    "pt": re.compile(r"\b(portugal|lisbon|porto)\b", re.I),
    "nz": re.compile(r"\b(new\s+zealand|auckland|wellington)\b", re.I),
    "za": re.compile(r"\b(south\s+africa|johannesburg|cape\s+town)\b", re.I),
    "tw": re.compile(r"\b(taiwan|taipei|hsinchu)\b", re.I),
    "id": re.compile(r"\b(indonesia|jakarta|bali)\b", re.I),
    "my": re.compile(r"\b(malaysia|kuala\s+lumpur|penang)\b", re.I),
    "vn": re.compile(r"\b(vietnam|ho\s+chi\s+minh|hanoi)\b", re.I),
    "th": re.compile(r"\b(thailand|bangkok)\b", re.I),
    "ph": re.compile(r"\b(philippines|manila|cebu)\b", re.I),
    "remote": re.compile(r"\b(remote|worldwide|global|anywhere|distributed|virtual|work\s+from\s+home)\b", re.I)
}

# --- Location classification -------------------------------------------------------
#
# The previous implementation matched a hardcoded city list anywhere in the string and
# fell back to "remote". Measured against 46,795 live rows that was wrong in both
# directions, badly:
#
#   FALSE NEGATIVES - 32.8% of all jobs landed in "remote", most of them on-site US
#   roles whose city simply wasn't on the list: 'Hawthorne, CA' (800 rows), 'Bastrop, TX'
#   (622), 'Redmond, WA' (468), 'Starbase, TX' (392). There were no US state codes at all.
#
#   FALSE POSITIVES - bare city names are ambiguous and the first dict entry won:
#   'Cambridge, MA' -> uk, 'Birmingham, AL' -> uk, 'Manchester, NH' -> uk,
#   'Dublin, OH' -> ie, 'Sydney, Nova Scotia' -> au, and 'La Defense, France' -> us
#   because the US pattern contained the bare token "la".
#
# Both matter to a job seeker filtering by market: they lose real matches *and* get shown
# roles on the wrong continent.
#
# The rewrite reads a location the way it is actually written - most specific signal
# first - and, critically, distinguishes "we don't know" from "this is remote". Treating
# unknown as remote is what made a third of the index look location-free.

# US towns whose names are also country names, and which appear in real job feeds.
# Deliberately a short explicit list rather than a general rule — see the comment in
# classify_market_location_scope() for the 646-row misfire the general version caused.
# Only consulted when the very next token is a US state, so 'Mexico, DF' or
# 'Peru, Lima' are untouched.
US_TOWNS_NAMED_AFTER_COUNTRIES = {
    "holland", "jordan", "mexico", "chile", "lebanon", "peru", "china", "denmark",
    "norway", "poland", "cuba", "egypt", "sweden", "wales", "ghana", "malta",
}

US_STATE_CODES = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id", "il", "in",
    "ia", "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt", "ne", "nv",
    "nh", "nj", "nm", "ny", "nc", "nd", "oh", "ok", "or", "pa", "ri", "sc", "sd", "tn",
    "tx", "ut", "vt", "va", "wa", "wv", "wi", "wy", "dc",
}
US_STATE_NAMES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa",
    "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan",
    "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada",
    "new hampshire", "new jersey", "new mexico", "new york", "north carolina",
    "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania", "rhode island",
    "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "west virginia", "wisconsin", "wyoming",
    "district of columbia",
}

# Canadian provinces, so 'Sydney, Nova Scotia' and 'Ontario, ON' stop reading as Australia.
CA_PROVINCES = {
    "ab", "bc", "mb", "nb", "nl", "ns", "nt", "nu", "on", "pe", "qc", "sk", "yt",
    "alberta", "british columbia", "manitoba", "new brunswick", "newfoundland",
    "nova scotia", "ontario", "prince edward island", "quebec", "saskatchewan", "yukon",
}

# Country names / ISO-2 codes -> our market code. ISO-2 is included because several ATS
# feeds prefix the country ('CN,Shanghai-B49', 'RO,Iasi' are both real live values that
# used to classify as "remote").
COUNTRY_ALIASES = {
    "united states": "us", "usa": "us", "u.s.": "us", "u.s.a.": "us", "america": "us", "us": "us",
    "india": "india", "bharat": "india", "in": "india",
    "united kingdom": "uk", "great britain": "uk", "england": "uk", "scotland": "uk",
    "wales": "uk", "northern ireland": "uk", "gb": "uk", "uk": "uk",
    "canada": "ca", "germany": "de", "deutschland": "de", "france": "fr", "japan": "jp",
    "australia": "au", "singapore": "sg", "switzerland": "ch", "netherlands": "nl",
    "holland": "nl", "sweden": "se", "south korea": "kr", "korea": "kr",
    "united arab emirates": "ae", "uae": "ae", "saudi arabia": "sa", "brazil": "br",
    "brasil": "br", "mexico": "mx", "spain": "es", "españa": "es", "italy": "it",
    "italia": "it", "ireland": "ie", "poland": "pl", "polska": "pl", "israel": "il",
    "denmark": "dk", "norway": "no", "finland": "fi", "austria": "at", "belgium": "be",
    "portugal": "pt", "new zealand": "nz", "south africa": "za", "taiwan": "tw",
    "indonesia": "id", "malaysia": "my", "vietnam": "vn", "viet nam": "vn",
    "thailand": "th", "philippines": "ph",
    # Countries the old list simply didn't have.
    "china": "cn", "cn": "cn", "prc": "cn",
    "hong kong": "hk", "hk": "hk", "hongkong": "hk",
    "romania": "ro", "ro": "ro", "czech republic": "cz", "czechia": "cz", "cz": "cz",
    "hungary": "hu", "greece": "gr", "turkey": "tr", "türkiye": "tr",
    "nigeria": "ng", "kenya": "ke", "egypt": "eg", "argentina": "ar", "chile": "cl",
    "colombia": "co", "peru": "pe", "pakistan": "pk", "bangladesh": "bd",
    "sri lanka": "lk", "ukraine": "ua", "russia": "ru", "luxembourg": "lu",
    "iceland": "is", "estonia": "ee", "latvia": "lv", "lithuania": "lt",
    "slovakia": "sk", "slovenia": "si", "croatia": "hr", "bulgaria": "bg",
    "serbia": "rs", "morocco": "ma", "tunisia": "tn", "qatar": "qa", "kuwait": "kw",
    "bahrain": "bh", "oman": "om", "jordan": "jo",
    "armenia": "am", "georgia country": "ge", "azerbaijan": "az", "kazakhstan": "kz",
    "uzbekistan": "uz", "belarus": "by", "moldova": "md", "cyprus": "cy", "malta": "mt",
    "ghana": "gh", "ethiopia": "et", "tanzania": "tz", "uganda": "ug", "rwanda": "rw",
    "senegal": "sn", "ivory coast": "ci", "algeria": "dz", "ecuador": "ec",
    "uruguay": "uy", "paraguay": "py", "bolivia": "bo", "costa rica": "cr",
    "panama": "pa", "guatemala": "gt", "dominican republic": "do", "puerto rico": "pr",
    "nepal": "np", "myanmar": "mm", "cambodia": "kh", "laos": "la country",
    "mongolia": "mn", "brunei": "bn", "macau": "mo", "macao": "mo",
    # Two-letter forms for the codes already used above.
    "ca": "ca", "de": "de", "fr": "fr", "jp": "jp", "au": "au", "sg": "sg", "ch": "ch",
    "nl": "nl", "se": "se", "kr": "kr", "ae": "ae", "sa": "sa", "br": "br", "mx": "mx",
    "es": "es", "it": "it", "ie": "ie", "pl": "pl", "il": "il", "dk": "dk", "no": "no",
    "fi": "fi", "at": "at", "be": "be", "pt": "pt", "nz": "nz", "za": "za", "tw": "tw",
    "id": "id", "my": "my", "vn": "vn", "th": "th", "ph": "ph",
}

# Only genuinely unambiguous cities. Anything that also names a US/other town
# (Cambridge, Birmingham, Manchester, Dublin, Sydney, Perth, Ontario) is deliberately
# absent — those need a state/country qualifier to be safe, and guessing them wrong is
# exactly the bug being fixed here.
UNAMBIGUOUS_CITIES = {
    "bengaluru": "india", "bangalore": "india", "hyderabad": "india", "mumbai": "india",
    "chennai": "india", "kolkata": "india", "gurugram": "india", "gurgaon": "india",
    "noida": "india", "ahmedabad": "india", "pune": "india", "new delhi": "india",
    "san francisco": "us", "new york city": "us", "nyc": "us", "los angeles": "us",
    "san jose": "us", "sunnyvale": "us", "santa clara": "us", "palo alto": "us",
    "mountain view": "us", "seattle": "us", "redmond": "us", "hawthorne": "us",
    "cupertino": "us", "menlo park": "us", "chicago": "us", "philadelphia": "us",
    "phoenix": "us", "houston": "us", "atlanta": "us", "denver": "us", "austin": "us",
    "dallas": "us", "boston": "us", "brooklyn": "us",
    "london": "uk", "edinburgh": "uk", "glasgow": "uk", "leeds": "uk", "bristol": "uk",
    "toronto": "ca", "vancouver": "ca", "montreal": "ca", "ottawa": "ca", "calgary": "ca",
    "berlin": "de", "munich": "de", "münchen": "de", "frankfurt": "de", "hamburg": "de",
    "stuttgart": "de", "cologne": "de", "köln": "de",
    "paris": "fr", "lyon": "fr", "toulouse": "fr", "marseille": "fr",
    "tokyo": "jp", "osaka": "jp", "kyoto": "jp", "yokohama": "jp",
    "sydney": "au", "melbourne": "au", "brisbane": "au", "canberra": "au",
    "zurich": "ch", "zürich": "ch", "geneva": "ch", "basel": "ch", "lausanne": "ch",
    "amsterdam": "nl", "rotterdam": "nl", "eindhoven": "nl", "utrecht": "nl",
    "stockholm": "se", "gothenburg": "se", "seoul": "kr", "busan": "kr",
    "dubai": "ae", "abu dhabi": "ae", "riyadh": "sa", "jeddah": "sa",
    "sao paulo": "br", "são paulo": "br", "rio de janeiro": "br",
    "mexico city": "mx", "guadalajara": "mx", "monterrey": "mx",
    "madrid": "es", "barcelona": "es", "milan": "it", "rome": "it", "turin": "it",
    "warsaw": "pl", "krakow": "pl", "kraków": "pl", "wroclaw": "pl",
    "tel aviv": "il", "jerusalem": "il", "haifa": "il",
    "copenhagen": "dk", "oslo": "no", "helsinki": "fi", "vienna": "at", "wien": "at",
    "brussels": "be", "lisbon": "pt", "porto": "pt", "auckland": "nz",
    "wellington": "nz", "johannesburg": "za", "cape town": "za",
    "taipei": "tw", "hsinchu": "tw", "jakarta": "id", "kuala lumpur": "my",
    "penang": "my", "ho chi minh": "vn", "hanoi": "vn", "bangkok": "th",
    "manila": "ph", "cebu": "ph", "shanghai": "cn", "beijing": "cn", "shenzhen": "cn",
    "guangzhou": "cn", "bucharest": "ro", "cluj": "ro", "iasi": "ro", "prague": "cz",
    "budapest": "hu", "athens": "gr", "istanbul": "tr", "dublin": "ie",
    "miami": "us", "san diego": "us", "portland": "us", "minneapolis": "us",
    "detroit": "us", "pittsburgh": "us", "raleigh": "us", "charlotte": "us",
    "nashville": "us", "salt lake city": "us", "san antonio": "us", "sacramento": "us",
    "bellevue": "us", "irvine": "us", "santa monica": "us", "boulder": "us",
    "ann arbor": "us", "cambridge ma": "us", "sf": "us", "bay area": "us",
    "yishun": "sg", "chennai": "india", "coimbatore": "india", "trivandrum": "india",
    "thiruvananthapuram": "india", "kochi": "india", "indore": "india", "jaipur": "india",
    "chandigarh": "india", "bhubaneswar": "india", "vizag": "india", "nagpur": "india",
    "manchester uk": "uk", "birmingham uk": "uk", "reading": "uk", "belfast": "uk",
    "dusseldorf": "de", "düsseldorf": "de", "leipzig": "de", "dresden": "de",
    "nuremberg": "de", "karlsruhe": "de", "dortmund": "de",
    "grenoble": "fr", "nantes": "fr", "lille": "fr", "bordeaux": "fr", "nice": "fr",
    "shenyang": "cn", "chengdu": "cn", "hangzhou": "cn", "wuhan": "cn", "xian": "cn",
    "suzhou": "cn", "nanjing": "cn", "tianjin": "cn",
}

# Multi-market regions. Not one country, but not "unknown" either — telling a user we
# don't know where a job is when the posting said "EMEA" throws away real information.
REGION_HINTS = re.compile(
    r"\b(emea|apac|apj|latam|anz|nordics?|benelux|dach|mena|"
    r"asia|europe|africa|americas|middle\s+east|worldwide|global)\b", re.IGNORECASE)

_REMOTE_RE = re.compile(
    r"\b(remote|fully[\s-]remote|work\s+from\s+home|wfh|anywhere|home[\s-]based|"
    r"distributed|virtual|telecommute)\b", re.IGNORECASE)
# "2 Locations" / "Multiple Locations" / "Various" say a job spans places, not that it is
# remote. They were 800+ rows filed as remote.
_MULTI_RE = re.compile(r"\b(\d+\s+locations|multiple\s+locations|various\s+locations|multiple|various)\b",
                       re.IGNORECASE)


def _norm_token(tok: str) -> str:
    return re.sub(r"[^a-z\s\.]", "", tok.strip().lower()).strip()


def classify_market_location_scope(location_str: str) -> str:
    """Market code for a scraped location string.

    Returns an ISO-ish country code ('us', 'india', 'uk', 'de', 'cn', ...), 'remote' for
    a genuinely location-free role, or **'unspecified'** when the location is missing or
    unrecognised. That last value is the important one: it used to be 'remote', which told
    every remote-seeking user that a third of the index was remote when most of it was
    on-site work whose city we simply failed to parse.

    Signals are read most-specific-first, because a bare city name is ambiguous
    ('Cambridge' is in both England and Massachusetts) and guessing is what produced the
    false positives this replaces.
    """
    if not location_str or not location_str.strip():
        return "unspecified"

    raw = location_str.strip()
    low = raw.lower()

    # Split on the separators ATS feeds actually use — including bare hyphens, which
    # Workday-style feeds use as the *primary* separator
    # ('USA-Colorado-Fort Collins-4380 Ziegler Road', 'Singapore-Yishun').
    parts = [p for p in re.split(r"[,/|;•·\n-]+", raw) if p.strip()]
    toks = [_norm_token(p) for p in parts]
    toks = [t for t in toks if t]
    # Some feeds omit the comma before the country ('San Mateo, CA United States'), so a
    # segment can hold both a state and a country. Add the trailing 1-3 word suffixes of
    # each segment as candidate tokens; they are only ever *matched* against known
    # country names, so this widens recall without inventing matches.
    # Keep the real comma-separated segments separately: the widened suffix tokens below
    # are appended to the end of `toks`, so index adjacency in the combined list does not
    # mean adjacency in the address. ('Tijuana, Baja California, Mexico' widens to include
    # 'california', and reading that as the token after 'mexico' filed a Mexican job as US.)
    seg_toks = list(toks)
    for t in list(toks):
        words = t.split()
        for n in (2, 3):
            if len(words) > n:
                toks.append(" ".join(words[-n:]))
        if len(words) > 1:
            toks.append(words[-1])

    # 1. An explicit country anywhere in the string is the strongest signal. Checked over
    #    whole comma-separated segments only, so the "la" in "La Defense" can't match
    #    Louisiana and "in" inside a sentence can't match India.
    #
    #    Two-letter codes that are *both* a country and a US state (CA, IN, DE, GA, ID,
    #    IL, CO, AL, MD, MT, ...) are resolved by position, which is how these strings are
    #    actually written: ATS feeds that emit an ISO country put it first
    #    ('CN,Shanghai', 'MY,Penang', 'US,CA,San Jose'), while a US address puts the state
    #    after the city ('Hawthorne, CA'). Without this, every Californian job read as
    #    Canadian.
    #    A handful of US towns are named after countries ('Holland, MI', 'Jordan, MN',
    #    'Mexico, MO', 'Chile, NY'), and those were classified as the country — measured
    #    in production, 'Holland, MI, US, 49424' showed up under the EU location filter.
    #    Such a name is treated as a city only when the *immediately following* token is a
    #    US state qualifier.
    #
    #    The obvious general rule — "any country name before any US state token is a city"
    #    — was tried and reverted: measured against the live index it changed 646 rows and
    #    most of the changes were wrong. 328 Indian offices became US because the address
    #    carried a floor number ('India, Hyderabad, ... SEZ-1 ... FL 7,8' -> 'FL' reads as
    #    Florida), 'USA - New York - Malta' became Malta, 'US, New Mexico, Albuquerque'
    #    became Mexico (the suffix-token widening above emits 'mexico' from 'new mexico'),
    #    and 'Brazil, PA, Juruti' became US because Pará shares an abbreviation with
    #    Pennsylvania. An explicit list cannot misfire that way.
    for idx, t in enumerate(toks):
        if t in COUNTRY_ALIASES:
            if len(t) == 2 and t in US_STATE_CODES and idx > 0:
                continue  # 'Hawthorne, CA' -> California, not Canada
            nxt = seg_toks[idx + 1] if idx + 1 < len(seg_toks) else None
            if (t in US_TOWNS_NAMED_AFTER_COUNTRIES and idx < len(seg_toks) and nxt
                    and (nxt in US_STATE_CODES or nxt in US_STATE_NAMES)):
                continue  # 'Holland, MI' -> Michigan; step 2 resolves it to 'us'
            return COUNTRY_ALIASES[t]

    # 2. A US state or Canadian province qualifier ('Hawthorne, CA', 'Sydney, Nova Scotia').
    #    This is what makes the huge on-site-US population classify correctly.
    #    US states are checked across *all* tokens before provinces, not interleaved:
    #    'Ontario, CA' is Ontario, California (a real city, and the standard US address
    #    form) — Canada would be written 'Ontario, Canada'. Interleaving let the province
    #    name "ontario" win before the state code "ca" was ever seen.
    if any(t in US_STATE_CODES or t in US_STATE_NAMES for t in toks):
        return "us"
    if any(t in CA_PROVINCES for t in toks):
        return "ca"

    # 3. Genuinely remote, stated as such.
    if _REMOTE_RE.search(low):
        return "remote"

    # 4. An unambiguous city, only where it cannot mean somewhere else.
    for t in toks:
        if t in UNAMBIGUOUS_CITIES:
            return UNAMBIGUOUS_CITIES[t]
    for city, code in UNAMBIGUOUS_CITIES.items():
        if re.search(rf"\b{re.escape(city)}\b", low):
            return code

    # 5. "3 Locations", "EMEA", "APAC": real and multi-market, but not remote and not one
    #    country. Reporting these as unknown would discard information the posting gave us.
    if _MULTI_RE.search(low) or REGION_HINTS.search(low):
        return "multiple"

    return "unspecified"


SECTOR_DOMAINS = [
    {"id": "tech", "name": "Technology, AI & Systems"},
    {"id": "finance", "name": "Quant Finance, HFT, PE & Investment Banking"},
    {"id": "life_sciences", "name": "Medical, Life Sciences & Pharma"},
    {"id": "law_policy", "name": "Law, Public Policy & Compliance"},
    {"id": "design_media", "name": "UI/UX Design, Creative & Media"},
    {"id": "consulting", "name": "Management Consulting & Strategy"},
    {"id": "operations", "name": "Supply Chain, Logistics & Operations"},
    {"id": "business", "name": "Business, Growth, Product & Sales"}
]

def get_all_supported_domains() -> List[Dict[str, str]]:
    return SECTOR_DOMAINS
