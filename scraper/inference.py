"""Probabilistic signals, for the far larger half of the index that states nothing.

The explicit extractors in `hierarchical_tagger` answer "what does this posting say". This
module answers "what is almost certainly true of it anyway", and marks the difference so
the feed can rank a stated fact above an inferred one.

Why this has to exist
---------------------
Sponsorship is the clearest case. Measured on the live index, `visa_supported` is non-null
on well under 1% of rows - and that is not a extraction bug, it is how job postings are
written:

  * An Indian role advertised to Indian candidates has no reason to mention a visa. The
    question is moot for the people it is aimed at.
  * A US posting usually only mentions sponsorship to *refuse* it, because the H-1B
    lottery makes it expensive - so silence there leans negative.
  * A Singapore or Hong Kong role at a global firm almost never mentions it, because an
    Employment Pass is the ordinary route for a large share of professional hires there.
    Jane Street and Citadel run their entire APAC business out of those two cities and
    hire across the region; nobody writes "we sponsor" because it is assumed.
  * EU postings mention it most often, since Blue Card / highly-skilled-migrant routes are
    a named, standard process.

So "does this posting contain the word sponsorship" is the wrong question, and a feed
built on it shows a candidate three roles when tens of thousands are open to them. What
the seeker actually needs is *how likely* it is, ranked, with the certain ones first.

Everything here returns a probability plus the reason for it, and every caller is expected
to keep explicit above inferred. A guess presented as a fact is worse than no guess.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# SPONSORSHIP PRIORS
# ---------------------------------------------------------------------------
# P(this employer will sponsor a qualified foreign hire | role is in this country),
# before anything about the specific posting is known. These are not guesses about
# individual companies; they describe how a labour market works.
#
#   0.80+  a work visa is the normal route for a large share of professional hires and
#          employers are set up for it as routine
#   0.50   a named, commonly-used skilled-migration route exists and multinationals use it
#   0.25   possible but not the default; the employer has to want to
#   0.10   structurally hard, expensive, or lottery-gated
COUNTRY_SPONSOR_PRIOR = {
    # City-states and Gulf hubs whose professional workforce is substantially foreign. A
    # work visa is the ordinary route there, not an exception.
    "sg": 0.85, "hk": 0.85, "ae": 0.85, "qa": 0.85, "sa": 0.80, "lu": 0.80,
    "kw": 0.70, "om": 0.70, "bh": 0.70, "mo": 0.60,
    # Acute skilled-labour shortage and EXPANDING skilled migration: Germany's
    # Fachkräfteeinwanderungsgesetz and Chancenkarte, the Dutch kennismigrant route,
    # Ireland's Critical Skills permit, Canada's Express Entry and Global Talent Stream,
    # Australia's Skills in Demand visa, New Zealand's Green List, the Nordics' and
    # Baltics' fast-track permits, Japan's Specified Skilled Worker expansion. Silence in
    # these markets reads as "sponsorship available" - the default the person asked for.
    "de": 0.75, "nl": 0.75, "ie": 0.75, "ca": 0.70, "au": 0.70, "nz": 0.70,
    "se": 0.65, "dk": 0.65, "fi": 0.65, "no": 0.65, "is": 0.60, "at": 0.65,
    "ee": 0.65, "lt": 0.60, "lv": 0.55, "mt": 0.65, "cy": 0.55,
    "be": 0.60, "ch": 0.55, "pl": 0.55, "cz": 0.55, "pt": 0.60, "hr": 0.55,
    "si": 0.55, "sk": 0.50, "hu": 0.50, "ro": 0.50,
    "jp": 0.65, "kr": 0.50, "tw": 0.50,
    "es": 0.45, "it": 0.45, "fr": 0.50, "gr": 0.40,
    # UK - Skilled Worker is routine, but the 2025 changes raised the salary and skill
    # floors and the employer needs a sponsor licence: a real filter, middling.
    "uk": 0.50,
    # US - the H-1B lottery makes sponsorship a genuine cost decision, so an ordinary
    # role there is NOT sponsored unless the posting says so. Specialised roles and
    # startups hiring remotely on contract are the exceptions, handled below.
    "us": 0.10,
    "cn": 0.25, "il": 0.40, "za": 0.30, "br": 0.15, "mx": 0.15, "cl": 0.30,
    # Large domestic markets with deep local talent pools: an employer has little reason
    # to sponsor, and the roles are overwhelmingly advertised to locals.
    "india": 0.05, "id": 0.15, "ph": 0.15, "vn": 0.15, "th": 0.15,
    "my": 0.35, "pk": 0.05, "bd": 0.05, "lk": 0.05, "np": 0.05,
    # Remote roles are the interesting case: no visa is needed to do the work, but most
    # "remote" postings are remote *within* a country. Mid, and the region-restriction
    # detector already scopes the genuinely-restricted ones away from "remote".
    "remote": 0.45,
    "multiple": 0.40,
}
DEFAULT_PRIOR = 0.30

# 1.0 is kept for a posting that says it sponsors. A guess never reads "100%".
MOST_SURE = 0.95

# Jobs a government officially says it is short of, as fields of our tree: (listed, left out of it). Only fields where the
# whole field is on the list; a job we cannot place exactly keeps the country's prior. Read from the lists on 2 January 2027:
#   de  the EU Blue Card list (section 18g AufenthG, ISCO 132-134, 21-23, 25): make-it-in-germany.com/pdf-engpassberufe-en
#   ie  the Critical Skills Occupations List: enterprise.gov.ie, "Critical Skills Occupations List"
#   au  the Core Skills Occupation List, LIN 24/089 compilation of 28 March 2026: legislation.gov.au/F2024L01620
#   ca  the Express Entry occupation categories (software development is not among them): canada.ca, "Category-based selection"
# The Netherlands has no such list: its highly skilled migrant route goes by salary.
_CARE = ("healthcare/nursing/care_assistant", "healthcare/nursing/practical_nurse")
_SALES_ENG = ("engineering/software/solutions", "engineering/software/devrel", "engineering/software/blockchain")
SHORTAGE_OCCUPATIONS = {
    "de": (("engineering/software", "engineering/infra", "engineering/security", "engineering/hardware", "engineering/core_eng",
            "data_ai/ai_ml", "data_ai/research", "data_ai/data/data_eng", "data_ai/data/data_sci", "data_ai/data/data_arch",
            "healthcare/physician", "healthcare/nursing", "healthcare/pharma/pharmacist", "healthcare/veterinary/vet_doctor",
            "healthcare/allied_health/physio", "healthcare/allied_health/speech", "healthcare/allied_health/optometry",
            "education/school_teaching", "education/higher_ed/lecturer", "education/higher_ed/professor"),
           _CARE + _SALES_ENG + ("healthcare/physician/physician_assoc", "education/school_teaching/teaching_assistant")),
    "ie": (("engineering/software", "engineering/infra", "engineering/security", "engineering/hardware/silicon",
            "engineering/core_eng/civil", "engineering/core_eng/mechanical", "engineering/core_eng/chemical",
            "data_ai/ai_ml", "data_ai/data/data_eng", "data_ai/data/data_arch",
            "healthcare/physician", "healthcare/nursing", "healthcare/pharma/pharmacist", "healthcare/emergency/paramedic",
            "healthcare/allied_health/physio", "healthcare/allied_health/occupational", "healthcare/allied_health/speech",
            "healthcare/allied_health/imaging", "healthcare/allied_health/optometry", "healthcare/allied_health/nutrition",
            "healthcare/allied_health/podiatry_po", "healthcare/allied_health/social_work"),
           _CARE + _SALES_ENG + ("healthcare/physician/dental", "healthcare/physician/physician_assoc")),
    "au": (("engineering/software", "engineering/infra", "engineering/security", "engineering/core_eng/civil",
            "engineering/core_eng/mechanical", "engineering/core_eng/chemical", "engineering/core_eng/industrial",
            "engineering/core_eng/aerospace", "engineering/core_eng/biomedical_eng", "data_ai/data/data_sci", "data_ai/data/analytics",
            "healthcare/physician", "healthcare/nursing", "healthcare/pharma/pharmacist", "healthcare/veterinary/vet_doctor",
            "healthcare/veterinary/vet_nurse", "healthcare/allied_health/physio", "healthcare/allied_health/occupational",
            "healthcare/allied_health/speech", "healthcare/allied_health/imaging", "healthcare/allied_health/optometry",
            "healthcare/allied_health/podiatry_po", "healthcare/allied_health/social_work", "healthcare/allied_health/pharmacy_tech",
            "education/school_teaching", "education/higher_ed/lecturer", "trades/electrical_trade/electricians",
            "trades/mech_trade/plumbing", "trades/mech_trade/hvac", "trades/mech_trade/welding", "trades/construction/carpentry",
            "trades/construction/masonry", "trades/construction/painting", "trades/auto_trade/auto_tech"),
           _CARE + _SALES_ENG + ("healthcare/physician/physician_assoc", "education/school_teaching/teaching_assistant")),
    "ca": (("engineering/security", "engineering/core_eng/civil", "engineering/core_eng/mechanical", "engineering/core_eng/industrial",
            "healthcare/physician", "healthcare/nursing", "healthcare/pharma/pharmacist", "healthcare/veterinary/vet_doctor",
            "healthcare/veterinary/vet_nurse", "healthcare/emergency/paramedic", "healthcare/allied_health/physio",
            "healthcare/allied_health/occupational", "healthcare/allied_health/speech", "healthcare/allied_health/imaging",
            "healthcare/allied_health/cardio_resp", "healthcare/allied_health/pharmacy_tech", "healthcare/allied_health/lab",
            "healthcare/allied_health/optometry", "healthcare/allied_health/nutrition", "healthcare/allied_health/social_work",
            "education/school_teaching", "trades/electrical_trade/electricians", "trades/mech_trade/plumbing", "trades/mech_trade/hvac",
            "trades/mech_trade/welding", "trades/mech_trade/machining", "trades/mech_trade/heavy_mech", "trades/mech_trade/industrial_mech",
            "trades/construction/carpentry", "trades/construction/masonry", "trades/construction/roofing", "trades/construction/painting",
            "trades/construction/estimating", "trades/auto_trade/auto_tech", "operations/maritime_aviation/aircraft_maint"), ()),
}


def on_shortage_list(scope: str, category: str) -> bool:
    """Whether the country officially lists this field of work as one it is short of."""
    listed, left_out = SHORTAGE_OCCUPATIONS.get(scope, ((), ()))
    within = lambda paths: any(category == p or category.startswith(p + "/") for p in paths)      # noqa: E731
    return bool(category) and within(listed) and not within(left_out)


# Employer shapes that move the prior. A firm running a whole region from one city is
# hiring across that region whatever the posting says.
_GLOBAL_HIRER_RE = re.compile(
    r"\b(?:relocation (?:assistance|support|package|provided)|we will relocate|"
    r"relocat\w+ to)\b"
    r"|\b(?:global|international) (?:mobility|assignment|transfer)\b"
    r"|\bwork permit (?:support|assistance|provided|arranged)\b"
    r"|\bvisa (?:support|assistance|process|application)\b"
    r"|\bimmigration (?:support|assistance|team|counsel)\b"
    r"|\bcandidates from (?:any|all) (?:country|countries|locations?)\b"
    r"|\bapplicants? from (?:around the world|anywhere)\b"
    r"|\bwe hire globally\b|\bglobally distributed\b",
    re.I)

# Roles where the talent pool is small enough that employers routinely go abroad. These
# are the ones that get sponsored when nothing else does.
_SCARCE_SKILL_RE = re.compile(
    r"\b(?:quantitative (?:researcher|trader|developer|analyst)|quant)\b"
    r"|\b(?:high[\s-]frequency|low[\s-]latency|algorithmic) trading\b"
    r"|\b(?:research scientist|applied scientist|research engineer)\b"
    r"|\b(?:machine learning|deep learning|ai) (?:research|scientist|engineer)\b"
    r"|\b(?:asic|rtl|vlsi|silicon|chip|analog|physical design|dft) \w*\s*(?:engineer|design)\b"
    r"|\b(?:compiler|kernel|firmware|distributed systems) engineer\b"
    r"|\b(?:staff|principal|distinguished|senior staff) \w+ engineer\b"
    r"|\bpost[\s-]?doc\w*\b|\bphd\b",
    re.I)

# Things that make sponsorship impossible or near enough, whatever the country prior says.
_BLOCKS_SPONSORSHIP_RE = re.compile(
    r"\b(?:security clearance|top secret|ts/sci|sci clearance|public trust)\b"
    r"|\b(?:must be a )?(?:us|u\.s\.) citizen\b|\bcitizenship required\b"
    r"|\bitar\b|\bexport control\b"
    r"|\bgovernment security vetting\b|\bsc cleared\b|\bdv cleared\b"
    r"|\bnational of the\b.{0,30}\bonly\b",
    re.I)

_NO_CLEARANCE_RE = re.compile(
    r"\bno\s+(?:security\s+)?clearance\b|\bsecurity clearance (?:is )?not (?:required|needed)\b", re.I)

# "Active Secret clearance preferred", "security clearance is a plus": welcome, not asked for. The words between may
# not hold a verb of their own ("clearance required, AWS preferred" still asks for the clearance).
CLEARANCE_OPTIONAL_RE = re.compile(
    r"\b(?:active\s+|current\s+|existing\s+|an?\s+|u\.?s\.?\s+|government\s+)*(?:(?:top\s+)?secret|ts\s*[/-]\s*sci|public\s+trust|security|sc|dv|nv1|nv2)"
    r"(?:\s*/\s*sci)?(?:\s+(?:security\s+)?(?:clearance|cleared))?\s*(?:is\s+|are\s+|[(\-,:]\s*)?(?:strongly\s+|highly\s+)?"
    r"(?:preferred|desired|desirable|a\s+(?:big\s+|strong\s+)?plus|an?\s+(?:added\s+)?(?:advantage|bonus|asset)|nice\s+to\s+have|advantageous|beneficial|helpful)\b"
    # "... a U.S. security clearance" and, as the next heading, "Preferred Requirements:"
    r"(?!\s*(?:requirements?|qualifications?|skills?|experience|criteria|education|attributes)\b)"
    r"|\b(?:preferred|desired|desirable|nice\s+to\s+have|bonus)\s*[:\-]\s*(?:an?\s+)?(?:active\s+|current\s+)?(?:(?:top\s+)?secret|ts\s*/\s*sci|security)\s+clearance\b", re.I)

# A role explicitly aimed at local/domestic candidates.
_LOCAL_ONLY_RE = re.compile(
    r"\bmust (?:already )?(?:have|possess) (?:the )?(?:legal )?right to work\b"
    r"|\bmust be (?:legally )?authori[sz]ed to work\b"
    r"|\bwithout (?:the need for )?sponsorship\b"
    r"|\bno (?:visa )?sponsorship\b|\bsponsorship (?:is )?not (?:available|offered|provided)\b"
    r"|\bwe (?:are )?(?:un(?:able|willing)|cannot|can't|do not|don't) (?:to )?sponsor\b"
    r"|\blocal candidates only\b|\bonly local applicants\b",
    re.I)

# Where the explanation shown to a user comes from. Kept short - it goes on a card.
BASIS_LABELS = {
    "explicit_yes": "the posting says it sponsors",
    "explicit_no": "the posting says it does not sponsor",
    "blocked": "requires clearance or citizenship",
    "local_only": "asks for existing right to work",
    "relocation": "offers relocation or visa support",
    "hub": "in a market where work visas are the norm",
    "scarce_skill": "a specialism employers routinely hire abroad for",
    "shortage_occupation": "on this country's official list of jobs it is short of",
    "country_prior": "typical for this country",
    "us_default": "US roles rarely sponsor unless the posting says so",
    "mnc_local_hiring": "global employer that staffs this role from its own offices abroad",
    "startup_flexible": "startup hiring remotely or on contract",
}

# Lottery-gated or otherwise expensive work-visa regimes: an ordinary role is not
# sponsored there by default.
HARD_VISA_SCOPES = {"us"}

# Multinationals running global capability centres (GCCs / captive delivery centres) in
# India, Poland, the Philippines, Mexico, Malaysia, Costa Rica and the like. For a generic
# role in a country where a visa costs them money, they hire from the centre in the
# candidate's own country instead - so they do not sponsor it, unless the role is
# specialised. Matched on the employer name; `org_type` alone (board size) cannot tell a
# GCC operator from a large regional hospital.
_GCC_EMPLOYER_RE = re.compile(
    r"\b(?:google|alphabet|microsoft|amazon|aws|meta\b|facebook|apple|oracle|ibm|intel|"
    r"nvidia|qualcomm|amd\b|cisco|adobe|salesforce|sap\b|vmware|broadcom|dell|hp\b|hpe\b|"
    r"hewlett|texas\s+instruments|micron|western\s+digital|applied\s+materials|"
    r"servicenow|workday|intuit|paypal|uber|walmart|target\b|lowe'?s|home\s+depot|"
    r"kroger|costco|tesco|ikea|"
    r"jpmorgan|jp\s*morgan|j\.p\.\s*morgan|chase\b|goldman\s+sachs|morgan\s+stanley|citi(?:group|bank)?\b|"
    r"bank\s+of\s+america|wells\s+fargo|hsbc|barclays|deutsche\s+bank|ubs\b|"
    r"standard\s+chartered|bnp\s+paribas|societe\s+generale|credit\s+suisse|natwest|lloyds|"
    r"american\s+express|mastercard|visa\s+inc|fidelity|state\s+street|blackrock|"
    r"northern\s+trust|bny|bank\s+of\s+new\s+york|vanguard|nomura|macquarie|ing\b|"
    r"accenture|deloitte|pwc|pricewaterhouse|ernst\s*&\s*young|\bey\b|kpmg|capgemini|"
    r"cognizant|infosys|tata\s+consultancy|tcs\b|wipro|hcl|tech\s+mahindra|genpact|"
    r"exl\b|wns\b|concentrix|teleperformance|ltimindtree|mphasis|"
    r"siemens|bosch|honeywell|general\s+electric|ge\s+(?:aerospace|vernova|healthcare)|"
    r"philips|abb\b|schneider\s+electric|caterpillar|john\s+deere|deere|boeing|airbus|"
    r"rolls[\s-]royce|shell\b|bp\b|unilever|procter|p&g|nestl[eé]|pepsico|coca[\s-]cola|"
    r"mondelez|diageo|astrazeneca|novartis|pfizer|sanofi|gsk|roche|bayer|"
    r"johnson\s*&\s*johnson|merck|abbott|medtronic|optum|unitedhealth|cvs|"
    r"ericsson|nokia|verizon|at&t|vodafone|ntt|fujitsu|hitachi|"
    r"mckinsey|boston\s+consulting|bcg\b|bain\b|lseg|london\s+stock\s+exchange|"
    r"thomson\s+reuters|s&p\s+global|moody'?s|gartner|maersk|dhl|fedex|ups\b)", re.I)

# A remote contract/freelance engagement, or a stated hire-anywhere: the arrangements
# under which an early-stage startup engages someone wherever they are, with no visa
# involved at all. Part-time, temporary and a W2 contract on site still need US work
# authorisation, so they do not count.
_INFORMAL_TYPES = {"contract", "contractor", "freelance"}


def sponsorship_likelihood(explicit, location_scope, text="", role_type="",
                           org_type="", company="", employment_type="",
                           work_arrangement="", hires_globally=None, clearance_req="none", citizenship_req="none",
                           category_path="") -> tuple[float, str]:
    """(probability 0..1, basis key) that a foreign candidate could be sponsored.

    `explicit` is the tri-state the extractor produced: True/False when the posting says
    so, None when it is silent - which is the overwhelming majority. A stated answer is
    never overridden; the rest of this only fills the silence, and only ever with a
    default the feed labels as estimated.

    Defaults, in the order they apply:
      * clearance / citizenship / right-to-work language: no.
      * the US: no, unless the role is specialised, or an early-stage startup is hiring
        it remotely / on contract (where no visa is needed at all).
      * a skilled-shortage market (Germany, Canada, Australia, the Gulf...): yes, and more so for a job on that
        country's official shortage list (SHORTAGE_OCCUPATIONS).
      * a multinational with offices in the candidate's own country: no for a generic
        role anywhere - it staffs those from its own centre there - yes if specialised.
      * startups lean towards yes, more so in easy-visa markets and specialised roles.
      * junior and generic roles lean towards no everywhere.
    """
    if explicit is True:
        return 1.0, "explicit_yes"
    if explicit is False:
        return 0.0, "explicit_no"

    blob = text or ""
    # Hard blockers first: a clearance requirement is not a probability. `clearance_req` is the
    # tagger's reading, which knows every scheme's wording and that "no clearance needed" is not one.
    if {clearance_req, citizenship_req} - {None, "", "none"} or _BLOCKS_SPONSORSHIP_RE.search(
            CLEARANCE_OPTIONAL_RE.sub(" ", _NO_CLEARANCE_RE.sub(" ", blob))):
        return 0.0, "blocked"
    if _LOCAL_ONLY_RE.search(blob):
        return 0.05, "local_only"

    scope = (location_scope or "").strip().lower()
    p = COUNTRY_SPONSOR_PRIOR.get(scope, DEFAULT_PRIOR)
    basis = "hub" if p >= 0.60 else "country_prior"
    specialised = bool(_SCARCE_SKILL_RE.search(blob))
    relocation = bool(_GLOBAL_HIRER_RE.search(blob))
    gcc_mnc = bool(company and _GCC_EMPLOYER_RE.search(company))
    startup = org_type == "startup"
    informal = hires_globally is True or (
        work_arrangement == "remote"
        and str(employment_type or "").lower().replace("-", "_") in _INFORMAL_TYPES)
    generic = role_type in ("internship", "new_grad", "junior")
    short_of = on_shortage_list(scope, category_path or "")

    # Relocation or visa *support* language is nearly as good as saying yes: an employer
    # does not offer to move someone it cannot hire.
    if relocation:
        p, basis = max(p, 0.80), "relocation"
    elif scope in HARD_VISA_SCOPES:
        if specialised:
            p, basis = max(p, 0.55), "scarce_skill"
        elif startup and informal and not gcc_mnc:
            p, basis = max(p, 0.50), "startup_flexible"
        else:
            p, basis = min(p, 0.10), "us_default"
    else:
        if specialised:
            p = p + 0.25
            if basis == "country_prior":
                basis = "scarce_skill"
        if startup:
            # Startups compete for talent they cannot find locally and have no foreign
            # office to fall back on; easiest where the visa itself is easy.
            p += 0.10 if p >= 0.50 else 0.05
        if short_of:
            p, basis = max(p, 0.80), "shortage_occupation"

    # A GCC multinational fills a generic role from its centre in the candidate's own
    # country. Hubs are capped higher: their professional workforce is mostly foreign. The country decides which cap,
    # not the odds so far: a shortage list does not change where such an employer hires.
    if gcc_mnc and not specialised and not relocation:
        hub = COUNTRY_SPONSOR_PRIOR.get(scope, DEFAULT_PRIOR) >= 0.80
        cap = 0.03 if scope in HARD_VISA_SCOPES else (0.50 if hub else 0.30)
        if p > cap:
            p, basis = cap, "mnc_local_hiring"

    # Interns, new grads and juniors are sponsored far less often: the cost is the same
    # and the local pool for the role is deep.
    if generic and not relocation:
        p *= 0.70 if basis == "shortage_occupation" else 0.55

    return round(max(0.0, min(MOST_SURE, p)), 3), basis


# The bar for "show this in a feed that asked for roles abroad". Set where a candidate's
# time is better spent applying than not: below this, the odds are poor enough that the
# application is usually wasted, and the feed fills with noise.
SPONSOR_FEED_THRESHOLD = 0.45


# ---------------------------------------------------------------------------
# EDUCATION PRIORS
# ---------------------------------------------------------------------------
# Most postings never state a degree. Leaving them `unspecified` is correct - and it is
# also why an education filter can only ever narrow to the 1% that said something. These
# infer the ordinary requirement so a filter has something to rank on, always marked as
# inferred so a stated requirement outranks it.
_DEGREE_IMPLIED_RE = re.compile(
    r"\b(?:phd|doctoral|post[\s-]?doc)\b", re.I)
_MASTERS_IMPLIED_RE = re.compile(
    r"\b(?:research scientist|applied scientist|quantitative researcher|"
    r"principal scientist|staff scientist)\b", re.I)
_NO_DEGREE_RE = re.compile(
    r"\b(?:no degree required|degree not required|equivalent experience|"
    r"or equivalent practical experience|self[\s-]taught welcome|"
    r"no (?:formal )?(?:qualifications?|experience) (?:required|needed|necessary)|"
    r"bootcamp graduates)\b", re.I)

# Apprenticeships and trainee schemes are the route INTO a field for people without its
# qualification; inferring the qualification would hide them from exactly those people.
_TRAINING_ROUTE_RE = re.compile(
    r"\b(?:apprentice\w*|trainee\w*|helper|labou?rer|pre[\s-]?apprentice\w*|"
    r"learnership|ausbildung|azubi)\b", re.I)
# Technician-grade titles inside an engineering field: a diploma, not a degree.
_TECHNICIAN_RE = re.compile(
    r"\b(?:technician|technologist|tech\b|operator|drafts(?:man|person)|draughts(?:man|person)|"
    r"fitter|machinist|installer|inspector|assembler|mechanic|maintenance|"
    r"cad\s+designer|lab\s+assistant)\b", re.I)

_NURSE_TITLE_RE = re.compile(r"\b(?:nurse|nursing|rn|lpn|lvn|rgn|midwi\w*|"
                             r"krankenpfleger\w*|pflegefachkraft|enfermer[oa]|infirmi[eè]re?)\b", re.I)

# Fields where the qualification is a gate, not a preference: nobody is hired as a
# mechanical, civil or software engineer, a nurse, a lawyer or an accountant straight
# from school. Inferred from the field when the posting is silent and, unlike every
# other inference, allowed to EXCLUDE - a college dropout looking for sales jobs was
# being shown engineering roles because "the posting didn't say". Longest prefix wins.
_FIELD_REQUIRES = {
    "engineering": "bachelors",
    "engineering/it_support": None,       # certifications and experience, not a degree
    "data_ai": "bachelors",
    "healthcare/physician": "bachelors",  # MBBS is the undergraduate medical degree
    "healthcare/nursing": "diploma",      # GNM / ADN / diploma nursing qualify
    "healthcare/pharma": "bachelors",
    "healthcare/biotech": "bachelors",
    "healthcare/veterinary": "bachelors",
    # Jobs inside a licensed field that the licence is not for.
    "healthcare/nursing/care_assistant": None, "healthcare/veterinary/pet_care": None,
    "healthcare/veterinary/vet_nurse": "diploma",
    "legal/counsel": "bachelors",
    "legal/litigation": "bachelors",
    "legal/litigation/courts": None,
    "finance/ib": "bachelors", "finance/markets": "bachelors",
    "finance/research_fin": "bachelors", "finance/am": "bachelors",
    "finance/pe_vc": "bachelors", "finance/corpfin": "bachelors",
    "finance/accounting": "bachelors", "finance/tax": "bachelors",
    "finance/accounting/bookkeeping": None, "finance/accounting/ap_ar": None,
    "finance/credit_risk": "bachelors",
    "education/school_teaching": "bachelors", "education/higher_ed": "bachelors",
}
# Fields that USUALLY want a qualification but where people do get in without one.
# Inferred so a filter can rank on it, never to exclude.
_FIELD_USUALLY = {
    "trades": "diploma",                  # ITI / trade school / Cert III / NVQ
    "healthcare/allied_health": "diploma",
    "healthcare/emergency": "diploma",
    "hospitality/beauty_wellness": "diploma",
    "engineering/it_support": "diploma",
    "product": "bachelors",
    "business/consulting": "bachelors",
    "public/policy": "bachelors",
    "environment/env_science": "bachelors", "environment/sustainability": "bachelors",
    "education/library": "bachelors", "education/childcare": "diploma",
    "trades/crafts": "diploma",
}
_NO_DEGREE_CATEGORIES = (
    "hospitality/fnb", "hospitality/retail_ops",
    "operations/supply_chain/warehouse", "operations/supply_chain/lastmile",
    "trades/cleaning", "trades/driving", "trades/security_services", "trades/landscaping",
    "healthcare/nursing/care_assistant", "healthcare/veterinary/pet_care",
    "environment/farming/farm_work", "environment/farming/greenhouse", "environment/water_waste/recycling",
    "education/childcare/nanny", "hospitality/casino", "hospitality/funeral",
)


def _longest_prefix(cat, table):
    best = None
    for prefix in table:
        if (cat == prefix or cat.startswith(prefix + "/")) and (best is None or len(prefix) > len(best)):
            best = prefix
    return best


def education_likelihood(explicit_req, category_path="", text="", role_type="",
                         employment_type=""):
    """(level, confidence, basis). `explicit_req` of anything but 'unspecified' wins.

    basis "field_requires_a_degree" is the one inference the feed lets exclude (see
    FIELD_GATE_BASIS); every other inferred level only ranks. Returns ('unspecified', 0.0,
    ...) rather than guessing when there is no basis - an invented requirement would hide
    roles from exactly the people a "no degree needed" filter is for.
    """
    if explicit_req and explicit_req != "unspecified":
        return explicit_req, 1.0, "explicit"
    blob = text or ""
    if _NO_DEGREE_RE.search(blob):
        return "unspecified", 0.0, "explicitly_open"
    title = blob.split("\n", 1)[0]
    if (_TRAINING_ROUTE_RE.search(title)
            or str(employment_type or "").lower() in ("apprenticeship", "trainee", "volunteer")):
        return "unspecified", 0.0, "training_route"
    cat = category_path or ""
    if cat.startswith(_NO_DEGREE_CATEGORIES):
        return "unspecified", 0.0, "field_rarely_requires_one"
    gate = _longest_prefix(cat, _FIELD_REQUIRES)
    # Nursing's gate is for nurses: carers, aides and healthcare assistants filed under
    # it are hired without a nursing qualification.
    if gate == "healthcare/nursing" and not _NURSE_TITLE_RE.search(title):
        gate = None
    if gate and _FIELD_REQUIRES[gate] and role_type != "internship":
        if _FIELD_REQUIRES[gate] == "bachelors" and _TECHNICIAN_RE.search(title):
            return "diploma", 0.6, "field_usually_requires_one"
        return _FIELD_REQUIRES[gate], 0.85, FIELD_GATE_BASIS
    if _DEGREE_IMPLIED_RE.search(blob):
        return "phd", 0.7, "role_implies_doctorate"
    if _MASTERS_IMPLIED_RE.search(blob):
        return "masters", 0.6, "role_implies_masters"
    usual = _longest_prefix(cat, _FIELD_USUALLY)
    if usual:
        return _FIELD_USUALLY[usual], 0.6, "field_usually_requires_one"
    if role_type in ("internship", "new_grad"):
        return "bachelors", 0.5, "early_career_implies_study"
    return "unspecified", 0.0, "unknown"


FIELD_GATE_BASIS = "field_requires_a_degree"


# ---------------------------------------------------------------------------
# WORK ARRANGEMENT DEFAULT
# ---------------------------------------------------------------------------
# Most postings never say. For work that physically happens somewhere - a ward, a
# kitchen, a building site, a warehouse floor, a classroom - the answer is not in
# doubt, and leaving it `unspecified` is what kept work-arrangement coverage near 30%.
_ON_SITE_FIELDS = (
    "trades", "hospitality/hotel_ops", "hospitality/fnb", "hospitality/retail_ops",
    "hospitality/events", "hospitality/beauty_wellness",
    "healthcare/nursing", "healthcare/physician", "healthcare/allied_health",
    "healthcare/emergency", "healthcare/veterinary",
    "operations/supply_chain/warehouse", "operations/supply_chain/lastmile",
    "operations/manufacturing", "operations/facilities", "operations/maritime_aviation",
    "education/school_teaching", "public/defence", "media/sports",
    "education/childcare", "public/emergency_services", "hospitality/casino", "hospitality/funeral",
    "environment/farming", "environment/forestry_fishing", "environment/mining",
    "environment/water_waste", "environment/oil_gas/upstream", "environment/oil_gas/refining",
)
_REMOTE_CAPABLE_RE = re.compile(
    r"\b(?:tele\s?health|tele\s?medicine|virtual|remote|work\s+from\s+home|telecommut\w*|"
    r"call\s+cent(?:er|re)|online\s+tutor\w*|e-?learning)\b", re.I)


# Repairing things at the customer's: on the road, so never remote.
_ON_THE_ROAD_RE = re.compile(r"\b(?:field\s+(?:service|technician)|service\s+technician|install(?:ation|er)\s+technician)\b", re.I)


def work_arrangement_default(stated, category_path="", text=""):
    """(arrangement, inferred?) - the stated value when there is one, else on_site for
    physically-bound fields, else unspecified."""
    if stated in ("remote", "hybrid", "on_site"):
        return stated, False
    cat = category_path or ""
    on_the_road = _ON_THE_ROAD_RE.search((text or "").split("\n", 1)[0])
    if (cat.startswith(_ON_SITE_FIELDS) or on_the_road) and not _REMOTE_CAPABLE_RE.search(text or ""):
        return "on_site", True
    return "unspecified", False


def demo() -> None:
    """Self-check: the cases this module exists to get right."""
    # A stated answer is never overridden.
    assert sponsorship_likelihood(True, "us") == (1.0, "explicit_yes")
    assert sponsorship_likelihood(False, "sg") == (0.0, "explicit_no")

    # Silence in Singapore/HK is not a "no" - it is how those markets work.
    sg, _ = sponsorship_likelihood(None, "sg")
    hk, _ = sponsorship_likelihood(None, "hk")
    us, _ = sponsorship_likelihood(None, "us")
    ind, _ = sponsorship_likelihood(None, "india")
    assert sg > 0.8 and hk > 0.8, (sg, hk)
    assert us < 0.3, us
    assert ind < 0.2, ind
    assert sg > us > ind

    # EU sits between: a named route exists and multinationals use it.
    de, _ = sponsorship_likelihood(None, "de")
    assert us < de < sg, (us, de, sg)

    # A scarce specialism raises a low prior enough to matter.
    plain, _ = sponsorship_likelihood(None, "us", "Software Engineer building web apps.")
    quant, _ = sponsorship_likelihood(None, "us", "Quantitative Researcher, low-latency trading.")
    assert quant > plain, (plain, quant)

    # Relocation support is nearly as good as saying yes.
    reloc, basis = sponsorship_likelihood(None, "us", "Relocation assistance provided.")
    assert reloc >= 0.8 and basis == "relocation", (reloc, basis)

    # Clearance and right-to-work language override the country prior entirely.
    assert sponsorship_likelihood(None, "sg", "Requires an active security clearance.")[0] == 0.0
    assert sponsorship_likelihood(None, "de", "You must already have the right to work here.")[0] <= 0.05

    # An internship is sponsored less often than the same role at senior level.
    intern, _ = sponsorship_likelihood(None, "de", "", role_type="internship")
    senior, _ = sponsorship_likelihood(None, "de", "", role_type="senior")
    assert intern < senior, (intern, senior)

    # Education: stated wins; a field that never asks for a degree is left open.
    assert education_likelihood("masters", "", "")[:2] == ("masters", 1.0)
    assert education_likelihood("unspecified", "trades/electrical_trade")[:3:2] == (
        "diploma", "field_usually_requires_one")
    assert education_likelihood("unspecified", "healthcare/physician/cardio")[0] == "bachelors"
    assert education_likelihood("unspecified", "", "or equivalent practical experience")[0] == "unspecified"
    # Engineering is a gate; its apprenticeships and technicians are not.
    assert education_likelihood("unspecified", "engineering/core_eng/mechanical",
                                "Mechanical Engineer\nPune")[2] == FIELD_GATE_BASIS
    assert education_likelihood("unspecified", "engineering/core_eng/mechanical",
                                "Mechanical Engineering Apprentice\nPune")[0] == "unspecified"
    assert education_likelihood("unspecified", "engineering/core_eng/mechanical",
                                "Maintenance Technician\nPune")[0] == "diploma"
    assert education_likelihood("unspecified", "business/sales", "Sales Executive")[0] == "unspecified"

    # The US does not sponsor by default; specialised roles and remote startups can.
    assert sponsorship_likelihood(None, "us", "Account Executive")[1] == "us_default"
    assert sponsorship_likelihood(None, "us", "Research Scientist")[0] >= SPONSOR_FEED_THRESHOLD
    assert sponsorship_likelihood(None, "us", "Backend Engineer", org_type="startup",
                                  work_arrangement="remote", employment_type="contract"
                                  )[0] >= SPONSOR_FEED_THRESHOLD
    assert sponsorship_likelihood(None, "us", "Server", org_type="startup",
                                  employment_type="part_time")[1] == "us_default"
    assert education_likelihood("unspecified", "healthcare/nursing", "In Home Caregiver")[0] == "unspecified"
    assert education_likelihood("unspecified", "healthcare/nursing", "ICU Nurse")[2] == FIELD_GATE_BASIS
    # A shortage market sponsors by default; a GCC multinational there does not for a
    # generic role, but does for a specialised one.
    assert sponsorship_likelihood(None, "de", "Backend Engineer")[0] >= SPONSOR_FEED_THRESHOLD
    gen, b = sponsorship_likelihood(None, "de", "Backend Engineer", company="Accenture")
    assert gen < SPONSOR_FEED_THRESHOLD and b == "mnc_local_hiring", (gen, b)
    assert sponsorship_likelihood(None, "de", "Research Scientist",
                                  company="Accenture")[0] >= SPONSOR_FEED_THRESHOLD

    # Physically-bound work is on site unless stated otherwise.
    assert work_arrangement_default("unspecified", "healthcare/nursing/icu", "ICU Nurse") == ("on_site", True)
    assert work_arrangement_default("remote", "healthcare/nursing", "x") == ("remote", False)
    assert work_arrangement_default("unspecified", "healthcare/nursing", "Telehealth Nurse")[0] == "unspecified"

    print("inference self-check ok - %d country priors" % len(COUNTRY_SPONSOR_PRIOR))


if __name__ == "__main__":
    demo()
