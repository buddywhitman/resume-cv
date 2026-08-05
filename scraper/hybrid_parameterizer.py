import os
import re
import json
import urllib.request
import urllib.parse
from typing import Dict, Any, Tuple

# PROVDIED ZERO-COST API KEYS FOR LOW-CONFIDENCE FALLBACK
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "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")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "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")

# DETERMINISTIC REGEX PATTERNS
DOMAINS = {
    "finance": re.compile(r"\b(quant|quantitative|trader|trading|hft|derivatives|portfolio|equity\s+research|fixed\s+income|investment\s+banking|m&a|valuation|market\s+maker)\b", re.I),
    "life_sciences": re.compile(r"\b(bioinformatics|computational\s+biology|genomics|clinical|medical|pharma|biotech|drug\s+discovery|biostatistician|microbiology)\b", re.I),
    "law_policy": re.compile(r"\b(legal|paralegal|law|public\s+policy|legislative|regulatory|compliance|counsel|patent)\b", re.I),
    "design_media": re.compile(r"\b(ui/ux|ux|product\s+design|visual\s+design|graphic\s+design|motion\s+design|animator|copywriter|video\s+producer|3d\s+artist)\b", re.I),
    "consulting": re.compile(r"\b(management\s+consulting|strategy|corporate\s+strategy|advisory|engagement\s+manager|restructuring)\b", re.I),
    "operations": re.compile(r"\b(supply\s+chain|logistics|procurement|inventory|fulfillment|manufacturing\s+engineering|plant\s+operations|qa/qc)\b", re.I),
    "business": re.compile(r"\b(growth|business\s+ops|product\s+marketing|account\s+executive|bdr|sdr|revops|sales\s+engineering)\b", re.I),
    "tech": re.compile(r"\b(software|swe|sde|systems|embedded|firmware|backend|frontend|fullstack|ml|ai|data|compiler|kernel|infrastructure|devops|cloud|security|fpga|hdl|robotics|engineer|developer)\b", re.I)
}

EXP_LEVELS = {
    "internship": re.compile(r"\b(intern|internship|co-op|placement|trainee|apprentice|summer)\b", re.I),
    "senior": re.compile(r"\b(senior|staff|principal|lead|director|manager|vp|head\s+of|chief|managing\s+director)\b", re.I),
    "mid": re.compile(r"\b(mid|level\s*2|level\s*ii|sde\s*2|swe\s*ii|3-5\s*years?)\b", re.I),
    "junior": re.compile(r"\b(junior|entry|associate|graduate|1-2\s*years?|0-2\s*years?)\b", re.I),
}

LOCATIONS = {
    "india": re.compile(r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|noida|gurugram|gurgaon|delhi)\b", re.I),
    "us": re.compile(r"\b(us|usa|united\s+states|san\s+francisco|new\s+york|austin|seattle|boston|chicago|california)\b", re.I),
    "uk": re.compile(r"\b(uk|united\s+kingdom|london|cambridge|edinburgh|manchester)\b", re.I),
    "sg": re.compile(r"\b(singapore|sg)\b", re.I),
    "eu": re.compile(r"\b(germany|france|netherlands|switzerland|berlin|munich|paris|amsterdam|zurich|stockholm)\b", re.I),
    "remote": re.compile(r"\b(remote|worldwide|global|anywhere|distributed)\b", re.I)
}

def parameterize_job_fast(title: str, location: str, description: str = "") -> Tuple[Dict[str, str], float]:
    text = f"{title} {location} {description}".lower()

    # Domain Classification
    p_domain = None
    for dom_id, pat in DOMAINS.items():
        if pat.search(text):
            p_domain = dom_id
            break
    if not p_domain:
        p_domain = "tech"

    # Exp Level Classification
    e_level = None
    for exp_id, pat in EXP_LEVELS.items():
        if pat.search(title):
            e_level = exp_id
            break
    if not e_level:
        e_level = "new_grad"

    # Location Classification
    m_loc = None
    for loc_id, pat in LOCATIONS.items():
        if pat.search(location):
            m_loc = loc_id
            break
    if not m_loc:
        m_loc = "remote"

    # Compute confidence score
    confidence = 0.95 if (p_domain != "tech" or EXP_LEVELS["internship"].search(title) or EXP_LEVELS["senior"].search(title)) else 0.65

    return {
        "domain": p_domain,
        "exp_level": e_level,
        "location_scope": m_loc
    }, confidence


def parameterize_job_llm_fallback(title: str, location: str) -> Dict[str, str]:
    """Uses Groq LLaMA3-8B zero-cost API fallback for low-confidence postings."""
    prompt = f"Classify job title '{title}' in '{location}' into JSON with keys: 'domain' (tech/finance/life_sciences/law_policy/design_media/consulting/operations/business), 'exp_level' (internship/new_grad/junior/mid/senior), 'location_scope' (india/us/uk/sg/eu/remote). Return raw JSON only."
    
    try:
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json"
            },
            data=json.dumps({
                "model": "llama3-8b-8192",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "response_format": {"type": "json_object"}
            }).encode("utf-8")
        )
        res = urllib.request.urlopen(req, timeout=5)
        res_json = json.loads(res.read().decode("utf-8"))
        content = json.loads(res_json["choices"][0]["message"]["content"])
        return content
    except Exception:
        # Fallback default
        return {"domain": "tech", "exp_level": "new_grad", "location_scope": "remote"}


def parameterize_job(title: str, location: str, description: str = "") -> Dict[str, str]:
    tags, conf = parameterize_job_fast(title, location, description)
    if conf < 0.70:
        llm_tags = parameterize_job_llm_fallback(title, location)
        return llm_tags
    return tags
