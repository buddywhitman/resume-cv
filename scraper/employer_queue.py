"""The applicant queue employers work through, and the record of what they decided.

THE RULES
---------
1. THE ORDER IS THE TIME SOMEONE HAS WAITED. Nothing about their evidence or answers is read when
   sorting; those are filters a person applies and can see.
2. A PERSON DECIDES, ONE APPLICANT AT A TIME. No call here takes a list of applicants, and none
   writes to the ATS.
3. NOTHING IS OVERWRITTEN. A decision, a change of mind and an undo are each a new row
   (employer_decisions); opening an applicant writes a row too (employer_access_log).
4. NAMES AND ANSWERS ARE NOT STORED. They are read from the ATS when someone looks, and held in
   this process for fifteen minutes (employer_pilot.hold_live).
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlsplit

import employer_pilot as pilot
import evidence_share

PAGE = 25
DECIDES = ("org_admin", "analyst")
CLOSED = {"archived", "hired", "rejected", "accepted"}
OUTCOMES = ("meet", "hold", "decline")
MIN_TIMED = 10          # below this many timed decisions no median is shown
_LATEST = """SELECT DISTINCT ON (d.application_id) d.application_id,d.id,d.kind,d.reason,d.at,d.actor_label
             FROM employer_decisions d
             WHERE d.org_id=%s AND d.ashby_job_id=%s AND d.kind = ANY(%s)
               AND NOT EXISTS (SELECT 1 FROM employer_decisions u WHERE u.undoes=d.id)
             ORDER BY d.application_id,d.id DESC"""


def _is_open(status):
    return str(status or "").casefold() not in CLOSED


def roles(conn, org_id):
    """Every role with how many people are waiting on it, the longest wait first."""
    with conn.cursor() as cur:
        cur.execute("""SELECT r.ashby_job_id,r.title,r.active,r.last_sync,r.sync_state,r.closed_at,r.policy,
                              COUNT(a.application_id) AS applications,
                              COUNT(a.application_id) FILTER (WHERE w.waiting) AS waiting,
                              MIN(a.submitted_at) FILTER (WHERE w.waiting) AS oldest
                       FROM employer_roles r
                       LEFT JOIN employer_applications a
                         ON a.org_id=r.org_id AND a.ashby_job_id=r.ashby_job_id
                       LEFT JOIN LATERAL (SELECT lower(a.ats_status) <> ALL(%s) AND NOT EXISTS (
                             SELECT 1 FROM employer_decisions d
                             WHERE d.org_id=a.org_id AND d.application_id=a.application_id
                               AND d.kind = ANY(%s)
                               AND NOT EXISTS (SELECT 1 FROM employer_decisions u WHERE u.undoes=d.id)
                         ) AS waiting) w ON TRUE
                       WHERE r.org_id=%s GROUP BY r.org_id,r.ashby_job_id
                       ORDER BY r.active DESC, oldest NULLS LAST, r.title""",
                    (list(CLOSED), list(OUTCOMES), org_id))
        return pilot._rows(cur)


def requirement_counts(checks):
    counts = {"meets": 0, "review": 0, "read": 0, "unknown": 0, "unreadable": 0}
    for check in checks or []:
        counts[check["status"]] = counts.get(check["status"], 0) + 1
    return counts


def _rows(conn, org_id, role):
    with conn.cursor() as cur:
        cur.execute("""SELECT application_id,ats_status,ats_stage,submitted_at,referral_verified,
                              findings->'eligibility' AS checks,
                              jsonb_array_length(COALESCE(findings->'input_links','[]')) AS links,
                              COALESCE((findings->>'form_unavailable')::boolean,FALSE) AS unreadable
                       FROM employer_applications WHERE org_id=%s AND ashby_job_id=%s""",
                    (org_id, role["ashby_job_id"]))
        rows = pilot._rows(cur)
        cur.execute(_LATEST, (org_id, role["ashby_job_id"], list(OUTCOMES)))
        decided = {row["application_id"]: row for row in pilot._rows(cur)}
        cur.execute("""SELECT DISTINCT ON (application_id) application_id,assignee_label
                       FROM employer_decisions WHERE org_id=%s AND ashby_job_id=%s AND kind='assign'
                       ORDER BY application_id,id DESC""", (org_id, role["ashby_job_id"]))
        assigned = dict(cur.fetchall())
        shared = evidence_share.statuses(cur, org_id, role["ashby_job_id"])
    asked = bool(role["policy"].get("evidence_field"))
    out = []
    for row in rows:
        decision = decided.get(row["application_id"])
        counts = requirement_counts(row["checks"])
        out.append({
            "id": row["application_id"], "status": row["ats_status"], "open": _is_open(row["ats_status"]),
            "stage": row["ats_stage"] or row["ats_status"],
            "since": decision["at"] if decision else row["submitted_at"],
            "requirements": counts,
            "evidence": "unreadable" if row["unreadable"] else "links" if row["links"]
                        else "none" if asked else "not_asked",
            "links": row["links"], "referral": row["referral_verified"],
            "asked": shared.get(row["application_id"], "not_asked"),
            "decision": decision["kind"] if decision else None,
            "with": assigned.get(row["application_id"]),
        })
    # Rule 1. The id only breaks ties so that pages are stable; a missing date goes last.
    out.sort(key=lambda row: (row["since"] is None, row["since"] or datetime.min.replace(tzinfo=timezone.utc), row["id"]))
    return out


def _days(since, now):
    return max(0, (now - since).days) if since else None


# Each filter: the value in the URL -> does this row pass.
def _filters(fields, now):
    applied = {}
    if fields.get("active") != "all":
        applied["active"] = lambda row: row["open"]
    decision = fields.get("decision") or "todo"
    if decision not in ("todo", "any", *OUTCOMES):
        raise ValueError("Choose a decision to filter by.")
    if decision != "any":
        applied["decision"] = (lambda row: row["decision"] is None) if decision == "todo" \
            else (lambda row: row["decision"] == decision)
    if stage := fields.get("stage"):
        applied["stage"] = lambda row: row["stage"] == stage
    if req := fields.get("req"):
        if req not in ("met", "review", "read", "unknown", "unreadable"):
            raise ValueError("Choose a requirement state to filter by.")
        applied["req"] = (lambda row: row["requirements"]["meets"] and not any(
            row["requirements"][key] for key in ("review", "unknown", "unreadable"))) if req == "met" \
            else (lambda row: row["requirements"][req])
    if evidence := fields.get("evidence"):
        if evidence in ("shared", "asked", "declined"):
            applied["evidence"] = lambda row: row["asked"] == evidence
        elif evidence in ("links", "none", "unreadable", "not_asked"):
            applied["evidence"] = lambda row: row["evidence"] == evidence
        else:
            raise ValueError("Choose an evidence status to filter by.")
    if waiting := fields.get("waiting"):
        if not str(waiting).isdecimal() or int(waiting) > 365:
            raise ValueError("Enter a number of days up to 365.")
        applied["waiting"] = lambda row: (_days(row["since"], now) or 0) >= int(waiting)
    if fields.get("source") == "referral":
        applied["source"] = lambda row: row["referral"]
    return applied


def queue(conn, seat, fields):
    """One page of the queue, what the filters could be, and what each would release if removed."""
    now = datetime.now(timezone.utc)
    all_roles = roles(conn, seat["org_id"])
    active = [role for role in all_roles if role["active"]]
    wanted = fields.get("role")
    role = next((r for r in active if r["ashby_job_id"] == wanted), None) if wanted else (active or [None])[0]
    if wanted and not role:
        raise ValueError("That role is not open here. Choose another role.")
    result = {"roles": [{
        "id": r["ashby_job_id"], "title": r["title"], "active": r["active"], "waiting": r["waiting"],
        "applications": r["applications"], "oldest_days": _days(r["oldest"], now),
        "last_sync": r["last_sync"], "sync_state": r["sync_state"], "closed_at": r["closed_at"],
    } for r in all_roles if r["active"] or seat["role"] == "org_admin"],
        "role": role and role["ashby_job_id"], "rows": [], "total": 0, "pages": 0, "page": 1,
        "can_decide": seat["role"] in DECIDES}
    if not role:
        return result
    rows = _rows(conn, seat["org_id"], role)
    applied = _filters(fields, now)
    shown = [row for row in rows if all(check(row) for check in applied.values())]
    if not shown:
        result["relax"] = sorted(({"filter": key, "people": sum(
            all(check(row) for other, check in applied.items() if other != key) for row in rows)}
            for key in applied), key=lambda item: -item["people"])
    pages = max(1, -(-len(shown) // PAGE))
    page = min(max(1, int(fields["page"])), pages) if str(fields.get("page") or "").isdecimal() else 1
    stages = {}
    for row in rows:
        if row["open"] or fields.get("active") == "all":
            stages[row["stage"]] = stages.get(row["stage"], 0) + 1
    result.update({
        "total": len(shown), "applications": len(rows), "page": page, "pages": pages,
        "stages": sorted(stages, key=lambda name: (-stages[name], name)),
        "reasons": role["policy"].get("reasons") or pilot.DEFAULT_REASONS,
        "metrics": metrics(conn, seat["org_id"], role["ashby_job_id"]),
        "people": _people(conn, seat["org_id"]) if seat["role"] in DECIDES else [],
        "rows": [{"id": row["id"], "days": _days(row["since"], now), "stage": row["stage"],
                  "requirements": {k: v for k, v in row["requirements"].items() if v},
                  "evidence": row["evidence"], "links": row["links"], "referral": row["referral"],
                  "asked": row["asked"], "decision": row["decision"], "with": row["with"]}
                 for row in shown[(page - 1) * PAGE:page * PAGE]],
    })
    return result


def metrics(conn, org_id, job_id):
    """Decisions made on this role, and the median time from opening someone to deciding: for the role as
    a whole, never per person, and only once there are ten of them."""
    with conn.cursor() as cur:
        cur.execute("""SELECT COUNT(*),COUNT(seconds),percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) FROM (
                         SELECT EXTRACT(EPOCH FROM d.at - (
                             SELECT MAX(l.at) FROM employer_access_log l
                             WHERE l.org_id=d.org_id AND l.application_id=d.application_id AND l.what='open'
                               AND l.actor_member_id=d.actor_member_id
                               AND l.at BETWEEN d.at - INTERVAL '4 hours' AND d.at)) AS seconds
                         FROM employer_decisions d
                         WHERE d.org_id=%s AND d.ashby_job_id=%s AND d.kind = ANY(%s)) timed""",
                    (org_id, job_id, list(OUTCOMES)))
        decisions, timed, median = cur.fetchone()
    return {"decisions": decisions, "median_seconds": round(median) if timed >= MIN_TIMED else None}


def _people(conn, org_id):
    with conn.cursor() as cur:
        cur.execute("""SELECT id,email FROM organization_members
                       WHERE org_id=%s AND is_active AND NOT suspended AND 'employers'=ANY(workspaces)
                       ORDER BY email""", (org_id,))
        return [{"id": member, "label": email} for member, email in cur.fetchall()]


def _application(cur, seat, app):
    cur.execute("""SELECT a.ashby_job_id,r.title,r.policy,a.ats_status,a.ats_stage,a.submitted_at,
                          a.referral_verified,a.findings,a.updated_at
                   FROM employer_applications a JOIN employer_roles r
                     ON r.org_id=a.org_id AND r.ashby_job_id=a.ashby_job_id AND r.active
                   WHERE a.org_id=%s AND a.application_id=%s""", (seat["org_id"], app))
    row = pilot._rows(cur)
    if not row:
        raise ValueError("This application is no longer here. It may have been removed from the ATS.")
    return row[0]


def _log(cur, seat, app, what):
    cur.execute("""INSERT INTO employer_access_log (org_id,application_id,actor_member_id,actor_label,what)
                   VALUES (%s,%s,%s,%s,%s)""", (seat["org_id"], app, seat["member_id"], seat["email"], what))


def history(cur, org_id, app):
    cur.execute("""SELECT id,kind,reason,note,assignee_label,undoes,actor_label,at
                   FROM employer_decisions WHERE org_id=%s AND application_id=%s ORDER BY id DESC""", (org_id, app))
    rows = pilot._rows(cur)
    undone = {row["undoes"] for row in rows if row["undoes"]}
    for row in rows:
        row["undone"] = row["id"] in undone
    return rows


def open_applicant(conn, seat, fields):
    """The drawer. Opening someone is recorded: one row, who and when."""
    app = pilot._application_id(fields.get("app"))
    with conn.cursor() as cur:
        row = _application(cur, seat, app)
        _log(cur, seat, app, "open")
        past = history(cur, seat["org_id"], app)
        shared = evidence_share.for_employer(cur, seat["org_id"], app)
        start = None
        if seat["role"] == "org_admin" and row["referral_verified"]:
            cur.execute("""SELECT actual_start,state FROM employer_start_commissions
                           WHERE org_id=%s AND application_id=%s""", (seat["org_id"], app))
            found = cur.fetchone()
            hired = str(row["ats_status"]).casefold() in ("hired", "accepted")
            start = {"date": found[0], "state": found[1]} if found else {"can_confirm": hired}
    conn.commit()
    findings, policy = row["findings"], row["policy"]
    return {"id": app, "role": row["title"], "stage": row["ats_stage"] or row["ats_status"],
            "submitted_at": row["submitted_at"], "read_at": row["updated_at"],
            "days": _days(row["submitted_at"], datetime.now(timezone.utc)),
            "referral": row["referral_verified"], "requirements": findings.get("eligibility") or [],
            "evidence": pilot.evidence_status(findings, policy), "links": findings.get("input_links") or [],
            "shared": shared, "history": past, "start": start}


def _live(org_key, app, policy=None, want_link=False):
    """Name, answers and ATS address, from memory or from the ATS. No database transaction is open here."""
    held = pilot.held_live(org_key, app)
    if policy is not None and "answers" not in held:
        record = pilot._application_info(org_key, app, expand=True, policy=policy)
        if record.get("id") != app:
            raise pilot.ProviderError("The ATS returned a different application.")
        candidate = record.get("candidate") or {}
        pilot.hold_live(org_key, app, answers=pilot._answers(record), **(
            {"name": str(candidate["name"])[:120], "candidate_id": candidate.get("id")} if candidate.get("name") else {}))
        held = pilot.held_live(org_key, app)
    if want_link and "url" not in held:
        pilot.hold_live(org_key, app, url=_ats_url(org_key, app, held))
        held = pilot.held_live(org_key, app)
    return held


def _ats_url(org_key, app, held):
    if app.startswith("frappe:"):
        return pilot._frappe_connection(org_key)[0] + "/app/job-applicant/" + app.removeprefix("frappe:")
    candidate = held.get("candidate_id")
    if not candidate:
        candidate = (pilot._ashby(org_key, "application.info", {"applicationId": app})["results"]
                     .get("candidate") or {}).get("id")
    url = str(pilot._ashby(org_key, "candidate.info", {"id": candidate})["results"].get("profileUrl") or "")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "app.ashbyhq.com":
        raise pilot.ProviderError("Ashby did not give a link to this person.")
    return url


def names(conn, seat, fields):
    """Names for one page of the queue. Only for applications this organisation holds; not stored."""
    asked = [pilot._application_id(app) for app in str(fields.get("ids") or "").split(",") if app][:PAGE]
    with conn.cursor() as cur:
        cur.execute("""SELECT application_id FROM employer_applications
                       WHERE org_id=%s AND application_id = ANY(%s)""", (seat["org_id"], asked))
        mine = [row[0] for row in cur.fetchall()]
    conn.commit()
    org_key = seat["org_key"]
    missing = [app for app in mine if not pilot.held_live(org_key, app).get("name")]
    frappe = [app for app in missing if app.startswith("frappe:")]
    if frappe:
        rows = pilot._frappe_read(pilot._frappe_connection(org_key), "Job Applicant",
                                  filters=[["name", "in", [app.removeprefix("frappe:") for app in frappe]]],
                                  fields=["name", "applicant_name"], limit_page_length=PAGE)
        for row in rows:
            if isinstance(row, dict) and row.get("applicant_name"):
                pilot.hold_live(org_key, "frappe:" + str(row.get("name")), name=str(row["applicant_name"])[:120])

    def read(app):
        try:
            candidate = pilot._ashby(org_key, "application.info", {"applicationId": app})["results"].get("candidate") or {}
            if candidate.get("name"):
                pilot.hold_live(org_key, app, name=str(candidate["name"])[:120], candidate_id=candidate.get("id"))
        except pilot.ProviderError:
            pass            # the row keeps its short id; the page says names could not be read

    ashby = [app for app in missing if not app.startswith("frappe:")]
    if ashby:
        with ThreadPoolExecutor(max_workers=6) as workers:
            list(workers.map(read, ashby))
    found = {app: pilot.held_live(org_key, app).get("name") for app in mine}
    return {"names": {app: name for app, name in found.items() if name}}


def question(rule, status, answer):
    """One question to ask about an answer that needs a person. Fixed wording, no generation."""
    if status == "unknown":
        return f"The form has no answer for {rule['label']}. What is it?"
    if status in ("review", "read") and answer:
        return f"You answered “{answer[:160]}” for {rule['label']}. Can you confirm it?"
    return None


def answers(conn, seat, fields):
    """The applicant's own words for each requirement. Only after opening them, so it is on record."""
    app = pilot._application_id(fields.get("app"))
    with conn.cursor() as cur:
        row = _application(cur, seat, app)
        cur.execute("""SELECT 1 FROM employer_access_log WHERE org_id=%s AND application_id=%s
                       AND actor_member_id=%s AND what='open' AND at > NOW() - INTERVAL '12 hours' LIMIT 1""",
                    (seat["org_id"], app, seat["member_id"]))
        if not cur.fetchone():
            raise ValueError("Open the applicant first.")
    conn.commit()
    policy = row["policy"]
    held = _live(seat["org_key"], app, policy=policy)
    given = held.get("answers") or {}
    checks = pilot.eligibility(given, policy["rules"])
    result = []
    for rule, check in zip(policy["rules"], checks):
        words = pilot.answer_words(given.get(rule["id"]), rule)
        result.append({"criterion": rule["label"], "status": check["status"], "answer": words,
                       "question": question(rule, check["status"], words)})
    try:
        url = _live(seat["org_key"], app, want_link=True).get("url")
    except (pilot.ProviderError, ValueError):
        url = None
    return {"name": held.get("name"), "answers": result, "ats_url": url}


