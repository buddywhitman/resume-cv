"""Evidence an applicant chooses to share with one employer: asked for, previewed, answered, then shared.

THE RULES
---------
1. THE EMPLOYER SEES NOTHING BEFORE "SHARE". It sees one of four words: not asked, asked, shared, chose not
   to share. It cannot see that the page was opened or that something is being prepared.
2. WHAT IS SHARED IS FROZEN. The employer gets a copy made at that moment; withdrawing empties it at once.
3. THE PREVIEW IS THE THING. The applicant and the employer see the same data drawn by the same component
   (evidence_view.js).
4. "BACKED" NEEDS PROVEN OWNERSHIP (work_evidence.py). Everything else is the applicant's own word and
   looks the same. A disputed fact is shown under the applicant's words, never without them.
5. A LINK IS A KEY. It sits after the # so it never reaches a log or another site, only its hash is stored,
   and it lasts two weeks. The first browser that saves something holds it; another device needs the same
   account. After that a forwarded link shows the employer and the role only.
"""
import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from urllib.parse import urlsplit
from uuid import uuid4

import employer_pilot as pilot
import review_practice
import work_evidence

DAYS = 14
MAX_CLAIMS = 5
NOTICE_VERSION = "evidence-practice-v1"
LANES = ("code", "writing", "research", "private")
# What an employer may know. Expired and unanswered both read "asked".
EMPLOYER_STATUS = {"asked": "asked", "opened": "asked", "preparing": "asked", "shared": "shared",
                   "declined": "declined", "withdrawn": "declined"}


class Locked(ValueError):
    """The link is held by another browser."""


def _hash(value):
    return hashlib.sha256(str(value).encode()).hexdigest()


# --- the employer's side --------------------------------------------------------------------------

def ask(conn, seat, fields, base_url):
    """One link per applicant, for the employer to send from its own ATS. Asking is for everyone waiting at a
    stage; asking fewer needs a reason, and both are on record. The links are shown once."""
    role, stage = pilot._role_id(fields.get("role")), str(fields.get("stage") or "")
    only = pilot._application_id(fields["application_id"]) if fields.get("application_id") else None
    reason = " ".join(str(fields.get("reason") or "").split())[:400]
    if only and not reason:
        raise pilot.FieldError("reason", "Say why only this person is asked. It is kept on record.")
    with conn.cursor() as cur:
        cur.execute("""SELECT a.application_id FROM employer_applications a JOIN employer_roles r
                         ON r.org_id=a.org_id AND r.ashby_job_id=a.ashby_job_id AND r.active
                       WHERE a.org_id=%s AND a.ashby_job_id=%s
                         AND (%s::text IS NULL AND COALESCE(a.ats_stage,a.ats_status)=%s
                              AND lower(a.ats_status) <> ALL(%s) OR a.application_id=%s)
                         AND NOT EXISTS (SELECT 1 FROM evidence_requests e WHERE e.org_id=a.org_id
                           AND e.application_id=a.application_id
                           AND (e.status IN ('shared','declined','withdrawn') OR e.expires_at > NOW()))
                       ORDER BY a.submitted_at,a.application_id LIMIT 500""",
                    (seat["org_id"], role, only, stage, ["archived", "hired", "rejected", "accepted"], only))
        people = [row[0] for row in cur.fetchall()]
        if not people:
            raise ValueError("Everyone here was asked already, or has answered.")
        links = []
        for app in people:
            token = secrets.token_urlsafe(32)
            cur.execute("DELETE FROM evidence_requests WHERE org_id=%s AND application_id=%s", (seat["org_id"], app))
            cur.execute("""INSERT INTO evidence_requests (id,org_id,ashby_job_id,application_id,token_hash,expires_at)
                           VALUES (%s,%s,%s,%s,%s,NOW()+make_interval(days => %s))""",
                        (str(uuid4()), seat["org_id"], role, app, _hash(token), DAYS))
            cur.execute("""INSERT INTO employer_decisions (org_id,ashby_job_id,application_id,actor_member_id,
                             actor_label,kind,reason) VALUES (%s,%s,%s,%s,%s,'ask',%s)""",
                        (seat["org_id"], role, app, seat["member_id"], seat["email"],
                         reason or f"Everyone waiting at {stage}"))
            links.append({"id": app, "url": f"{base_url}/evidence#{token}"})
    conn.commit()
    return {"links": links, "days": DAYS}


