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
    return {
        "sample": True,
        "batch": batch, "degree": degree, "branch": branch, "students": students, "label": label,
        "joined": joined, "active": active, "applications": applications,
        "open_roles": open_roles,
        "by_category": by_category,
        "not_eligible": not_eligible,
        "weekly_applications": weeks,
        "outcomes": {"replies": replies, "interviews": interviews, "offers": offers},
        "email": {
            "subject": f"Your college: {active} students active, {applications} applications this week",
            "body": (f"This week {active} of {students} students used Employed and {applications} applications "
                     f"were opened on company pages. Open roles for {label}: {open_roles}. The top reason "
                     f"students were not eligible for a role: {reason_top}. Full dashboard: (link)."),
        },
    }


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

TITLE = "Campus pilot: see what your batch can apply to this week"
DESCRIPTION = ("For placement teams: your students see only off-campus roles they are eligible for, read from "
               "employers' own hiring systems, and you see how the whole batch is doing. Try the sample dashboard.")


def _options(d: dict, chosen: str) -> str:
    return "".join(f'<option value="{k}"{" selected" if k == chosen else ""}>{v}</option>' for k, v in d.items())


def page_body() -> str:
    y = datetime.date.today().year
    years = "".join(f'<option value="{v}"{" selected" if v == y + 1 else ""}>{v}</option>'
                    for v in range(y - 1, y + 4))
    return f"""
<section class="cp-hero">
<p class="cp-kicker">For placement teams</p>
<h1>See what your batch can apply to this week.</h1>
<p class="cp-lede">Your students see only the off-campus roles they are eligible for, read from each employer's own
hiring system and re-checked when they apply. You see how the whole batch is doing, without chasing each student.</p>
</section>

<section class="cp-try" aria-labelledby="cpTryH">
<h2 id="cpTryH">Try it with your batch</h2>
<form id="cpDemo" class="cp-row">
<label>Graduating year<select name="batch">{years}</select></label>
<label>Degree<select name="degree">{_options(DEGREES, "btech")}</select></label>
<label>Branch<select name="branch">{_options(BRANCHES, "cse")}</select></label>
<label>Students<input name="students" type="number" min="10" max="1000" value="120" inputmode="numeric"></label>
<button type="submit" class="cp-btn">Show the dashboard</button>
</form>
<p class="cp-note">Eligibility uses graduating year, degree and branch only. There is no CGPA or backlog filter.</p>
</section>

<section id="cpDash" class="cp-dash" aria-live="polite" hidden>
<div class="cp-ribbon" role="note"><b>Sample data.</b> Every number below is made up to show the layout. Your real
numbers appear once your pilot starts, and only at batch level.</div>
<h2 id="cpDashH">Sample dashboard</h2>
<div class="cp-stats" id="cpStats"></div>
<div class="cp-grid">
<div class="cp-card"><h3>Applications by role type</h3><div id="cpCats"></div></div>
<div class="cp-card"><h3>Why a role was not open to them</h3><div id="cpWhy"></div></div>
<div class="cp-card"><h3>Applications per week</h3><div id="cpWeeks" class="cp-weeks"></div></div>
<div class="cp-card"><h3>What happened next</h3><div id="cpOut"></div>
<p class="cp-small">Students mark replies, interviews and offers in their tracker. Shown once enough are logged.</p></div>
</div>
<div class="cp-card cp-mail"><h3>The weekly email to your placement officer</h3>
<p class="cp-small">Arrives on the same weekday every week. The numbers match the dashboard.</p>
<p class="cp-subj" id="cpSubj"></p><p id="cpBody"></p></div>
</section>

<section class="cp-how">
<h2>How a 90-day pilot works</h2>
<ol>
<li><b>One batch, up to {PILOT_MAX_STUDENTS} students.</b> You get an invite link and a one-line message to forward to them.</li>
<li><b>Students join in a minute.</b> They pick graduating year, degree and branch, and see eligible roles at once. They pay nothing while the pilot or licence runs, and never see a paywall.</li>
<li><b>Every week</b> your placement officer gets a summary email, and the dashboard shows students active, applications by role type, open roles per branch and the most common reasons a role was not open to them.</li>
<li><b>Before day 60</b> we ask whether you want to continue with an annual licence. If you stop, students keep a free account with their saved roles and tracker.</li>
</ol>
<h2>Privacy</h2>
<p>The dashboard shows batch-level numbers only. A single student's activity appears only if that student has agreed.
Students sign in with Google, LinkedIn or email. We never sell student data.</p>
</section>

<section id="pilot" class="cp-pilot" aria-labelledby="cpPilotH">
<h2 id="cpPilotH">Start a 90-day pilot</h2>
<p>Leave your details and we will call within one working day with the pilot terms. No payment on this page.</p>
<form id="cpPilot" class="cp-form" novalidate>
<label>Your name<input name="name" autocomplete="name" required maxlength="120"></label>
<label>College or institute<input name="college" autocomplete="organization" required maxlength="200"></label>
<label>Contact number<input name="phone" type="tel" autocomplete="tel" required maxlength="32"></label>
<label>Email (optional)<input name="email" type="email" autocomplete="email" maxlength="254"></label>
<label>Your role (optional)<input name="role" maxlength="80" placeholder="Placement officer, dean, ..."></label>
<label class="cp-wide">Anything we should know (optional)<textarea name="note" maxlength="600" rows="3"></textarea></label>
<input type="text" name="_honey" tabindex="-1" autocomplete="off" class="cp-honey" aria-hidden="true">
<button type="submit" class="cp-btn">Start a 90-day pilot</button>
<p id="cpPilotStatus" class="cp-status" role="status"></p>
</form>
</section>
<script>{PAGE_JS}</script>
"""


