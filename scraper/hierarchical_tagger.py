import re
from typing import Dict, Any, List, Tuple

# ---------------------------------------------------------------------------
# HIERARCHICAL PROGRESSIVE TAGGING & PARAMETERIZATION ENGINE
# ---------------------------------------------------------------------------

PRIMARY_DOMAINS = {
    "finance": re.compile(r"\b(quant|quantitative|trader|trading|hft|derivatives|portfolio|equity\s+research|fixed\s+income|investment\s+banking|m&a|valuation|market\s+maker|hedge\s+fund|finance|financial|accounting|accountant|audit|auditor|tax|treasury|controller|banking|banker|risk|underwriter|credit|actuary)\b", re.I),
    "life_sciences": re.compile(r"\b(bioinformatics|computational\s+biology|genomics|clinical|medical|pharma|pharmaceutical|biotech|drug\s+discovery|biostatistician|microbiology|chemistry|chemist|biologist|laboratory|lab\s+technician|regulatory\s+affairs|healthcare)\b", re.I),
    "law_policy": re.compile(r"\b(legal|paralegal|law|public\s+policy|legislative|regulatory|compliance|counsel|patent|attorney|litigation|contracts|privacy|ethics)\b", re.I),
    "design_media": re.compile(r"\b(ui/ux|ux|product\s+design|visual\s+design|graphic\s+design|motion\s+design|animator|copywriter|video\s+producer|3d\s+artist|designer|creative|content|brand|art\s+director)\b", re.I),
    "consulting": re.compile(r"\b(management\s+consulting|strategy|corporate\s+strategy|advisory|engagement\s+manager|restructuring|consultant|consulting|transformation|business\s+analyst)\b", re.I),
    "operations": re.compile(r"\b(supply\s+chain|logistics|procurement|inventory|fulfillment|manufacturing|plant\s+operations|qa/qc|facility|facilities|buyer|warehouse|operations|ops|ehs|quality\s+assurance)\b", re.I),
    "business": re.compile(r"\b(growth|business\s+ops|product\s+marketing|account\s+executive|bdr|sdr|revops|sales|account\s+manager|commercial|customer\s+success|business\s+development|product\s+manager)\b", re.I),
    "tech": re.compile(r"\b(software|swe|sde|systems|embedded|firmware|backend|frontend|fullstack|ml|ai|data\s+engineer|data\s+science|compiler|kernel|infrastructure|devops|cloud|security|fpga|hdl|robotics|developer|programmer|cybersecurity|it\s+support)\b", re.I)
}

EXP_LEVELS = {
    "internship": re.compile(r"\b(intern|internship|co-op|placement|trainee|apprentice|summer)\b", re.I),
    "lead_exec": re.compile(r"\b(vp|vice\s+president|director|head\s+of|chief|managing\s+director|partner|principal)\b", re.I),
    "senior": re.compile(r"\b(senior|staff|lead|5\+?\s*years?|6\+?\s*years?|7\+?\s*years?)\b", re.I),
    "mid": re.compile(r"\b(mid|level\s*2|level\s*ii|sde\s*2|swe\s*ii|3-5\s*years?)\b", re.I),
    "junior": re.compile(r"\b(junior|entry|associate|graduate|1-2\s*years?|0-2\s*years?)\b", re.I),
}

WORK_ARRANGEMENTS = {
    "remote": re.compile(r"\b(remote|work\s+from\s+home|wfh|anywhere|virtual)\b", re.I),
    "hybrid": re.compile(r"\b(hybrid|flexible|partial\s+remote)\b", re.I),
    "on_site": re.compile(r"\b(on-site|onsite|in-office|office-based)\b", re.I),
}

