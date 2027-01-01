"""Who can refer you to this job, as LinkedIn and Google searches, plus a first message.

The people worth messaging depend on four things, and this works each one out per lookup:

  * the FIELD (the job's category): seniority titles differ by field. A "Vice President" is
    mid-level in banking; consulting runs Analyst -> Partner; a hospital runs Nurse -> Chief
    Nursing Officer; a school runs Teacher -> Principal.
  * the SEEKER's level: someone one or two rungs above you reads and answers a cold message;
    someone above that can make a referral that carries weight. Both bands move up as you do,
    so a 12-year engineer is pointed at directors, not at new grads.
  * the COMPANY's stage: at an early startup the founders and CXOs read their own inbox; at a
    growth-stage company stop at VP/Head; at a large company stop at Manager/Director, where
    people still read cold messages. Senior seekers raise that ceiling.
  * the GEOGRAPHY: local title variants (AVP in Indian banks, Teamleiter/Abteilungsleiter in
    Germany, Responsable/Directeur in France, Gerente/Jefe in Spain and Latin America), and
    the search is scoped to the job's city or country.

No LLM and no scraping of LinkedIn: these are search URLs the person opens themselves.
"""
import urllib.parse
from typing import Any, Dict, List, Optional

# Ladders per field: (individual-contributor rungs, management rungs), lowest first. Rung i of
# one is roughly as senior as rung i of the other. Keyed by category path prefix, most
# specific first; the legacy industry_domain keys back up rows with no category.
LADDERS: Dict[str, tuple] = {
    "engineering/software": (["Software Engineer", "Senior Software Engineer", "Staff Engineer", "Principal Engineer", "Distinguished Engineer"],
                             ["Engineering Manager", "Senior Engineering Manager", "Director of Engineering", "VP Engineering", "CTO"]),
    "engineering/infra": (["DevOps Engineer", "Senior Site Reliability Engineer", "Staff SRE", "Principal Engineer", "Distinguished Engineer"],
                          ["Infrastructure Manager", "Senior Engineering Manager", "Director of Infrastructure", "VP Infrastructure", "CTO"]),
    "engineering/security": (["Security Engineer", "Senior Security Engineer", "Staff Security Engineer", "Principal Security Architect", "Distinguished Engineer"],
                             ["Security Manager", "Senior Security Manager", "Director of Security", "VP Security", "CISO"]),
    "engineering/hardware": (["Hardware Engineer", "Senior Hardware Engineer", "Staff Hardware Engineer", "Principal Engineer", "Fellow"],
                             ["Hardware Engineering Manager", "Senior Engineering Manager", "Director of Hardware Engineering", "VP Hardware", "CTO"]),
    "engineering": (["Engineer", "Senior Engineer", "Lead Engineer", "Principal Engineer", "Chief Engineer"],
                    ["Engineering Manager", "Senior Engineering Manager", "Director of Engineering", "VP Engineering", "CTO"]),
    "data_ai": (["Data Scientist", "Senior Data Scientist", "Staff Data Scientist", "Principal Scientist", "Distinguished Scientist"],
                ["Data Science Manager", "Senior Manager Data Science", "Head of Data", "VP Data", "Chief Data Officer"]),
    "product": (["Product Manager", "Senior Product Manager", "Group Product Manager", "Principal Product Manager", "Product Lead"],
                ["Product Lead", "Director of Product", "Senior Director of Product", "VP Product", "Chief Product Officer"]),
    "design": (["Product Designer", "Senior Product Designer", "Lead Designer", "Principal Designer", "Design Fellow"],
               ["Design Manager", "Senior Design Manager", "Head of Design", "VP Design", "Chief Design Officer"]),
    "business/sales": (["Account Executive", "Senior Account Executive", "Enterprise Account Executive", "Strategic Account Director", "Global Account Director"],
                       ["Sales Manager", "Regional Sales Manager", "Sales Director", "VP Sales", "Chief Revenue Officer"]),
    "business/marketing": (["Marketing Manager", "Senior Marketing Manager", "Marketing Lead", "Principal Marketing Manager", "Marketing Fellow"],
                           ["Marketing Manager", "Head of Marketing", "Director of Marketing", "VP Marketing", "Chief Marketing Officer"]),
    "business/consulting": (["Consultant", "Senior Consultant", "Manager", "Senior Manager", "Principal"],
                            ["Manager", "Senior Manager", "Principal", "Partner", "Managing Partner"]),
    "business/customer": (["Customer Success Manager", "Senior Customer Success Manager", "Customer Success Lead", "Principal CSM", "Customer Success Lead"],
                          ["Customer Success Manager", "Head of Customer Success", "Director of Customer Success", "VP Customer Success", "Chief Customer Officer"]),
    "business": (["Business Analyst", "Senior Business Analyst", "Business Lead", "Principal", "Strategy Lead"],
                 ["Manager", "Senior Manager", "Director", "VP", "Chief Operating Officer"]),
    "finance/ib": (["Analyst", "Associate", "Vice President", "Director", "Managing Director"],
                   ["Associate", "Vice President", "Director", "Managing Director", "Head of Investment Banking"]),
    "finance/markets": (["Quantitative Analyst", "Quantitative Researcher", "Senior Quant", "Portfolio Manager", "Head of Trading"],
                        ["Desk Head", "Head of Trading", "Director", "Managing Director", "Chief Investment Officer"]),
    "finance/am": (["Analyst", "Associate", "Vice President", "Director", "Managing Director"],
                   ["Vice President", "Director", "Portfolio Manager", "Managing Director", "Chief Investment Officer"]),
    "finance/pe_vc": (["Analyst", "Associate", "Vice President", "Principal", "Partner"],
                      ["Vice President", "Principal", "Partner", "Managing Partner", "Managing Partner"]),
    "finance": (["Financial Analyst", "Senior Financial Analyst", "Finance Manager", "Senior Finance Manager", "Finance Director"],
                ["Finance Manager", "Senior Finance Manager", "Finance Director", "VP Finance", "CFO"]),
    "legal": (["Associate", "Senior Associate", "Counsel", "Senior Counsel", "Partner"],
              ["Legal Counsel", "Senior Legal Counsel", "Head of Legal", "General Counsel", "Chief Legal Officer"]),
    "healthcare/nursing": (["Registered Nurse", "Senior Nurse", "Charge Nurse", "Nurse Practitioner", "Clinical Nurse Specialist"],
                           ["Nurse Manager", "Senior Nurse Manager", "Director of Nursing", "VP Nursing", "Chief Nursing Officer"]),
    "healthcare/physician": (["Resident Physician", "Attending Physician", "Senior Consultant", "Head of Department", "Chief of Medicine"],
                             ["Head of Department", "Clinical Director", "Medical Director", "VP Medical Affairs", "Chief Medical Officer"]),
    "healthcare/pharma": (["Scientist", "Senior Scientist", "Principal Scientist", "Associate Director", "Director"],
                          ["Associate Director", "Director", "Senior Director", "VP R&D", "Chief Scientific Officer"]),
    "healthcare": (["Clinician", "Senior Clinician", "Clinical Lead", "Clinical Specialist", "Clinical Director"],
                   ["Clinical Manager", "Clinical Director", "Director of Operations", "VP Clinical Operations", "Chief Medical Officer"]),
    "education/higher_ed": (["Lecturer", "Assistant Professor", "Associate Professor", "Professor", "Distinguished Professor"],
                            ["Program Director", "Department Chair", "Dean", "Provost", "Vice Chancellor"]),
    "education": (["Teacher", "Senior Teacher", "Head of Department", "Assistant Principal", "Principal"],
                  ["Head of Department", "Vice Principal", "Principal", "Head of School", "Director of Education"]),
    "people": (["HR Generalist", "HR Business Partner", "Senior HR Business Partner", "HR Lead", "HR Director"],
               ["HR Manager", "Senior HR Manager", "Head of People", "VP People", "Chief People Officer"]),
    "operations": (["Operations Coordinator", "Operations Specialist", "Operations Supervisor", "Operations Manager", "Senior Operations Manager"],
                   ["Operations Manager", "Senior Operations Manager", "Director of Operations", "VP Operations", "Chief Operating Officer"]),
    "trades": (["Technician", "Senior Technician", "Supervisor", "Foreman", "Site Manager"],
               ["Supervisor", "Site Manager", "Operations Manager", "Regional Manager", "Director of Operations"]),
    "hospitality": (["Associate", "Supervisor", "Assistant Manager", "General Manager", "Area Manager"],
                    ["Assistant Manager", "General Manager", "Area Manager", "Regional Director", "VP Operations"]),
    "media": (["Writer", "Senior Writer", "Editor", "Senior Editor", "Managing Editor"],
              ["Editor", "Managing Editor", "Head of Content", "Editor in Chief", "Chief Content Officer"]),
    "environment": (["Field Officer", "Environmental Specialist", "Senior Environmental Specialist", "Site Supervisor", "Site Manager"],
                    ["Site Manager", "Environmental Manager", "Regional Manager", "Director of Operations", "Director of Sustainability"]),
    "public": (["Program Officer", "Senior Program Officer", "Program Manager", "Senior Program Manager", "Program Director"],
               ["Program Manager", "Program Director", "Country Director", "Regional Director", "Executive Director"]),
}
# Rows without a category: the old domain names.
DOMAIN_TO_FIELD = {
    "tech": "engineering/software", "ai_ml": "data_ai", "data": "data_ai", "security": "engineering/security",
    "embedded": "engineering/hardware", "devops_cloud": "engineering/infra", "product": "product",
    "research": "data_ai", "finance": "finance", "life_sciences": "healthcare/pharma", "law_policy": "legal",
    "design_media": "design", "consulting": "business/consulting", "operations": "operations",
    "marketing": "business/marketing", "business": "business", "hardware_engineering": "engineering/hardware",
    "hr_people": "people",
}
# Who runs hiring for each field.
RECRUITERS = {
    "engineering": "Technical Recruiter", "data_ai": "Technical Recruiter", "product": "Product Recruiter",
    "design": "Design Recruiter", "finance": "Finance Recruiter", "legal": "Legal Recruiter",
    "healthcare": "Healthcare Recruiter", "education": "Education Recruiter", "people": "HR Recruiter",
    "business": "Talent Acquisition Partner", "operations": "Talent Acquisition Partner",
    "trades": "Recruiter", "hospitality": "Recruiter", "media": "Talent Acquisition Partner",
    "public": "Talent Acquisition Partner", "environment": "Talent Acquisition Partner",
}
# Local spellings of management titles, by location_scope, each at the management rung it
# sits on (0 team lead ... 4 head of the company). Added inside the band being searched, so a
# German executive is pointed at Bereichsleiter/Geschäftsführer, not at a Teamleiter.
LOCAL_TITLES = {
    "india": [(1, "AVP"), (2, "Associate Vice President"), (2, "Head"), (3, "Senior Vice President")],
    "de": [(0, "Teamleiter"), (2, "Abteilungsleiter"), (3, "Bereichsleiter"), (4, "Geschäftsführer")],
    "at": [(0, "Teamleiter"), (2, "Abteilungsleiter"), (4, "Geschäftsführer")],
    "ch": [(0, "Teamleiter"), (2, "Abteilungsleiter"), (4, "Geschäftsführer")],
    "fr": [(0, "Chef d'équipe"), (1, "Responsable"), (2, "Directeur"), (4, "Directeur Général")],
    "be": [(1, "Responsable"), (2, "Directeur"), (0, "Teamleider")],
    "nl": [(0, "Teamleider"), (2, "Afdelingshoofd"), (3, "Directeur")],
    "es": [(0, "Jefe de"), (1, "Gerente"), (3, "Director"), (4, "Director General")],
    "mx": [(0, "Jefe de"), (1, "Gerente"), (3, "Director"), (4, "Director General")],
    "ar": [(0, "Jefe de"), (1, "Gerente"), (3, "Director")], "co": [(0, "Jefe de"), (1, "Gerente"), (3, "Director")],
    "cl": [(0, "Jefe de"), (1, "Gerente"), (3, "Director")], "pe": [(0, "Jefe de"), (1, "Gerente"), (3, "Director")],
    "br": [(0, "Coordenador"), (1, "Gerente"), (3, "Diretor")], "pt": [(0, "Coordenador"), (1, "Gerente"), (3, "Diretor")],
    "it": [(1, "Responsabile"), (3, "Direttore")], "pl": [(1, "Kierownik"), (3, "Dyrektor")],
    "jp": [(1, "Section Manager"), (2, "General Manager")],
    "sg": [(1, "AVP"), (2, "Vice President")], "hk": [(1, "AVP"), (2, "Vice President")],
    "ae": [(2, "Head"), (3, "Director")],
}
SCOPE_LABEL = {"us": "United States", "uk": "United Kingdom", "india": "India", "de": "Germany",
               "fr": "France", "ca": "Canada", "sg": "Singapore", "ae": "United Arab Emirates",
               "au": "Australia", "nl": "Netherlands", "ie": "Ireland", "es": "Spain", "br": "Brazil",
               "mx": "Mexico", "jp": "Japan", "pl": "Poland", "ch": "Switzerland", "it": "Italy"}
