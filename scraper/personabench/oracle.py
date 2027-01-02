"""Row-by-row eligibility judge and proxy interest grade.

Written from the product's stated eligibility rules (docs/ARCHITECTURE.md §8.1, docs/dashboard.md
"Who can realistically be considered"), one row at a time in plain Python. It deliberately does
not import feed_index's vectorised gate: the point is two independent implementations of one
specification, so a difference is a bug in one of them.

judge(row, profile) -> (verdict, reason)
    verdict is "ineligible" when a STATED fact rules the person out, "eligible" otherwise.
    Facts the classifier only guessed never make a row ineligible here, the same rule the
    feed must follow (a deduction never excludes).

grade(row, profile) -> 0 | 1 | 2
    The proxy for "how interested would they be" until gold labels exist:
    2  in a field they picked AND a place they named (or remote open to them)
    1  in a picked field's family / root, OR their field somewhere else they could work
    0  anything else

A row is a dict with the jobs columns the judge reads: role_type, yoe_min, education_req,
inferred_signals, title, category_path, location_scopes, location_scope, location,
visa_supported, visa_likelihood, hires_globally, work_arrangement.
"""
import re

EDUCATION_LADDER = ("high_school", "diploma", "bachelors", "masters", "phd")
EDU_ALIASES = {"md": "phd", "jd": "phd"}
SPONSOR_MIN = 0.45
SENIOR_TITLE_RE = re.compile(
    r"\b(?:vp|vice president|chief|head of|managing director|director|principal(?!'s)|distinguished"
    r"|senior(?!\s+(?:living|care|citizens?|center|centre|housing))|sr\.?|staff\s+(?:software|data|ml|machine|"
    r"research|security|platform|backend|frontend|engineer|scientist)|engineering manager|general manager)\b", re.I)
_GRAD_WORD_RE = re.compile(r"\b(?:graduate|apprentice(?:ship)?|working student|werkstudent|praktik|stagiaire|internship)", re.I)
ENTRY_WORD_RE = re.compile(r"\b(?:junior|jr|entry[\s-]?level|trainee|fresher|new\s+grad|graduate\s+program|intern)\b", re.I)

# The gate TABLES are product data shared with the engine (feed_index); the LOGIC below is
# this module's own, so the two implementations still check each other.
try:
    from feed_index import OPEN_INSIDE, SOFT_GATES, STRICT_GATES, STUDY_SUBS, STUDY_TOPS
except Exception:  # pragma: no cover - numpy-less environments
    STRICT_GATES = {"healthcare/physician": {"mbbs"}, "healthcare/nursing": {"nursing", "mbbs"},
                    "healthcare/veterinary": {"veterinary"}, "legal/counsel": {"law"}, "legal/litigation": {"law"}}
    SOFT_GATES, OPEN_INSIDE, STUDY_SUBS, STUDY_TOPS = {}, (), {}, set()


def _study(p: dict) -> set:
    """{family, sub} of the persona's field of study (empty when unknown)."""
    raw = str(p.get("field_of_study") or "").strip().lower()
    if raw in STUDY_SUBS:
        return {raw, STUDY_SUBS[raw]}
    return {raw} if raw in STUDY_TOPS else set()


def _under(cat: str, path: str) -> bool:
    return cat == path or cat.startswith(path + "/")


def _manager_title(title: str) -> bool:
    try:
        import taxonomy
        return taxonomy.names_people_management(title)
    except Exception:
        return False


NEW_GRAD_HORIZON_MONTHS = 18


def _months_to_grad(p: dict):
    import datetime
    try:
        y, m = int(p.get("grad_year")), int(p.get("grad_month") or 6)
    except (TypeError, ValueError):
        return None
    t = datetime.date.today()
    return (y - t.year) * 12 + (m - t.month)


def _studying(p: dict) -> bool:
    lo = (p.get("exp") or [0])[0] or 0
    return (p.get("stage") == "in_college" or p.get("education_status") == "pursuing") and lo < 2


def _inferred(row: dict) -> set:
    return set(row.get("inferred_signals") or [])


def _edu_rank(level: str) -> int:
    level = EDU_ALIASES.get((level or "").lower(), (level or "").lower())
    return EDUCATION_LADDER.index(level) if level in EDUCATION_LADDER else -1


def _row_scopes(row: dict) -> set:
    scopes = set(row.get("location_scopes") or [])
    if not scopes and row.get("location_scope"):
        scopes = {row["location_scope"]}
    return {s for s in scopes if s}


def _scope(code: str) -> str:
    """Onboarding stores ISO-ish country codes ('in'); rows store scopes ('india')."""
    try:
        import taxonomy
        return taxonomy.COUNTRY_TO_SCOPE.get(code, code)
    except Exception:
        return code