def for_employer(cur, org_id, app):
    """What the employer may see about one applicant. The content is read only when it was shared."""
    cur.execute("""SELECT status,requested_at,shared_at,CASE WHEN status='shared' THEN snapshot END,expires_at < NOW()
                   FROM evidence_requests WHERE org_id=%s AND application_id=%s""", (org_id, app))
    row = cur.fetchone()
    if not row:
        return {"status": "not_asked"}
    status = EMPLOYER_STATUS[row[0]]
    out = {"status": status, "asked_at": row[1]}
    if status == "shared":
        out.update(shared_at=row[2], evidence=row[3])
    elif status == "asked" and row[4]:
        out["expired"] = True
    return out


def statuses(cur, org_id, role):
    cur.execute("SELECT application_id,status FROM evidence_requests WHERE org_id=%s AND ashby_job_id=%s", (org_id, role))
    return {app: EMPLOYER_STATUS[status] for app, status in cur.fetchall()}


# --- the applicant's side -------------------------------------------------------------------------

def _find(cur, token, session, clerk_id, *, lock=False):
    cur.execute("""SELECT e.*,o.name AS employer,r.title AS role,
                          COALESCE((r.policy->>'retention_days')::int,%s) AS keep_days,e.expires_at < NOW() AS over
                   FROM evidence_requests e JOIN organizations o ON o.id=e.org_id
                   JOIN employer_roles r ON r.org_id=e.org_id AND r.ashby_job_id=e.ashby_job_id
                   WHERE e.token_hash=%s""" + (" FOR UPDATE OF e" if lock else ""),
                (pilot.RETENTION_DAYS, _hash(token or "")))
    rows = pilot._rows(cur)
    if not rows:
        raise ValueError("This link does not work any more. Ask the employer for a new one.")
    row = rows[0]
    if row["over"] and row["status"] not in ("shared",):
        raise ValueError("This link has expired. Ask the employer for a new one.")
    held = row["session_hash"] and not (session and secrets.compare_digest(row["session_hash"], _hash(session)))
    if held and not (clerk_id and clerk_id == row["clerk_id"]):
        raise Locked(json.dumps({"employer": row["employer"], "role": row["role"]}))
    return row


def _proven(cur, clerk_id):
    data, _ = work_evidence.stored(cur, clerk_id) if clerk_id else (None, None)
    return data if data and data.get("version") == work_evidence.VERSION else None


def _state_for(row, cur, clerk_id):
    proven = _proven(cur, clerk_id)
    previous = []
    if clerk_id:
        cur.execute("""SELECT e.id::text,o.name,r.title,e.draft FROM evidence_requests e
                       JOIN organizations o ON o.id=e.org_id
                       JOIN employer_roles r ON r.org_id=e.org_id AND r.ashby_job_id=e.ashby_job_id
                       WHERE e.clerk_id=%s AND e.id<>%s AND jsonb_array_length(e.draft) > 0
                       ORDER BY e.requested_at DESC LIMIT 5""", (clerk_id, row["id"]))
        previous = [{"id": key, "employer": employer, "role": role, "claims": [
            {k: claim.get(k) for k in ("text", "lane", "link", "note", "item")} for claim in draft]}
            for key, employer, role, draft in cur.fetchall()]
    status = {"asked": "open", "opened": "open", "preparing": "open"}.get(row["status"], row["status"])
    return {"employer": row["employer"], "role": row["role"], "keep_days": row["keep_days"], "status": status,
            "expires_at": row["expires_at"], "shared_at": row["shared_at"], "claims": row["draft"],
            "preview": view(row["draft"]), "shared": row["snapshot"], "signed_in": bool(clerk_id),
            "github": proven and proven.get("login"),
            "work": [{"name": item["name"], "title": item["title"]} for item in (proven or {}).get("items") or [] if item["backs"]],
            "previous": previous, "practice": review_practice.for_applicant(row["practice"])}


