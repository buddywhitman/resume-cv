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

# Sample shape only: a plausible weekly open-role range and the role mix each branch tends to
# apply to. These make the demo look like a real batch; none of it is shown as a fact.
_ROLE_RANGE = {
    "cse": (900, 1400), "it": (800, 1250), "ai_ds": (500, 900), "ece": (380, 650), "eee": (240, 420),
    "mech": (180, 340), "civil": (90, 200), "chem": (60, 150), "biotech": (50, 120),
    "commerce": (300, 520), "management": (350, 600), "other": (150, 300),
}
_MIX = {
    "software": ("cse", "it", "ai_ds", "ece", "eee", "other"),
    "data and analytics": ("cse", "it", "ai_ds", "commerce", "management", "other"),
    "hardware and embedded": ("ece", "eee", "mech"),
    "core engineering": ("mech", "civil", "chem", "eee", "biotech"),
    "consulting and business analyst": ("commerce", "management", "cse", "it", "mech", "other"),
    "sales and operations": ("commerce", "management", "mech", "civil", "other"),
    "research and lab": ("biotech", "chem", "ai_ds"),
}
# Why a role in the batch's field was not open to them. Never CGPA or backlogs (rule 2).
_REASONS = (
    "asks for a higher degree",
    "asks for 2 or more years of experience",
    "asks for a different branch",
    "graduating year outside the posting's range",
    "needs work authorisation in another country",
)

# The skills an entry-level posting in each field tends to ask for, for the sample skill-gap
# view. Real pilots compute these from live postings, the syllabus the college uploads and the
# resumes students import; here they only give the demo a believable shape.
_SKILLS = {
    "software": ("Python", "Data structures and algorithms", "SQL", "Git", "REST APIs", "Cloud basics",
                 "A web framework", "Unit testing", "Docker", "Machine learning basics"),
    "electronics": ("Embedded C", "Microcontrollers", "Communication protocols (I2C, SPI, UART)", "PCB design",
                    "Verilog", "Linux", "MATLAB", "Python"),
    "core": ("AutoCAD", "SolidWorks or CATIA", "GD&T", "Simulation (ANSYS)", "Excel and data analysis",
             "Lean and Six Sigma basics", "Project scheduling", "Python"),
    "business": ("Advanced Excel", "SQL", "Power BI or Tableau", "Financial modelling", "Business writing",
                 "CRM tools", "Python basics", "Presenting to clients"),
    "life": ("Lab techniques (PCR, ELISA)", "Python or R", "Statistics", "GLP and documentation",
             "Bioinformatics tools", "Excel and data analysis"),
}
_FIELD = {"cse": "software", "it": "software", "ai_ds": "software", "ece": "electronics", "eee": "electronics",
          "mech": "core", "civil": "core", "chem": "core", "biotech": "life", "commerce": "business",
          "management": "business", "other": "business"}
# One concrete next step per skill: free, finishable, and something a student can show.
_PREP = {
    "Python": "Solve 30 easy problems, then automate one task you do by hand",
    "Data structures and algorithms": "Two weeks of daily timed problems on arrays, trees and graphs",
    "SQL": "Answer 20 questions on a public dataset with joins and window functions",
    "Git": "Put a project on GitHub with a clean history and a README",
    "REST APIs": "Build a small API with auth and tests, deploy it free",
    "Cloud basics": "Deploy that API on a free cloud tier; take the free fundamentals exam",
    "A web framework": "Ship a three-page app with a form and a database",
    "Unit testing": "Add tests to your best project until it reaches 70% coverage",
    "Docker": "Containerise your project and run it with one command",
    "Machine learning basics": "Train and explain one model on a public dataset",
    "Embedded C": "Write drivers for a sensor on a low-cost dev board",
    "Microcontrollers": "Build one interrupt-driven project and document the timing",
    "Communication protocols (I2C, SPI, UART)": "Read a sensor over I2C and log it over UART",
    "PCB design": "Lay out a two-layer board in a free EDA tool",
    "Verilog": "Simulate a UART or a FIFO with a testbench",
    "Linux": "Do your next project entirely from the command line",
    "MATLAB": "Model and plot one control or signal problem end to end",
    "AutoCAD": "Redraw three standard parts to drawing standards",
    "SolidWorks or CATIA": "Model an assembly of five parts with drawings",
    "GD&T": "Annotate one drawing with full GD&T callouts",
    "Simulation (ANSYS)": "Run one static and one thermal study, write up the results",
    "Excel and data analysis": "Build a pivot-table report from a public dataset",
    "Lean and Six Sigma basics": "Map one process you know and cut a step from it",
    "Project scheduling": "Schedule a small build with dependencies and a critical path",
    "Advanced Excel": "Build a model with lookups, scenarios and charts",
    "Power BI or Tableau": "Publish one dashboard from a public dataset",
    "Financial modelling": "Build a three-statement model for a listed company",
    "Business writing": "Rewrite one long report as a one-page brief",
    "CRM tools": "Take a free CRM admin course and set up a pipeline",
    "Python basics": "Automate one spreadsheet task you repeat",
    "Presenting to clients": "Record a five-minute pitch and cut it to three",
    "Lab techniques (PCR, ELISA)": "Write up one protocol you ran, with controls and results",
    "Python or R": "Analyse one public study's data and reproduce a figure",
    "Statistics": "Run and explain a t-test and a regression on real data",
    "GLP and documentation": "Turn one lab notebook entry into a GLP-style record",
    "Bioinformatics tools": "Run a BLAST and an alignment on a public sequence set",
}
_SAMPLE_ROLE = {"software": "Graduate software engineer", "electronics": "Graduate embedded engineer",
                "core": "Graduate engineer trainee", "business": "Business analyst (graduate)",
                "life": "Research associate"}