def ats_link(conn, seat, fields):
    app = pilot._application_id(fields.get("app"))
    with conn.cursor() as cur:
        _application(cur, seat, app)
    conn.commit()
    return {"url": _live(seat["org_key"], app, want_link=True)["url"]}


def decide(conn, seat, fields):
    """Record one decision about one applicant. Returns the new row's id so it can be undone."""
    app = pilot._application_id(fields.get("application_id"))
    kind = fields.get("kind")
    note = " ".join(str(fields.get("note") or "").split("\r")).strip()[:4000] or None
    reason = assignee = assignee_label = undoes = None
    with conn.cursor() as cur:
        row = _application(cur, seat, app)
        if kind == "decline":
            reason = str(fields.get("reason") or "")
            if reason not in (row["policy"].get("reasons") or pilot.DEFAULT_REASONS):
                raise ValueError("Choose a job-related reason from this role's list.")
        elif kind == "assign":
            person = next((p for p in _people(conn, seat["org_id"]) if p["id"] == fields.get("assignee")), None)
            if not person:
                raise ValueError("Choose someone with a seat in this workspace.")
            assignee, assignee_label = person["id"], person["label"]
        elif kind == "undo":
            cur.execute("""SELECT id FROM employer_decisions d WHERE org_id=%s AND application_id=%s AND id=%s
                             AND kind = ANY(%s) AND NOT EXISTS (
                                 SELECT 1 FROM employer_decisions u WHERE u.undoes=d.id)""",
                        (seat["org_id"], app, fields.get("undoes") if type(fields.get("undoes")) is int else None,
                         list(OUTCOMES)))
            found = cur.fetchone()
            if not found:
                raise ValueError("That decision is already undone.")
            undoes = found[0]
        elif kind == "note":
            if not note:
                raise ValueError("Write the note first.")
        elif kind not in ("meet", "hold"):
            raise ValueError("Choose what to record.")
        cur.execute("""INSERT INTO employer_decisions (org_id,ashby_job_id,application_id,actor_member_id,
                         actor_label,kind,reason,note,assignee_member_id,assignee_label,undoes,evidence_sha256)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,(SELECT snapshot_sha256 FROM evidence_requests
                         WHERE org_id=%s AND application_id=%s AND status='shared')) RETURNING id""",
                    (seat["org_id"], row["ashby_job_id"], app, seat["member_id"], seat["email"], kind, reason,
                     note, assignee, assignee_label, undoes, seat["org_id"], app))
        made = cur.fetchone()[0]
        past = history(cur, seat["org_id"], app)
    conn.commit()
    return {"ok": True, "id": made, "history": past}