def _authorised(p: dict) -> set:
    return {_scope(c) for c, st in (p.get("work_auth") or {}).items()
            if st and any(s != "need_sponsorship" for s in st)}


def _wants_sponsor(p: dict) -> set:
    return {_scope(c) for c, st in (p.get("work_auth") or {}).items() if st and "need_sponsorship" in st}


def judge(row: dict, p: dict) -> tuple[str, str]:
    inf = _inferred(row)
    title = row.get("title") or ""
    rt = row.get("role_type") or ""
    yoe = row.get("yoe_min")
    lo, hi = (list(p.get("exp") or [0, 99]) + [99])[:2]

    # Education: a stated requirement above theirs.
    need, have = _edu_rank(row.get("education_req")), _edu_rank(p.get("education"))
    if have >= 0 and need > have and not ({"education"} & inf):
        return "ineligible", f"education {row.get('education_req')} > {p.get('education')}"

    # Years: stated and above their range (one year of stretch above two years). Placeholder
    # years only escape when the level is a placeholder too (both guessed: nothing stated).
    if yoe is not None and yoe >= 0 and not {"experience", "seniority"} <= inf:
        slack = 0 if hi <= 1 else 1
        if yoe > hi + slack:
            return "ineligible", f"years {yoe} > {hi}+{slack}"

    studying = _studying(p)
    if studying:
        if SENIOR_TITLE_RE.search(title) and not ENTRY_WORD_RE.search(title):
            return "ineligible", "senior title for a student"
        if _manager_title(title) and not ENTRY_WORD_RE.search(title):
            return "ineligible", "people-manager title for a student"
        if rt in ("mid", "senior", "lead_exec") and "seniority" not in inf:
            return "ineligible", f"stated level {rt} for a student"
    elif lo >= 2 and rt == "new_grad":
        return "ineligible", "new-grad programme for 2+ years"
    months = _months_to_grad(p)
    if rt == "new_grad" and months is not None and months > NEW_GRAD_HORIZON_MONTHS \
            and "new_grad_program" not in (p.get("employment_types") or []):
        return "ineligible", "new-grad programme while far from graduating"
    if not studying and lo >= 1 and rt == "internship":
        return "ineligible", "internship for an experienced professional"
    if hi <= 2 and not studying and SENIOR_TITLE_RE.search(title) and rt != "internship" \
            and not ENTRY_WORD_RE.search(title):
        return "ineligible", "senior title for 0-2 years"

    # Where they may work. A row naming no place cannot be judged and stays eligible, unless it
    # refuses sponsorship or asks for residence: then it is open where its employer hires
    # (`employer_scopes`, the countries of the employer's other live roles, when the caller
    # supplies them).
    scopes = _row_scopes(row) - {"unspecified", "multiple", ""}
    auth = _authorised(p)
    # Someone with no authorised country at all (they need sponsorship wherever they named)
    # is judged the same way, with an empty home: the feed runs their routes with one too.
    refuses = row.get("visa_supported") is False or row.get("requires_local_residence") is True
    if refuses and auth and "employer_scopes" in row and (not scopes or scopes <= {"remote"}):
        if not (set(row["employer_scopes"] or ()) & auth) and row.get("hires_globally") is not True:
            return "ineligible", "refuses sponsorship; employer hires elsewhere"
    if scopes and (auth or _wants_sponsor(p)) and not (scopes & auth) and "remote" not in scopes:
        sponsor_ok = bool(scopes & _wants_sponsor(p)) and (
            row.get("visa_supported") is True or (row.get("visa_supported") is None
                                                  and (row.get("visa_likelihood") or 0) >= SPONSOR_MIN))
        if not sponsor_ok and row.get("hires_globally") is not True:
            return "ineligible", f"not authorised in {sorted(scopes)[:3]}"

    # Field-of-study gates: a field whose qualification is the job (strict), or that needs the
    # study field OR proof of work (soft: two of their skills in the posting, one at a startup).
    cat = row.get("category_path") or ""
    study = _study(p)
    real = "education_field" in inf or (row.get("education_req") not in (None, "", "unspecified")
                                        and "education" not in inf)
    picks = p.get("categories") or []
    picked = any(_under(cat, c) or _under(c, cat) for c in picks)
    if study and real and cat and not picked:
        for gate, allowed in STRICT_GATES.items():
            if _under(cat, gate) and not (study & set(allowed)):
                return "ineligible", f"{gate} needs its qualification"
        text = (title + " " + " ".join(row.get("tech_stack") or [])).lower()
        hits = sum(1 for sk in (p.get("skills") or []) if sk and sk.lower() in text)
        proof = hits >= 2 or (row.get("org_type") == "startup" and hits >= 1)
        if not proof and not any(_under(cat, o) for o in OPEN_INSIDE):
            for gate, allowed in SOFT_GATES.items():
                if _under(cat, gate) and not (study & set(allowed)):
                    return "ineligible", f"{gate} needs the study field or two matching skills"
    return "eligible", ""


