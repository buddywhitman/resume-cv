"""Campus pilot kit (BL-22): the /campus demo page and pilot requests.

A placement officer types a batch ("2027, B.Tech, CSE, 120 students") and sees the dashboard
their team would get, filled with SAMPLE numbers. "Start a 15-day pilot" stores a request
for the founder to follow up. Spec: docs/plan/bl-22-campus-pilot.md.

THE RULES
---------
1. THE DEMO NEVER SHOWS REAL STUDENT DATA. Every number on the sample dashboard is made up
   here, deterministically from the batch typed, and the page labels it "Sample data". No
   database is read to build it.
2. ELIGIBILITY IS BATCH YEAR, DEGREE AND BRANCH ONLY. No CGPA and no backlog filter, in the
   demo or anywhere a campus feature reaches (master plan 3.1 and 3.2).
3. NO INSTITUTION IS NAMED in code, copy, defaults or fixtures (docs/b2b-personas.md,
   "Product rule"). The college name exists only in a request someone submitted.
4. A REQUEST IS A LEAD, NOT A CUSTOMER. Nothing is invoiced or provisioned from it; the founder
   reads GET /api/admin/campus-pilots and replies. Name and phone stay in this table and never
   go to analytics.
"""
from __future__ import annotations

import datetime
import hashlib
import random
import re

PILOT_DAYS = 15
PILOT_MAX_STUDENTS = 300

DEGREES = {
    "btech": "B.Tech / B.E.", "mtech": "M.Tech / M.E.", "bca": "BCA", "mca": "MCA",
    "bsc": "B.Sc", "msc": "M.Sc", "bcom": "B.Com", "bba": "BBA", "mba": "MBA", "diploma": "Diploma",
}
BRANCHES = {
    "cse": "Computer science", "it": "Information technology", "ai_ds": "AI and data science",
    "ece": "Electronics and communication", "eee": "Electrical", "mech": "Mechanical",
    "civil": "Civil", "chem": "Chemical", "biotech": "Biotechnology", "commerce": "Commerce and finance",
    "management": "Management", "other": "Other",
}

