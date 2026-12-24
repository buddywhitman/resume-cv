#!/usr/bin/env python3
"""Eligibility gate: can this candidate actually take this role? Regex and lookups only, no model calls.

    python jobhunt/eligibility.py --title T --company C --location L [--work-mode remote] [--role-type internship] [--jd jd.md]
    python jobhunt/eligibility.py --selftest

`check(job, text)` returns {"verdict", "reasons", "needs", "facts"}:
    ok       every rule passes
    stretch  passes, with a named reach (experience one notch above, start date to negotiate, sponsorship needed)
    watch    right kind of role, wrong timing (for example an on-site internship before the in-office date)
    unknown  cannot decide yet: `needs` says what is missing ("jd", "stage")
    no       a rule fails; the reason says which

Rules live in config.yaml → `eligibility`. `text` is the posting's description; without it only the
listing-level rules run and anything that needs the description comes back as `unknown` (needs: jd).
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402

INDIA = re.compile(r"\bindia\b|bengaluru|bangalore|hyderabad|\bpune\b|gurgaon|gurugram|noida|mumbai|chennai|delhi|\bncr\b|kolkata|ahmedabad|kochi|coimbatore|\bgoa\b|jaipur|chandigarh|mysuru|mysore|thiruvananthapuram|trivandrum|indore|karnataka|telangana|maharashtra|tamil nadu", re.I)
OPEN_REMOTE = re.compile(r"\b(apac|asia|global|globally|worldwide|anywhere|international|emea ?/ ?apac)\b", re.I)
US_LOC = re.compile(r"united states|\busa?\b|\bu\.s\.|san francisco|\bsf\b|bay area|new york|\bnyc\b|seattle|palo alto|mountain view|sunnyvale|san jose|santa clara|menlo park|redwood city|san mateo|los angeles|san diego|boston|cambridge, ma|washington|austin|dallas|houston|chicago|denver|boulder|atlanta|miami|pittsburgh|portland|philadelphia|raleigh|durham|\b(ca|ny|wa|tx|ma|il|co|ga|va|nc|pa|or|fl|dc)\b", re.I)
NON_US_LOC = re.compile(r"london|\buk\b|united kingdom|england|paris|france|berlin|munich|germany|amsterdam|netherlands|dublin|ireland|zurich|zürich|switzerland|stockholm|madrid|barcelona|spain|lisbon|warsaw|toronto|vancouver|montr[eé]al|canada|ontario|singapore|tokyo|japan|seoul|sydney|melbourne|australia|dubai|abu dhabi|uae|tel aviv|belgrade|europe|emea|apac", re.I)
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
STAGES = ["pre-seed", "seed", "series a", "series b", "series c", "series d", "series e", "series f", "series g", "series h", "late stage", "public", "acquired"]

# Statements that close the door for someone with Indian work authorisation only. Not applied to India-based roles.
AUTH_BLOCKERS = [
    (r"(must|need to|required to|should) (be |have |possess )?(legally |currently |already )?(authori[sz]ed|eligible|permitted|the right|entitled|permission) to work in (the )?(u\.?s\.?a?\b|united states|uk\b|united kingdom|canada|eu\b|europe|european union|germany|france|netherlands|ireland|australia|singapore|japan|uae)",
     "requires existing work authorisation in a country you hold none for"),
    (r"(unable|not able|cannot|can ?not|can't|do not|does not|don't|doesn't|will not|won't|not in a position) (to )?(provide|offer|support|sponsor)\w* ?(visa|immigration|work|employment)? ?(sponsor|visa|permit)", "states it does not sponsor visas"),
    (r"without (the need for |requiring |needing )?(current or future )?(visa |employer |employment |immigration )?sponsorship", "requires work authorisation without sponsorship"),
    (r"sponsorship (is )?(not|un)available|no (visa |work )?sponsorship|not (eligible for|offering|providing) (visa )?sponsorship", "states no visa sponsorship"),
    (r"\bu\.?s\.? (citizen|person)s?\b|security clearance|\bitar\b|\bear\b[- ]controlled|green card holders? only|citizens? or permanent residents? only|permanent resident(s|cy)? (is )?required", "citizenship, residency or clearance requirement"),
    (r"must (be located|reside|be based|live|be resident) in (the )?(u\.?s|united states|canada|uk|united kingdom|europe|eu\b|emea|north america|latin america|latam|australia|germany|france)", "must live in a region you are not in"),
    (r"(only|exclusively) (open to|considering|hiring|accepting) (candidates|applicants|people|residents) (based |located |residing )?in (the )?(u\.?s|united states|canada|uk|united kingdom|europe|eu\b|emea|north america|latam)", "open only to residents of another region"),
    (r"(will |can )?only (employ|hire|consider|accept) (those|candidates|individuals|applicants|people|persons) (who are )?(legally |currently )?(authori[sz]ed|eligible|permitted) to work in (the )?(u\\.?s\\.?a?\\b|united states|uk\\b|united kingdom|canada|eu\\b|europe)", "employs only people already authorised to work in that country"),
]
REGION_LOCK = re.compile(r"(candidates?|applicants?|you|employees?|hires?|team members?) (must|should|need to|will need to|are required to) (be |currently )?(based|located|resid\w+|live|work) (in|within|from) (the )?(u\.?s\.?a?\b|united states|canada|uk\b|united kingdom|europe|eu\b|emea|north america|americas|latam|australia)"
                         r"|(remote|work remotely|work from home|work from anywhere) (\(|-|–|: )?(with)?in (the )?(u\.?s\.?a?\b|united states|canada|uk\b|united kingdom|europe|eu\b|emea|north america|americas)"
                         r"|remote \(?(u\.?s\.?a?|united states|canada|uk|europe|emea|north america|americas)[- ]?(only|based)?\)?(?= |\.|,|$)"
                         r"|(u\.?s\.?a?|united states|canada|uk|eu|europe)[- ]based (candidates?|applicants?|only|remote)"
                         r"|open to (candidates|applicants) (based |located |residing )?in (the )?(u\.?s\.?a?\b|united states|canada|uk\b|united kingdom|europe|eu\b|emea|north america)"
                         r"|(eligible|authori[sz]ed) to work in (the )?(u\.?s\.?a?\b|united states|canada|uk\b|united kingdom|eu\b|european union)", re.I)
_REG = r"(the )?(u\.?s\.?a?\b|united states|canada|uk\b|united kingdom|europe|eu\b|european union|emea|north america|latin america|latam|australia|germany|france|ireland|netherlands|spain|poland)"
RESIDENCY_EXTRA = [
    (r"(must|should|need to|required to) (currently |legally |permanently )*(be )?(currently |legally |permanently )*(a )?(legal )?resident(s)? (of|in) " + _REG, "must be a resident of a region you are not in"),
    (r"(open|available|restricted|limited) (only )?to (legal )?(residents|citizens|candidates|applicants) (of|in|based in|located in) " + _REG + r"[^.\n]{0,12}\bonly\b|(residents|citizens) of " + _REG + r" only", "open only to residents of another region"),
    (r"(applicants?|candidates?) (must|should|need to) (already )?(live|reside|be (based|located)|be resident)[^.\n]{0,15}\b(in|within) " + _REG, "must live in a region you are not in"),
    # "our hiring is reserved for potential employees who are able to work within the contiguous United States and Canada" (Gauntlet): a hiring-region statement, not a perk
    (r"hiring (is |are )?(currently |at this time )?(reserved|restricted|limited) (for|to) [^.\n]{0,60}(able|eligible|authori[sz]ed|permitted) to work (within|in) (the )?(contiguous )?" + _REG, "hiring reserved for people who can work in another region"),
    # "you must have work authorization in the US, UK, or Canada and be located in that country" (Anthropic Fellows)
    (r"(you )?must (have|hold) (full-time )?work authori[sz]ation in " + _REG + r"[^.\n]{0,40}(and|,) (be )?(located|based|reside)", "must hold work authorisation and be located in another region"),
]
AUTH_BLOCKERS += RESIDENCY_EXTRA
# Remote roles: only these close the door. Sponsorship wording does not (nobody needs a visa to work from India).
REMOTE_HARD = [
    (r"(will |can )?only (employ|hire|consider|accept) (those|candidates|individuals|applicants|people|persons) (who are )?(legally |currently )?(authori[sz]ed|eligible|permitted) to work in (the )?(u\\.?s\\.?a?\\b|united states|uk\\b|united kingdom|canada|eu\\b|europe)", "employs only people already authorised to work in that country"),
    (r"must (be located|reside|be based|live|be resident|be physically (located|present)) in (the )?(u\.?s|united states|canada|uk|united kingdom|europe|eu\b|emea|north america|latin america|latam|australia|germany|france)", "must live in a region you are not in"),
    (r"(candidates?|applicants?|you|employees?) (must|should|need to|will need to|are required to) (be |currently )?(based|located|resid\w+|live) (in|within) (the )?(u\.?s\.?a?\b|united states|canada|uk\b|united kingdom|europe|eu\b|emea|north america|americas|latam|australia)", "must live in a region you are not in"),
    (r"(only|exclusively) (open to|considering|hiring|accepting) (candidates|applicants|people|residents) (based |located |residing )?in (the )?(u\.?s|united states|canada|uk|united kingdom|europe|eu\b|emea|north america|latam)", "open only to residents of another region"),
    (r"\bu\.?s\.? (citizen|person)s?\b|security clearance|\bitar\b|green card holders? only|citizens? or permanent residents? only|permanent resident(s|cy)? (is )?required", "citizenship, residency or clearance requirement"),
    (r"(no|not (accepting|considering|open to)|unable to (hire|engage)|do not (hire|engage|work with)) (independent )?(contractors|c2c|corp[- ]to[- ]corp|third[- ]part(y|ies)|agencies)|w-?2 only|\bno c2c\b", "does not take contractors"),
    (r"(not|cannot|can ?not|unable to) (hire|employ|consider) (candidates|applicants|anyone|people) (located |based |residing )?(outside|out of) (of )?(the )?(u\.?s|united states|canada|uk|europe|eu\b|emea)", "does not hire outside its home region"),
]
REMOTE_HARD += RESIDENCY_EXTRA
CONTRACTOR_OK = re.compile(r"\b(contractor|contract (role|position|basis|engagement)|independent contractor|freelanc\w+|b2b (contract|basis|invoice)|consultant basis|1099|corp[- ]to[- ]corp|c2c)\b|employer of record|\beor\b|\bdeel\b|remote\.com|oyster ?hr|\brippling global\b|international (contractors?|hires?|candidates?)|(hire|hiring|work) (from )?(anywhere|globally|worldwide|internationally)|global(ly)? (remote|distributed)|any (country|location|time ?zone)|contract[- ]to[- ]hire", re.I)
SPONSOR_OK = re.compile(r"(visa|immigration|work permit|relocation) (sponsorship|support|assistance|package)s? ?(is |are |will be )?(available|provided|offered|possible|included)|we (do |will |can |are (happy|able) to )?sponsor|sponsors? (work )?(visas?|permits?)|(offer|provide)s? (visa|immigration) (sponsorship|support)|visa sponsorship: ?yes|relocation (assistance|support|package|bonus)", re.I)
INDIA_OK = re.compile(r"\bindia\b|bengaluru|bangalore|\bapac\b|anywhere in the world|work from anywhere|any ?where on earth|globally distributed|fully distributed|hire (globally|anywhere|worldwide|internationally)|across the globe|any (country|time ?zone)|employer of record|\beor\b|via deel|remote\.com|oyster ?hr|international contractor|contractors? (anywhere|worldwide|globally)", re.I)
SENIOR_JD = [
    (r"(?:^|\n)\W*(?:level|seniority|experience level|career level)\s*[:\-]\s*(senior|staff|principal|lead|director|expert)\b", "posting is levelled %s"),
    (r"this is (a|an) (senior|staff|principal|lead)[- ]level", "posting says it is %s-level"),
    (r"(not (suitable|open|a fit)|no(t accepting)?) (for |to )?(new|recent|fresh) ?grad", "posting excludes new graduates"),
]
DEGREE_BLOCK = [
    (r"(currently )?(enrolled in|pursuing|working towards?) an? (ph\.?d|doctoral|doctorate)|ph\.?d\.? (student|candidate)s? (only|required)|must (have|hold) (a |an )?(ph\.?d|doctorate)|ph\.?d\.? (is )?(required|mandatory)|\bph\.?d\.? in [^.\n]{0,60}(required|is a must)", "PhD or PhD students only"),
    (r"(currently )?(enrolled in|pursuing) an? (master'?s|m\.?s\.?c?|m\.?tech|mba|graduate) (degree|program(me)?)(?! or)(?![^.\n]{0,25}(bachelor|b\.?tech|b\.?e\b|undergrad))", "master's students only"),
    (r"(current |active )?(enrol(l)?ment|registration) (in|on) an? (master'?s|m\.?s\.?c?|m\.?tech|mba|graduate) (degree|program(me)?)(?![^.\n]{0,25}(bachelor|b\.?tech|b\.?e\b|undergrad))", "master's students only"),
    (r"(master'?s|m\.?tech|m\.?s\.?) (degree )?(is )?(required|mandatory|is a must)(?![^.\n]{0,30}(or|bachelor|equivalent))", "master's degree required"),
]
IMMEDIATE = re.compile(r"immediate (joiner|joining|start)|join(ing)? immediately|start immediately|available to (start|join) (immediately|asap|right away)|notice period[^.\n]{0,30}(\b(0|15|30)\b|immediate)|(can|able to) join within \d+ (days|weeks)", re.I)
RETURNING = re.compile(r"return(ing)? to (school|university|college|your (studies|degree|program))|must have at least one (more )?(semester|quarter|term|year) (of school |of study )?(remaining|left)|penultimate[- ]year|(graduating|graduation|expected to graduate|graduate) (date )?(in|between|after|no earlier than)[^.\n]{0,40}20(2[89]|3\d)|not (in (your|their)|a) final[- ]year", re.I)

# ───────────── spoken languages and time-zone windows ─────────────
# Languages the posting can demand that the candidate does not hold at working level. Names are matched case-sensitively
# (so the verb "polish" never counts); English and Hindi are the candidate's working languages (config eligibility.languages).
LANG_NAMES = ("German|French|Japanese|Korean|Mandarin|Cantonese|Chinese|Spanish|Portuguese|Italian|Dutch|Polish|Arabic|Russian|Swedish|Danish|Norwegian|Finnish|"
              "Turkish|Vietnamese|Thai|Indonesian|Bahasa|Hebrew|Czech|Hungarian|Romanian|Greek|Ukrainian|Tagalog|Filipino|"
              "Tamil|Telugu|Marathi|Bengali|Gujarati|Malayalam|Punjabi|Kannada|Urdu|Odia")
LANG_CUE = r"(?:fluen\w*|(?<!react )(?<!cloud )(?<!cloud-)native|proficien\w*|bilingual|business[- ]level|conversational|working knowledge|command (?:of|over)|spoken|written|verbal|speak(?:er|ers|ing)?|language skills?|mother tongue|JLPT\s?N[1-3]|\bC[12]\b|\bB2\b)"
LANG_RX = re.compile(r"(?:" + LANG_CUE + r"[^.\n;]{0,50}?\b(?-i:" + LANG_NAMES + r")\b|\b(?-i:" + LANG_NAMES + r")\b[^.\n;]{0,40}?" + LANG_CUE + r")", re.I)
LANG_ONE = re.compile(r"\b(" + LANG_NAMES + r")\b")
LANG_SOFT = re.compile(r"nice to have|bonus|preferred|a plus|\bplus\b|good to have|desirable|advantage|an asset|not required|optional|\bor\b[^.\n]{0,20}\bequivalent", re.I)
LANG_LEARN = re.compile(r"\b(learn|learning|willing(ness)? to|open to)\b", re.I)          # "a commitment to learn French" asks for none yet
LANG_TITLE = re.compile(r"^[^.]{0,80}\b(manager|engineer|specialist|representative|executive|analyst|developer|associate|consultant|agent|recruiter|writer|designer|lead|director)\b[^.]{0,40}$", re.I)  # a listing title on a careers-page dump
LANG_HEAD_SOFT = re.compile(r"^\W*(nice to have|bonus|preferred|good to have|what would be a plus|extra credit|desirable)", re.I)
LANG_HEAD_HARD = re.compile(r"^\W*(requirements?|qualifications?|what you('ll| will)? (need|bring)|must have|you have|who you are|minimum|basic qualifications)", re.I)

# Hours east of UTC for the places a posting names when it fences the working day.
TZ_ZONES = [
    (r"us east(?:ern)?(?: coast)?|east coast|eastern (?:time|standard)|\b(?:est|edt)\b", (-5, -5)),
    (r"us west(?:ern)?(?: coast)?|west coast|pacific (?:time|standard)|\b(?:pst|pdt)\b", (-8, -8)),
    (r"us central|central (?:time|standard)\b|\b(?:cst|cdt)\b|\bmst\b|mountain time", (-7, -6)),
    (r"north america|(?:us|u\.s\.|americas?) time ?zones?|(?<=hours in the )(?:us|u\.s\.|united states)\b|(?<=hours in )u\.s\.", (-8, -5)),
    (r"central europe(?:an)?|\b(?:cet|cest)\b", (1, 2)),
    (r"\b(?:gmt|bst|wet)\b|(?<=hours in the )(?:uk|united kingdom)\b", (0, 1)),
    (r"eastern europe(?:an)?|\beet\b", (2, 3)),
    (r"europe(?:an)?|\beu\b|\bemea\b", (0, 2)),
]
TZ_OPEN = re.compile(r"\b(apac|asia|india|\bist\b|singapore|australia|sydney|global|worldwide|any time ?zone|all time ?zones|flexible (on|with|about) time ?zones?|time ?zone[- ]flexible)\b|utc ?\+ ?(5|6|7|8|9)", re.I)
TZ_CUE = re.compile(r"time ?zones?|working hours|business hours|office hours|overlap|\bhours\b|work(?:ed)? from|executed from|operate|\b(?:est|edt|pst|pdt|cst|cet|cest|eet|gmt|utc)\b", re.I)
TZ_NOT = re.compile(r"\b(aws|gcp|azure|region|regions|data ?cent(er|re)s?|servers?|clusters?|customers? (in|across)|offices? in|our offices)\b", re.I)
TZ_LOCATED = re.compile(r"\b(?:physically )?(?:based|located|reside[sd]?|resident|residing|live|living)\b", re.I)
TZ_SOFT = re.compile(r"prefer\w*|ideally|nice to have|a plus|bonus|\bor\b[^.]{0,20}\boffices?\b", re.I)
TZ_UTC = re.compile(r"(?:utc|gmt) ?([+-]) ?(\d{1,2})(?::(\d\d))?", re.I)


def cfg():
    return kb.config().get("eligibility") or {}


def ym(s):
    y, m = str(s).split("-")[:2]
    return int(y), int(m)


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


# ───────────── company stage ─────────────
_stage_cache = None


def stage_table():
    """Seed file in the repo (jobhunt/company_stage.yaml) overlaid with what the routines learned (state branch)."""
    global _stage_cache
    if _stage_cache is None:
        t = {}
        p = os.path.join(kb.HERE, "company_stage.yaml")
        if os.path.exists(p):
            for name, v in (yaml.safe_load(open(p, encoding="utf-8")) or {}).get("companies", {}).items():
                t[_norm(name)] = dict(v, name=name)
                for a in v.get("aliases") or []:
                    t[_norm(a)] = dict(v, name=name)
        p = os.path.join(os.environ.get("JOBHUNT_STATE") or os.path.join(kb.ROOT, ".jobhunt-state"), "companies.json")
        if os.path.exists(p):
            for name, v in json.load(open(p, encoding="utf-8")).items():
                t[_norm(name)] = dict(v, name=name)
        _stage_cache = t
    return _stage_cache


def learn_stage(company, stage=None, kind=None, source=None, raised_musd=None, india=None, pay_lpa=None):
    """Record a company's funding stage on the state branch so it is looked up once, ever."""
    state = os.environ.get("JOBHUNT_STATE") or os.path.join(kb.ROOT, ".jobhunt-state")
    p = os.path.join(state, "companies.json")
    try:
        d = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    except ValueError:
        d = {}
    new = {k: v for k, v in {"stage": stage, "kind": kind, "source": source, "raised_musd": raised_musd, "india": india, "pay_lpa": pay_lpa,
                             "checked": dt.date.today().isoformat()}.items() if v}
    if pay_lpa and not (stage or kind or raised_musd):      # an owner-reported pay figure adds to what is on file, it does not replace it
        new = dict(d.get(company) or {}, **new)
    d[company] = new
    os.makedirs(state, exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, sort_keys=True, ensure_ascii=False)
    os.replace(p + ".tmp", p)
    global _stage_cache
    _stage_cache = None
    return d[company]


