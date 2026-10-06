"""Scheduled role digests, sent by Telegram and email.

Who gets what:
  * free accounts: monthly, the same roles the feed shows them (FREE_TIER_ROWS), ranked by match.
  * Pro and Ultimate: weekly, the top roles ranked by match.

The role list comes from a feed callable the caller supplies, so the same matching the feed uses
decides what is sent, and this module only decides who is due and how the message reads. Each
send is recorded, so a rerun of the job never sends the same digest twice in one period.
"""
import html
import os
from datetime import datetime, timedelta, timezone

FREE_ROWS = int(os.getenv("FREE_TIER_ROWS", "15"))
PAID_ROWS = int(os.getenv("DIGEST_PAID_ROWS", "15"))
PERIOD = {"free": timedelta(days=30), "paid": timedelta(days=7)}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS digest_sends (
    clerk_id   TEXT NOT NULL,
    sent_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    channel    TEXT NOT NULL,
    roles      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_digest_sends_clerk ON digest_sends (clerk_id, sent_at);
"""


def cadence_for(plan_tier: str) -> str:
    return "paid" if (plan_tier or "free") in ("pro", "ultimate") else "free"


def rows_for(plan_tier: str) -> int:
    return PAID_ROWS if cadence_for(plan_tier) == "paid" else FREE_ROWS


def is_due(plan_tier: str, last_sent_at, now: datetime) -> bool:
    """True when this account's digest period has passed since its last send."""
    if last_sent_at is None:
        return True
    if last_sent_at.tzinfo is None:
        last_sent_at = last_sent_at.replace(tzinfo=timezone.utc)
    return now - last_sent_at >= PERIOD[cadence_for(plan_tier)]


def render(roles: list[dict], plan_tier: str) -> tuple[str, str, str]:
    """(subject, plain text, html) for one digest. Roles are already ranked by the caller."""
    cadence = cadence_for(plan_tier)
    label = "Your weekly job digest" if cadence == "paid" else "Your monthly job digest"
    if not roles:
        text = f"{label}\n\nNo new roles matched your profile this period. Your profile is still live."
        return label, text, f"<p>{html.escape(text)}</p>"
    lines, items = [], []
    for i, r in enumerate(roles, 1):
        title = str(r.get("title") or "Role")
        company = str(r.get("company") or "")
        match = r.get("match")
        url = str(r.get("url") or "")
        tag = f" ({match}% match)" if match is not None else ""
        lines.append(f"{i}. {title} — {company}{tag}\n   {url}")
        items.append(f'<li><a href="{html.escape(url, quote=True)}">{html.escape(title)}</a> — '
                     f'{html.escape(company)}{html.escape(tag)}</li>')
    text = f"{label}\n\n" + "\n".join(lines) + "\n\nManage digests on your profile."
    body = f"<p>{html.escape(label)}</p><ol>{''.join(items)}</ol><p>Manage digests on your profile.</p>"
    return label, text, body


def run_due(conn, accounts: list[dict], feed, now: datetime | None = None,
            send_email=None, send_telegram=None, dry_run: bool = False) -> dict:
    """Send every due digest. `accounts` rows: clerk_id, plan_tier, email, telegram_chat.

    dry_run counts what would be due and changes nothing: no ranking, no sends, no records."""
    import user_notify  # noqa: E402
    now = now or datetime.now(timezone.utc)
    report = {"due": 0, "sent": 0, "skipped": 0, "failed": 0}
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        for acct in accounts:
            cur.execute("SELECT MAX(sent_at) FROM digest_sends WHERE clerk_id = %s;", (acct["clerk_id"],))
            last = cur.fetchone()[0]
            plan = acct.get("plan_tier") or "free"
            if not is_due(plan, last, now):
                report["skipped"] += 1
                continue
            report["due"] += 1
            if dry_run:
                continue
            roles = feed(acct["clerk_id"], rows_for(plan))[:rows_for(plan)]
            subject, text, _html = render(roles, plan)
            # The body is the list without its heading, since deliver() adds the title itself.
            result = user_notify.deliver(acct.get("email"), acct.get("telegram_chat"), subject,
                                         text.split("\n\n", 1)[-1][:3500],
                                         send_email=send_email, send_telegram=send_telegram)
            if result["email"] == "sent" or result["telegram"] == "sent":
                report["sent"] += 1
                for channel in ("email", "telegram"):
                    if result[channel] == "sent":
                        cur.execute("INSERT INTO digest_sends (clerk_id, sent_at, channel, roles) "
                                    "VALUES (%s, %s, %s, %s);", (acct["clerk_id"], now, channel, len(roles)))
            else:
                report["failed"] += 1
        if not dry_run:
            conn.commit()
    return report
