"""score_job_match memoises everything derived only from the candidate (résumé + prefs).

Proves the cached path is exactly equal (==, not approx) to (a) the same code with the
caches cleared before every call and (b) verbatim copies of the pre-memoisation TF-IDF and
skill-extraction functions, and that the cache actually hits across a feed's worth of rows.
"""
import math
import os
import random
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import suitability_scorer as ss


# --- verbatim pre-memoisation originals (the oracle) ---------------------------------
def _orig_extract_resume_skills(resume_text):
    tokens = set(ss.extract_tokens(resume_text))
    found = set()
    for category, skills in ss.SKILL_DICTIONARY.items():
        for skill in skills:
            if skill.lower() in tokens or f" {skill.lower()} " in f" {resume_text.lower()} ":
                found.add(skill.lower())
    return found


def _orig_tf_idf(resume_text, job_text):
    resume_tokens = ss.extract_tokens(resume_text)
    job_tokens = ss.extract_tokens(job_text)
    if not resume_tokens or not job_tokens:
        return 0.0
    tf_resume = {}
    for t in resume_tokens:
        tf_resume[t] = tf_resume.get(t, 0) + 1.0
    for t in tf_resume:
        tf_resume[t] = tf_resume.get(t, 0) / len(resume_tokens)
    tf_job = {}
    for t in job_tokens:
        tf_job[t] = tf_job.get(t, 0) + 1.0
    for t in tf_job:
        tf_job[t] = tf_job.get(t, 0) / len(job_tokens)
    vocab = set(tf_resume.keys()).union(set(tf_job.keys()))
    dot = nr = nj = 0.0
    for word in vocab:
        vr = tf_resume.get(word, 0.0)
        vj = tf_job.get(word, 0.0)
        w = 3.0 if any(word in ss.SKILL_DICTIONARY[c] for c in ss.SKILL_DICTIONARY) else 1.0
        dot += (vr * w) * (vj * w)
        nr += (vr * w) ** 2
        nj += (vj * w) ** 2
    if nr == 0.0 or nj == 0.0:
        return 0.0
    return min(dot / (math.sqrt(nr) * math.sqrt(nj)) * 2.8, 0.99)


RESUMES = [
    "Python developer with PyTorch, CUDA, Docker, Kubernetes and PostgreSQL. Built RAG "
    "pipelines with LangChain and fine-tuning of transformers. C++ and Rust for embedded IoT.",
    "Chartered accountant. Financial modeling, valuation, Excel, private equity diligence, "
    "fixed income and derivatives. Power BI and Tableau dashboards.",
    "Mechanical engineer: SolidWorks, AutoCAD, ANSYS, MATLAB, PLC and SCADA commissioning.",
    "",
]
PREFS = [
    {},
    {"skills": ["python", "react", "node.js"], "fields": ["software", "data"], "branch": "CSE",
     "kinds": ["Internship"], "status": "Student", "cities": ["Bengaluru"],
     "location_countries": ["India"], "modes": ["Remote"], "grad_year": 2026,
     "categories": ["engineering/software"], "needs_sponsorship": True, "education": "bachelors"},
    {"employment_types": ["full_time"], "status": "Working", "exp": [3, 6],
     "fields": ["finance"], "org_types": ["startup"], "leadership_track": "ic"},
]
TITLE_WORDS = ("Software Engineer Intern Senior Data Scientist Machine Learning Python C++ "
               "Rust Financial Analyst Valuation Excel Mechanical Design SolidWorks PLC "
               "Backend Frontend React Node.js Kubernetes DevOps Product Manager Sales "
               "Marketing SEO Accountant Quant Researcher Embedded Firmware FPGA VLSI").split()
ROLES = ["internship", "new_grad", "junior", "mid", "senior", "lead_exec", "founding_engineer", ""]
DOMAINS = ["tech", "finance", "design", "business", "hardware", None]
LOCS = ["Bengaluru, India", "Remote", "Hybrid - London", "New York, NY", "", None]


