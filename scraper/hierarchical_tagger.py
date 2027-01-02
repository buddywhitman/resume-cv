import re
from typing import Dict, Any, List, Optional, Tuple

import inference
from sector_adapters import (
    DOMAIN_MATCHERS as _SHARED_DOMAIN_MATCHERS,
    _extend_with_intl as _add_intl,
    _extend_with_supplementary as _add_supp,
)
# One copy of the "this word isn't being used as a rank" rule, shared with taxonomy.py's
# own ladder. Two hand-maintained copies of one rule is exactly how the domain lists in
# this file and sector_adapters.py silently drifted apart.
from taxonomy import (strip_non_rank_senses, classify_employment_type,
                      names_people_management, staffs_entry_programme,
                      title_rank_numeral)

# ---------------------------------------------------------------------------
# HIERARCHICAL PROGRESSIVE TAGGING & PARAMETERIZATION ENGINE
# ---------------------------------------------------------------------------

# The 8 domains shared with sector_adapters.py's DOMAIN_MATCHERS come from there - this
# used to be an independent hand-copied set of the same 8 regexes that had already
# drifted (sector_adapters' "tech" pattern recognized asic/rtl/digital-verification
# roles that this file's copy didn't). This file additionally classifies two domains
# sector_adapters deliberately doesn't (hardware_engineering, hr_people - the dashboard's
# domain filter UI only offers sector_adapters.SECTOR_DOMAINS' 8 buckets, so those two
# would have nowhere to filter to there), layered on top of the shared ones.
# The two domains defined here rather than in sector_adapters go through _add_intl too -
# without it they stayed English-only while every shared domain gained non-English
# vocabulary, so "Personalreferent", "Elektroniker" and "人事担当" matched nothing and fell
# through to the default.
PRIMARY_DOMAINS = {
    **_SHARED_DOMAIN_MATCHERS,
    **_add_supp(_add_intl({
        "hardware_engineering": re.compile(r"\b(hardware|electrical|mechanical|mechatronics|aerospace|civil|structural|industrial|materials|chemical|petroleum)\b", re.I),
        "hr_people": re.compile(r"\b(hr|hris|human\s+resources|recruiter|recruiting|sourcer|talent\s+acquisition|people\s+ops|people\s+operations|training|learning\s+and\s+development|payroll|compensation\s+(?:&|and)\s+benefits|total\s+rewards|employee\s+relations|onboarding\s+specialist)\b", re.I),
    })),
}

# "new_grad" is a distinct tier, not a synonym for junior: a junior role wants 1-2 years
# of professional experience, a new-grad role wants none and is aimed at people finishing
# study. Conflating them is the difference between a graduating student seeing the roles
# meant for them and not. Measured before this existed: "New College Grad - Photolithography
# Process Engineer" classified as **mid, 2 YOE** (152 such rows), "Fresher Software
# Developer" as mid, "Software Engineer, Early Career" as mid.
#
# Ordering in this dict is the precedence order - the first match wins (see the loop
# below), so the most specific/strongest signals must come first.
EXP_LEVELS = {
    # Real internships. "trainee" deliberately does NOT live here on its own: in India
    # "Graduate Engineer Trainee" and "Management Trainee" are full-time new-grad
    # programmes, not internships, and were being filed as internships.
    "internship": re.compile(
        r"\b(intern|interns|internships?|co-?op|apprentice|apprenticeships?|summer\s+(analyst|associate|intern))\b"
        # The same rung as titled across Europe and Latin America: German working students
        # and interns, French/Spanish/Portuguese/Italian/Polish interns.
        r"|\b(werkstudent(in)?|praktikant(in)?|praktikum|stagiaire|pasante|becari[oa]|estagi[aá]ri[oa]|"
        r"est[aá]gio|stagista|tirocinante|tirocinio|sta[zż]ysta|praktykant(ka)?)\b"
        r"|\b(?:nurs(?:e|ing)|student|pharmacy|medical)\s+externs?\b|\bexternships?\b|\bindustrial\s+placement\b|\bplacement\s+(student|year)\b"
        # German/French/Spanish/Japanese apprenticeships and dual-study places.
        r"|\b(ausbildung|azubi|auszubildende[rn]?|duales?\s+studium|dual\s+student|alternance|"
        r"alternante?|apprenti(e)?s?|contrat\s+d.apprentissage|contrat\s+de\s+professionnalisation|"
        r"aprendiz|tirocin\w+)\b|\u30a4\u30f3\u30bf\u30fc\u30f3", re.I),
    "lead_exec": re.compile(r"\b(vp|vice\s+president|director|head\s+of|chief|managing\s+director|partner|principal)\b|^general\s+counsel\b", re.I),
    # "General Counsel" in any form (Associate/Assistant/Deputy GC) is a senior legal
    # post; without this "Associate General Counsel" read as junior off "associate".
    "senior": re.compile(
        r"\b(senior|sr\.?|staff|lead|principal|architect|general\s+counsel|distinguished\s+(engineer|scientist))\b"
        r"|\b(engineering|general|group(\s+product)?)\s+manager\b|\b(engineering|technical)\s+fellow\b", re.I),
    "new_grad": re.compile(
        r"\bnew\s+(college\s+|university\s+)?grad(uate)?s?\b"
        r"|\brecent\s+grad(uate)?s?\b"
        r"|\b(university|college)\s+grad(uate)?s?\b"
        r"|\bcampus\s+(hire|hiring|recruit\w*|program(me)?|placement)\b"
        r"|\b20\d{2}\s+campus\b"
        r"|\bearly[\s-]?career\b|\bearly[\s-]?in[\s-]?career\b"
        r"|\bentry[\s-]?level\b"
        r"|\bgrad(uate)?\s+(program(me)?|scheme|rotation(al)?|development\s+program(me)?)\b"
        r"|\bfreshers?\b|\bfresh\s+grad(uate)?s?\b"
        # Bare "trainee" too: "Software Developer Trainee", "Trainee Accountant" and
        # "Junior Managers Program (Trainee)" are entry-level programmes, and landing them
        # in `mid` (which is what happened) is the worst of both worlds. `internship` is
        # matched first, so "Graduate Engineer Internship/Co-op" still reads as an
        # internship rather than being caught here.
        r"|\btrainees?\b|\bGET\b"
        # "Graduate Engineer"/"Graduate Analyst" is the standard UK/India new-grad title.
        # Deliberately excludes assistant/researcher/student, which are academic posts.
        r"|\bgraduate\s+(engineer|analyst|developer|associate|consultant|scientist)s?\b"
        r"|\bclass\s+of\s+20\d{2}\b"
        r"|\bcampus\s+20\d{2}\b"
        # The same rung in other languages: first-job seekers and fresh graduates.
        r"|\b(berufseinsteiger(in)?|berufsstart|absolvent(in)?en?|young\s+professionals?|"
        r"jeunes?\s+dipl[o\u00f4]m[e\u00e9]e?s?|d[e\u00e9]butante?s?|egresad[oa]s?|"
        r"rec[e\u00e9]m[\s-]formad[oa]s?|neolaureat[oa]|primeiro\s+emprego|primer\s+empleo)\b"
        r"|\u65b0\u5352|\u7b2c\u4e8c\u65b0\u5352", re.I),
    "mid": re.compile(r"\b(mid|level\s*2|level\s*ii|sde\s*2|swe\s*ii)\b", re.I),
    "junior": re.compile(r"\b(junior|jr\.?|entry|associate|graduate|sde\s*[-]?\s*[1i]\b|swe\s*[-]?\s*[1i]\b|engineer\s+i\b|analyst\s+i\b|developer\s+i\b)\b", re.I),
}

# Front-line titles whose usual entry point is no experience (store, warehouse, care,
# service counter, office support). Only ever a GUESS for a posting that states neither a
# level nor years; a title naming people management overrides it (see the guard below).
_ENTRY_FAMILY_RE = re.compile(
    r"\b(assistant|cashier|clerk|receptionist|crew\s+member|team\s+member|store\s+associate|"
    r"sales\s+associate|helper|aide|attendant|picker|packer|sorter|stocker|barista|"
    r"busser|dishwasher|caregiver|care\s+worker|courier|delivery\s+(driver|associate)|"
    r"call\s+center|customer\s+service\s+representative|postbote|zusteller|aushilfe|minijob|"
    r"sortierer|vendedor(a)?|cajer[oa]|repartidor(a)?|"
    r"warehouse\s+(worker|person|operative|operator|labou?rer|team\s+member|material\s+handler)|material\s+handler|store\s?person|cycle\s+counter|"
    r"(food|cocktail|banquet|restaurant|wine|beverage)\s+server|greeter|hostess|(restaurant|f&b|food\s+and\s+beverage)\s+host|bus\s+person|"
    r"(food|butler|bar)\s+runner|(line|prep|kitchen|hospital|pantry|fry|grill)\s+cook|kitchen\s+(porter|steward|hand)|room\s+attendant|housekeeper|"
    r"cleaner|janitor|custodian|environmental\s+services\s+(technician|tech|worker)|(general|farm)\s+labou?rer)\b"
    # "Server" and "Cook" alone: "SQL Server Administrator" is neither.
    r"|^\s*(servers?|cook|host)\s*(?=$|[-–|/,(:])", re.I)
# "Assistant" titles that are senior posts in their own right.
_NOT_ENTRY_FAMILY_RE = re.compile(
    r"\b(executive\s+(?:assistant|housekeeper)|(?:head|lead|senior)\s+(?:housekeeper|custodian|cook|server|greeter)|assistant\s+(professor|principal|vice|general|director|chief|"
    r"superintendent|controller|treasurer|editor|conductor|attorney|counsel|dean|curator))\b", re.I)

# The posting's own word for it: "What you'll need: entry level experience", "This is an entry-level role".
_ENTRY_STATED_RE = re.compile(r"\bentry[\s-]level\s+experience\b|\bthis\s+is\s+an?\s+entry[\s-]level\b", re.I)

# Roles *about* campus/graduate hiring are not themselves campus/graduate roles. Without
# this guard "Campus Recruiter" and "Early Career Talent Development Programs Specialist"
# (both real live rows) get filed as new-grad openings and pollute exactly the feed
# students rely on.
_CHIP_DESIGN_RE = re.compile(
    r"\b(ic|asic|soc|rtl|vlsi|silicon|chip|analog|mixed[\s-]?signal|layout|"
    r"physical\s+design|standard\s+cell|dft|semiconductor)\b", re.I)
_CONTENT_OPS_RE = re.compile(
    r"\bcontent\s+(moderat\w*|review\w*)\b|\bmoderator\b|\btrust\s*&?\s*safety\b", re.I)

_HIRING_FUNCTION_RE = re.compile(
    r"\b(recruit\w*|talent\s+acquisition|sourcer|hr\s+|people\s+ops|"
    r"program(me)?\s+(manager|lead|coordinator)|talent\s+development)\b", re.I)

# Order is precedence - the first match wins. Hybrid is checked before remote because
# "Hybrid or Remote" and "San Francisco, CA (Hybrid) (Remote)" describe a hybrid role that
# also allows remote days; reading them as fully remote overstates the flexibility.
WORK_ARRANGEMENTS = {
    # "mobiles Arbeiten" is the German contract term for working partly from home.
    "hybrid": re.compile(r"\b(hybrid|hybride|h[íi]brido|ibrido|partial(?:ly)?\s+remote|"
                         r"mobiles\s+arbeiten|deels\s+thuis)\b", re.I),
    # "home based"/"home office"/"telecommute" were missing, so 796 live rows that state
    # remote working in their location string were tagged "unspecified" - the Work-mode
    # filter simply couldn't see them.
    "remote": re.compile(
        r"\b(remote(?![\s-]+(?:sensing|friendly|monitoring))|work\s+from\s+home|wfh|anywhere|virtual|home[\s-]?based|"
        r"home\s?office|telecommut\w*|telework\w*|fully[\s-]?remote|"
        r"remoto|teletrabajo|t[ée]l[ée]travail|thuiswerk\w*|zdaln\w+)\b"
        r"|リモート|在宅勤務|远程|재택", re.I),
    # "WFO" (work from office) is how Indian postings say it; "field-based" roles are
    # out on the road, which is the opposite of remote for anyone filtering on it.
    "on_site": re.compile(r"\b(on-site|onsite|on\s+site|in-office|in[\s-]person|office[\s-]based|"
                          r"work\s+from\s+office|wfo|field[\s-]based|site[\s-]based|"
                          r"vor\s+ort|presencial|pr[äa]senz|sur\s+site|in\s+sede)\b", re.I),
}

# In a description the same words are mostly about something else: "take this virtual tour of
# our plasma center", "HCP include remote and onsite staff", "home-based care", "hybrid cloud",
# and USAJOBS' own "Telework eligible No / Remote job No". Those tagged on-site clinical roles
# remote (about 15% of healthcare), and remote roles count as a match for every city. So the
# broad patterns read only the title and location; a description has to describe the job.
# The label most job pages print: "Workplace type: Hybrid", "Work Location: Remote", "Lieu de travail : sur site".
_WORK_LABEL = (r"\b(?:work(?:ing|place)?\s+(?:location|type|mode|model|arrangement|setting|style)|workplace|location(?:\s+type)?|"
               r"remote\s+type|arbeitsort|arbeitsmodell|lieu\s+de\s+travail|modalidad(?:\s+de\s+trabajo)?|modalidade)\s*[:\-\u2013]\s*"
               r"(?:fully\s+|100\s*%\s*)?")
# 1-4 office or home days is hybrid; five is simply on-site.
_DAYS = (r"\b(?:[1-4]|one|two|three|four|deux|trois|zwei|drei)(?:\s*(?:-|\u2013|to|or|\u00e0|bis)\s*(?:[1-4]|two|three|four))?\+?\s+"
         r"(?:\([1-4]\)\s+)?(?:days?|jours?|tage?)")
_A_WEEK = r"\s*(?:(?:a|per|each|every|par|pro|/)\s*|/)(?:week|semaine|woche)"
_OUR_OFFICE = r"(?:in|at|from|out\s+of)\s+(?:the\s+|our\s+|an?\s+)(?:[\w.,&'-]+\s+){0,4}?(?:office|site|studio|hub|hq|headquarters|lab)s?\b"
_ONSITE = r"(?:in[\s-]?office|on[\s-]?site|in[\s-]person|in\s+the\s+office)"
_HOME = r"(?:(?:from|at)\s+home|remote(?:ly)?|t[\u00e9e]l[\u00e9e]travail|home[\s-]?office|wfh)"
_ONE_TO_FOUR = rf"(?:\s*\(?(?:for\s+|up\s+to\s+|at\s+least\s+|a\s+minimum\s+of\s+|minimum\s+|around\s+|about\s+|on\s+average\s+)*{_DAYS})"

