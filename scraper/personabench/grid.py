"""The persona grid.

Every cell is one plausible person: a field they want, a stage of career, a country they live
in, whether they may already work there, and what they studied. Profiles use the exact keys
onboarding saves (user_preferences), so the engine reads them as it reads a real account.

16 field roots x 6 stages = 96 cells. Home country and study field are assigned per cell
deterministically so every root is seen from several countries and every stage from several
fields, without the 96 x N cross-product that would make a weekly run slow. Cells whose study
field does not match their target field are included on purpose: the field-of-study gates
exist for them.
"""
import datetime

# root -> (category picks, a matching field of study, a mismatched one, skills)
ROOTS = {
    "engineering": (["engineering/software", "engineering/software/backend"], "cs", "fine_arts", ["python", "java", "sql"]),
    "data_ai": (["data_ai/data", "data_ai/ai_ml"], "statistics", "psychology", ["python", "sql", "pytorch"]),
    "design": (["design/product_design", "design"], "design", "cs", ["figma", "user research"]),
    "product": (["product"], "management", "physics", ["roadmapping", "sql"]),
    "finance": (["finance/accounting", "finance"], "finance", "fine_arts", ["excel", "financial modelling"]),
    "business": (["business/sales", "business/marketing"], "marketing", "chemistry", ["crm", "salesforce"]),
    "operations": (["operations"], "management", "fine_arts", ["supply chain", "excel"]),
    "healthcare": (["healthcare/nursing", "healthcare"], "nursing", "cs", ["patient care"]),
    "legal": (["legal/counsel", "legal"], "llb", "cs", ["contract drafting"]),
    "people": (["people"], "hr", "physics", ["recruiting"]),
    "education": (["education"], "bed", "cs", ["lesson planning"]),
    "public": (["public"], "public_policy", "cs", ["policy analysis"]),
    "trades": (["trades"], "iti_electrical", "management", ["electrical wiring"]),
    "hospitality": (["hospitality"], "culinary", "cs", ["customer service"]),
    "media": (["media"], "film_media", "cs", ["video editing"]),
    "environment": (["environment"], "agronomy", "fine_arts", ["soil testing", "environmental impact assessment"]),
}

# stage -> profile fields. Years are [lo, hi] as onboarding stores them.
_YEAR = datetime.date.today().year
STAGES = {
    "student_y2": {"stage": "in_college", "status": "Student", "education_status": "pursuing", "exp": [0, 1],
                   "grad_year": _YEAR + 2, "grad_month": 6, "employment_types": ["internship"]},
    "final_year": {"stage": "in_college", "status": "Student", "education_status": "pursuing", "exp": [0, 1],
                   "grad_year": _YEAR + 1, "grad_month": 5, "employment_types": ["internship", "new_grad_program", "full_time"]},
    "new_grad": {"stage": "professional", "education_status": "completed", "exp": [0, 1],
                 "grad_year": _YEAR, "grad_month": 6, "employment_types": ["full_time", "new_grad_program"]},
    "early": {"stage": "professional", "education_status": "completed", "exp": [1, 3], "employment_types": ["full_time"]},
    "mid": {"stage": "professional", "education_status": "completed", "exp": [4, 8], "employment_types": ["full_time"]},
    "senior": {"stage": "professional", "education_status": "completed", "exp": [9, 15], "employment_types": ["full_time"]},
}

# country, city, work-auth status. Cycled across cells; the last two need sponsorship abroad.
HOMES = [
    ("in", "bengaluru", "citizen"), ("us", "new york", "citizen"), ("uk", "london", "citizen"),
    ("de", "berlin", "citizen"), ("sg", "singapore", "citizen"), ("ae", "dubai", "work_permit"),
    ("ca", "toronto", "citizen"), ("au", "sydney", "citizen"),
]
ABROAD = {"in": "us", "us": "ca", "uk": "de", "de": "nl", "sg": "au", "ae": "uk", "ca": "us", "au": "sg"}

EDUCATION_BY_STAGE = {"student_y2": "bachelors", "final_year": "bachelors", "new_grad": "bachelors",
                      "early": "bachelors", "mid": "masters", "senior": "masters"}


def cell_id(root: str, stage: str) -> str:
    return f"{root}:{stage}"


def build(include_variants: bool = True) -> dict:
    """{persona_id: {"cell": (root, stage), "variant": str, "profile": {...}}}"""
    out = {}
    for i, (root, (cats, study, other_study, skills)) in enumerate(ROOTS.items()):
        for j, (stage, fields) in enumerate(STAGES.items()):
            country, city, status = HOMES[(i + j) % len(HOMES)]
            base = {
                **{k: v for k, v in fields.items()},
                "categories": cats, "cities": [city], "location_countries": [country],
                "work_auth": {country: [status]}, "education": EDUCATION_BY_STAGE[stage],
                "field_of_study": study, "skills": skills,
            }
            out[f"{cell_id(root, stage)}:home"] = {"cell": (root, stage), "variant": "home", "profile": base}
            if not include_variants:
                continue
            abroad = ABROAD[country]
            out[f"{cell_id(root, stage)}:abroad"] = {"cell": (root, stage), "variant": "abroad", "profile": {
                **base, "location_countries": [country, abroad],
                "work_auth": {country: [status], abroad: ["need_sponsorship"]}}}
            out[f"{cell_id(root, stage)}:offfield"] = {"cell": (root, stage), "variant": "offfield", "profile": {
                **base, "field_of_study": other_study}}
    return out


def with_handwritten(grid: dict) -> dict:
    """The grid plus tests/personas.py, so every audited real persona is benchmarked too."""
    try:
        from tests.personas import PERSONAS
    except Exception:
        return grid
    out = dict(grid)
    for name, spec in PERSONAS.items():
        out[f"hand:{name}"] = {"cell": ("hand", name), "variant": "hand", "profile": spec["profile"]}
    return out


# --- dev/test split and weekly labelling rotation ------------------------------------------
TEST_FRACTION_PERCENT = 20


def split_of(persona_id: str) -> str:
    """'test' for a fixed 20% of personas, chosen by a hash of the id so it never depends on
    run order, grid size or anyone's judgement. Tune on dev, report on test, once
    (research/README.md rule 3). Adding personas never moves an existing one."""
    import hashlib
    return "test" if int(hashlib.sha1(persona_id.encode()).hexdigest(), 16) % 100 < TEST_FRACTION_PERCENT else "dev"


def week_slice(persona_ids: list, week_index: int, per_run: int = 15) -> list:
    """The `per_run` personas to label in week `week_index`: a stable hash-ordered cycle, so
    every persona is reached once per len/per_run weeks and consecutive weeks never repeat."""
    import hashlib
    order = sorted(persona_ids, key=lambda i: hashlib.sha1(("order:" + i).encode()).hexdigest())
    n = len(order)
    if n == 0:
        return []
    start = (week_index * per_run) % n
    return [order[(start + k) % n] for k in range(min(per_run, n))]
