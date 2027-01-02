import re
import json
import math
import datetime
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import List, Dict, Set, Tuple

import shift_tags
import taxonomy
import work_history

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

# Skills the market advertises that the hand-written lists lack: taxonomy reads the same file
# (built offline by scripts/maintenance/build_skill_catalogue.py), so a resume can name them.
_CATALOGUE_FILE = Path(__file__).parent / "skill_catalogue.json"
if _CATALOGUE_FILE.exists():
    try:
        _extra = json.loads(_CATALOGUE_FILE.read_text(encoding="utf-8"))
        SKILL_DICTIONARY["catalogue"] = sorted({str(s).lower() for v in _extra.values() for s in v})
    except Exception:
        pass

STOP_WORDS = {"and", "the", "for", "with", "from", "that", "this", "are", "can", "was", "has", "have", "you", "too", "once", "will", "our", "all"}

# Every skill in one set, for the per-word "is this a skill" weight check below. That
# check used to scan all ~200 dictionary entries for every vocabulary word of every job
# row. Built after the dynamic_skills.json merge above; nothing mutates SKILL_DICTIONARY
# at runtime (skill_syncer.py only reads it and rewrites the JSON for the next import).
_SKILL_WORDS = frozenset(s for skills in SKILL_DICTIONARY.values() for s in skills)
_TOKEN_RE = re.compile(r"\b[a-zA-Z0-9+#.-]{2,}\b")

def extract_tokens(text: str) -> List[str]:
    """Tokenize text into lowercase alphanumeric words."""
    if not text:
        return []
    words = _TOKEN_RE.findall(str(text).lower())
    return [w for w in words if w not in STOP_WORDS and len(w) > 1]

def extract_resume_skills(resume_text: str) -> Set[str]:
    """Extract known technical and domain skill keywords from parsed text or list of skills."""
    if isinstance(resume_text, (list, set, tuple)):
        resume_text = " ".join(str(x) for x in resume_text)
    tokens = set(extract_tokens(resume_text))
    found_skills = set()
    padded = f" {resume_text.lower()} "

    # Direct token match & category lookup
    for category, skills in SKILL_DICTIONARY.items():
        for skill in skills:
            if skill.lower() in tokens or f" {skill.lower()} " in padded:
                found_skills.add(skill.lower())

    return found_skills

def _term_freqs(tokens: List[str]) -> Dict[str, float]:
    tf: Dict[str, float] = {}
    for t in tokens:
        tf[t] = tf.get(t, 0) + 1.0
    for t in tf:
        tf[t] = tf.get(t, 0) / len(tokens)
    return tf

def calculate_tf_idf_similarity(resume_text: str, job_text: str) -> float:
    """
    Computes TF-IDF vector cosine similarity between candidate resume text and job text.
    Returns float similarity score between 0.0 and 1.0.
    """
    resume_tokens = extract_tokens(resume_text)
    job_tokens = extract_tokens(job_text)

    if not resume_tokens or not job_tokens:
        return 0.0 # No signal on either side - don't pretend otherwise

    return _cosine(_term_freqs(resume_tokens), _term_freqs(job_tokens))

def _cosine(tf_resume, tf_job) -> float:
    # Vocabulary. Built exactly as before (same insertion sequence -> same set iteration
    # order -> same float summation order), so scores stay bit-identical.
    vocab = set(tf_resume.keys()).union(set(tf_job.keys()))

    # Cosine Similarity
    dot_product = 0.0
    norm_resume = 0.0
    norm_job = 0.0

    for word in vocab:
        val_r = tf_resume.get(word, 0.0)
        val_j = tf_job.get(word, 0.0)

        # Boost weight if word is a recognized skill
        weight = 3.0 if word in _SKILL_WORDS else 1.0
        
        dot_product += (val_r * weight) * (val_j * weight)
        norm_resume += (val_r * weight) ** 2
        norm_job += (val_j * weight) ** 2

    if norm_resume == 0.0 or norm_job == 0.0:
        return 0.0

    similarity = dot_product / (math.sqrt(norm_resume) * math.sqrt(norm_job))
    # Rescale: raw cosine similarity over sparse TF-IDF vectors is typically small (0.1-0.3)
    # even for a genuinely good match, so scale it up to read like an intuitive percentage.
    # No artificial floor - a real zero-overlap job should score as a real zero, not a
    # disguised 40%, or every job looks like a plausible match and the score stops meaning
    # anything.
    return min(similarity * 2.8, 0.99)