_CITIES = ("Bengaluru", "Hyderabad", "Pune", "Chennai", "Gurugram", "Mumbai", "Noida", "Remote")
_READINESS_BRANCHES = ("cse", "ece", "mech", "civil", "commerce")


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


def sample(batch=None, degree=None, branch=None, students=None) -> dict:
    """A sample batch dashboard. Deterministic per input so a refresh shows the same numbers."""
    batch = clean_batch(batch)
    degree = _clean_key(degree, DEGREES, "btech")
    branch = _clean_key(branch, BRANCHES, "cse")
    students = clean_students(students)
    seed = int(hashlib.sha256(f"{batch}|{degree}|{branch}|{students}".encode()).hexdigest()[:12], 16)
    r = random.Random(seed)

    joined = round(students * r.uniform(0.62, 0.86))
    active = round(joined * r.uniform(0.55, 0.8))
    applications = round(active * r.uniform(2.2, 4.0))
    lo, hi = _ROLE_RANGE[branch]
    open_roles = r.randint(lo, hi)
    if degree in ("mtech", "msc", "mca", "mba"):
        open_roles = round(open_roles * 0.8)
    elif degree in ("diploma", "bcom", "bsc"):
        open_roles = round(open_roles * 0.6)

    cats = [c for c, branches in _MIX.items() if branch in branches] or ["software"]
    weights = [r.uniform(0.4, 1.0) * (2.2 if i == 0 else 1) for i, _ in enumerate(cats)]
    by_category = _split(applications, cats, weights)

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

    label = f"{batch} {DEGREES[degree]} {BRANCHES[branch]}"
    reason_top = not_eligible[0]["reason"]
    gap = _skill_gap(r, branch, students)
    field = _FIELD[branch]
    asks = [g["skill"] for g in gap[:5]]
    has = set(r.sample(asks, k=2))
    prep = {"role": _SAMPLE_ROLE[field], "asks": asks,
            "has": [a for a in asks if a in has],
            "steps": [{"skill": a, "do": _PREP.get(a, "Build one project that uses it")} for a in asks if a not in has]}
    readiness = [_readiness(seed, b, degree) for b in _READINESS_BRANCHES]
    placed = [{"initials": f"{r.choice('ADKMNPRSTV')}.{r.choice('ABGJKMPRSV')}.",
               "role": r.choice(cats).capitalize(), "city": r.choice(_CITIES)} for _ in range(6)]
    return {
        "sample": True,
        "batch": batch, "degree": degree, "branch": branch, "students": students, "label": label,
        "joined": joined, "active": active, "applications": applications,
        "open_roles": open_roles,
        "by_category": by_category,
        "not_eligible": not_eligible,
        "weekly_applications": weeks,
        "outcomes": {"replies": replies, "interviews": interviews, "offers": offers},
        "skill_gap": gap,
        "prep": prep,
        "readiness": readiness,
        "placed": placed,
        "email": {
            "subject": f"Your college: {active} students active, {applications} applications this week",
            "body": (f"This week {active} of {students} students used Employed and {applications} applications "
                     f"were opened on company pages. Open roles for {label}: {open_roles}. The top reason "
                     f"students were not eligible for a role: {reason_top}. Full dashboard: (link)."),
        },
    }


