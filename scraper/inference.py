"""Probabilistic signals, for the far larger half of the index that states nothing.

The explicit extractors in `hierarchical_tagger` answer "what does this posting say". This
module answers "what is almost certainly true of it anyway", and marks the difference so
the feed can rank a stated fact above an inferred one.

Why this has to exist
---------------------
Sponsorship is the clearest case. Measured on the live index, `visa_supported` is non-null
on well under 1% of rows — and that is not a extraction bug, it is how job postings are
written:

  * An Indian role advertised to Indian candidates has no reason to mention a visa. The
    question is moot for the people it is aimed at.
  * A US posting usually only mentions sponsorship to *refuse* it, because the H-1B
    lottery makes it expensive — so silence there leans negative.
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
    # City-states and hubs whose professional workforce is substantially foreign. A global
    # firm posting here is hiring internationally by construction.
    "sg": 0.85, "hk": 0.85, "ae": 0.85, "qa": 0.85, "sa": 0.75, "lu": 0.80,
    # EU/EEA — Blue Card, highly-skilled-migrant and equivalents are standard and named.
    "nl": 0.70, "de": 0.65, "ie": 0.70, "ch": 0.60, "se": 0.60, "dk": 0.60,
    "be": 0.55, "at": 0.55, "fi": 0.55, "no": 0.55, "pl": 0.50, "cz": 0.50,
    "es": 0.40, "it": 0.40, "pt": 0.45, "fr": 0.50,
    # UK — Skilled Worker route is routine, but the employer needs a sponsor licence, so
    # it is a real filter rather than a formality.
    "uk": 0.55,
    # Canada and Australia actively recruit abroad; both have employer-driven routes.
    "ca": 0.60, "au": 0.55, "nz": 0.50,
    # US — the lottery makes sponsorship a genuine cost decision, and silence more often
    # means "no" than "yes". Deliberately the lowest of the developed markets.
    "us": 0.20,
    "jp": 0.45, "kr": 0.35, "tw": 0.35, "cn": 0.25,
    "il": 0.35, "za": 0.30, "br": 0.20, "mx": 0.20,
    # Large domestic markets with deep local talent pools: an employer has little reason
    # to sponsor, and the roles are overwhelmingly advertised to locals.
    "india": 0.10, "id": 0.15, "ph": 0.15, "vn": 0.15, "th": 0.15,
    "my": 0.35, "pk": 0.10, "bd": 0.10, "lk": 0.10, "np": 0.10,
    # Remote roles are the interesting case: no visa is needed to do the work, but most
    # "remote" postings are remote *within* a country. Mid, and the region-restriction
    # detector already scopes the genuinely-restricted ones away from "remote".
    "remote": 0.45,
    "multiple": 0.40,
}
DEFAULT_PRIOR = 0.30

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

# A role explicitly aimed at local/domestic candidates.
_LOCAL_ONLY_RE = re.compile(
    r"\bmust (?:already )?(?:have|possess) (?:the )?(?:legal )?right to work\b"
    r"|\bmust be (?:legally )?authori[sz]ed to work\b"
    r"|\bwithout (?:the need for )?sponsorship\b"
    r"|\bno (?:visa )?sponsorship\b|\bsponsorship (?:is )?not (?:available|offered|provided)\b"
    r"|\bwe (?:are )?(?:un(?:able|willing)|cannot|can't|do not|don't) (?:to )?sponsor\b"
    r"|\blocal candidates only\b|\bonly local applicants\b",
    re.I)

# Where the explanation shown to a user comes from. Kept short — it goes on a card.
BASIS_LABELS = {
    "explicit_yes": "the posting says it sponsors",
    "explicit_no": "the posting says it does not sponsor",
    "blocked": "requires clearance or citizenship",
    "local_only": "asks for existing right to work",
    "relocation": "offers relocation or visa support",
    "hub": "in a market where work visas are the norm",
    "scarce_skill": "a specialism employers routinely hire abroad for",
    "country_prior": "typical for this country",
}


def sponsorship_likelihood(explicit, location_scope, text="", role_type="",
                           org_type="") -> tuple[float, str]:
    """(probability 0..1, basis key) that a foreign candidate could be sponsored.

    `explicit` is the tri-state the extractor produced: True/False when the posting says
    so, None when it is silent — which is the overwhelming majority. A stated answer is
    never overridden; the rest of this only fills the silence.
    """
    if explicit is True:
        return 1.0, "explicit_yes"
    if explicit is False:
        return 0.0, "explicit_no"

    blob = text or ""
    # Hard blockers first: a clearance requirement is not a probability.
    if _BLOCKS_SPONSORSHIP_RE.search(blob):
        return 0.0, "blocked"
    if _LOCAL_ONLY_RE.search(blob):
        return 0.05, "local_only"

    scope = (location_scope or "").strip().lower()
    p = COUNTRY_SPONSOR_PRIOR.get(scope, DEFAULT_PRIOR)
    basis = "country_prior"

    # Relocation or visa *support* language is nearly as good as saying yes: an employer
    # does not offer to move someone it cannot hire.
    if _GLOBAL_HIRER_RE.search(blob):
        p = max(p, 0.80)
        basis = "relocation"
    elif p >= 0.60:
        basis = "hub"

    # A specialism with a thin local pool raises it everywhere, most visibly in the US,
    # where the prior is low precisely because ordinary roles are not worth the lottery.
    if _SCARCE_SKILL_RE.search(blob):
        p = min(1.0, p + 0.25)
        if basis == "country_prior":
            basis = "scarce_skill"

    # Interns and new grads are sponsored far less often — the cost is the same and the
    # commitment is shorter. Startups sponsor less than multinationals for the same reason.
    if role_type in ("internship", "new_grad"):
        p *= 0.55
    if org_type == "startup":
        p *= 0.75
    elif org_type == "mnc":
        p = min(1.0, p * 1.15)

    return round(max(0.0, min(1.0, p)), 3), basis


# The bar for "show this in a feed that asked for roles abroad". Set where a candidate's
# time is better spent applying than not: below this, the odds are poor enough that the
# application is usually wasted, and the feed fills with noise.
SPONSOR_FEED_THRESHOLD = 0.45


# ---------------------------------------------------------------------------
# EDUCATION PRIORS
# ---------------------------------------------------------------------------
# Most postings never state a degree. Leaving them `unspecified` is correct — and it is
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
    r"or equivalent practical experience|self[\s-]taught welcome)\b", re.I)

# Categories whose roles essentially always require a degree, and those that essentially
# never do. Anything not listed stays unspecified rather than being guessed at.
_DEGREE_CATEGORIES = (
    "healthcare/physician", "healthcare/pharma", "healthcare/biotech",
    "legal/counsel", "legal/litigation", "data_ai/research",
    "engineering/hardware/silicon", "finance/ib", "finance/markets",
)
_NO_DEGREE_CATEGORIES = (
    "trades", "hospitality/fnb", "hospitality/retail_ops",
    "operations/supply_chain/warehouse", "operations/supply_chain/lastmile",
)


def education_likelihood(explicit_req, category_path="", text="", role_type=""):
    """(level, confidence, basis). `explicit_req` of anything but 'unspecified' wins.

    Returns ('unspecified', 0.0, ...) rather than guessing when there is no basis — an
    invented requirement would hide roles from exactly the people a "no degree needed"
    filter is for.
    """
    if explicit_req and explicit_req != "unspecified":
        return explicit_req, 1.0, "explicit"
    blob = text or ""
    if _NO_DEGREE_RE.search(blob):
        return "unspecified", 0.0, "explicitly_open"
    if _DEGREE_IMPLIED_RE.search(blob):
        return "phd", 0.7, "role_implies_doctorate"
    if _MASTERS_IMPLIED_RE.search(blob):
        return "masters", 0.6, "role_implies_masters"
    cat = category_path or ""
    if cat.startswith(_DEGREE_CATEGORIES):
        return "bachelors", 0.65, "field_requires_a_degree"
    if cat.startswith(_NO_DEGREE_CATEGORIES):
        return "unspecified", 0.0, "field_rarely_requires_one"
    if role_type in ("internship", "new_grad"):
        return "bachelors", 0.5, "early_career_implies_study"
    return "unspecified", 0.0, "unknown"


def demo() -> None:
    """Self-check: the cases this module exists to get right."""
    # A stated answer is never overridden.
    assert sponsorship_likelihood(True, "us") == (1.0, "explicit_yes")
    assert sponsorship_likelihood(False, "sg") == (0.0, "explicit_no")

    # Silence in Singapore/HK is not a "no" — it is how those markets work.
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
    assert education_likelihood("unspecified", "trades/electrical_trade")[0] == "unspecified"
    assert education_likelihood("unspecified", "healthcare/physician/cardio")[0] == "bachelors"
    assert education_likelihood("unspecified", "", "or equivalent practical experience")[0] == "unspecified"

    print("inference self-check ok — %d country priors" % len(COUNTRY_SPONSOR_PRIOR))


if __name__ == "__main__":
    demo()