# score_job_match is called once per candidate row (up to 1,500 per /api/jobs request)
# with the same résumé + prefs every time, so everything derived only from the candidate
# text is computed once and reused. Values are read-only (MappingProxyType / frozenset)
# so no caller can mutate a cached entry. Keyed on the full candidate text, so an edited
# résumé or profile is simply a different key.
@lru_cache(maxsize=64)
def _candidate_features(candidate_text: str):
    return (MappingProxyType(_term_freqs(extract_tokens(candidate_text))),
            frozenset(extract_resume_skills(candidate_text)))


# The seniority ladder, in order. Distance along it is what makes "wanted an internship,
# got a senior role" a bigger mismatch than "wanted new-grad, got junior".
ROLE_LADDER = ["internship", "new_grad", "junior", "mid", "senior", "lead_exec"]

# The UI's coarse "kind" chips -> the role_type values each one covers. Defined here once
# and imported by dashboard.py for its SQL pushdown, so the filter and the score cannot
# disagree about what "Internship" means. (Two hand-copied copies of one mapping is
# exactly how sector_adapters and hierarchical_tagger's domain lists silently drifted.)
KIND_ROLE_MAP = {
    "internship": ["internship"],
    "new grad": ["new_grad"],
    # A new-grad posting *is* full-time, so ticking "Full time" must not hide it. The
    # chips are not mutually exclusive and a user picking several gets the union.
    "full time": ["new_grad", "junior", "mid", "senior", "lead_exec", "founding_engineer"],
}

# taxonomy.EMPLOYMENT_TYPES' richer vocabulary -> the same role_type values, for the
# onboarding wizard's "engagement" step (which writes `employment_types`, not `kinds`).
#
# The onboarding rewrite that introduced `employment_types` never updated this scorer,
# which still only read `user_prefs['kinds']` - and nothing in the current wizard ever
# sets `p.kinds` (it is declared, initialised to [], and never assigned again). So the
# entire seniority-matching block below - documented as deliberately dominating the
# TF-IDF term, built to stop exactly "an internship-seeker being shown senior roles" -
# has been silently inert for every account created since that rewrite: `wanted_roles`
# was always empty, so a Business/Transport role with zero category overlap could still
# score in the 90s purely because nothing was checking seniority at all.
#
# Only the entries that genuinely name a seniority rung are mapped. Part-time, contract,
# permanent, freelance, fellowship and postdoc are schedule/appointment concepts, not
# positions on ROLE_LADDER, and forcing one would be a guess this file's own conventions
# argue against (see the "no artificial floor" and "absent must never exclude" rules) -
# left unmapped, they contribute no seniority signal, same as an unanswered kind chip.
EMPLOYMENT_TYPE_ROLE_MAP = {
    "internship": ["internship"],
    "apprenticeship": ["internship"],
    # Bare "trainee" is a full-time new-grad programme in Indian hiring (Graduate
    # Engineer Trainee, Management Trainee), not an internship - see taxonomy.py's
    # EMPLOYMENT_TYPE_PATTERNS, which classifies it the same way.
    "trainee": ["new_grad"],
    "new_grad_program": ["new_grad"],
    "campus_hire": ["new_grad"],
    "full_time": ["new_grad", "junior", "mid", "senior", "lead_exec", "founding_engineer"],
}


# "Full time"/"full_time" are the one entry in each map above that isn't a genuine
# seniority ask. It's a schedule: it means "every rung I could plausibly be hired into",
# and which rungs those are depends on the person, not on the chip. Mapping it to the
# whole ladder for everyone is what showed a still-studying user Senior Staff Engineer,
# Partner and Manager titles when they ticked Full time + New grad.
#
# Education outranks the chip. Still studying (or 0-1 YoE) means full-time work tops out
# at junior; "New grad" alongside it is the narrower, explicit ask for campus/graduate
# programmes, and the union of the two is exactly "fresher roles plus the ones that say
# new grad on the tin" - which is what the chips are for.
_SCHEDULE_ONLY_ROLE_KEYS = {"full time", "full_time"}
_FULL_TIME_ROLES = ["new_grad", "junior", "mid", "senior", "lead_exec", "founding_engineer"]
_FULL_TIME_ROLES_FRESHER = ["new_grad", "junior"]


