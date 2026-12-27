"""The campus pilot's batch report (BL-22 slice 2, part B): one page per cohort and a weekly email
built from the same numbers. Spec: docs/plan/bl-22-campus-pilot.md.

Aggregates only. A count of students under MIN_CELL is never shown, a skill share is shown only
when at least MIN_CELL students have a resume, and there is no per-student row anywhere (that
waits for reviewed consent wording). The page is opened by a capability link (officer_token),
noindex, rotated with the invite link.

Weekly email (Monday, from the edge crontab):
    docker exec job-scraper-dashboard python /app/campus_report.py [--dry-run]
"""
from __future__ import annotations

import datetime
import html
import logging
import os
import sys

import analytics
import apply_tracking
import campus
import campus_seats
import hierarchical_tagger
import job_hubs

log = logging.getLogger("job_scraper.campus_report")
MIN_CELL = 5
TOP_SKILLS = 12
ENTRY = ("internship", "new_grad", "junior")
SYLLABUS_MAX_CHARS = 200_000
RESEND_AFTER = datetime.timedelta(days=6)

# The posting categories each branch is read against. "other" reads every entry-level posting.
BRANCH_CATEGORIES = {
    "cse": ("engineering/software", "engineering/infra", "engineering/security", "data_ai"),
    "it": ("engineering/software", "engineering/infra", "engineering/security", "data_ai"),
    "ai_ds": ("data_ai", "engineering/software"),
    "ece": ("engineering/hardware",),
    "eee": ("engineering/core_eng/energy", "engineering/hardware"),
    "mech": ("engineering/core_eng/mechanical", "engineering/core_eng/automotive",
             "engineering/core_eng/aerospace", "engineering/core_eng/industrial"),
    "civil": ("engineering/core_eng/civil",),
    "chem": ("engineering/core_eng/chemical",),
    "biotech": ("healthcare/biotech", "healthcare/pharma", "engineering/core_eng/biomedical_eng"),
    "commerce": ("finance",),
    "management": ("business", "operations", "people", "product"),
    "other": (),
}


def cell(n: int) -> int | None:
    """A student count fit to show, or None for "fewer than 5"."""
    return n if n >= MIN_CELL else None


def branch_cells(counts: dict) -> dict | None:
    """What each branch may show: its number, or None for "not shown". Hiding one branch is not enough
    when the exact joined total is on the same page: the total less the branches shown gives it back. So
    the next smallest branch is hidden with it, until what is hidden is at least two branches and
    MIN_CELL students together. A branch nobody joined says 0. None (no column at all) when nothing
    would be left to show."""
    held = {b: n for b, n in counts.items() if n > 0}
    hidden = {b for b, n in held.items() if n < MIN_CELL}
    for b in sorted((b for b in held if b not in hidden), key=lambda b: (held[b], b)):
        if not hidden or (len(hidden) >= 2 and sum(held[h] for h in hidden) >= MIN_CELL):
            break
        hidden.add(b)
    if held and len(hidden) == len(held):
        return None
    return {b: (None if b in hidden else n) for b, n in counts.items()}


def shown(n) -> str:
    return f"fewer than {MIN_CELL}" if n is None else f"{n:,}"


def _categories(branches) -> list:
    out: list = []
    for b in branches:
        cats = BRANCH_CATEGORIES.get(b, ())
        if not cats:
            return []                      # "other" or unknown: no narrowing
        out += [c for c in cats if c not in out]
    return out


def _entry_where(categories, country: str) -> tuple[str, list]:
    where = (f"{job_hubs.LIVE_DIRECT} AND role_type = ANY(%s) "
             "AND (location_scope = %s OR %s = ANY(location_scopes))")
    params: list = [list(ENTRY), country, country]
    if categories:
        where += " AND category_path LIKE ANY(%s)"
        params.append([c + "%" for c in categories])
    return where, params


