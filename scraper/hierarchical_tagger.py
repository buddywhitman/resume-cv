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
    "tech": re.compile(r"\b(software|swe|sde|systems|embedded|firmware|backend|frontend|fullstack|ml|ai|data\s+engineer|data\s+science|compiler|kernel|infrastructure|devops|cloud|security|fpga|hdl|robotics|developer|programmer|cybersecurity|it\s+support)\b", re.I),
    "hardware_engineering": re.compile(r"\b(hardware|electrical|mechanical|mechatronics|aerospace|civil|structural|industrial|materials|chemical|petroleum)\b", re.I),
    "hr_people": re.compile(r"\b(hr|human\s+resources|recruiter|talent\s+acquisition|people\s+ops|training|learning\s+and\s+development)\b", re.I)
}

EXP_LEVELS = {
    "internship": re.compile(r"\b(intern|internship|co-op|placement|trainee|apprentice|summer)\b", re.I),
    "lead_exec": re.compile(r"\b(vp|vice\s+president|director|head\s+of|chief|managing\s+director|partner|principal)\b", re.I),
    "senior": re.compile(r"\b(senior|staff|lead|principal|architect)\b", re.I),
    "mid": re.compile(r"\b(mid|level\s*2|level\s*ii|sde\s*2|swe\s*ii)\b", re.I),
    "junior": re.compile(r"\b(junior|entry|associate|graduate)\b", re.I),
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
    "java": re.compile(r"\bjava\b", re.I),
    "go": re.compile(r"\b(go|golang)\b", re.I),
    "swift": re.compile(r"\bswift\b", re.I),
    "kotlin": re.compile(r"\bkotlin\b", re.I),
    "javascript": re.compile(r"\b(javascript|js|node\.js|nodejs)\b", re.I),
    "typescript": re.compile(r"\b(typescript|ts)\b", re.I),
    "fpga": re.compile(r"\bfpga\b", re.I),
    "react": re.compile(r"\breact\b", re.I),
    "vue": re.compile(r"\bvue\b", re.I),
    "angular": re.compile(r"\bangular\b", re.I),
    "aws": re.compile(r"\baws\b", re.I),
    "gcp": re.compile(r"\b(gcp|google\s+cloud)\b", re.I),
    "azure": re.compile(r"\bazure\b", re.I),
    "kubernetes": re.compile(r"\b(k8s|kubernetes)\b", re.I),
    "docker": re.compile(r"\bdocker\b", re.I),
    "llm": re.compile(r"\b(llm|transformer|gpt|rag|genai)\b", re.I),
    "sql": re.compile(r"\b(sql|postgres|mysql|postgresql)\b", re.I),
    "nosql": re.compile(r"\b(nosql|mongodb|cassandra)\b", re.I)
}

VISA_KEYWORDS = re.compile(r"\b(visa\s+sponsorship|h1b|h-1b|work\s+permit|visa\s+transfer|opt|stem\s+opt)\b", re.I)
NO_VISA_KEYWORDS = re.compile(r"\b(no\s+sponsorship|no\s+visa|must\s+be\s+a\s+citizen|us\s+citizen\s+only|us\s+citizens\s+only|c2c\s+not\s+allowed)\b", re.I)
RELOCATION_KEYWORDS = re.compile(r"\b(relocation\s+assistance|relocation\s+package|relocation\s+provided|relocation\s+supported)\b", re.I)
SALARY_PATTERN = re.compile(r"(\$|₹|£|€)\s*\d+[\d,.]*\s*(k|k\/year|l|lakhs?|lac|pa|yr|year)?\s*(-|to)?\s*(\$|₹|£|€)?\s*\d+[\d,.]*\s*(k|k\/year|l|lakhs?|lac|pa|yr|year)?", re.I)

# E.g. "3-5 years", "10+ years"
YOE_PATTERN = re.compile(r"\b(\d+)\s*(?:-|to)\s*(\d+)\s*(?:\+)?\s*years?(?:\s*of)?\s*experience\b|\b(\d+)(?:\+)?\s*years?(?:\s*of)?\s*experience\b", re.I)
# E.g. "Class of 2024", "2025 grad"
GRAD_YEAR_PATTERN = re.compile(r"\b(class\s*of|graduating\s*in|graduation\s*year|grad)\s*(202[3-8])\b|\b(202[3-8])\s*(grad|graduates?|class)\b", re.I)