def is_fresher(user_prefs) -> bool:
    """Whether this profile is pre-first-job: still studying, or 0-1 years in.

    Any one signal is enough - the onboarding axes disagree in older rows (`status` is
    the original field, `stage` the rewrite's, `education_status` newer still) and an
    absent one must never be read as "experienced".
    """
    if not user_prefs:
        return False
    if str(user_prefs.get("stage") or "").strip().lower() == "in_college":
        return True
    if str(user_prefs.get("status") or "").strip().lower() == "student":
        return True
    if str(user_prefs.get("education_status") or "").strip().lower() == "pursuing":
        return True
    exp = user_prefs.get("exp") or []
    try:
        return len(exp) > 1 and float(exp[1]) <= 1
    except (TypeError, ValueError):
        return False


def _full_time_for(user_prefs) -> list:
    """"Full time" for someone past their first job, bounded by their stated years: up to 3
    years is not offered senior or lead roles as their level, up to 5 not lead. A stated
    leadership track or an unstated experience keeps the whole ladder."""
    prefs = user_prefs or {}
    exp = prefs.get("exp") or []
    try:
        top = float(exp[1])
    except (IndexError, TypeError, ValueError):
        return _FULL_TIME_ROLES
    if prefs.get("leadership_track") or top > 5:
        return _FULL_TIME_ROLES
    over = ("senior", "lead_exec") if top <= 3 else ("lead_exec",)
    return [r for r in _FULL_TIME_ROLES if r not in over]


def wanted_role_types(pref_kinds, pref_employment_types, user_prefs=None) -> set:
    """The role_types a user's kind/employment_type chips actually ask for.

    Chips are not mutually exclusive, so the result is their plain union - ticking both
    Internship and Full time asks for both. The only chip whose meaning isn't fixed is
    "Full time", which expands against `user_prefs` (see _FULL_TIME_ROLES_FRESHER).
    Shared by dashboard.py's SQL row-budget pushdown and score_job_match below so the two
    can't disagree about what a chip combination means.
    """
    full_time = _FULL_TIME_ROLES_FRESHER if is_fresher(user_prefs) else _full_time_for(user_prefs)
    wanted = set()
    for k, table in ([(k, KIND_ROLE_MAP) for k in (pref_kinds or [])]
                     + [(k, EMPLOYMENT_TYPE_ROLE_MAP) for k in (pref_employment_types or [])]):
        key = str(k).strip().lower()
        wanted.update(full_time if key in _SCHEDULE_ONLY_ROLE_KEYS else table.get(key, []))
    return wanted


def _ladder_gap(job_role: str, wanted: set) -> int:
    """How many rungs the job sits from the nearest role the user asked for.

    Anything off the ladder (founding_engineer, an unknown value) returns 1 - a mild
    mismatch rather than a maximal one, since we can't place it to judge.
    """
    if job_role not in ROLE_LADDER:
        return 1
    ji = ROLE_LADDER.index(job_role)
    gaps = [abs(ji - ROLE_LADDER.index(w)) for w in wanted if w in ROLE_LADDER]
    return min(gaps) if gaps else 1


# Map user fields to domain keys
_FIELD_DOMAIN_MAP = {
    "software": ["tech", "software", "engineering"],
    "data": ["data", "ai", "ml", "tech"],
    "design": ["design", "media"],
    "finance": ["finance", "quant"],
    "business": ["business", "consulting", "sales"],
    "marketing": ["marketing", "media"],
    "product": ["product", "tech", "business"]
}


def _soft_cap(x: float) -> float:
    """Monotonic soft ceiling. The terms above are additive and can sum past 150 for a
    strong match (category +22, city +12, skills +18, TF-IDF up to +100), and a hard clip at
    98 turned the whole top of a feed into one tie: a seeker saw twelve "98%" rows, so the
    percentage read as arbitrary and the order inside the tie as random. At or below 80 the
    score is unchanged; above it, it approaches 98 without reaching it, so a better match
    always scores at least as high as a worse one."""
    if x <= 80.0:
        return x
    return 80.0 + 18.0 * (1.0 - math.exp(-(x - 80.0) / 40.0))