def stage_rank(stage):
    s = (stage or "").lower().strip()
    if s.startswith("series a or later"):
        return STAGES.index("series a")
    if s.startswith("raised $"):
        return None                              # an amount, not a series: judged against the funding threshold
    m = re.match(r"series ([a-z])\b", s)
    if m:
        return min(2 + ord(m.group(1)) - ord("a"), STAGES.index("late stage"))
    for i, name in enumerate(STAGES):
        if s.startswith(name):
            return i
    if re.search(r"ipo|listed|nasdaq|nyse|\bnse\b|\bbse\b", s):
        return STAGES.index("public")
    if re.search(r"growth|pre-ipo|unicorn", s):
        return STAGES.index("late stage")
    return None


def raised_musd(low):
    """Largest funding amount a text states, in USD millions (rupee crore converted). → (amount, quote) or None."""
    fx = float(cfg().get("usd_inr", 88))
    top = None
    usd = r"\$\s?(\d+(?:\.\d+)?)\s?(k\b|m\b|mm\b|mn\b|million|b\b|bn|billion)"
    inr = r"(?:₹|rs\.?|inr)\s?(\d+(?:\.\d+)?)\s?(cr\b|crores?)"
    ctx = r"(raised|raises|raise of|secured|secures|closed|closes|bagged|backed by|funding|round|investment|led by|from investors)"
    for m in re.finditer(ctx + r"[^.]{0,70}?" + usd + "|" + usd + r"[^.]{0,50}?" + ctx, low):
        num, unit = (m.group(2), m.group(3)) if m.group(2) else (m.group(4), m.group(5))
        mult = 0.001 if unit[0] == "k" else (1000 if unit[0] == "b" else 1)
        v = float(num) * mult
        if top is None or v > top[0]:
            top = (round(v, 2), re.sub(r"\s+", " ", m.group(0))[:90])
    for m in re.finditer(ctx + r"[^.]{0,70}?" + inr + "|" + inr + r"[^.]{0,50}?" + ctx, low):
        num = m.group(2) or m.group(4)
        v = float(num) * 10 / fx                      # 1 crore = 10 million rupees
        if top is None or v > top[0]:
            top = (round(v, 2), re.sub(r"\s+", " ", m.group(0))[:90])
    return top


