"""The one letter a person is due today, if any: a reason to come back that is about them.

Everyone with an account, free or paid, except people in an organisation workspace. At most one of:

* "paused"       their paid plan is on hold because the renewal failed: how to turn it back on.
* "tracker"      roles they saved or opened are still open. Weekly at most, shared with the reminders.
* "limit"        free, applying, and past what the free plan shows or allows: what Pro opens.
* "profile"      made an account, never said what they look for.
* "first_apply"  has a profile, never opened a role: three that fit.
* "new"          joined in the last 30 days and went quiet: top matches.
* "dormant"      quiet for DORMANT days: what arrived since they were last here.
* "weekly"       still around, and not on the weekly digest plan: what is new this week.

How often, how many a day and through whom is mail_budget.py's job. The order above is the order of
worth, so when the day's room runs out it is the generic letters that wait: of the first 105 sent
(Dec 2026), everyone who came back had got the "tracker" one.

Each letter respects its own switch (reminders, offers and news, role emails) and turning off role
emails turns off all of them.

    docker exec job-scraper-worker python /app/activation_email.py [--dry-run]
"""
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

import analytics
import digest
import email_unsubscribe
import free_reveals
import mail_budget
import notification_prefs

log = logging.getLogger("job_scraper.activation_email")
IDLE = timedelta(days=int(os.getenv("ACTIVATION_IDLE_DAYS", "3")))
SECOND_AFTER = timedelta(days=int(os.getenv("ACTIVATION_SECOND_DAYS", "10")))
SIGNUP_WINDOW = timedelta(days=int(os.getenv("ACTIVATION_WINDOW_DAYS", "30")))
QUIET_AFTER_DIGEST = timedelta(days=int(os.getenv("ACTIVATION_DIGEST_GAP_DAYS", "3")))
DAILY_CAP = int(os.getenv("ACTIVATION_DAILY_CAP", "200"))
MAX_RUN_S = int(os.getenv("ACTIVATION_MAX_RUN_S", "2700"))      # ranking a feed takes seconds each
TRACKER_AFTER = timedelta(days=2)       # a role saved this morning needs no reminder
WEEK = timedelta(days=7)
DORMANT = timedelta(days=14)
DORMANT_GAP = timedelta(days=21)
LIMIT_GAP = timedelta(days=30)
PAUSED_AFTER = timedelta(days=3)        # dunning.py already wrote on the day
PAUSED_GAP = timedelta(days=14)
MAX_SENDS = {"paused": 2, "limit": 2, "profile": 2, "first_apply": 2, "new": 2, "dormant": 4}
ORDER = ("paused", "tracker", "limit", "profile", "first_apply", "new", "dormant", "weekly")
CATEGORY = {"tracker": "reminders", "limit": "campaign", "paused": "campaign"}        # the rest: "digest"
TURN_OFF = {"reminders": "Turn off reminders", "campaign": "Turn off offers and news", "digest": "Turn off role emails"}
ROLES = {"first_apply": 3}              # 5 otherwise
APPLYING = 3                            # roles opened in one day by someone who is really applying
MIN_WEEKLY = 3                          # fewer new roles than this is not worth an email
PAUSE_S = 0.6

CANDIDATES_SQL = """
SELECT u.clerk_id, u.email, COALESCE(u.plan_tier, 'free'), u.created_at, COALESCE(p.onboarding_completed, FALSE),
       (SELECT MAX(g.sent_at) FROM digest_sends g WHERE g.clerk_id = u.clerk_id),
       EXISTS (SELECT 1 FROM apply_events e WHERE e.clerk_id = u.clerk_id)
         OR EXISTS (SELECT 1 FROM user_job_applications a WHERE a.user_id = u.id AND a.status <> 'saved'),
       COALESCE((SELECT MAX(d.n) FROM (SELECT COUNT(DISTINCT e.job_id) AS n FROM apply_events e
                  WHERE e.clerk_id = u.clerk_id AND e.created_at > %(now)s - INTERVAL '30 days'
                  GROUP BY (e.created_at AT TIME ZONE 'UTC')::date) d), 0),
       COALESCE((SELECT f.max_exact FROM feed_daily f WHERE f.clerk_id = u.clerk_id AND f.max_exact IS NOT NULL
                  ORDER BY f.day DESC LIMIT 1), 0),
       COALESCE(u.paused_tier, ''), u.paused_at
FROM users u LEFT JOIN user_preferences p ON p.user_id = u.id
WHERE u.clerk_id NOT LIKE 'deleted-%%' AND COALESCE(u.is_suspended, FALSE) = FALSE
  AND u.merged_into IS NULL AND u.email LIKE '%%@%%' AND u.email NOT LIKE '%%.local'
  AND COALESCE(u.platform_role, 'member') = 'member'
  AND NOT EXISTS (SELECT 1 FROM organization_members m WHERE m.is_active
                    AND (m.clerk_id = u.clerk_id OR lower(m.email) = lower(u.email)));
"""

