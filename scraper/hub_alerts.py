"""New roles on one public /jobs page, by email, once a week. No account needed.

Someone types an address on /jobs/<place> or a visa, entry-level or field page. We send one email with
a link; nothing else goes out until they open it. After that, at most one email every seven days, and
only when that page has new roles. Every email stops all of them in one click, which also deletes the
address from here; the link in the first email stops this form from ever writing to it again.

Company pages do not offer it: alerts for a chosen employer are part of Pro.

The form never says whether an address is known to us. Limits: PAGES pages an address, one confirmation
per page a day, ASKS_PER_IP a day from one network address, CONFIRM_DAILY_CAP a day in all. The weekly letters use the same budget as
the other letters (mail_budget.py).

    docker exec job-scraper-worker python /app/hub_alerts.py [--dry-run]
"""
import html
import logging
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import analytics
import digest
import email_alerts
import email_unsubscribe
import job_hubs
import mail_budget

log = logging.getLogger("job_scraper.hub_alerts")
SCOPE, NEVER = "jobs_page", "jobs_never"
KINDS = ("place", "cell", "topic", "gfield", "visa", "vfield", "entry")
ASKS_PER_IP = 5
PAGES = 5
CONFIRM_DAILY_CAP = int(os.getenv("HUB_ALERT_CONFIRM_DAILY_CAP", "20"))
CONFIRM_WITHIN = timedelta(days=7)
WEEK = timedelta(days=7)
ROLES = 8
PAUSE_S = 0.6
_EMAIL_RE = re.compile(r"^[^@\s<>\"',;]{1,64}@[A-Za-z0-9.-]{1,180}\.[A-Za-z]{2,24}$")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS hub_alerts (
    id           BIGSERIAL PRIMARY KEY,
    email        TEXT NOT NULL,
    path         TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    asked_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    confirmed_at TIMESTAMPTZ,
    last_sent_at TIMESTAMPTZ,
    last_job_id  BIGINT,
    UNIQUE (email, path)
);
"""


def offered(spec: dict | None) -> bool:
    return bool(spec) and spec.get("kind") in KINDS


_ASKS: dict[str, list] = {}


def ip_ok(ip: str, now: float | None = None) -> bool:
    """False once one network address has asked ASKS_PER_IP times in a day (per process)."""
    now = now or time.time()
    if len(_ASKS) > 5000:
        _ASKS.clear()
    _ASKS[ip] = [t for t in _ASKS.get(ip, []) if now - t < 86400]
    if len(_ASKS[ip]) >= ASKS_PER_IP:
        return False
    _ASKS[ip].append(now)
    return True


def page_name(spec: dict) -> str:
    """"Visa-sponsored jobs in Germany"."""
    return " ".join(p for p in job_hubs.subject(spec) if p)


def form(spec: dict) -> str:
    """The box on the page. The address goes to us only when the button is pressed."""
    return (f'<form class="hub-mail" id="hubMail" data-path="{html.escape(job_hubs.url_for(spec), quote=True)}">'
            '<label for="hubMailTo">New ones by email, once a week</label>'
            '<span class="hub-mail-row"><input id="hubMailTo" name="email" type="email" required autocomplete="email" '
            'maxlength="254" placeholder="you@example.com">'
            '<input name="_honey" tabindex="-1" autocomplete="off" aria-hidden="true" class="hub-mail-h">'
            '<button class="btn" type="submit">Email me new roles</button></span>'
            '<small role="status" id="hubMailSay">No account needed. Stop in one click. '
            f'<a href="/privacy-policy">Privacy</a></small></form><script>{FORM_JS}</script>')


FORM_JS = """(function(){var f=document.getElementById('hubMail');if(!f)return;f.addEventListener('submit',function(e){e.preventDefault();
var say=document.getElementById('hubMailSay'),b=f.querySelector('button');b.disabled=true;say.textContent='Sending...';
fetch('/api/hub-alerts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email:f.elements.email.value,path:f.dataset.path,_honey:f.elements._honey.value})})
.then(function(r){return r.json().then(function(j){return r.ok?'Check your inbox and open the link to start.':(j.message||'That did not work. Try again in a minute.')})})
.catch(function(){return 'That did not work. Try again in a minute.'}).then(function(t){say.textContent=t;b.disabled=false})})})();"""


def _token_scope(path: str) -> str:
    return "confirm:" + path


def confirm_url(base: str, email: str, path: str) -> str:
    import urllib.parse
    return f"{base.rstrip('/')}/jobs/alerts/confirm?" + urllib.parse.urlencode(
        {"email": email, "path": path, "token": email_unsubscribe.token(email, _token_scope(path))})


def ask(conn, email: str, spec: dict, base: str, now: datetime | None = None, send=None) -> str:
    """Record the request and send the link. What happened, for the log only: the visitor is told the
    same thing every time, so the form cannot be used to find out who is on the list."""
    now = now or datetime.now(timezone.utc)
    email, path = (email or "").strip().lower(), job_hubs.url_for(spec)
    if not _EMAIL_RE.match(email):
        raise ValueError("Enter a full email address.")
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('hub_alerts'));")      # two presses, one email
        cur.execute("SELECT path, asked_at, confirmed_at FROM hub_alerts WHERE email = %s;", (email,))
        mine = {p: (asked, confirmed) for p, asked, confirmed in cur.fetchall()}
        cur.execute("SELECT COUNT(*) FROM hub_alerts WHERE asked_at > %s;", (now - timedelta(days=1),))
        today = cur.fetchone()[0]
        asked, confirmed = mine.get(path, (None, None))
        why = ("already" if confirmed else "just_asked" if asked and now - asked < timedelta(days=1)
               else "too_many_pages" if path not in mine and len(mine) >= PAGES
               else "day_full" if today >= CONFIRM_DAILY_CAP
               else "suppressed" if email_alerts.is_suppressed(conn, email) or email_unsubscribe.is_unsubscribed(cur, email, NEVER)
               else "")
        if why:
            conn.rollback()
            return why
        cur.execute("INSERT INTO hub_alerts (email, path, asked_at, created_at) VALUES (%s,%s,%s,%s) "
                    "ON CONFLICT (email, path) DO UPDATE SET asked_at = EXCLUDED.asked_at;", (email, path, now, now))
        conn.commit()
    name = page_name(spec)
    subject = f"Confirm: {name}, once a week"
    intro = f"You asked for new roles by email: {name}. Press the button to start. If it was not you, ignore this and nothing more will come."
    url, off = confirm_url(base, email, path), email_unsubscribe.unsubscribe_url(base, email, NEVER)
    body = digest.letter_html(subject, intro, [], ("Start the weekly email", url), ("Never email this address", off),
                              None, "Someone entered this address on Employed.", mail_budget.POSTAL)
    text = f"{intro}\n\nStart: {url}\n\nNever email this address: {off}\n\n{mail_budget.POSTAL}"
    try:
        (send or email_alerts.send_campaign)(email, subject, text, body, reply_to=mail_budget.REPLY_TO,
                                             headers=email_unsubscribe.mail_headers(base, email, NEVER))
    except Exception:
        with conn.cursor() as cur:      # nothing was sent, so the next press must not say "check your inbox"
            cur.execute("DELETE FROM hub_alerts WHERE email = %s AND path = %s AND confirmed_at IS NULL;", (email, path))
        conn.commit()
        raise
    return "sent"


def confirm(conn, email: str, path: str, token: str) -> bool:
    email = (email or "").strip().lower()
    if not email_unsubscribe.verify(email, _token_scope(path), token):
        return False
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        # New means newer than what the page shows now. An old link starts it again after the row was cleared.
        cur.execute("""INSERT INTO hub_alerts (email, path, confirmed_at, last_sent_at, last_job_id)
                       VALUES (%s, %s, NOW(), NOW(), (SELECT MAX(id) FROM jobs))
                       ON CONFLICT (email, path) DO UPDATE SET confirmed_at = NOW(), last_sent_at = NOW(),
                           last_job_id = EXCLUDED.last_job_id WHERE hub_alerts.confirmed_at IS NULL;""", (email, path))
        for scope in (SCOPE, NEVER):
            email_unsubscribe.resubscribe(cur, email, scope)
    conn.commit()
    return True


def stop(cur, email: str) -> None:
    """Called by the unsubscribe page: every page, and the address itself."""
    cur.execute(SCHEMA_SQL)
    cur.execute("DELETE FROM hub_alerts WHERE email = %s;", ((email or "").strip().lower(),))


def new_roles(cur, spec: dict, after_id: int) -> tuple[int, list[dict], int]:
    """(how many, the newest few, the highest id seen) among live roles that arrived after `after_id`."""
    where, params = job_hubs._where(spec)
    cur.execute(f"SELECT id, title, company, location, COUNT(*) OVER (), MAX(id) OVER () FROM jobs "
                f"WHERE id > %s AND {where} ORDER BY id DESC LIMIT %s;", [after_id, *params, ROLES * 4])
    rows = cur.fetchall()
    if not rows:
        return 0, [], after_id
    seen, out = set(), []
    for jid, title, company, location, _n, _top in rows:        # one opening in five cities is one line here
        if (title, company) not in seen:
            seen.add((title, company))
            out.append({"id": jid, "title": title or "Role", "company": company or "", "location": location or ""})
    return rows[0][4], out[:ROLES], rows[0][5]


def render(spec: dict, count: int, roles: list[dict], email: str, base: str) -> tuple[str, str, str]:
    name = page_name(spec)
    subject = f"{name}: {count:,} new"
    intro = f"{count:,} new role{'s' if count != 1 else ''} since the last email. Each opens the employer's own page."
    page = f"{base}{job_hubs.url_for(spec)}?utm_source=hub_alert&utm_medium=email"
    match = f"{base}{job_hubs._cta_link(spec)}".replace("utm_source=seo&utm_medium=hub", "utm_source=hub_alert&utm_medium=email")
    off = email_unsubscribe.unsubscribe_url(base, email, SCOPE)
    rows = [(f"{base}/go/{r['id']}?s=hub", r["title"], " · ".join(filter(None, (r["company"], r["location"])))) for r in roles]
    cta, more = ("See them all", page), ("Show only the ones I am eligible for", match)
    why = "You asked for this on our jobs pages."
    body = digest.letter_html(subject, intro, rows, cta, ("Stop these emails", off), more, why, mail_budget.POSTAL)
    text = "\n\n".join([intro, "\n".join(f"{i}. {t} - {w}\n   {u}" for i, (u, t, w) in enumerate(rows, 1)),
                        f"{cta[0]}: {cta[1]}", f"{more[0]}: {more[1]}", f"{why} Stop these emails: {off}", mail_budget.POSTAL])
    return subject, text, body


def run(conn, index: dict, base: str, now: datetime | None = None, dry_run: bool = False, pool=None, sleep=time.sleep) -> dict:
    now = now or datetime.now(timezone.utc)
    report = {"due": 0, "sent": 0, "nothing_new": 0, "deferred": 0, "failed": 0}
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("DELETE FROM hub_alerts WHERE confirmed_at IS NULL AND asked_at < %s;", (now - CONFIRM_WITHIN,))
        cur.execute("SELECT id, email, path, last_job_id FROM hub_alerts WHERE confirmed_at IS NOT NULL "
                    "AND last_sent_at <= %s ORDER BY last_sent_at;", (now - WEEK,))
        due = cur.fetchall()
        conn.commit()
        report["due"] = len(due)
        if dry_run or not due:
            return report
        pool = pool or mail_budget.open_pool(conn, now)
        for i, (aid, email, path, last_id) in enumerate(due):
            if pool.left <= 0:
                report["deferred"] = len(due) - i
                break
            if email_unsubscribe.is_unsubscribed(cur, email, SCOPE) or email_alerts.is_suppressed(conn, email):
                stop(cur, email)
                conn.commit()
                continue
            spec = job_hubs.resolve(path, index)
            count, roles, top = new_roles(cur, spec, last_id or 0) if offered(spec) else (0, [], last_id)
            if not roles:
                report["nothing_new"] += 1              # asked again tomorrow
                conn.commit()
                continue
            subject, text, body = render(spec, count, roles, email, base)
            try:
                via, _ = pool.send(email, subject, text, body, headers=email_unsubscribe.mail_headers(base, email, SCOPE))
            except Exception as ex:  # noqa: BLE001 - one address never stops the rest
                conn.rollback()
                report["failed"] += 1
                log.error("weekly email %s failed: %s", aid, ex)
                continue
            cur.execute("UPDATE hub_alerts SET last_sent_at = %s, last_job_id = %s WHERE id = %s;", (now, top, aid))
            cur.execute("INSERT INTO hub_alert_sends (alert_id, sent_at, roles) VALUES (%s,%s,%s);", (aid, now, len(roles)))
            conn.commit()
            analytics.capture("hub_alert_sent", "hub-anonymous", hub_path=path, roles=count, via=via,
                              **{"$process_person_profile": False})
            report["sent"] += 1
            sleep(PAUSE_S)
    return report


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    import psycopg2
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('hub_alerts');")
            if not cur.fetchone()[0]:
                print("nobody has asked yet")
                return 0
            index = job_hubs.build_index(cur)
        conn.commit()
        print(run(conn, index, digest.PUBLIC_BASE_URL, dry_run="--dry-run" in argv))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(main())