# The disciplines a campus teaches and their specialisations. Each specialisation lists the
# skills entry-level postings ask for with the course that would carry each, then the newer
# skills no course carries yet. Sample shape only: real pilots compute this from live postings.
DISCIPLINES = {
    "engineering": ("Engineering", "Graduate engineer", {
        "cse": ("Computer science and IT",
                "Python:Programming;Data structures and algorithms:Data structures;SQL:Databases;Git:Software engineering;REST APIs:Web technologies;Cloud basics:Distributed systems",
                "LLM application development:Software engineering;Platform engineering:Distributed systems"),
        "ai_ds": ("AI and data science",
                  "Python:Programming;Statistics:Probability and statistics;SQL:Databases;Machine learning:Machine learning;Data pipelines:Big data;Model evaluation:Machine learning",
                  "Retrieval and agent systems:Machine learning;LLM evaluation:Natural language processing"),
        "ece": ("Electronics and communication",
                "Embedded C:Microprocessors;Microcontrollers:Embedded systems;Communication protocols:Embedded systems;Verilog:Digital design;PCB design:Electronics lab;MATLAB:Signals and systems",
                "RISC-V design:Digital design;Edge AI on microcontrollers:Embedded systems"),
        "eee": ("Electrical",
                "Power systems analysis:Power systems;MATLAB and Simulink:Control systems;PLC programming:Industrial drives;Electrical CAD:Machines lab;Protection and relays:Switchgear;Python:Programming",
                "Battery management systems:Power electronics;Grid-scale storage:Power systems"),
        "mech": ("Mechanical",
                 "SolidWorks or CATIA:Machine drawing;GD&T:Manufacturing processes;Simulation (FEA):Finite element methods;Lean basics:Industrial engineering;AutoCAD:Machine drawing;Excel and data analysis:Industrial engineering",
                 "EV thermal management:Heat transfer;Digital twins:CAD and CAM"),
        "civil": ("Civil",
                  "AutoCAD:Building drawing;STAAD or ETABS:Structural analysis;Project scheduling:Construction management;Quantity surveying:Estimation;GIS:Surveying;Site safety:Construction management",
                  "Building information modelling (BIM):Building drawing;Low-carbon materials:Concrete technology"),
        "chem": ("Chemical",
                 "Process simulation:Process design;Process safety:Plant safety;P&ID reading:Instrumentation;Mass and energy balances:Process calculations;Quality systems:Plant design;Excel and data analysis:Process calculations",
                 "Green hydrogen processes:Reaction engineering;Carbon capture:Mass transfer"),
    }),
    "medicine": ("Medicine and dentistry", "Resident medical officer", {
        "mbbs": ("MBBS / MD",
                 "Clinical assessment:Clinical postings;Emergency care (BLS, ACLS):Emergency medicine;Electronic medical records:Community medicine;Patient communication:Clinical postings;Pharmacology in practice:Pharmacology;Research methods:Community medicine",
                 "Telemedicine consultation:Community medicine;Clinical decision support tools:Medicine"),
        "dental": ("Dentistry",
                   "Restorative procedures:Conservative dentistry;Infection control:Oral pathology;Patient counselling:Public health dentistry;Radiograph reading:Oral radiology;Endodontics:Conservative dentistry;Practice records:Public health dentistry",
                   "CAD/CAM dentistry:Prosthodontics;Clear aligner planning:Orthodontics"),
    }),
    "nursing": ("Nursing", "Staff nurse", {
        "general": ("General nursing",
                    "Medication administration:Medical-surgical nursing;Vital signs and triage:Fundamentals;Infection control:Microbiology;Patient documentation:Fundamentals;BLS:Medical-surgical nursing;IV therapy:Medical-surgical nursing",
                    "Nursing informatics:Fundamentals;Remote patient monitoring:Community health"),
        "critical": ("Critical care",
                     "Ventilator care:Critical care;ACLS:Critical care;Haemodynamic monitoring:Critical care;Infection control:Microbiology;Patient documentation:Nursing management;Emergency triage:Medical-surgical nursing",
                     "Tele-ICU workflows:Critical care;Early warning score systems:Nursing management"),
    }),
    "health": ("Health sciences", "Clinical associate", {
        "pharmacy": ("Pharmacy",
                     "Drug dispensing:Hospital pharmacy;Pharmacovigilance:Pharmacology;GMP and documentation:Pharmaceutics;Regulatory submissions:Jurisprudence;Clinical data entry:Clinical pharmacy;Analytical instruments (HPLC):Pharmaceutical analysis",
                     "Real-world evidence:Clinical pharmacy;AI-assisted safety case processing:Pharmacology"),
        "physio": ("Physiotherapy",
                   "Musculoskeletal assessment:Orthopaedics;Exercise prescription:Exercise therapy;Electrotherapy:Electrotherapy;Neuro rehabilitation:Neurology;Patient documentation:Community physiotherapy;Sports injury care:Sports physiotherapy",
                   "Tele-rehabilitation:Community physiotherapy;Wearable motion analysis:Biomechanics"),
        "public_health": ("Public health",
                          "Epidemiology:Epidemiology;Biostatistics:Biostatistics;Survey design:Research methods;Programme monitoring:Health management;R or Stata:Biostatistics;Report writing:Research methods",
                          "Health data interoperability (ABDM, FHIR):Health management;Climate and health analysis:Environmental health"),
    }),
    "management": ("Management", "Management trainee", {
        "general": ("General management / MBA",
                    "Advanced Excel:Business analytics;Business writing:Communication;Stakeholder management:Organisational behaviour;SQL:Business analytics;Project management:Operations;Presenting:Communication",
                    "AI workflow design:Business analytics;Product analytics:Marketing"),
        "marketing": ("Marketing",
                      "Digital advertising:Marketing management;Market research:Research methods;CRM tools:Sales management;Content writing:Communication;Excel and data analysis:Marketing analytics;SEO:Digital marketing",
                      "AI search visibility (GEO):Digital marketing;Marketing mix modelling:Marketing analytics"),
        "hr": ("Human resources",
               "Recruiting and screening:Talent acquisition;Employment law basics:Labour law;HRIS tools:HR systems;Excel and reporting:HR analytics;Onboarding design:Training and development;Payroll basics:Compensation",
               "Skills-based hiring:Talent acquisition;People analytics:HR analytics"),
        "ops": ("Operations and supply chain",
                "Advanced Excel:Operations research;Inventory planning:Supply chain;SAP or ERP:Enterprise systems;Lean basics:Quality management;Logistics:Supply chain;SQL:Enterprise systems",
                "Supply chain control towers:Supply chain;Scope 3 emissions tracking:Quality management"),
    }),
    "commerce": ("Commerce and finance", "Finance analyst", {
        "accounting": ("Accounting and audit",
                       "Tally or accounting software:Financial accounting;GST and TDS:Taxation;Advanced Excel:Business statistics;Auditing standards:Auditing;Financial reporting:Corporate accounting;Reconciliations:Financial accounting",
                       "Continuous audit with analytics:Auditing;ESG and BRSR reporting:Corporate accounting"),
        "finance": ("Finance and banking",
                    "Financial modelling:Financial management;Valuation:Investment analysis;Advanced Excel:Business statistics;SQL:Business statistics;Credit analysis:Banking;Power BI or Tableau:Business statistics",
                    "Python for finance:Business statistics;Digital public infrastructure payments:Banking"),
        "economics": ("Economics",
                      "Econometrics:Econometrics;R or Python:Econometrics;Excel and data analysis:Statistics;Policy briefs:Public economics;Survey data:Statistics;Data visualisation:Statistics",
                      "Causal inference:Econometrics;Alternative data analysis:Statistics"),
    }),
    "hospitality": ("Hospitality", "Operations trainee", {
        "hotel": ("Hotel operations",
                  "Property management systems:Front office;Guest service recovery:Front office;Revenue management:Hotel accounting;Food safety:Food production;Housekeeping standards:Accommodation operations;Excel and reporting:Hotel accounting",
                  "Dynamic pricing tools:Hotel accounting;Sustainable operations:Accommodation operations"),
        "culinary": ("Culinary arts",
                     "Food safety (HACCP):Food science;Kitchen costing:Food production;Bakery and patisserie:Bakery;Menu planning:Food production;Inventory control:Stores;Allergen management:Food science",
                     "Plant-forward menus:Food production;Cloud kitchen operations:Stores"),
        "aviation": ("Aviation and travel",
                     "Ground operations:Airport operations;Reservation systems (GDS):Ticketing;Safety and security:Aviation safety;Customer handling:Communication;Dangerous goods awareness:Aviation safety;Excel and reporting:Airport operations",
                     "Biometric boarding workflows:Airport operations;Sustainable travel reporting:Tourism management"),
    }),
    "architecture": ("Architecture and planning", "Junior architect", {
        "arch": ("Architecture",
                 "Revit:Building construction;AutoCAD:Architectural drawing;SketchUp and rendering:Design studio;Building codes:Professional practice;Working drawings:Building construction;Site coordination:Professional practice",
                 "Computational design:Design studio;Net-zero building analysis:Climatology"),
        "urban": ("Urban planning",
                  "GIS:Surveying;Land use planning:Planning studio;Transport modelling:Transport planning;Policy review:Planning law;Data analysis:Statistics;Stakeholder consultation:Planning studio",
                  "Urban digital twins:Planning studio;Climate resilience planning:Environmental planning"),
    }),
    "physical_sci": ("Physical and natural sciences", "Research associate", {
        "physics": ("Physics",
                    "Python or MATLAB:Computational physics;Instrumentation:Physics lab;Data analysis:Computational physics;Optics:Optics;Electronics:Electronics lab;Technical writing:Project",
                    "Quantum programming:Quantum mechanics;Semiconductor process basics:Solid state physics"),
        "chemistry": ("Chemistry",
                      "Analytical instruments (HPLC, GC):Analytical chemistry;Lab safety:Laboratory;GLP and documentation:Laboratory;Organic synthesis:Organic chemistry;Data analysis:Physical chemistry;Quality control:Analytical chemistry",
                      "Computational chemistry:Physical chemistry;Battery materials characterisation:Inorganic chemistry"),
        "biology": ("Life sciences",
                    "Lab techniques (PCR, ELISA):Molecular biology;Cell culture:Cell biology;Python or R:Biostatistics;GLP and documentation:Laboratory;Statistics:Biostatistics;Bioinformatics tools:Bioinformatics",
                    "Single-cell analysis:Bioinformatics;CRISPR workflows:Genetics"),
        "maths": ("Mathematics and statistics",
                  "Statistics:Statistical inference;Python or R:Computing;SQL:Computing;Excel and data analysis:Applied statistics;Modelling:Operations research;Technical writing:Project",
                  "Probabilistic programming:Statistical inference;Actuarial analytics:Applied statistics"),
    }),
    "humanities": ("Humanities and social sciences", "Programme associate", {
        "languages": ("Languages and literature",
                      "Editing and proofreading:Writing;Content writing:Writing;Translation:Translation studies;Research:Research methods;Presenting:Communication;CMS tools:Writing",
                      "AI content review:Writing;Localisation tools:Translation studies"),
        "psychology": ("Psychology",
                       "Psychological assessment:Psychometrics;Counselling skills:Counselling;Research methods:Research methods;SPSS or R:Statistics;Report writing:Practicum;Ethics and consent:Practicum",
                       "Digital mental health tools:Counselling;UX research:Research methods"),
        "policy": ("Political science and policy",
                   "Policy analysis:Public policy;Report writing:Research methods;Data analysis:Statistics;Stakeholder mapping:Public administration;Research:Research methods;Presenting:Communication",
                   "AI and technology policy:Public policy;Geospatial analysis for policy:Statistics"),
    }),
    "media": ("Mass media and communication", "Content producer", {
        "journalism": ("Journalism",
                       "News writing:Reporting;Fact checking:Media ethics;Video editing:Broadcast journalism;Social media publishing:Digital media;Interviewing:Reporting;SEO:Digital media",
                       "AI-output verification:Media ethics;Data journalism:Reporting"),
        "film": ("Film and TV production",
                 "Video editing:Post-production;Camera operation:Cinematography;Sound design:Audiography;Scripting:Screenwriting;Production scheduling:Production;Colour grading:Post-production",
                 "Virtual production:Cinematography;Generative video workflows:Post-production"),
        "advertising": ("Advertising and PR",
                        "Copywriting:Copywriting;Media planning:Media planning;Campaign analytics:Research;Client communication:Public relations;Social media publishing:Digital media;Design tools:Visual communication",
                        "Creator partnership management:Public relations;AI search visibility (GEO):Digital media"),
    }),
    "design": ("Design and creative", "Junior designer", {
        "product": ("Product and UX design",
                    "Figma:Interaction design;User research:Design research;Prototyping:Interaction design;Design systems:Visual design;Usability testing:Design research;Accessibility:Visual design",
                    "Designing AI interactions:Interaction design;Design tokens in code:Visual design"),
        "graphic": ("Graphic and motion",
                    "Adobe Illustrator:Typography;Adobe Photoshop:Image making;Motion graphics:Motion design;Brand systems:Branding;Layout:Typography;Video editing:Motion design",
                    "Generative design workflows:Image making;Real-time 3D for brands:Motion design"),
        "fashion": ("Fashion",
                    "Pattern making:Pattern making;Textile knowledge:Textile science;Tech packs:Production;CLO 3D:Fashion illustration;Merchandising:Merchandising;Sourcing:Production",
                    "Digital sampling:Fashion illustration;Circular design:Textile science"),
    }),
    "law": ("Law", "Legal associate", {
        "corporate": ("Corporate law",
                      "Contract drafting:Drafting;Legal research:Research methods;Company law compliance:Company law;Due diligence:Corporate law;Client memos:Drafting;Regulatory filings:Company law",
                      "Data protection (DPDP) compliance:Information technology law;AI contract review tools:Drafting"),
        "litigation": ("Litigation",
                       "Pleadings drafting:Drafting;Legal research:Research methods;Court procedure:Civil procedure;Evidence handling:Evidence;Client interviewing:Clinical course;Moot advocacy:Clinical course",
                       "Online dispute resolution:Arbitration;Digital evidence:Evidence"),
    }),
}

