"""Campus pilot seats (BL-22 slice 2, part A): an institution's cohort, its invite link, and the
student seats that open the full feed while the pilot runs. Spec: docs/plan/bl-22-campus-pilot.md.

- A cohort is one institution's pilot: a display name, a batch year, the degrees and branches it
  covers, a seat limit (300 for a pilot), start and end dates, and an invite token. The token is
  revocable (is_active) and rotatable; it is the only thing a student needs.
- A seat is one student in one cohort. Seats are ended, never deleted. A seat never grants intel
  or analyst access: it only makes the student's feed and alerts Pro-equivalent while the cohort
  is active and today is inside its dates (`active_seat`).
- Eligibility inside the pilot is batch year, degree and branch only. No CGPA or backlogs, ever.
"""
from __future__ import annotations

import datetime
import html
import json
import re
import secrets

import campus

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS campus_cohorts (
    id          SERIAL PRIMARY KEY,
    org_id      INTEGER,
    name        TEXT NOT NULL,
    token       TEXT UNIQUE NOT NULL,
    batch_year  INTEGER,
    degrees     TEXT[] NOT NULL DEFAULT '{}',
    branches    TEXT[] NOT NULL DEFAULT '{}',
    seat_limit  INTEGER NOT NULL DEFAULT 300,
    starts_on   DATE NOT NULL DEFAULT CURRENT_DATE,
    ends_on     DATE NOT NULL,
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by  TEXT
);
CREATE TABLE IF NOT EXISTS campus_seats (
    id                 SERIAL PRIMARY KEY,
    cohort_id          INTEGER NOT NULL REFERENCES campus_cohorts(id) ON DELETE CASCADE,
    clerk_id           TEXT NOT NULL,
    batch_year         INTEGER,
    degree             TEXT,
    branch             TEXT,
    joined_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at           TIMESTAMPTZ,
    consent_individual BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (cohort_id, clerk_id)
);
CREATE INDEX IF NOT EXISTS idx_campus_seats_clerk ON campus_seats (clerk_id) WHERE ended_at IS NULL;
-- Part B (campus_report.py): the officer's report link, weekly address and syllabus skills.
ALTER TABLE campus_cohorts ADD COLUMN IF NOT EXISTS officer_token TEXT;
ALTER TABLE campus_cohorts ADD COLUMN IF NOT EXISTS report_email TEXT;
ALTER TABLE campus_cohorts ADD COLUMN IF NOT EXISTS last_report_at TIMESTAMPTZ;
ALTER TABLE campus_cohorts ADD COLUMN IF NOT EXISTS syllabus_skills TEXT[];
-- Where its students look for work: a location_scope key as ingest stores it ("india", "my"), not an ISO code.
ALTER TABLE campus_cohorts ADD COLUMN IF NOT EXISTS country TEXT NOT NULL DEFAULT 'india';
-- An organisation admin can close the open report link: its seats read the same page in their workspace.
ALTER TABLE campus_cohorts ADD COLUMN IF NOT EXISTS link_off BOOLEAN NOT NULL DEFAULT FALSE;
CREATE UNIQUE INDEX IF NOT EXISTS idx_campus_cohorts_officer ON campus_cohorts (officer_token);
"""

PILOT_DAYS = 15
SEAT_LIMIT = 300
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_COLS = "id, org_id, name, token, batch_year, degrees, branches, seat_limit, starts_on, ends_on, is_active, country"


def _row(r) -> dict | None:
    if not r:
        return None
    keys = [c.strip() for c in _COLS.split(",")]
    d = dict(zip(keys, r))
    d["degrees"], d["branches"] = list(d["degrees"] or []), list(d["branches"] or [])
    return d


def _clean_list(v) -> list:
    if isinstance(v, str):
        v = v.split(",")
    return sorted({str(x).strip()[:80] for x in (v or []) if str(x).strip()})


def _fold(v) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(v or "").lower()).strip()


def canon(value, allowed: dict) -> str | None:
    """The stored key for a branch or degree given as its key or its label in any case ("cse", "CSE",
    "Computer science"), or None when it is neither."""
    want = _fold(value)
    if not want:
        return None
    for key, label in allowed.items():
        if want in (_fold(key), _fold(label)):
            return key
    return None


def canon_list(values, allowed: dict, what: str) -> list:
    """Keys for every value, or ValueError naming the allowed ones. A label nobody maps would silently
    count every entry-level role in the report, so it is refused when the cohort is made."""
    out = []
    for v in _clean_list(values):
        key = canon(v, allowed)
        if key is None:
            raise ValueError(f"Unknown {what} \"{v}\". Use one of: "
                             + ", ".join(f"{k} ({label})" for k, label in allowed.items()) + ".")
        if key not in out:
            out.append(key)
    return out


def label(value, allowed: dict) -> str:
    return allowed.get(canon(value, allowed) or "", value)


def country_name(key) -> str | None:
    """The name of a country the job index knows, or None."""
    from labour_market import COUNTRY_NAMES
    return COUNTRY_NAMES.get(key)


def create_cohort(cur, name: str, ends_on: datetime.date | None = None, batch_year: int | None = None,
                  degrees=(), branches=(), seat_limit: int = SEAT_LIMIT, org_id: int | None = None,
                  created_by: str | None = None, today: datetime.date | None = None, country: str = "india") -> dict:
    name = (name or "").strip()[:120]
    if not name:
        raise ValueError("A cohort needs the institution's display name.")
    degrees = canon_list(degrees, campus.DEGREES, "degree")
    branches = canon_list(branches, campus.BRANCHES, "branch")
    today = today or datetime.date.today()
    ends_on = ends_on or today + datetime.timedelta(days=PILOT_DAYS)
    if ends_on <= today:
        raise ValueError("ends_on must be after today.")
    if not (1 <= int(seat_limit) <= 20000):
        raise ValueError("seat_limit must be between 1 and 20000.")
    if not country_name(country):
        raise ValueError("country must be a key the job index uses, such as india, my, nz, ca, uk or us.")
    cur.execute(f"""INSERT INTO campus_cohorts (org_id, name, token, batch_year, degrees, branches, seat_limit,
                        starts_on, ends_on, created_by, country)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING {_COLS}""",
                (org_id, name, secrets.token_urlsafe(18), batch_year, degrees, branches,
                 int(seat_limit), today, ends_on, created_by, country))
    return _row(cur.fetchone())


def by_token(cur, token: str, today: datetime.date | None = None) -> dict | None:
    """The cohort an invite link opens, or None when the token is unknown, revoked or out of dates."""
    if not token or not TOKEN_RE.match(token):
        return None
    today = today or datetime.date.today()
    cur.execute(f"SELECT {_COLS} FROM campus_cohorts WHERE token = %s", (token,))
    c = _row(cur.fetchone())
    if not c or not c["is_active"] or not (c["starts_on"] <= today <= c["ends_on"]):
        return None
    return c


def join(cur, token: str, clerk_id: str, batch_year=None, degree: str = "", branch: str = "",
         today: datetime.date | None = None) -> tuple[bool, str, dict | None]:
    """(ok, message, cohort). Idempotent: joining again keeps the seat and updates its batch."""
    if not clerk_id:
        return False, "Sign in to join.", None
    c = by_token(cur, token, today)
    if not c:
        return False, "This invite link has ended or is not valid. Ask your placement cell for a new one.", None
    degree, branch = (degree or "").strip()[:80], (branch or "").strip()[:80]
    # Keys are stored; a cohort made before keys were enforced may hold labels, so compare the keys.
    degree = canon(degree, campus.DEGREES) or degree
    branch = canon(branch, campus.BRANCHES) or branch
    if c["degrees"] and degree not in {canon(d, campus.DEGREES) or d for d in c["degrees"]}:
        return False, "Pick your degree from the list.", c
    if c["branches"] and branch not in {canon(b, campus.BRANCHES) or b for b in c["branches"]}:
        return False, "Pick your branch from the list.", c
    try:
        by = int(batch_year) if batch_year not in (None, "") else c["batch_year"]
    except (TypeError, ValueError):
        return False, "Pick your graduating year.", c
    # Lock the cohort so two students cannot both take the last seat.
    cur.execute("SELECT id FROM campus_cohorts WHERE id = %s FOR UPDATE", (c["id"],))
    cur.execute("SELECT id, ended_at FROM campus_seats WHERE cohort_id = %s AND clerk_id = %s", (c["id"], clerk_id))
    mine = cur.fetchone()
    if mine and mine[1] is None:
        cur.execute("UPDATE campus_seats SET batch_year = %s, degree = %s, branch = %s WHERE id = %s",
                    (by, degree or None, branch or None, mine[0]))
        return True, f"You are in {c['name']}'s pilot.", c
    cur.execute("SELECT COUNT(*) FROM campus_seats WHERE cohort_id = %s AND ended_at IS NULL", (c["id"],))
    if cur.fetchone()[0] >= c["seat_limit"]:
        return False, "Every seat in this pilot is taken. Ask your placement cell.", c
    if mine:
        cur.execute("""UPDATE campus_seats SET ended_at = NULL, joined_at = NOW(), batch_year = %s, degree = %s,
                       branch = %s WHERE id = %s""", (by, degree or None, branch or None, mine[0]))
    else:
        cur.execute("""INSERT INTO campus_seats (cohort_id, clerk_id, batch_year, degree, branch)
                       VALUES (%s, %s, %s, %s, %s)""", (c["id"], clerk_id, by, degree or None, branch or None))
    return True, f"You are in {c['name']}'s pilot.", c


def active_seat(cur, clerk_id: str, today: datetime.date | None = None) -> dict | None:
    """{"cohort_id", "name", "ends_on"} while this person holds a seat in a running pilot."""
    if not clerk_id:
        return None
    today = today or datetime.date.today()
    cur.execute("""SELECT c.id, c.name, c.ends_on FROM campus_seats s JOIN campus_cohorts c ON c.id = s.cohort_id
                   WHERE s.clerk_id = %s AND s.ended_at IS NULL AND c.is_active
                     AND c.starts_on <= %s AND c.ends_on >= %s
                   ORDER BY c.ends_on DESC LIMIT 1""", (clerk_id, today, today))
    r = cur.fetchone()
    return {"cohort_id": r[0], "name": r[1], "ends_on": r[2].isoformat()} if r else None


def effective_tier(plan_tier: str, seat: dict | None) -> str:
    """A running pilot seat is Pro for the feed and alerts; it never lowers a paid tier and
    never grants Ultimate (referrals) or anything beyond the feed."""
    tier = (plan_tier or "free").lower()
    return "pro" if seat and tier not in ("pro", "ultimate") else tier


def admin_list(cur) -> list:
    cur.execute(f"""SELECT {_COLS}, (SELECT COUNT(*) FROM campus_seats s WHERE s.cohort_id = c.id AND s.ended_at IS NULL)
                    FROM campus_cohorts c ORDER BY created_at DESC LIMIT 200""")
    out = []
    for r in cur.fetchall():
        d = _row(r[:-1])
        d["seats_taken"] = r[-1]
        d["starts_on"], d["ends_on"] = d["starts_on"].isoformat(), d["ends_on"].isoformat()
        out.append(d)
    return out


def set_active(cur, cohort_id: int, active: bool, rotate: bool = False) -> bool:
    if rotate:
        cur.execute("UPDATE campus_cohorts SET is_active = %s, token = %s, officer_token = %s WHERE id = %s",
                    (active, secrets.token_urlsafe(18), secrets.token_urlsafe(24), cohort_id))
    else:
        cur.execute("UPDATE campus_cohorts SET is_active = %s WHERE id = %s", (active, cohort_id))
    return cur.rowcount == 1


_REPORT_COLS = _COLS + ", officer_token, report_email, last_report_at, syllabus_skills, link_off"


def _report_row(r) -> dict | None:
    if not r:
        return None
    d = dict(zip([c.strip() for c in _REPORT_COLS.split(",")], r))
    d["degrees"], d["branches"] = list(d["degrees"] or []), list(d["branches"] or [])
    return d


def by_officer_token(cur, token: str) -> dict | None:
    """The cohort behind a report link. A revoked cohort's report is closed too, and so is one whose link its
    organisation turned off; an ended one is still readable."""
    if not TOKEN_RE.match(token or ""):
        return None
    cur.execute(f"SELECT {_REPORT_COLS} FROM campus_cohorts WHERE officer_token = %s AND is_active AND NOT link_off", (token,))
    return _report_row(cur.fetchone())


def running(cur, today: datetime.date | None = None) -> list:
    today = today or datetime.date.today()
    cur.execute(f"""SELECT {_REPORT_COLS} FROM campus_cohorts
                    WHERE is_active AND starts_on <= %s AND ends_on >= %s ORDER BY id""", (today, today))
    return [_report_row(r) for r in cur.fetchall()]


def of_org(cur, org_id: int) -> list:
    """An organisation's cohorts, newest first. Revoked ones are left out; ended ones stay readable."""
    cur.execute(f"SELECT {_REPORT_COLS} FROM campus_cohorts WHERE org_id = %s AND is_active ORDER BY starts_on DESC, id DESC LIMIT 20", (org_id,))
    return [_report_row(r) for r in cur.fetchall()]