def build(cur, cohort: dict, now: datetime.datetime | None = None) -> dict:
    """Every number on the page and in the email."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    week = now - datetime.timedelta(days=7)
    cur.execute("SELECT clerk_id, branch FROM campus_seats WHERE cohort_id = %s AND ended_at IS NULL",
                (cohort["id"],))
    seats = cur.fetchall()
    clerks = [c for c, _b in seats]
    branches: dict = {}
    for _c, b in seats:
        key = _key(b)
        branches[key] = branches.get(key, 0) + 1
    covered = sorted({_key(b) for b in cohort["branches"]} | set(branches))
    students = branch_cells({b: branches.get(b, 0) for b in covered})

    cur.execute("""SELECT COUNT(DISTINCT clerk_id) FROM device_profiles
                   WHERE clerk_id = ANY(%s) AND last_seen_at >= %s""", (clerks, week))
    active = cur.fetchone()[0]
    cur.execute("""SELECT COALESCE(j.role_type, 'other'), COUNT(*), COUNT(DISTINCT a.user_id),
                          COUNT(*) FILTER (WHERE a.updated_at >= %s)
                   FROM user_job_applications a JOIN users u ON u.id = a.user_id
                   JOIN jobs j ON j.id = a.job_id
                   WHERE u.clerk_id = ANY(%s) AND a.status = ANY(%s) GROUP BY 1 ORDER BY 2 DESC""",
                (week, clerks, list(apply_tracking.APPLIED_STATUSES)))
    applied = cur.fetchall()
    this_week = sum(r[3] for r in applied)
    by_type = [{"role_type": t, "applications": n} for t, n, people, _w in applied if people >= MIN_CELL]

    # Open entry-level roles for each branch the cohort covers (or has joined).
    open_roles = []
    for b in covered:
        where, params = _entry_where(_categories([b]), cohort["country"])
        cur.execute(f"SELECT COUNT(*) FROM jobs WHERE {where}", params)
        open_roles.append({"branch": b, "open": cur.fetchone()[0], "students": (students or {}).get(b)})

    where, params = _entry_where(_categories(covered), cohort["country"])
    cur.execute(f"SELECT COUNT(*) FROM jobs WHERE {where} AND cardinality(tech_stack) > 0", params)
    postings = cur.fetchone()[0]
    cur.execute(f"""SELECT skill, COUNT(*) FROM jobs, unnest(tech_stack) AS skill WHERE {where}
                    GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT %s""", params + [TOP_SKILLS])
    demanded = cur.fetchall()

    cur.execute("SELECT resume_text FROM users WHERE clerk_id = ANY(%s) AND COALESCE(resume_text, '') <> ''",
                (clerks,))
    resumes = [set(hierarchical_tagger.extract_skills((r[0] or "").lower())) for r in cur.fetchall()]
    enough = len(resumes) >= MIN_CELL
    syllabus = set(cohort.get("syllabus_skills") or ())
    skills = []
    for name, n in demanded:
        have = sum(name in s for s in resumes)
        share = round(100 * have / len(resumes)) if enough and have >= MIN_CELL else None
        demand = round(100 * n / postings) if postings else 0
        taught = (name in syllabus) if syllabus else None
        if taught is False and demand >= 20:
            action = "Add to a course or lab"
        elif taught and share is not None and share < demand / 2:
            action = "Taught, but few resumes show it"
        else:
            action = ""
        skills.append({"skill": name, "demand": demand, "resumes": share, "taught": taught, "action": action})

    return {"name": cohort["name"], "country": campus_seats.country_name(cohort["country"]), "joined": len(seats), "seat_limit": cohort["seat_limit"],
            "active": cell(active), "applications_week": this_week if cell(active) else None,
            "applications_by_type": by_type, "open_roles": open_roles, "by_branch": students is not None,
            "skills": skills, "link_may_add": link_may_add_syllabus(cohort),
            "postings_read": postings, "resumes": cell(len(resumes)), "has_syllabus": bool(syllabus),
            "ends_on": cohort["ends_on"], "as_of": now}


def link_may_add_syllabus(cohort: dict) -> bool:
    """The open link may add the first syllabus of a cohort no organisation owns. It never replaces one:
    whoever holds the link could otherwise change what the college is told it teaches."""
    return not cohort.get("org_id") and not cohort.get("syllabus_skills")


def store_syllabus(cur, cohort_id: int, text: str) -> int | None:
    """From the open link. Keeps only the skills the text names, never the text. None: this cohort has one already."""
    found = sorted(set(hierarchical_tagger.extract_skills((text or "")[:SYLLABUS_MAX_CHARS].lower())))
    cur.execute("""UPDATE campus_cohorts SET syllabus_skills = %s
                   WHERE id = %s AND org_id IS NULL AND COALESCE(cardinality(syllabus_skills), 0) = 0""", (found, cohort_id))
    return len(found) if cur.rowcount else None


def for_org(cur, org_id: int) -> list:
    """The same totals for the organisation's own seats, in the workspace. No student is in here, for any role."""
    out = []
    for c in campus_seats.of_org(cur, org_id):
        r = build(cur, c)
        out.append({**{k: r[k] for k in ("name", "country", "joined", "seat_limit", "active", "applications_week", "postings_read", "resumes",
                                         "has_syllabus", "by_branch", "skills")},
                    "id": c["id"], "link_on": not c["link_off"], "min_cell": MIN_CELL, "ends_on": r["ends_on"].isoformat(),
                    "as_of": r["as_of"].isoformat(), "by_type": r["applications_by_type"],
                    "branches": [{**b, "branch": _branch(b["branch"])} for b in r["open_roles"]]})
    return out