def stage_from_text(text):
    """Funding stage the posting states about its own company ("our Series B", "raised $60M", "NASDAQ: XYZ"). → (stage, quote) or None.
    Free signal: most startup postings carry a funding line in the company blurb."""
    low = re.sub(r"\s+", " ", text.lower())
    m = re.search(r"(nasdaq|nyse|\bnse|\bbse|lse|tsx)\s*:\s*[a-z.]{1,8}\b|publicly[- ]traded|(we are|we're|is|as) an? (global )?(public|fortune (50|100|500)) company|went public|since our ipo|listed on (the )?(nasdaq|nyse|nse|bse)", low)
    if m:
        return "Public", m.group(0)
    m = re.search(r"(founded|established|started|incorporated|in business since|since) (in )?(18\d\d|19\d\d|200\d|201[0-2])\b", low)
    if m:
        return "Established", m.group(0)
    m = re.search(r"(\d{1,3}(?:,\d{3})+|\d{4,6})\+? (employees|team members|people worldwide|professionals|associates|colleagues|staff)", low)
    if m and int(m.group(1).replace(",", "")) >= 1000:
        return "Established", m.group(0)
    best = None
    for m in re.finditer(r"(?<![a-z])series[- ]([a-k])\b", low):
        ctx = low[max(0, m.start() - 90): m.end() + 60]
        if re.search(r"(customers?|clients?|portfolio|companies|startups) (from|at|between|ranging)|from seed to|seed to series|pre-seed to|through series|to series [a-k] (startups|companies)|serve|helping (startups|companies)|post[- ]series|series [a-k]\+? (startups|companies|founders)", ctx):
            continue                                   # describing its customers' stage, not its own
        r = stage_rank("series " + m.group(1))
        if best is None or r > best[0]:
            best = (r, "Series " + m.group(1).upper(), ctx[60:150].strip())
    if best:
        return best[1], best[2]
    m = re.search(r"valu(ed|ation)( of| at)? (over |more than |~|about )?\$\s?(\d+(?:\.\d+)?)\s?(b\b|bn|billion)|\bunicorn\b|decacorn", low)
    if m:
        return "Late stage", m.group(0)
    amt = raised_musd(low)
    if amt:
        return "Raised $%gM" % amt[0], amt[1]
    if re.search(r"\b(pre-seed|seed)[- ](stage|funded|round|funding)|raised (a |our )?(pre-)?seed", low):
        m = re.search(r"\b(pre-seed|seed)[- ](stage|funded|round|funding)|raised (a |our )?(pre-)?seed", low)
        return ("Pre-seed" if "pre-seed" in m.group(0) else "Seed"), m.group(0)
    return None


