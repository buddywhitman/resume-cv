"""Application reminders by email: one batched email per person, every two weeks at most.
The week between belongs to the "still open" letter (activation_email.py), which is about the same tracker.

Three nudges, all from the application tracker (user_job_applications):
  * opened from Apply ASK_AFTER_DAYS ago and never answered: "did you apply?".
  * saved for REMIND_AFTER_DAYS and the role is still live: "still open".
  * applied FOLLOWUP_AFTER_DAYS ago with no status change: "follow up".

How many a day, through which provider, and whether it is too soon after another letter of ours is
mail_budget.py's job; the come-back letters (activation_email.py) run next and share the same day.
Accounts go in batches of BATCH with a pause between sends; anyone left over stays due tomorrow.

    docker exec job-scraper-worker python /app/reminder_email.py [--dry-run]
"""
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import digest
import email_unsubscribe
import mail_budget
import notification_prefs
import notify_events

log = logging.getLogger("job_scraper.reminder_email")
ASK_AFTER_DAYS = int(os.getenv("REMINDER_ASK_AFTER_DAYS", "3"))
REMIND_AFTER_DAYS = int(os.getenv("REMINDER_AFTER_DAYS", "7"))
FOLLOWUP_AFTER_DAYS = int(os.getenv("REMINDER_FOLLOWUP_DAYS", "10"))
MIN_GAP = timedelta(days=int(os.getenv("REMINDER_MIN_GAP_DAYS", "14")))
WEEK = timedelta(days=7)                # after a "still open" letter about the same tracker
MAX_ITEMS = 8
FORGOTTEN = timedelta(days=45)           # older than this, nobody remembers; stop asking
DAILY_CAP = int(os.getenv("REMINDER_DAILY_CAP", "60"))
BATCH = int(os.getenv("REMINDER_BATCH", "10"))
PAUSE_S = 0.6


def due_items(cur, now: datetime) -> dict[int, list[dict]]:
    """{user_id: [item]}, oldest first: unanswered opens, stale saved roles still live, and applications with no news."""
    cur.execute("""
        SELECT a.user_id, a.status, a.updated_at, j.id, j.title, j.company, j.url
        FROM user_job_applications a JOIN jobs j ON j.id = a.job_id
        WHERE (a.status = 'visited' AND a.updated_at <= %s AND a.updated_at > %s)
           OR (a.status = 'saved' AND a.updated_at <= %s AND COALESCE(j.is_active, TRUE))
           OR (a.status = 'applied' AND a.updated_at <= %s AND a.updated_at > %s)
        ORDER BY a.updated_at;""",
        (now - timedelta(days=ASK_AFTER_DAYS), now - FORGOTTEN, now - timedelta(days=REMIND_AFTER_DAYS),
         now - timedelta(days=FOLLOWUP_AFTER_DAYS), now - FORGOTTEN))
    out: dict[int, list[dict]] = {}
    for uid, status, upd, jid, title, company, url in cur.fetchall():
        out.setdefault(uid, []).append({"id": jid, "title": title, "company": company, "url": url,
                                        "kind": {"applied": "followup", "visited": "ask"}.get(status, "open"),
                                        "days": max(0, (now - upd).days)})
    return out


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def render(items: list[dict], to_email: str, clerk_id: str) -> tuple[str, str, str]:
    """(subject, plain text, html). `items` may be longer than what is listed; the counts cover all of it."""
    asks = [i for i in items if i["kind"] == "ask"]
    n_open, n_fu = (sum(i["kind"] == k for i in items) for k in ("open", "followup"))
    parts = ([_n(len(asks), "role to confirm", "roles to confirm")] if asks else []) + \
            ([_n(n_open, "saved role still open", "saved roles still open")] if n_open else []) + \
            ([_n(n_fu, "application to follow up", "applications to follow up")] if n_fu else [])
    summary = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    subject = f"Did you apply to {asks[-1]['title']} at {asks[-1]['company']}?" if asks else f"Your tracker: {summary}"
    intro = f"In your tracker: {summary}." + (
        " One tap on yes or no keeps it right, and tells you what to follow up." if asks else "")
    unsub = email_unsubscribe.unsubscribe_url(digest.PUBLIC_BASE_URL, to_email, "reminders") if to_email else "#"
    rows = []
    for rank, it in enumerate(sorted(items, key=lambda i: ("ask", "followup", "open").index(i["kind"]))[:MAX_ITEMS], 1):
        ago = _n(it["days"], "day", "days") + " ago"
        what = {"ask": f"opened {ago}. Did you apply?", "open": f"saved {ago}, still open",
                "followup": f"applied {ago}, no update: a short follow-up is worth sending"}[it["kind"]]
        rows.append((digest.tracked_url(it, clerk_id, "reminder_email", rank), it["title"], f"{it['company']} - {what}"))
    cta = ("Update your tracker", f"{digest.PUBLIC_BASE_URL}/saved?utm_source=reminders&utm_medium=email")
    why, off = "You get this because you keep a tracker on Employed.", "Turn off reminders"
    page = digest.letter_html(subject, intro, rows, cta, (off, unsub), None, why, mail_budget.POSTAL)
    text = "\n\n".join([intro, "\n".join(f"{i}. {t} - {w}\n   {u}" for i, (u, t, w) in enumerate(rows, 1)),
                        f"{cta[0]}: {cta[1]}", f"{why} {off}: {unsub}", mail_budget.POSTAL])
    return subject, text, page


