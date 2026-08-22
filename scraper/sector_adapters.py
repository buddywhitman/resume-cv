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

def classify_market_location_scope(location_str: str) -> str:
    """
    Classifies location into specific market scopes for top 100 global economies:
    'us', 'india', 'uk', 'ca', 'de', 'fr', 'jp', 'au', 'sg', 'ch', 'nl', 'se', 'kr', 'ae', 'sa', 'br', 'mx', 'es', 'it', 'ie', 'pl', 'il', 'remote', etc.
    """
    if not location_str:
        return "remote"

    loc = location_str.lower()
    for code, pat in TOP_100_COUNTRY_MATCHERS.items():
        if pat.search(loc):
            return code

    return "remote" # Default fallback for international/global roles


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