def _skill_gap(r: random.Random, branch: str, students: int) -> list[dict]:
    """Employers' ask vs the syllabus vs students' resumes, per skill, with the action it implies.

    demand: share of entry-level postings in the field that ask for the skill.
    taught: "taught", "elective" or "not taught" in the syllabus.
    resumes: share of the batch's imported resumes that list it.
    """
    rows = []
    skills = _SKILLS[_FIELD[branch]]
    for i, sk in enumerate(skills):
        demand = round(r.uniform(18, 72) * (1.0 if i < 5 else 0.7))
        taught = "taught" if r.random() < 0.75 - 0.07 * i else ("elective" if r.random() < 0.4 else "not taught")
        base = {"taught": 0.75, "elective": 0.4, "not taught": 0.15}[taught]
        resumes = max(2, min(95, round(demand * base * r.uniform(0.6, 1.3))))
        if taught == "not taught" and demand >= 30:
            action, owner = "Add to the syllabus or a lab", "hod"
        elif taught != "not taught" and resumes < demand * 0.6:
            action, owner = "Students learn it but do not show it", "placement"
        elif taught == "not taught":
            action, owner = "Point students to a free course", "placement"
        else:
            action, owner = "In line with demand", ""
        rows.append({"skill": sk, "demand": demand, "taught": taught, "resumes": resumes,
                     "action": action, "owner": owner, "do": _PREP.get(sk, "")})
    rows.sort(key=lambda d: -d["demand"])
    return rows


def _readiness(seed: int, branch: str, degree: str) -> dict:
    r = random.Random(f"{seed}|{branch}")
    lo, hi = _ROLE_RANGE[branch]
    roles = r.randint(lo, hi)
    if degree in ("diploma", "bcom", "bsc"):
        roles = round(roles * 0.6)
    gap = _skill_gap(r, branch, 100)
    missing = next((g["skill"] for g in gap if g["owner"] == "hod"), None) or next(
        (g["skill"] for g in gap if g["owner"]), gap[0]["skill"])
    return {"branch": BRANCHES[branch], "open_roles": roles, "change_30d": round(r.uniform(-12, 28)),
            "entry_share": round(r.uniform(14, 38)), "top_missing": missing}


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
                                               students, note, utm_source)
            VALUES (%s, %s, %s, NULLIF(%s, ''), NULLIF(%s, ''), %s, %s, %s, %s, NULLIF(%s, ''), NULLIF(%s, ''))
            RETURNING id
        """, (req["name"], req["college"], req["phone"], req["email"], req["role"], req["batch"],
              req["degree"], req["branch"], req["students"], req["note"], req["utm_source"]))
        rid = cur.fetchone()[0]
    conn.commit()
    return {"id": rid, "repeat": False}


def admin_list(conn, limit: int = 200) -> dict:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, name, college, phone, email, role, batch, degree, branch, students, note,
                   utm_source, status, times, created_at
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
    pills = "".join(f'<button type="button" class="cp-pill" data-cpview="{k}" aria-pressed="{str(k == "placement").lower()}">{v}</button>'
                    for k, v in _VIEWS)
    return f"""
<section class="cp-hero">
<div class="cp-hero-copy">
<p class="cp-kicker">For universities and colleges</p>
<h1>Close the gap between what you teach and who is hiring.</h1>
<p class="cp-lede">Live employer demand from {boards}, set against your syllabus and your students' resumes.
One view for the placement cell, the HoD and leadership.</p>
<div class="cp-cta"><a class="cp-btn" href="#pilot">Start a 90-day pilot</a><a class="cp-btn cp-ghost" href="#cpDash">See a sample batch</a></div>
</div>
<ul class="cp-proof">
<li><b>Skill gap, three ways</b><span>Employers' ask, your syllabus, your students' resumes.</span></li>
<li><b>Eligible roles only</b><span>Batch year, degree and branch. No CGPA or backlog filter.</span></li>
<li><b>Your placements, your brand</b><span>Off-campus offers students opt to share, on your own page.</span></li>
</ul>
</section>