_WORK_DESC = {
    "hybrid": re.compile(
        rf"{_WORK_LABEL}hybrid\b|#li\s?-\s?hybrid\b|"
        r"\b(?:role|position|job|opportunity)\s+is\s+(?:(?:currently|fully|a|100%)\s+){0,2}hybrid\b(?=\s*(?:[.,;:(\n]|$|and\s+(?:you|requires)|with\s|in\s|at\s|from\s))|"
        r"\bhybrid[\s-]+(?:role|position|work\w*|schedule|model|arrangement|opportunity|basis|setup|set-up|policy|pattern|remote)\b|"
        rf"{_DAYS}(?:{_A_WEEK})?\s+{_OUR_OFFICE}|{_DAYS}{_A_WEEK}\s+(?:of\s+)?(?:working\s+|work\s+)?(?:{_ONSITE}|{_HOME})|"
        rf"{_DAYS}\s+(?:of\s+|working\s+|de\s+)*{_HOME}(?:\s+work(?:ing)?)?\b|"
        rf"\b{_ONSITE}(?:\s+(?:at|in)\s+[^.;:]{{3,45}}?,?)?{_ONE_TO_FOUR}{_A_WEEK}|\b{_HOME}(?:\s+work(?:ing)?)?{_ONE_TO_FOUR}|"
        r"\b(?:up\s+to\s+)?[1-8]0\s*%\s+(?:remote|home[\s-]?office|t[\u00e9e]l[\u00e9e]travail|in[\s-]office)\b|"
        r"\b(?:split|mix|combination|balance|blend)\s+(?:\w+\s+){0,3}?(?:between\s+|of\s+)?(?:working\s+)?(?:from\s+)?"
        r"(?:home|remote(?:ly)?)\s+and\s+(?:in[\s-]office|on[\s-]?site|(?:the\s+|our\s+)?office)\b|"
        r"\bpart(?:ly|ially)\s+remote\b|\bmobiles\s+arbeiten\b|\bt[\u00e9e]l[\u00e9e]travail\s+partiel\b", re.I),
    # Only words about the job. "WFH stipend", "flexibility of remote working", "some team members work remotely" and
    # "work from anywhere for 4 weeks" are perks at offices: of 131 hybrid and on-site roles read as remote against the
    # employers' own field (1 January 2027), almost all were one of those.
    "remote": re.compile(
        rf"#li\s?-\s?remote\b|{_WORK_LABEL}remote\b(?!\s*(?:/|or)\s*(?:on|in|hybrid))|"
        r"\b(?:fully|100\s*%|completely|entirely)[\s-]+(?:remote|distributed)\b(?!\s+(?:exercise|interview|process|onboarding|assessment))|"
        r"\bremote[\s-]+(?:role|position|job|opportunity|first|based|employee|contract)\b|"
        r"\b(?:role|position|job|opportunity)\s+is\s+(?:\w+\s+){0,2}?remote\b(?!\s*(?:/|or)\s*(?:on|in|hybrid))|"
        r"\bopen\s+to\s+remote\s+(?:candidates|applicants)\b|"
        r"\b(?:role|position|job)\s+can\s+be\s+(?:performed|done|based|worked)\s+remotely\b|"
        r"\b(?:will|can|must|you)\s+work\s+(?:fully\s+)?(?:remotely|from\s+home)\b"
        r"(?!\s+(?:when|some|part|occasional|if|as\s+needed|on\s+(?:mon|tue|wed|thu|fri)|and\s+(?:in|at|from)))|"
        r"\bwork(?:ing)?[\s-]+from[\s-]+home\s+(?:role|position|job|opportunity)\b|\bwfh\s+(?:role|position|job)\b|\btelecommut(?:e|ing)\s+(?:role|position|job)\b|"
        r"\bwork\s+from\s+anywhere\b(?!\s*(?:\(|for\b|up\s+to|weeks?|days?|month|polic|\d|one|two|three|four))|"
        r"\bremote(?:ly)?\s+(?:within|from|anywhere|in)\s+(?:the\s+)?[a-z]|"
        r"\b(?:trabajo|trabalho)\s+(?:100\s*%\s*)?remoto\b|\b100\s*%\s*(?:home[\s-]?office|t[\u00e9e]l[\u00e9e]travail|remoto)\b|"
        r"\bt[\u00e9e]l[\u00e9e]travail\s+complet\b", re.I),
    # Bare "onsite" in a description is too often a perk ("onsite gym", "onsite parking"),
    # so the description has to say the JOB is on site, or that the person must be.
    "on_site": re.compile(
        rf"#li\s?-\s?on-?site\b|{_WORK_LABEL}(?:on[\s-]?site|in[\s-]person|in[\s-]office|office[\s-]based|sur\s+site|vor\s+ort)\b|"
        r"\b(?:fully|100\s*%|entirely)\s+(?:on[\s-]?site|in[\s-]office|office[\s-]based|in[\s-]person)\b|"
        r"\b(?:on[\s-]?site|in[\s-]person|in[\s-]office|office[\s-]based)\s+(?:role|position|job|basis|only|presence|culture)\b|"
        r"\b(?:on[\s-]?site|in[\s-]office|office[\s-]based)\s+work\w*\b|"
        r"\b(?:hospital|clinic|warehouse|plant|factory|store|site|school|lab|laboratory|campus|restaurant)[\s-]based\s+(?:role|position|job)\b|"
        r"\bthis\s+(?:is\s+an?\s+)?(?:role|position|job)\s+is\s+(?:based\s+)?(?:fully\s+)?"
        r"(?:on[\s-]?site|in[\s-]office|in[\s-]person|office[\s-]based)\b|"
        r"\bwork(?:ing)?\s+(?:from\s+(?:the\s+|our\s+)?office|in[\s-]person|on[\s-]?site\s+(?:in|at|from)\s+(?:the|our)?)\b|\bwfo\b|"
        r"\((?:on[\s-]?site|in[\s-]office|in[\s-]person)\)|"
        r"\bwork\s+is\s+performed\s+(?:in|at)\s+(?:an?|our|the)\s+(?:\w+\s+){0,2}?(?:warehouse|plant|factory|hospital|clinic|office|store|kitchen|laborator\w+|manufacturing)\b|"
        rf"\b(?:5|five)\s+days\s*(?:{_A_WEEK})?\s+(?:{_OUR_OFFICE}|{_ONSITE})|"
        rf"\b{_ONSITE}\s+(?:5|five)\s+days{_A_WEEK}|"
        rf"\b{_OUR_OFFICE}\s+(?:5|five)\s+days{_A_WEEK}|"
        r"\bmust\s+(?:be\s+able\s+to\s+)?(?:work|report)\s+(?:on[\s-]?site|in[\s-]person|in\s+(?:the|our)\s+office)\b|"
        r"\b(?:vor\s+ort|presencial)\b", re.I),
}
_WORK_NEGATED = re.compile(
    r"\b(?:telework\s+eligible|remote\s+job|remote\s+work|remote)\s*[:\-]?\s*no\b|"
    r"\bnot\s+(?:an?\s+)?(?:remote|hybrid)\b|\bno\s+(?:remote|hybrid)\b|"
    r"\b(?:if|unless|isn['\u2019]t)\s+(?:\w+\s+){0,4}?(?:remote|hybrid)(?:\s+or\s+(?:remote|hybrid))?\b(?:\s+(?:role|position|job|work\w*|schedule|setup))?|"
    r"\b(?:not|cannot|can['\u2019]?t|unable\s+to|don['\u2019]t)\s+(?:currently\s+)?(?:be\s+)?(?:eligible|available|suitable|open|accommodate|offer|support|provide|allow)\s+"
    r"(?:for\s+|to\s+|as\s+)?(?:an?\s+)?(?:\w+[\s-]+){0,2}?(?:remote|hybrid)\b[\s-]*\w*|"
    r"\b(?:experience|expertise|comfortable|success|background)\s+(?:with|of|in|managing|leading|working\s+in)\s+(?:an?\s+)?(?:\w+\s+){0,2}?(?:hybrid|remote)(?:\s*(?:/|or|and)\s*(?:hybrid|remote))?[\s-]+\w+|"
    r"\b(?:remote|hybrid)\s+(?:work\s+)?(?:is\s+)?not\s+(?:available|possible|permitted|an\s+option|offered)\b", re.I)


_WORKPLACE_LABEL = {"remote": "Remote", "hybrid": "Hybrid", "on_site": "On-site"}
_MARKED_RE = re.compile(r"\((remote|hybrid|on-site)\)", re.I)


def workplace_type(raw) -> str:
    """'remote', 'hybrid', 'on_site' or '' for what a board's own workplace field says: "OnSite", "ORA_HYBRID",
    "Hybrid Job", "remote-location". '' when it says nothing, or something else."""
    w = re.sub(r"[^a-z]", "", str(raw or "").lower())
    if "hybrid" in w:
        return "hybrid"
    if "remote" in w:
        return "" if re.search(r"no[nt]?remote|eligible|optional|occasional|partial|possible", w) else "remote"
    return "on_site" if re.search(r"onsite|inoffice|inperson|officebased", w) else ""


def with_workplace(location: str, raw) -> str:
    """The location with the board's own workplace type on its main place: "Austin, TX (Hybrid); Denver, CO".

    It travels in the location because that is what every later pass keeps and reads: a description is fetched and
    replaced on its own schedule. Nothing is added when the text says it already."""
    kind, where = workplace_type(raw), (location or "").strip()
    if not kind:
        return where
    main, sep, rest = where.partition(";")
    if kind.replace("_", "") in re.sub(r"[^a-z]", "", main.lower()):
        return where
    label = _WORKPLACE_LABEL[kind]
    return f"{main} ({label}){sep}{rest}" if main else ("Remote" if kind == "remote" else "")


def classify_work_arrangement(title: str, location: str = "", description: str = "") -> str:
    # The employer's own field beats every word around it: a "Remote Sensing Engineer" in "Austin, TX (On-site)".
    marked = {m.lower().replace("-", "_") for m in _MARKED_RE.findall(location or "")}
    for kind in ("hybrid", "remote", "on_site"):
        if kind in marked:
            return kind
    head = f"{title or ''} {location or ''}"
    for w_id, pat in WORK_ARRANGEMENTS.items():
        if pat.search(head):
            return w_id
    desc = _WORK_NEGATED.sub(" ", description or "")
    for w_id, pat in _WORK_DESC.items():
        if pat.search(desc):
            return w_id
    return "unspecified"


# Cheap substring hints per skill, derived from each pattern's own literals. The gate
# only has to be a superset of what the regex can match - the regex still decides.
TECH_KEYWORD_HINTS = {
    "python": ("python",), "pytorch": ("pytorch",), "cuda": ("cuda",), "rust": ("rust",),
    "cpp": ("c++", "cpp"), "java": ("java",), "go": ("go", "golang"), "swift": ("swift",),
    "kotlin": ("kotlin",), "javascript": ("javascript", "js", "node"),
    "typescript": ("typescript",), "fpga": ("fpga",), "react": ("react",),
    "vue": ("vue",), "angular": ("angular",), "aws": ("aws",),
    "gcp": ("gcp", "google cloud"), "azure": ("azure",),
    "kubernetes": ("k8s", "kubernetes"), "docker": ("docker",),
    "llm": ("llm", "transformer", "gpt", "rag", "genai"),
    "sql": ("sql", "postgres", "mysql"), "nosql": ("nosql", "mongodb", "cassandra"),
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
    # Bare \bgo\b matches the English verb, which is everywhere in job copy ("go-to-market",
    # "ready to go live", "go the extra mile"). It made Go the #1 skill on the B2B hiring-
    # intelligence dashboard at 35,737 roles - ahead of Python - while tagging "Relief
    # Security Officer" and "Commercial Account Executive" as Go programmers. Measured:
    # only 37% of go-tagged rows had a technical title, against 71-80% for python/rust/js/ts.
    # An analyst spots that in one glance and stops trusting the whole dataset.
    #
    # Same discipline taxonomy.py already applies to "IB"/"AP": an ambiguous short token
    # has to stay glued to something that only occurs in the right context. Precision over
    # recall here on purpose - "in Go, at scale" is not matched, because it is genuinely
    # indistinguishable from "ready to go, then".
    "go": re.compile(
        r"\bgolang\b"
        r"|\bgo\s+(?:lang|programming|language|developer|engineer|dev|services?|microservices?)\b"
        r"|(?:^|[,/|(\[\n;])\s*go\s*(?=[,/|)\]\n;]|$)"
        r"|\bgo\s*/\s*[a-z]"
        r"|[a-z]\s*/\s*go\b",
        re.I,
    ),
    # "swift" is an adjective ("swift resolution"): 3,945 live rows, 34% of them trades and
    # hospitality. The language only counts beside an Apple/mobile word, SwiftUI, or alone in a list.
    "swift": re.compile(
        r"\bswiftui\b|\bswift\s+(?:programming|language|developer|engineer|code|concurrency|package)\b"
        r"|\b(?:ios|objective-c|xcode|kotlin|android|macos|apple)\b[^.\n]{0,40}\bswift\b"
        r"|\bswift\b[^.\n]{0,40}\b(?:ios|objective-c|xcode|kotlin|android|macos|apple)\b"
        r"|(?:^|[,/|(\[\n;])\s*swift\s*(?=[,/|)\]\n;]|$)", re.I),
    "kotlin": re.compile(r"\bkotlin\b", re.I),
    "javascript": re.compile(r"\b(javascript|js|node\.js|nodejs)\b", re.I),
    # Not bare "ts": this index is full of defence employers (Raytheon, Boeing, Lockheed,
    # BAE) whose postings say "TS/SCI clearance", which would tag every one of them as a
    # TypeScript role. Nobody writes "TS" for TypeScript in a job ad anyway.
    "typescript": re.compile(r"\btypescript\b", re.I),
    "fpga": re.compile(r"\bfpga\b", re.I),
    # "react" is a verb ("react quickly to change"); the library is never followed by one.
    "react": re.compile(r"\breact(?:\.?js)?\b(?!\s+(?:to|quickly|calmly|appropriately|promptly|swiftly|"
                        r"effectively|well|positively|fast|accordingly|when|under)\b)", re.I),
    "vue": re.compile(r"\bvue\b", re.I),
    "angular": re.compile(r"\bangular\b", re.I),
    "aws": re.compile(r"\baws\b", re.I),
    "gcp": re.compile(r"\b(gcp|google\s+cloud)\b", re.I),
    "azure": re.compile(r"\bazure\b", re.I),
    "kubernetes": re.compile(r"\b(k8s|kubernetes)\b", re.I),
    "docker": re.compile(r"\bdocker\b", re.I),
    # Bare "transformer" is an electrical transformer and bare "rag" a cleaning rag: both
    # tagged utility and facilities roles as LLM work.
    "llm": re.compile(r"\b(llms?|gpt|genai|large\s+language\s+models?|generative\s+ai|"
                      r"transformer\s+(?:model|architecture|network)s?|rag\s+(?:pipeline|system|architecture|application)s?|"
                      r"retrieval[\s-]augmented)\b", re.I),
    "sql": re.compile(r"\b(sql|postgres|mysql|postgresql)\b", re.I),
    "nosql": re.compile(r"\b(nosql|mongodb|cassandra)\b", re.I)
}

# Enterprise vendors, merged in from vendors.py. The 23 entries above are developer
# languages and clouds - enough to match a candidate to a job, blind to the question the
# B2B product is sold on ("is Snowflake winning accounts against Databricks"). Kept in a
# separate module because that list is a market taxonomy that will churn with the market,
# while the list above is stable.
from vendors import VENDOR_PATTERNS as _VENDOR_PATTERNS, VENDOR_HINTS as _VENDOR_HINTS
TECH_KEYWORDS.update(_VENDOR_PATTERNS)
TECH_KEYWORD_HINTS.update(_VENDOR_HINTS)


# ---------------------------------------------------------------------------
# SKILLS, FOR EVERY FIELD
# ---------------------------------------------------------------------------
# The list above only knew software, so a nurse, an electrician, a sales rep or a chef
# got an empty skills list and nothing to match a profile against. The vocabulary here is
# taxonomy.SKILL_AREAS - the ~470 skills onboarding already offers across all 24 areas -
# so a skill a person picks and a skill a posting names are the same thing.
#
# Matchers are derived from each label ("Accounting (GAAP/IFRS)" -> accounting | GAAP |
# IFRS; "PLC / SCADA" -> PLC | SCADA). Labels whose plain form is an ordinary word or a
# letter ("C", "R", "Spring", "Sketch", "Unity", "Assembly") are left to `_SKILL_EXTRAS`,
# which glues them to context - the same discipline as the `go` rule above. "Ways of
# working" (communication, time management...) is in every posting's boilerplate and
# would tag everything, so it is skipped.
from taxonomy import SKILL_AREAS as _SKILL_AREAS  # noqa: E402

_SKILL_SKIP_AREAS = {"ways_of_working"}
_SKILL_SKIP_WORDS = {"c", "r", "go", "nx", "spring", "sketch", "unity", "assembly", "rag"}
# Parenthesised acronyms that are not skill names on their own.
# GCP is Google Cloud for a developer and Good Clinical Practice for a trial coordinator: the
# acronym alone says nothing, so only the spelled-out name matches the clinical skill.
_SKILL_SKIP_ACRONYMS = {"STA", "PMS", "CPT", "SAP", "DFT", "PLM", "GCP",
                        # "dem" is German for "the", and NPS is also the National Park Service.
                        # "sen" is a word in Swedish, Polish and Turkish.
                        "DEM", "NPS", "SEN"}