GRADE_VERSION = "g2"   # g1: field and place only; g2: RUBRIC.md r1 (field, place AND level)

# The rungs a persona asks for, by stage, and the rungs one step either side (RUBRIC.md r1:
# "2 ... at their level", "1 ... a level one step off").
# new_grad and junior are one rung: both are the first full-time job.
_RUNG = {"internship": 0, "new_grad": 1, "junior": 1, "mid": 2, "senior": 3, "lead_exec": 4}


def _wanted_levels(p: dict) -> set:
    lo, hi = (list(p.get("exp") or [0, 99]) + [99])[:2]
    if _studying(p):
        months = _months_to_grad(p)
        kinds = set(p.get("employment_types") or [])
        out = {"internship"}
        if (months is not None and months <= NEW_GRAD_HORIZON_MONTHS) or kinds & {"new_grad_program", "full_time"}:
            out |= {"new_grad", "junior"}
        return out
    if hi <= 1:
        return {"new_grad", "junior"}
    if hi <= 3:
        return {"junior", "mid"}
    if hi <= 8:
        return {"mid", "senior"}
    return {"senior", "lead_exec"}


def level_distance(row: dict, p: dict) -> int:
    """0 at the persona's level, 1 one rung off, 2 further. A level the classifier only guessed
    says nothing, so the title decides: for someone studying or with at most a year, a title
    with no entry word ("Product Analyst") is one rung off, and "Intern" or "Graduate" in it is
    theirs; for anyone further in, a title with no level word is at their level."""
    rt = row.get("role_type") or ""
    if rt == "founding_engineer":
        rt = "senior"
    if rt not in _RUNG:
        return 0
    if "seniority" in _inferred(row):
        hi = (list(p.get("exp") or [0, 99]) + [99])[1]
        early = _studying(p) or hi <= 1
        if not early or ENTRY_WORD_RE.search(row.get("title") or "") or _GRAD_WORD_RE.search(row.get("title") or ""):
            return 0
        return 1
    wanted = _wanted_levels(p)
    if rt in wanted:
        return 0
    gap = min(abs(_RUNG[rt] - _RUNG[w]) for w in wanted)
    return min(gap, 2)


def _field_distance(cat: str, picks: list) -> int:
    """0 a field they picked, 1 the same top-level field or one next to it
    (taxonomy.ADJACENT_ROOTS, product data shared with the engine), 2 anything else."""
    if not cat:
        return 2
    if any(cat == c or cat.startswith(c + "/") for c in picks):
        return 0
    try:
        import taxonomy
        hops = taxonomy.root_distances(picks).get(cat.split("/")[0])
    except Exception:
        hops = 0 if cat.split("/")[0] in {c.split("/")[0] for c in picks} else None
    return 1 if hops is not None and hops <= 1 else 2


def grade(row: dict, p: dict, version: str = "") -> int:
    """RUBRIC.md r1 as a rule: 2 = picked field, named place, at their level; 1 = exactly one of
    those three a step off (a neighbouring field, the same field somewhere else they could work,
    or a level one rung away); 0 = anything further. `version="g1"` gives the earlier proxy,
    which ignored level and gave a neighbouring field 0, for comparing with older reports."""
    if (version or GRADE_VERSION) == "g1":
        return grade_g1(row, p)
    fd = _field_distance(row.get("category_path") or "", p.get("categories") or [])
    scopes = _row_scopes(row)
    places = {_scope(c) for c in (p.get("location_countries") or [])}
    loc = (row.get("location") or "").lower()
    city_hit = any(c and c in loc for c in (p.get("cities") or []))
    pl = 0 if (city_hit or bool(scopes & places) or "remote" in scopes
               or row.get("work_arrangement") == "remote") else 1
    lv = level_distance(row, p)
    if fd >= 2 or lv >= 2:
        return 0
    off = fd + pl + lv
    return 2 if off == 0 else 1 if off == 1 else 0


def grade_g1(row: dict, p: dict) -> int:
    cat = row.get("category_path") or ""
    picks = p.get("categories") or []
    exact_field = any(cat == c or cat.startswith(c + "/") for c in picks)
    roots = {c.split("/")[0] for c in picks}
    near_field = exact_field or (cat.split("/")[0] in roots if cat else False)
    scopes = _row_scopes(row)
    places = {_scope(c) for c in (p.get("location_countries") or [])}
    loc = (row.get("location") or "").lower()
    city_hit = any(c and c in loc for c in (p.get("cities") or []))
    in_place = city_hit or bool(scopes & places) or ("remote" in scopes or row.get("work_arrangement") == "remote")
    if exact_field and in_place:
        return 2
    if near_field:
        return 1
    return 0
