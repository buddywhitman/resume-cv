"""Post fresh, verified-live roles into the public Telegram channel linked from the Community page.

    docker exec job-scraper-dashboard python /app/channel_poster.py [--dry-run] [--max 6]

Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID (the channel's numeric id, -100..., or @name); the bot
must be an administrator of the channel with "Post messages". Without either it prints why and exits 0,
never pretending to have posted. Each role is posted once (channel_posts), at most one per employer per
run, newest first, and only rows that carry what a reader needs (a real employer link, a place or a
stated remote arrangement). Nothing is invented: a line is left out when the field is empty.
"""
import argparse
import html
import logging
import os
import sys
import time

log = logging.getLogger("job_scraper.channel_poster")
BASE = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")

SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_posts (
    job_id    BIGINT PRIMARY KEY,
    posted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    message_id BIGINT
);
"""

_LEVEL = {"new_grad": "New grad", "intern": "Internship", "junior": "Junior", "mid": "Mid-level",
          "senior": "Senior", "lead": "Lead", "executive": "Executive"}


def _e(s) -> str:
    return html.escape(str(s or "").strip(), quote=True)


def _pay(r: dict) -> str:
    lo, hi, cur = r.get("salary_min"), r.get("salary_max"), r.get("salary_currency") or ""
    if not lo and not hi:
        return ""
    per = {"year": "/yr", "month": "/mo", "hour": "/hr"}.get(str(r.get("salary_period") or "").lower(), "")
    f = lambda n: f"{int(n):,}"
    amount = f"{f(lo)}–{f(hi)}" if lo and hi and lo != hi else f(lo or hi)
    return f"{cur} {amount}{per}".strip()


def format_role(r: dict) -> str:
    """One role as a Telegram HTML message: title, employer, facts, a single Apply link."""
    title = _e(r.get("title") or "Role")
    lines = [f"<b>{title}</b>", f"🏢 {_e(r.get('company'))}"]
    where = _e(r.get("location"))
    arrangement = _e(str(r.get("work_arrangement") or "").replace("_", " ").title())
    place = " · ".join(x for x in (where, arrangement) if x)
    if place:
        lines.append(f"📍 {place}")
    facts = [_LEVEL.get(str(r.get("role_type") or ""), ""), _e(str(r.get("employment_type") or "").replace("_", " ").title())]
    facts = [x for x in facts if x]
    if facts:
        lines.append("🎓 " + " · ".join(facts))
    pay = _pay(r)
    if pay:
        lines.append(f"💰 {_e(pay)}")
    stack = [str(x) for x in (r.get("tech_stack") or [])][:5]
    if stack:
        lines.append("🧰 " + _e(", ".join(stack)))
    if r.get("visa_supported") is True:
        lines.append("🛂 Visa sponsorship stated")
    link = f"{BASE}/go/{int(r['id'])}" if r.get("id") else _e(r.get("url"))
    lines += ["", f'<a href="{link}">Apply ↗</a> · <a href="{BASE}/feed">More roles matched to you</a>']
    return "\n".join(lines)[:4000]


def pick(conn, limit: int) -> list[dict]:
    cols = ("id", "company", "title", "url", "location", "work_arrangement", "role_type", "employment_type",
            "tech_stack", "visa_supported", "salary_min", "salary_max", "salary_currency", "salary_period")
    with conn.cursor() as cur:
        cur.execute(SCHEMA)
        cur.execute(f"""
            SELECT DISTINCT ON (company) {', '.join(cols)}
            FROM jobs_now j
            WHERE is_active AND COALESCE(is_aggregator, FALSE) = FALSE
              AND scraped_at > now() - interval '36 hours'
              AND last_seen_at > now() - interval '36 hours'
              AND url LIKE 'http%%' AND title IS NOT NULL AND company IS NOT NULL
              AND (location IS NOT NULL AND location <> '' OR work_arrangement = 'remote')
              AND NOT EXISTS (SELECT 1 FROM channel_posts c WHERE c.job_id = j.id)
            ORDER BY company, scraped_at DESC;
        """)
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    rows.sort(key=lambda r: r["id"], reverse=True)
    return rows[:limit]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max", type=int, default=6)
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN", "").strip(), os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
    if not a.dry_run and not (token and chat):
        print("TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID must both be set; nothing posted.")
        return 0
    import psycopg2
    conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    conn.autocommit = True
    roles = pick(conn, a.max)
    if a.dry_run:
        for r in roles:
            print(format_role(r), "\n---")
        print(f"{len(roles)} role(s) would be posted")
        return 0
    import asyncio
    from telegram_bot import send_telegram_message
    sent = 0
    for r in roles:
        if asyncio.run(send_telegram_message(token, chat, format_role(r))):
            with conn.cursor() as cur:
                cur.execute("INSERT INTO channel_posts (job_id) VALUES (%s) ON CONFLICT DO NOTHING;", (r["id"],))
            sent += 1
            time.sleep(3)      # Telegram allows ~20 messages a minute to one channel
        else:
            break              # a failing channel is not retried role by role
    print(f"posted {sent} of {len(roles)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