def export(conn, seat, fields):
    """Everything held about one applicant, as one file, for the employer or for the person who asks."""
    app = pilot._application_id(fields.get("app"))
    with conn.cursor() as cur:
        row = _application(cur, seat, app)
        _log(cur, seat, app, "export")
        past = history(cur, seat["org_id"], app)
        cur.execute("""SELECT actor_label,what,at FROM employer_access_log
                       WHERE org_id=%s AND application_id=%s ORDER BY id""", (seat["org_id"], app))
        opened = pilot._rows(cur)
        shared = evidence_share.for_employer(cur, seat["org_id"], app)
    conn.commit()
    findings = row["findings"]
    return {"exported_at": datetime.now(timezone.utc).isoformat(), "organisation": seat["name"],
            "application_id": app, "role": row["title"], "submitted_at": row["submitted_at"],
            "ats_status": row["ats_status"], "ats_stage": row["ats_stage"], "last_read": row["updated_at"],
            "came_through_employed": row["referral_verified"],
            "requirements": findings.get("eligibility") or [], "links_as_typed": findings.get("input_links") or [],
            "form_could_not_be_read": bool(findings.get("form_unavailable")),
            "evidence": shared, "decisions": past, "opened_by": opened,
            "not_stored_here": "The applicant's name, contact details, answers and résumé stay in the ATS."}