# Roles they kept (saved, or opened from Apply and never said they applied) that are still open.
TRACKED_SQL = """
SELECT u.clerk_id, j.id, j.title, j.company, j.url
FROM user_job_applications a JOIN users u ON u.id = a.user_id JOIN jobs j ON j.id = a.job_id AND j.is_active
WHERE a.status IN ('saved', 'visited') AND a.updated_at <= %s
ORDER BY a.updated_at DESC;
"""


class Account(NamedTuple):
    clerk: str
    email: str
    plan: str
    created: datetime
    onboarded: bool
    last_digest: datetime | None
    applied: bool                       # ever opened a role, or told us they applied
    busiest: int                        # most different roles opened in one day, last 30 days
    matches: int                        # exact matches the last time they opened their feed
    paused: str = ""                    # the paid plan on hold, if any
    paused_at: datetime | None = None


def letter(now: datetime, a: Account, p: mail_budget.Person, kept: int) -> str:
    """Which letter this person is due, or "" for none."""
    quiet = now - p.last_active
    if p.too_soon(now) or (a.last_digest and now - a.last_digest < QUIET_AFTER_DIGEST):
        return ""

    def may(kind, gap):
        last = p.last(kind)
        return p.count(kind) < MAX_SENDS[kind] and (not last or now - last >= gap)

    if a.plan == "free" and a.paused and a.paused_at and now - a.paused_at >= PAUSED_AFTER and may("paused", PAUSED_GAP):
        return "paused"
    told = p.last("tracker", "reminder")
    if kept and quiet >= IDLE and (not told or now - told >= WEEK):
        return "tracker"
    if a.plan == "free" and may("limit", LIMIT_GAP) and (
            a.busiest >= free_reveals.APPLY_LIMIT or (a.busiest >= APPLYING and a.matches > free_reveals.CAP)):
        return "limit"
    if not a.onboarded:
        return "profile" if quiet >= IDLE and may("profile", SECOND_AFTER) else ""
    if quiet >= IDLE and not a.applied and may("first_apply", SECOND_AFTER):
        return "first_apply"
    if quiet >= IDLE and now - a.created <= SIGNUP_WINDOW and a.applied and may("new", SECOND_AFTER):
        return "new"
    if quiet >= DORMANT:
        return "dormant" if may("dormant", DORMANT_GAP) else ""
    if a.plan != "ultimate" and now - a.created >= WEEK and now - (p.last_letter or a.created) >= WEEK \
            and (not a.last_digest or now - a.last_digest >= WEEK):
        return "weekly"
    return ""