# key -> (pattern, hint tokens). A hint is a whole word that every match must contain;
# the gate below checks it against the posting's word set, so a skill the text never
# mentions costs one set lookup.
_SKILL_EXTRAS = {
    "net promoter score": (r"\bnet\s+promoter\b|\bnps\s+(?:scores?|surveys?|results?|targets?|programs?|programmes?)\b"
                           r"|\b(?:csat|ces)\b\W+(?:and\s+|or\s+)?nps\b|\bnps\b\W+(?:and\s+|or\s+)?(?:csat|ces)\b",
                           ("promoter", "nps")),
    "special educational needs": (r"\bspecial\s+education(?:al)?\s+needs\b|\bsen\b[\s/]+(?:teach\w*|school\w*|pupils?|students?"
                                  r"|support|department|provision|tutors?|lead|coordinator|experience|needs|children)\b"
                                  r"|\bsend\s+(?:teach\w+|schools?|pupils|provision|department|coordinator|tutors?)\b",
                                  ("special", "sen", "send")),
    # The Scaled Agile Framework, not "a safe environment".
    "safe": (r"\bscaled\s+agile\b|\bsafe\s+(?:agil\w+|scrum|framework|methodolog\w+|certifi\w+|practitioner|practice\s+consultant|po\s*/?\s*pm|rte|[456]\.\d)\b"
             r"|\b(?:agile|scrum|kanban|waterfall)\b[^.\n]{0,40}[,/(]\s*safe\b(?=\s*(?:[,/).;]|or\b|$))|\bsafe\s*[,/]\s*(?:agile|scrum|kanban|less)\b", ("safe", "scaled")),
    # The test library, not the Polish for "is".
    "jest": (r"\bjest\b[\s\S]{0,60}\b(?:javascript|typescript|react|redux|angular|vue|svelte|node|cypress|mocha|jasmine|enzyme|vitest|playwright|selenium|storybook|webpack|testing\s+library|unit[\s-]+test\w*|rtl)\b"
             r"|\b(?:javascript|typescript|react|redux|angular|vue|svelte|node|cypress|mocha|jasmine|enzyme|vitest|playwright|selenium|storybook|webpack|testing\s+library|unit[\s-]+test\w*|rtl)\b[\s\S]{0,60}\bjest\b", ("jest",)),
    # The animation tool, not the French for a river bank.
    "rive": (r"\brive\b.{0,80}\b(?:lottie|figma|framer|after\s+effects|spline)\b"
             r"|\b(?:lottie|figma|framer|after\s+effects|spline)\b.{0,80}\brive\b", ("rive",)),
    "r": (r"\br\s+(?:programming|language|studio)\b|\brstudio\b"
          r"|\b(?:python|sql|sas|stata|matlab)\s*(?:,|/|or|and)\s*r\b(?![&-])", ("r", "rstudio")),
    # "rag" is also a cleaning rag; the retrieval technique names a pipeline or its neighbours.
    "rag": (r"\brag\s+(?:pipeline|system|architecture|application)s?\b|\bretrieval[\s-]augmented\b"
            r"|\brag\b(?=[^.\n]{0,60}\b(?:llm|embeddings?|vector|retrieval))", ("rag", "retrieval")),
    "assembly": (r"\bassembly\s+language\b|\b(?:x86|arm|mips|risc-v)\s+assembly\b", ("assembly",)),
    "spring": (r"\bspring\s+(?:boot|framework|mvc|cloud)\b", ("spring",)),
    "sketch": (r"\bsketch\s*(?:,|/|or|and)\s*(?:figma|adobe|invision)\b"
               r"|\b(?:figma|xd|invision)\s*(?:,|/|or|and)\s*sketch\b", ("sketch",)),
    "unity": (r"\bunity\s*(?:3d|engine|developer)\b|\bunity3d\b"
              r"|\bunity\s*(?:/|,|or|and)\s*unreal\b|\bunreal\s*(?:/|,|or|and)\s*unity\b", ("unity", "unity3d", "unreal")),
    "crm": (r"\bcrm\b|\bsalesforce\b|\bhubspot\b|\bzoho\s+crm\b", ("crm", "salesforce", "hubspot", "zoho")),
    "cold outreach": (r"\bcold\s+(?:call\w*|email\w*|outreach)\b", ("cold",)),
    "lead generation": (r"\blead\s+gen(?:eration)?\b", ("lead",)),
    "pipeline management": (r"\bpipeline\s+(?:management|generation)\b"
                            r"|\bmanag\w*\s+(?:a|your|the)\s+(?:sales\s+)?pipeline\b",
                            ("pipeline", "manage", "managing", "manages")),
    "b2b sales": (r"\bb2b\s+(?:sales|selling)\b|\b(?:saas|enterprise|inside|field|solution|consultative)\s+sales\b",
                  ("b2b", "saas", "enterprise", "inside", "field", "solution", "consultative")),
    "quota attainment": (r"\bquotas?\b", ("quota", "quotas")),
    "customer service": (r"\bcustomer\s+service\b", ("customer",)),
    "cash handling": (r"\bcash\s+handling\b|\bhandl\w*\s+cash\b", ("cash", "handle", "handling", "handles")),
    "point of sale": (r"\bpoint[\s-]of[\s-]sale\b|\bpos\s+(?:system|terminal|software)s?\b", ("point", "pos")),
    "food & beverage service": (r"\bfood\s+(?:&|and)\s+beverage\b|\bf\s?&\s?b\b", ("food", "f")),
    "food safety": (r"\bfood\s+(?:safety|hygiene|handler'?s?)\b|\bhaccp\b|\bservsafe\b",
                    ("food", "haccp", "servsafe")),
    "forklift operation": (r"\bforklifts?\b|\breach\s+trucks?\b|\bpallet\s+jacks?\b",
                           ("forklift", "forklifts", "reach", "pallet")),
    "commercial driver's license": (r"\bclass\s+[abc]\s+(?:cdl|licen[cs]e)\b|\bhgv\b|\blgv\b",
                                    ("class", "hgv", "lgv")),
    "first aid / cpr certification": (r"\bfirst\s+aid\b|\bcpr\b|\bbls\b|\bacls\b",
                                      ("first", "cpr", "bls", "acls")),
    "patient care": (r"\bpatient\s+care\b|\bdirect\s+care\b|\bbedside\b", ("patient", "direct", "bedside")),
    "phlebotomy": (r"\bphlebotom\w*\b|\bvenipuncture\b", ("phlebotomy", "phlebotomist", "venipuncture")),
    "medication administration": (r"\bmedication\s+administration\b|\badminister\w*\s+medications?\b",
                                  ("medication", "administer", "administering")),
    "electronic health records": (r"\bemr\b|\bepic\s+(?:ehr|emr|systems?)\b|\bcerner\b", ("emr", "epic", "cerner")),
    "welding": (r"\bweld(?:er|ers|ing|s)?\b|\b(?:mig|tig)\s+weld\w*", ("weld", "welder", "welders", "welding", "welds", "mig", "tig")),
    "plumbing": (r"\bplumb(?:er|ers|ing)\b", ("plumber", "plumbers", "plumbing")),
    "carpentry": (r"\bcarpent(?:er|ers|ry)\b|\bjoinery?\b", ("carpenter", "carpenters", "carpentry", "joiner", "joinery")),
    "electrical wiring & installation": (r"\belectrical\s+(?:wiring|installations?)\b|\bwiring\b", ("electrical", "wiring")),
    "hvac installation & repair": (r"\bhvac\b", ("hvac",)),
    "blueprint reading": (r"\b(?:read|interpret)\w*\s+(?:blueprints|schematics|technical\s+drawings)\b|\bblueprints?\b",
                          ("read", "reading", "interpret", "interpreting", "blueprint", "blueprints")),
    "machinery maintenance": (r"\b(?:preventive|preventative|machine|equipment)\s+maintenance\b",
                              ("preventive", "preventative", "machine", "equipment")),
    "lesson planning": (r"\blesson\s+plan\w*\b", ("lesson",)),
    "curriculum design": (r"\bcurriculum\s+(?:design|development)\b", ("curriculum",)),
    "advanced excel": (r"\badvanced\s+excel\b|\b(?:ms|microsoft)\s+excel\b|\bexcel\s+(?:spreadsheets?|sheets?|files?|macros?|skills|formulas?)\b"
                       # Not the verb: "where everyone can excel" was in every Databricks opening.
                       r"|(?<!\bto )(?<!\bcan )(?<!\bwill )(?<!\bwho )(?<!\byou )(?<!\bwe )(?<!'ll )(?<!’ll )(?<!\bthey )(?<!\bmust )(?<!\bshould )"
                       r"(?<!\bcould )(?<!\bmay )(?<!\beveryone )(?<!\bpeople )(?<!\bthem )(?<!\bteams )(?<!\bteam )\bexcel\b(?!\s+(?:in|at|as|within|under|by)\b)"
                       r"|\bvlookup\b|\bpivot\s+tables?\b", ("advanced", "ms", "microsoft", "excel", "vlookup", "pivot")),
    "ms office": (r"\b(?:ms|microsoft)\s+office\b|\bmicrosoft\s+365\b", ("ms", "microsoft")),
    "financial modelling": (r"\bfinancial\s+model(?:l)?ing\b", ("financial",)),
    "accounting software": (r"\btally(?:\s*erp|\s*prime)?\b|\bquickbooks\b|\bxero\b", ("tally", "quickbooks", "xero")),
    "bookkeeping": (r"\bbook[\s-]?keeping\b", ("bookkeeping", "book")),
    "social media strategy": (r"\bsocial\s+media\b", ("social",)),
    "content writing": (r"\bcontent\s+(?:writing|creation)\b", ("content",)),
    "inventory management": (r"\binventory\s+(?:management|control)\b|\bstock\s+(?:control|management)\b",
                             ("inventory", "stock")),
    "data entry": (r"\bdata\s+entry\b", ("data",)),
    "front desk & guest services": (r"\bfront\s+(?:desk|office)\b|\bguest\s+(?:services|relations)\b",
                                    ("front", "guest")),
    "housekeeping operations": (r"\bhousekeeping\b", ("housekeeping",)),
    "culinary skills": (r"\bculinary\b|\bknife\s+skills\b", ("culinary", "knife")),
    "bartending": (r"\bbartend\w*\b|\bmixolog\w*\b", ("bartending", "bartender", "bartenders", "mixology", "mixologist")),
    "retail merchandising": (r"\b(?:visual\s+)?merchandis\w*\b", ("visual", "merchandising", "merchandiser", "merchandise")),
}


_WORD_RE = re.compile(r"[a-z0-9]+")