def tag_job_hierarchical(title: str, location: str = "", description: str = "") -> Dict[str, Any]:
    text_title = title.lower()
    text_desc = description.lower()
    text_all = f"{title} {location} {description}".lower()
    matched_signals = 0

    # 1. Primary Domain (Scoring System)
    # Title hits get 10 points, description hits get 1 point
    domain_scores = {d_id: 0 for d_id in PRIMARY_DOMAINS.keys()}
    for d_id, pat in PRIMARY_DOMAINS.items():
        if pat.search(text_title):
            domain_scores[d_id] += 10
            matched_signals += 1
        
        # Count all matches in description
        desc_matches = len(pat.findall(text_desc))
        if desc_matches > 0:
            domain_scores[d_id] += desc_matches
            matched_signals += 1
            
    # Default fallback
    p_domain = "tech" 
    max_score = 0
    for d_id, score in domain_scores.items():
        if score > max_score:
            max_score = score
            p_domain = d_id
            
    # Add a fallback for business/operations if title contains general non-tech roles
    if max_score == 0:
        if re.search(r'\b(manager|specialist|associate|analyst|coordinator|admin|assistant)\b', text_title):
            p_domain = "business"
            
    # 2. Experience Level Classification
    e_level = "unspecified"
    
    # Check title first for strong signals
    for e_id, pat in EXP_LEVELS.items():
        if pat.search(text_title):
            e_level = e_id
            matched_signals += 1
            break
            
    # Extract Exact YOE
    yoe_match = YOE_PATTERN.search(text_all)
    yoe_min = None
    if yoe_match:
        if yoe_match.group(1): # "3-5 years"
            yoe_min = int(yoe_match.group(1))
        elif yoe_match.group(3): # "3+ years"
            yoe_min = int(yoe_match.group(3))
        
        # Override e_level if we found explicit YOE and title didn't specify intern/lead
        if e_level not in ["internship", "lead_exec"]:
            if yoe_min == 0:
                e_level = "new_grad"
            elif yoe_min <= 2:
                e_level = "junior"
            elif yoe_min <= 5:
                e_level = "mid"
            else:
                e_level = "senior"
    else:
        # Default fallback for unlabeled
        if e_level == "unspecified":
            e_level = "mid"
            yoe_min = 2
        elif e_level == "new_grad" or e_level == "junior":
            yoe_min = 0
        elif e_level == "senior" or e_level == "lead_exec":
            yoe_min = 5
        elif e_level == "internship":
            yoe_min = 0

    # Extract Grad Year
    grad_year = None
    grad_match = GRAD_YEAR_PATTERN.search(text_all)
    if grad_match:
        if grad_match.group(2):
            grad_year = int(grad_match.group(2))
        elif grad_match.group(3):
            grad_year = int(grad_match.group(3))

    # 3. Work Arrangement
    w_arr = "on_site"
    for w_id, pat in WORK_ARRANGEMENTS.items():
        if pat.search(text_all):
            w_arr = w_id
            matched_signals += 1
            break

    # 4. Market Scope
    m_scope = "global_remote" if w_arr == "remote" else "us_local"
    for m_id, pat in MARKET_SCOPES.items():
        if pat.search(location.lower()):
            m_scope = m_id
            matched_signals += 1
            break
        # Fallback to description if not found in location string
        if m_scope == "us_local" and pat.search(text_all):
            m_scope = m_id

    # 5. Tech Stack Extraction
    tech_stack = [t for t, pat in TECH_KEYWORDS.items() if pat.search(text_all)]
    if tech_stack:
        matched_signals += len(tech_stack)

    # 6. Visa & Relocation Signals
    visa_supported = bool(VISA_KEYWORDS.search(text_all))
    if NO_VISA_KEYWORDS.search(text_all):
        visa_supported = False
    
    relocation_supported = bool(RELOCATION_KEYWORDS.search(text_all))

    # 7. Compensation Salary Matcher
    sal_match = SALARY_PATTERN.search(text_all)
    comp_str = sal_match.group(0) if sal_match else ""

    # 8. Education Requirement
    EDU_PATTERNS = {
        "phd": re.compile(r"\b(phd|doctorate|dphil)\b", re.I),
        "md": re.compile(r"\b(md|do|doctor\s+of\s+medicine)\b", re.I),
        "jd": re.compile(r"\b(jd|juris\s+doctor|law\s+degree)\b", re.I),
        "masters": re.compile(r"\b(masters|ms|ma|mba|msc)\b", re.I),
        "bachelors": re.compile(r"\b(bachelors|bs|ba|btech|bsc)\b", re.I)
    }
    edu_req = "high_school"
    for edu_lvl, pat in EDU_PATTERNS.items():
        if pat.search(text_all):
            edu_req = edu_lvl
            break
            
    # 9. Clearance Requirement
    CLEARANCE_PATTERNS = {
        "ts_sci": re.compile(r"\b(ts/sci|top\s+secret/sci|sci)\b", re.I),
        "ts": re.compile(r"\b(top\s+secret|ts\s+clearance)\b", re.I),
        "secret": re.compile(r"\b(secret\s+clearance|security\s+clearance)\b", re.I)
    }
    clearance_req = "none"
    for clr_lvl, pat in CLEARANCE_PATTERNS.items():
        if pat.search(text_all):
            clearance_req = clr_lvl
            break

    # 10. Employment Type
    EMP_TYPE_PATTERNS = {
        "internship": re.compile(r"\b(internship|co-op)\b", re.I),
        "contract": re.compile(r"\b(contract|contractor|freelance|1099)\b", re.I)
    }
    emp_type = "full-time"
    for et_lvl, pat in EMP_TYPE_PATTERNS.items():
        if pat.search(text_all):
            emp_type = et_lvl
            break

    # 11. Certifications
    CERT_PATTERNS = {
        "cpa": re.compile(r"\b(cpa|certified\s+public\s+accountant)\b", re.I),
        "cfa": re.compile(r"\b(cfa|chartered\s+financial\s+analyst)\b", re.I),
        "rn": re.compile(r"\b(rn|registered\s+nurse|nclex)\b", re.I),
        "bar": re.compile(r"\b(bar\s+admission|admitted\s+to\s+bar|state\s+bar)\b", re.I),
        "aws_cert": re.compile(r"\b(aws\s+certified|aws\s+certification)\b", re.I)
    }
    cert_reqs = [cert for cert, pat in CERT_PATTERNS.items() if pat.search(text_all)]

    # 12. Confidence Score Computation
    confidence = min(1.0, round(0.50 + (matched_signals * 0.10), 2))

    return {
        "primary_domain": p_domain,
        "exp_level": e_level,
        "yoe_min": yoe_min,
        "grad_year": grad_year,
        "work_arrangement": w_arr,
        "market_scope": m_scope,
        "tech_stack": tech_stack,
        "visa_supported": visa_supported,
        "relocation_supported": relocation_supported,
        "compensation": comp_str,
        "education_req": edu_req,
        "clearance_req": clearance_req,
        "employment_type": emp_type,
        "certifications": cert_reqs,
        "confidence_score": confidence
    }