def _clean(value, limit):
    return re.sub(r"[^\S\n]+", " ", str(value or "")).strip()[:limit]


def _claims(given):
    """The applicant's words, bounded. State and facts are never taken from the browser."""
    if not isinstance(given, list) or len(given) > MAX_CLAIMS:
        raise ValueError(f"Choose up to {MAX_CLAIMS} claims.")
    claims = []
    for claim in given:
        if not isinstance(claim, dict) or claim.get("lane") not in LANES:
            raise ValueError("Choose what kind of work each claim is about.")
        text = _clean(claim.get("text"), 200)
        if not text:
            raise ValueError("Write each claim in a few words, or remove it.")
        link = str(claim.get("link") or "").strip()[:300]
        if link and (urlsplit(link).scheme not in ("http", "https") or not urlsplit(link).hostname):
            raise ValueError("Links start with https://")
        disputes = claim.get("disputes") if isinstance(claim.get("disputes"), dict) else {}
        claims.append({"text": text, "lane": claim["lane"], "link": "" if claim["lane"] == "private" else link,
                       "note": _clean(claim.get("note"), 1500), "item": str(claim.get("item") or "")[:200],
                       "disputes": {str(k)[:40]: _clean(v, 600) for k, v in list(disputes.items())[:8] if _clean(v, 600)}})
    return claims


def _judge(claims, proven, before):
    """Give each claim its state and facts. Reads GitHub only for a pull request link of someone whose
    account is proven, and only because they put it here."""
    items = {item["name"]: item for item in (proven or {}).get("items") or [] if item["backs"]}
    known = {claim["link"]: claim for claim in before if claim.get("link")}
    for claim in claims:
        claim["state"], claim["facts"] = "private", []
        if claim["lane"] != "code":
            continue
        if claim["item"] in items:
            item = items[claim["item"]]
            claim.update(state="backed", link=item["url"], facts=item["facts"])
            continue
        claim["item"] = ""
        if not (proven and re.match(r"https://github\.com/[^/]+/[^/]+/pull/\d+", claim["link"])):
            continue
        old = known.get(claim["link"])
        if old and old.get("facts") and old["state"] != "unchecked":
            claim.update(state=old["state"], facts=old["facts"])
            continue
        for found in pilot.fingerprint([claim["link"]], [proven["id"]]):
            url, at = found["url"], found["observed_at"]
            fact = lambda check, text, result="yes": {"check": check, "version": "link-1", "result": result,
                                                      "fact": text, "source_url": url, "observed_at": at}
            if found["status"] == "unchecked":
                claim.update(state="unchecked", facts=[fact("read", "GitHub could not be read", "unknown")])
            elif not found["theirs"]:
                claim.update(state="explain", facts=[fact("author", f"This pull request was opened by {found['author']} on GitHub")])
            else:
                merged = found.get("merged_at")
                claim["facts"] = [fact("author", "Opened from the applicant’s own GitHub account"
                                       + (f", merged on {work_evidence._day(merged)}" if merged else ", not merged"))]
    return claims


def view(claims):
    """What an employer sees. This exact shape is previewed, frozen and shared."""
    return {"claims": [{"text": c["text"], "lane": c["lane"], "state": c.get("state", "private"), "link": c.get("link") or "",
                        "note": c.get("note") or "", "facts": [
                            {**{k: f[k] for k in ("fact", "source_url", "observed_at", "result")},
                             "dispute": (c.get("disputes") or {}).get(f["check"], "")} for f in c.get("facts") or []]}
                       for c in claims]}


