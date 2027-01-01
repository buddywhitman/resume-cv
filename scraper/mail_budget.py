"""How many emails to our own users may still go out today, through whom, and to whom it is too soon.

Two free accounts: Brevo (300 a day) and Resend (100 a day, 3,000 a month). Both also carry mail that
must always fit, so what is held back here is never spent on come-back mail or reminders:

* Brevo keeps MAIL_BREVO_RESERVE (100) free for outreach sent by hand.
* Resend keeps MAIL_RESEND_RESERVE (35) free for account mail, alerts, exports and outreach. The
  digest has already gone out when the reminders and come-back mail run, so it counts as used.

`open_pool` reads what each has sent today (by anyone, not only this code) and hands out the rest,
Brevo first, then Resend. Volume grows slowly: a day may carry at most 1.5 times the busiest of the
last seven (START at first), because mailbox providers distrust a sudden jump. It stops altogether
when Brevo's last seven days show too many complaints or dead addresses. A provider that cannot be
read is treated as full: the letters wait for tomorrow.

`history` answers "is it too soon to write to this person", for every job that writes to them.
"""
import json
import logging
import math
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

import email_alerts

log = logging.getLogger("job_scraper.mail_budget")
BREVO_DAILY_TOTAL = int(os.getenv("BREVO_DAILY_TOTAL", "300"))
BREVO_RESERVE = int(os.getenv("MAIL_BREVO_RESERVE", "100"))
RESEND_DAILY_TOTAL = int(os.getenv("RESEND_DAILY_TOTAL", "100"))
RESEND_RESERVE = int(os.getenv("MAIL_RESEND_RESERVE", "35"))
START = int(os.getenv("MAIL_RAMP_START", "40"))
GROWTH = 1.5
# Seven days at Brevo. Gmail asks senders to stay under 0.3% complaints; under two it is one person.
MAX_COMPLAINTS, MAX_COMPLAINT_RATE, MAX_DEAD_RATE, MIN_SAMPLE = 2, 0.003, 0.05, 50
REPLY_TO = "support@guaqai.me"
POSTAL = "Guaq AI Private Limited, 162, Ferns City, Doddanekundi, Mahadevapura, Bangalore 560048, India"

MIN_GAP = timedelta(days=4)             # between any two letters of ours to one person
SLOW_AFTER, SLOW_GAP = 3, timedelta(days=14)    # letters since they were last here
STOP_AFTER = 6                          # then silence until they come back

# Brevo refused the send before accepting it, so sending through Resend cannot deliver it twice.
REFUSED = (401, 402, 403, 429)