def _skill_key(label: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", label).strip().lower()


def _skill_phrase_re(alt: str) -> str:
    words = []
    for w in alt.lower().split():
        words.append(r"(?:&|and)" if w == "&" else re.escape(w).replace(r"\-", r"[\s-]?"))
    return r"(?<![\w+#])" + r"\s+".join(words) + r"(?![\w+#])"


def _build_skill_patterns():
    have = {re.sub(r"[^a-z0-9]", "", k) for k in TECH_KEYWORDS}
    out = {}
    for area, _label, items in _SKILL_AREAS:
        if area in _SKILL_SKIP_AREAS:
            continue
        for label in items:
            key = _skill_key(label)
            if key in _SKILL_EXTRAS or key in out:
                continue
            if re.sub(r"[^a-z0-9]", "", key) in have or key in _SKILL_SKIP_WORDS:
                continue
            alts = [a.strip() for a in re.split(r"\s+/\s+", key) if len(a.strip()) >= 3]
            for inner in re.findall(r"\(([^)]*)\)", label):
                alts += [p for p in re.split(r"\s*[,/]\s*", inner)
                         if re.fullmatch(r"[A-Z][A-Z0-9-]{2,}", p) and p not in _SKILL_SKIP_ACRONYMS]
            if not alts:
                continue
            # Every word of at least one alternative must be in the posting: a phrase
            # whose words are not all present cannot match, and skipping it is what
            # keeps ~400 patterns affordable on a long description.
            hints = tuple({tuple(_WORD_RE.findall(a.lower())) for a in alts})
            # The text is lowercased before matching, so no re.I (measurably faster).
            out[key] = (re.compile("|".join(_skill_phrase_re(a) for a in alts)), hints)
    for key, (pat, hints) in _SKILL_EXTRAS.items():
        out[key] = (re.compile(pat), tuple((h,) for h in hints))
    return out


SKILL_PATTERNS = _build_skill_patterns()


def extract_skills(text_lower: str) -> list:
    """Every skill the posting names: the developer/vendor list, then every other field."""
    found = [t for t, pat in TECH_KEYWORDS.items()
             if _has_any(text_lower, TECH_KEYWORD_HINTS[t]) and pat.search(text_lower)]
    words = set(_WORD_RE.findall(text_lower))
    found += [k for k, (pat, hints) in SKILL_PATTERNS.items()
              if any(words.issuperset(h) for h in hints) and pat.search(text_lower)]
    return found


def names_skill(skill: str, text_lower: str) -> bool:
    """Whether the text names this one skill (extract_skills for a single skill)."""
    pat = TECH_KEYWORDS.get(skill) or (SKILL_PATTERNS.get(skill) or (None,))[0]
    return bool(pat and pat.search(text_lower))


# Sponsorship is stated in the job *description*, essentially never in the title - so
# these only ever fire for sources that hand us description text (Greenhouse, Lever,
# Ashby). Coverage is therefore partial by construction, which is exactly why
# visa_supported is tri-state: True sponsors, False explicitly refuses, None never said.
#
#
# A false "sponsors" is far more costly to an international applicant than a missed one, so
# the two sides are deliberately unequal (see detect_visa_support): a refusal is matched
# broadly, while an offer needs the EMPLOYER saying it will. Naming a visa is not an offer.
# The old offer list counted bare "h-1b", "stem opt" or "employment pass", which published
# refusals ("we do not sponsor ... (e.g. H-1B, STEM OPT)"), application-form questions and
# HR duties as "Sponsors visa (stated)".
# Fixed phrasings of refusal. _NEGATED_SPONSOR_RE below catches the free-form ones.
NO_VISA_KEYWORDS = re.compile(
    # "No OPT or Sponsorship Available" is a refusal whose words sit apart - a live row
    # matched the positive "sponsorship available" and was published as sponsoring.
    r"\bno\s+(?:\w+\s+){0,3}sponsorship\b|"
    r"\b(no\s+sponsorship|not?\s+visa\s+sponsorship|without\s+sponsorship|"
    r"(?:un(?:able|willing)|not\s+able|cannot|can\s?not|do(?:es)?\s+not|will\s+not)"
    r"\s+(?:to\s+)?(?:offer|provide|support)?\s*(?:visa\s+)?sponsor\w*|"
    r"sponsorship\s+is\s+not\s+(?:available|offered|provided)|"
    # "must be a US citizen" / "must be an Australian citizen" - the nationality sits
    # BETWEEN "a" and "citizen", so the old `must be a citizen` matched none of them.
    # Measured against eleven real refusal phrasings, this file caught one.
    r"must\s+be\s+(?:a|an)\s+(?:\w+\s+){0,3}citizen|"
    r"(?:us|u\.s\.|american|canadian|australian|uk|british|eu)\s+citizens?\s+only|"
    r"citizenship\s+(?:is\s+)?required|require\w*\s+(?:us\s+|u\.s\.\s+)?citizenship|"
    # Permanent residence is the same refusal by another name: an employer asking for a
    # green card or ILR is saying it will not sponsor. None of these were detected.
    r"green\s?card\s+holders?\s+only|must\s+(?:be\s+a\s+|hold\s+)?"
    r"(?:permanent\s+resident|green\s?card)|permanent\s+residen(?:cy|ce)\s+(?:is\s+)?required|"
    r"indefinite\s+leave\s+to\s+remain|"
    r"must\s+be\s+a\s+citizen|us\s+citizens?\s+only|citizens?\s+only|"
    r"must\s+(?:have|possess)\s+(?:the\s+)?(?:legal\s+)?right\s+to\s+work|"
    r"authori[sz]\w+\s+to\s+work\s+(?:in|within|without)|"
    # "Right to work in the UK required", "with the legal right to work in the UK", and the two-sided American form
    r"(?:with\s+(?:the\s+|a\s+)?(?:full\s+|legal\s+|valid\s+)?)right\s+to\s+work\s+in|"
    r"right\s+to\s+work\s+in\s+(?:the\s+)?[\w.]+(?:\s+\w+)?\s+(?:is\s+)?required|"
    r"(?:must|should)\s+(?:\w+\s+){0,2}have\s+current\s+and\s+future\s+(?:[\w.]+\s+){0,2}work\s+authori[sz]ation|"
    r"responsible\s+for\s+obtaining\s+(?:and\s+maintaining\s+)?(?:the\s+|their\s+own\s+)?(?:right\s+to\s+work|work\s+permit|visa)|"
    r"c2c\s+not\s+allowed|no\s+visa|"
    # "Visa sponsorship: No", "not sponsoring", "not eligible for sponsorship", "must not
    # require sponsorship now or in the future", "U.S. person" (ITAR's citizen-or-green-
    # card test) - all refusals that read as silence before.
    r"(?:visa\s+|immigration\s+)?sponsorship\s*(?:available)?\s*[:\-]\s*(?:no|none|not\s+available)|"
    r"not\s+(?:currently\s+)?sponsoring|"
    r"(?:do(?:es)?\s+not|cannot|can't|unable\s+to|will\s+not)\s+(?:offer|provide)\s+(?:visa|immigration)\s+(?:support|assistance)|"
    r"not\s+(?:in\s+a\s+position|able)\s+to\s+(?:offer|provide|support)\s+(?:visa\s+|immigration\s+)?sponsorship|"
    r"(?:not|in)eligible\s+for\s+(?:visa\s+|immigration\s+)?sponsorship|"
    r"(?:must|should)\s+not\s+(?:now\s+or\s+in\s+the\s+future\s+)?require\s+(?:visa\s+|employment\s+|immigration\s+)?sponsorship|"
    r"without\s+(?:the\s+need\s+for\s+|requiring\s+)?(?:current\s+or\s+future\s+)?(?:visa\s+|employer\s+)?sponsorship|"
    r"(?:candidates|applicants)\s+(?:who|that)\s+(?:will\s+)?(?:now\s+or\s+in\s+the\s+future\s+)?"
    r"(?:require|need)\s+(?:visa\s+)?sponsorship\s+(?:will\s+not|won't|cannot|can\s?not)\s+be\s+considered|"
    r"no\s+(?:h-?1b|visa)\s+(?:transfers?|sponsorship)|"
    r"must\s+be\s+(?:a\s+)?u\.?s\.?\s+persons?|u\.?s\.?\s+persons?\s+only)\b", re.I)
# "sponsorship" and its stand-ins, as the thing being refused or offered.
_SPONSOR_TERM = r"(?:sponsor\w*|(?:visa|immigration)\s+(?:support|assistance))"
# Words that make a sentence about immigration rather than events, degrees or clearances.
_IMMIGRATION_RE = re.compile(
    r"visa(?!\s+inc)|immigration|work\s+(?:permit|authori[sz]ation)|\bh-?1-?b\b|skilled\s+worker|"
    r"\btier\s*2\b|certificate\s+of\s+sponsorship|employment\s+pass|blue\s+card|"
    r"critical\s+skills|\blmia\b|global\s+talent|kennismigrant|skilled\s+migrant|\b482\b")
# Something else being sponsored. Only counts when no immigration word is near.
_OTHER_SPONSORSHIP_RE = re.compile(
    r"certification|certificate|qualification|\bstud(?:y|ies)\b|\bdegree|education|tuition|"
    r"training|course|apprentice|\bexam|licen[cs]|membership|\bevents?\b|\bteams?\b|"
    r"communit|\bsports?\b|conference|\bbrand|partnership|executive\s+sponsor|clinical|"
    r"\btrials?\b|\bcontent\b|advertis|marketing|charit")
_NOT_VISA_SPONSOR_RE = re.compile(
    r"sponsor\w*\s+(?:\w+[\s/]+){0,3}?clearances?\b|clearances?\s+sponsorship|"
    r"(?:company|employer|government|state|federally|employee)[\s-]+sponsored(?!\s+(?:work\s+)?visa)")
_NEGATOR = (r"(?:\bnot\b|n't\b|\bno\b|\bunable\b|\bunwilling\b|\bcannot\b|\bineligible\b|"
            r"\bunavailable\b|\bneither\b|\bnever\b|\bwithout\b)")
# A negation reaching the sponsorship word, however many words sit between ("does not provide
# immigration-related sponsorship"). It stops at words that start a different thought, so
# "no experience required, visa sponsorship available" is not a refusal.
_NEGATED_SPONSOR_RE = re.compile(
    _NEGATOR +
    r"(?:(?!\b(?:required|necessary|needed|experience|but|however|although|we\s+(?:do|can|will|"
    r"offer|sponsor|provide)\b)\b)[^:]){0,110}?\b" + _SPONSOR_TERM +
    # ... or following it: "sponsorship for this position is not currently available".
    r"|\b" + _SPONSOR_TERM + r"[^:]{0,80}?(?:\bnot\b|n't\b)\s+(?:\w+\s+){0,2}?"
    r"(?:available|offered|provided|possible|supported|considered|an\s+option|something|eligible)"
    r"|\b" + _SPONSOR_TERM + r"[^:]{0,60}?\bunavailable\b"
    r"|\b(?:sponsorship|(?:visa|immigration)\s+(?:support|assistance))\s*[:\-–]\s*(?:no\b|none\b|not\b|n/a)"
    r"|\bsponsorship\b[^:]{0,40}?\bwill\s+(?:cease|end)\b"
    r"|(?:\bunable|\bnot\s+able|\bcannot)\s+(?:to\s+)?support\s+(?:\w+\s+){0,2}?(?:candidates|applicants)\s+"
    r"(?:requiring|needing|who\s+(?:require|need))[^:]{0,40}?visa")
# "We cannot sponsor every role" limits an offer; it does not withdraw it.
_HEDGE_RE = re.compile(
    r"\b(?:for|sponsor)\s+(?:every|all|each)\s+(?:\w+\s+)?(?:role|position|candidate|job|case|situation)s?\b|"
    r"\bnot\s+all\b|\bguarantee|\bmay\s+(?:not|no\s+longer)\b")
# A clause describing who the applicant is, whose "not" refuses nothing.
_APPLICANT_NOT_RE = re.compile(
    r"\bbut\s+not\s+limited\s+to\b|\bnot\s+only\b|\bwhether\s+or\s+not\b|"
    r"\bif\s+(?:you|an?\s+applicant|applicants?|candidates?)\s+(?:do(?:es)?\s+not|don't|are\s+not|"
    r"aren't|have\s+not|haven't)\b[^,]{0,100},|"
    r"\b(?:who|that)\s+(?:do(?:es)?\s+not|don't)\s+(?:\w+\s+){0,2}(?:have|hold|possess)\b"
    r"[^,]{0,80}?(?=\b(?:will|may|would|can|require|need)\b)")
# An application-form question asks about the applicant and states nothing.
_QUESTION_RE = re.compile(r"\?\W*$|^\W*(?:will|do|does|are|is|can|would|have)\s+you\b|your\s+answer\s+to\s+this\s+question")
# A field the employer filled in ("Available for Work Visa Sponsorship? No") is a statement.
# "Yes No" is the applicant's unfilled dropdown.
_ANSWERED_FIELD_RE = re.compile(
    r"\b((?:is\s+)?(?:available\s+for\s+(?:work\s+)?(?:visa\s+)?sponsorship|(?:visa\s+)?sponsorship\s+available))"
    r"\s*[?:]\s*(yes|no)\b(?!\s+(?:yes|no)\b)", re.I)
_FORM_WIDGET_RE = re.compile(r"--\s*no\s+answer\s*--|\bno\s+answer\b|\byes\s*,?\s+no\b|select\.\.\.|\s\*(?=\s|$)", re.I)
# A duty or a requirement of the role ("manage visa sponsorship for new hires"), or a maybe.
_NOT_AN_OFFER_RE = re.compile(
    r"\b(?:experience[d]?(?!\s+(?:level|required))|knowledge|familiar\w*|expertise|understanding|"
    r"responsib\w+|manag(?:e|es|ing)|coordinat\w+|administ\w+|oversee\w*|advis\w+|handl\w+|"
    r"liais\w+|may|might|whether|only|exclusively|treaty|permanent\s+residen\w+|green\s?card|"
    r"current\s+(?:\w+[\s-]+){0,2}visa\s+holders)\b")
_OFFER_RE = re.compile(
    # "visa sponsorship is available", "Employment Pass will be provided"
    r"(?:sponsorship|visa\s+(?:support|assistance)|immigration\s+(?:support|assistance)|"
    r"work\s+permit(?:\s+support)?|employment\s+pass|blue\s+card)(?:\s+opportunities)?"
    r"(?:\s+for\s+this\s+(?:role|position))?"
    r"\s+(?:(?:is|are|can\s+be|will\s+be)\s+)?(?:also\s+)?"
    r"(?:available|offered|provided|possible|supported|considered|on\s+offer)\b|"
    # "we offer/provide/support ... visa sponsorship"
    r"\b(?:we(?:'re|'ll)?|our\s+\w+|the\s+company)\b[^:]{0,50}?\b(?:offer|offers|offering|provide|"
    r"provides|support|supports|assist\w*\s+with|help\w*\s+with|arrange\w*)\b[^:]{0,60}?"
    r"\b(?:sponsorship|(?:visa|immigration)\s+(?:support|assistance|transfers?)|employment\s+pass|"
    r"work\s+permits?|blue\s+card)|"
    r"\b(?:benefits?|package|perks?)\b[^:]{0,40}?\binclud\w+[^:]{0,60}?visa\s+(?:sponsorship|support|assistance)|"
    r"visas?\s+(?:can|will)\s+be\s+sponsored|"
    r"\bdoes\s+(?:offer|provide)\s+(?:[\w-]+\s+){0,3}?sponsorship|"
    r"\brelocation\s+(?:package|support|assistance)\s*(?:with|and|including|,|\()\s*(?:\w+\s+)?"
    r"visa\s+(?:sponsorship|support|assistance)|"
    # "Visa sponsorship: Yes", and the two-item perk "Relocation and visa sponsorship"
    r"sponsorship\s*[:\-–]\s*(?:yes\b|available\b)|available\s+for\s+(?:work\s+)?(?:visa\s+)?sponsorship\s*:\s*yes\b|"
    r"^\W*(?:relocation\s+(?:and|&|\+)\s+visa(?:\s+(?:sponsorship|support|assistance))?|"
    r"visa(?:\s+(?:sponsorship|support))?\s+(?:and|&|\+)\s+relocation(?:\s+(?:support|assistance|package))?)\W*$|"
    # "this post is eligible for Skilled Worker sponsorship"
    r"\b(?:role|post|position|job|vacancy)\s+is\s+(?:\w+\s+)?eligible\s+for\s+(?:[\w&]+[\s/-]+){0,4}?sponsorship|"
    # NHS: "applications from job seekers who require ... sponsorship ... are welcome"
    r"\b(?:require|need)\w*\s+(?:[\w-]+\s+){0,6}?sponsorship\b[^:]{0,100}?\b(?:welcomed?|will\s+be\s+considered)\b|"
    r"\b(?:welcome|consider)s?\s+(?:applications?|candidates|applicants)\b[^:]{0,60}?"
    r"\b(?:require|need)\w*\s+(?:[\w-]+\s+){0,4}?sponsorship")
# "we sponsor", "happy to sponsor": counts only with a visa or a person as the object.
_WILL_SPONSOR_RE = re.compile(
    r"\b(?:we\s+(?:do\s+|can\s+|will\s+)?sponsor|do\s+sponsor|(?:will(?:ing\s+to)?|able\s+to|can|"
    r"happy\s+to|open\s+to|glad\s+to|prepared\s+to)\s+sponsor)\w*"
    r"(?P<object>\s+(?:the\s+right\s+|qualified\s+|eligible\s+)?(?:candidates?|applicants?|person|hire|you\b)|"
    r"\s+for\s+this\s+(?:role|position)|\W*$)?")


def _visa_segments(text: str):
    """Sentences and bullets, as written. A line that only continues the one before
    ("Visa Sponsorship:" then "No") is joined back on first."""
    text = text.replace("\u2019", "'").replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"\bun-(?=able|willing)", "un", text, flags=re.I)
    text = _ANSWERED_FIELD_RE.sub(r"\1: \2.", text)
    text = re.sub(r"\b(u\.s\.a|u\.s|u\.k|e\.g|i\.e)\.", lambda m: m.group(1).replace(".", ""), text,
                  flags=re.I)
    text = re.sub(r"([:,/])[ \t]*\n\s*|[ \t]*\n[ \t]*(?=[a-z(])", lambda m: (m.group(1) or "") + " ", text)
    text = _FORM_WIDGET_RE.sub("\n", text)
    for seg in re.split(r"(?<=[.!?])\s+|[\n;•●▪◦|]+", text):
        seg = " ".join(seg.split())
        if seg:
            yield seg


# Every pattern above needs one of these, so other sentences are skipped without running them.
_VISA_HINTS = ("sponsor", "visa", "citizen", "authoriz", "authoris", "right to work", "green", "residen",
               "remain", "c2c", "person", "immigration", "permit", "pass", "blue card")


def detect_visa_support(text: str):
    """True the employer says it sponsors, False it says it will not, None it never said.

    A refusal anywhere wins over an offer anywhere. Questions are skipped for both: they
    state nothing.
    """
    return _visa_statement(text)[0]


VISA_QUOTE_MAX = 300