STAGES = ("To contact", "Contacted", "Meeting booked", "Visiting campus", "Not this year")

# Sample shape only: these make the demo look like a real institution; none is shown as a fact.
# Why a role in the batch's field was not open to them. Never CGPA or backlogs (rule 2).
_ROLE_TYPES = ("Graduate roles", "Internships", "Junior roles", "Apprenticeships")
_CITIES = ("Bengaluru", "Hyderabad", "Pune", "Chennai", "Gurugram", "Mumbai", "Noida", "Remote")


def _clean_key(raw, allowed: dict, default: str) -> str:
    k = str(raw or "").strip().lower()
    return k if k in allowed else default


def clean_batch(raw) -> int:
    this_year = datetime.date.today().year
    try:
        y = int(raw)
    except (TypeError, ValueError):
        return this_year + 1
    return y if this_year - 1 <= y <= this_year + 3 else this_year + 1


def clean_students(raw, lo: int = 10, hi: int = 1000) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return 120
    return max(lo, min(hi, n))


def specialisations(field: str) -> dict:
    return {k: v[0] for k, v in DISCIPLINES[field][2].items()}


def _pairs(text: str) -> list:
    return [tuple(x.split(":", 1)) for x in text.split(";")]


def sample(batch=None, field=None, spec=None, students=None) -> dict:
    """The student side of the sample dashboard: made up, deterministic per input so a refresh shows the
    same numbers. Market figures are never made up here; live() reads them."""
    batch = clean_batch(batch)
    field = _clean_key(field, DISCIPLINES, "engineering")
    specs = specialisations(field)
    spec = _clean_key(spec, specs, next(iter(specs)))
    students = clean_students(students)
    seed = int(hashlib.sha256(f"{batch}|{field}|{spec}|{students}".encode()).hexdigest()[:12], 16)
    r = random.Random(seed)

    joined = round(students * r.uniform(0.62, 0.86))
    active = round(joined * r.uniform(0.55, 0.8))
    applications = round(active * r.uniform(2.2, 4.0))
    by_category = _split(applications, _ROLE_TYPES, [r.uniform(.4, 1.0) * (2.2 if i == 0 else 1) for i in range(4)])
    gap = _skill_gap(r, field, spec)
    label = f"{batch} {specs[spec]}"
    return {
        "sample": True,
        "batch": batch, "field": field, "spec": spec, "students": students,
        "label": label, "field_label": DISCIPLINES[field][0],
        "joined": joined, "active": active, "applications": applications,
        "by_category": by_category,
        "skill_gap": gap,
        "courses": _courses(gap),
        "employers": _employers(r, students),
        "email": {
            "subject": f"Your college: {active} students active, {applications} applications this week",
            "body": (f"{joined} of {students} students have joined. {active} were active this week and opened "
                     f"{applications} applications on company pages. Skills to act on: "
                     f"{', '.join(g['skill'] for g in gap if g['action'] != _FINE)[:120] or 'none'}. Full report: (link)."),
        },
    }


# The catalogue programme each specialisation is measured as (programmes.json ids).
PROGRAMME_FOR = {
    ("engineering", "cse"): "cse", ("engineering", "ai_ds"): "ai_ds", ("engineering", "ece"): "ece", ("engineering", "eee"): "eee",
    ("engineering", "mech"): "mech", ("engineering", "civil"): "civil_eng", ("engineering", "chem"): "chem_eng",
    ("medicine", "mbbs"): "mbbs", ("medicine", "dental"): "dental",
    ("nursing", "general"): "nursing_prog", ("nursing", "critical"): "nursing_prog",
    ("health", "pharmacy"): "pharm", ("health", "physio"): "physio", ("health", "public_health"): "public_health",
    ("management", "general"): "mba", ("management", "marketing"): "marketing_comm", ("management", "hr"): "hr", ("management", "ops"): "supply_chain",
    ("commerce", "accounting"): "bcom", ("commerce", "finance"): "bcom", ("commerce", "economics"): "economics",
    ("hospitality", "hotel"): "hotel_mgmt", ("hospitality", "culinary"): "culinary", ("hospitality", "aviation"): "tourism",
    ("architecture", "arch"): "architecture", ("architecture", "urban"): "urban_planning",
    ("physical_sci", "physics"): "physics", ("physical_sci", "chemistry"): "chemistry", ("physical_sci", "biology"): "biotech",
    ("physical_sci", "maths"): "maths_stats",
    ("humanities", "languages"): "english_lang", ("humanities", "psychology"): "psychology", ("humanities", "policy"): "social_sci",
    ("media", "journalism"): "journalism", ("media", "film"): "film", ("media", "advertising"): "marketing_comm",
    ("design", "product"): "product_ux", ("design", "graphic"): "visual_comm", ("design", "fashion"): "fashion",
    ("law", "corporate"): "law_prog", ("law", "litigation"): "law_prog",
}
_FIRST_SPEC = {f: next(iter(v[2])) for f, v in DISCIPLINES.items()}


def _programme_view(field: str, spec: str) -> tuple:
    return "lm_programme", {"programme": [PROGRAMME_FOR[(field, spec)]], "country": ["india"], "limit": ["10"]}


def _every_field_view() -> tuple:
    ids = dict.fromkeys(PROGRAMME_FOR[x] for x in _FIRST_SPEC.items())
    return "lm_unit", {"programmes": [",".join(ids)], "country": ["india"], "limit": ["10"], "name": ["All"]}


def opening_views() -> list:
    """The two questions the page asks as it opens, for the daily warm pass."""
    return [_programme_view("engineering", _FIRST_SPEC["engineering"]), _every_field_view()]


def live(fetch, field=None, spec=None) -> dict | None:
    """Real market numbers for one specialisation, from the same cached answers the workspace reads
    (`fetch(sub, query)` -> (status, payload)). None when there is no answer: the page then shows no
    market block at all. The questions are a fixed set, so an anonymous visitor cannot ask a new one."""
    import taxonomy
    field = _clean_key(field, DISCIPLINES, "engineering")
    spec = _clean_key(spec, specialisations(field), _FIRST_SPEC[field])
    try:
        status, d = fetch(*_programme_view(field, spec))
        if status != 200 or not d.get("entry_roles"):
            return None
        ids = {f: PROGRAMME_FOR[(f, k)] for f, k in _FIRST_SPEC.items()}
        st2, u = fetch(*_every_field_view())
    except Exception:  # noqa: BLE001  - a public page never fails on a slow index
        return None
    rows = {r["id"]: r for r in (u.get("programmes_rows") or [])} if st2 == 200 else {}
    tr, sk = d.get("trend") or {}, d["skills"]
    return {
        "as_of": str(d.get("as_of") or "")[:10], "programme": d["programme"]["name"],
        "wider": (d.get("widening") or {}).get("used") if (d.get("widening") or {}).get("widened") else None,
        "entry_roles": d["entry_roles"], "employers": d["employers_count"], "new_30d": d["new_30d"],
        "roles_with_skills": sk["roles_with_skills"],
        "skills": [{"skill": taxonomy.skill_label(x["skill"]), "share": x["share"]} for x in sk["top"][:8]] if sk.get("enough") else [],
        "trend": {"weeks": tr["weeks"], "values": tr["values"], "covers": tr.get("covers") or ""} if len(tr.get("values") or []) >= 6 else None,
        "market": [{"field": f, "label": DISCIPLINES[f][0] + ("" if DISCIPLINES[f][2][_FIRST_SPEC[f]][0] == DISCIPLINES[f][0] else ": " + DISCIPLINES[f][2][_FIRST_SPEC[f]][0]),
                    "entry_roles": rows[i]["entry_roles"], "employers": rows[i]["employers"], "new_30d": rows[i]["new_30d"]}
                   for f, i in ids.items() if rows.get(i, {}).get("entry_roles")],
    }