def set_report(cur, cohort_id: int, email: str | None = None) -> str | None:
    """Give a cohort its report link (if it has none) and, when passed, its weekly address."""
    if email is not None:
        cur.execute("UPDATE campus_cohorts SET report_email = %s WHERE id = %s", (email.strip()[:254] or None, cohort_id))
    cur.execute("""UPDATE campus_cohorts SET officer_token = COALESCE(officer_token, %s)
                   WHERE id = %s RETURNING officer_token""", (secrets.token_urlsafe(24), cohort_id))
    r = cur.fetchone()
    return r[0] if r else None


def join_url(base: str, cohort: dict) -> str:
    return f"{base}/campus/join/{cohort['token']}"


# ------------------------------------------------------------------------------------ page
def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


CSS = """
.cj{max-width:560px;margin:0 auto;padding:36px 0 20px}
.cj h1{font:800 clamp(30px,5vw,44px)/1.08 'Bricolage Grotesque',sans-serif;margin:0 0 12px}
.cj p{font-size:17px;line-height:1.55}
.cj form{display:grid;gap:14px;margin:22px 0 10px;border:2px solid var(--text);background:var(--surface);padding:20px}
.cj label{display:grid;gap:6px;font-weight:700}
.cj select{padding:10px;border:1.5px solid var(--line-soft,#888);background:var(--bg);color:var(--text);font:inherit;min-height:44px}
.cj .note{font-size:14px;color:var(--muted)}
"""


