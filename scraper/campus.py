"""Campus pilot kit (BL-22): the /campus demo page and pilot requests.

A placement officer types a batch ("2027, B.Tech, CSE, 120 students") and sees the dashboard
their team would get, filled with SAMPLE numbers. "Start a 90-day pilot" stores a request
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

PILOT_DAYS = 90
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

LEVELS = {"all": "All levels", "diploma": "Diploma", "ug": "Undergraduate", "pg": "Postgraduate", "phd": "Doctorate"}
GEOS = {"india": "All India", "bengaluru": "Bengaluru", "delhi": "Delhi NCR", "mumbai": "Mumbai",
        "hyderabad": "Hyderabad", "pune": "Pune", "chennai": "Chennai", "abroad": "Outside India"}
STAGES = ("To contact", "Contacted", "Meeting booked", "Visiting campus", "Not this year")

# Sample shape only: these make the demo look like a real institution; none is shown as a fact.
_LEVEL_SHARE = {"all": 1.0, "diploma": .2, "ug": .62, "pg": .28, "phd": .05}
_GEO_SHARE = {"india": 1.0, "bengaluru": .24, "delhi": .2, "mumbai": .15, "hyderabad": .13, "pune": .1,
              "chennai": .09, "abroad": .35}
_ROLE_RANGE = {"engineering": (600, 1400), "medicine": (120, 300), "nursing": (180, 420), "health": (100, 320),
               "management": (350, 700), "commerce": (300, 620), "hospitality": (140, 360),
               "architecture": (60, 180), "physical_sci": (70, 220), "humanities": (80, 240),
               "media": (90, 260), "design": (120, 320), "law": (70, 190)}
# Why a role in the batch's field was not open to them. Never CGPA or backlogs (rule 2).
_REASONS = (
    "asks for a higher degree",
    "asks for 2 or more years of experience",
    "asks for a different specialisation",
    "graduating year outside the posting's range",
    "needs work authorisation in another country",
)
_ROLE_TYPES = ("Graduate roles", "Internships", "Junior roles", "Apprenticeships")
_PREP_STEPS = ("{}: build one small project that uses it and publish it",
               "{}: finish a free course and keep the certificate",
               "{}: use it on a coursework task and write up what you did")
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


def sample(batch=None, field=None, spec=None, students=None, level=None, geo=None) -> dict:
    """A sample dashboard. Deterministic per input so a refresh shows the same numbers."""
    batch = clean_batch(batch)
    field = _clean_key(field, DISCIPLINES, "engineering")
    specs = specialisations(field)
    spec = _clean_key(spec, specs, next(iter(specs)))
    students = clean_students(students)
    level = _clean_key(level, LEVELS, "all")
    geo = _clean_key(geo, GEOS, "india")
    seed = int(hashlib.sha256(f"{batch}|{field}|{spec}|{students}|{level}|{geo}".encode()).hexdigest()[:12], 16)
    r = random.Random(seed)
    scale = _LEVEL_SHARE[level] * _GEO_SHARE[geo]

    joined = round(students * r.uniform(0.62, 0.86))
    active = round(joined * r.uniform(0.55, 0.8))
    applications = round(active * r.uniform(2.2, 4.0))
    lo, hi = _ROLE_RANGE[field]
    open_roles = max(3, round(r.randint(lo, hi) * scale))
    by_category = _split(applications, _ROLE_TYPES, [r.uniform(.4, 1.0) * (2.2 if i == 0 else 1) for i in range(4)])

    reasons = list(_REASONS)
    r.shuffle(reasons)
    shares = sorted((r.uniform(0.1, 1.0) for _ in reasons), reverse=True)
    total = sum(shares)
    pct = [round(100 * s / total) for s in shares]
    pct[0] += 100 - sum(pct)
    not_eligible = [{"reason": reasons[i], "share": pct[i]} for i in range(len(reasons))]

    start = r.uniform(0.3, 0.5)   # a pilot ramps up as students join
    weeks = [max(1, round(applications * min(1.0, start + (1 - start) * i / 5 + r.uniform(-0.04, 0.04))))
             for i in range(6)]
    weeks[-1] = applications

    replies = round(applications * r.uniform(0.06, 0.14))
    interviews = round(replies * r.uniform(0.3, 0.55))
    offers = round(interviews * r.uniform(0.1, 0.3))

    field_label, role_title, _ = DISCIPLINES[field]
    label = f"{batch} {specs[spec]}"
    gap = _skill_gap(r, field, spec)
    asks = [g["skill"] for g in gap[:5]]
    has = set(r.sample(asks, k=2))
    prep = {"role": role_title, "asks": asks, "has": [a for a in asks if a in has],
            "steps": [{"skill": a, "do": _PREP_STEPS[i % len(_PREP_STEPS)].format(a)}
                      for i, a in enumerate(x for x in asks if x not in has)]}
    placed = [{"initials": f"{r.choice('ADKMNPRSTV')}.{r.choice('ABGJKMPRSV')}.",
               "role": role_title, "city": r.choice(_CITIES)} for _ in range(6)]
    market = _market(batch, level, geo)
    mine = next(m for m in market if m["field"] == field)
    t = random.Random(f"trend|{seed}")
    begin = mine["open_roles"] / (1 + mine["change_30d"] / 100 * 2.5)
    trend = [max(1, round(begin + (mine["open_roles"] - begin) * i / 11 + t.uniform(-.04, .04) * mine["open_roles"]))
             for i in range(12)]
    trend[-1] = mine["open_roles"]
    reason_top = not_eligible[0]["reason"]
    return {
        "sample": True,
        "batch": batch, "field": field, "spec": spec, "level": level, "geo": geo, "students": students,
        "label": label, "field_label": field_label, "geo_label": GEOS[geo], "level_label": LEVELS[level],
        "joined": joined, "active": active, "applications": applications, "open_roles": open_roles,
        "by_category": by_category,
        "not_eligible": not_eligible,
        "weekly_applications": weeks,
        "outcomes": {"replies": replies, "interviews": interviews, "offers": offers},
        "skill_gap": gap,
        "courses": _courses(gap),
        "prep": prep,
        "employers": _employers(r, students, geo, gap),
        "market": market,
        "trend": trend,
        "placed": placed,
        "email": {
            "subject": f"Your college: {active} students active, {applications} applications this week",
            "body": (f"This week {active} of {students} students used Employed and {applications} applications "
                     f"were opened on company pages. Open roles for {label}: {open_roles}. The top reason "
                     f"students were not eligible for a role: {reason_top}. Full dashboard: (link)."),
        },
    }


def _skill_gap(r: random.Random, field: str, spec: str) -> list[dict]:
    """Employers' ask vs the syllabus vs students' resumes, per skill, with the action it implies.

    demand: share of entry-level postings in the specialisation that ask for the skill.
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
            action, owner = "In line with demand", ""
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
                    "asked": max(g["demand"] for g in rows), "covered": covered, "total": len(rows),
                    "change": "; ".join(steps) or "Keep as it is"})
    out.sort(key=lambda c: (c["covered"] / c["total"], -c["asked"]))
    return out