def company_gate(job, text):
    """Startups must have a publicly stated Series A (or later), or the posting must state base pay at or above the floor."""
    E = cfg().get("startup_gate") or {}
    need = stage_rank(E.get("min_stage", "Series A"))
    floor = float(E.get("or_min_base_lpa", 12))
    rec = stage_table().get(_norm(job.get("company")))
    if rec is None:      # "Together AI" vs "Together", "Cerebras Systems" vs "Cerebras"
        c = _norm(job.get("company"))
        rec = next((v for k, v in stage_table().items() if len(k) > 4 and (c.startswith(k) or k.startswith(c)) and len(c) > 4), None)
    stage = job.get("stage") or (rec or {}).get("stage")
    kind = job.get("company_kind") or (rec or {}).get("kind")
    if not stage and not kind and text:
        found = stage_from_text(text)
        if found:
            stage = found[0]
            if job.get("company") and os.path.isdir(os.environ.get("JOBHUNT_STATE") or os.path.join(kb.ROOT, ".jobhunt-state")):
                learn_stage(job["company"], stage, "established" if stage in ("Public", "Established") else "startup", "posting text: \"%s\"" % found[1][:120])
            if stage in ("Public", "Established"):
                kind = "established"
    if kind in ("established", "public", "bigco", "research_lab", "university", "government", "gcc"):
        return "ok", "established employer (%s): the startup funding rule does not apply" % kind, None
    if (job.get("ats") or "") in ("workday", "successfactors", "taleo", "icims", "eightfold", "oracle", "phenom") and not stage:
        return "ok", "enterprise applicant system (%s): treated as an established employer" % job["ats"], None
    r = stage_rank(stage)
    if r is not None and r >= need:
        return "ok", "startup at %s (publicly stated)" % stage, None
    # A verified round of decent size implies the pay floor even when the posting states no pay and no series letter.
    thr = E.get("min_raise_musd") or {}
    india_co = (job.get("location_scope") == "india") or bool(INDIA.search(job.get("location") or "")) or bool((rec or {}).get("india"))
    need_m = float(thr.get("india", 3) if india_co else thr.get("other", 5))
    raised = job.get("raised_musd") or (rec or {}).get("raised_musd")
    if not raised:
        m = re.search(r"raised \$(\d+(?:\.\d+)?)m", (stage or "").lower())
        raised = float(m.group(1)) if m else None
    if not raised and text:
        got = raised_musd(re.sub(r"\s+", " ", text.lower()))
        raised = got[0] if got else None
    if raised and float(raised) >= need_m:
        return "ok", "funding of about $%gM on record (threshold $%gM for %s companies): pay at or above the floor is inferred" % (float(raised), need_m, "Indian" if india_co else "other"), None
    owner_pay = job.get("pay_lpa") or (rec or {}).get("pay_lpa")      # pay the owner has been told about, recorded with `tracker.py stage --pay_lpa`
    if owner_pay and float(owner_pay) >= floor:
        return "ok", "owner-reported pay of about %g LPA (%s), at or above the %g LPA floor: a seed-stage company passes on pay" % (
            float(owner_pay), (rec or {}).get("source") or "owner", floor), None
    pay = comp_lpa(text or "", intern=job.get("role_type") == "internship") if text else None
    if pay and pay["lpa"] >= floor:
        return "ok", "posting states pay of about %.1f LPA (%s), at or above the %g LPA floor" % (pay["lpa"], pay["raw"], floor), None
    if r is not None or raised:
        why = "startup at %s%s, below Series A and below the $%gM funding threshold" % (stage or "an early stage", (" ($%gM raised)" % float(raised)) if raised else "", need_m)
        return "no", why + (", and stated pay (%.1f LPA) is under %g LPA" % (pay["lpa"], floor) if pay else ", and the posting states no pay of %g LPA or more" % floor), None
    return "unknown", "no funding stage or round on file" + ("" if text is None else " and the posting states neither funding nor pay of %g LPA or more" % floor), "stage"


# ───────────── pay ─────────────
def _num(s):
    return float(s.replace(",", "").replace(" ", ""))


def comp_lpa(text, intern=False):
    """Highest base pay the posting states, converted to lakh rupees a year. None when no pay is stated.
    Ranges count by their top end. Monthly figures are annualised."""
    E = cfg()
    fx = {"usd": float(E.get("usd_inr", 88)), "eur": float(E.get("eur_inr", 96)), "gbp": float(E.get("gbp_inr", 113))}
    low = text.lower().replace("₹", " inr ").replace("rs.", " inr ").replace("₹", " inr ")
    best = None

    def offer(lpa, raw):
        nonlocal best
        if 0.3 <= lpa <= 2000 and (best is None or lpa > best["lpa"]):
            best = {"lpa": round(lpa, 1), "raw": re.sub(r"\s+", " ", raw.strip())[:60]}

    unit = r"(lpa|lakhs?|lacs?|l\b|crores?|cr\b)"
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*" + unit, low):
        offer(float(m.group(2)) * (100 if m.group(3).startswith("cr") else 1), m.group(0))
    for m in re.finditer(r"(?<![\d.])(\d+(?:\.\d+)?)\s*\+?\s*" + unit, low):
        if re.search(r"(ctc|salary|compensation|package|stipend|pay|base|fixed|inr|per annum|annual|offer)", low[max(0, m.start() - 70): m.end() + 40]) or m.group(2) == "lpa":
            offer(float(m.group(1)) * (100 if m.group(2).startswith("cr") else 1), m.group(0))
    for m in re.finditer(r"inr\s*([\d,]{4,}(?:\.\d+)?)(?:\s*(?:-|–|to)\s*(?:inr)?\s*([\d,]{4,}))?\s*(k\b)?([^.\n]{0,25})", low):
        v = _num(m.group(2) or m.group(1))
        tail = m.group(4) or ""
        monthly = bool(re.search(r"month|/ ?mo\b|p\.?m\b|stipend", tail)) or (intern and v < 300000)
        offer(v * (12 if monthly else 1) / 1e5, m.group(0))
    for m in re.finditer(r"inr\s*(\d+(?:\.\d+)?)\s*k\b([^.\n]{0,25})", low):
        offer(float(m.group(1)) * 1000 * 12 / 1e5, m.group(0))     # "INR 80k" is a monthly figure in Indian postings
    cur = {"$": "usd", "usd": "usd", "us$": "usd", "€": "eur", "eur": "eur", "£": "gbp", "gbp": "gbp"}
    for m in re.finditer(r"(us\$|\$|usd|€|eur|£|gbp)\s*(\d[\d,]*(?:\.\d+)?)\s*(k\b)?(?:\s*(?:-|–|to)\s*(?:us\$|\$|usd|€|eur|£|gbp)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k\b)?)?([^.\n]{0,30})", low):
        v = _num(m.group(4) or m.group(2)) * (1000 if (m.group(5) or m.group(3)) else 1)
        tail = m.group(6) or ""
        ctx = low[max(0, m.start() - 80): m.end() + 60]
        if re.search(r"raised|funding|valuation|revenue|arr\b|customers|series [a-h]|million|billion|\bm\b|\bbn?\b|equity|bonus|budget|credits", ctx[60:] if len(ctx) > 60 else ctx) and not re.search(r"salary|base|compensation|per (year|hour|month)|annual|/ ?(yr|hr|hour|month)", ctx):
            continue
        if re.search(r"hour|/ ?hr|hourly", tail):
            v *= 2080
        elif re.search(r"month|/ ?mo\b", tail):
            v *= 12
        elif v < 1000:
            continue
        offer(v * fx[cur[m.group(1)]] / 1e5, m.group(0))
    return best