def render_join(cohort: dict | None) -> dict:
    """The page an invite link opens. The choices are stored in the browser and claimed by the app
    after sign-in (POST /api/campus/join), the way a referral link is."""
    if not cohort:
        body = (f"<style>{CSS}</style><div class=\"cj\"><h1>This invite link has ended</h1>"
                "<p>Ask your placement cell for a new link. You can still use Employed on the free plan.</p>"
                '<p><a class="btn primary" href="/">Open Employed</a></p></div>')
        return {"title": "Invite link ended", "body": body, "found": False}
    year = cohort["batch_year"]
    years = [year] if year else list(range(datetime.date.today().year, datetime.date.today().year + 5))
    def sel(name, title, opts):
        if not opts:
            return ""          # the cohort does not restrict this field
        return (f'<label>{_e(title)}<select name="{name}" required><option value="">Choose</option>'
                + "".join(f'<option value="{_e(v)}">{_e(t)}</option>' for v, t in opts) + "</select></label>")

    def choices(values, allowed):
        return [(canon(v, allowed) or v, label(v, allowed)) for v in values]
    form = (sel("batch_year", "Graduating year", [(str(y), str(y)) for y in years])
            + sel("degree", "Degree", choices(cohort["degrees"], campus.DEGREES))
            + sel("branch", "Branch", choices(cohort["branches"], campus.BRANCHES)))
    # Inside <script>: escape every "<" so no name can close the tag or open a comment.
    data = json.dumps({"token": cohort["token"], "name": cohort["name"]}).replace("<", "\\u003c")
    body = f"""<style>{CSS}</style><div class="cj">
<h1>{_e(cohort['name'])} placement pilot</h1>
<p>Every live role you are eligible for, read from employers' own career pages, with nothing behind a paywall
until {_e(cohort['ends_on'].strftime('%-d %B %Y') if hasattr(cohort['ends_on'], 'strftime') else cohort['ends_on'])}.</p>
<form id="cjForm">{form}<button class="btn primary" type="submit">Join and sign in</button>
<p class="note">Your college sees totals for the batch, never your name or applications, unless you agree to it later.
Nobody asks for your CGPA.</p></form></div>
<script>(function(){{var d={data};var f=document.getElementById("cjForm");
f.addEventListener("submit",function(e){{e.preventDefault();var v={{token:d.token,name:d.name}};
new FormData(f).forEach(function(x,k){{v[k]=x;}});
try{{localStorage.setItem("guaq.campusJoin",JSON.stringify(v));}}catch(err){{}}
location.href="/?campus=1";}});}})();</script>"""
    return {"title": f"{cohort['name']} placement pilot", "body": body, "found": True}
