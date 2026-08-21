import re
import json
import math
from pathlib import Path
from typing import List, Dict, Set, Tuple

# Comprehensive Tech & Multi-Domain Skill Dictionary for Matching
SKILL_DICTIONARY: Dict[str, List[str]] = {
    "software": ["python", "c++", "cpp", "c", "rust", "java", "golang", "go", "typescript", "javascript", "sql", "cuda", "verilog", "vhdl", "r", "scala", "kotlin", "swift", "react", "next.js", "node.js", "fastapi", "flask", "django", "postgres", "postgresql", "redis", "mongodb", "aws", "gcp", "azure", "graphql", "rest api", "docker", "kubernetes", "git"],
    "data_ai": ["pytorch", "tensorflow", "keras", "jax", "scikit-learn", "opencv", "huggingface", "llm", "transformers", "nlp", "computer vision", "reinforcement learning", "deep learning", "langchain", "rag", "fine-tuning", "onnx", "tensorrt", "spark", "hadoop", "pandas", "numpy", "tableau", "power bi"],
    "design": ["figma", "ui", "ux", "user experience", "user interface", "wireframing", "prototyping", "adobe xd", "photoshop", "illustrator", "design system", "interaction design", "visual design"],
    "finance_quant": ["stochastic calculus", "time series", "monte carlo", "black-scholes", "derivatives", "options pricing", "portfolio optimization", "hft", "high frequency trading", "fixed income", "algorithmic trading", "financial modeling", "excel", "valuation", "investment banking", "private equity", "accounting"],
    "business_product": ["product management", "jira", "agile", "scrum", "roadmap", "market research", "go-to-market", "kpis", "analytics", "consulting", "growth", "strategy", "operations", "sales", "crm", "marketing", "seo", "sem", "content strategy"],
    "core_engineering": ["cad", "solidworks", "matlab", "ansys", "autocad", "embedded", "iot", "robotics", "plc", "scada", "circuits", "vlsi", "fpga", "hdl"]
}