def _employers(r: random.Random, students: int, geo: str, gap: list) -> list[dict]:
    """Made-up employers and contacts for the placement cell's outreach list."""
    taught = sum(g["demand"] for g in gap if g["taught"] != "not taught") / (sum(g["demand"] for g in gap) or 1)
    n = min(8, 4 + students // 100)
    rows = []
    for i in range(n):
        city = GEOS[geo] if geo not in ("india", "abroad") else r.choice(_CITIES[:-1])
        rows.append({"name": f"Sample employer {chr(65 + i)}", "open_roles": r.randint(2, 40), "city": city,
                     "level": r.choice(("Internships", "Graduate roles", "1 to 3 years")),
                     "fit": max(20, min(96, round(100 * taught + r.uniform(-18, 14)))),
                     "asks": [g["skill"] for g in r.sample(gap, 3)],
                     "contact": f"{r.choice('ADKMNPRSTV')}. {r.choice(('Rao', 'Iyer', 'Khan', 'Das', 'Nair', 'Shah'))}",
                     "contact_role": r.choice(("University recruiting", "Talent lead", "Hiring manager"))})
    rows.sort(key=lambda e: -(e["fit"] * e["open_roles"]))
    return rows


def _market(batch: int, level: str, geo: str) -> list[dict]:
    """Every discipline side by side, for leadership."""
    rows = []
    for field, (label, _role, specs) in DISCIPLINES.items():
        r = random.Random(f"market|{batch}|{field}|{level}|{geo}")
        lo, hi = _ROLE_RANGE[field]
        change = round(r.uniform(-14, 28))
        newest = _pairs(r.choice(list(specs.values()))[2])[0][0]
        rows.append({"field": field, "label": label,
                     "open_roles": max(3, round(r.randint(lo, hi) * len(specs) * .6 * _LEVEL_SHARE[level] * _GEO_SHARE[geo])),
                     "change_30d": change, "entry_share": round(r.uniform(12, 40)),
                     "sentiment": "Rising" if change > 8 else ("Steady" if change > -4 else "Cooling"),
                     "new_skill": newest})
    rows.sort(key=lambda d: -d["open_roles"])
    return rows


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
    pills = "".join(f'<button type="button" class="cp-pill" data-cpview="{k}" aria-pressed="{str(k == "placement").lower()}">{v}</button>'
                    for k, v in _VIEWS)
    fields = _options({f: v[0] for f, v in DISCIPLINES.items()}, "engineering")
    return f"""
<section class="cp-hero">
<div class="cp-hero-copy">
<p class="cp-kicker">For universities and colleges</p>
<h1>Close the gap between what you teach and who is hiring.</h1>
<p class="cp-lede">Live employer demand from {boards}, set against your syllabus and your students' resumes.
A view each for the placement head, the HoD and leadership.</p>
<div class="cp-cta"><a class="cp-btn" href="#pilot">Start a 90-day pilot</a><a class="cp-btn cp-ghost" href="#cpDash">See a sample</a></div>
</div>
<ul class="cp-proof">
<li><b>Skill gap, three ways</b><span>Employers' ask, your syllabus, your students' resumes.</span></li>
<li><b>Eligible roles only</b><span>Batch year, degree and branch. No CGPA or backlog filter.</span></li>
<li><b>Your placements, your brand</b><span>Off-campus offers students opt to share, on your own page.</span></li>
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

<section id="cpDash" class="cp-dash" data-view="placement">
<div class="cp-dash-top">
<h2 id="cpDashH">Sample</h2>
<div class="cp-pills" role="group" aria-label="View as">{pills}</div>
</div>
<p class="cp-ribbon" role="note"><b>Sample data.</b> Made up to show the layout, including every employer and contact. Pilot numbers come from live postings and your own students.</p>

<div data-for="placement">
<div class="cp-stats" id="cpStats"></div>
<div class="cp-grid">
<div class="cp-card cp-span2"><h3>Employers to approach</h3>
<p class="cp-small">Ranked by how much of their ask your syllabus already covers. Edit the stage, add your own contacts; this sample stays in your browser.</p>
<div class="cp-tw"><table class="cp-table cp-crm"><thead><tr><th>Employer</th><th>Hiring</th><th>Fit</th><th>Contact</th><th>Stage</th><th><span class="cp-vh">Remove</span></th></tr></thead><tbody id="cpCrm"></tbody></table></div>
<form id="cpAdd" class="cp-add"><input name="name" placeholder="Employer" aria-label="Employer" required maxlength="80"><input name="contact" placeholder="Contact name" aria-label="Contact name" maxlength="80"><input name="contact_role" placeholder="Their role" aria-label="Their role" maxlength="80"><button type="submit" class="cp-btn cp-ghost">Add contact</button></form></div>
<div class="cp-card"><h3>Before students apply</h3><div id="cpPrep"></div></div>
<div class="cp-card"><h3>Applications by role type</h3><div id="cpCats"></div></div>
<div class="cp-card"><h3>Why a role was out of reach</h3><div id="cpWhy"></div></div>
<div class="cp-card"><h3>Applications per week</h3><div id="cpWeeks" class="cp-weeks"></div></div>
<div class="cp-card"><h3>Outcomes students logged</h3><div id="cpOut"></div></div>
<div class="cp-card"><h3>Monday email to the placement cell</h3><p class="cp-subj" id="cpSubj"></p><p id="cpBody"></p></div>
<div class="cp-card cp-span2"><h3>Your placements page</h3>
<p class="cp-small">Off-campus offers students choose to share, counted as your placements. Your logo and colours; no Employed branding.</p>
<div id="cpPlaced" class="cp-placed"></div></div>
</div>
</div>

<div data-for="hod">
<div class="cp-stats" id="cpHodStats"></div>
<div class="cp-grid">
<div class="cp-card cp-span2"><h3>Skill gap: employers vs syllabus vs resumes</h3>
<div class="cp-legend"><span class="k-d">Employers ask</span><span class="k-r">Resumes show</span></div>
<div id="cpGap" class="cp-gap"></div></div>
<div class="cp-card cp-span2"><h3>Course audit</h3>
<p class="cp-small">Weakest coverage first.</p>
<div class="cp-tw"><table class="cp-table cp-courses"><thead><tr><th>Course</th><th>Asked in postings</th><th>Covered</th><th>What to change</th></tr></thead><tbody id="cpCourses"></tbody></table></div></div>
</div>
</div>

<div data-for="provost">
<div class="cp-row cp-narrow">
<label>Education level<select name="level" form="cpDemo">{_options(LEVELS, "all")}</select></label>
<label>Geography<select name="geo" form="cpDemo">{_options(GEOS, "india")}</select></label>
</div>
<div class="cp-stats" id="cpTopStats"></div>
<div class="cp-grid">
<div class="cp-card cp-span2"><h3 id="cpTrendH">Open roles, last 12 weeks</h3><div id="cpTrend" class="cp-trend"></div></div>
<div class="cp-card cp-span2"><h3>Every discipline</h3>
<p class="cp-small">Choose a row to see its trend and programmes.</p>
<div class="cp-tw"><table class="cp-table cp-market"><thead><tr><th>Discipline</th><th>Open roles</th><th>30 days</th><th>Entry level</th><th>Sentiment</th><th>Newest ask</th></tr></thead><tbody id="cpMarket"></tbody></table></div></div>
</div>
</div>
</section>

<section class="cp-how">
<div><h2>The 90-day pilot</h2>
<ol>
<li><b>One batch, up to {PILOT_MAX_STUDENTS} students.</b> One invite link to forward.</li>
<li><b>Upload the syllabus once.</b> Students import their resumes when they join.</li>
<li><b>Weekly:</b> the gap report, eligible roles per branch, and an email to the placement cell.</li>
<li><b>By day 60</b> you decide on an annual licence. Students keep their free accounts either way.</li>
</ol></div>
<div><h2>Privacy</h2>
<p>Leadership and faculty see batch-level numbers only. A student appears by name only on the placements page, and only if they opt in.
Students pay nothing during the pilot. We never sell student data.</p></div>
</section>

<section id="pilot" class="cp-pilot" aria-labelledby="cpPilotH">
<h2 id="cpPilotH">Start a 90-day pilot</h2>
<p>We call within one working day. No payment on this page.</p>
<form id="cpPilot" class="cp-form" novalidate>
<label>Your name<input name="name" autocomplete="name" required maxlength="120"></label>
<label>College or university<input name="college" autocomplete="organization" required maxlength="200"></label>
<label>Contact number<input name="phone" type="tel" autocomplete="tel" required maxlength="32"></label>
<label>Email (optional)<input name="email" type="email" autocomplete="email" maxlength="254"></label>
<label>Your role (optional)<input name="role" maxlength="80" placeholder="Placement head, HoD, dean"></label>
<label class="cp-wide">Anything we should know (optional)<textarea name="note" maxlength="600" rows="3"></textarea></label>
<input type="text" name="_honey" tabindex="-1" autocomplete="off" class="cp-honey" aria-hidden="true">
<button type="submit" class="cp-btn">Start a 90-day pilot</button>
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
.cp-table.cp-crm,.cp-table.cp-courses,.cp-table.cp-market{table-layout:auto;min-width:640px}
.cp-table.cp-crm th,.cp-table.cp-crm td,.cp-table.cp-courses th,.cp-table.cp-courses td,.cp-table.cp-market th,.cp-table.cp-market td{width:auto;vertical-align:top}
.cp-table.cp-crm th:first-child,.cp-table.cp-crm td:first-child,.cp-table.cp-courses th:first-child,.cp-table.cp-courses td:first-child{width:34%;min-width:12em}
.cp-table.cp-courses td:last-child,.cp-table.cp-courses th:last-child{width:34%}
.cp-stat b span{font-size:inherit;color:inherit}
.cp-stat b .cp-up{color:#13734A}.cp-stat b .cp-dn{color:#A3261F}
:root[data-theme=dark] .cp-stat b .cp-up{color:#5FE08C}:root[data-theme=dark] .cp-stat b .cp-dn{color:#FF8078}
.cp-crm select,.cp-add input{font:inherit;font-size:var(--fs-13,13px);padding:7px 9px;border:1.5px solid var(--line);border-radius:10px;background:var(--surface);color:var(--text);min-width:0}
.cp-x{font:inherit;border:1px solid var(--line);border-radius:8px;background:var(--surface);color:var(--text);min-width:32px;min-height:32px;cursor:pointer}
.cp-add{display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) auto;gap:8px;margin-top:10px}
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
.cp-g{display:grid;grid-template-columns:minmax(0,13em) minmax(0,1fr) 7em minmax(0,19em);gap:4px 14px;align-items:center;font-size:var(--fs-14,14px)}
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
.cp-weeks{display:flex;align-items:flex-end;gap:8px;height:120px;margin-top:26px}
.cp-weeks .wk{flex:1;display:flex;flex-direction:column;justify-content:flex-end;align-items:stretch;height:100%;min-width:0}
.cp-weeks .wk span{text-align:center;font-size:var(--fs-12,12px);margin-bottom:4px;color:var(--text)}
.cp-weeks .wk i{display:block;background:var(--violet);border-radius:6px 6px 0 0;min-height:4px}
.cp-tw{position:relative;overflow-x:auto;max-width:100%}
.cp-table{width:100%;min-width:0;border-collapse:collapse;font-size:var(--fs-14,14px);table-layout:fixed;color:var(--text)}
.cp-table th,.cp-table td{text-align:left;padding:7px 6px;border-bottom:1px solid var(--line);white-space:normal;min-width:0}
.cp-table th+th,.cp-table td+td{width:6.5em}
.cp-table th{font-size:var(--fs-12,12px);text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
.cp-table td.n{font-variant-numeric:tabular-nums;white-space:nowrap}
.cp-gapnote{display:block;font-size:var(--fs-13,13px);color:var(--muted)}
.cp-up{color:#13734A;font-weight:700}.cp-dn{color:#A3261F;font-weight:700}
:root[data-theme=dark] .cp-up{color:#5FE08C}:root[data-theme=dark] .cp-dn{color:#FF8078}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .cp-up{color:#5FE08C}:root:not([data-theme=light]) .cp-dn{color:#FF8078}}
.cp-prep-role{font-weight:700;margin:0 0 6px}
.cp-chips{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 12px}
.cp-chip{font-size:var(--fs-13,13px);padding:3px 10px;border-radius:999px;border:1px solid var(--line);background:var(--surface-2)}
.cp-chip.ok{background:var(--lime-soft,#EEF8D0)}
.cp-steps{margin:0;padding-left:20px;font-size:var(--fs-14,14px);line-height:1.5}
.cp-steps li{margin:0 0 6px}
.cp-placed{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:10px}
.cp-pc{border:1.5px solid var(--line);border-radius:12px;padding:12px;text-align:center;background:var(--surface-2)}
.cp-pc b{display:grid;place-items:center;width:44px;height:44px;margin:0 auto 8px;border-radius:50%;background:var(--violet);color:#fff;font-size:var(--fs-14,14px)}
.cp-pc span{display:block;font-size:var(--fs-13,13px)}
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
  .cp-placed{grid-template-columns:repeat(3,minmax(0,1fr))}
  .cp-add{grid-template-columns:1fr}
  .cp-hero,.cp-try,.cp-dash,.cp-how,.cp-pilot{padding:0 16px}
  .cp-hero{padding-top:28px}
}
@media (max-width:480px){.cp-pills{display:flex;width:100%}.cp-pill{flex:1;padding:7px 6px;font-size:var(--fs-13,13px)}}
"""

PAGE_JS = r"""
(function(){
  function $(id){return document.getElementById(id);}
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function n(v){return Number(v).toLocaleString('en-IN');}
  function cap(s){s=String(s);return s.charAt(0).toUpperCase()+s.slice(1);}
  function signed(v){return '<span class="'+(v>=0?'cp-up':'cp-dn')+'">'+(v>=0?'+':'')+v+'%</span>';}
  var last=null;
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
      return '<tr><td><b>'+esc(e.name)+'</b>'+(e.asks?'<span class="cp-gapnote">Asks '+esc(e.asks.join(', '))+'</span>':'<span class="cp-gapnote">Added by you</span>')+'</td>'+
        '<td>'+(e.open_roles?n(e.open_roles)+' roles<span class="cp-gapnote">'+esc(e.level)+', '+esc(e.city)+'</span>':'-')+'</td>'+
        '<td class="n">'+(e.fit?e.fit+'%':'-')+'</td>'+
        '<td>'+esc(e.contact||'-')+'<span class="cp-gapnote">'+esc(e.contact_role||'')+'</span></td>'+
        '<td><select data-stage="'+esc(e.name)+'" aria-label="Stage for '+esc(e.name)+'">'+window.CP_STAGES.map(function(x){return '<option'+(x===e.stage?' selected':'')+'>'+esc(x)+'</option>';}).join('')+'</select></td>'+
        '<td><button type="button" class="cp-x" data-drop="'+esc(e.name)+'" aria-label="Remove '+esc(e.name)+'">&times;</button></td></tr>';
    }).join('')||'<tr><td colspan="6">No employers. Add one below.</td></tr>';
  }

  function trend(d){
    var v=d.trend, mx=Math.max.apply(null,v)||1, W=Math.max(320,$('cpTrend').clientWidth||640), H=200, pad=28;
    var pts=v.map(function(y,i){return [pad+i*(W-2*pad)/(v.length-1), H-pad-(H-2*pad)*y/mx];});
    $('cpTrendH').textContent=d.field_label+': open roles, last 12 weeks';
    $('cpTrend').innerHTML='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Open roles went from '+v[0]+' to '+v[v.length-1]+' in 12 weeks">'+
      '<polyline fill="none" stroke="var(--violet)" stroke-width="3" points="'+pts.map(function(p){return p.join(',');}).join(' ')+'"/>'+
      pts.map(function(p,i){return '<circle cx="'+p[0]+'" cy="'+p[1]+'" r="3.5" fill="var(--violet)"><title>Week '+(i+1)+': '+n(v[i])+'</title></circle>';}).join('')+
      '<text x="'+pad+'" y="'+(H-6)+'">12 weeks ago: '+n(v[0])+'</text><text x="'+(W-pad)+'" y="'+(H-6)+'" text-anchor="end">This week: '+n(v[v.length-1])+'</text></svg>';
  }

  function render(d){
    last=d;
    $('cpDashH').textContent='Sample: '+d.label;
    stats('cpStats',[[d.joined+' of '+d.students,'students joined'],[n(d.active),'active this week'],
      [n(d.open_roles),'open roles they can apply to'],[n(d.applications),'applications this week']]);
    var missing=d.skill_gap.filter(function(g){return !g.emerging&&g.taught==='not taught';}).length;
    var fresh=d.skill_gap.filter(function(g){return g.emerging;}).length;
    var taught=d.skill_gap.filter(function(g){return g.taught!=='not taught';}).length;
    stats('cpHodStats',[[d.courses.length,'courses checked'],[Math.round(100*taught/d.skill_gap.length)+'%','of asked skills taught'],
      [missing,'asked skills missing'],[fresh,'new asks in no course']]);
    var gmax=Math.max.apply(null,d.skill_gap.map(function(g){return Math.max(g.demand,g.resumes);}))||1;
    function gw(v){return Math.max(2,Math.round(100*v/gmax));}
    $('cpGap').innerHTML=d.skill_gap.map(function(g){
      return '<div class="cp-g'+(g.emerging?' new':'')+'"><span class="cp-sk">'+esc(g.skill)+'</span>'+
        '<span class="bars" title="Employers ask '+g.demand+'%, resumes show '+g.resumes+'%"><i class="d" style="width:'+gw(g.demand)+'%"></i><i class="r" style="width:'+gw(g.resumes)+'%"></i></span>'+
        '<span class="tg'+(g.taught==='not taught'?' no':'')+'">'+esc(cap(g.taught))+'</span>'+
        '<span class="act"><b>'+esc(g.action)+'</b></span></div>';
    }).join('');
    $('cpCourses').innerHTML=d.courses.map(function(c){
      return '<tr><td><b>'+esc(c.course)+'</b><span class="cp-gapnote">'+esc(c.skills.join(', '))+'</span></td><td class="n">'+c.asked+'%</td><td class="n">'+c.covered+' of '+c.total+'</td><td>'+esc(c.change)+'</td></tr>';
    }).join('');
    var p=d.prep;
    $('cpPrep').innerHTML='<p class="cp-prep-role">'+esc(p.role)+'</p><div class="cp-chips">'+
      p.asks.map(function(a){return '<span class="cp-chip'+(p.has.indexOf(a)>-1?' ok':'')+'">'+(p.has.indexOf(a)>-1?'&#10003; ':'')+esc(a)+'</span>';}).join('')+
      '</div><ol class="cp-steps">'+p.steps.map(function(s){return '<li>'+esc(s.do)+'</li>';}).join('')+'</ol>';
    $('cpCats').innerHTML=bars(d.by_category,'category','applications');
    $('cpWhy').innerHTML=bars(d.not_eligible,'reason','share','%');
    var w=d.weekly_applications, mx=Math.max.apply(null,w)||1;
    $('cpWeeks').innerHTML=w.map(function(v,i){return '<div class="wk" title="Week '+(i+1)+'"><span>'+n(v)+'</span><i style="height:'+Math.round(82*v/mx)+'%"></i></div>';}).join('');
    $('cpOut').innerHTML=bars([{k:'replies',v:d.outcomes.replies},{k:'interviews',v:d.outcomes.interviews},{k:'offers',v:d.outcomes.offers}],'k','v');
    $('cpPlaced').innerHTML=d.placed.map(function(x){return '<div class="cp-pc"><b>'+esc(x.initials)+'</b><span>'+esc(x.role)+'</span><span class="cp-small">'+esc(x.city)+'</span></div>';}).join('');
    $('cpSubj').textContent='Subject: '+d.email.subject;
    $('cpBody').textContent=d.email.body;
    var total=0, weighted=0, entry=0, rising=0;
    d.market.forEach(function(m){total+=m.open_roles; weighted+=m.change_30d*m.open_roles; entry+=m.entry_share*m.open_roles; if(m.sentiment==='Rising') rising++;});
    stats('cpTopStats',[[n(total),'open roles, '+d.geo_label+', '+d.level_label.toLowerCase()],[signed(Math.round(weighted/total)),'change in 30 days'],
      [Math.round(entry/total)+'%','entry level'],[rising+' of '+d.market.length,'disciplines rising']]);
    $('cpMarket').innerHTML=d.market.map(function(m){
      return '<tr data-field="'+m.field+'"'+(m.field===d.field?' aria-current="true"':'')+'><td><button type="button">'+esc(m.label)+'</button></td><td class="n">'+n(m.open_roles)+'</td><td class="n">'+signed(m.change_30d)+'</td><td class="n">'+m.entry_share+'%</td><td>'+esc(m.sentiment)+'</td><td>'+esc(m.new_skill)+'</td></tr>';
    }).join('');
    trend(d);
    crm();
  }
  if(window.CP_FIRST) render(window.CP_FIRST);
  var dash=$('cpDash'), demo=$('cpDemo'), timer=null, asked=0;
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
      refresh();
    });
    demo.elements.students.addEventListener('input',function(){refresh(400);});
  }
  document.addEventListener('click',function(e){
    var b=e.target.closest('[data-cpview]');
    if(b){
      dash.setAttribute('data-view',b.getAttribute('data-cpview'));
      if(b.getAttribute('data-cpview')==='provost'&&last) setTimeout(function(){trend(last);},0);
      [].forEach.call(document.querySelectorAll('[data-cpview]'),function(x){x.setAttribute('aria-pressed',String(x===b));});
      return;
    }
    var row=e.target.closest('#cpMarket tr[data-field]');
    if(row){demo.elements.field.value=row.getAttribute('data-field'); specs(); refresh(); return;}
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
    s.own=[{name:name,contact:add.elements.contact.value.trim(),contact_role:add.elements.contact_role.value.trim()}].concat((s.own||[]).filter(function(x){return x.name!==name;}));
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