MARKET_SCOPES = {
    "india_local": re.compile(r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|noida|gurugram|gurgaon|delhi)\b", re.I),
    "us_local": re.compile(r"\b(us|usa|united\s+states|san\s+francisco|new\s+york|austin|seattle|boston|chicago|california)\b", re.I),
    "uk_local": re.compile(r"\b(uk|united\s+kingdom|london|cambridge|edinburgh|manchester)\b", re.I),
    "sg_local": re.compile(r"\b(singapore|sg)\b", re.I),
    "eu_local": re.compile(r"\b(germany|france|netherlands|switzerland|berlin|munich|paris|amsterdam|zurich|stockholm)\b", re.I),
    "global_remote": re.compile(r"\b(remote|worldwide|global|anywhere|distributed)\b", re.I)
}

TECH_KEYWORDS = {
    "python": re.compile(r"\bpython\b", re.I),
    "pytorch": re.compile(r"\bpytorch\b", re.I),
    "cuda": re.compile(r"\bcuda\b", re.I),
    "rust": re.compile(r"\brust\b", re.I),
    "cpp": re.compile(r"\b(c\+\+|cpp)\b", re.I),
    "fpga": re.compile(r"\bfpga\b", re.I),
    "react": re.compile(r"\breact\b", re.I),
    "aws": re.compile(r"\baws\b", re.I),
    "kubernetes": re.compile(r"\b(k8s|kubernetes)\b", re.I),
    "llm": re.compile(r"\b(llm|transformer|gpt|rag)\b", re.I),
}

VISA_KEYWORDS = re.compile(r"\b(visa\s+sponsorship|h1b|h-1b|work\s+permit|visa\s+transfer|opt|stem\s+opt)\b", re.I)
RELOCATION_KEYWORDS = re.compile(r"\b(relocation\s+assistance|relocation\s+package|relocation\s+provided|relocation\s+supported)\b", re.I)
SALARY_PATTERN = re.compile(r"(\$|₹|£|€)\s*\d+[\d,.]*\s*(k|k\/year|l|lakhs?|lac|pa|yr|year)?\s*(-|to)?\s*(\$|₹|£|€)?\s*\d+[\d,.]*\s*(k|k\/year|l|lakhs?|lac|pa|yr|year)?", re.I)

def tag_job_hierarchical(title: str, location: str = "", description: str = "") -> Dict[str, Any]:
    text = f"{title} {location} {description}".lower()
    matched_signals = 0

    # 1. Primary Domain
    p_domain = "business"
    for d_id, pat in PRIMARY_DOMAINS.items():
        if pat.search(text):
            p_domain = d_id
            matched_signals += 1
            break

    # 2. Experience Level
    e_level = "new_grad"
    for e_id, pat in EXP_LEVELS.items():
        if pat.search(title):
            e_level = e_id
            matched_signals += 1
            break

    # 3. Work Arrangement
    w_arr = "on_site"
    for w_id, pat in WORK_ARRANGEMENTS.items():
        if pat.search(text):
            w_arr = w_id
            matched_signals += 1
            break

    # 4. Market Scope
    m_scope = "global_remote" if "remote" in text else "us_local"
    for m_id, pat in MARKET_SCOPES.items():
        if pat.search(location):
            m_scope = m_id
            matched_signals += 1
            break

    # 5. Tech Stack Extraction
    tech_stack = [t for t, pat in TECH_KEYWORDS.items() if pat.search(text)]
    if tech_stack:
        matched_signals += len(tech_stack)

    # 6. Visa & Relocation Signals
    visa_supported = bool(VISA_KEYWORDS.search(text))
    relocation_supported = bool(RELOCATION_KEYWORDS.search(text))

    # 7. Compensation Salary Matcher
    sal_match = SALARY_PATTERN.search(f"{title} {description}")
    comp_str = sal_match.group(0) if sal_match else ""

    # 8. Confidence Score Computation
    confidence = min(1.0, round(0.50 + (matched_signals * 0.10), 2))

    return {
        "primary_domain": p_domain,
        "exp_level": e_level,
        "work_arrangement": w_arr,
        "market_scope": m_scope,
        "tech_stack": tech_stack,
        "visa_supported": visa_supported,
        "relocation_supported": relocation_supported,
        "compensation": comp_str,
        "confidence_score": confidence
    }