def setup_roles(conn, seat, fields):
    """Every role that is set up or could be."""
    ours = {role["ashby_job_id"]: role for role in roles(conn, seat["org_id"])}
    conn.commit()
    connected = pilot.connections(seat["org_key"])
    result = {"connected": connected, "roles": [], "minutes": pilot.SYNC_MINUTES,
              "defaults": {"reasons": pilot.DEFAULT_REASONS, "retention_days": pilot.RETENTION_DAYS}}
    listed = pilot.ats_roles(seat["org_key"]) if connected else []
    for role in listed:
        mine = ours.pop(role["id"], None)
        result["roles"].append({**role, "state": "open" if mine and mine["active"] else "closed" if mine else "new"})
    for role_id, mine in ours.items():      # set up here, no longer open in the ATS
        result["roles"].append({"id": role_id, "title": mine["title"], "state": "open" if mine["active"] else "closed",
                                "provider": "Frappe HR" if role_id.startswith("frappe:") else "Ashby"})
    return result


def setup_form(conn, seat, fields):
    """One role's application form and what is already set for it."""
    job = pilot._role_id(fields.get("role"))
    with conn.cursor() as cur:
        cur.execute("SELECT policy FROM employer_roles WHERE org_id=%s AND ashby_job_id=%s", (seat["org_id"], job))
        saved = cur.fetchone()
    conn.commit()
    return {"questions": pilot.ats_questions(seat["org_key"], job), "policy": saved and saved[0]}