PAGE_CSS = """
.cp-hero,.cp-try,.cp-dash,.cp-how,.cp-pilot{max-width:960px;margin:0 auto;padding:0 16px;scroll-margin-top:84px}
.cp-hero{padding-top:40px}
.cp-kicker{font-weight:700;text-transform:uppercase;letter-spacing:.06em;font-size:12px;color:var(--link);margin:0 0 8px}
.cp-hero h1{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(28px,5vw,44px);line-height:1.1;margin:0 0 14px}
.cp-lede{font-size:18px;line-height:1.5;max-width:46em;margin:0 0 28px}
.cp-try h2,.cp-dash h2,.cp-how h2,.cp-pilot h2{font-family:'Bricolage Grotesque',sans-serif;font-size:22px;margin:28px 0 12px}
.cp-row{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end}
.cp-row label,.cp-form label{display:flex;flex-direction:column;gap:4px;font-size:13px;font-weight:600}
.cp-row select,.cp-row input,.cp-form input,.cp-form textarea{font:inherit;font-weight:400;padding:9px 10px;border:1.5px solid var(--line);
  border-radius:10px;background:var(--surface);color:var(--text);min-width:0}
.cp-row input{width:7em}
.cp-btn{font:inherit;font-weight:700;padding:10px 18px;border-radius:999px;border:1.5px solid var(--line);background:var(--lime);color:#14110F;cursor:pointer}
.cp-btn:disabled{opacity:.6;cursor:wait}
.cp-note,.cp-small{font-size:13px;color:var(--muted)}
.cp-ribbon{margin:24px 0 0;padding:10px 14px;border-radius:12px;border:1.5px dashed var(--line);background:var(--surface-2)}
.cp-stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}
.cp-stat,.cp-card{border:1.5px solid var(--line);border-radius:14px;background:var(--surface);padding:14px}
.cp-stat b{display:block;font-size:26px;font-family:'Bricolage Grotesque',sans-serif}
.cp-stat span{font-size:13px;color:var(--muted)}
.cp-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px;margin-top:12px}
.cp-card h3{font-size:15px;margin:0 0 10px}
.cp-bar{display:grid;grid-template-columns:minmax(0,1fr) 3.2em;gap:4px 8px;align-items:center;font-size:13px;margin:0 0 8px}
.cp-bar i{grid-column:1/-1;display:block;height:8px;border-radius:4px;background:var(--violet)}
.cp-weeks{display:flex;align-items:flex-end;gap:6px;height:110px;margin-top:26px}
.cp-weeks div{flex:1;background:var(--violet);border-radius:6px 6px 0 0;min-height:4px;position:relative}
.cp-weeks div span{position:absolute;top:-18px;left:0;right:0;text-align:center;font-size:11px}
.cp-mail{margin-top:12px}
.cp-subj{font-weight:700}
.cp-how ol{padding-left:20px;line-height:1.55}
.cp-how li{margin:0 0 8px}
.cp-pilot{padding-bottom:64px}
.cp-form{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;max-width:720px}
.cp-form .cp-wide{grid-column:1/-1}
.cp-form .cp-btn{justify-self:start}
.cp-status{grid-column:1/-1;margin:0;font-size:14px}
.cp-honey{position:absolute;left:-9999px;width:1px;height:1px;opacity:0}
"""

PAGE_JS = r"""
(function(){
  function $(id){return document.getElementById(id);}
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});}
  function n(v){return Number(v).toLocaleString('en-IN');}
  var last=null;
  function bars(rows,key,val,unit){
    var max=Math.max.apply(null,rows.map(function(r){return r[val];}))||1;
    return rows.map(function(r){return '<div class="cp-bar"><span>'+esc(r[key].charAt(0).toUpperCase()+r[key].slice(1))+'</span><b>'+n(r[val])+(unit||'')+'</b><i style="width:'+Math.max(3,Math.round(100*r[val]/max))+'%"></i></div>';}).join('');
  }
  function render(d){
    last=d;
    $('cpDashH').textContent='Sample dashboard: '+d.label;
    $('cpStats').innerHTML=[[d.joined+' of '+d.students,'students joined'],[n(d.active),'active this week'],
      [n(d.applications),'applications opened this week'],[n(d.open_roles),'open roles they are eligible for']]
      .map(function(s){return '<div class="cp-stat"><b>'+s[0]+'</b><span>'+s[1]+'</span></div>';}).join('');
    $('cpCats').innerHTML=bars(d.by_category,'category','applications');
    $('cpWhy').innerHTML=bars(d.not_eligible,'reason','share','%');
    var w=d.weekly_applications, mx=Math.max.apply(null,w)||1;
    $('cpWeeks').innerHTML=w.map(function(v,i){return '<div style="height:'+Math.round(100*v/mx)+'%" title="Week '+(i+1)+'"><span>'+n(v)+'</span></div>';}).join('');
    $('cpOut').innerHTML=bars([{k:'replies',v:d.outcomes.replies},{k:'interviews',v:d.outcomes.interviews},{k:'offers',v:d.outcomes.offers}],'k','v');
    $('cpSubj').textContent='Subject: '+d.email.subject;
    $('cpBody').textContent=d.email.body;
    $('cpDash').hidden=false;
  }
  var demo=$('cpDemo');
  if(demo) demo.addEventListener('submit',function(e){
    e.preventDefault();
    var q=new URLSearchParams(new FormData(demo)).toString();
    fetch('/api/campus/sample?'+q,{headers:{'Accept':'application/json'}}).then(function(r){return r.json();})
      .then(function(d){render(d); $('cpDash').scrollIntoView({behavior:'smooth',block:'start'});})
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