def make_rows(n, seed=7):
    rnd = random.Random(seed)
    rows = []
    for _ in range(n):
        title = " ".join(rnd.sample(TITLE_WORDS, rnd.randint(1, 6)))
        meta = {
            "role_type": rnd.choice(ROLES),
            "industry_domain": rnd.choice(DOMAINS),
            "location": rnd.choice(LOCS),
            "location_scope": rnd.choice(["india", "us", "uk", "global_remote", None]),
            "yoe_min": rnd.choice([0, 1, 2, 3, 5, 8, None]),
            "tech_stack": rnd.sample(["python", "go", "aws", "react", "excel", "cad"], rnd.randint(0, 3)),
            "category_path": rnd.choice(["engineering/software", "engineering", "finance", ""]),
            "grad_years": rnd.choice([[], [2025], [2026, 2027]]),
            "visa_supported": rnd.choice([True, False, None]),
            "visa_likelihood": rnd.choice([None, 0.2, 0.8]),
            "inferred_signals": rnd.choice([[], ["visa"], ["education", "seniority"]]),
            "education_req": rnd.choice(["unspecified", "bachelors"]),
            "leadership": rnd.choice(["", "ic", "manager"]),
            "org_type": rnd.choice(["unspecified", "startup", "enterprise"]),
        }
        tracks = rnd.sample(["AI", "Systems", "Quant", "Web"], rnd.randint(0, 2))
        rows.append((title, tracks, meta))
    return rows


class ScorerMemoisationTest(unittest.TestCase):
    def test_cached_equals_uncached_exactly(self):
        rows = make_rows(300)
        for resume in RESUMES:
            for prefs in PREFS:
                ss._candidate_features.cache_clear()
                cached = [ss.score_job_match(resume, t, "", tr, m, prefs) for t, tr, m in rows]
                uncached = []
                for t, tr, m in rows:
                    ss._candidate_features.cache_clear()
                    uncached.append(ss.score_job_match(resume, t, "", tr, m, prefs))
                self.assertEqual(cached, uncached)

    def test_components_match_original_implementation_exactly(self):
        rows = make_rows(300)
        for resume in RESUMES:
            for prefs in PREFS:
                chunks = [resume] if resume else []
                if prefs.get("skills"):
                    chunks.append(" ".join(prefs["skills"]))
                if prefs.get("branch"):
                    chunks.append(prefs["branch"])
                if prefs.get("fields"):
                    chunks.append(" ".join(prefs["fields"]))
                cand = " ".join(chunks)
                tf, skills = ss._candidate_features(cand)
                self.assertEqual(skills, _orig_extract_resume_skills(cand))
                self.assertEqual(ss.extract_resume_skills(cand), _orig_extract_resume_skills(cand))
                for t, tr, m in rows:
                    job = f"{t}  {' '.join(tr)} {' '.join(m['tech_stack'])}"
                    jt = ss.extract_tokens(job)
                    new = ss._cosine(tf, ss._term_freqs(jt)) if tf and jt else 0.0
                    self.assertEqual(new, _orig_tf_idf(cand, job))
                    self.assertEqual(ss.calculate_tf_idf_similarity(cand, job), _orig_tf_idf(cand, job))

    def test_cache_hits_and_values_are_read_only(self):
        ss._candidate_features.cache_clear()
        rows = make_rows(1500)
        start = time.perf_counter()
        for t, tr, m in rows:
            ss.score_job_match(RESUMES[0], t, "", tr, m, PREFS[1])
        elapsed = (time.perf_counter() - start) * 1000
        info = ss._candidate_features.cache_info()
        print(f"\n1500 rows scored in {elapsed:.0f} ms; {info}")
        self.assertEqual(info.misses, 1)
        self.assertEqual(info.hits, 1499)
        tf, skills = ss._candidate_features(RESUMES[0])
        with self.assertRaises(TypeError):
            tf["python"] = 1.0
        self.assertIsInstance(skills, frozenset)


if __name__ == "__main__":
    unittest.main()