_FINE = "No change needed"


def _skill_gap(r: random.Random, field: str, spec: str) -> list[dict]:
    """Employers' ask vs the syllabus vs students' resumes, per skill, with the action it implies.

    demand: a made-up weight that only orders the sample; it is never shown (live() has the real one).
    taught: "taught", "elective" or "not taught" in the syllabus.
    resumes: share of the batch's imported resumes that list it.
    emerging: asked for more each month and in no course yet.
    """
    _label, core, new = DISCIPLINES[field][2][spec]
    rows = []
    for i, (skill, course) in enumerate(_pairs(core)):
        demand = round(r.uniform(30, 74) - i * 2)
        taught = "taught" if r.random() < 0.8 - 0.09 * i else ("elective" if r.random() < 0.4 else "not taught")
        base = {"taught": 0.75, "elective": 0.4, "not taught": 0.15}[taught]
        resumes = max(2, min(95, round(demand * base * r.uniform(0.6, 1.3))))
        if taught == "not taught" and demand >= 30:
            action, owner = f"Add to {course} or a lab", "hod"
        elif taught != "not taught" and resumes < demand * 0.6:
            action, owner = "Students learn it but do not show it", "placement"
        elif taught == "not taught":
            action, owner = "Point students to a free course", "placement"
        else:
            action, owner = _FINE, ""
        rows.append({"skill": skill, "course": course, "demand": demand, "taught": taught, "resumes": resumes,
                     "action": action, "owner": owner, "emerging": False})
    for skill, course in _pairs(new):
        rows.append({"skill": skill, "course": course, "demand": round(r.uniform(9, 24)), "taught": "not taught",
                     "resumes": round(r.uniform(1, 8)), "action": f"New ask: a short module under {course}",
                     "owner": "hod", "emerging": True})
    rows.sort(key=lambda d: -d["demand"])
    return rows


def _courses(gap: list) -> list[dict]:
    """Course by course: which asked skills it carries, and what would close its gap."""
    by: dict = {}
    for g in gap:
        by.setdefault(g["course"], []).append(g)
    out = []
    for course, rows in by.items():
        core = [g for g in rows if not g["emerging"]]
        missing = [g["skill"] for g in core if g["taught"] == "not taught"]
        unshown = [g["skill"] for g in core if g["taught"] != "not taught" and g["resumes"] < g["demand"] * 0.6]
        new = [g["skill"] for g in rows if g["emerging"]]
        covered = sum(1 for g in rows if g["taught"] != "not taught")
        steps = ([f"Add {', '.join(missing)}"] if missing else []) + \
                ([f"Assess {', '.join(unshown)} with a graded project"] if unshown else []) + \
                ([f"Pilot a module on {', '.join(new)}"] if new else [])
        out.append({"course": course, "skills": [g["skill"] for g in rows],
                    "covered": covered, "total": len(rows),
                    "change": "; ".join(steps) or "Keep as it is"})
    out.sort(key=lambda c: (c["covered"] / c["total"], c["course"]))
    return out