_LEGAL = (" India", " Inc.", " Inc", " LLC", " Ltd.", " Ltd", " Limited", " Pvt", " Private", " GmbH", " Corp.", " Corp")


def clean_company(company: str) -> str:
    name = (company or "").strip()
    for suffix in _LEGAL:
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip(" ,.")
    return name or (company or "").strip()


def field_for(category_path: str = "", domain: str = "") -> str:
    """The most specific ladder key for this job."""
    path = (category_path or "").strip().lower()
    while path:
        if path in LADDERS:
            return path
        path = path.rsplit("/", 1)[0] if "/" in path else ""
    return DOMAIN_TO_FIELD.get((domain or "").strip().lower(), "engineering/software")


def seeker_rung(seeker: Optional[dict]) -> int:
    """0 student/new grad, 1 early career, 2 mid, 3 senior, 4 lead/manager-level, 5 executive."""
    s = seeker or {}
    if str(s.get("stage") or "") == "in_college" or str(s.get("status") or "").lower() == "student":
        return 0
    exp = s.get("exp") or []
    try:
        years = float(exp[0]) if exp else 0.0
    except (TypeError, ValueError):
        years = 0.0
    for limit, rung in ((1, 0), (3, 1), (6, 2), (10, 3), (15, 4)):
        if years < limit:
            return rung
    return 5