def render(kind: str, roles: list[dict], a: Account, kept: int = 0, again: bool = False) -> tuple[str, str, str]:
    """(subject, plain text, html)."""
    base = digest.PUBLIC_BASE_URL
    utm = f"utm_source=activation&utm_medium=email&utm_content={kind}"
    cta, more = ("See your matches", f"{base}/feed?{utm}"), None
    top = f"{roles[0].get('title')} at {roles[0].get('company')}" if roles else ""
    rest = f", and {len(roles) - 1} more" if len(roles) > 1 else ""
    if kind == "tracker":
        subject = f"{top} is still open" + (f", with {kept - 1} more you saved" if kept > 1 else "")
        intro = "You kept these and they are still taking applications."
        more = ("Already applied? Update your tracker", f"{base}/saved?{utm}")
    elif kind == "limit":
        subject = (f"Your profile matches {a.matches:,} open roles" if a.matches > free_reveals.CAP
                   else f"You used all {free_reveals.APPLY_LIMIT} of a day's applications")
        intro = ""
        if a.matches > free_reveals.CAP:
            intro = (f"When you last opened your feed, {a.matches:,} open roles matched your profile and the free plan "
                     f"showed the top {free_reveals.CAP}. ")
        if a.busiest >= free_reveals.APPLY_LIMIT:
            intro += f"You also used all {free_reveals.APPLY_LIMIT} of a day's applications. " if intro else \
                f"You opened {free_reveals.APPLY_LIMIT} roles in one day, the most the free plan allows. "
        intro += "Pro shows every role you are eligible for, with no daily limit on applications."
        cta, more = ("See what Pro opens", f"{base}/?plans=1&{utm}"), ("Back to your matches", f"{base}/feed?{utm}")
    elif kind == "paused":
        plan = a.paused.title()
        subject = f"Your {plan} plan is paused"
        intro = (f"The last renewal did not go through, so your {plan} features are off. Often this means UPI AutoPay was "
                 "switched off in your UPI app, or the bank declined it. Your profile, saved roles and tracker are as you "
                 "left them. If you meant to stop, there is nothing to do: a paused plan is not charged again.")
        cta, more = (f"Turn {plan} back on", f"{base}/?billing=1&{utm}"), ("Compare plans", f"{base}/?plans=1&{utm}")
    elif kind == "profile":
        subject = "Tell us what you are looking for"
        intro = ("You made an account but have not set up your profile yet. Add your field, your experience and where you "
                 "can work, and your feed shows only roles you are eligible for.")
        cta = ("Set up your profile", f"{base}/feed?{utm}")
    elif kind == "first_apply":
        subject = f"{top} fits your profile"
        intro = ("Your profile is ready. These are open now and fit it. Each link goes to the employer's own page, where "
                 "you apply directly.")
    elif kind == "weekly":
        subject, intro = f"New this week: {top}{rest}", "New in the last seven days, matched to your profile."
    elif kind == "dormant":
        subject, intro = f"{top}{rest} for you", "New since you were last here, matched to your profile."
    else:
        subject = f"{top}{rest} for you"
        intro = ("Still open, and still matching your profile." if again
                 else "These are open now and match the profile you set up.")
    category = CATEGORY.get(kind, "digest")
    off = TURN_OFF[category]
    unsub = email_unsubscribe.unsubscribe_url(base, a.email, category) if a.email else "#"
    why = "You get this because you have an Employed account."
    rows = [(digest.tracked_url(r, a.clerk, "activation_email", i), str(r.get("title") or "Role"), str(r.get("company") or ""))
            for i, r in enumerate(roles, 1)]
    page = digest.letter_html(subject, intro, rows, cta, (off, unsub), more, why, mail_budget.POSTAL)
    text = "\n\n".join(filter(None, [
        intro, "\n".join(f"{i}. {t} - {c}\n   {u}" for i, (u, t, c) in enumerate(rows, 1)),
        f"{cta[0]}: {cta[1]}", f"{more[0]}: {more[1]}" if more else "", f"{why} {off}: {unsub}", mail_budget.POSTAL]))
    return subject, text, page


def due_letters(cur, now: datetime) -> list[tuple]:
    """[(kind, Account, kept roles, Person)], most worthwhile first, then the most recently here."""
    people = mail_budget.history(cur)
    cur.execute(TRACKED_SQL, (now - TRACKER_AFTER,))
    kept: dict[str, list] = {}
    for clerk, jid, title, company, url in cur.fetchall():
        kept.setdefault(clerk, []).append({"id": jid, "title": title, "company": company, "url": url})
    cur.execute(CANDIDATES_SQL, {"now": now})
    out = []
    for row in cur.fetchall():
        a = Account(*row)
        p = people.get(a.clerk)
        kind = letter(now, a, p, len(kept.get(a.clerk, ()))) if p else ""
        if kind:
            out.append((kind, a, kept.get(a.clerk, []), p))
    out.sort(key=lambda x: (ORDER.index(x[0]), -x[3].last_active.timestamp()))
    return out


