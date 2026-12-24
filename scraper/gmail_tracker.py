"""Updating the tracker from a job seeker's own Gmail (docs/plan/gmail-tracker-feasibility.md).

A person connects the Gmail they apply with. We ask Gmail only for recent messages sent by
applicant-tracking systems, read each one's sender, subject and preview line, and work out which
stage it announces.

THE RULES
---------
1. ONLY APPLICATION SYSTEMS. The search names their sender domains; no other mail is asked for.
2. KEEP ALMOST NOTHING. Stored per message: its Gmail id, the employer's name, the stage and the
   date. Never the sender, subject, preview, body or attachments. A message that announces no
   stage is not stored at all, beyond its id so it is not read again.
3. NEVER GUESS LOUDLY. A stage is applied only when exactly one tracked role is at that employer
   and the move is forward; anything else is a suggestion the person confirms.
4. OFF UNTIL CONFIGURED. Needs GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET and SECRETS_ENC_KEY. The
   refresh token is sealed (secret_box) and removed, and revoked at Google, on disconnect.

gmail.readonly is a restricted scope: until Google has verified the app, only listed test users
can connect.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
import logging
import os
import re
import time
import urllib.parse
import urllib.request

import secret_box

log = logging.getLogger("job_scraper.gmail_tracker")

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CONSENT_VERSION = "2026-12-24"
CALLBACK_PATH = "/oauth/gmail/callback"
STATE_TTL_S = 600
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
    refresh_token   TEXT NOT NULL,
    consent_version TEXT NOT NULL,
    connected_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_sync_at    TIMESTAMPTZ
);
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
    return all(os.getenv(k, "").strip() for k in ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "SECRETS_ENC_KEY"))


# ------------------------------------------------------------------------------------ OAuth
def _mac(value: str) -> str:
    key = os.getenv("SECRETS_ENC_KEY", "").encode()
    return hmac.new(key, b"gmail-state:" + value.encode(), hashlib.sha256).hexdigest()


def make_state(clerk_id: str, nonce: str, now: float | None = None) -> str:
    """Signed and short-lived; the nonce is the browser's cookie, so only it can finish."""
    raw = f"{clerk_id}|{int((now or time.time()) + STATE_TTL_S)}"
    return base64.urlsafe_b64encode(f"{raw}|{_mac(raw + '|' + nonce)}".encode()).decode()


def read_state(state: str, nonce: str, now: float | None = None) -> str | None:
    try:
        clerk_id, expires, mac = base64.urlsafe_b64decode(state.encode()).decode().rsplit("|", 2)
        ok = bool(nonce) and hmac.compare_digest(mac, _mac(f"{clerk_id}|{expires}|{nonce}")) \
            and int(expires) >= (now or time.time())
    except (ValueError, UnicodeError):
        return None
    return clerk_id if ok else None


def auth_url(clerk_id: str, base_url: str, nonce: str) -> str:
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": os.getenv("GMAIL_CLIENT_ID", ""), "redirect_uri": base_url + CALLBACK_PATH,
        "response_type": "code", "scope": SCOPE, "access_type": "offline", "prompt": "consent",
        "state": make_state(clerk_id, nonce)})


def _http(url: str, data: dict | None = None, token: str = "") -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data is not None else None)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read()
    except OSError as e:
        raise GmailError(f"Google request failed: {type(e).__name__}") from e
    return json.loads(body) if body.strip() else {}


def exchange_code(code: str, base_url: str, http=_http) -> str:
    got = http("https://oauth2.googleapis.com/token", {
        "code": code, "client_id": os.getenv("GMAIL_CLIENT_ID", ""),
        "client_secret": os.getenv("GMAIL_CLIENT_SECRET", ""),
        "redirect_uri": base_url + CALLBACK_PATH, "grant_type": "authorization_code"})
    if SCOPE not in str(got.get("scope", "")).split() or not got.get("refresh_token"):
        raise GmailError("Gmail access was not granted")
    return got["refresh_token"]


def _access_token(refresh: str, http=_http) -> str:
    got = http("https://oauth2.googleapis.com/token", {
        "refresh_token": refresh, "client_id": os.getenv("GMAIL_CLIENT_ID", ""),
        "client_secret": os.getenv("GMAIL_CLIENT_SECRET", ""), "grant_type": "refresh_token"})
    if not got.get("access_token"):
        raise GmailError("Gmail access has expired; connect again")
    return got["access_token"]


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


def new_messages(refresh: str, seen: set, http=_http):
    """(id, sender, subject, preview, date) for unseen application-system messages."""
    token = _access_token(refresh, http)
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


def connect(cur, clerk_id: str, refresh: str) -> None:
    cur.execute("""INSERT INTO gmail_links (clerk_id, refresh_token, consent_version) VALUES (%s, %s, %s)
                   ON CONFLICT (clerk_id) DO UPDATE SET refresh_token = EXCLUDED.refresh_token,
                       consent_version = EXCLUDED.consent_version, connected_at = NOW(), last_sync_at = NULL""",
                (clerk_id, secret_box.seal(refresh), CONSENT_VERSION))


def disconnect(cur, clerk_id: str, http=_http) -> None:
    """Revoke at Google (best effort) and delete everything kept for this person."""
    cur.execute("SELECT refresh_token FROM gmail_links WHERE clerk_id = %s", (clerk_id,))
    row = cur.fetchone()
    token = secret_box.unseal(row[0]) if row else None
    cur.execute("DELETE FROM gmail_updates WHERE clerk_id = %s", (clerk_id,))
    cur.execute("DELETE FROM gmail_links WHERE clerk_id = %s", (clerk_id,))
    if token:
        try:
            http("https://oauth2.googleapis.com/revoke", {"token": token})
        except GmailError as e:
            log.warning("gmail revoke failed: %s", e)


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


def sync(cur, clerk_id: str, http=_http) -> dict:
    """Read new application mail and move or suggest stages. Returns counts only."""
    cur.execute("SELECT refresh_token FROM gmail_links WHERE clerk_id = %s FOR UPDATE", (clerk_id,))
    row = cur.fetchone()
    refresh = secret_box.unseal(row[0]) if row else None
    if not refresh:
        raise GmailError("Gmail is not connected")
    cur.execute("SELECT message_id FROM gmail_updates WHERE clerk_id = %s", (clerk_id,))
    seen = {r[0] for r in cur.fetchall()}
    applications = _applications(cur, clerk_id)
    counts = {"read": 0, "applied": 0, "suggested": 0}
    # Oldest first, so a later "interview" lands after the "received" before it.
    for msg_id, sender, subject, preview, day in sorted(new_messages(refresh, seen, http), key=lambda m: m[4]):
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
