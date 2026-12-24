"""Updating the tracker from a job seeker's own Gmail (docs/plan/gmail-tracker-feasibility.md).

A person connects the Gmail they apply with, by granting one more permission on the Google sign-in
Clerk already runs (the same verified OAuth client). We ask Gmail only for recent messages sent by
applicant-tracking systems, read each one's sender, subject and preview line, and work out which
stage it announces.

THE RULES
---------
1. ONLY APPLICATION SYSTEMS. The search names their sender domains; no other mail is asked for.
2. KEEP ALMOST NOTHING. Stored per message: its Gmail id, the employer's name, the stage and the
   date. Never the sender, subject, preview, body or attachments. A message that announces no
   stage is not stored at all, beyond its id so it is not read again. No Google token is stored:
   it is fetched from Clerk for each read.
3. NEVER GUESS LOUDLY. A stage is applied only when exactly one tracked role is at that employer
   and the move is forward; anything else is a suggestion the person confirms.
4. OFF UNTIL SWITCHED ON. GMAIL_TRACKER=1 and CLERK_SECRET_KEY.

gmail.readonly is a restricted scope: until Google has verified the app for it, people see an
"unverified app" warning and at most 100 can grant it.
"""
from __future__ import annotations

import datetime
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import clerk_oauth

log = logging.getLogger("job_scraper.gmail_tracker")

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CONSENT_VERSION = "2026-12-24"
LOOKBACK_DAYS = 60
MAX_MESSAGES = 100
RESYNC_AFTER_S = 6 * 3600

# Sender domains of the systems that write to applicants. Nothing else is searched for.
ATS_DOMAINS = ("greenhouse.io", "greenhouse-mail.io", "lever.co", "ashbyhq.com", "myworkday.com",
               "smartrecruiters.com", "icims.com", "successfactors.com", "workablemail.com", "workable.com",
               "bamboohr.com", "jobvite.com", "taleo.net", "recruitee.com", "teamtailor-mail.com",
               "darwinbox.in", "hackerrankforwork.com", "codesignal.com")
QUERY = f"newer_than:{LOOKBACK_DAYS}d {{{' '.join('from:' + d for d in ATS_DOMAINS)}}}"

# First match wins, so the unambiguous endings come before words they also contain.
_RULES = (
    ("rejected", r"not (be )?(moving|proceed(ing)?) (forward|with your)|won't be moving|will not be moving|"
                 r"not (been )?selected|other candidates|decided not to (proceed|move)|position has been filled|"
                 r"unable to offer you"),
    ("offer", r"offer letter|pleased to (extend|offer)|your offer (from|of)"),
    ("onsite", r"on-?site (interview|round)|final (round )?interview"),
    ("behavioral_interview", r"(behaviou?ral|hr|culture) (interview|round)"),
    ("technical_interview", r"(technical|coding|system design) (interview|round)|interview (invitation|invite)|"
                            r"invit(e|ation) (you )?(to|for) (an )?interview|schedule (your|an) interview"),
    ("phone_screen", r"phone screen|recruiter (call|screen)|intro(ductory)? call"),
    ("oa", r"online (assessment|test)|coding (challenge|test|assessment)|take-?home|assessment (invitation|invite|link)|"
           r"complete (the|your|this) assessment|hackerrank|codesignal"),
    ("applied", r"(we('ve| have)? )?received your application|thank(s| you) for (applying|your application)|"
                r"application (has been )?(received|submitted|sent)"),
)
STAGES = tuple(s for s, _ in _RULES)
_ORDER = ("saved", "visited", "applied", "oa", "phone_screen", "technical_interview",
          "behavioral_interview", "onsite", "offer")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS gmail_links (
    clerk_id        TEXT PRIMARY KEY,
    consent_version TEXT NOT NULL,
    connected_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_sync_at    TIMESTAMPTZ
);
ALTER TABLE gmail_links DROP COLUMN IF EXISTS refresh_token;
CREATE TABLE IF NOT EXISTS gmail_updates (
    clerk_id    TEXT NOT NULL,
    message_id  TEXT NOT NULL,
    company     TEXT,
    stage       TEXT,
    job_id      INTEGER,
    prev_status TEXT,
    state       TEXT NOT NULL DEFAULT 'ignored',
    received_on DATE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (clerk_id, message_id)
);
"""


class GmailError(Exception):
    """Google refused or could not be reached."""


def enabled() -> bool:
    return os.getenv("GMAIL_TRACKER", "") == "1" and bool(os.getenv("CLERK_SECRET_KEY", "").strip())


# ------------------------------------------------------------------------------------ access
def _clerk_token(clerk_id: str) -> str | None:
    """The person's Google access token from Clerk, only if it carries the Gmail scope."""
    path = f"/users/{urllib.parse.quote(clerk_id)}/oauth_access_tokens/oauth_google"
    try:
        items = clerk_oauth._clerk_get(path)
    except urllib.error.HTTPError as e:
        if e.code in (400, 404, 422):
            return None
        raise GmailError(f"sign-in provider failed: {e.code}") from e
    except (OSError, RuntimeError) as e:
        raise GmailError(f"sign-in provider failed: {type(e).__name__}") from e
    for item in items if isinstance(items, list) else [items]:
        if item and item.get("token") and SCOPE in (item.get("scopes") or []):
            return item["token"]
    return None