def roles_for(kind: str, a: Account, kept: list[dict], p: mail_budget.Person, feed, now: datetime) -> list[dict] | None:
    """The roles in this letter; None when the letter is not worth sending without them."""
    n = ROLES.get(kind, 5)
    if kind in ("paused", "limit", "profile"):
        return []
    if kind == "tracker":               # theirs first; new matches only to fill a short list
        ids = {r["id"] for r in kept}
        return (kept + [r for r in (feed(a.clerk, n) if len(kept) < 3 else []) if r.get("id") not in ids])[:n]
    since = {"weekly": now - WEEK, "dormant": p.last_active}.get(kind)
    roles = (feed(a.clerk, n, since) if since else feed(a.clerk, n))[:n]
    return roles if len(roles) >= (MIN_WEEKLY if kind == "weekly" else 1) else None


def run(conn, feed, now: datetime | None = None, dry_run: bool = False, pool: mail_budget.Pool | None = None,
        sleep=time.sleep, clock=time.monotonic) -> dict:
    """feed(clerk_id, n, since=None) -> roles shaped as dashboard.digest_feed_for returns them."""
    now, started = now or datetime.now(timezone.utc), clock()
    report = {"due": 0, "sent": 0, "failed": 0, "deferred": 0, "no_matches": 0, "turned_off": 0, "by_letter": {}, "via": {}}
    with conn.cursor() as cur:
        cur.execute(digest.SCHEMA_SQL)        # read below; absent until the digest has first run
        cur.execute(mail_budget.SCHEMA_SQL)
        conn.commit()
        due = due_letters(cur, now)
        report["due"] = len(due)
        if dry_run:
            for kind, *_ in due:
                report["by_letter"][kind] = report["by_letter"].get(kind, 0) + 1
            conn.rollback()
            return report
        pool = pool or mail_budget.open_pool(conn, now)
        room = report["room"] = min(DAILY_CAP, pool.left)
        for i, (kind, a, kept, p) in enumerate(due):
            if report["sent"] >= room or pool.left <= 0 or clock() - started > MAX_RUN_S:
                report["deferred"] = len(due) - i
                break
            category = CATEGORY.get(kind, "digest")
            if not all(notification_prefs.may_email(cur, a.clerk, c, a.email) for c in {category, "digest"}):
                report["turned_off"] += 1
                continue
            try:
                roles = roles_for(kind, a, kept, p, feed, now)
                if roles is None:
                    report["no_matches"] += 1
                    continue
                subject, text, body = render(kind, roles, a, len(kept), p.count(kind) > 0)
                via, rid = pool.send(a.email, subject, text, body,
                                     headers=email_unsubscribe.mail_headers(digest.PUBLIC_BASE_URL, a.email, category))
            except Exception as ex:  # noqa: BLE001 - one person's letter never stops the rest
                conn.rollback()
                report["failed"] += 1
                log.error("%s letter failed for %s: %s", kind, a.clerk, ex)
                continue
            cur.execute("INSERT INTO activation_sends (clerk_id, sent_at, roles, kind) VALUES (%s,%s,%s,%s);",
                        (a.clerk, now, len(roles), kind))
            conn.commit()                       # a crash never repeats an email already sent
            analytics.capture("activation_email_sent", a.clerk, letter=kind, nudge=p.count(kind) + 1, roles=len(roles),
                              plan=a.plan, via=via)
            report["sent"] += 1
            report["by_letter"][kind] = report["by_letter"].get(kind, 0) + 1
            report["via"][via] = report["via"].get(via, 0) + 1
            sleep(PAUSE_S)
    conn.commit()
    return report


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    import psycopg2
    import dashboard  # noqa: E402  (feed scorer lives here)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        def feed(clerk_id, n, since=None):
            with conn.cursor() as cur:
                return dashboard.digest_feed_for(cur, clerk_id, n, since)
        print(run(conn, feed, dry_run="--dry-run" in argv))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(main())
