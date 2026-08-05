import re
import math
from typing import List, Dict, Set, Tuple

# Comprehensive Tech & Multi-Domain Skill Dictionary for Matching
SKILL_DICTIONARY: Dict[str, List[str]] = {
    "languages": ["python", "c++", "cpp", "c", "rust", "java", "golang", "go", "typescript", "javascript", "sql", "cuda", "verilog", "vhdl", "r", "julia", "matlab", "scala", "kotlin", "swift"],
    "ai_ml": ["pytorch", "tensorflow", "keras", "jax", "scikit-learn", "opencv", "huggingface", "llm", "transformers", "nlp", "computer vision", "reinforcement learning", "deep learning", "langchain", "rag", "fine-tuning", "onnx", "tensorrt"],
    "systems": ["linux", "kernel", "operating systems", "distributed systems", "posix", "multithreading", "memory management", "tcp/ip", "networking", "concurrency", "fpga", "hdl", "microservices", "docker", "kubernetes"],
    "quant_finance": ["stochastic calculus", "time series", "monte carlo", "black-scholes", "derivatives", "options pricing", "portfolio optimization", "hft", "high frequency trading", "fixed income", "algorithmic trading", "financial modeling"],
    "life_sciences": ["bioinformatics", "next generation sequencing", "ngs", "computational biology", "genomics", "proteomics", "molecular biology", "clinical trial", "biostatistics", "blast", "biopython"],
    "web_cloud": ["react", "next.js", "node.js", "fastapi", "flask", "django", "postgres", "postgresql", "redis", "mongodb", "aws", "gcp", "azure", "graphql", "rest api"]
}

def extract_tokens(text: str) -> List[str]:
    """Tokenize text into lowercase alphanumeric words."""
    if not text:
        return []
    return re.findall(r"\b[a-zA-Z0-9+#.-]{2,}\b", text.lower())

def extract_resume_skills(resume_text: str) -> Set[str]:
    """Extract known technical and domain skill keywords from parsed resume text."""
    tokens = set(extract_tokens(resume_text))
    found_skills = set()
    
    # Direct token match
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
        return 0.50 # Neutral default fallback

    # Compute Term Frequency (TF)
    tf_resume: Dict[str, float] = {}
    for t in resume_tokens:
        tf_resume[t] = tf_resume.get(t, 0) + 1.0
    for t in tf_resume:
        tf_resume[t] = tf_resume[t] / len(resume_tokens)

    tf_job: Dict[str, float] = {}
    for t in job_tokens:
        tf_job[t] = tf_job.get(t, 0) + 1.0
    for t in tf_job:
        tf_job[t] = tf_job[t] / len(job_tokens)

    # Vocabulary
    vocab = set(tf_resume.keys()).union(set(tf_job.keys()))
    
    # Cosine Similarity
    dot_product = 0.0
    norm_resume = 0.0
    norm_job = 0.0

    for word in vocab:
        val_r = tf_resume.get(word, 0.0)
        val_j = tf_job.get(word, 0.0)
        
        # Boost weight if word is a technical skill
        weight = 2.5 if any(word in SKILL_DICTIONARY[cat] for cat in SKILL_DICTIONARY) else 1.0
        
        dot_product += (val_r * weight) * (val_j * weight)
        norm_resume += (val_r * weight) ** 2
        norm_job += (val_j * weight) ** 2

    if norm_resume == 0.0 or norm_job == 0.0:
        return 0.50

    similarity = dot_product / (math.sqrt(norm_resume) * math.sqrt(norm_job))
    return min(max(similarity * 2.5, 0.20), 0.99)  # Normalized to 0.20 - 0.99 range

def score_job_match(resume_text: str, job_title: str, job_description: str = "", company_tracks: List[str] = None, job_meta: Dict = None, user_prefs: Dict = None) -> int:
    """
    Computes overall Candidate Suitability Match Score (0 to 100%).
    """
    if not resume_text:
        return 75  # Default neutral preview score if no resume uploaded

    job_full_text = f"{job_title} {job_description} {' '.join(company_tracks or [])}"
    sim_score = calculate_tf_idf_similarity(resume_text, job_full_text)
    
    # Bonus for exact track matches
    resume_skills = extract_resume_skills(resume_text)
    bonus = 0.0
    if company_tracks:
        for track in company_tracks:
            if track.lower() in resume_skills or any(skill in track.lower() for skill in resume_skills):
                bonus += 0.08

    final_score = (sim_score + bonus) * 100

    if job_meta and user_prefs:
        # 1. YOE vs Grad Year / Education Status Calculation
        try:
            batch_year_str = user_prefs.get('batchYear', '0')
            user_grad_year = int(batch_year_str) if batch_year_str else 0
            
            if user_grad_year > 0:
                from datetime import datetime
                current_year = datetime.now().year
                edu_status = user_prefs.get('educationStatus', 'graduated').lower()
                edu_level = user_prefs.get('educationLevel', 'bachelors').lower()
                
                user_yoe = max(0, current_year - user_grad_year)
                
                # PhD edge case handling (boost YOE by 3-4 years usually)
                if 'phd' in edu_level or 'doctorate' in edu_level:
                    user_yoe += 4
                elif 'master' in edu_level or 'ms' in edu_level:
                    user_yoe += 2

                if edu_status == 'pursuing' and user_grad_year > current_year:
                    # Internships suitable
                    if job_meta.get('employment_type') != 'internship':
                        final_score -= 20
                else:
                    # Graduated or graduating this year
                    if job_meta.get('yoe_min', 0) > user_yoe + 1:  # Allow 1 yr leeway
                        final_score -= 15 * (job_meta.get('yoe_min', 0) - user_yoe)
                
                # NEW: Education Level Penalty
                req_edu = job_meta.get('education_req', 'high_school')
                edu_hierarchy = {'high_school': 0, 'bachelors': 1, 'masters': 2, 'phd': 3, 'md': 3, 'jd': 3}
                if edu_hierarchy.get(req_edu, 0) > edu_hierarchy.get(edu_level, 0):
                    final_score -= 25 * (edu_hierarchy.get(req_edu, 0) - edu_hierarchy.get(edu_level, 0))
                    
        except ValueError:
            pass

        # 2. Hard Filters Enforcement
        clearance_req = job_meta.get('clearance_req', 'none').lower()
        user_clearance = user_prefs.get('clearanceStatus', 'none').lower()
        
        clearance_levels = {'none': 0, 'secret': 1, 'ts': 2, 'ts_sci': 3}
        req_lvl = clearance_levels.get(clearance_req, 0)
        usr_lvl = clearance_levels.get(user_clearance, 0)
        
        if req_lvl > usr_lvl:
            final_score -= 40 # Huge penalty if missing clearance
            
        # 3. Visa Sponsorship Enforcement
        req_sponsorship = user_prefs.get('reqSponsorship', False)
        visa_supported = job_meta.get('visa_supported', False)
        if req_sponsorship and not visa_supported:
            final_score -= 30  # Huge penalty if sponsorship is needed but not provided

        # 4. Certifications
        req_certs = job_meta.get('certifications', [])
        user_certs_raw = user_prefs.get('certifications', '')
        user_certs = [c.strip().lower() for c in user_certs_raw.split(',') if c.strip()]
        
        for req_cert in req_certs:
            if req_cert not in user_certs:
                final_score -= 10

    return int(min(max(final_score, 10), 98))