def visa_quote(text: str, supported) -> Optional[str]:
    """The sentence the posting's visa tag rests on, in the employer's words, or None when the
    text no longer says what the tag says (the tag may come from a form field, not the text)."""
    verdict, said = _visa_statement(text)
    if supported is None or verdict is not supported or not said:
        return None
    if len(said) <= VISA_QUOTE_MAX:
        return said
    # A page with no punctuation is one long "sentence": keep the words around the statement.
    m = re.search(r"sponsor|visa|citizen|authori[sz]", said, re.I)
    start = max(0, (m.start() if m else 0) - VISA_QUOTE_MAX // 2)
    end = start + VISA_QUOTE_MAX
    cut = said[start:end]
    if start:
        cut = "… " + cut.partition(" ")[2]
    if end < len(said):
        cut = cut.rpartition(" ")[0] + " …"
    return cut


def _visa_statement(text: str):
    """(verdict, the sentence that decided it)."""
    offer = None
    for said in _visa_segments(text or ""):
        seg = said.lower()
        if not _has_any(seg, _VISA_HINTS) or _QUESTION_RE.search(seg):
            continue
        hedged = _HEDGE_RE.search(seg)
        fixed = NO_VISA_KEYWORDS.search(seg)
        if fixed and not (hedged and "sponsor" in fixed.group(0)):
            return False, said
        seg = _NOT_VISA_SPONSOR_RE.sub(" ", seg)
        claim = _APPLICANT_NOT_RE.sub(" ", seg)
        refusal = _NEGATED_SPONSOR_RE.search(claim)
        if refusal and not hedged and not _about_something_else(claim, refusal):
            return False, said
        if offer is None and _states_offer(claim):
            offer = said
    return (True, offer) if offer is not None else (None, None)


def _about_something_else(claim: str, m) -> bool:
    """Is the sponsorship matched here for an event, a degree, a team - not a visa?"""
    near = claim[max(0, m.start() - 60):m.end() + 60]
    return not _IMMIGRATION_RE.search(near) and bool(_OTHER_SPONSORSHIP_RE.search(near))


def _states_offer(claim: str) -> bool:
    will = _WILL_SPONSOR_RE.search(claim)
    if will and will.group("object") is None and not _IMMIGRATION_RE.search(claim):
        will = None
    for m in (_OFFER_RE.search(claim), will):
        if m:
            # Only the words around the offer: pages with no punctuation put a whole list
            # of unrelated bullets in one segment.
            # A "label:" before it starts a new thought.
            near = claim[max(0, m.start() - 60):m.start()].rsplit(":", 1)[-1] + claim[m.start():m.end() + 60]
            if not (re.search(_NEGATOR, near) or _NOT_AN_OFFER_RE.search(near)
                    or _about_something_else(claim, m)):
                return True
    return False

RELOCATION_KEYWORDS = re.compile(r"\b(relocation\s+assistance|relocation\s+package|relocation\s+provided|relocation\s+supported)\b", re.I)

# The employer says it engages people wherever they already live. This is a DIFFERENT
# fact from "remote" and from "sponsors a visa", and it is the one the feed had no way to
# express: a role hired through an employer-of-record or on a contractor agreement needs
# no work authorisation in the employer's country at all, because the employment does not
# happen there. Reported from real experience - "friends have full time jobs at US and
# Singapore SaaS companies, no discussion of visa ever" - and under the old model those
# roles were unreachable, since the international filter demanded evidence of visa
# sponsorship that such an employer has no reason to ever mention.
#
# Two families, both STATED, never inferred:
#   1. explicit geography language - "work from anywhere", "hire globally"
#   2. the named mechanism - an EOR, or one of the EOR providers by name. A posting that
#      says "we employ through Deel" has told us the whole thing.
#
# What is deliberately NOT here, and must not be added: employment_type = contract or
# freelance, "fully remote", "distributed team". A W2 staffing contract in Ohio is a
# remote contract role that still requires US work authorisation, and there are ~50,000
# contract rows in the index to get wrong. The BORDERLESS route is narrow on purpose -
# a false positive here tells someone they can take a job they legally cannot.
# "Globally distributed" was here until 3 January 2027: it is what a database, a cluster and a team are, and it made
# 418 of MongoDB's 426 openings jobs to do from anywhere. Of 478 such readings on 4,524 real postings 463 were wrong.
HIRES_GLOBALLY_KEYWORDS = re.compile(
    r"\b(work\s+from\s+anywhere|"
    r"(?:hire|employ|work\s+with)\s+(?:people\s+|talent\s+|team\s?mates\s+)?"
    r"(?:from\s+)?anywhere(?:\s+in\s+the\s+world)?|"
    r"(?:work\w*|live|living|based|located|remote(?:ly)?|hir(?:e|ing)|candidates?|applicants?|apply)\b[^.,;:\n]{0,25}\banywhere\s+in\s+the\s+world|"
    r"(?:we\s+)?hire\s+globally|hiring\s+globally|"
    r"(?:through|via|using|by|with)\s+(?:an?\s+|our\s+|the\s+)?(?:\w+\s+)?(?:employer\s+of\s+record|eor\b)|"
    r"employer\s+of\s+record\s+for\s+(?:our\s+)?(?:international|overseas|global|remote|non-us)|"
    r"(?:through|via|using)\s+(?:deel|remote\.com|oyster|velocity\s+global|papaya\s+global|multiplier|globalization\s+partners|g-?p\b)|"
    r"no\s+(?:visa|work\s+permit)\s+(?:is\s+)?required|"
    r"regardless\s+of\s+(?:where\s+you|your\s+)(?:are\s+)?(?:based|located|live))\b", re.I)
# A stated restriction beats the marketing line. Checked FIRST, same precedence rule as
# NO_VISA_KEYWORDS above: "work from anywhere in the US" contains "work from anywhere",
# and reading that as borderless is precisely the error that shows someone a role they
# cannot legally take. Live examples of this exact shape: "Remote - work from anywhere in
# the United States", "anywhere in EMEA", "work from anywhere within Canada".
NOT_ACTUALLY_GLOBAL = re.compile(
    r"anywhere\s+(?:in|within|across)\s+(?:the\s+)?"
    r"(?:us\b|u\.s\.|usa|united\s+states|uk\b|united\s+kingdom|canada|india|"
    r"emea|apac|latam|eu\b|europe|european\s+union|country|us\s+states?)", re.I)


# "You must already live here." A DIFFERENT fact from refusing sponsorship, and kept
# separate on purpose.
#
# Collapsing it into visa_supported=False was the obvious move and would have been
# wrong: "must be based in the New York metro area" is a perfectly ordinary requirement
# that a person with US work authorisation meets without thinking about it. Marking it
# as a sponsorship refusal would delete those roles from the AUTHORIZED route as well -
# the one place they belong - and that route is most of the index.
#
# Where it does decide something is the two routes that start from somewhere else:
#   * BORDERLESS is "I stay where I am". A residency requirement is an absolute no.
#   * SPONSORED is "I move there". An employer writing "must ALREADY reside in X" is
#     saying it is not handling a relocation, so in practice this is a no there too.
#
# The modal is load-bearing in every branch. "Our team is based in Berlin" and "Resident
# Physician" are not requirements on the candidate, and `resident`/`based in`/`located
# in` are far too common in ordinary posting text to match bare - "Resident" is a real
# job title in medicine, and "based in" appears in the company blurb of a large share of
# postings. Every alternative below requires an explicit obligation word.
_RESIDENCY_REQUIRED_RE = re.compile(
    # The adverbs can sit on either side of "be" - "must physically be located" and
    # "must be physically located" are both common, and allowing only the first order
    # missed live postings.
    r"\b(?:must|should|need\s+to|required\s+to|expected\s+to|has\s+to|have\s+to)\s+"
    r"(?:currently\s+|already\s+|physically\s+)*(?:be\s+)?"
    r"(?:currently\s+|already\s+|physically\s+)*"
    r"(?:reside|residing|live|living|based|located|situated)\b"
    r"|\bmust\s+(?:currently\s+)?(?:hold|have)\s+residency\b"
    r"|\bresidency\s+(?:in\s+[\w\s,]{2,30}\s+)?is\s+required\b"
    r"|\brequires?\s+residency\s+in\b"
    r"|\bmust\s+be\s+a\s+resident\s+of\b"
    r"|\bonly\s+(?:candidates\s+)?(?:currently\s+)?"
    r"(?:residing|living|based|located)\s+in\b"
    r"|\bwithin\s+commuting\s+distance\b"
    r"|\bmust\s+be\s+willing\s+to\s+relocate\s+at\s+(?:your|their)\s+own\s+expense\b",
    re.I)


def detect_requires_local_residence(text: str):
    """Tri-state, like visa_supported and hires_globally: True stated, None never said.

    Never False - a posting that does not impose a residency requirement has not stated
    that it has none, and there is nothing useful to do with the difference.
    """
    if not text:
        return None
    return True if _RESIDENCY_REQUIRED_RE.search(text) else None


# A perk: "four weeks a year to work from anywhere".
_AWAY_WEEKS_RE = re.compile(r"\b(?:\d+|one|two|three|four|five|six|eight|a\s+few|several)[\s-]+(?:additional\s+|paid\s+|extra\s+)?(?:weeks?|days?|months?)\b"
                            r"|\banywhere\W+(?:weeks?|days?|months?|program\w*|polic\w+|perk|benefit)\b", re.I)


def detect_hires_globally(text: str):
    """Tri-state, like visa_supported: True stated, None never said.

    Never returns False - a posting not saying "we hire anywhere" is silence, not a
    statement that it does not, and there is no useful action to take on the difference.
    """
    if not text:
        return None
    if NOT_ACTUALLY_GLOBAL.search(text):
        return None
    for m in HIRES_GLOBALLY_KEYWORDS.finditer(text):
        if not _AWAY_WEEKS_RE.search(text[max(0, m.start() - 45):m.end() + 40]):
            return True
    return None
SALARY_PATTERN = re.compile(r"(\$|₹|£|€)\s*\d+[\d,.]*\s*(k|k\/year|l|lakhs?|lac|pa|yr|year)?\s*(-|to)?\s*(\$|₹|£|€)?\s*\d+[\d,.]*\s*(k|k\/year|l|lakhs?|lac|pa|yr|year)?", re.I)

# E.g. "3-5 years", "10+ years"
# Years of experience, as postings actually write it.
#
# The old pattern handled exactly two shapes ("3-5 years experience", "5+ years of
# experience") and required the word "experience" immediately after the number. Measured
# against thirteen real phrasings it caught three: it missed "minimum 5 years", "at least
# 7 years", "5 yrs", "five years", "8 years in software development", "5 years'
# experience", "Experience: 5 years", "3 to 5 years of relevant experience", and every
# non-English form. That is why yoe_min had only three distinct values across the whole
# index - it was almost never read from the text, just inferred from the seniority ladder.
_YEARS_WORD = r"(?:years?|yrs?\.?|y\.?o\.?e\.?|an[o\u00f1]s?|ans|jahre?|anni|anos)"
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
    "twenty": 20,
}
_YOE_CANDIDATE = re.compile(
    # "3-5 years", "3 to 5 years", "3 a 5 anos"
    r"(?P<lo>\d{1,2})\s*\+?\s*(?:[-–—/]|to|a|bis)\s*(?P<hi>\d{1,2})\s*\+?\s*"
    + _YEARS_WORD
    # "5 years", "5+ yrs"
    + r"|(?P<n>\d{1,2})\s*(?:\+|plus)?\s*" + _YEARS_WORD
    # "five years"
    + r"|(?P<w>" + "|".join(_NUMBER_WORDS) + r")\s+" + _YEARS_WORD,
    re.I)
# A number of years only means *required experience* if the surrounding text says so.
# Without this, "founded 20 years ago" and "a 3 year programme" read as requirements.
_YOE_CONTEXT = re.compile(
    r"experien\w*|\bexp\b|erfahrung|expérience|esperienza|experiência|"
    r"minimum|min\.|at\s+least|mindestens|au\s+moins|required|require\w*|"
    r"background|track\s+record|working\s+with|hands[\s-]on", re.I)
_YOE_WINDOW = 70


# Rank words that mean "above entry" when nothing in the title says the opposite. When an
# explicit entry marker (junior, entry level, trainee, new grad) is also present, the entry
# marker is the posting's own statement of the level and these words only name the field
# ("Junior Art Director", "Junior Architect", "Entry Level Marketing Lead").
_STRONG_ENTRY_RE = re.compile(
    r"\b(junior|jr\.?|entry[\s-]?level|beginner|trainee|new\s+grad(uate)?|recent\s+grad(uate)?|"
    r"fresher|early[\s-]?career|werkstudent|graduate\s+(engineer|analyst|program\w*|scheme))\b", re.I)
_SEGMENT_SPLIT_RE = re.compile(r"\s+/\s+|\s+to\s+|\s+or\s+|\s+[-\u2013\u2014]\s+(?=\S+\s+(?:and|or|to)\s)", re.I)
_RANK_WORD_RE = re.compile(r"\b(senior|sr\.?|lead|principal|director|head|manager|architect|staff|vp)\b", re.I)
_RANGE_ENTRY_RE = re.compile(r"\b(junior|jr\.?|entry[\s-]?level|beginner)\b", re.I)
_HARD_RANK_RE = re.compile(
    r"\b(vp|vice\s+president|chief|managing\s+director|head\s+of|general\s+counsel)\b", re.I)
_SENIOR_WORD_RE = re.compile(r"\b(senior|sr\.?)(?=\W|$)", re.I)
# Postings that say outright the role is open to people without experience, with no number
# of years: "No experience required", "freshers welcome", "new grads encouraged to apply".
_OPEN_ENTRY_RE = re.compile(
    r"\bno\s+(?:prior\s+|previous\s+|relevant\s+|work\s+|professional\s+)*experience\s+"
    r"(?:is\s+)?(?:required|needed|necessary)\b"
    r"|\bfreshers?\s+(?:are\s+)?(?:welcome|can\s+apply|encouraged|eligible)\b"
    r"|\b(?:new|recent|fresh)\s+grad(?:uate)?s?\s+(?:are\s+)?(?:welcome|encouraged|can\s+apply|eligible)\b"
    r"|\bentry[\s-]level\s+(?:position|role|opportunity|candidates?)\b", re.I)


# "8+ years of engineering, including 3+ years leading a team": the three are part of the eight.
_YOE_PART_RE = re.compile(r"(?:\b(?:includ(?:ing|es?)|of\s+which)|,\s+with)\s+(?:at\s+least\s+|a\s+minimum\s+of\s+|minimum\s+)?$", re.I)
# "Preferred 5+ years managing ...", "1+ year of sales preferred": welcome, not asked for.
_YOE_SOFT_BEFORE_RE = re.compile(r"\b(?:preferred|preferably|ideally|nice\s+to\s+have|bonus)\b[\s:,\-]*(?:at\s+least\s+)?$", re.I)
_YOE_SOFT_AFTER_RE = re.compile(
    r"[^.;,\n]{0,60}?,?[ \t]*\b(?:(?:is\s+|are\s+)?(?:strongly\s+|highly\s+)?preferred(?!\s*(?:requirements?|qualifications?|skills?|experience|criteria|education|attributes|\d)\b)|a\s+plus|nice\s+to\s+have)\b", re.I)


# Years that are not experience. An age ("must be at least 21 years of age"), the employer's own past ("over 30 years ago",
# "serving clients for more than 90 years") and schooling ("15 years full time education"). Until 3 January 2027 they were read
# as the years asked for, so about 20,000 openings for guards, drivers and shop staff were filed as senior.
_YEARS_NOT_WORK_AFTER_RE = re.compile(
    r"[\s')]*(?:of\s+age|(?:in\s+|de\s+)age|old\b|(?:or|and|oder|und)\s+(?:older|\u00e4lter)\b|ago\b|alt\b|de\s+edad|de\s+idade|"
    r"d['\u2019]\u00e2ge|r\u00e9volus|cumplidos|completos|(?:of\s+)?(?:regular\s+|formal\s+|full[\s-]*time\s+)*(?:education|schooling)\b)", re.I)
_AGE_BEFORE_RE = re.compile(r"\b(?:must\s+be|be\s+(?:at\s+least|over|a\s+minimum\s+of)|aged?|minimum\s+age\b.{0,12}|mayor(?:es)?\s+de|maior(?:es)?\s+de|"
                            r"you\s+are|you['\u2019]re)\s*:?\s*(?:at\s+least|over|a\s+minimum\s+of|minimum)?\s*$", re.I)
_PAST_BEFORE_RE = re.compile(r"\b(?:for|spanning|celebrat\w+|nearly|almost|with)\s+(?:well\s+)?(?:over|more\s+than|nearly|almost)?\s*$"
                             r"|\b(?:over|in|within|during)\s+(?:the\s+)?(?:past|last)\s*$", re.I)
_EMPLOYER_RE = re.compile(r"\b(?:we|we['\u2019]ve|our|us|company|firm|team|founded|established|since|history|legacy|family[\s-]owned|business)\b", re.I)
_ASKING_RE = re.compile(r"\b(?:you|your|candidates?|applicants?|ideal\w*|look(?:ing)?|seek\w*|need\w*|requir\w*|must|minimum|at\s+least|expect\w*|qualif\w*|desired|bring|join|skilled|experienced)\b", re.I)


def _years_of_something_else(text: str, m, value: int) -> bool:
    """Whether the years found at `m` are an age, the employer's history or schooling."""
    if _YEARS_NOT_WORK_AFTER_RE.match(text, m.end()):
        return True
    before = text[max(0, m.start() - 40):m.start()]
    if 14 <= value <= 25 and _AGE_BEFORE_RE.search(before) and not re.match(r"[^.;,\n]{0,30}\b(?:experien\w*|exp|erfahrung|of|in|as|with|working)\b", text[m.end():], re.I):
        return True
    if value < 10 or not (_PAST_BEFORE_RE.search(before) or re.search(r"\b(?:over|more\s+than)\s*$", before, re.I)):
        return False
    # "With over 25 years of experience, we ..." is the employer's; "with over 12+ years of experience" in what is asked is not.
    line = re.split(r"[.;\n]", text[max(0, m.start() - 120):m.start()])[-1] + text[m.end():m.end() + 60].split(".")[0]
    return bool(_EMPLOYER_RE.search(line)) and not _ASKING_RE.search(line)


def years_not_experience(text: str) -> set:
    """The numbers of years in `text` that are an age, the employer's history or schooling."""
    found = ((m, m.group("lo") or m.group("n") or _NUMBER_WORDS.get((m.group("w") or "").lower()) or 0) for m in _YOE_CANDIDATE.finditer(text or ""))
    return {int(v) for m, v in found if _years_of_something_else(text, m, int(v))}


def extract_yoe(text: str):
    """Lowest number of years the posting actually requires, or None.

    The *minimum* across qualifying candidates on purpose: a posting asking "3+ years with
    Python, 8+ years overall" is reachable by someone with three, and over-stating the bar
    hides roles from people who qualify. Anything without experience-ish context nearby is
    ignored entirely. A number that is part of a larger one, or only preferred, counts when the
    posting gives no other.
    """
    if not text:
        return None
    found, aside, last, last_end = [], [], None, 0
    for m in _YOE_CANDIDATE.finditer(text):
        # "1 0 1 2 + years": a figure the employer's editor broke apart says nothing.
        if re.search(r"\d\s$", text[max(0, m.start() - 2):m.start()]):
            continue
        if m.group("lo"):
            value = int(m.group("lo"))
        elif m.group("n"):
            value = int(m.group("n"))
        else:
            value = _NUMBER_WORDS.get((m.group("w") or "").lower())
        # 40+ is a career length or a company age, not a requirement.
        if value is None or not 0 <= value <= 40:
            continue
        if _years_of_something_else(text, m, value):
            continue
        before = text[max(0, m.start() - 40):m.start()]
        # The larger number this one is part of, in the same sentence. It is the requirement even when the words
        # around it say "role" rather than "experience".
        whole = last if last is not None and last > value and not re.search(r"[.;\n]", text[last_end:m.start()]) else None
        last, last_end = value, m.end()
        part = bool(_YOE_PART_RE.search(before))
        if part and whole is not None:
            found.append(whole)
        window = text[max(0, m.start() - _YOE_WINDOW): m.end() + _YOE_WINDOW]
        if not _YOE_CONTEXT.search(window):
            continue
        if (part and (whole is not None or any(v > value for v in found))) or _YOE_SOFT_BEFORE_RE.search(before) \
                or _YOE_SOFT_AFTER_RE.match(text, m.end()):
            aside.append(value)
        else:
            found.append(value)
    return min(found or aside) if found or aside else None