<section class="cp-try" aria-labelledby="cpTryH">
<h2 id="cpTryH" class="cp-vh">Pick a batch</h2>
<form id="cpDemo" class="cp-row">
<label>Graduating year<select name="batch">{years}</select></label>
<label>Degree<select name="degree">{_options(DEGREES, "btech")}</select></label>
<label>Branch<select name="branch">{_options(BRANCHES, "cse")}</select></label>
<label>Students<input name="students" type="number" min="10" max="1000" value="120" inputmode="numeric"></label>
<button type="submit" class="cp-btn">Update</button>
</form>
</section>

<section id="cpDash" class="cp-dash" data-view="placement" aria-live="polite">
<div class="cp-dash-top">
<h2 id="cpDashH">Sample batch</h2>
<div class="cp-pills" role="group" aria-label="View as">{pills}</div>
</div>
<p class="cp-ribbon" role="note"><b>Sample data.</b> Made up to show the layout. Pilot numbers are batch-level and come from your own students.</p>
<div class="cp-stats" id="cpStats"></div>
<div class="cp-grid">
<div class="cp-card cp-span2" data-for="hod provost placement"><h3>Skill gap: employers vs syllabus vs resumes</h3>
<div class="cp-legend"><span class="k-d">Employers ask</span><span class="k-r">Resumes show</span><span class="k-t">Syllabus</span></div>
<div id="cpGap" class="cp-gap"></div></div>
<div class="cp-card" data-for="placement hod"><h3>Before they apply</h3><div id="cpPrep"></div></div>
<div class="cp-card" data-for="placement"><h3>Applications by role type</h3><div id="cpCats"></div></div>
<div class="cp-card" data-for="provost hod placement"><h3>Readiness by school</h3><div id="cpReady"></div></div>
<div class="cp-card" data-for="placement provost"><h3>Why a role was out of reach</h3><div id="cpWhy"></div></div>
<div class="cp-card" data-for="placement provost"><h3>Applications per week</h3><div id="cpWeeks" class="cp-weeks"></div></div>
<div class="cp-card" data-for="placement provost"><h3>Outcomes students logged</h3><div id="cpOut"></div></div>
<div class="cp-card cp-span2" data-for="placement provost"><h3>Your placements page</h3>
<p class="cp-small">Off-campus offers students choose to share, counted as your placements. Your logo and colours; no Employed branding.</p>
<div id="cpPlaced" class="cp-placed"></div></div>
<div class="cp-card cp-span2" data-for="placement"><h3>Monday email to the placement cell</h3>
<p class="cp-subj" id="cpSubj"></p><p id="cpBody"></p></div>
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
<script>window.CP_FIRST={first};{PAGE_JS}</script>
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
.cp-tw{overflow-x:auto;max-width:100%}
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
  .cp-hero,.cp-how{grid-template-columns:1fr;gap:24px}
  .cp-hero{padding-top:32px}
  .cp-stats{grid-template-columns:repeat(2,minmax(0,1fr))}
  .cp-grid,.cp-form{grid-template-columns:1fr}
  .cp-g{grid-template-columns:minmax(0,1fr) 6.5em}
  .cp-g .bars,.cp-g .act{grid-column:1/-1}
  .cp-placed{grid-template-columns:repeat(3,minmax(0,1fr))}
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
  var last=null;
  function bars(rows,key,val,unit){
    var max=Math.max.apply(null,rows.map(function(r){return r[val];}))||1;
    return rows.map(function(r){return '<div class="cp-bar"><span>'+esc(cap(r[key]))+'</span><b>'+n(r[val])+(unit||'')+'</b><i style="width:'+Math.max(3,Math.round(100*r[val]/max))+'%"></i></div>';}).join('');
  }
  function render(d){
    last=d;
    $('cpDashH').textContent='Sample batch: '+d.label;
    $('cpStats').innerHTML=[[d.joined+' of '+d.students,'students joined'],[n(d.active),'active this week'],
      [n(d.open_roles),'open roles they can apply to'],[n(d.applications),'applications this week']]
      .map(function(s){return '<div class="cp-stat"><b>'+s[0]+'</b><span>'+s[1]+'</span></div>';}).join('');
    var gmax=Math.max.apply(null,d.skill_gap.map(function(g){return Math.max(g.demand,g.resumes);}))||1;
    function gw(v){return Math.max(2,Math.round(100*v/gmax));}
    $('cpGap').innerHTML=d.skill_gap.slice(0,8).map(function(g){
      return '<div class="cp-g"><span class="cp-sk">'+esc(g.skill)+'</span>'+
        '<span class="bars" title="Employers ask '+g.demand+'%, resumes show '+g.resumes+'%"><i class="d" style="width:'+gw(g.demand)+'%"></i><i class="r" style="width:'+gw(g.resumes)+'%"></i></span>'+
        '<span class="tg'+(g.taught==='not taught'?' no':'')+'">'+esc(cap(g.taught))+'</span>'+
        '<span class="act"><b>'+esc(g.action)+'</b>'+(g.owner&&g.do?'<span>'+esc(g.do)+'</span>':'')+'</span></div>';
    }).join('');
    $('cpReady').innerHTML='<div class="cp-tw"><table class="cp-table"><thead><tr><th>School and top gap</th><th>Open roles</th><th>30 days</th></tr></thead><tbody>'+
      d.readiness.map(function(x){return '<tr><td>'+esc(x.branch)+'<span class="cp-gapnote">'+esc(x.top_missing)+'</span></td><td class="n">'+n(x.open_roles)+'</td><td class="n '+(x.change_30d>=0?'cp-up':'cp-dn')+'">'+(x.change_30d>=0?'+':'')+x.change_30d+'%</td></tr>';}).join('')+'</tbody></table></div>';
    var p=d.prep;
    $('cpPrep').innerHTML='<p class="cp-prep-role">'+esc(p.role)+'</p><div class="cp-chips">'+
      p.asks.map(function(a){return '<span class="cp-chip'+(p.has.indexOf(a)>-1?' ok':'')+'">'+(p.has.indexOf(a)>-1?'&#10003; ':'')+esc(a)+'</span>';}).join('')+
      '</div><ol class="cp-steps">'+p.steps.map(function(s){return '<li><b>'+esc(s.skill)+':</b> '+esc(s.do)+'</li>';}).join('')+'</ol>';
    $('cpCats').innerHTML=bars(d.by_category,'category','applications');
    $('cpWhy').innerHTML=bars(d.not_eligible,'reason','share','%');
    var w=d.weekly_applications, mx=Math.max.apply(null,w)||1;
    $('cpWeeks').innerHTML=w.map(function(v,i){return '<div class="wk" title="Week '+(i+1)+'"><span>'+n(v)+'</span><i style="height:'+Math.round(82*v/mx)+'%"></i></div>';}).join('');
    $('cpOut').innerHTML=bars([{k:'replies',v:d.outcomes.replies},{k:'interviews',v:d.outcomes.interviews},{k:'offers',v:d.outcomes.offers}],'k','v');
    $('cpPlaced').innerHTML=d.placed.map(function(x){return '<div class="cp-pc"><b>'+esc(x.initials)+'</b><span>'+esc(x.role)+'</span><span class="cp-small">'+esc(x.city)+'</span></div>';}).join('');
    $('cpSubj').textContent='Subject: '+d.email.subject;
    $('cpBody').textContent=d.email.body;
  }
  if(window.CP_FIRST) render(window.CP_FIRST);
  var dash=$('cpDash');
  document.addEventListener('click',function(e){
    var b=e.target.closest('[data-cpview]'); if(!b) return;
    dash.setAttribute('data-view',b.getAttribute('data-cpview'));
    [].forEach.call(document.querySelectorAll('[data-cpview]'),function(x){x.setAttribute('aria-pressed',String(x===b));});
  });
  var demo=$('cpDemo');
  if(demo) demo.addEventListener('submit',function(e){
    e.preventDefault();
    var q=new URLSearchParams(new FormData(demo)).toString();
    fetch('/api/campus/sample?'+q,{headers:{'Accept':'application/json'}}).then(function(r){return r.json();})
      .then(function(d){render(d);})
      .catch(function(){});
  });
  var f=$('cpPilot');
  if(f) f.addEventListener('submit',function(e){
    e.preventDefault();
    if(f.elements._honey.value) return;
    var st=$('cpPilotStatus'), btn=f.querySelector('button[type=submit]');
    var body={}; new FormData(f).forEach(function(v,k){if(k!=='_honey') body[k]=v;});
    if(last){body.batch=last.batch;body.degree=last.degree;body.branch=last.branch;body.students=last.students;}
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
