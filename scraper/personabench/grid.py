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


# --- edge personas --------------------------------------------------------------------------
# Profiles the grid's regular cells never produce, each one a shape that has broken a feed
# before or that ranking changes tend to forget. Reported as their own table (run.py), so the
# grid's means stay comparable with older reports.
EDGES = {
    "career switcher, 6y software to product, US": {
        "categories": ["product"], "location_countries": ["us"], "cities": ["new york"], "work_auth": {"us": ["citizen"]},
        "employment_types": ["full_time"], "education": "bachelors", "education_status": "completed", "stage": "professional",
        "exp": [5, 8], "field_of_study": "cs", "skills": ["sql", "python", "jira"]},
    "remote only, design, India": {
        "categories": ["design/product_design"], "location_countries": ["in"], "cities": ["remote"], "modes": ["remote"],
        "work_auth": {"in": ["citizen"]}, "employment_types": ["full_time"], "education": "bachelors",
        "education_status": "completed", "stage": "professional", "exp": [1, 3], "field_of_study": "design",
        "skills": ["figma"]},
    "needs sponsorship everywhere, final year data, US only": {
        "categories": ["data_ai/data"], "location_countries": ["us"], "work_auth": {"us": ["need_sponsorship"]},
        "employment_types": ["internship", "new_grad_program", "full_time"], "education": "masters",
        "education_status": "pursuing", "stage": "in_college", "exp": [0, 1], "grad_year": _YEAR + 1, "grad_month": 5,
        "field_of_study": "statistics", "skills": ["python", "sql"]},
    "part-time student, hospitality, UK": {
        "categories": ["hospitality"], "location_countries": ["uk"], "cities": ["london"], "work_auth": {"uk": ["citizen"]},
        "employment_types": ["part_time"], "education": "high_school", "education_status": "pursuing",
        "stage": "in_college", "exp": [0, 1], "grad_year": _YEAR + 2, "field_of_study": "culinary"},
    "freelancer, media, India": {
        "categories": ["media"], "location_countries": ["in"], "cities": ["mumbai"], "work_auth": {"in": ["citizen"]},
        "employment_types": ["freelance", "contract"], "education": "bachelors", "education_status": "completed",
        "stage": "professional", "exp": [2, 4], "field_of_study": "film_media", "skills": ["video editing"]},
    "leadership track, 7y engineering, US": {
        "categories": ["engineering/software"], "location_countries": ["us"], "work_auth": {"us": ["citizen"]},
        "employment_types": ["full_time"], "education": "masters", "education_status": "completed",
        "stage": "professional", "exp": [6, 9], "leadership_track": True, "field_of_study": "cs"},
    "two countries, finance, Germany and UK": {
        "categories": ["finance"], "location_countries": ["de", "uk"], "work_auth": {"de": ["citizen"], "uk": ["authorised"]},
        "employment_types": ["full_time"], "education": "masters", "education_status": "completed",
        "stage": "professional", "exp": [2, 4], "field_of_study": "finance"},
    "cleared citizen, public sector, US": {
        "categories": ["public"], "location_countries": ["us"], "work_auth": {"us": ["citizen", "clearance"]},
        "employment_types": ["full_time"], "education": "bachelors", "education_status": "completed",
        "stage": "professional", "exp": [4, 8], "field_of_study": "public_policy"},
    "school leaver apprentice, trades, UK": {
        "categories": ["trades"], "location_countries": ["uk"], "work_auth": {"uk": ["citizen"]},
        "employment_types": ["apprenticeship", "full_time"], "education": "high_school", "education_status": "completed",
        "stage": "professional", "exp": [0, 0], "field_of_study": "iti_electrical"},
    "returner after a gap, nursing, part time, Canada": {
        "categories": ["healthcare/nursing"], "location_countries": ["ca"], "work_auth": {"ca": ["citizen"]},
        "employment_types": ["part_time"], "education": "bachelors", "education_status": "completed",
        "stage": "professional", "exp": [4, 8], "field_of_study": "nursing"},
}


def with_edges(grid: dict) -> dict:
    out = dict(grid)
    for name, prof in EDGES.items():
        out[f"edge:{name}"] = {"cell": ("edge", name), "variant": "edge", "profile": prof}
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