def _brevo(path: str) -> dict:
    req = urllib.request.Request("https://api.brevo.com/v3" + path, headers={
        "api-key": email_alerts.BREVO_API_KEY, "Accept": "application/json", "User-Agent": email_alerts.UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def resend_sent_today(now: datetime, fetch=None) -> int | None:
    """Emails Resend has accepted since 00:00 UTC, or None if it cannot be read."""
    def default_fetch():
        req = urllib.request.Request("https://api.resend.com/emails?limit=100", headers={
            "Authorization": f"Bearer {email_alerts.RESEND_API_KEY}", "User-Agent": email_alerts.UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    try:
        data = (fetch or default_fetch)()
        midnight = now.astimezone(timezone.utc).strftime("%Y-%m-%d")
        return sum(1 for m in data.get("data", []) if str(m.get("created_at", ""))[:10] >= midnight)
    except Exception as e:  # noqa: BLE001 - any failure must close the gate
        log.warning("cannot read Resend usage: %s", e)
        return None


def resend_left(now: datetime, fetch=None) -> int:
    used = resend_sent_today(now, fetch) if (fetch or email_alerts.RESEND_API_KEY) else None
    return 0 if used is None else max(0, RESEND_DAILY_TOTAL - RESEND_RESERVE - used)


def brevo_left(fetch=None) -> int:
    """What Brevo still takes today, less the reserve. Its `credits` also count campaigns and mail
    sent from its own site; the report counts mail sent through the API. The smaller wins."""
    if not fetch and not email_alerts.BREVO_API_KEY:
        return 0
    try:
        left = BREVO_DAILY_TOTAL - int((fetch or _brevo)("/smtp/statistics/aggregatedReport?days=1").get("requests") or 0)
        for plan in (fetch or _brevo)("/account").get("plan") or []:
            if plan.get("creditsType") == "sendLimit" and plan.get("credits") is not None:
                left = min(left, int(plan["credits"]))
        return max(0, left - BREVO_RESERVE)
    except Exception as e:  # noqa: BLE001
        log.warning("cannot read Brevo usage: %s", e)
        return 0


def unhealthy(fetch=None) -> str:
    """Why nothing should go out today, or "". Brevo's last seven days."""
    if not fetch and not email_alerts.BREVO_API_KEY:
        return ""
    try:
        r = (fetch or _brevo)("/smtp/statistics/aggregatedReport?days=7")
    except Exception as e:  # noqa: BLE001
        log.warning("cannot read Brevo's week: %s", e)
        return ""                       # brevo_left will read it as full
    sent, spam, dead = (int(r.get(k) or 0) for k in ("requests", "spamReports", "hardBounces"))
    if spam >= MAX_COMPLAINTS and spam > MAX_COMPLAINT_RATE * sent:
        return f"{spam} complaints in {sent} emails this week"
    if sent >= MIN_SAMPLE and dead > MAX_DEAD_RATE * sent:
        return f"{dead} dead addresses in {sent} emails this week"
    return ""


def sync_blocked(conn, fetch=None) -> int:
    """Addresses that bounced, complained or unsubscribed at Brevo are left alone by Resend too."""
    if not fetch and not email_alerts.BREVO_API_KEY:
        return 0
    try:
        contacts = (fetch or _brevo)("/smtp/blockedContacts?limit=100&sort=desc").get("contacts") or []
    except Exception as e:  # noqa: BLE001
        log.warning("cannot read Brevo's blocked list: %s", e)
        return 0
    import email_unsubscribe
    with conn.cursor() as cur:
        for c in contacts:
            email, code = c.get("email") or "", (c.get("reason") or {}).get("code") or ""
            if not email:
                continue
            if code.startswith("unsubscribed"):
                for scope in ("digest", "reminders", "campaign"):
                    email_unsubscribe.unsubscribe(cur, email, scope)
            else:                       # a row someone removed by hand stays removed
                cur.execute("INSERT INTO email_suppressions (address_hash, reason) VALUES (%s, %s) "
                            "ON CONFLICT (address_hash) DO NOTHING;",
                            (email_alerts.address_hash(email), f"brevo.{code or 'blocked'}"))
    conn.commit()
    return len(contacts)


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS reminder_sends (
    clerk_id TEXT NOT NULL, sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), items INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_reminder_sends_clerk ON reminder_sends (clerk_id, sent_at);
CREATE TABLE IF NOT EXISTS activation_sends (
    clerk_id TEXT NOT NULL, sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), roles INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_activation_sends_clerk ON activation_sends (clerk_id, sent_at);
ALTER TABLE activation_sends ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'new';
CREATE TABLE IF NOT EXISTS hub_alert_sends (
    alert_id BIGINT NOT NULL, sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), roles INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_hub_alert_sends_time ON hub_alert_sends (sent_at);
"""
LETTERS = ("(SELECT clerk_id, sent_at, kind FROM activation_sends "
           "UNION ALL SELECT clerk_id, sent_at, 'reminder' FROM reminder_sends)")
# Opening the site, the feed or a role, or touching the tracker. A letter of ours is not activity.
LAST_ACTIVE = """GREATEST(u.created_at,
    (SELECT MAX(d.last_seen_at) FROM device_profiles d WHERE d.clerk_id = u.clerk_id),
    (SELECT MAX(f.last_at) FROM feed_daily f WHERE f.clerk_id = u.clerk_id),
    (SELECT MAX(e.created_at) FROM apply_events e WHERE e.clerk_id = u.clerk_id),
    (SELECT MAX(a.updated_at) FROM user_job_applications a WHERE a.user_id = u.id))"""


def ramp(cur, now: datetime) -> int:
    """How many letters today may carry in all, less what it has carried."""
    cur.execute(f"SELECT (sent_at AT TIME ZONE 'UTC')::date, COUNT(*) FROM (SELECT sent_at FROM {LETTERS} l "
                "UNION ALL SELECT sent_at FROM hub_alert_sends) m WHERE sent_at >= %s GROUP BY 1;", (now - timedelta(days=8),))
    today = now.astimezone(timezone.utc).date()
    days = {d: int(n) for d, n in cur.fetchall()}
    busiest = max((n for d, n in days.items() if today - timedelta(days=7) <= d < today), default=0)
    return max(0, max(START, math.ceil(GROWTH * busiest)) - days.get(today, 0))


class Person(NamedTuple):
    last_active: datetime
    sent: dict                          # kind of letter -> when each went out, oldest first

    @property
    def last_letter(self):
        return max((t[-1] for t in self.sent.values()), default=None)

    def last(self, *kinds):
        return max((self.sent[k][-1] for k in kinds if k in self.sent), default=None)

    def count(self, kind):
        return len(self.sent.get(kind, ()))

    def too_soon(self, now: datetime) -> bool:
        """Two letters close together, or letter after letter to someone who is not reading them."""
        if not self.last_letter:
            return False
        ignored = sum(t > self.last_active for times in self.sent.values() for t in times)
        gap = SLOW_GAP if ignored >= SLOW_AFTER else MIN_GAP
        return ignored >= STOP_AFTER or now - self.last_letter < gap


def history(cur) -> dict[str, Person]:
    """{clerk_id: Person} for every account."""
    cur.execute(f"SELECT clerk_id, kind, sent_at FROM {LETTERS} l ORDER BY sent_at;")
    sent: dict[str, dict] = {}
    for clerk, kind, at in cur.fetchall():
        sent.setdefault(clerk, {}).setdefault(kind, []).append(at)
    cur.execute(f"SELECT u.clerk_id, {LAST_ACTIVE} FROM users u;")
    return {clerk: Person(active, sent.get(clerk, {})) for clerk, active in cur.fetchall()}


class Pool:
    """What may still go out today. `send` takes from Brevo first, then Resend."""

    def __init__(self, brevo: int, resend: int, cap: int, reason: str = ""):
        self.brevo, self.resend, self.cap, self.reason = brevo, resend, cap, reason

    @property
    def left(self) -> int:
        return max(0, min(self.cap, self.brevo + self.resend))

    def send(self, to, subject, text, body, headers=None) -> tuple[str, str]:
        """(provider, its id for the message). Raises when neither took it."""
        if self.left <= 0:
            raise RuntimeError("nothing left to send today")
        if self.brevo > 0:
            try:
                rid = email_alerts.send_marketing(to, subject, text, body, reply_to=REPLY_TO, headers=headers)
                self.brevo, self.cap = self.brevo - 1, self.cap - 1
                return "brevo", rid
            except urllib.error.HTTPError as e:
                if e.code not in REFUSED or self.resend <= 0:
                    raise
                log.warning("Brevo refused (%s); the rest of today goes through Resend", e.code)
                self.brevo = 0
        rid = email_alerts.send_campaign(to, subject, text, body, reply_to=REPLY_TO, headers=headers)
        self.resend, self.cap = self.resend - 1, self.cap - 1
        return "resend", rid


def open_pool(conn, now: datetime, resend_fetch=None, brevo_fetch=None) -> Pool:
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cap = ramp(cur, now)
    conn.commit()
    sync_blocked(conn, brevo_fetch)
    why = unhealthy(brevo_fetch)
    if why:
        log.error("no letters today: %s", why)
        return Pool(0, 0, 0, why)
    pool = Pool(brevo_left(brevo_fetch), resend_left(now, resend_fetch), cap)
    log.info("room today: Brevo %d, Resend %d, at most %d letters", pool.brevo, pool.resend, pool.cap)
    return pool