def _http(url: str, token: str = "") -> dict:
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read()
    except OSError as e:
        raise GmailError(f"Google request failed: {type(e).__name__}") from e
    return json.loads(body) if body.strip() else {}


# ------------------------------------------------------------------------------- reading mail
def classify(subject: str, preview: str) -> str | None:
    text = f"{subject}\n{preview}".lower().replace("’", "'")
    for stage, pattern in _RULES:
        if re.search(pattern, text):
            return stage
    return None


_SENDER_NOISE = re.compile(r"\b(hiring|recruit(ing|ment|er)?|talent( acquisition)?|careers?|jobs|hr|people|"
                           r"team|notifications?|no-?reply|via .*|@ .*)\b.*$", re.I)


def company_of(sender: str, subject: str) -> str:
    """The employer a message is from, as a short name; "" when it cannot be told."""
    said = re.search(r"(?:applying (?:to|at)|application (?:to|at|with)|interest in) ([A-Z0-9][\w&.' -]{1,40}?)"
                     r"(?=[.!,:|]|$| for | - )", subject)
    name, _, address = sender.rpartition("<")
    name = _SENDER_NOISE.sub("", name.strip().strip('"')).strip(" -|,")
    if said:
        return said.group(1).strip()
    if name:
        return name[:60]
    local, _, domain = address.strip(">").partition("@")
    return local[:60] if domain.endswith("myworkday.com") else ""


