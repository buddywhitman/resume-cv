"""Send a campaign to every real user with a usable email. Run from inside the dashboard
container:

    docker exec job-scraper-dashboard python /app/send_campaign.py v1-0-release --dry-run
    docker exec job-scraper-dashboard python /app/send_campaign.py v1-0-release

--dry-run prints who would receive it and sends nothing. Each (campaign, account) pair sends at
most once ever (campaign_email.run_campaign), so rerunning after a crash never repeats a send.
"""
import logging
import os
import sys

import psycopg2

log = logging.getLogger("job_scraper.send_campaign")

# Test and synthetic accounts: never a real inbox.
_TEST_CLERK_PREFIXES = ("deleted-", "t_e2e_", "test_")
_TEST_EMAIL_SUFFIXES = ("@x.test", ".local", "@example.com", "@example.in")


def recipients(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT u.clerk_id, u.email, p.telegram_chat_id, COALESCE(p.telegram_enabled, FALSE)
            FROM users u LEFT JOIN user_preferences p ON p.user_id = u.id
            WHERE u.merged_into IS NULL AND COALESCE(u.is_suspended, FALSE) = FALSE
              AND u.email IS NOT NULL AND u.email LIKE '%%@%%'
              AND u.clerk_id NOT IN ('dev_admin', 'anonymous');
        """)
        out = []
        for clerk, email, tg_chat, tg_on in cur.fetchall():
            if clerk.startswith(_TEST_CLERK_PREFIXES):
                continue
            if any(email.lower().endswith(suf) for suf in _TEST_EMAIL_SUFFIXES):
                continue
            out.append({"clerk_id": clerk, "email": email,
                       "telegram_chat": tg_chat if tg_on and tg_chat else None})
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("usage: send_campaign.py <campaign_id> [--dry-run]")
        return 2
    campaign_id, dry = argv[0], "--dry-run" in argv
    import campaign_email  # noqa: E402
    conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    try:
        who = recipients(conn)
        if dry:
            print({"would_send": len(who)})
            for r in who[:20]:
                print(" ", r["email"])
            if len(who) > 20:
                print(f"  ... and {len(who) - 20} more")
            return 0
        report = campaign_email.run_campaign(conn, campaign_id, who)
        log.info("campaign %s: %s", campaign_id, report)
        print(report)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