# Years stated in the title itself: "| 2 to 4 years |", "(5+ yrs)", "3-5 Years Exp". Only
# the range and N+ shapes, or a number followed by an experience word: a bare "2 year" in
# a title is usually a term ("2 Year Fixed Term Contract", "2-year Graduate Programme").
_TITLE_YOE_RE = re.compile(
    r"(?P<lo>\d{1,2})\s*\+?\s*(?:[-–—/]|to)\s*\d{1,2}\s*\+?\s*" + _YEARS_WORD
    + r"(?!\s*(?:fixed|term|contract|programme|program|apprentice))"
    + r"|(?P<n>\d{1,2})\s*(?:\+|plus)\s*" + _YEARS_WORD
    + r"|(?P<x>\d{1,2})\s*" + _YEARS_WORD + r"\s*(?:of\s+)?(?:exp\w*|work\s+exp\w*)",
    re.I)


def extract_title_yoe(title: str):
    """Years of experience the title states, or None. Stronger evidence than the
    description: a description's minimum is often boilerplate ("0-2 years for associate
    roles") that once typed a "2 to 4 years" Cisco role as new_grad (issue #158)."""
    m = _TITLE_YOE_RE.search(title or "")
    if not m:
        return None
    value = int(m.group("lo") or m.group("n") or m.group("x"))
    return value if 0 <= value <= 40 else None
# E.g. "Class of 2024", "2025 grad"
GRAD_YEAR_PATTERN = re.compile(r"\b(class\s*of|graduating\s*in|graduation\s*year|grad)\s*(202[3-8])\b|\b(202[3-8])\s*(grad|graduates?|class)\b", re.I)

# How much of the description domain scoring reads. Every *other* signal reads the whole
# posting; this one is bounded because its value is front-loaded and its cost is not.
#
# Domain classification reads the *whole* description at 170-210ms per posting on a long
# JD - measured, that alone is ~18 hours of CPU across the live index and it is where
# essentially all of the tagging cost lives (every other pattern group combined is ~50ms).
# It also buys very little: the scorer below weights a title hit at 10 points and a
# description hit at 1, so the domain is decided by the title in all but pathological
# cases. Scanning the opening of the description captures the "about this role" paragraph,
# which is where subject matter is actually named, and drops the cost ~13x.
#
# Everything that genuinely needs the full text - sponsorship, clearance, education,
# salary, skills - reads it, gated on a cheap substring test first (0.16ms for six checks
# versus 8ms+ for the regexes, so a posting that never mentions sponsorship pays nothing).
DOMAIN_SCAN_CHARS = 12000


# Literal substrings pulled out of each domain's own regex source. Any text the pattern
# can match must contain at least one of them, so testing them first is a sound
# pre-filter - and it is derived from the pattern rather than hand-listed, so it cannot
# drift when a domain's vocabulary changes (the failure mode that hit sector_adapters and
# hierarchical_tagger's domain lists once already).
#
# `test_domain_hint_gate_is_a_superset` proves the superset property against real titles
# and descriptions rather than trusting the extraction.
# NB: strip only the *marker* of a non-capturing/lookaround group, never its body.
# A first attempt used `\(\?[:!=<][^)]*`, which swallowed everything up to the
# closing paren - deleting the entire alternation and, with it, every non-English
# literal. The gate then rejected "Enfermero/a" and "Abogado Corporativo" outright.
_REGEX_META = re.compile(r"\\[bswdWSDAZ]|\(\?<?[:!=]|[\\(){}\[\]|?*+^$.]")


def _pattern_literals(source: str) -> tuple:
    cleaned = _REGEX_META.sub(" ", source)
    # `\w` is Unicode-aware in Python 3, which matters: an ASCII-only class extracted no
    # CJK literals at all, so the gate rejected every Japanese, Chinese and Korean title
    # outright. Anything left over from regex syntax only makes the gate more permissive,
    # which is the safe direction for a pre-filter.
    return tuple(sorted({w for w in re.findall(r"[\w+#./'&-]{2,}", cleaned.lower())}))


DOMAIN_LITERALS = {d: _pattern_literals(p.pattern) for d, p in PRIMARY_DOMAINS.items()}


def _has_any(text: str, needles: tuple) -> bool:
    """Cheap C-level pre-filter before an expensive regex. `in` on str is ~1300x cheaper
    than a compiled alternation with \\w* suffixes, and the overwhelmingly common case is
    that the phrase simply isn't there."""
    for n in needles:
        if n in text:
            return True
    return False


_EDU_RANK = {"high_school": 0, "diploma": 1, "bachelors": 2, "masters": 3,
             "phd": 4, "md": 4, "jd": 4}

# Bare "sci" used to be the TS/SCI rule and tagged spinal-cord-injury nursing and
# "Computer Sci" as top secret. SC/DV (UK), NV1/NV2/Baseline (Australia) and US Public
# Trust are the same requirement under other names, mapped to the nearest US level.
CLEARANCE_PATTERNS = {
    "ts_sci": re.compile(r"\bts\s*[/-]\s*sci\b|\btop\s+secret\s*/\s*sci\b"
                         r"|\bsci\s+(?:eligib\w*|clearance|access)\b|\bpolygraph\b", re.I),
    "ts": re.compile(r"\btop\s+secret\b|\bts\s+clearance\b|\bnv2\b|\bq\s+clearance\b"
                     r"|\b(?:dv|developed\s+vetting)\s+(?:clearance|cleared|level)\b", re.I),
    "secret": re.compile(r"\bsecret\s+clearance\b|\bsecurity\s+clearance\b|\bactive\s+clearance\b"
                         r"|\b(?:sc|security\s+check)\s+(?:clearance|cleared|level)\b|\bnv1\b"
                         r"|\bbaseline\s+(?:clearance|vetting)\b|\bpublic\s+trust\b"
                         r"|\bclearance\s+(?:is\s+)?required\b"
                         r"|\b(?:obtain|maintain|hold|possess)\s+(?:an?\s+|the\s+)?(?:active\s+)?"
                         r"(?:u\.?s\.?\s+)?(?:government\s+)?(?:security\s+)?clearance\b", re.I),
}
_CLEARANCE_NEGATED = re.compile(
    r"\bno\s+(?:security\s+)?clearance\s+(?:is\s+)?(?:required|needed)\b"
    r"|\b(?:does\s+not|doesn't|will\s+not|won't)\s+require\s+(?:a|an|any)?\s*(?:security\s+)?clearance\b"
    r"|\b(?:security\s+)?clearance\s+(?:is\s+)?not\s+(?:required|needed)\b"
    # Checks that share the word and are open to anybody: police and child-safety records, a
    # medical, customs paperwork, and the UK's BPSS identity check.
    r"|\b(?:dbs|crb|bpss|baseline\s+personnel\s+security\s+standard|police|criminal(?:\s+(?:record|history|background))?|"
    r"background(?:\s+check)?|fingerprint|child\s+(?:abuse|protection)|working\s+with\s+children|medical|health|"
    r"customs|site)\s+(?:check\s+)?clearances?\b", re.I)

def classify_clearance(text: str) -> str:
    """The security clearance `text` asks for: ts_sci, ts, secret or none."""
    low = (text or "").lower()
    if _has_any(low, ("secret", "clearance", "sci", "nv1", "nv2", "public trust", "vetting", "cleared", "polygraph")):
        low = inference.CLEARANCE_OPTIONAL_RE.sub(" ", _CLEARANCE_NEGATED.sub(" ", low))
        for level, pat in CLEARANCE_PATTERNS.items():
            if pat.search(low):
                return level
    return "none"


# Who may hold the job, where the posting says so: "citizen" (nationals only) or "resident" (nationals
# and permanent residents, which is what US export rules call a "U.S. person"). A work visa is enough
# for neither, so this is a different question from sponsorship, and from a clearance: FedRAMP support
# roles ask for citizens and name none.
_NATION = (r"(?:us|usa|american|united\s+states|uk|british|canad(?:a|ian)|australian?|new\s+zealand|nz|indian?|"
           r"singapore(?:an)?|german|french|dutch|irish|italian|spanish|swiss|israeli|japanese|eu|uae|emirati|saudi|"
           r"qatari|omani|kuwaiti|bahraini|malaysian?|south\s+african)")
_PERSON_TERM_RE = re.compile(
    r"\b(?:" + _NATION + r"(?:\s+(?:or|and|/)\s+" + _NATION + r")?\s+(?:citizen(?:s|ship)?|nationals?|nationality)"
    r"|us\s+persons?|citizens?(?:hip)?\s+of\s+(?:the\s+)?" + _NATION + r"|singaporeans?|emiratis?)\b")
# As the whole of a bullet: "U.S. citizenship", "US Citizen or Permanent Resident", "Citizenship: US Citizen".
_PERSON_BULLET_RE = re.compile(r"^\W*(?:(?:\w+\s+){0,2}\w+\s*:\s*)?(?:proof\s+of\s+|active\s+)?(?=(" + _PERSON_TERM_RE.pattern + r"))")
_PERSON_ASKED_RE = re.compile(
    r"\b(?:must|require[sd]?|requirement|requiring|requires|only|need(?:s|ed)?\s+to\s+be|restricted\s+to|limited\s+to|"
    r"open\s+(?:only\s+)?to|establish\w*|mandatory|be\s+an?)\b")
_RESIDENT_TOO_RE = re.compile(
    r"\bus\s+persons?\b|permanent\s+residen|green[\s-]*card|\bprs?\b|lawful(?:ly)?\s+(?:admitted|resident)|refugee|asylee")
# Not a demand: it says citizenship does not matter, is welcome, may matter elsewhere, or that a
# work permit does as well.
_PERSON_FREE_RE = re.compile(
    r"\b(?:no|not|without|regardless|irrespective|any|whatever)\b(?:\W+\w+){0,5}?\W+(?:citizen|national)|"
    r"(?:citizenship|nationality|citizen|person)(?:\s+status)?\s+(?:is\s+)?(?:not|preferred|desired|a\s+plus|an\s+advantage)\b|"
    r"\b(?:prefer(?:red|ence|ably)?|ideally|nice\s+to\s+have|a\s+plus|may|might|some\s+of|certain\s+(?:roles|positions)|"
    r"if\s+(?:required|applicable|needed)|depending\s+on)\b|"
    r"discriminat|equal\s+(?:employment\s+)?opportunit|protected\s+(?:class|veteran|characteristic)|"
    r"citizens?\s+(?:data|services?|developers?|scien\w+|engagement|experience|value)|"
    r"\bor\b[^.]{0,70}?(?:authori[sz]|right\s+to\s+work|work(?:ing)?\s+(?:permit|visa|pass|rights)|valid\s+(?:\w+\s+)?visa|"
    r"\bvisa\s+holder|\bh-?1-?b\b|\bead\b|employment\s+pass)")


def classify_citizenship(text: str) -> str:
    """Who `text` says may hold the job: "citizen", "resident" (citizens and permanent residents) or "none"."""
    if not _has_any((text or "").lower(), ("citizen", "national", "person", "singaporean", "emirati")):
        return "none"
    # Split while the capitals are there: they are what tells a new bullet from a wrapped line.
    text = re.sub(r"\bU\.\s?S\.(?:\s?A\.)?|\bU\.S\b", "US", text, flags=re.I).replace("U.K.", "UK").replace(";", ",")
    found = "none"
    for seg in _visa_segments(text):
        seg = seg.lower()
        if not _PERSON_TERM_RE.search(seg) or seg.rstrip().endswith("?") or _PERSON_FREE_RE.search(seg):
            continue
        if not (_PERSON_ASKED_RE.search(seg) or (len(seg) <= 200 and _PERSON_BULLET_RE.search(seg))):
            continue
        if _RESIDENT_TOO_RE.search(seg):
            found = "resident"      # spelled out: it stands even if another line says only "citizens"
            if "citizen" in seg or "permanent" in seg:
                return found
        elif found == "none":
            found = "citizen"
    return found


# A domain that only the DESCRIPTION supports is boilerplate in some categories: a restaurant
# posting repeats "policy", "compliance" and "privacy" in its legal footer, so a Chef (title
# names no domain at all) scored 10+ description points for law_policy and was filed there
# (14,028 live rows in hospitality, trades, healthcare and engineering alone). The title has
# one vote of 10 points; the description's footer has hundreds of 1-point votes.
#
# For these domains, a claim the title does not back (its matcher does not hit the title) is
# believable only inside the categories listed. Everywhere else it is replaced by the title's
# own domain when it names one, else the category's neutral home. A claim the title DOES back
# is never touched, and neither are the broad domains (business, operations, finance, marketing,
# consulting, hardware_engineering) whose descriptions are legitimately varied.
#
# Entries are depth-1 categories ("legal") or depth-2 ("hospitality/beauty_wellness"). Derived
# from the cells of the live index where a claim had under 12% title support, then reviewed.
DOMAIN_CLAIM_CATEGORIES = {
    "law_policy": {"legal", "finance", "public"},
    "data": {"data_ai", "finance", "product", "healthcare", "business/bd_strategy",
             "business/consulting"},
    "security": {"engineering", "data_ai", "trades/security_services", "public", "legal"},
    "life_sciences": {"healthcare", "data_ai", "education/higher_ed", "operations", "business", "environment",
                      "engineering", "product", "public", "hospitality/beauty_wellness"},
    "hr_people": {"people", "education/coaching", "business", "legal"},
    "design_media": {"design", "media", "business/marketing", "business/comms", "product",
                     "education/edtech", "engineering", "data_ai", "trades/crafts"},
    "tech": {"engineering", "data_ai", "product", "business", "finance", "design", "media",
             "operations", "education/edtech", "people"},
    # Added after reading 310 real descriptions against their stored tags (a wellbeing
    # practitioner and a Cook filed as finance off "payment" and "budget" in the text).
    "finance": {"finance", "business", "legal", "operations", "data_ai", "product", "people"},
    "marketing": {"business", "design", "media", "product", "people", "hospitality/travel",
                  "hospitality/events"},
    "hardware_engineering": {"engineering", "trades", "operations", "product", "data_ai", "design", "environment"},
}
# Neutral home when the title names no domain. Categories with no domain bucket of their own
# (hospitality, trades, education) land in the broad domains the fallbacks already use.
DOMAIN_CATEGORY_HOME = {
    "hospitality": "operations", "trades": "operations", "operations": "operations",
    "education": "business", "healthcare": "life_sciences", "media": "business",
    "public": "operations", "environment": "operations", "people": "hr_people", "legal": "law_policy", "finance": "finance",
    "business": "business", "product": "product", "engineering": "tech", "data_ai": "data",
    "design": "design_media",
}


def _category_in(category_path: str, allowed) -> bool:
    parts = (category_path or "").split("/")
    return parts[0] in allowed or "/".join(parts[:2]) in allowed


# "SAP Buyer" buys and "Salesforce Account Manager" sells: the product is the tool, not the work.
_BUSINESS_SOFTWARE_RE = re.compile(r"\b(?:salesforce|sap|erp|oracle|netsuite|workday|dynamics\s+365)\b", re.I)
_USES_SOFTWARE = ("finance", "operations", "people", "business/sales", "business/customer", "business/marketing")