def company_stage(org_type: str = "", open_roles: int = 0) -> str:
    """"early" (founders read their inbox), "growth" (post-Series A) or "large"."""
    org = (org_type or "").lower()
    if org == "mnc" or open_roles > 200:
        return "large"
    if org == "startup":
        return "early" if open_roles <= 15 else "growth"
    return "early" if 0 < open_roles <= 10 else ("large" if open_roles > 80 else "growth")


def _or(titles: List[str]) -> str:
    seen, out = set(), []
    for t in titles:
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(f'"{t}"')
    return " OR ".join(out)


def _dork(company: str, titles: List[str], place: str) -> str:
    q = f'site:linkedin.com/in/ "{company}" ({_or(titles)})' + (f' "{place}"' if place else "")
    return "https://www.google.com/search?q=" + urllib.parse.quote(q)


def _linkedin(company: str, title: str, place: str = "") -> str:
    q = " ".join(x for x in (company, title, place) if x)
    return "https://www.linkedin.com/search/results/people/?keywords=" + urllib.parse.quote(q)


def plan_targets(field: str, rung: int, stage: str, scope: str = "") -> dict:
    """The title bands to search: who will read (just above the seeker), who can refer with
    weight (above that, capped by company stage, the cap rising with the seeker), recruiters."""
    ic, mgmt = LADDERS[field]
    root = field.split("/", 1)[0]
    # Readers: one or two rungs above the seeker on the individual-contributor ladder (a
    # student or new grad: the first two rungs, people a year or three in).
    # Small companies have flat ladders: no Distinguished Engineer at a five-person startup.
    top_ic = min(len(ic) - 1, {"early": 2, "growth": 3, "large": 4}[stage])
    lo = min(top_ic, max(0, rung))
    readers = ic[max(0, lo - 1): lo + 1] if lo == top_ic and rung > 0 else (ic[lo: lo + 2] if rung > 0 else ic[:2])
    # Referrers: the management ladder from the rung above the seeker, up to a ceiling set by
    # company stage. Founders and CXOs answer at an early startup; at a large company, people
    # several levels up rarely read cold messages, so stop lower, unless the seeker is senior.
    ceiling = {"early": 4, "growth": 3, "large": 2}[stage] + (1 if rung >= 3 else 0) + (1 if rung >= 5 else 0)
    ceiling = min(len(mgmt) - 1, ceiling)
    start = min(ceiling, max(0, rung - 1))
    referrers = mgmt[start: ceiling + 1]
    if stage == "early":
        referrers = referrers + ["Founder", "Co-Founder"]
        if rung >= 3:
            referrers.append("CEO")
    referrers = referrers + [title for at, title in LOCAL_TITLES.get(scope, []) if start <= at <= ceiling]
    recruiter = RECRUITERS.get(root, "Recruiter")
    recruiters = (["University Recruiter", "Campus Recruiter", "Early Careers Recruiter"] if rung == 0 else
                  [recruiter, "Talent Acquisition Partner"] if rung < 4 else
                  ["Executive Recruiter", "Head of Talent Acquisition", recruiter])
    if stage == "early" and rung < 4:
        recruiters = recruiters + ["Talent Partner"]
    return {"readers": readers, "referrers": referrers, "recruiters": recruiters}