# ───────────── experience ─────────────
YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:or\s+(?:more|greater)\s+)?(?:(?:-|–|—|to)\s*(\d{1,2})\s*\+?\s*)?(?:years?|yrs?)\b\.?(.{0,70})", re.I | re.S)
EXP_AFTER = re.compile(r"^\W*(of\b|in\b|with\b|as\b|building|working|developing|designing|writing|shipping|leading|managing|creating|maintaining|operating|running|owning|delivering|deploying|programming|hands|professional|industry|relevant|related|experience|exp\b|post|full|software|engineering|practical|proven|work\b|['’]? ?experience)", re.I)
EXP_LINE = re.compile(r"experience|\bexp\b|background|track record|expertise", re.I)
NOT_EXP = re.compile(r"(over the|in the|for the|the) (last|past|next)\W*$|(founded|ago|old|since)\W*$|\bevery\W*$|(within|after|first)\W*$|contract\W*$|warranty\W*$|multi-?$", re.I)
OPTIONAL = re.compile(r"nice to have|bonus|preferred|a plus|\bplus\b|good to have|desirable|not required|optional", re.I)
FIELD = re.compile(r"^\W*(required experience|work experience|experience required|experience|years of experience|min(imum)? experience)\W*$", re.I)


_NUMW = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUMW_RE = re.compile(r"\b(%s)\b(?=(?:\s*\+|\s+or\s+(?:more|greater)|\s+plus)?(?:\s*(?:-|\u2013|\u2014|to)\s*(?:%s|\d{1,2}))?(?:\s*\+|\s+or\s+(?:more|greater))?\s*(?:years?|yrs?)\b)"
                      % ("|".join(_NUMW), "|".join(_NUMW)), re.I)


def _digits(line):
    """'Five or more years' -> '5 or more years', so spelled-out minimums are read like numerals (Cerebras)."""
    return _NUMW_RE.sub(lambda m: str(_NUMW[m.group(1).lower()]), line)


def years_required(text):
    """The experience the posting requires, in years: the largest stated minimum outside 'nice to have' lines."""
    found = []
    section_optional = False
    lines = text.split("\n")
    for i, line in enumerate(lines):
        st = line.strip()
        # a heading, not a list item that happens to start with "Bonus if ..." (that one line is optional, the section is not)
        heading_like = len(st.split()) <= 6 and (not re.match(r"^[-•*·▪●]", st) or st.endswith(":"))
        if len(st) < 90 and heading_like and re.search(r"^\W*(nice to have|bonus|preferred|good to have|what would be a plus|extra credit)", st, re.I):
            section_optional = True
        elif len(st) < 90 and re.search(r"^\W*(requirements?|qualifications?|what you('ll| will)? (need|bring)|must have|you have|who you are|minimum|basic qualifications)", st, re.I):
            section_optional = False
        if FIELD.search(st):                       # form-style field: the value sits on the next line ("3-6Y", "2 - 4 years", "0")
            nxt = next((x.strip() for x in lines[i + 1: i + 3] if x.strip()), "")
            m = re.match(r"^(\d{1,2})\s*(?:\+|(?:-|–|to)\s*(\d{1,2}))?\s*(y|yrs?|years?)?\b\W*$", nxt, re.I)
            if m:
                found.append((max(int(m.group(1)), int(m.group(2) or 0)), False, "%s: %s" % (st, nxt)))
            continue
        line = _digits(line)
        for m in YEARS.finditer(line):
            before = line[: m.start()]
            # "3+ years (SDE 2) or 5+ years (SDE 3) building services": drop the level tags so the verb after them is seen
            after = re.sub(r"^\s*\([^)]{0,30}\)\s*(?:or\s+\d{1,2}\s*\+?\s*(?:years?|yrs?)\s*(?:\([^)]{0,30}\))?\s*)?", "", m.group(3) or "")
            if NOT_EXP.search(before[-30:]) or not (EXP_AFTER.search(after) or EXP_LINE.search(line)):
                continue
            opt = section_optional or bool(OPTIONAL.search(before))
            top = max(int(m.group(1)), int(m.group(2) or 0))      # "2-5 years" asks for up to 5: judge the range by its top number
            found.append((top, opt, st[:90]))
    req = [f for f in found if not f[1]]
    if not req:
        return None, None
    top = max(req)
    return top[0], top[2]


# ───────────── timing ─────────────
def start_signal(text):
    """(year, month) the posting says the role starts, or 'immediate', or None."""
    low = text.lower()
    mrx = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    m = re.search(r"(?:start(?:s|ing)?(?: date)?|commenc\w+|beginning|begins?|joining(?: date)?|duration|internship (?:period|dates?)|cohort|from)\W{1,4}(?:is |in |on |of |from |date |early |mid |late |around |by |\d{1,2}(?:st|nd|rd|th)? )*" + mrx + r"\.?,?\s*(?:\d{1,2}(?:st|nd|rd|th)?,?\s*)?(20\d\d)?", low)
    if m:
        mon = MONTHS[m.group(1)[:3]]
        today = dt.date.today()
        year = int(m.group(2)) if m.group(2) else (today.year if mon >= today.month else today.year + 1)
        return (year, mon)
    m = re.search(r"(summer|spring|fall|autumn|winter)\s*(?:internship|intern|term|cohort|co-?op)?\s*(?:of |in )?(20\d\d)|(20\d\d)\s*(summer|spring|fall|autumn|winter)", low)
    if m:
        season, year = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        return (int(year), {"spring": 1, "summer": 5, "fall": 9, "autumn": 9, "winter": 12}[season])
    if IMMEDIATE.search(low):
        return "immediate"
    return None


def cohort_years(text):
    """Graduation years the posting targets ('2026 batch', 'class of 2028'); empty when it names none."""
    years = set()
    for m in re.finditer(r"(batch|class|graduat\w+|pass(?:ing|ed)?[- ]?out|cohort|graduates?)(?: of| in| year| between| from)?\W{0,6}((?:20\d\d\W{0,5}(?:and|or|to|/|&|-)?\W{0,3})+)", text, re.I):
        years.update(int(y) for y in re.findall(r"20\d\d", m.group(2)))
    for m in re.finditer(r"((?:20\d\d\W{0,3}(?:and|or|/|&|-)?\W{0,3})+)\W{0,3}(batch|pass(?:ing)?[- ]?outs?|graduates?|grads?)\b", text, re.I):
        years.update(int(y) for y in re.findall(r"20\d\d", m.group(1)))
    return {y for y in years if 2020 <= y <= 2032}

def language_blockers(text):
    """Spoken languages the posting requires that the candidate does not hold at working level. → sorted list of names.
    A language named as a nice-to-have, in a bonus section or beside 'or equivalent' does not count."""
    held = {x.lower() for x in (cfg().get("languages") or ["English", "Hindi"])}
    found, soft_section = set(), False
    for line in text.split("\n"):
        st = line.strip()
        if len(st) < 90 and len(st.split()) <= 6:
            if LANG_HEAD_SOFT.search(st):
                soft_section = True
            elif LANG_HEAD_HARD.search(st):
                soft_section = False
        if soft_section or LANG_SOFT.search(line) or LANG_LEARN.search(line) or (len(st.split()) <= 9 and LANG_TITLE.search(st)):
            continue
        for m in LANG_RX.finditer(line):
            for n in LANG_ONE.findall(m.group(0)):
                if n.lower() not in held:
                    found.add(n)
    return sorted(found)