def _key(company: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", " ", (company or "").lower()).split()
    return "".join(w for w in words if w not in ("inc", "ltd", "llc", "pvt", "private", "limited", "the"))


def match(company: str, subject: str, applications: list) -> int | None:
    """The one tracked role this message is about, or None. applications: (job_id, company, title, status)."""
    want = _key(company)
    if not want:
        return None
    same = [a for a in applications if _key(a[1]) == want]
    if len(same) > 1:
        low = subject.lower()
        same = [a for a in same if a[2] and a[2].lower() in low]
    return same[0][0] if len(same) == 1 else None


def moves_forward(current: str, new: str) -> bool:
    if current in ("rejected", "withdrawn", "accepted") or current == new:
        return False
    if new == "rejected":
        return current != "offer"
    return current in _ORDER and new in _ORDER and _ORDER.index(new) > _ORDER.index(current)


def _headers(message: dict) -> dict:
    return {h["name"].lower(): h["value"] for h in (message.get("payload") or {}).get("headers", [])}


def new_messages(token: str, seen: set, http=_http):
    """(id, sender, subject, preview, date) for unseen application-system messages."""
    api = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
    listed = http(f"{api}?" + urllib.parse.urlencode({"q": QUERY, "maxResults": MAX_MESSAGES}), token=token)
    for item in listed.get("messages", []):
        if item["id"] in seen:
            continue
        msg = http(f"{api}/{urllib.parse.quote(item['id'])}?format=metadata"
                   "&metadataHeaders=From&metadataHeaders=Subject", token=token)
        head = _headers(msg)
        day = datetime.datetime.fromtimestamp(int(msg.get("internalDate", 0)) / 1000, datetime.timezone.utc).date()
        yield item["id"], head.get("from", ""), head.get("subject", ""), msg.get("snippet", ""), day


# ---------------------------------------------------------------------------------- storage
def status(cur, clerk_id: str) -> dict:
    cur.execute("SELECT connected_at, last_sync_at FROM gmail_links WHERE clerk_id = %s", (clerk_id,))
    row = cur.fetchone()
    cur.execute("""SELECT message_id, company, stage, job_id, state, received_on FROM gmail_updates
                    WHERE clerk_id = %s AND state IN ('suggested', 'applied')
                    ORDER BY received_on DESC NULLS LAST, created_at DESC LIMIT 30""", (clerk_id,))
    updates = [{"id": m, "company": c, "stage": s, "job_id": j, "state": st,
                "date": d.isoformat() if d else None} for m, c, s, j, st, d in cur.fetchall()]
    last = row[1] if row else None
    stale = bool(row) and (not last or (datetime.datetime.now(datetime.timezone.utc) - last).total_seconds() > RESYNC_AFTER_S)
    return {"enabled": enabled(), "connected": bool(row), "stale": stale,
            "last_sync": last.isoformat() if last else None, "updates": updates}


def connect(cur, clerk_id: str, token_for=None) -> bool:
    """Record consent once Clerk holds Gmail access for this person; False if it does not yet."""
    if not (token_for or _clerk_token)(clerk_id):
        return False
    cur.execute("""INSERT INTO gmail_links (clerk_id, consent_version) VALUES (%s, %s)
                   ON CONFLICT (clerk_id) DO UPDATE SET consent_version = EXCLUDED.consent_version,
                       connected_at = NOW(), last_sync_at = NULL""", (clerk_id, CONSENT_VERSION))
    return True


def disconnect(cur, clerk_id: str) -> None:
    """Stop reading and delete everything kept. The Google permission itself is removed by the
    person at myaccount.google.com/permissions: revoking it here would also break Google sign-in."""
    cur.execute("DELETE FROM gmail_updates WHERE clerk_id = %s", (clerk_id,))
    cur.execute("DELETE FROM gmail_links WHERE clerk_id = %s", (clerk_id,))


def _set_status(cur, clerk_id: str, job_id: int, new: str, source_note: str) -> None:
    entry = json.dumps([{"status": new, "remarks": source_note, "source": "gmail",
                         "at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}])
    cur.execute("""UPDATE user_job_applications a SET status = %s, history = a.history || %s::jsonb, updated_at = NOW()
                     FROM users u WHERE u.id = a.user_id AND u.clerk_id = %s AND a.job_id = %s""",
                (new, entry, clerk_id, job_id))


def _applications(cur, clerk_id: str) -> list:
    cur.execute("""SELECT a.job_id, j.company, j.title, a.status FROM user_job_applications a
                     JOIN users u ON u.id = a.user_id JOIN jobs j ON j.id = a.job_id
                    WHERE u.clerk_id = %s""", (clerk_id,))
    return [tuple(r) for r in cur.fetchall()]


def sync(cur, clerk_id: str, http=_http, token_for=None) -> dict:
    """Read new application mail and move or suggest stages. Returns counts only."""
    cur.execute("SELECT 1 FROM gmail_links WHERE clerk_id = %s FOR UPDATE", (clerk_id,))
    if not cur.fetchone():
        raise GmailError("Gmail is not connected")
    token = (token_for or _clerk_token)(clerk_id)
    if not token:
        raise GmailError("Gmail access has been removed; connect again")
    cur.execute("SELECT message_id FROM gmail_updates WHERE clerk_id = %s", (clerk_id,))
    seen = {r[0] for r in cur.fetchall()}
    applications = _applications(cur, clerk_id)
    counts = {"read": 0, "applied": 0, "suggested": 0}
    # Oldest first, so a later "interview" lands after the "received" before it.
    for msg_id, sender, subject, preview, day in sorted(new_messages(token, seen, http), key=lambda m: m[4]):
        counts["read"] += 1
        stage = classify(subject, preview)
        company = company_of(sender, subject) if stage else ""
        job_id = match(company, subject, applications) if stage else None
        state, prev = "ignored", None
        if stage and job_id is not None:
            at = next(i for i, a in enumerate(applications) if a[0] == job_id)
            prev = applications[at][3]
            if moves_forward(prev, stage):
                _set_status(cur, clerk_id, job_id, stage, "From your email")
                applications[at] = applications[at][:3] + (stage,)
                state = "applied"
        elif stage and company:
            state = "suggested"
        if state in counts:
            counts[state] += 1
        keep = state != "ignored"
        cur.execute("""INSERT INTO gmail_updates (clerk_id, message_id, company, stage, job_id, prev_status, state, received_on)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING""",
                    (clerk_id, msg_id, company if keep else None, stage if keep else None,
                     job_id if keep else None, prev if keep else None, state, day if keep else None))
    cur.execute("UPDATE gmail_links SET last_sync_at = NOW() WHERE clerk_id = %s", (clerk_id,))
    return counts


def resolve(cur, clerk_id: str, message_id: str, action: str) -> bool:
    """Dismiss a suggestion, or undo a stage that was applied."""
    cur.execute("SELECT job_id, prev_status, state FROM gmail_updates WHERE clerk_id = %s AND message_id = %s",
                (clerk_id, message_id))
    row = cur.fetchone()
    if not row or action not in ("dismiss", "undo"):
        return False
    job_id, prev, state = row
    if action == "undo":
        if state != "applied" or job_id is None or not prev:
            return False
        _set_status(cur, clerk_id, job_id, prev, "Undid an email update")
    cur.execute("UPDATE gmail_updates SET state = 'dismissed' WHERE clerk_id = %s AND message_id = %s",
                (clerk_id, message_id))
    return True