def get_referral_contacts_for_job(company: str, job_title: str, location: str = "", domain: str = "tech",
                                  category_path: str = "", org_type: str = "", location_scope: str = "",
                                  seeker: Optional[dict] = None, open_roles: int = 0) -> Dict[str, Any]:
    """Search links for the people at this company most likely to refer this seeker to this
    job, and opening messages written for each kind of contact."""
    name = clean_company(company)
    field = field_for(category_path, domain)
    rung = seeker_rung(seeker)
    stage = company_stage(org_type, open_roles)
    scope = (location_scope or "").lower()
    city = (location or "").split(",")[0].split(";")[0].strip()
    place = city if city and not any(ch.isdigit() for ch in city) and "location" not in city.lower() \
        and city.lower() not in ("remote", "unspecified") else SCOPE_LABEL.get(scope, "")
    t = plan_targets(field, rung, stage, scope)
    label = field.replace("_", " ").replace("/", " · ").title()
    stage_note = {"early": "At an early-stage company, founders and leaders read their own messages.",
                  "growth": "At a growth-stage company, heads of teams are the people who decide.",
                  "large": "At a large company, managers a level or two up still read cold messages and can refer."}[stage]
    contacts = [
        {"category": "Will read and reply",
         "description": "A rung or two above you: close enough to your work to vouch for it, and likely to answer.",
         "target_role": " / ".join(t["readers"]),
         "google_dork_url": _dork(name, t["readers"], place),
         "linkedin_url": _linkedin(name, t["readers"][0], place)},
        {"category": "Can refer with weight",
         "description": "Senior enough that their referral moves you up the pile. " + stage_note,
         "target_role": " / ".join(t["referrers"]),
         "google_dork_url": _dork(name, t["referrers"], place),
         "linkedin_url": _linkedin(name, t["referrers"][0], place)},
        {"category": "Runs the hiring",
         "description": ("Campus and early-careers recruiters run entry-level hiring." if rung == 0 else
                         "Recruiters for this field hold the open requisitions." if rung < 4 else
                         "Senior hires go through talent leaders and executive recruiters."),
         "target_role": " / ".join(t["recruiters"]),
         "google_dork_url": _dork(name, t["recruiters"], place),
         "linkedin_url": _linkedin(name, t["recruiters"][0], place)},
    ]
    you = ("a final-year student" if rung == 0 else "early in my career" if rung == 1 else
           "an experienced professional" if rung < 4 else "a senior leader")
    templates = {
        "peer_template": (f"Hi [Name],\n\nI'm {you} in {label.lower()} and saw the {job_title} opening at {name}. "
                          f"Your work there is close to what I've been doing [one line or a link]. Would you be open "
                          f"to a 10-minute chat, or to referring me if my background fits?\n\nThanks!"),
        "lead_template": (f"Hi [Name],\n\nI'm applying for {job_title} at {name}. In short: [one result you're proud "
                          f"of, with a number]. If it's useful I can send my résumé; a referral or a pointer to the "
                          f"hiring manager would mean a lot.\n\nBest,"),
        "recruiter_template": (f"Hi [Name],\n\nI've applied for {job_title} at {name} [application ID, if any]. "
                               f"[Two lines on fit.] Happy to share anything that helps the review.\n\nThank you,"),
    }
    return {"company": name, "job_title": job_title, "location": location, "domain": domain,
            "field": field, "domain_label": label, "seeker_rung": rung, "company_stage": stage,
            "contacts": contacts, "templates": templates}


if __name__ == "__main__":
    new_grad = get_referral_contacts_for_job("Acme Inc", "Software Engineer", "Bengaluru, India",
                                             category_path="engineering/software/backend", org_type="mnc",
                                             location_scope="india", seeker={"stage": "in_college"}, open_roles=400)
    assert "University Recruiter" in new_grad["contacts"][2]["target_role"]
    assert "CTO" not in new_grad["contacts"][1]["target_role"]           # nobody that far up at an MNC
    staff = get_referral_contacts_for_job("Tiny Labs", "Staff Engineer", "", category_path="engineering/software",
                                          org_type="startup", seeker={"exp": [12, 15]}, open_roles=4)
    assert "CTO" in staff["contacts"][1]["target_role"] and "Founder" in staff["contacts"][1]["target_role"]
    bank = get_referral_contacts_for_job("Big Bank", "Analyst", "Mumbai", category_path="finance/ib",
                                         location_scope="india", seeker={"exp": [0, 1]}, open_roles=300)
    assert "Associate" in bank["contacts"][0]["target_role"] or "Analyst" in bank["contacts"][0]["target_role"]
    print("referral_finder ok")