def tz_window(text):
    """The time-zone window a posting names: (low, high, located, quote) in hours east of UTC, or None. `located` is True when
    it is a residence rule ("must be based in North America", "physically based in GMT and EST timezones"); working hours alone
    never reject (owner 2026-12-22: all hours are fine). Windows that name the candidate's own part of the world (APAC, India, 'any time zone') are not fences."""
    best = None
    for sent in re.split(r"(?<=[.!?])\s+|\n+", text):
        low = sent.lower()
        if not TZ_CUE.search(low) or TZ_NOT.search(low) or TZ_OPEN.search(low):
            continue
        spans = []
        for m in TZ_UTC.finditer(low):
            off = (1 if m.group(1) == "+" else -1) * (int(m.group(2)) + (int(m.group(3) or 0) / 60))
            spans.append((off, off))
        for rx, span in TZ_ZONES:
            if re.search(rx, low):
                spans.append(span)
                low = re.sub(rx, " ", low)             # "us east coast" must not also count as "us"
        if not spans:
            continue
        lo, hi = min(a for a, _ in spans), max(b for _, b in spans)
        hard = bool(TZ_LOCATED.search(sent)) and not TZ_SOFT.search(sent)      # residence, not just hours
        if best is None or (hard, hi - lo) > (best[2], best[1] - best[0]):
            best = (lo, hi, hard, re.sub(r"\s+", " ", sent.strip())[:110])
    return best


def tz_gap(window):
    """Hours between the candidate's local time and the nearest edge of the window (0 when India falls inside it)."""
    me = float(cfg().get("utc_offset", 5.5))
    lo, hi = window[0], window[1]
    return max(0.0, lo - me, me - hi)


# ───────────── the check ─────────────
def check(job, text=None):
    E = cfg()
    grad = ym(E.get("graduation", "2027-07"))
    ft_from = ym(E.get("onsite_fulltime_from", "2027-05"))
    reasons, needs, verdicts, facts = [], [], [], {}
    low = (text or "").lower()

    def add(v, why, need=None):
        verdicts.append(v)
        reasons.append("%s: %s" % (v, why))
        if need and need not in needs:
            needs.append(need)

    loc = job.get("location") or ""
    scope = (job.get("location_scope") or "").lower()
    mode = (job.get("work_mode") or job.get("work_arrangement") or "").lower()
    intern = job.get("role_type") == "internship" or bool(re.search(r"\bintern(s|ship|ships)?\b|working student|co-?op\b|trainee", (job.get("title") or "").lower()))
    india = scope == "india" or bool(INDIA.search(loc))
    says_remote = bool(re.search(r"\bremote\b|anywhere|worldwide|distributed|work from home|\bwfh\b|home[- ]based", loc, re.I)) or scope == "remote" or (mode == "remote" and not loc.strip())
    if text and not says_remote and re.search(r"(fully|100%|completely) remote|remote[- ]first|this (is a|role is) remote|work(ing)? remotely|location\W{1,6}remote|mode\W{1,6}remote", low) \
            and not re.search(r"(not|isn't|is not) (a )?remote|on-?site|in[- ]office|in[- ]person|hybrid|\d days? (a|per) week", low):
        says_remote = True
    if text and says_remote and re.search(r"(mode|location|work arrangement|workplace)\W{1,12}(on-?site|in[- ]office|in[- ]person)|(not|isn't|is not) (a )?remote (role|position)|(5|five) days? (a|per) week (in|from) (the |our )?office", low):
        says_remote = False
    remote = says_remote
    facts.update(india=india, remote=remote, internship=intern)

    # 1. Work authorisation: Indian citizen, no other right to work. Remote roles do not need any: a company abroad can
    #    engage an India-based contractor (through the candidate's own private limited, or its employer of record) with no visa.
    if india:
        add("ok", "India-based: no work authorisation issue")
    else:
        rest = re.sub(r"remote|friendly|office|hybrid|travel.required|[^a-z ]", " ", loc.lower()).strip()
        open_loc = (not rest) or bool(OPEN_REMOTE.search(rest))
        if remote:
            hard = next((why for rx, why in REMOTE_HARD if text and re.search(rx, low)), None)
            auth = next((why for rx, why in AUTH_BLOCKERS[:1] if text and re.search(rx, low)), None)
            lock = REGION_LOCK.search(low) if text else None
            friendly = bool(text and (INDIA_OK.search(low) or CONTRACTOR_OK.search(low))) or bool(CONTRACTOR_OK.search(job.get("title") or ""))
            facts["contractor_route"] = False
            if hard:
                add("no", hard)
            elif friendly:
                add("ok", "remote and open to contractors or hires outside its home region")
            elif auth:                           # asks for local work authorisation: forms will auto-reject, so only worth it with outreach first
                facts["contractor_route"] = True
                if job.get("tier") == "deep":
                    add("stretch", "remote, but %s: outreach first, proposing a contractor engagement through your Indian company (no visa involved)" % auth)
                else:
                    add("no", "remote, but %s (worth it only with outreach first; not a mass application)" % auth)
            elif open_loc and not lock:
                add("ok", "remote with no country restriction in the listing")
            elif text is None and not open_loc:
                add("unknown", "remote listed for '%s': needs the description" % rest[:40], "jd")
            else:
                facts["contractor_route"] = True
                where = rest[:40] if not open_loc else re.sub(r"\s+", " ", lock.group(0))[:60]
                add("stretch", "remote listed for '%s' with no residency or authorisation requirement: apply as a contractor through your Indian company" % where)
        else:
            listing_visa = job.get("visa_supported") is True
            barred = [c.lower() for c in (E.get("abroad_onsite") or {}).get("exclude", ["us"])]
            us_only = bool(US_LOC.search(loc)) and not NON_US_LOC.search(loc)
            hit = next((why for rx, why in AUTH_BLOCKERS if text and re.search(rx, low)), None)
            if hit:
                add("no", hit)
            elif us_only and "us" in barred:
                add("no", "in-office in the United States: a work visa for a new graduate without a US degree depends on the H-1B lottery (config eligibility.abroad_onsite.exclude)")
            elif listing_visa or (text and SPONSOR_OK.search(low)):
                add("stretch", "on-site abroad; the posting offers visa sponsorship or relocation")
            elif text is None:
                add("unknown", "on-site abroad: needs the description to see whether it sponsors visas", "jd")
            else:
                add("no", "on-site abroad with no stated visa sponsorship")


    # 1b. A remote role that must be filled from inside a time-zone band that leaves India out ("physically based in GMT and EST
    #     timezones", "must be based in North America"). Working hours alone never reject: the candidate works any hours.
    if remote and not india and text:
        win = tz_window(text)
        if win:
            gap = tz_gap(win)
            facts["tz_window"] = {"from_utc": win[0], "to_utc": win[1], "gap_hours": round(gap, 1), "located": win[2], "quote": win[3]}
            if win[2] and gap > 0:
                add("no", "remote, but the person must be based in a time-zone band that excludes India (UTC%+g to UTC%+g: '%s')" % (win[0], win[1], win[3]))

    # 2. Timing. Remote from Dec 2026. In-office full-time from May 2027 (a graduate by then). Internships: remote only,
    #    and only ones that run before May 2027; from May the candidate takes permanent, new-grad, contract or founding roles.
    start = start_signal(text) if text else None
    facts["start"] = start
    intern_until = ym(E.get("internships_until", "2027-04"))
    label = "%d-%02d" % ft_from
    if intern:
        if not remote:
            add("no", "in-office internship: internships are remote only (in-office from %s is for permanent roles)" % label)
        elif isinstance(start, tuple) and start > intern_until:
            add("no", "internship starting %d-%02d: from %s you take permanent roles, not internships" % (start + (label,)))
        elif text and re.search(r"summer (20)?27|summer internship", low) and not (isinstance(start, tuple) and start <= intern_until):
            add("no", "summer 2027 internship: you graduate in July 2027 and take permanent roles from %s" % label)
        else:
            add("ok", "remote internship before %s" % label)
    elif not remote:
        if isinstance(start, tuple):
            if start >= ft_from:
                add("ok", "in-office start %d-%02d is on or after your in-office date (%s)" % (start + (label,)))
            else:
                add("watch", "in-office from %d-%02d; you are in-office from %s (remote until then)" % (start + (label,)))
        elif start == "immediate":
            add("watch", "in-office and wants an immediate start; you are in-office from %s" % label)
        else:
            new_grad = job.get("role_type") == "new_grad" or bool(re.search(r"new grad|university grad|campus|graduate (engineer|trainee|program)|early career|fresher|pre-?doc|fellow|resident", (job.get("title") or "").lower()))
            if new_grad:
                add("ok", "graduate-intake role: a mid-2027 start is the normal case")
            else:
                add("stretch", "in-office role with no start date stated; you can be in the office from %s and remote before that" % label)
    else:
        add("ok", "remote: available from %s" % E.get("remote_from", "2026-12"))

    # 3. Cohort and student status.
    if text:
        yrs = cohort_years(text)
        facts["cohort_years"] = sorted(yrs)
        if yrs and grad[0] not in yrs:
            add("no", "targets the %s graduating cohort; you graduate in %d" % ("/".join(map(str, sorted(yrs))), grad[0]))
        elif yrs:
            add("ok", "names the %d graduating cohort" % grad[0])
        langs = language_blockers(text)
        facts["languages_required"] = langs
        if langs:
            add("no", "requires spoken %s; you work in English and Hindi" % ", ".join(langs))
        for rx, why in DEGREE_BLOCK:
            if re.search(rx, low):
                add("no", why)
                break

    # 4. Experience.
    S = kb.config()["targeting"]["seniority"]
    limit = min(S["max_yoe_required"], S["stretch_yoe_for_deep_targets"])   # one limit for every tier: asking for more than 2 years (top of a range) is a no
    yoe, line = years_required(text) if text else (None, None)
    listing_yoe = job.get("yoe_min")
    # The posting's own words decide. The listing's yoe_min (Employed's estimate, often a default of 2) is used only when there is
    # no readable posting text (none, or a careers-page shell), never to overrule a posting that states no years.
    if yoe is None and str(listing_yoe or "").isdigit() and len(text or "") < 800:
        yoe, line = int(listing_yoe), "listing estimate"
    facts["years_required"] = yoe
    if yoe is not None:
        if yoe > limit:
            add("no", "asks for %d+ years (%s); the limit is %d" % (yoe, line, limit))
        elif yoe >= limit:
            add("stretch", "asks for up to %d years (%s)" % (yoe, line))
        else:
            add("ok", "asks for %d year(s) or fewer" % yoe)
    if text:
        for rx, why in SENIOR_JD:
            m = re.search(rx, low)
            if m:
                add("no", why % m.group(1) if "%s" in why else why)
                break

    # 5. Startup funding or stated pay.
    v, why, need = company_gate(job, text)
    add(v, why, need)

    order = ["no", "watch", "unknown", "stretch", "ok"]
    verdict = min(verdicts, key=order.index)
    keep = [r for r in reasons if r.startswith(verdict + ":")] + [r for r in reasons if not r.startswith(verdict + ":") and not r.startswith("ok:")]
    return {"verdict": verdict, "reasons": keep or reasons[:1], "needs": needs if verdict == "unknown" else [],
            "facts": {k: (list(v) if isinstance(v, tuple) else v) for k, v in facts.items()}, "checked_with_jd": text is not None}