def run(conn, now: datetime | None = None, dry_run: bool = False, pool: mail_budget.Pool | None = None,
        sleep=time.sleep) -> dict:
    now = now or datetime.now(timezone.utc)
    report = {"candidates": 0, "sent": 0, "failed": 0, "deferred": 0, "budget": 0}
    with conn.cursor() as cur:
        cur.execute(mail_budget.SCHEMA_SQL)
        conn.commit()
        items = due_items(cur, now)
        if not items:
            return report
        if not dry_run:
            pool = pool or mail_budget.open_pool(conn, now)
        left = report["budget"] = DAILY_CAP if dry_run else min(DAILY_CAP, (pool.left + 1) // 2)     # half, so new people hear from us too
        written = mail_budget.history(cur)
        cur.execute("""
            SELECT u.id, u.clerk_id, u.email, COALESCE(u.plan_tier,'free')
            FROM users u WHERE u.id = ANY(%s) AND u.clerk_id NOT LIKE 'deleted-%%'
              AND COALESCE(u.is_suspended, FALSE) = FALSE AND u.merged_into IS NULL AND u.email LIKE '%%@%%'
              AND u.email NOT LIKE '%%.local';""", (list(items),))

        def is_due(clerk):
            p = written.get(clerk)
            if not p:
                return True
            asked, still_open = p.last("reminder"), p.last("tracker")
            return not p.too_soon(now) and (not asked or now - asked >= MIN_GAP) \
                and (not still_open or now - still_open >= WEEK)
        people = [p for p in cur.fetchall() if is_due(p[1])]
        # paid first, then the biggest backlog
        people.sort(key=lambda p: (p[3] == "free", -len(items[p[0]])))
        sent_in_batch = 0
        for uid, clerk, email, _tier in people:
            if not notification_prefs.may_email(cur, clerk, "reminders", email):
                continue
            report["candidates"] += 1
            if left <= 0:
                report["deferred"] += 1
                continue
            if dry_run:
                left -= 1
                continue
            subject, text, body = render(items[uid], email, clerk)
            try:
                via, rid = pool.send(email, subject, text, body,
                                     headers=email_unsubscribe.mail_headers(digest.PUBLIC_BASE_URL, email, "reminders"))
            except Exception as ex:  # noqa: BLE001
                report["failed"] += 1
                log.error("reminder failed for %s: %s", clerk, ex)
                left = min(left, pool.left)
                continue
            listed = min(len(items[uid]), MAX_ITEMS)
            cur.execute("INSERT INTO reminder_sends (clerk_id, sent_at, items) VALUES (%s,%s,%s);", (clerk, now, listed))
            notify_events.sent(cur, clerk, "reminders", "email", listed, email_id=rid if via == "resend" else "", now=now)
            conn.commit()                       # a crash never repeats an email already sent
            report["sent"] += 1
            left = min(left - 1, pool.left)
            sent_in_batch += 1
            sleep(PAUSE_S)
            if sent_in_batch >= BATCH:
                sent_in_batch = 0
                sleep(5)
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    import psycopg2
    _conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        print(run(_conn, dry_run="--dry-run" in sys.argv[1:]))
    finally:
        _conn.close()
