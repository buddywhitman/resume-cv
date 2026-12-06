"""Run the role digests. Scheduled from cron inside the dashboard container, the same way the
reconcile sweep runs:

    docker exec job-scraper-dashboard python /app/digest_runner.py

Use --dry-run first: it reports how many accounts are due and sends nothing. The first live run
counts every account as due, because none has a digest record yet.

Free accounts are due quarterly, Pro monthly and Ultimate weekly (see digest.py), capped per run. Accounts with no
reachable channel are skipped, and deleted accounts are never selected.
"""
import logging
import os
import sys

import psycopg2

log = logging.getLogger("job_scraper.digest_runner")


def accounts(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT u.id, u.clerk_id, COALESCE(u.plan_tier, 'free'), u.email, p.telegram_chat_id,
                   COALESCE(p.telegram_enabled, FALSE)
            FROM users u LEFT JOIN user_preferences p ON p.user_id = u.id
            WHERE u.clerk_id NOT LIKE 'deleted-%%'
              AND COALESCE(u.is_suspended, FALSE) = FALSE
              AND (u.email IS NOT NULL OR (p.telegram_enabled AND p.telegram_chat_id IS NOT NULL));
        """)
        out = []
        for uid, clerk, tier, email, chat, tg_on in cur.fetchall():
            out.append({"user_id": uid, "clerk_id": clerk, "plan_tier": tier,
                        "email": email if email and "@" in email and not email.endswith(".local") else None,
                        "telegram_chat": chat if tg_on and chat else None})
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    dry = "--dry-run" in argv
    import dashboard  # noqa: E402  (feed scorer and schema live here)
    import digest
    dsn = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
    conn = psycopg2.connect(dsn)
    try:
        def feed(clerk_id, n):
            with conn.cursor() as cur:
                return dashboard.digest_feed_for(cur, clerk_id, n)
        report = digest.run_due(conn, accounts(conn), feed, dry_run=dry)
        log.info("digest run: %s", report)
        print(report)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
