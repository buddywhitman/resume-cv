import re
from typing import Dict, Any, Tuple, List

# ---------------------------------------------------------------------------
# UNIVERSAL OFF-CAMPUS PLUGGABLE SECTOR ADAPTERS ENGINE
# ---------------------------------------------------------------------------

SENIOR_EXCLUDES = re.compile(
    r"\b("
    r"senior|staff|principal|lead|director|manager|vp|vice\s+president|head\s+of|chief|"
    r"managing\s+director|partner|global\s+head|10\+?\s*years?|8\+?\s*years?|executive"
    r")\b",
    re.IGNORECASE,
)

INTERN_KEYWORDS = re.compile(r"\b(intern|internship|co-op|placement|trainee|apprentice|summer|fellow)\b", re.IGNORECASE)
FOUNDING_KEYWORDS = re.compile(r"\b(founding)\b", re.IGNORECASE)


# Domain-specific priority keyword matchers
DOMAIN_MATCHERS = {
    "finance": re.compile(r"\b(quant|quantitative|trader|trading|hft|derivatives|portfolio|equity\s+research|fixed\s+income|investment\s+banking|m&a|valuation|market\s+maker|finance|financial|accounting|accountant|audit|auditor|tax|treasury|controller|banking|banker|risk|underwriter|credit|actuary)\b", re.IGNORECASE),
    "life_sciences": re.compile(r"\b(bioinformatics|computational\s+biology|genomics|clinical|medical|pharma|pharmaceutical|biotech|drug\s+discovery|biostatistician|microbiology|chemistry|chemist|biologist|laboratory|lab\s+technician|regulatory\s+affairs|healthcare)\b", re.IGNORECASE),
    "law_policy": re.compile(r"\b(legal|paralegal|law|public\s+policy|legislative|regulatory|compliance|counsel|patent|attorney|litigation|contracts|privacy|ethics)\b", re.IGNORECASE),
    "design_media": re.compile(r"\b(ui/ux|ux|product\s+design|visual\s+design|graphic\s+design|motion\s+design|animator|copywriter|video\s+producer|3d\s+artist|designer|creative|content|brand|art\s+director)\b", re.IGNORECASE),
    "consulting": re.compile(r"\b(management\s+consulting|strategy|corporate\s+strategy|advisory|engagement\s+manager|restructuring|consultant|consulting|transformation|business\s+analyst)\b", re.IGNORECASE),
    "operations": re.compile(r"\b(supply\s+chain|logistics|procurement|inventory|fulfillment|manufacturing|plant\s+operations|qa/qc|facility|facilities|buyer|warehouse|operations|ops|ehs|quality\s+assurance)\b", re.IGNORECASE),
    "business": re.compile(r"\b(growth|business\s+ops|product\s+marketing|account\s+executive|bdr|sdr|revops|sales|account\s+manager|commercial|customer\s+success|business\s+development|product\s+manager)\b", re.IGNORECASE),
    "tech": re.compile(r"\b(software|swe|sde|systems|embedded|firmware|backend|frontend|fullstack|ml|ai|data\s+engineer|data\s+science|compiler|kernel|infrastructure|devops|cloud|security|fpga|hdl|robotics|developer|programmer|cybersecurity|it\s+support)\b", re.IGNORECASE),
}

def classify_primary_domain(title: str, description: str = "") -> str:
    """Classifies a job title into a SINGLE primary domain with accurate non-tech detection."""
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


# Comprehensive Multi-Market Location Scope Classification
INDIA_LOC_RE = re.compile(r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|noida|gurugram|gurgaon|delhi|ncr|kolkata|ahmedabad|gift\s+city)\b", re.IGNORECASE)
US_LOC_RE = re.compile(r"\b(us|usa|united\s+states|san\s+francisco|sf|new\s+york|nyc|austin|seattle|boston|chicago|los\s+angeles|la|san\s+jose|sunnyvale|santa\s+clara|palo\s+alto|mountain\s+view|atlanta|dallas|denver|california|texas|washington|massachusetts|virginia|georgia|florida)\b", re.IGNORECASE)
UK_LOC_RE = re.compile(r"\b(uk|united\s+kingdom|london|cambridge|oxford|edinburgh|manchester|bristol|birmingham|leeds|glasgow|great\s+britain|england|scotland)\b", re.IGNORECASE)
SG_LOC_RE = re.compile(r"\b(singapore|sg|apac)\b", re.IGNORECASE)
EU_LOC_RE = re.compile(r"\b(germany|france|netherlands|switzerland|sweden|denmark|norway|finland|ireland|dublin|spain|madrid|barcelona|italy|milan|poland|warsaw|austria|vienna|belgium|brussels|berlin|munich|frankfurt|hamburg|paris|amsterdam|zurich|geneva|stockholm|copenhagen|oslo|helsinki|europe|emea)\b", re.IGNORECASE)
REMOTE_LOC_RE = re.compile(r"\b(remote|worldwide|global|anywhere|distributed|virtual|work\s+from\s+home)\b", re.IGNORECASE)

def classify_market_location_scope(location_str: str) -> str:
    """
    Classifies location into specific market scopes:
    'india', 'us', 'uk', 'sg', 'eu', 'remote'
    """
    if not location_str:
        return "remote"

    loc = location_str.lower()
    if INDIA_LOC_RE.search(loc):
        return "india"
    if US_LOC_RE.search(loc):
        return "us"
    if UK_LOC_RE.search(loc):
        return "uk"
    if SG_LOC_RE.search(loc):
        return "sg"
    if EU_LOC_RE.search(loc):
        return "eu"
    if REMOTE_LOC_RE.search(loc):
        return "remote"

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