def reconcile_domain(domain: str, title: str, category_path: str) -> str:
    """The domain a posting should carry given its title and its (title-derived) category.

    Returns `domain` unchanged unless it is a description-only claim in a category where such
    claims are boilerplate (DOMAIN_CLAIM_CATEGORIES). See the note above that table."""
    if domain == "tech" and _BUSINESS_SOFTWARE_RE.search(title or "") and _category_in(category_path, _USES_SOFTWARE):
        work = tag_job_hierarchical(_BUSINESS_SOFTWARE_RE.sub(" ", title))["primary_domain"]
        if work != "tech":
            return work if work != "unspecified" else DOMAIN_CATEGORY_HOME[category_path.split("/")[0]]
    if domain == "unspecified" and category_path:
        return DOMAIN_CATEGORY_HOME.get(category_path.split("/")[0], domain)
    allowed = DOMAIN_CLAIM_CATEGORIES.get(domain)
    if not allowed or not category_path or _category_in(category_path, allowed):
        return domain
    pat = PRIMARY_DOMAINS.get(domain)
    if pat is None or pat.search((title or "").lower()):
        return domain
    from_title = tag_job_hierarchical(title or "")["primary_domain"]
    if from_title not in ("unspecified", domain) and (
            from_title not in DOMAIN_CLAIM_CATEGORIES
            or _category_in(category_path, DOMAIN_CLAIM_CATEGORIES[from_title])):
        return from_title
    return DOMAIN_CATEGORY_HOME.get(category_path.split("/")[0], domain)


# Sentences that are about the EMPLOYER, not the role: equal-opportunity and privacy notices,
# background-check and benefits lines. They are where "policy", "compliance", "privacy",
# "medical" and "legal" appear in a restaurant's or a warehouse's posting, and they are why a
# Chef scored law_policy. Dropped from the DOMAIN scan only (every other signal reads the whole
# text), sentence by sentence so the role's own paragraph is untouched.
_DOMAIN_FOOTER_RE = re.compile(
    r"equal\s+(?:employment\s+)?opportunit|\beeo\b|affirmative\s+action|without\s+regard\s+to"
    r"|privacy\s+(?:notice|policy|statement)|applicable\s+(?:law|laws)|background\s+check"
    r"|drug[\s-]+(?:test|screen|free)|reasonable\s+accommodation|medical,?\s+dental|health\s+insurance"
    r"|401\s*\(?k\)?|paid\s+(?:time\s+off|vacation|leave)|employee\s+(?:benefits|discount)"
    r"|veteran\s+status|protected\s+(?:class|characteristic)|disability\s+status|e-?verify",
    re.I)
# A description may add at most this to one domain: strictly under a single title hit (10), so
# a domain only the description names can never outvote one the title names.
_DOMAIN_DESC_CAP = 8


def _domain_text(description: str) -> str:
    text = description[:DOMAIN_SCAN_CHARS]
    if not _DOMAIN_FOOTER_RE.search(text):
        return text.lower()
    parts = re.split(r"(?<=[.!?;\n])\s+", text)
    return " ".join(p for p in parts if not _DOMAIN_FOOTER_RE.search(p)).lower()


# A degree the posting names as preferred, ideal or "a plus" is a preference and not a
# requirement; counting it filed "Master's degree preferred" as needing a master's and hid the
# role from every bachelor's holder. The soft word must belong to the same clause (no comma or
# full stop between), so "Bachelor's degree or equivalent, master's preferred" still reads
# bachelors. (Measured: 8 of 10 sampled stored `masters` rows were wrong, from "mastery",
# "master of your craft" and preferences.)
# "Bachelor's degree in Accounting (CPA preferred)" asks for the degree; "degree (preferred)" does not.
_EDU_SOFT_AFTER = re.compile(
    r"^[^.,;(\n]{0,34}?(?:\(\s*)?\b(?:preferred(?!\s*(?:requirements?|qualifications?|skills?|experience|criteria|education|attributes)\b)|preferably|desirable|desired|optional|an?\s+(?:plus|asset|advantage|bonus)|"
    r"nice[\s-]to[\s-]have|would\s+be\s+(?:an?\s+)?(?:advantage|asset|plus|beneficial))\b", re.I)
# "a PhD, is desirable"; "You don't need a PhD".
_EDU_SOFT_IS = re.compile(r"^\s*,?\s*(?:is|are|would\s+be)\s+(?:\w+\s+)?(?:desirable|desired|preferred|optional|advantageous|beneficial)\b", re.I)
_EDU_DENIED_BEFORE = re.compile(r"\b(?:don['’]?t|do\s+not|no|not|without)\s+(?:(?:need|require|have|necessarily|formal|to)\s+){1,3}(?:an?\s+)?$", re.I)
_EDU_SOFT_BEFORE = re.compile(
    r"\b(?:preferably|ideally|desirable|desired|optional(?:ly)?|nice[\s-]to[\s-]have|bonus)\b[^.;\n]{0,40}$", re.I)


def _edu_stated(pattern, text: str) -> bool:
    """True when `pattern` matches somewhere as a stated requirement (not a preference)."""
    for m in pattern.finditer(text):
        after, before = text[m.end():m.end() + 70], text[max(0, m.start() - 40):m.start()]
        if _EDU_SOFT_AFTER.match(after) or _EDU_SOFT_IS.match(after) or _EDU_DENIED_BEFORE.search(before):
            continue
        if _EDU_SOFT_BEFORE.search(text[max(0, m.start() - 60):m.start()]):
            continue
        return True
    return False