# skill_syncer.py promotes recurring user-typed skills that aren't in the dictionary
# above into this file, so matching actually improves from real usage over time instead
# of the dictionary being frozen at whatever was hand-written here.
_DYNAMIC_SKILLS_FILE = Path(__file__).parent / "dynamic_skills.json"
if _DYNAMIC_SKILLS_FILE.exists():
    try:
        SKILL_DICTIONARY["custom"] = json.loads(_DYNAMIC_SKILLS_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass

STOP_WORDS = {"and", "the", "for", "with", "from", "that", "this", "are", "can", "was", "has", "have", "you", "too", "once", "will", "our", "all"}

def extract_tokens(text: str) -> List[str]:
    """Tokenize text into lowercase alphanumeric words."""
    if not text:
        return []
    words = re.findall(r"\b[a-zA-Z0-9+#.-]{2,}\b", str(text).lower())
    return [w for w in words if w not in STOP_WORDS and len(w) > 1]

def extract_resume_skills(resume_text: str) -> Set[str]:
    """Extract known technical and domain skill keywords from parsed text or list of skills."""
    if isinstance(resume_text, (list, set, tuple)):
        resume_text = " ".join(str(x) for x in resume_text)
    tokens = set(extract_tokens(resume_text))
    found_skills = set()
    
    # Direct token match & category lookup
    for category, skills in SKILL_DICTIONARY.items():
        for skill in skills:
            if skill.lower() in tokens or f" {skill.lower()} " in f" {resume_text.lower()} ":
                found_skills.add(skill.lower())

    return found_skills

def calculate_tf_idf_similarity(resume_text: str, job_text: str) -> float:
    """
    Computes TF-IDF vector cosine similarity between candidate resume text and job text.
    Returns float similarity score between 0.0 and 1.0.
    """
    resume_tokens = extract_tokens(resume_text)
    job_tokens = extract_tokens(job_text)

    if not resume_tokens or not job_tokens:
        return 0.0 # No signal on either side — don't pretend otherwise

    # Compute Term Frequency (TF)
    tf_resume: Dict[str, float] = {}
    for t in resume_tokens:
        tf_resume[t] = tf_resume.get(t, 0) + 1.0
    for t in tf_resume:
        tf_resume[t] = tf_resume.get(t, 0) / len(resume_tokens)

    tf_job: Dict[str, float] = {}
    for t in job_tokens:
        tf_job[t] = tf_job.get(t, 0) + 1.0
    for t in tf_job:
        tf_job[t] = tf_job.get(t, 0) / len(job_tokens)

    # Vocabulary
    vocab = set(tf_resume.keys()).union(set(tf_job.keys()))
    
    # Cosine Similarity
    dot_product = 0.0
    norm_resume = 0.0
    norm_job = 0.0

    for word in vocab:
        val_r = tf_resume.get(word, 0.0)
        val_j = tf_job.get(word, 0.0)
        
        # Boost weight if word is a recognized skill
        is_skill = any(word in SKILL_DICTIONARY[cat] for cat in SKILL_DICTIONARY)
        weight = 3.0 if is_skill else 1.0
        
        dot_product += (val_r * weight) * (val_j * weight)
        norm_resume += (val_r * weight) ** 2
        norm_job += (val_j * weight) ** 2

    if norm_resume == 0.0 or norm_job == 0.0:
        return 0.0

    similarity = dot_product / (math.sqrt(norm_resume) * math.sqrt(norm_job))
    # Rescale: raw cosine similarity over sparse TF-IDF vectors is typically small (0.1-0.3)
    # even for a genuinely good match, so scale it up to read like an intuitive percentage.
    # No artificial floor — a real zero-overlap job should score as a real zero, not a
    # disguised 40%, or every job looks like a plausible match and the score stops meaning
    # anything.
    return min(similarity * 2.8, 0.99)

def score_job_match(resume_text: str, job_title: str, job_description: str = "", company_tracks: List[str] = None, job_meta: Dict = None, user_prefs: Dict = None) -> int:
    """
    Computes overall Candidate Suitability Match Score (0 to 100%).
    Considers both resume text and rich onboarding preferences.
    """
    job_meta = job_meta or {}
    user_prefs = user_prefs or {}

    # Build candidate representation from resume_text or onboarding skills/fields
    candidate_profile_chunks = []
    if resume_text:
        candidate_profile_chunks.append(str(resume_text))
    
    pref_skills = user_prefs.get('skills', [])
    if pref_skills:
        candidate_profile_chunks.append(" ".join(pref_skills))
    
    pref_branch = user_prefs.get('branch', '')
    if pref_branch:
        candidate_profile_chunks.append(str(pref_branch))

    pref_fields = user_prefs.get('fields', [])
    if pref_fields:
        candidate_profile_chunks.append(" ".join(pref_fields))

    candidate_text = " ".join(candidate_profile_chunks)
    job_full_text = f"{job_title} {job_description} {' '.join(company_tracks or [])} {' '.join(job_meta.get('tech_stack', []) or [])}"

    if not candidate_text.strip():
        # No résumé, no skills, no fields — we have zero signal on this user, so every
        # job is equally (un)matched. 50 reads as "unknown", not a false "you're a great
        # fit" — inflating this just made every listing look equally appealing pre-onboarding.
        base_score = 50.0
    else:
        sim = calculate_tf_idf_similarity(candidate_text, job_full_text)
        base_score = sim * 100.0

    # Skills boost
    candidate_skills = extract_resume_skills(candidate_text)
    if candidate_skills:
        job_tokens = set(extract_tokens(job_full_text))
        overlap = len(candidate_skills.intersection(job_tokens))
        if overlap > 0:
            base_score += min(18.0, overlap * 4.5)

    final_score = base_score

    # Domain / Field Matching
    job_domain = (job_meta.get('industry_domain') or 'tech').lower()
    if pref_fields:
        # Map user fields to domain keys
        field_map = {
            "software": ["tech", "software", "engineering"],
            "data": ["data", "ai", "ml", "tech"],
            "design": ["design", "media"],
            "finance": ["finance", "quant"],
            "business": ["business", "consulting", "sales"],
            "marketing": ["marketing", "media"],
            "product": ["product", "tech", "business"]
        }
        matched_field = False
        for f in pref_fields:
            allowed_domains = field_map.get(f.lower(), [f.lower()])
            if any(d in job_domain for d in allowed_domains):
                matched_field = True
                break
        if matched_field:
            final_score += 8.0
        elif len(pref_fields) > 0:
            final_score -= 12.0

    # Experience / YOE Alignment
    user_status = user_prefs.get('status', 'Student')
    user_exp = user_prefs.get('exp', [0, 3])
    job_yoe = job_meta.get('yoe_min', 0) or 0
    job_kind = (job_meta.get('employment_type') or 'full-time').lower()
    is_internship = 'intern' in job_title.lower() or 'intern' in job_kind

    if user_status == 'Student':
        if is_internship or job_yoe <= 1:
            final_score += 6.0
        elif job_yoe > 3:
            final_score -= 20.0
    else:
        # Experienced candidate
        exp_min = user_exp[0] if len(user_exp) > 0 else 0
        exp_max = user_exp[1] if len(user_exp) > 1 else 15
        if exp_min <= job_yoe <= exp_max + 1:
            final_score += 8.0
        elif job_yoe > exp_max + 2:
            final_score -= 25.0

    # Work Mode & City Alignment
    pref_modes = user_prefs.get('modes', [])
    pref_cities = user_prefs.get('cities', [])
    loc_lower = str(job_meta.get('location', '') or '').lower()

    if pref_modes:
        if "Remote" in pref_modes and "remote" in loc_lower:
            final_score += 5.0
        elif "Hybrid" in pref_modes and "hybrid" in loc_lower:
            final_score += 5.0

    if pref_cities:
        if any(c.lower() in loc_lower for c in pref_cities) or "remote" in loc_lower:
            final_score += 5.0

    # Floor is 5, not the old 45 — a genuinely wrong-domain, wrong-seniority job should
    # read as a near-zero match, not get propped up to look plausible. 5 (not 0) just
    # avoids a nonsensical negative percentage after stacked penalties.
    return int(min(max(final_score, 5), 98))