# ------------------------------------------------------------------------------------ page
def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _key(b) -> str:
    """A stored branch as its key. Older cohorts hold labels; one we do not know reads as "other"."""
    return campus_seats.canon(b, campus.BRANCHES) or "other"


def _branch(b: str) -> str:
    return campus_seats.label(b, campus.BRANCHES)


CSS = """
.cr{max-width:980px;margin:0 auto;padding:28px 0}
.cr h1{font:800 clamp(28px,4vw,40px)/1.1 'Bricolage Grotesque',sans-serif;margin:0 0 6px}
.cr h2{margin:28px 0 8px;font-size:21px}
.cr .tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin:16px 0}
.cr .tile{border:2px solid var(--text);background:var(--surface);padding:12px 14px}
.cr .tile b{display:block;font-size:26px}
.cr .scroll{overflow-x:auto}
.cr table{border-collapse:collapse;width:100%;font-size:15px}
.cr th,.cr td{border-bottom:1px solid var(--line-soft,#ccc);padding:8px 10px;text-align:left;vertical-align:top}
.cr .note{font-size:13px;color:var(--muted)}
.cr textarea{width:100%;box-sizing:border-box;min-height:140px;padding:10px;font:inherit;border:1.5px solid var(--line-soft,#888);background:var(--bg);color:var(--text)}
"""

JS = """(function(){var f=document.getElementById('syl');if(!f)return;f.addEventListener('submit',function(e){
e.preventDefault();var out=document.getElementById('sylOut');out.textContent='Reading...';
fetch('/api/campus/syllabus',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({token:f.dataset.token,text:f.elements.text.value})}).then(function(r){return r.json()})
.then(function(d){if(d.ok){location.reload()}else{out.textContent=d.error||'Could not read that.'}})
.catch(function(){out.textContent='Could not reach the server. Try again.'})})})();"""


def render(report: dict | None, token: str = "") -> dict:
    if not report:
        return {"found": False, "title": "Report link not found",
                "body": f'<style>{CSS}</style><div class="cr"><h1>This report link is not valid</h1>'
                        '<p>Ask your placement cell for the current link.</p></div>'}
    tiles = [(f"{report['joined']:,} of {report['seat_limit']:,}", "students joined"),
             (shown(report["active"]), "active in the last 7 days"),
             (shown(report["applications_week"]) if report["applications_week"] is not None else
              f"not shown below {MIN_CELL} active", "applications in the last 7 days")]
    body = [f"<style>{CSS}</style><div class=\"cr\"><h1>{_e(report['name'])}</h1>",
            f"<p class=\"note\">Batch report as of {report['as_of']:%d %b %Y}. Pilot ends "
            f"{report['ends_on']:%d %b %Y}. Counts of students under {MIN_CELL} are not shown, and no "
            "student is shown individually.</p><div class=\"tiles\">"]
    body += [f'<div class="tile"><b>{_e(v)}</b>{_e(k)}</div>' for v, k in tiles]
    by_branch = report.get("by_branch", True)
    body.append("</div><h2>Open entry-level roles in " + _e(report.get("country", "India")) + ", by branch</h2><div class=\"scroll\"><table>"
                "<thead><tr><th>Branch</th><th>Open now</th>"
                + ("<th>Students joined</th>" if by_branch else "") + "</tr></thead><tbody>")
    body += [f"<tr><td>{_e(_branch(r['branch']))}</td><td>{r['open']:,}</td>"
             + (f"<td>{'not shown' if r['students'] is None else format(r['students'], ',')}</td>" if by_branch else "")
             + "</tr>" for r in report["open_roles"]]
    body.append("</tbody></table></div>")
    if by_branch and any(r["students"] is None for r in report["open_roles"]):
        body.append(f'<p class="note">Not shown: a branch with under {MIN_CELL} students, and the next smallest, '
                    "so neither can be worked out from the total.</p>")
    if report["applications_by_type"]:
        body.append("<h2>Applications by role type</h2><div class=\"scroll\"><table><tbody>")
        body += [f"<tr><td>{_e(r['role_type'].replace('_', ' '))}</td><td>{r['applications']:,}</td></tr>"
                 for r in report["applications_by_type"]]
        body.append("</tbody></table></div>")
    body.append(f"<h2>What employers ask, what resumes show, what is taught</h2><p class=\"note\">From "
                f"{report['postings_read']:,} live entry-level postings that name skills. Resume shares need "
                f"at least {MIN_CELL} students with a resume, and {MIN_CELL} showing the skill.</p>"
                "<div class=\"scroll\"><table><thead><tr><th>Skill</th><th>Postings asking</th>"
                "<th>Resumes showing</th><th>In the syllabus</th><th>Next step</th></tr></thead><tbody>")
    for s in report["skills"]:
        if s["resumes"] is not None:
            resumes = f"{s['resumes']}%"
        else:
            resumes = "too few resumes" if report["resumes"] is None else f"fewer than {MIN_CELL} students"
        taught = {None: "not uploaded", True: "yes", False: "not found"}[s["taught"]]
        body.append(f"<tr><td>{_e(s['skill'])}</td><td>{s['demand']}%</td><td>{resumes}</td>"
                    f"<td>{taught}</td><td>{_e(s['action'])}</td></tr>")
    if not report["skills"]:
        body.append('<tr><td colspan="5">No live postings for these branches name skills yet.</td></tr>')
    body.append("</tbody></table></div>")
    if not report.get("link_may_add", True):
        body.append("<h2>Your syllabus</h2><p class=\"note\">Changed in your organisation's workspace. No workspace yet? "
                    "Write to <a href=\"mailto:hello@guaqai.me\">hello@guaqai.me</a>.</p></div>")
        return {"found": True, "title": f"{report['name']}: batch report", "body": "".join(body)}
    body.append("<h2>Add your syllabus</h2>"
                "<p class=\"note\">Paste the course list and topics. We keep only the skill names we "
                "recognise in it, not the text.</p>"
                f"<form id=\"syl\" data-token=\"{_e(token)}\"><textarea name=\"text\" required "
                f"maxlength=\"{SYLLABUS_MAX_CHARS}\" aria-label=\"Syllabus text\"></textarea>"
                "<p><button class=\"btn primary\" type=\"submit\">Read syllabus</button> "
                f"<span id=\"sylOut\" role=\"status\"></span></p></form></div><script>{JS}</script>")
    return {"found": True, "title": f"{report['name']}: batch report", "body": "".join(body)}