# (age in days up to, percentage points off the shown match)
AGE_PENALTIES = ((3, 0), (7, 2), (14, 4), (30, 7), (60, 11), (120, 16))
AGE_PENALTY_MAX = 22


def age_penalty(days) -> int:
    """Points an ageing posting loses, even while still live at the source: the longer it has
    been open, the less likely the employer is still hiring for it. Unknown age costs nothing."""
    if days is None:
        return 0
    return next((pts for upto, pts in AGE_PENALTIES if days <= upto), AGE_PENALTY_MAX)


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

    candidate_tf, candidate_skills = _candidate_features(candidate_text)
    job_tokens = extract_tokens(job_full_text)

    if not candidate_text.strip():
        # No résumé, no skills, no fields - we have zero signal on this user, so every
        # job is equally (un)matched. 50 reads as "unknown", not a false "you're a great
        # fit" - inflating this just made every listing look equally appealing pre-onboarding.
        base_score = 50.0
    else:
        # Same as calculate_tf_idf_similarity(candidate_text, job_full_text), with the
        # candidate side cached.
        sim = _cosine(candidate_tf, _term_freqs(job_tokens)) if candidate_tf and job_tokens else 0.0
        base_score = sim * 100.0

    # Skills boost
    if candidate_skills:
        overlap = len(candidate_skills.intersection(job_tokens))
        if overlap > 0:
            base_score += min(18.0, overlap * 4.5)

    final_score = base_score

    # Domain / Field Matching
    job_domain = (job_meta.get('industry_domain') or 'tech').lower()
    if pref_fields:
        matched_field = False
        for f in pref_fields:
            allowed_domains = _FIELD_DOMAIN_MAP.get(f.lower(), [f.lower()])
            if any(d in job_domain for d in allowed_domains):
                matched_field = True
                break
        if matched_field:
            final_score += 8.0
        elif len(pref_fields) > 0:
            final_score -= 12.0

    # Seniority alignment, from the classified role_type - the field that actually answers
    # the question. This used to run off `yoe_min` alone, with a dead zone that made the
    # bug it was meant to prevent: a mid role at yoe_min=3 was neither `<= 1` (bonus) nor
    # `> 3` (penalty), so it scored *no* seniority signal at all and a "Machine Learning
    # Engineer, Perception" out-ranked an actual internship 98% to 90% for a user whose
    # only stated preference was Internship. The old `is_internship` check was substring
    # matching on the title too, so "International ..." read as an internship.
    # Two vocabularies feed this, because two different UIs have written user_prefs over
    # this product's life: the filter panel's coarse `kinds` chips (Internship/New grad/
    # Full time - still real, still read here) and the onboarding wizard's richer
    # `employment_types` (Trainee/Campus placement/Apprenticeship/...), which replaced an
    # earlier onboarding step that also wrote `kinds` - a write this scorer kept expecting
    # after the wizard stopped producing it. Reading both and taking the union means either
    # source lights this up; neither can shadow the other since the two chip sets do not
    # overlap.
    pref_kinds = user_prefs.get('kinds', [])
    pref_employment_types = user_prefs.get('employment_types', [])
    wanted_roles = wanted_role_types(pref_kinds, pref_employment_types, user_prefs)
    job_role = (job_meta.get('role_type') or '').lower()

    if wanted_roles and job_role:
        if job_role in wanted_roles:
            final_score += 20.0
        else:
            # Scaled by distance on the seniority ladder, so "wanted an internship, got a
            # senior role" is punished far harder than "wanted new-grad, got junior".
            #
            # These weights are large enough to dominate the TF-IDF term on purpose.
            # dashboard.py always passes job_description="" (descriptions aren't scraped),
            # so similarity is computed over a ~4-word title and is weak, noisy signal:
            # measured, "Machine Learning Engineer, Perception" scored 69 against a
            # python/ML résumé while "Intern, AI Engineering" scored 14, purely on which
            # title happened to repeat the résumé's keywords. Seniority is the opposite -
            # explicitly stated by the user and reliably classified - and it is a hard
            # eligibility fact: no amount of topical overlap makes a student hireable
            # into a senior role. Eligibility must be able to outrank similarity.
            final_score -= 20.0 * min(_ladder_gap(job_role, wanted_roles), 3)

    user_status = user_prefs.get('status', 'Student')
    user_exp = user_prefs.get('exp', [0, 3])
    job_yoe = job_meta.get('yoe_min', 0) or 0
    is_internship = job_role == 'internship'

    if user_status == 'Student':
        # Graduated, not stepped: the old version's only penalty band started above 3
        # YOE, which let every mid-level posting through unscathed.
        if is_internship or job_yoe <= 1:
            final_score += 6.0
        elif job_yoe >= 5:
            final_score -= 25.0
        elif job_yoe >= 3:
            final_score -= 15.0
        else:
            final_score -= 8.0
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
        # Labels or ids, old three-way vocabulary or the current two-way one. The stated
        # arrangement counts as well as the location text: the feed's work-mode chip keeps
        # unstated rows, so this is what lifts the stated matches above them.
        pm = {str(m).strip().lower() for m in pref_modes}
        wa = str(job_meta.get('work_arrangement') or '')
        wants_office = bool(pm & {"office", "in office or hybrid", "hybrid", "in office",
                                  "on_site", "onsite"})
        if pm & {"remote"} and (wa == "remote" or "remote" in loc_lower):
            final_score += 5.0
        elif wants_office and (wa in ("hybrid", "on_site") or "hybrid" in loc_lower):
            final_score += 5.0

    # Location is a two-tier preference, not a boolean. Someone who named Bengaluru wants
    # Bengaluru roles first, but a role elsewhere in India is still worth showing above an
    # unrelated country - the product requirement is "parent country roles still visible,
    # ranked lower". Matching city and country with the same weight collapses that.
    city_hit = False
    if pref_cities:
        for c in pref_cities:
            if any(pat.strip("%") in loc_lower for pat in taxonomy.city_patterns(c)):
                city_hit = True
                break
        if city_hit:
            final_score += 12.0
        elif "remote" in loc_lower:
            final_score += 6.0
    if not city_hit:
        wanted_countries = {taxonomy.COUNTRY_TO_SCOPE.get(str(c).strip().lower(), str(c).strip().lower())
                            for c in (user_prefs.get('location_countries') or [])}
        if wanted_countries and (job_meta.get('location_scope') or '') in wanted_countries:
            final_score += 5.0

    # --- taxonomy axes -----------------------------------------------------------------
    # Category. Exact leaf beats "somewhere inside a category you picked" beats "the
    # generic parent of what you picked" beats a sibling - see taxonomy.category_affinity.
    # This is the strongest content signal available, because unlike TF-IDF over a
    # four-word title it is a classification, not a keyword coincidence.
    wanted_cats = user_prefs.get('categories') or []
    job_cat = job_meta.get('category_path') or ''
    if wanted_cats and job_cat:
        affinity = taxonomy.category_affinity(job_cat, wanted_cats)
        # -10 rather than a hard exclusion: the tree cannot be complete, and a
        # misclassified posting should sink, not vanish.
        final_score += (affinity * 22.0) if affinity else -10.0

    # Work they have already done (work_history.py): a small lift inside what they asked for, never outside it.
    if not (wanted_cats and job_cat and not affinity):
        final_score += work_history.points(user_prefs.get('work_history'), job_cat, job_meta.get('company') or '')

    # Graduation cohort. A posting that names the user's own batch is aimed at them
    # specifically, which outranks any generic early-career listing - that is the whole
    # point of a student asking us to find "2026 batch" roles.
    job_batches = job_meta.get('grad_years') or []
    user_grad = user_prefs.get('grad_year')
    if job_batches and user_grad:
        try:
            if int(user_grad) in job_batches:
                final_score += 18.0
            else:
                # It names cohorts and none of them is this person's. Ranked down, not
                # removed: "Summer 2026" is a start season on many internships, not a
                # graduation requirement, so treating it as a hard gate would hide roles
                # a 2027 grad can genuinely take.
                final_score -= 12.0
        except (TypeError, ValueError):
            pass

    # A posting from a student board is aimed at exactly this audience.
    if job_meta.get('is_campus') and str(user_prefs.get('stage', '')) == 'in_college':
        final_score += 8.0

    # IC vs people management. Only scored when the posting actually says which it is -
    # 'unknown' is the common case and must not be read as a mismatch.
    track = user_prefs.get('leadership_track') or ''
    job_lead = job_meta.get('leadership') or ''
    if track and job_lead:
        final_score += 8.0 if track == job_lead else -12.0

    # Shifts they can work, same rule: only a posting that states its hours counts either way.
    if shift_tags.clashes(job_meta.get('shifts'), user_prefs.get('shifts')):
        final_score -= 15.0
    elif shift_tags.mask(job_meta.get('shifts')) & shift_tags.mask(shift_tags.wanted(user_prefs.get('shifts'))):
        final_score += 6.0

    # Employer size, same rule: only when known.
    pref_org = user_prefs.get('org_types') or []
    job_org = job_meta.get('org_type') or 'unspecified'
    if pref_org and job_org != 'unspecified':
        final_score += 6.0 if job_org in pref_org else -6.0

    # --- stated facts outrank deductions ------------------------------------------------
    # Most of the index states almost nothing, so `inference.py` fills the silence with a
    # probability. That makes a feed possible where an exact-match-only rule returned three
    # rows - but a deduced match must never sit level with one the employer wrote down.
    #
    # This is the whole of "show vague/implicit roles, ranked below explicit ones": the
    # rows still appear, they just sort underneath.
    inferred = set(job_meta.get('inferred_signals') or [])

    # Sponsorship, when the user is looking somewhere they need it. A stated yes is worth
    # the full bonus; a likelihood is worth a fraction of it, scaled by the odds, so
    # Singapore-at-a-global-firm ranks above Germany ranks above a US role that never
    # mentioned it - which is the real ordering of a candidate's chances.
    if user_prefs.get('needs_sponsorship'):
        # The ordering this has to produce, strictly, top to bottom:
        #
        #   +20    the posting SAYS it sponsors
        #   0..+10 it did not say, ranked by how likely it is to (by odds)
        #   0      it did not say and we have no estimate
        #   -25    it requires you to already live there
        #   -30    it states it will not sponsor
        #
        # The gap between a statement and the best possible inference is deliberately
        # wide - 20 against 10 - because they are different KINDS of thing, not two
        # points on one scale. Someone filtering for sponsorship is making an
        # application decision, and a posting that says the words is worth more than any
        # deduction about one that stayed silent. The previous shape ran the inferred
        # band from -4 to +8 against a stated +15, which let a strongly-inferred role
        # outrank a stated one once any other term moved a few points.
        if job_meta.get('visa_supported') is True:
            final_score += 20.0
        elif job_meta.get('visa_supported') is False:
            # A stated refusal is not a low probability, it is a closed door - this person
            # cannot take the job at all. The feed's SQL already excludes these, but the
            # scorer has to agree on its own or a caller that skips the filter ranks a
            # refusal above a genuine long shot.
            final_score -= 30.0
        elif job_meta.get('requires_local_residence') is True:
            # "You must already live here" is a refusal too, for this person: they do
            # not live there, which is the entire premise of asking for sponsorship.
            # Scored just above an outright refusal because it is occasionally
            # negotiable and an outright refusal never is.
            final_score -= 25.0
        else:
            odds = job_meta.get('visa_likelihood')
            if odds is not None:
                # Stays non-negative so a weakly-likely role still ranks above one we
                # know nothing about at all - a low estimate is more information than
                # no estimate, and pushing it below zero would inverted that.
                final_score += 10.0 * max(0.0, min(1.0, float(odds)))

    # Every other axis the user actually filtered on: if the value that matched was a
    # deduction, discount it. Small per signal on purpose - the point is to break ties in
    # favour of certainty, not to bury a good inferred match beneath a bad explicit one.
    _MATCHED_BY = (
        ('education', bool(user_prefs.get('education'))),
        ('seniority', bool(user_prefs.get('kinds') or user_prefs.get('exp'))),
        ('visa', bool(user_prefs.get('needs_sponsorship'))),
    )
    for signal, user_cares in _MATCHED_BY:
        if user_cares and signal in inferred:
            final_score -= 3.0

    # Education specifically: the SQL lets an inferred requirement through rather than
    # excluding on a guess, so the ranking has to carry the weight instead. A role that
    # *states* a bar this person clears is a better match than one we assumed had one.
    if user_prefs.get('education') and 'education' not in inferred:
        if (job_meta.get('education_req') or 'unspecified') != 'unspecified':
            final_score += 4.0

    # Floor is 5, not the old 45 - a genuinely wrong-domain, wrong-seniority job should
    # read as a near-zero match, not get propped up to look plausible. 5 (not 0) just
    # avoids a nonsensical negative percentage after stacked penalties.
    # After the soft cap, so a stale role cannot hide its penalty above the ceiling.
    return int(min(max(_soft_cap(final_score) - age_penalty(job_meta.get("age_days")), 5), 98))



