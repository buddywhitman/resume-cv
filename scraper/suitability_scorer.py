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
    return min(max(similarity * 4.5, 0.20), 0.99)  # Normalized to 0.20 - 0.99 range

def score_job_match(resume_text: str, job_title: str, job_description: str = "", company_tracks: List[str] = None) -> int:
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

    final_score = int(min(max((sim_score + bonus) * 100, 35), 98))
    return final_score