def act(conn, token, action, fields, session, clerk_id):
    """One step by the applicant. Returns (answer, new session secret or None)."""
    fresh = None
    with conn.cursor() as cur:
        row = _find(cur, token, session, clerk_id)
        proven = _proven(cur, clerk_id)
    conn.commit()
    draft = None
    include = fields.get("include_practice") is True
    if action in ("save", "share"):
        if row["status"] in ("declined", "withdrawn") and action == "share" and not fields.get("claims") and not include:
            raise ValueError("Choose what to share first.")
        draft = _judge(_claims(fields.get("claims")), proven, row["draft"])     # may read GitHub: no transaction open
        if action == "share" and not draft and not include:
            raise ValueError("Add at least one claim, or choose “Do not share”.")
    elif action not in review_practice.STEPS and action not in ("open", "decline", "withdraw", "delete", "download"):
        raise ValueError("Unknown step.")
    with conn.cursor() as cur:
        row = _find(cur, token, session, clerk_id, lock=True)
        if action == "open":
            if row["status"] == "asked":
                cur.execute("UPDATE evidence_requests SET status='opened' WHERE id=%s", (row["id"],))
        else:
            if not session:                                             # the first browser to act holds the link
                session = fresh = secrets.token_urlsafe(24)
            cur.execute("""UPDATE evidence_requests SET session_hash=COALESCE(session_hash,%s),
                             clerk_id=COALESCE(clerk_id,%s) WHERE id=%s""",
                        (_hash(session), clerk_id, row["id"]))
        if action in review_practice.STEPS:
            practice = review_practice.update(row["practice"], action, fields)
            cur.execute("UPDATE evidence_requests SET practice=%s WHERE id=%s", (json.dumps(practice), row["id"]))
            conn.commit()
            return {"practice": review_practice.for_applicant(practice)}, fresh
        if action == "save":
            cur.execute("""UPDATE evidence_requests SET draft=%s,
                             status=CASE WHEN status IN ('asked','opened') THEN 'preparing' ELSE status END
                           WHERE id=%s""", (json.dumps(draft), row["id"]))
        elif action == "share":
            body = {**view(draft), "shared_at": datetime.now(timezone.utc).isoformat()}
            if include:
                report = (row["practice"] or {}).get("report")
                if not report:
                    raise ValueError("Finish the exercise before including it.")
                body["practice"] = report
            text = json.dumps(body, sort_keys=True, ensure_ascii=False)
            cur.execute("""UPDATE evidence_requests SET draft=%s,snapshot=%s,snapshot_sha256=%s,status='shared',
                             shared_at=NOW(),withdrawn_at=NULL,notice_version=%s,notice_at=NOW() WHERE id=%s""",
                        (json.dumps(draft), text, _hash(text), NOTICE_VERSION, row["id"]))
        elif action in ("decline", "withdraw"):
            cur.execute("""UPDATE evidence_requests SET snapshot=NULL,status=%s,withdrawn_at=NOW() WHERE id=%s""",
                        ("withdrawn" if row["shared_at"] else "declined", row["id"]))
        elif action == "delete":
            cur.execute("""UPDATE evidence_requests SET snapshot=NULL,snapshot_sha256=NULL,practice=NULL,draft='[]',clerk_id=NULL,
                             status=%s,withdrawn_at=NOW(),token_hash=%s WHERE id=%s""",
                        ("withdrawn" if row["shared_at"] else "declined", _hash(uuid4()), row["id"]))
            conn.commit()
            return {"status": "deleted", "employer": row["employer"], "role": row["role"]}, None
        answer = _state_for(_find(cur, token, session, clerk_id), cur, clerk_id)
    conn.commit()
    return answer, fresh