def report_url(base: str, cohort: dict) -> str:
    if cohort.get("link_off"):
        return f"{base}/?view=intel#intel/edu_report"
    return f"{base}/campus/report/{cohort['officer_token']}"


# ------------------------------------------------------------------------------------ weekly
def email_text(report: dict, url: str) -> tuple[str, str, str]:
    applications = report["applications_week"]
    subject = (f"Your college: {shown(report['active'])} students active, {applications:,} applications this week"
               if applications is not None else
               f"Your college: {report['joined']:,} students joined so far")
    top = [s["skill"] for s in report["skills"] if s["action"]][:3]
    lines = [f"{report['joined']:,} of {report['seat_limit']:,} students have joined.",
             f"Active in the last 7 days: {shown(report['active'])}."]
    if applications is not None:
        lines.append(f"Applications in the last 7 days: {applications:,}.")
    lines += [f"Open entry-level roles, {_branch(r['branch'])}: {r['open']:,}." for r in report["open_roles"]]
    if top:
        lines.append("Skills to act on: " + ", ".join(top) + ".")
    text = "\n".join(lines) + f"\n\nFull report: {url}\n\nReply to this email to stop these."
    page = ("<!doctype html><html><body style=\"font-family:system-ui,sans-serif\">"
            + "".join(f"<p>{_e(x)}</p>" for x in lines)
            + f"<p><a href=\"{_e(url)}\">Full report</a></p><p>Reply to this email to stop these.</p></body></html>")
    return subject, text, page


def run(conn, base: str, now: datetime.datetime | None = None, dry_run: bool = False, send=None) -> dict:
    """One email per running cohort that has a report address, at most once in six days."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if send is None:
        import email_alerts
        send = email_alerts.send_campaign
    out = {"due": 0, "sent": 0, "failed": 0}
    with conn.cursor() as cur:
        cur.execute(campus_seats.SCHEMA_SQL)
        conn.commit()
        for cohort in campus_seats.running(cur, now.date()):
            if not cohort["report_email"] or (cohort["last_report_at"] and
                                              now - cohort["last_report_at"] < RESEND_AFTER):
                continue
            out["due"] += 1
            if dry_run:
                continue
            subject, text, page = email_text(build(cur, cohort, now), report_url(base, cohort))
            try:
                send(cohort["report_email"], subject, text, page)
            except Exception as ex:  # noqa: BLE001
                out["failed"] += 1
                log.error("campus report for cohort %s failed: %s", cohort["id"], ex)
                continue
            cur.execute("UPDATE campus_cohorts SET last_report_at = %s WHERE id = %s", (now, cohort["id"]))
            conn.commit()
            analytics.capture("weekly_report_sent", "campus-admin", institution_id=cohort["id"])
            out["sent"] += 1
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    import psycopg2
    _conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        print(run(_conn, os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/"),
                  dry_run="--dry-run" in sys.argv[1:]))
    finally:
        _conn.close()