def _employers(r: random.Random, students: int) -> list[dict]:
    """Made-up employers for the placement office's list. No contact is suggested: the office types its own."""
    return [{"name": f"Sample employer {chr(65 + i)}", "open_roles": r.randint(2, 40), "city": r.choice(_CITIES[:-1]),
             "level": r.choice(("Internships", "Graduate roles", "1 to 3 years")),
             "fit": r.choice(("High", "Medium", "Medium", "Low"))} for i in range(min(8, 4 + students // 100))]


def _split(total: int, keys, weights) -> list[dict]:
    s = sum(weights) or 1
    parts = [int(total * w / s) for w in weights]
    parts[0] += total - sum(parts)
    return sorted(({"category": k, "applications": v} for k, v in zip(keys, parts)),
                  key=lambda d: -d["applications"])


# --- pilot requests -------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS campus_pilot_requests (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    college     TEXT NOT NULL,
    phone       TEXT NOT NULL,
    email       TEXT,
    role        TEXT,
    batch       INTEGER,
    degree      TEXT,
    branch      TEXT,
    students    INTEGER,
    note        TEXT,
    utm_source  TEXT,
    status      TEXT NOT NULL DEFAULT 'new',
    times       INTEGER NOT NULL DEFAULT 1,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_campus_pilot_requests_created ON campus_pilot_requests (created_at DESC);
ALTER TABLE campus_pilot_requests ADD COLUMN IF NOT EXISTS field TEXT;
ALTER TABLE campus_pilot_requests ADD COLUMN IF NOT EXISTS specialisation TEXT;
"""

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[a-z]{2,24}$", re.I)


def _text(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def normalise_request(body: dict) -> tuple[dict, list]:
    """(clean request, errors). Errors name the field so the form can say which one."""
    body = body if isinstance(body, dict) else {}
    out = {
        "name": _text(body.get("name"), 120),
        "college": _text(body.get("college"), 200),
        "phone": _text(body.get("phone"), 32),
        "email": _text(body.get("email"), 254).lower(),
        "role": _text(body.get("role"), 80),
        "note": _text(body.get("note"), 600),
        "utm_source": _text(body.get("utm_source"), 64),
    }
    errors = []
    if len(out["name"]) < 2:
        errors.append("name")
    if len(out["college"]) < 2:
        errors.append("college")
    digits = re.sub(r"\D", "", out["phone"])
    if not (7 <= len(digits) <= 15) or re.search(r"[^\d+\-() .]", out["phone"]):
        errors.append("phone")
    if out["email"] and not _EMAIL.match(out["email"]):
        errors.append("email")
    out["batch"] = clean_batch(body.get("batch")) if body.get("batch") else None
    out["degree"] = _clean_key(body.get("degree"), DEGREES, "") or None
    out["branch"] = _clean_key(body.get("branch"), BRANCHES, "") or None
    out["students"] = clean_students(body.get("students"), 1, 100000) if body.get("students") else None
    out["field"] = _clean_key(body.get("field"), DISCIPLINES, "") or None
    out["spec"] = _clean_key(body.get("spec"), specialisations(out["field"]), "") or None if out["field"] else None
    return out, errors


def record_request(conn, req: dict) -> dict:
    """Store a request. The same phone and college again within a day bumps `times` instead of
    adding a row, so a double click is one lead."""
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE campus_pilot_requests SET times = times + 1, updated_at = NOW(),
                   note = COALESCE(NULLIF(%s, ''), note), students = COALESCE(%s, students)
             WHERE phone = %s AND lower(college) = lower(%s) AND created_at > NOW() - INTERVAL '1 day'
         RETURNING id
        """, (req["note"], req["students"], req["phone"], req["college"]))
        row = cur.fetchone()
        if row:
            conn.commit()
            return {"id": row[0], "repeat": True}
        cur.execute("""
            INSERT INTO campus_pilot_requests (name, college, phone, email, role, batch, degree, branch,
                                               students, note, utm_source, field, specialisation)
            VALUES (%s, %s, %s, NULLIF(%s, ''), NULLIF(%s, ''), %s, %s, %s, %s, NULLIF(%s, ''), NULLIF(%s, ''), %s, %s)
            RETURNING id
        """, (req["name"], req["college"], req["phone"], req["email"], req["role"], req["batch"],
              req["degree"], req["branch"], req["students"], req["note"], req["utm_source"],
              req.get("field"), req.get("spec")))
        rid = cur.fetchone()[0]
    conn.commit()
    return {"id": rid, "repeat": False}


def admin_list(conn, limit: int = 200) -> dict:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, name, college, phone, email, role, batch, degree, branch, students, note,
                   utm_source, status, times, created_at, field, specialisation
              FROM campus_pilot_requests ORDER BY created_at DESC LIMIT %s
        """, (max(1, min(1000, int(limit))),))
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:
        r["created_at"] = r["created_at"].isoformat() if r["created_at"] else None
    return {"requests": rows, "count": len(rows)}


# --- the page -------------------------------------------------------------------------------

TITLE = "Campus: cohort skill-gap telemetry and live employer demand"
DESCRIPTION = ("For placement heads, HoDs and campus leadership: which skills employers ask for this week, what "
               "your syllabus teaches, what your students' resumes show, and the roles each batch can apply to now.")

_VIEWS = (("placement", "Placement head"), ("hod", "HoD or dean"), ("provost", "Provost or VC"))


def _options(d: dict, chosen: str) -> str:
    return "".join(f'<option value="{k}"{" selected" if k == chosen else ""}>{v}</option>' for k, v in d.items())


def page_body() -> str:
    import json
    try:
        import public_numbers
        boards = public_numbers.boards_phrase()
    except Exception:   # pragma: no cover - the module ships with the dashboard
        boards = "thousands of employer boards"
    y = datetime.date.today().year
    years = "".join(f'<option value="{v}"{" selected" if v == y + 1 else ""}>{v}</option>'
                    for v in range(y - 1, y + 4))
    first = json.dumps(sample()).replace("</", "<\\/")
    tree = json.dumps({f: specialisations(f) for f in DISCIPLINES}).replace("</", "<\\/")
    pills = "".join(f'<button type="button" class="cp-pill" data-cpview="{k}" aria-pressed="{str(k == "hod").lower()}">{v}</button>'
                    for k, v in _VIEWS)
    fields = _options({f: v[0] for f, v in DISCIPLINES.items()}, "engineering")
    return f"""
<section class="cp-hero">
<div class="cp-hero-copy">
<p class="cp-kicker">For universities and colleges</p>
<h1>Close the gap between what you teach and who is hiring.</h1>
<p class="cp-lede">Live employer demand from {boards}, set against your syllabus and your students' resumes.
A view each for the placement head, the HoD and leadership.</p>
<div class="cp-cta"><a class="cp-btn" href="#pilot">Start a 15-day pilot</a><a class="cp-btn cp-ghost" href="#cpDash">See a sample</a></div>
</div>
<ul class="cp-proof">
<li><b>Skill gap, three ways</b><span>Employers' ask, your syllabus, your students' resumes.</span></li>
<li><b>Eligible roles only</b><span>Batch year, degree and branch. No CGPA or backlog filter.</span></li>
<li><b>One list to call from</b><span>Employers hiring your fields, with a stage for each.</span></li>
</ul>
</section>

<section class="cp-try" aria-labelledby="cpTryH">
<h2 id="cpTryH" class="cp-vh">Choose a programme</h2>
<form id="cpDemo" class="cp-row">
<label>Discipline<select name="field">{fields}</select></label>
<label>Specialisation<select name="spec">{_options(specialisations("engineering"), "cse")}</select></label>
<label>Graduating year<select name="batch">{years}</select></label>
<label>Students<input name="students" type="number" min="10" max="1000" value="120" inputmode="numeric"></label>
<span class="cp-busy" id="cpBusy" role="status"></span>
</form>
</section>

<section id="cpLive" class="cp-live" aria-labelledby="cpLiveH" hidden>
<div class="cp-dash-top"><h2 id="cpLiveH">Live market</h2><span class="cp-asof" id="cpAsof"></span></div>
<div class="cp-stats cp-stats3" id="cpLiveStats"></div>
<div class="cp-grid">
<div class="cp-card"><h3>What entry-level roles ask for</h3><div id="cpLiveSkills"></div></div>
<div class="cp-card"><h3 id="cpTrendH">New entry-level roles per week</h3><div id="cpTrend" class="cp-trend"></div></div>
</div>
</section>

<section id="cpDash" class="cp-dash" data-view="hod">
<div class="cp-dash-top">
<h2 id="cpDashH">Sample</h2>
<div class="cp-pills" role="group" aria-label="View as">{pills}</div>
</div>
<p class="cp-ribbon" role="note" data-for="placement hod"><b>Sample data.</b> Made up to show the layout, including every employer. In a pilot it comes from your syllabus and your own students.</p>

<div data-for="placement">
<div class="cp-stats cp-stats3" id="cpStats"></div>
<div class="cp-grid">
<div class="cp-card cp-span2"><h3>Employers to approach</h3>
<p class="cp-small">Edit the stage, add your own. This sample stays in your browser.</p>
<div class="cp-tw"><table class="cp-table cp-stack cp-crm"><thead><tr><th>Employer</th><th>Hiring</th><th>Fit</th><th>Stage</th><th><span class="cp-vh">Remove</span></th></tr></thead><tbody id="cpCrm"></tbody></table></div>
<form id="cpAdd" class="cp-add"><input name="name" placeholder="Employer" aria-label="Employer" required maxlength="80"><button type="submit" class="cp-btn cp-ghost">Add employer</button></form></div>
<div class="cp-card"><h3>Applications by role type</h3><div id="cpCats"></div></div>
<div class="cp-card"><h3>Monday email to the placement cell</h3><p class="cp-subj" id="cpSubj"></p><p id="cpBody"></p></div>
</div>
</div>

<div data-for="hod">
<div class="cp-stats" id="cpHodStats"></div>
<div class="cp-grid">
<div class="cp-card cp-span2"><h3>Syllabus against resumes</h3>
<div class="cp-legend"><span class="k-r">Resumes showing it</span></div>
<div id="cpGap" class="cp-gap"></div></div>
<div class="cp-card cp-span2"><h3>Course by course</h3>
<p class="cp-small">Weakest coverage first.</p>
<div class="cp-tw"><table class="cp-table cp-stack cp-courses"><thead><tr><th>Course</th><th>Covered</th><th>What to change</th></tr></thead><tbody id="cpCourses"></tbody></table></div></div>
</div>
</div>

<div data-for="provost">
<div class="cp-card"><h3>Entry-level market by discipline</h3>
<p class="cp-small"><span id="cpMarketAsof"></span> India. One programme stands for each discipline. Choose a row to open it.</p>
<div class="cp-tw"><table class="cp-table cp-stack cp-market"><thead><tr><th>Discipline</th><th>Entry roles</th><th>Employers</th><th>New in 30 days</th></tr></thead><tbody id="cpMarket"></tbody></table></div></div>
</div>
</section>

<section class="cp-how">
<div><h2>The 15-day pilot</h2>
<ol>
<li><b>One batch, up to {PILOT_MAX_STUDENTS} students.</b> One invite link to forward.</li>
<li><b>Upload the syllabus once.</b> Students import their resumes when they join.</li>
<li><b>Every Monday:</b> the gap report, open entry-level roles per branch, and an email to the placement cell.</li>
<li><b>On day 15</b> you decide on an annual licence. Students keep their free accounts either way.</li>
</ol></div>
<div><h2>Privacy</h2>
<p>The college sees batch-level numbers only, never a student by name, and no count under five.
Students pay nothing during the pilot. We never sell student data.</p></div>
</section>

<section id="pilot" class="cp-pilot" aria-labelledby="cpPilotH">
<h2 id="cpPilotH">Start a 15-day pilot</h2>
<p>We call within one working day. No payment on this page.</p>
<form id="cpPilot" class="cp-form" novalidate>
<label>Your name<input name="name" autocomplete="name" required maxlength="120"></label>
<label>College or university<input name="college" autocomplete="organization" required maxlength="200"></label>
<label>Contact number<input name="phone" type="tel" autocomplete="tel" required maxlength="32"></label>
<label>Email (optional)<input name="email" type="email" autocomplete="email" maxlength="254"></label>
<label>Your role (optional)<input name="role" maxlength="80" placeholder="Placement head, HoD, dean"></label>
<label class="cp-wide">Anything we should know (optional)<textarea name="note" maxlength="600" rows="3"></textarea></label>
<input type="text" name="_honey" tabindex="-1" autocomplete="off" class="cp-honey" aria-hidden="true">
<button type="submit" class="cp-btn">Start a 15-day pilot</button>
<p id="cpPilotStatus" class="cp-status" role="status"></p>
</form>
</section>
<script>window.CP_FIRST={first};window.CP_TREE={tree};window.CP_STAGES={json.dumps(list(STAGES))};{PAGE_JS}</script>
"""


PAGE_CSS = """
.cp-hero,.cp-try,.cp-dash,.cp-how,.cp-pilot{max-width:1200px;margin:0 auto;padding:0 24px;scroll-margin-top:84px}
.cp-hero{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:40px;align-items:center;padding-top:56px;padding-bottom:28px}
.cp-kicker{font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:var(--fs-12,12px);color:var(--link);margin:0 0 10px}
.cp-hero h1{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(32px,4.4vw,56px);line-height:1.04;letter-spacing:-.02em;margin:0 0 16px;max-width:15em}
.cp-lede{font-size:var(--fs-18,18px);line-height:1.5;margin:0 0 24px;max-width:40em}
.cp-cta{display:flex;flex-wrap:wrap;gap:12px}
.cp-proof{list-style:none;margin:0;padding:0;display:grid;gap:12px}
.cp-proof li{border:1.5px solid var(--line);border-radius:14px;padding:14px 16px;background:var(--surface)}
.cp-proof b{display:block;font-size:var(--fs-16,16px)}
.cp-proof span{font-size:var(--fs-14,14px);color:var(--muted)}
.cp-vh{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.cp-try{padding-top:8px}
.cp-row{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;padding:14px 16px;border:1.5px solid var(--line);border-radius:14px;background:var(--surface-2)}
.cp-row label,.cp-form label{display:flex;flex-direction:column;gap:4px;font-size:var(--fs-13,13px);font-weight:600}
.cp-row select,.cp-row input,.cp-form input,.cp-form textarea{font:inherit;font-weight:400;padding:9px 10px;border:1.5px solid var(--line);
  border-radius:10px;background:var(--surface);color:var(--text);min-width:0}
.cp-row input{width:7em}
.cp-btn{display:inline-flex;align-items:center;font:inherit;font-weight:700;padding:11px 20px;border-radius:999px;border:1.5px solid var(--line);
  background:var(--lime);color:#14110F;cursor:pointer;text-decoration:none}
.cp-btn.cp-ghost{background:transparent;color:var(--text)}
.cp-btn:disabled{opacity:.6;cursor:wait}
.cp-small{font-size:var(--fs-13,13px);color:var(--muted);margin:0 0 10px}
.cp-dash-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin:32px 0 8px}
.cp-dash h2,.cp-how h2,.cp-pilot h2{font-family:'Bricolage Grotesque',sans-serif;font-size:24px;margin:0}
.cp-how h2,.cp-pilot h2{margin:0 0 12px}
.cp-pills{display:inline-flex;border:1.5px solid var(--line);border-radius:999px;padding:3px;background:var(--surface)}
.cp-pill{font:inherit;font-size:var(--fs-14,14px);font-weight:600;border:0;background:none;color:var(--text);padding:7px 14px;border-radius:999px;cursor:pointer}
.cp-pill[aria-pressed=true]{background:var(--text);color:var(--bg,#fff)}
.cp-ribbon{margin:0 0 14px;padding:8px 12px;border-radius:10px;border:1.5px dashed var(--line);background:var(--surface-2);font-size:var(--fs-14,14px)}
.cp-stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}
.cp-stat,.cp-card{border:1.5px solid var(--line);border-radius:14px;background:var(--surface);padding:16px}
.cp-stat b{display:block;font-size:28px;font-family:'Bricolage Grotesque',sans-serif;line-height:1.1}
.cp-stat span{font-size:var(--fs-13,13px);color:var(--muted)}
.cp-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin-top:12px}
.cp-card{min-width:0}
.cp-span2{grid-column:1/-1}
.cp-dash[data-view=hod] [data-for]:not([data-for~=hod]),
.cp-dash[data-view=provost] [data-for]:not([data-for~=provost]),
.cp-dash[data-view=placement] [data-for]:not([data-for~=placement]){display:none}
.cp-busy{font-size:var(--fs-13,13px);color:var(--muted);align-self:center;min-width:6em}
.cp-narrow{margin:0 0 12px}
.cp-g.new .cp-sk::after{content:"New, not taught yet";display:block;width:max-content;margin-top:3px;font-size:var(--fs-12,12px);font-weight:700;padding:1px 8px;border-radius:999px;background:var(--violet);color:#fff}
.cp-try .cp-row,.cp-dash .cp-row{display:flex}
.cp-table.cp-crm,.cp-table.cp-courses,.cp-table.cp-market{table-layout:auto}
.cp-stats3{grid-template-columns:repeat(3,minmax(0,1fr))}
.cp-live{max-width:1200px;margin:0 auto;padding:0 24px;scroll-margin-top:84px}
.cp-live h2{font-family:'Bricolage Grotesque',sans-serif;font-size:24px;margin:0}
.cp-asof{font-size:var(--fs-13,13px);color:var(--muted)}
.cp-table.cp-crm th,.cp-table.cp-crm td,.cp-table.cp-courses th,.cp-table.cp-courses td,.cp-table.cp-market th,.cp-table.cp-market td{width:auto;vertical-align:top}
.cp-table.cp-crm th:first-child,.cp-table.cp-crm td:first-child,.cp-table.cp-courses th:first-child,.cp-table.cp-courses td:first-child{width:34%;min-width:12em}
.cp-table.cp-courses td:last-child,.cp-table.cp-courses th:last-child{width:34%}
.cp-stat b span{font-size:inherit;color:inherit}
.cp-crm select,.cp-add input{font:inherit;font-size:var(--fs-13,13px);padding:7px 9px;border:1.5px solid var(--line);border-radius:10px;background:var(--surface);color:var(--text);min-width:0}
.cp-x{font:inherit;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--text);min-width:32px;min-height:32px;cursor:pointer}
.cp-add{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;margin-top:10px}
.cp-market tr{cursor:pointer}.cp-market tr[aria-current=true] td{background:var(--surface-2);font-weight:700}
.cp-market button{font:inherit;font-weight:inherit;border:0;background:none;color:inherit;padding:0;text-align:left;cursor:pointer;text-decoration:underline}
.cp-trend svg{display:block;width:100%;height:auto;max-height:220px}
.cp-trend text{font-size:12px;fill:var(--muted)}
.cp-card h3{font-size:var(--fs-16,16px);margin:0 0 12px}
.cp-legend{display:flex;flex-wrap:wrap;gap:14px;font-size:var(--fs-13,13px);margin:-4px 0 10px}
.cp-legend span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.cp-legend .k-d::before{background:var(--violet)}.cp-legend .k-r::before{background:var(--lime);border:1px solid var(--line)}
.cp-legend .k-t::before{background:var(--surface-2);border:1px solid var(--line)}
.cp-gap{display:grid;gap:10px}
.cp-g{display:grid;grid-template-columns:minmax(0,16em) minmax(0,1fr) 7em minmax(0,19em);gap:4px 14px;align-items:center;font-size:var(--fs-14,14px)}
.cp-g .cp-sk{font-weight:600}
.cp-g .bars{display:grid;gap:3px}
.cp-g .bars i{display:block;height:9px;border-radius:4px}
.cp-g .bars .d{background:var(--violet)}.cp-g .bars .r{background:var(--lime);border:1px solid var(--line)}
.cp-g .tg{font-size:var(--fs-12,12px);font-weight:700;padding:2px 8px;border-radius:999px;border:1px solid var(--line);justify-self:start;background:var(--surface-2)}
.cp-g .tg.no{background:#FDE2E2;color:#7A1C1C;border-color:#F3B4B4}
.cp-g .act{font-size:var(--fs-13,13px)}
.cp-g .act b{display:block}
.cp-g .act span{color:var(--muted)}
.cp-bar{display:grid;grid-template-columns:minmax(0,1fr) 3.6em;gap:4px 8px;align-items:center;font-size:var(--fs-14,14px);margin:0 0 9px}
.cp-bar i{grid-column:1/-1;display:block;height:8px;border-radius:4px;background:var(--violet)}
.cp-tw{position:relative;overflow-x:auto;max-width:100%}
.cp-table{width:100%;min-width:0;border-collapse:collapse;font-size:var(--fs-14,14px);table-layout:fixed;color:var(--text)}
.cp-table th,.cp-table td{text-align:left;padding:7px 6px;border-bottom:1px solid var(--line);white-space:normal;min-width:0}
.cp-table th+th,.cp-table td+td{width:6.5em}
.cp-table th{font-size:var(--fs-12,12px);text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.cp-table td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
.cp-gapnote{display:block;font-size:var(--fs-13,13px);color:var(--muted)}
.cp-subj{font-weight:700;margin:0 0 6px}
.cp-how{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:40px;padding-top:44px}
.cp-how ol{padding-left:20px;line-height:1.55;margin:0}
.cp-how li{margin:0 0 8px}
.cp-pilot{padding-top:36px;padding-bottom:72px}
.cp-form{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.cp-form .cp-wide{grid-column:1/-1}
.cp-form .cp-btn{justify-self:start}
.cp-status{grid-column:1/-1;margin:0;font-size:var(--fs-14,14px)}
.cp-honey{position:absolute;left:-9999px;width:1px;height:1px;opacity:0}
@media (max-width:900px){
  .cp-hero,.cp-how{grid-template-columns:minmax(0,1fr);gap:24px}
  .cp-hero{padding-top:32px}
  .cp-stats{grid-template-columns:repeat(2,minmax(0,1fr))}
  .cp-grid,.cp-form{grid-template-columns:minmax(0,1fr)}
  .cp-g{grid-template-columns:minmax(0,1fr) 6.5em}
  .cp-g .bars,.cp-g .act{grid-column:1/-1}
  .cp-add{grid-template-columns:1fr}
  .cp-hero,.cp-try,.cp-live,.cp-dash,.cp-how,.cp-pilot{padding:0 16px}
  .cp-hero{padding-top:28px}
}
/* A phone reads a table row as a small block, every column labelled and none off screen. */
@media (max-width:620px){
  .cp-stats3{grid-template-columns:repeat(3,minmax(0,1fr))}.cp-stats3 .cp-stat{padding:12px 10px}.cp-stats3 .cp-stat b{font-size:22px}
  .cp-stack thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
  .cp-stack,.cp-stack tbody,.cp-stack tr,.cp-stack td{display:block;width:auto!important}
  .cp-stack tr{padding:10px 0;border-bottom:1px solid var(--line)}
  .cp-stack td{border:0;padding:2px 0;min-width:0!important}
  .cp-stack td[data-l]{display:grid;grid-template-columns:8em minmax(0,1fr);gap:8px}
  .cp-stack td[data-l]::before{content:attr(data-l);color:var(--muted);font-size:var(--fs-13,13px)}
}
@media (max-width:480px){.cp-pills{display:flex;width:100%}.cp-pill{flex:1;padding:7px 6px;font-size:var(--fs-13,13px)}}
"""

PAGE_JS = r"""
(function(){
  function $(id){return document.getElementById(id);}
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function n(v){return Number(v).toLocaleString('en-IN');}
  function cap(s){s=String(s);return s.charAt(0).toUpperCase()+s.slice(1);}
  var last=null, liveNow=null;
  function bars(rows,key,val,unit){
    var max=Math.max.apply(null,rows.map(function(r){return r[val];}))||1;
    return rows.map(function(r){return '<div class="cp-bar"><span>'+esc(cap(r[key]))+'</span><b>'+n(r[val])+(unit||'')+'</b><i style="width:'+Math.max(3,Math.round(100*r[val]/max))+'%"></i></div>';}).join('');
  }
  function stats(id,list){$(id).innerHTML=list.map(function(s){return '<div class="cp-stat"><b>'+s[0]+'</b><span>'+esc(s[1])+'</span></div>';}).join('');}

  // The outreach list: the sample employers plus whatever the visitor adds, kept in their browser.
  function crmKey(){return 'cp.crm.'+last.field+'.'+last.spec;}
  function crmState(){try{return JSON.parse(localStorage.getItem(crmKey()))||{};}catch(_){return {};}}
  function crmSave(s){try{localStorage.setItem(crmKey(),JSON.stringify(s));}catch(_){}}
  function crmRows(){
    var s=crmState(), own=s.own||[], gone=s.gone||[], stage=s.stage||{};
    return own.concat(last.employers).filter(function(e){return gone.indexOf(e.name)<0;})
      .map(function(e){return Object.assign({},e,{stage:stage[e.name]||window.CP_STAGES[0]});});
  }
  function crm(){
    $('cpCrm').innerHTML=crmRows().map(function(e){
      return '<tr><td><b>'+esc(e.name)+'</b>'+(e.open_roles?'':'<span class="cp-gapnote">Added by you</span>')+'</td>'+
        '<td data-l="Hiring">'+(e.open_roles?'<span>'+n(e.open_roles)+' roles<span class="cp-gapnote">'+esc(e.level)+', '+esc(e.city)+'</span></span>':'-')+'</td>'+
        '<td data-l="Fit">'+esc(e.fit||'-')+'</td>'+
        '<td data-l="Stage"><select data-stage="'+esc(e.name)+'" aria-label="Stage for '+esc(e.name)+'">'+window.CP_STAGES.map(function(x){return '<option'+(x===e.stage?' selected':'')+'>'+esc(x)+'</option>';}).join('')+'</select></td>'+
        '<td><button type="button" class="cp-x" data-drop="'+esc(e.name)+'" aria-label="Remove '+esc(e.name)+'">&times;</button></td></tr>';
    }).join('')||'<tr><td colspan="5">No employers. Add one below.</td></tr>';
  }

  // Market numbers are live or absent: with no answer the block, and the leadership view, stay hidden.
  function day(iso){var m=/^(\d{4})-(\d{2})-(\d{2})/.exec(iso||'');return m?(+m[3])+' '+['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][+m[2]-1]+' '+m[1]:'';}
  function trend(){
    var t=liveNow&&liveNow.trend, card=$('cpTrend').parentNode; card.hidden=!t; card.previousElementSibling.classList.toggle('cp-span2',!t); if(!t) return;
    var v=t.values, mx=Math.max.apply(null,v)||1, W=Math.max(300,$('cpTrend').clientWidth||520), H=200, pad=28;
    var pts=v.map(function(y,i){return [pad+i*(W-2*pad)/(v.length-1), H-pad-(H-2*pad)*y/mx];});
    $('cpTrend').innerHTML='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="New roles per week went from '+v[0]+' to '+v[v.length-1]+'">'+
      '<polyline fill="none" stroke="var(--violet)" stroke-width="3" points="'+pts.map(function(p){return p.join(',');}).join(' ')+'"/>'+
      pts.map(function(p,i){return '<circle cx="'+p[0]+'" cy="'+p[1]+'" r="3.5" fill="var(--violet)"><title>Week of '+day(t.weeks[i])+': '+n(v[i])+'</title></circle>';}).join('')+
      '<text x="'+pad+'" y="'+(H-6)+'">'+day(t.weeks[0])+': '+n(v[0])+'</text><text x="'+(W-pad)+'" y="'+(H-6)+'" text-anchor="end">'+day(t.weeks[v.length-1])+': '+n(v[v.length-1])+'</text></svg>'+
      '<p class="cp-small">'+esc(t.covers)+'. First seen by us that week; boards new to us are left out.</p>';
  }
  function showLive(L){
    liveNow=L; $('cpLive').hidden=!L;
    var pill=document.querySelector('[data-cpview=provost]'), has=!!(L&&L.market.length); pill.hidden=!has;
    if(!has&&dash.getAttribute('data-view')==='provost') setView('hod');
    if(!L) return;
    $('cpLiveH').textContent='Live market: '+L.programme;
    $('cpAsof').textContent='India, '+day(L.as_of)+(L.wider?'. Too few roles in this field, so counted on its wider field.':'');
    stats('cpLiveStats',[[n(L.entry_roles),'entry-level roles open'],[n(L.employers),'employers hiring'],[n(L.new_30d),'new in 30 days']]);
    $('cpLiveSkills').innerHTML=L.skills.length?bars(L.skills.map(function(x){return {k:x.skill,v:Math.round(100*x.share)};}),'k','v','%')+'<p class="cp-small">Share of these roles.</p>':'<p class="cp-small">Only '+n(L.roles_with_skills)+' of these roles name a skill, too few to rank.</p>';
    trend();
    $('cpMarketAsof').textContent='Live, '+day(L.as_of)+'.';
    $('cpMarket').innerHTML=L.market.map(function(m){
      return '<tr data-field="'+m.field+'"'+(last&&m.field===last.field?' aria-current="true"':'')+'><td><button type="button">'+esc(m.label)+'</button></td><td class="n" data-l="Entry roles">'+n(m.entry_roles)+'</td><td class="n" data-l="Employers">'+n(m.employers)+'</td><td class="n" data-l="New in 30 days">'+n(m.new_30d)+'</td></tr>';
    }).join('');
  }

  function render(d){
    last=d;
    $('cpDashH').textContent='Your college: '+d.label;
    stats('cpStats',[[d.joined+' of '+d.students,'students joined'],[n(d.active),'active this week'],[n(d.applications),'applications this week']]);
    var missing=d.skill_gap.filter(function(g){return !g.emerging&&g.taught==='not taught';}).length;
    var fresh=d.skill_gap.filter(function(g){return g.emerging;}).length;
    var taught=d.skill_gap.filter(function(g){return g.taught!=='not taught';}).length;
    stats('cpHodStats',[[d.courses.length,'courses checked'],[taught+' of '+d.skill_gap.length,'asked skills taught'],
      [missing,'asked skills missing'],[fresh,'new asks in no course']]);
    $('cpGap').innerHTML=d.skill_gap.map(function(g){
      return '<div class="cp-g'+(g.emerging?' new':'')+'"><span class="cp-sk">'+esc(g.skill)+'</span>'+
        '<span class="bars" title="'+g.resumes+'% of resumes show it"><i class="r" style="width:'+Math.max(2,g.resumes)+'%"></i></span>'+
        '<span class="tg'+(g.taught==='not taught'?' no':'')+'">'+esc(cap(g.taught))+'</span>'+
        '<span class="act"><b>'+esc(g.action)+'</b></span></div>';
    }).join('');
    $('cpCourses').innerHTML=d.courses.map(function(c){
      return '<tr><td><b>'+esc(c.course)+'</b><span class="cp-gapnote">'+esc(c.skills.join(', '))+'</span></td><td class="n" data-l="Covered">'+c.covered+' of '+c.total+'</td><td data-l="Change">'+esc(c.change)+'</td></tr>';
    }).join('');
    $('cpCats').innerHTML=bars(d.by_category,'category','applications');
    $('cpSubj').textContent='Subject: '+d.email.subject;
    $('cpBody').textContent=d.email.body;
    crm();
  }
  var dash=$('cpDash'), demo=$('cpDemo'), timer=null, asked=0;
  function setView(v){
    dash.setAttribute('data-view',v);
    [].forEach.call(document.querySelectorAll('[data-cpview]'),function(x){x.setAttribute('aria-pressed',String(x.getAttribute('data-cpview')===v));});
  }
  function getLive(again){
    var q='field='+encodeURIComponent(demo.elements.field.value)+'&spec='+encodeURIComponent(demo.elements.spec.value), mine=getLive.n=(getLive.n||0)+1;
    fetch('/api/campus/live?'+q,{headers:{'Accept':'application/json'}}).then(function(r){return r.ok?r.json():{};})
      .then(function(d){if(mine!==getLive.n) return; showLive(d.live||null);
        // Figures nobody has asked for today are made while the page waits: ask twice more, then leave the block out.
        if(!d.live && (again|0)<2) setTimeout(function(){if(mine===getLive.n) getLive((again|0)+1);}, 6000);}).catch(function(){if(mine===getLive.n) showLive(null);});
  }
  if(window.CP_FIRST) render(window.CP_FIRST);
  if(demo){showLive(null); getLive();}
  // Every choice applies itself; there is no button to press.
  function refresh(wait){
    clearTimeout(timer);
    timer=setTimeout(function(){
      var mine=++asked, q=new URLSearchParams(new FormData(demo)).toString();
      $('cpBusy').textContent='Updating';
      fetch('/api/campus/sample?'+q,{headers:{'Accept':'application/json'}}).then(function(r){return r.json();})
        .then(function(d){if(mine!==asked) return; render(d); $('cpBusy').textContent='';})
        .catch(function(){if(mine===asked) $('cpBusy').textContent='Could not update';});
    }, wait||0);
  }
  function specs(){
    var f=demo.elements.field.value, list=window.CP_TREE[f]||{};
    demo.elements.spec.innerHTML=Object.keys(list).map(function(k){return '<option value="'+k+'">'+esc(list[k])+'</option>';}).join('');
  }
  if(demo){
    demo.addEventListener('submit',function(e){e.preventDefault(); refresh();});
    document.addEventListener('change',function(e){
      var t=e.target; if(t.form!==demo) return;
      if(t.name==='field') specs();
      if(t.name==='field'||t.name==='spec') getLive();
      refresh();
    });
    demo.elements.students.addEventListener('input',function(){refresh(400);});
  }
  document.addEventListener('click',function(e){
    var b=e.target.closest('[data-cpview]');
    if(b){setView(b.getAttribute('data-cpview')); return;}
    var row=e.target.closest('#cpMarket tr[data-field]');
    if(row){demo.elements.field.value=row.getAttribute('data-field'); specs(); getLive(); refresh(); $('cpLive').scrollIntoView({block:'start'}); return;}
    var drop=e.target.closest('[data-drop]');
    if(drop){var s=crmState(), name=drop.getAttribute('data-drop'); s.gone=(s.gone||[]).concat(name); s.own=(s.own||[]).filter(function(x){return x.name!==name;}); crmSave(s); crm();}
  });
  document.addEventListener('change',function(e){
    var sel=e.target.closest('[data-stage]'); if(!sel) return;
    var s=crmState(); s.stage=s.stage||{}; s.stage[sel.getAttribute('data-stage')]=sel.value; crmSave(s);
  });
  var add=$('cpAdd');
  if(add) add.addEventListener('submit',function(e){
    e.preventDefault();
    var name=add.elements.name.value.trim(); if(!name){add.elements.name.focus(); return;}
    var s=crmState();
    s.own=[{name:name}].concat((s.own||[]).filter(function(x){return x.name!==name;}));
    s.gone=(s.gone||[]).filter(function(x){return x!==name;}); crmSave(s); add.reset(); crm();
  });
  var f=$('cpPilot');
  if(f) f.addEventListener('submit',function(e){
    e.preventDefault();
    if(f.elements._honey.value) return;
    var st=$('cpPilotStatus'), btn=f.querySelector('button[type=submit]');
    var body={}; new FormData(f).forEach(function(v,k){if(k!=='_honey') body[k]=v;});
    if(last){body.batch=last.batch;body.field=last.field;body.spec=last.spec;body.students=last.students;}
    try{var u=new URLSearchParams(location.search).get('utm_source'); if(u) body.utm_source=u;}catch(_){}
    btn.disabled=true; st.textContent='Sending...';
    fetch('/api/campus/pilot-request',{method:'POST',headers:{'Content-Type':'application/json','Accept':'application/json'},body:JSON.stringify(body)})
      .then(function(r){return r.json().then(function(j){return {ok:r.ok,j:j};});})
      .then(function(x){
        if(x.ok){f.reset(); st.textContent='Thank you. We will call within one working day.'; return;}
        var bad=(x.j&&x.j.fields)||[]; var names={name:'your name',college:'the college',phone:'a contact number',email:'the email'};
        st.textContent=bad.length?('Please check '+bad.map(function(k){return names[k]||k;}).join(', ')+'.'):'That did not send. Please email hello@guaqai.me instead.';
      })
      .catch(function(){st.textContent='That did not send. Please email hello@guaqai.me instead.';})
      .then(function(){btn.disabled=false;});
  });
})();
"""