def selftest():
    import tempfile
    global _stage_cache
    os.environ["JOBHUNT_STATE"] = tempfile.mkdtemp(prefix="jobhunt-selftest-")     # never write test companies into real state
    _stage_cache = None
    base = {"company": "NVIDIA", "title": "Software Engineer", "location": "Bengaluru, India", "role_type": "new_grad"}
    cases = [
        ("india new grad at an established employer", dict(base), "Join our 2027 new grad class.", "ok"),
        ("in-office internship", dict(base, company="Ultraviolette", title="System Engineering Intern", role_type="internship"), "Bengaluru | on-site. Pre-final/final-year students.", "no"),
        ("remote internship now", dict(base, title="ML Intern", role_type="internship", location="Remote, India", work_mode="remote"), "Six-month remote internship starting January 2027.", "ok"),
        ("summer 2027 internship", dict(base, title="SWE Intern", role_type="internship", location="Remote", work_mode="remote"), "Summer 2027 internship, fully remote.", "no"),
        ("in-office full-time, immediate", dict(base, role_type=None), "We need an immediate joiner in our Bengaluru office.", "watch"),
        ("in-office full-time, no date", dict(base, role_type=None), "Work from our Bengaluru office.", "stretch"),
        ("remote US, authorisation required (mass)", dict(base, location="Remote - US", work_mode="remote"), "You must be authorized to work in the United States.", "no"),
        ("remote US, authorisation required (deep)", dict(base, location="Remote - US", work_mode="remote", tier="deep"), "You must be authorized to work in the United States.", "stretch"),
        ("remote US, label only", dict(base, location="Remote - US", work_mode="remote", role_type=None), "Build inference systems with a distributed team.", "stretch"),
        ("remote US, must reside", dict(base, location="Remote - US", work_mode="remote"), "Candidates must be based in the United States.", "no"),
        ("remote US, contractors welcome", dict(base, location="Remote - US", work_mode="remote", role_type=None), "This is a contract role; we engage contractors through Deel.", "ok"),
        ("remote, no sponsorship wording", dict(base, location="Remote", work_mode="remote", role_type=None), "We are unable to sponsor visas for this role.", "ok"),
        ("remote worldwide", dict(base, location="Remote", work_mode="remote"), "We hire anywhere in the world.", "ok"),
        ("work authorisation in US, UK or Canada and be located there is a no (Anthropic Fellows)", dict(base, location="Remote", work_mode="remote"), "Logistics Requirements: To participate in the Fellows program, you must have work authorization in the US, UK, or Canada and be located in that country during the program.", "no"),
        ("hiring reserved for contiguous US and Canada is a no (Gauntlet)", dict(base, location="Remote", work_mode="remote"), "Please note at this time our hiring is reserved for potential employees who are able to work within the contiguous United States and Canada.", "no"),
        ("home based APAC is remote (Canonical)", dict(base, company="Canonical", location="Home Based - APAC", role_type=None), "Work from home anywhere in the Asia-Pacific region.", "ok"),
        ("5+ years in ML systems", dict(base, role_type=None), "Requirements\n5+ years in ML systems.\nLevel: Senior", "no"),
        ("2+ years passes as a stretch", dict(base, role_type=None, location="Remote", work_mode="remote"), "You have 2+ years of experience building backend systems.", "stretch"),
        ("a 'Bonus if ...' list item does not make later requirements optional (LangChain)", dict(base, tier="deep", role_type=None, location="Remote", work_mode="remote"), "Requirements\n - Bonus if familiar with LangChain\n - Minimum experience of 3+ years in a similar technical role", "no"),
        ("level-tagged years without the word experience (Sarvam SDE2)", dict(base, tier="deep", role_type=None, location="Remote", work_mode="remote"), "Requirements\n - 3+ years (SDE 2) or 5+ years (SDE 3) building and running production backend services.", "no"),
        ("2-5 years is a no (Sarvam)", dict(base, tier="deep", role_type=None, location="Remote", work_mode="remote"), "Requirements\n\u2022 2\u20135 years in DevOps, SRE, infrastructure or backend engineering", "no"),
        ("at least 2 years passes (Anyscale wording)", dict(base, tier="deep", role_type=None, location="Remote", work_mode="remote"), "We'd love to hear from you if have:\n - At least 2 year of relevant work experience", "stretch"),
        ("3+ years is a no", dict(base, tier="deep", role_type=None, location="Remote", work_mode="remote"), "Requirements\n- 3+ years in DevOps, SRE, or platform engineering", "no"),
        ("1-2 years passes", dict(base, role_type=None, location="Remote", work_mode="remote"), "1-2 years of experience with Python.", "stretch"),
        ("0-2 years passes", dict(base, role_type=None, location="Remote", work_mode="remote"), "0-2 years of experience in software engineering.", "stretch"),
        ("1 year is fine", dict(base, role_type=None, location="Remote", work_mode="remote"), "1+ years of experience with Python.", "ok"),
        ("0-1 years is fine", dict(base, role_type=None, location="Remote", work_mode="remote"), "0-1 years of experience in software engineering.", "ok"),
        ("unknown startup, no pay", dict(base, company="Tiny Unknown Labs", location="Remote", work_mode="remote"), "Build agents with us.", "unknown"),
        ("unknown startup, 15 LPA", dict(base, company="Tiny Unknown Labs", location="Remote", work_mode="remote"), "CTC: 12-15 LPA plus ESOPs.", "ok"),
        ("unknown startup, 6 LPA", dict(base, company="Tiny Unknown Labs", location="Remote", work_mode="remote"), "Salary: INR 6,00,000 per annum.", "unknown"),
        ("Indian startup, Rs 40 crore raised", dict(base, company="Tiny Unknown Labs"), "We raised Rs 40 crore led by Peak XV. 2027 new grad class.", "ok"),
        ("Indian startup, $1M raised", dict(base, company="Tiny Unknown Labs"), "We raised $1M in pre-seed funding. 2027 new grad class.", "no"),
        ("seed startup, owner-reported 15 LPA", dict(base, company="Tiny Seed Labs", stage="Seed", pay_lpa=15, location="Remote", work_mode="remote"), "Build vision models with us.", "ok"),
        ("seed startup, no pay", dict(base, company="Tiny Seed Labs", stage="Seed", location="Remote", work_mode="remote"), "Build vision models with us.", "no"),
        ("foreign startup, $4M raised", dict(base, company="Tiny Unknown Labs", location="Remote", work_mode="remote"), "We raised $4M from investors.", "no"),
        ("foreign startup, $8M raised", dict(base, company="Tiny Unknown Labs", location="Remote", work_mode="remote"), "We raised $8M from investors.", "ok"),
        ("2026 batch only", dict(base), "Eligibility: 2025 and 2026 batch graduates.", "no"),
        ("abroad on-site, sponsors", dict(base, location="London, UK", role_type=None), "Visa sponsorship is available for this role.", "stretch"),
        ("abroad on-site, silent", dict(base, location="Berlin", role_type=None), "Come build with us in Berlin.", "no"),
        ("master's-only enrolment noun form", dict(base, role_type=None, location="Remote", work_mode="remote"), "Requirements\nCurrent enrolment in a master's programme is required.", "no"),
        ("must be legally resident in Germany", dict(base, location="Remote", work_mode="remote"), "You must be legally resident in Germany.", "no"),
        ("open to residents of Canada only", dict(base, location="Remote", work_mode="remote"), "This role is open to residents of Canada only.", "no"),
        ("hours US East to Europe alone do not reject (ElevenLabs)", dict(base, company="ElevenLabs", location="Remote", work_mode="remote", location_scope="remote", tier="deep", role_type=None), "Location\nThis role is remote-first, so it can be executed from anywhere between the US East Coast and Europe, with the ability to operate in European timezones required and flexibility for customer timezones when deals need it.", "ok"),
        ("daytime US hours do not reject (Roboflow)", dict(base, location="Remote", work_mode="remote", role_type=None), "Roboflow primarily operates during the daytime hours in the US and there are some synchronous meetings you will be expected to attend each week.", "ok"),
        ("physically based in GMT and EST timezones is a no (Junction)", dict(base, company="Junction", location="Remote", work_mode="remote", role_type=None), "- We only hire folks physically based in GMT and EST timezones", "no"),
        ("must be based in North America is a no (GitLab)", dict(base, company="GitLab", location="Remote", work_mode="remote", role_type=None), "You will need to be based in North America and available during the team's core hours. Those hours overlap with North American time zones.", "no"),
        ("preferably based in Europe is not a no", dict(base, company="Harvey", location="Remote", work_mode="remote", role_type=None), "Ideally based in European time zones, though not required.", "ok"),
        ("UTC offsets as hours only", dict(base, company="Harvey", location="Remote", work_mode="remote", role_type=None), "You will work within UTC+0 to UTC+2 hours; overlap with the team is required.", "ok"),
        ("window that includes APAC passes", dict(base, company="Harvey", location="Remote", work_mode="remote", role_type=None), "Work from anywhere between Europe and APAC time zones.", "ok"),
        ("any time zone passes", dict(base, company="Harvey", location="Remote", work_mode="remote", role_type=None), "We are a global team and work across any time zone.", "ok"),
        ("EU window on a cloud region is not a window", dict(base, company="Harvey", location="Remote", work_mode="remote", role_type=None), "You will run clusters in AWS US East and EU regions.", "ok"),
        ("Gulf hours are fine", dict(base, company="Harvey", location="Remote", work_mode="remote", role_type=None), "Working hours in UTC+4 are required.", "ok"),
        ("window rule does not apply to India roles", dict(base, role_type=None), "Our Bengaluru team works hours that overlap with Europe and the US East Coast.", "stretch"),
        ("fluent German required", dict(base), "Requirements\nFluent German and English are required.\nYour 2027 new grad class.", "no"),
        ("business-level Japanese required", dict(base), "Business-level Japanese (JLPT N2) is required for this team.", "no"),
        ("native Tamil speaker required", dict(base), "Tamil proficiency is required for customer calls.", "no"),
        ("French as a bonus passes", dict(base), "Requirements\nPython.\nNice to have\nFluent French is a plus.", "ok"),
        ("fluent in English and Hindi passes", dict(base), "Fluent in English and Hindi is required.", "ok"),
        ("70+ languages in the product blurb passes", dict(base), "We generate speech across 70+ languages including French, German and Japanese.", "ok"),
        ("programming languages and 'native' apps pass", dict(base), "React Native and cloud-native systems; Python and Go; you polish rough edges.", "ok"),
        ("US on-site, sponsors", dict(base, location="San Francisco, CA | New York City, NY", role_type=None), "We do sponsor visas!", "no"),
    ]
    bad = 0
    for name, job, text, want in cases:
        cj = os.path.join(os.environ["JOBHUNT_STATE"], "companies.json")
        if os.path.exists(cj):
            os.remove(cj)
        _stage_cache = None
        got = check(job, text)
        ok = got["verdict"] == want
        bad += not ok
        print("%s %-42s → %-7s %s" % ("PASS" if ok else "FAIL", name, got["verdict"], "" if ok else "(want %s) %s" % (want, got["reasons"])))
    assert comp_lpa("Stipend: ₹80,000 per month", intern=True)["lpa"] == 9.6
    assert comp_lpa("Base salary $120,000 - $160,000 per year")["lpa"] > 100
    assert comp_lpa("We raised $20M Series A") is None
    assert stage_from_text("We recently closed our Series B led by Accel.")[0] == "Series B"
    assert stage_from_text("We work with startups from seed to Series C.") is None
    assert stage_from_text("Backed by a16z, we have raised $45M to date.")[0] == "Raised $45M"
    assert abs(raised_musd("we raised rs 40 crore led by peak xv")[0] - 4.55) < 0.1
    assert stage_from_text("Acme (NASDAQ: ACME) builds chips.")[0] == "Public"
    assert stage_from_text("We are a seed-stage company of 8.")[0] == "Seed"
    assert stage_from_text("Trusted by Fortune 500 customers worldwide.") is None
    assert stage_from_text("Founded in 2004, we now have 3,500 employees.")[0] == "Established"
    assert stage_from_text("A team of 40 employees building agents.") is None
    assert years_required("Over the past 10 years we grew.\n3-5 years of experience in C++.\nBonus: 8+ years with CUDA")[0] == 5   # a range counts by its top number
    assert years_required("\u2022 2\u20135 years in DevOps, SRE, infrastructure or backend engineering")[0] == 5
    assert years_required("Five or more years of relevant experience in cloud engineering")[0] == 5   # spelled out (Cerebras)
    assert years_required("Two to three years of experience with Python")[0] == 3
    assert years_required("1-2 years of experience with Python")[0] == 2 and years_required("0-1 years of experience")[0] == 1
    assert years_required("- 5+ years in IT engineering or corporate security engineering, ideally at a cloud-native company.")[0] == 5
    assert years_required("Prior professional experience of 8-10 Years creating technical documentation")[0] == 10
    assert years_required("Job Type\nFull time\nRequired Experience\n3-6Y\nState")[0] == 6
    assert years_required("Required Experience\n0\nState")[0] == 0
    assert years_required("OpenAI announced a multi-year partnership") == (None, None)
    assert check({"company": "Harvey", "title": "Engineer", "location": "Remote", "work_mode": "remote"}, "Candidates must be based in the United States.")["verdict"] == "no"
    assert check({"company": "Harvey", "title": "Engineer", "location": "Remote - US", "work_mode": "remote"}, "Join us.")["facts"]["contractor_route"] is True
    print("selftest:", "all passed" if not bad else "%d failed" % bad)
    return bad


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for a in ("title", "company", "location", "work-mode", "role-type", "jd", "stage"):
        ap.add_argument("--" + a)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(1 if selftest() else 0)
    job = {"title": a.title, "company": a.company, "location": a.location, "work_mode": a.work_mode, "role_type": a.role_type, "stage": a.stage}
    print(json.dumps(check(job, open(a.jd, encoding="utf-8").read() if a.jd else None), indent=1, ensure_ascii=False))