ADMIN_VIEWS = {"export", "setup", "form"}


def read(conn, seat, fields):
    view = fields.get("view") or "queue"
    if view in ADMIN_VIEWS and seat["role"] != "org_admin":
        raise PermissionError
    views = {"queue": queue, "names": names, "applicant": open_applicant, "answers": answers,
             "ats": ats_link, "export": export, "setup": setup_roles, "form": setup_form}
    if view not in views:
        raise ValueError("Unknown view.")
    return views[view](conn, seat, fields)


def write(conn, seat, actor, fields, pool, base_url=""):
    action = fields.get("action")
    if seat["role"] not in (DECIDES if action in ("decide", "ask-evidence") else ("org_admin",)):
        raise PermissionError
    if action == "ask-evidence":
        return evidence_share.ask(conn, seat, fields, base_url)
    if action == "decide":
        return decide(conn, seat, fields)
    if action == "save-role":
        pilot.save_role(conn, seat["org_id"], fields)
    elif action == "preview-role":
        return pilot.preview_role(seat["org_key"], fields.get("ashby_job_id"), fields)
    elif action == "sync":
        pilot.queue_sync(conn, seat, fields.get("ashby_job_id"), pool)
    elif action == "confirm-start":
        pilot.confirm_start(conn, seat, actor, fields)
    else:
        raise ValueError("Unknown employer action.")
    return {"ok": True}