def asks_met(job_meta: Dict = None, user_prefs: Dict = None) -> Dict:
    """How many of the things this person asked for the posting meets (design brief F3).

    The card shows "Meets 3 of 4 asks" instead of a bare percentage: a percentage implies a
    precision the scorer does not claim, while each ask here is a yes/no the person can check.
    An ask is counted only when the user set it AND the posting says something about it; a
    posting that is silent on an axis goes in `silent`, not in the misses, so silence is
    never reported as a mismatch. Mirrors the axes score_job_match uses, same rules.
    """
    job_meta = job_meta or {}
    user_prefs = user_prefs or {}
    checks = []  # (label, True met / False missed / None silent)

    # Field: the category tree when the person picked categories, else the coarse fields.
    cats = user_prefs.get('categories') or []
    fields = user_prefs.get('fields') or []
    job_cat = job_meta.get('category_path') or ''
    job_domain = (job_meta.get('industry_domain') or '').lower()
    if cats:
        checks.append(("Field", bool(taxonomy.category_affinity(job_cat, cats)) if job_cat else None))
    elif fields:
        if job_domain:
            ok = any(any(d in job_domain for d in _FIELD_DOMAIN_MAP.get(str(f).lower(), [str(f).lower()]))
                     for f in fields)
            checks.append(("Field", ok))
        else:
            checks.append(("Field", None))

    wanted = wanted_role_types(user_prefs.get('kinds', []), user_prefs.get('employment_types', []), user_prefs)
    job_role = (job_meta.get('role_type') or '').lower()
    if wanted:
        checks.append(("Level", (job_role in wanted) if job_role else None))

    loc = str(job_meta.get('location', '') or '').lower()
    cities = user_prefs.get('cities') or []
    countries = user_prefs.get('location_countries') or []
    if cities or countries:
        if not loc and not job_meta.get('location_scope'):
            checks.append(("Location", None))
        else:
            hit = any(any(p.strip("%") in loc for p in taxonomy.city_patterns(c)) for c in cities) if loc else False
            if not hit and countries:
                scopes = {taxonomy.COUNTRY_TO_SCOPE.get(str(c).strip().lower(), str(c).strip().lower())
                          for c in countries}
                hit = (job_meta.get('location_scope') or '') in scopes
            checks.append(("Location", hit or "remote" in loc))

    modes = {str(m).strip().lower() for m in (user_prefs.get('modes') or [])}
    if modes:
        wa = str(job_meta.get('work_arrangement') or '')
        if not wa:
            wa = "remote" if "remote" in loc else ("hybrid" if "hybrid" in loc else "")
        if not wa:
            checks.append(("Work mode", None))
        else:
            office = bool(modes & {"office", "in office or hybrid", "hybrid", "in office", "on_site", "onsite"})
            checks.append(("Work mode", (wa == "remote" and "remote" in modes) or (wa in ("hybrid", "on_site") and office)))

    if user_prefs.get('needs_sponsorship'):
        vs = job_meta.get('visa_supported')
        if vs is True:
            checks.append(("Sponsorship", True))
        elif vs is False or job_meta.get('requires_local_residence') is True:
            checks.append(("Sponsorship", False))
        else:
            checks.append(("Sponsorship", None))

    grad = user_prefs.get('grad_year')
    batches = job_meta.get('grad_years') or []
    if grad and batches:
        try:
            checks.append(("Graduation year", int(grad) in batches))
        except (TypeError, ValueError):
            pass

    known = [(label, ok) for label, ok in checks if ok is not None]
    return {
        "met": sum(1 for _, ok in known if ok),
        "of": len(known),
        # D2 (#444): the hover breakdown lists every ask with a tick, so the met ones are named
        # too, in the order the person set them.
        "hit": [label for label, ok in known if ok],
        "missed": [label for label, ok in known if not ok],
        "silent": [label for label, ok in checks if ok is None],
    }