def tag_job_hierarchical(title: str, location: str = "", description: str = "") -> Dict[str, Any]:
    text_title = title.lower()
    # Domain scoring only - see DOMAIN_SCAN_CHARS and _domain_text.
    text_desc = _domain_text(description)
    # Full text, for every signal that is stated anywhere in the posting (visa and
    # clearance are closing boilerplate; skills and salary can be anywhere).
    text_all = f"{title} {location} {description}".lower()
    matched_signals = 0

    # 1. Primary Domain (Scoring System)
    # Title hits get 10 points, description hits get 1 point
    domain_scores = {d_id: 0 for d_id in PRIMARY_DOMAINS.keys()}
    # Where in the title each domain first matched. A job title names the role first and
    # its subject matter afterwards ("Sr. Counsel, Datacenter Development & Infrastructure"
    # is a lawyer, not an infrastructure engineer), so on a tie the earlier match - the
    # head noun - is the better answer. Without this, ties were broken by dict order,
    # which always handed them to "tech" and reclassified real legal/finance/clinical
    # roles as engineering whenever the subject matter happened to be technical.
    title_pos = {}
    for d_id, pat in PRIMARY_DOMAINS.items():
        lits = DOMAIN_LITERALS[d_id]
        if _has_any(text_title, lits):
            m = pat.search(text_title)
            if m:
                domain_scores[d_id] += 10
                title_pos[d_id] = m.start()
                matched_signals += 1

        # Count all matches in the description. Gated on the same literals: a domain whose
        # vocabulary appears nowhere in the text cannot match, and skipping its regex is
        # what makes scanning the description affordable at all.
        if _has_any(text_desc, lits):
            desc_matches = min(len(pat.findall(text_desc)), _DOMAIN_DESC_CAP)
            if desc_matches > 0:
                domain_scores[d_id] += desc_matches
                matched_signals += 1

    # `unspecified`, not `tech`. When nothing matches we have learned nothing about the
    # role, and saying "tech" is a default wearing a classification's clothes - the same
    # mistake as location's old `remote` fallback and work_arrangement's `on_site`.
    # Measured before this: 9,966 live rows had a non-English-script title and 8,255 of
    # them (83%) sat in `tech`, not because anything matched but because nothing did. A
    # Spanish nurse and a French accountant were both filed as software engineers, which
    # is worse than admitting we don't know - a user filtering Software got them, and a
    # user filtering Life Sciences never did.
    p_domain = "unspecified"
    max_score = 0
    best_pos = None
    for d_id, score in domain_scores.items():
        if score <= 0:
            continue
        pos = title_pos.get(d_id)
        if score > max_score:
            max_score, p_domain, best_pos = score, d_id, pos
        elif score == max_score and pos is not None and best_pos is not None and pos < best_pos:
            p_domain, best_pos = d_id, pos
            
    # Add a fallback for business/operations if title contains general non-tech roles
    if max_score == 0:
        if re.search(r'\b(manager|specialist|associate|analyst|coordinator|admin|assistant)\b', text_title):
            p_domain = "business"

    # Targeted corrections for word senses the keyword matchers genuinely cannot separate.
    # Both were measured on live rows, and both are cases where the *earlier* word in the
    # title is the misleading one, so the position tie-break above actively picks wrong.
    if p_domain == "design_media":
        # "IC Designer Analog Mixed-Signal ASICs", "Analog Layout Designer" - chip design
        # is hardware engineering, not visual design. "designer" sits earlier in the title
        # than "asic", so design_media won the tie.
        if _CHIP_DESIGN_RE.search(text_title):
            p_domain = "hardware_engineering"
        # "Content Moderator" is a trust-and-safety operations role; only the word
        # "content" is shared with content design.
        elif _CONTENT_OPS_RE.search(text_title):
            p_domain = "operations"
            
    # 2. Experience Level Classification
    e_level = "unspecified"
    
    # Check title first for strong signals. EXP_LEVELS is ordered by precedence, so the
    # first hit wins - that's what keeps "Sr. Data Engineer I" senior rather than junior,
    # and "New Grad Software Engineer" out of the generic bucket.
    #
    # Matched against the *rank-sense* title: "staff" and "partner" each carry an ordinary
    # meaning that this ladder must not read as a rank. Measured on the live index, 73
    # rows were classified lead_exec purely because the title contained "partner" -
    # "Partner Sales Manager", "Partner Account Manager, DACH", "Cloud Partner Enablement
    # Lead" - and "Staff Nurse" (a base-grade RN) read as senior. taxonomy.py owns the
    # rule so the two classifiers cannot disagree about it.
    rank_title = strip_non_rank_senses(text_title)
    # A grade suffix ("Engineer II", "Analyst III") is the employer's own ladder. It ranks
    # below the explicit words (intern, director, senior) and above everything the generic
    # entry patterns would read off the rest of the title ("Associate III" is not junior).
    # Grade I is left to those patterns, so "New Grad Engineer I" stays new grad.
    numeral = title_rank_numeral(rank_title)
    if numeral not in ("mid", "senior"):
        numeral = ""
    # An explicit entry marker in the title ("Junior Art Director", "Entry Level Marketing
    # Lead", "Branch Operations Lead Trainee", "Jr/Sr Engineer") is the posting's own level;
    # the rank words around it name the field. Skips the two senior rungs, except for ranks
    # that are never entry (vp, chief, head of).
    entry_marked = bool(_STRONG_ENTRY_RE.search(rank_title)) and not _HARD_RANK_RE.search(rank_title)
    # "Senior Graduate Program Manager" is a senior post that runs a programme; only the
    # adjective-style markers (junior, entry level) make a "Jr/Sr" range.
    if entry_marked and _SENIOR_WORD_RE.search(rank_title) and not _RANGE_ENTRY_RE.search(rank_title):
        entry_marked = False
    # Two roles in one title ("Principal Engineer / Junior Program Manager", "Trainee to Team
    # Lead"): the entry marker only overrides rank words in its own segment.
    if entry_marked:
        segs = _SEGMENT_SPLIT_RE.split(rank_title)
        if len(segs) > 1 and any(not _STRONG_ENTRY_RE.search(s) and _RANK_WORD_RE.search(s) for s in segs):
            entry_marked = False
    for e_id, pat in EXP_LEVELS.items():
        if entry_marked and e_id in ("lead_exec", "senior"):
            continue
        if e_id == "new_grad" and numeral:
            e_level = numeral
            matched_signals += 1
            break
        if pat.search(rank_title):
            e_level = e_id
            matched_signals += 1
            break
    if numeral and e_level != numeral:
        numeral = ""

    # A campus/graduate *recruiting* role is not a campus/graduate opening.
    # Remembered, not just cleared: the YOE fallback below re-derives a level from
    # scratch, and a "Campus Recruiter" post whose text mentions "entry level" walked
    # straight back into new_grad through it. The rejection has to outlive the reset.
    hiring_function = bool(_HIRING_FUNCTION_RE.search(text_title))
    if e_level == "new_grad" and hiring_function:
        e_level = "unspecified"
    # The same rule for a TITLE-matched level, not only an inferred one: the person who
    # runs, supervises or recruits for an intern/graduate programme is not its cohort
    # (see taxonomy.staffs_entry_programme). Re-read the ladder without the entry rungs so
    # "Director, Internship Programs" lands on lead_exec; with nothing left, the level is
    # decided below, where this flag keeps it out of the entry rungs.
    runs_programme = (e_level in ("internship", "new_grad", "junior")
                      and staffs_entry_programme(title))
    if runs_programme:
        e_level = next((e for e, pat in EXP_LEVELS.items()
                        if e not in ("internship", "new_grad", "junior")
                        and pat.search(rank_title)), "unspecified")

    # Extract Exact YOE
    # Gated: most postings never state years at all, and scanning for the candidate
    # pattern across a long description is not free.
    yoe_min = None
    if _has_any(text_all, ("year", "yr", "ano", "año", "jahr", "anni", "yoe")):
        # Years in the title are the role's own statement and beat whatever minimum the
        # description yields (often boilerplate covering several roles).
        yoe_min = extract_title_yoe(title)
        if yoe_min is None:
            yoe_min = extract_yoe(text_all)

    # Whether the posting stated a number of years at all. Every floor filled in below is a
    # placeholder, and the feed must never exclude anyone on a placeholder.
    yoe_stated = yoe_min is not None
    yoe_says = None
    # No number, but the posting says it is open to people without experience.
    if (yoe_min is None and _has_any(text_all, ("experience", "grad", "fresher", "entry"))
            and _OPEN_ENTRY_RE.search(text_all)):
        yoe_says = "junior"
    if yoe_min is not None:
        # Zero stated years means new_grad, deliberately - see
        # tests/test_ingest_enrichment.TestNewGradDetection. The platform's core audience
        # is graduating students and the worst failure mode is a role they are eligible
        # for not reaching them, so "0-1 years experience" is read as aimed at them. The
        # roles this used to swallow (a manager whose description happens to contain a
        # zero) are excluded by the title guard below instead, which is narrower and does
        # not touch what this tier means.
        yoe_says = ("new_grad" if yoe_min == 0 else
                    "junior" if yoe_min <= 2 else
                    "mid" if yoe_min <= 5 else "senior")
    elif "entry" in text_all and _ENTRY_STATED_RE.search(text_all):
        yoe_says, yoe_min = "junior", 0

    # An explicit level in the *title* is stronger evidence than a years-of-experience
    # phrase, which is usually lifted from a description and often describes a nice-to-have
    # ("2+ years preferred") rather than the level of the role. YOE used to override the
    # title unconditionally, which demoted "Senior Engineer ... 2+ years experience" to
    # junior. Title wins; YOE only fills in when the title says nothing.
    # Whether the level below is *evidence* or a *fallback*. Callers that only have a
    # title (retag_jobs.py) must not overwrite a level derived from a real description
    # with this default - doing so silently reclassified 15,214 live rows to "mid".
    # A level read off stated years is the posting's own evidence, not a guess: only the
    # bare fallback below is. (145,575 live rows read "junior, 1 year stated" and were still
    # flagged as guessed, so the feed ranked them as unknowns.)
    exp_level_inferred = e_level == "unspecified" and yoe_says is None
    if e_level == "unspecified":
        # No level in the title and no years stated: a better guess than a blanket "mid"
        # for front-line titles whose usual entry point is no experience at all. Still a
        # guess (exp_level_inferred stays True), so it ranks below anything stated.
        e_level = yoe_says or ("junior" if _ENTRY_FAMILY_RE.search(text_title)
                               and not _NOT_ENTRY_FAMILY_RE.search(text_title) else "mid")
        # Two things a description-derived level must never be allowed to claim, because
        # the title already ruled them out and the title is the stronger evidence:
        #   * a recruiting role is not the cohort it recruits (see `hiring_function`);
        #   * a role with direct reports is nobody's first job. 3,271 live supervisor and
        #     branch-manager openings were typed `junior` off a stray YOE number, which is
        #     the "why am I being shown a manager role" report in its exact form.
        # Only applies to an INFERRED level: an explicit "Store Manager Trainee" keeps its
        # new_grad from the title match above, where it belongs.
        if e_level in ("internship", "new_grad", "junior") and (
                hiring_function or runs_programme or names_people_management(text_title)):
            e_level = "mid"
            # Read off the TITLE, so it is evidence rather than the "mid" default, and
            # both consumers of this flag need to know the difference: retag_jobs.py
            # refuses to overwrite a stored level with an inferred one (so the 3,376
            # rows already wrong in Postgres would never be repaired), and
            # `inferred_signals` would report this as a deduction on the card when the
            # posting's own words are what said it.
            exp_level_inferred = False
        # Title evidence ruled the entry rungs out, so this is not a bare default either:
        # retag_jobs.py must be allowed to repair rows stored as internship/new_grad.
        if runs_programme:
            exp_level_inferred = False
        if yoe_min is None:
            yoe_min = 1 if e_level == "junior" else 2

    # No YOE found in the text - infer a representative floor from the level so the
    # eligibility filter has something to compare against.
    if yoe_min is None:
        yoe_min = {"internship": 0, "new_grad": 0, "junior": 0,
                   "mid": 2, "senior": 5, "lead_exec": 5}.get(e_level, 2)

    # A grade II/III role asking "0+ years" in a boilerplate line is still a grade II/III role;
    # its experience floor follows the grade, so it never passes a fresher's years filter.
    if numeral:
        yoe_min = max(yoe_min, {"mid": 2, "senior": 3}[numeral])

    # A new-grad/internship posting means zero required experience by definition; a stray
    # "3 years" elsewhere in the text (often "3 years of our graduate programme") must not
    # make it look unreachable to the very people it's aimed at.
    if e_level in ("internship", "new_grad"):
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
    # "unspecified", not "on_site": most postings never state the arrangement, and
    # assuming on-site is what produced 99.3% "Onsite" with zero Hybrid across the live
    # feed - a default masquerading as a classification, which made the Work-mode filter
    # useless (Onsite returned everything, Hybrid returned nothing).
    w_arr = classify_work_arrangement(title, location, description)
    if w_arr != "unspecified":
        matched_signals += 1

    # 4. Market Scope
    # NB this coarse 6-bucket scope is separate from sector_adapters'
    # classify_market_location_scope (which is what the platform actually filters on).
    m_scope = "global_remote" if w_arr == "remote" else "us_local"
    for m_id, pat in MARKET_SCOPES.items():
        if pat.search(location.lower()):
            m_scope = m_id
            matched_signals += 1
            break
        # Fallback to description if not found in location string
        if m_scope == "us_local" and pat.search(text_all):
            m_scope = m_id

    # 5. Skills (stored in the `tech_stack` column, which predates non-tech skills).
    # Gated: `\bpython\b` over 38k chars costs real time, `"python" in text` costs
    # almost none, and most postings mention only a handful of these.
    tech_stack = extract_skills(text_all)
    if tech_stack:
        matched_signals += len(tech_stack)

    # 6. Visa & Relocation Signals.
    # Tri-state on purpose: True = sponsorship stated, False = explicitly refused,
    # None = the posting never mentioned it. Collapsing "not mentioned" into False told
    # every international seeker that no job sponsors, which is the same "unknown dressed
    # as an answer" mistake that made a third of the index look remote.
    visa_supported = None
    # The pre-filter decides which postings the regexes are even run against, so a
    # refusal phrased without any of these words is invisible however good the pattern
    # is. Three real refusals were reaching the feed as "sponsorship not mentioned" for
    # exactly that reason - "permanent resident of the United States", "green card
    # holders only" and "indefinite leave to remain" contain none of the original terms.
    if _has_any(text_all, ("sponsor", "citizen", "authoriz", "authoris", "right to work",
                           "h1b", "h-1b", "visa", "work permit", "opt",
                           "permanent resident", "green card", "greencard",
                           "leave to remain", "residency", "employment pass", "lmia",
                           "blue card", "kennismigrant", "skilled migrant", "critical skills",
                           "global talent", "482", "tss", "immigration", "u.s. person",
                           "us person")):
        # Original case and line breaks: the detector reads sentence by sentence.
        visa_supported = detect_visa_support(f"{title}\n{location}\n{description}")

    relocation_supported = bool(
        _has_any(text_all, ("reloc", "moving expense", "move to"))
        and RELOCATION_KEYWORDS.search(text_all))

    # Behind a substring pre-filter like every other full-text regex here - six cheap
    # `in` checks (0.16ms) rather than an alternation over the whole description (8ms+).
    # See the description-budget note in test_description_extraction.
    hires_globally = None
    if _has_any(text_all, ("anywhere", "globally", "distributed", "employer of record",
                           "eor", "deel", "oyster", "multiplier", "regardless of where")):
        hires_globally = detect_hires_globally(text_all)

    # "You must already live here" - see detect_requires_local_residence for why this is
    # a separate signal from visa_supported rather than folded into it.
    requires_local_residence = None
    if _has_any(text_all, ("reside", "residing", "residency", "resident", "must live",
                           "must be based", "based in", "located in", "commuting")):
        requires_local_residence = detect_requires_local_residence(text_all)

    # 7. Compensation Salary Matcher
    comp_str = ""
    if _has_any(text_all, ("$", "£", "€", "₹", "salary", "compensation", "lpa", "per year",
                           "per annum", "k -", "usd", "inr", "eur", "gbp")):
        sal_match = SALARY_PATTERN.search(text_all)
        comp_str = sal_match.group(0) if sal_match else ""

    # 8. Education Requirement
    # Apostrophes and singulars matter: "Bachelor's degree" is the single most common
    # phrasing of this requirement, and `\bbachelors\b` cannot match it. That is a large
    # part of why education_req read "unspecified" on 98.7% of rows.
    #
    # Bare two-letter abbreviations (bs/ba/ms/md/do) are deliberately gone. They were
    # survivable while only titles were scanned; against a full description they collide
    # constantly - "MD" is Managing Director, "MS" is Microsoft or milliseconds, "DO" is an
    # ordinary verb, "BA" is British Airways. Abbreviations are honoured only with degree
    # context around them.
    EDU_PATTERNS = {
        "phd": re.compile(r"\b(ph\.?\s?d\.?|doctorate|doctoral|dphil)\b", re.I),
        "md": re.compile(r"\b(doctor\s+of\s+medicine|m\.d\.)\b"
                         r"|\bmd\b(?=\s+(?:degree|required|preferred))", re.I),
        # LLB is NOT here: in India and the UK it is the undergraduate law degree every
        # practising lawyer holds, and filing it as a doctorate hid legal roles from them.
        "jd": re.compile(r"\b(juris\s+doctor)\b"
                         r"|\bjd\b(?=\s+(?:degree|required|preferred))", re.I),
        # "Master" alone is a job word (Master Electrician, Scrum Master, master data), so
        # the degree sense needs the possessive or a degree word after it.
        "masters": re.compile(r"\bmaster['’]s\b|\bmasters?\s+(?:degree|level|program(?:me)?)\b"
                              r"|\bmasters?\s+of\s+(?:science|sciences|arts|the\s+arts|business|engineering|technology|"
                              r"education|laws?|public|fine|social|computer|applied|management|philosophy|"
                              r"architecture|research|studies|accountancy|finance|information|health|nursing|"
                              r"data|library|music|urban|commerce|economics|mathematics|statistics|"
                              r"international|professional)\b"
                              r"|\bmasters?\s+in\s+(?!charge\b|the\b|your\b|a\b|an\b|chief\b|sales\b)\w+"
                              # MSC is also a shipping line.
                              r"|\bm\.sc\b|\bmsc\b(?=\s*(?:in\b|degree|or\b|/|from\b|level|required|preferred|students?\b|graduates?\b|[);.]))"
                              r"|(?:/\s*|\bor\s+|\bbsc\s*,\s*|\band\s+)msc\b|\bmba\b|\bm\.?\s?tech\b|\bmca\b|\bm\.com\b|\bpgdm\b"
                              r"|\bm\.?\s?s\.?\s+(?:degree|in)\b|\bm\.?s\.?\s*(?:,|/|or)\s*ph\.?d\b|\bm\.?e\.?\s*/\s*m\.?\s?tech\b"
                              r"|\bpost[\s-]?graduate\s+(?:degree|diploma)\b"
                              # The law degree. A bare "LLM" is a language model: it made a master's out of every AI role.
                              r"|\bll\.\s?m\b|\bllm\s+(?:degree|in\s+(?:\w+\s+){0,3}law)\b|\b(?:ll\.?b|j\.?d)\.?\s*(?:,|/|&|or|and)\s*(?:an?\s+)?llm\b|\bllm\s*/\s*(?:ll\.?b|j\.?d)\b"
                              # es/pt/fr/de/it and CJK equivalents
                              r"|\bmaestr[íi]a\b|\bmestrado\b|\bma[îi]trise\b"
                              r"|\bmagister\b|\blaurea\s+magistrale\b|\bdiplom\b|\bbac\s*\+\s*5\b"
                              r"|修士|석사|硕士", re.I),
        "bachelors": re.compile(r"\bbachelor'?s?\b|\bb\.?sc\b|\bb\.?\s?tech\b|\bll\.?b\b"
                                r"|\bundergraduate\s+degree\b|\bb\.?e\.?\s+degree\b|\bbaccalaureate\s+degree\b"
                                r"|\bb\.?\s?[sa]\.?\s+(?:degree|in)\b"
                                r"|\bb\.?[sa]\.?\s*(?:,|/|or)\s*(?:b\.?[sa]|m\.?[sa]|ph\.?d|masters?)\b"
                                r"|\bb\.?e\.?\s*/\s*b\.?\s?tech\b|\bb\.com\b|\bbcom\b|\bbba\b|\bbca\b|\bmbbs\b"
                                r"|\b(?:4|four)[\s-]year\s+(?:college\s+|university\s+)?degree\b"
                                r"|\b(?:college|university|undergraduate|academic)\s+degree\b"
                                r"|\b(?:relevant|related|technical|engineering)\s+degree\b"
                                r"|\bdegree\s+in\s+(?:a\s+)?(?:related|relevant|computer|electrical|electronics?|"
                                r"mechanical|civil|chemical|engineering|science|business|finance|accounting|"
                                r"economics|mathematics|maths?|statistics|physics|nursing|marketing|law|"
                                r"pharmacy|biology|chemistry|commerce|information)\b"
                                r"|\b(?:any\s+graduate|graduate\s+in\s+any\s+(?:discipline|stream))\b"
                                r"|\blicenciatura\b|\bgraduaç[ãa]o\b|\blicence\b"
                                r"|\blaurea\s+triennale\b|\bbakkalaureus\b|\bbac\s*\+\s*[34]\b"
                                r"|学士|학사|学士学位", re.I),
        # Vocational routes: ITI/NCVT (India), NVQ/BTEC/City & Guilds (UK), Cert III/IV
        # and TAFE (Australia), trade school (US).
        "diploma": re.compile(r"\bdiploma\b|\bassociate'?s?\s+degree\b|\bhnd\b"
                              r"|\bpolytechnic\b|\bfoundation\s+degree\b"
                              r"|\biti\b(?=\s*(?:/|pass|certified|certificate|trade|holder|in\b|diploma))|\b(?:ncvt|scvt)\b"
                              r"|\bvocational\s+(?:training|qualification|certificate|diploma|school|program(?:me)?)\b"
                              r"|\btrade\s+(?:school|certificate|qualification|certification)\b"
                              r"|\bnvq\s+(?:level\s*)?[2-5]\b|\bcity\s*(?:&|and)\s*guilds\b|\bbtec\b"
                              r"|\bcert(?:ificate)?\s+(?:iii|iv|3|4)\b|\btafe\b"
                              r"|\bpost[\s-]?secondary\s+(?:education|diploma|certificate|qualification)\b"
                              # A finished trade training: journeyman papers, German Ausbildung, French bac+2.
                              r"|\bjourney(?:man|person|worker)(?:['’]s)?\s+(?:licen[cs]e|card|certificate|certification|papers)\b"
                              r"|\b(?:completed|finished|served)\s+(?:an?\s+|your\s+)?apprenticeship\b|\btime[\s-]served\b"
                              r"|\babgeschlossene[rn]?\s+(?:\S+\s+){0,2}\w*ausbildung\b|\bbac\s*\+\s*2\b", re.I),
        # Requirement phrasing only: a bare "high school" is as often the subject of the
        # job ("High School Maths Teacher", "work with high school students").
        "high_school": re.compile(r"\bhigh\s+school\s+(?:diploma|graduate|education|degree|equivalent|"
                                  r"or\s+(?:ged|equivalent))\b|\bsecondary\s+school\s+(?:certificate|"
                                  r"education|diploma|completion)\b|\bged\b"
                                  r"|\b(?:10th|12th|tenth|twelfth)\s+(?:pass|passed|standard|grade|class)\b"
                                  r"|\bmatriculat\w*\b|\bgcses?\b|\ba[\s-]?levels?\b"
                                  r"|\babitur\b|\bbaccalaur[ée]at\b|\bbachillerato\b", re.I),
    }
    # "unspecified", not "high_school": most postings state no education requirement at
    # all, and defaulting to the lowest rung invents a requirement the employer never set.
    # (high_school is a *detected* value here - it is only set when the posting says so.)
    #
    # The LOWEST level named wins, as with years of experience: "Bachelor's required,
    # Master's preferred" is reachable with a bachelor's. The old first-match-from-the-top
    # read every "BS, MS or PhD" as a doctorate requirement, which hid the role from the
    # very graduates it was open to.
    edu_req = "unspecified"
    if _has_any(text_all, ("phd", "ph.d", "doctor", "dphil", "master", "bachelor", "degree",
                           "mba", "msc", "m.sc", "bsc", "b.sc", "btech", "b.tech", "m.tech",
                           "mtech", "juris", "diploma", "associate", "high school",
                           "secondary", "ged", "hnd", "polytechnic", "abitur", "licen",
                           "maestr", "mestrado", "maîtrise", "maitrise", "magister", "laurea",
                           "bachillerato", "baccalaur", "a-level", "a level", "alevel",
                           "llb", "ll.b", "llm", "ll.m", "mca", "m.com", "b.com", "bcom",
                           "bba", "bca", "mbbs", "pgdm", "graduate", "iti", "ncvt", "scvt",
                           "vocational", "trade ", "nvq", "guilds", "btec", "cert", "tafe",
                           "journey", "apprenticeship", "time-served", "time served", "ausbildung", "bac+", "bac +",
                           "secondary", "10th", "12th", "tenth", "twelfth", "matricul",
                           "gcse", "b.s", "bs ", "bs/", "b.a", "ba ", "ba/", "m.s", "ms ",
                           "ms/", "b.e", "be/", "m.e", "me/", "m.d", "md ", "jd ",
                           "修士", "学士", "석사", "학사", "硕士")):
        # Lowest rung first, stop at the first hit: the same answer as taking the minimum
        # over every level, without running the master's and doctorate patterns (~15ms
        # each on a long posting) once a lower requirement has already been found.
        for lvl in sorted(EDU_PATTERNS, key=lambda lvl: (_EDU_RANK[lvl], list(EDU_PATTERNS).index(lvl))):
            if _edu_stated(EDU_PATTERNS[lvl], text_all):
                edu_req = lvl
                break
            
    # 9. Clearance Requirement
    # "none" unless the posting names one: silence about clearance means none is needed,
    # so this is a decided value on every row, not an unknown.
    clearance_req = classify_clearance(text_all)
    citizenship_req = classify_citizenship(f"{title}\n{location}\n{description}")     # its capitals mark the bullets

    # 10. Employment Type
    # The vocabulary lives in taxonomy.py, because the onboarding offers these as choices
    # and the feed filters on them. This used to know only internship / contract /
    # full-time, while the UI offered Part time, Apprenticeship, Fellowship, Trainee,
    # Postdoc and Volunteer - six chips that could never match a single row.
    emp_type = classify_employment_type(text_all, title=title,
                                        entry_level=e_level in ("internship", "new_grad"))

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
        # False when a title or a stated YOE actually said so; True when the value above
        # is the "mid" fallback. Only a caller working from a title alone needs this.
        "exp_level_inferred": exp_level_inferred,
        "yoe_stated": yoe_stated,
        "yoe_min": yoe_min,
        "grad_year": grad_year,
        "work_arrangement": w_arr,
        "market_scope": m_scope,
        "tech_stack": tech_stack,
        "visa_supported": visa_supported,
        "hires_globally": hires_globally,
        "requires_local_residence": requires_local_residence,
        "relocation_supported": relocation_supported,
        "compensation": comp_str,
        "education_req": edu_req,
        "clearance_req": clearance_req,
        "citizenship_req": citizenship_req,
        "employment_type": emp_type,
        "certifications": cert_reqs,
        "confidence_score": confidence
    }
