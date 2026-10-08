"""Scheduled role digests, sent by Telegram and email.

Who gets what (one cadence per plan, never two):
  * Free: monthly, the same roles the feed shows them (FREE_TIER_ROWS), in the feed's order.
  * Pro: weekly. Ultimate: daily. The top roles, in the feed's order.

The role list comes from a feed callable the caller supplies, so the same matching the feed uses
decides what is sent, and this module only decides who is due and how the message reads. Each
send is recorded, so a rerun of the job never sends the same digest twice in one period.

The email is styled with the platform's own palette and fonts (same tokens as campaign_email),
and carries a List-Unsubscribe header scoped to "digest": opting out there only silences this
email, never Telegram (a separate toggle) and never account, billing or auth mail.
"""
import html
import os
from datetime import datetime, timedelta, timezone

import email_unsubscribe
import notification_prefs

FREE_ROWS = int(os.getenv("FREE_TIER_ROWS", "15"))
PAID_ROWS = int(os.getenv("DIGEST_PAID_ROWS", "15"))
PERIOD = {"free": timedelta(days=30), "pro": timedelta(days=7), "ultimate": timedelta(days=1)}
LABEL = {"free": "Your monthly job digest", "pro": "Your weekly job digest",
         "ultimate": "Your daily job digest"}
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me")

STYLE = {"ink": "#14110F", "cream": "#FFF9EC", "violet": "#6C3BF4", "lime": "#CCFF33",
        "turq": "#4FC9A8", "muted": "#544F47",
        "font_display": "'Bricolage Grotesque', 'Helvetica Neue', Arial, sans-serif",
        "font_body": "'Hanken Grotesk', 'Helvetica Neue', Arial, sans-serif",
        "border": "2px solid #14110F", "shadow": "5px 5px 0 rgba(20,17,15,.16)"}

# The actual wordmark, exported pixel-exact from the live site (see assets/brand/README.md) —
# not a hand-rewritten approximation in a mail client's limited CSS. Every email here is locked
# to light mode (the `color-scheme: light` meta each render() sets), so this is always the
# cream-background variant; wordmark-dark.png has no email use while that holds.
WORDMARK_URL = f"{PUBLIC_BASE_URL}/assets/brand/wordmark-light.png"


def header_html(st: dict | None = None) -> str:
    """The shared email header: the real wordmark on its own cream band. Used by digest,
    campaign_email and data_export so there is one letterhead to get right, not three."""
    st = st or STYLE
    return (f'<tr><td style="background:{st["cream"]};padding:20px 28px;border-bottom:{st["border"]}">'
            f'<img src="{WORDMARK_URL}" width="190" height="42" alt="Employed by Guaq AI" '
            f'style="display:block;border:0;outline:0"></td></tr>')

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
    """"free" (monthly), "pro" (weekly) or "ultimate" (daily). Anything unknown is free."""
    plan = (plan_tier or "free").lower()
    return plan if plan in ("pro", "ultimate") else "free"


def rows_for(plan_tier: str) -> int:
    return FREE_ROWS if cadence_for(plan_tier) == "free" else PAID_ROWS


def is_due(plan_tier: str, last_sent_at, now: datetime) -> bool:
    """True when this account's digest period has passed since its last send."""
    if last_sent_at is None:
        return True
    if last_sent_at.tzinfo is None:
        last_sent_at = last_sent_at.replace(tzinfo=timezone.utc)
    # A few hours' slack, so a daily run that starts a little earlier than yesterday's
    # still sends rather than slipping a whole day.
    return now - last_sent_at >= PERIOD[cadence_for(plan_tier)] - timedelta(hours=3)


def _e(v) -> str:
    return html.escape(str(v or ""), quote=True)


def render(roles: list[dict], plan_tier: str, to_email: str = "") -> tuple[str, str, str]:
    """(subject, plain text, html) for one digest. Roles are already ranked by the caller.
    `to_email` is embedded in the unsubscribe link, same reasoning as campaign_email.render."""
    st = STYLE
    label = LABEL[cadence_for(plan_tier)]
    unsub_url = email_unsubscribe.unsubscribe_url(PUBLIC_BASE_URL, to_email, "digest") if to_email else "#"

    if not roles:
        body_text = "No new roles matched your profile this period. Your profile is still live."
        cards_html = (f'<tr><td style="padding:20px 28px;font-family:{st["font_body"]};font-size:15px;'
                      f'color:{st["muted"]}">{_e(body_text)}</td></tr>')
        lines = [body_text]
    else:
        lines, cards = [], []
        for i, r in enumerate(roles, 1):
            title = str(r.get("title") or "Role")
            company = str(r.get("company") or "")
            match = r.get("match")
            url = str(r.get("url") or "")
            tag = f"{match}% match" if match is not None else ""
            lines.append(f"{i}. {title} — {company}" + (f" ({tag})" if tag else "") + f"\n   {url}")
            badge = (f'<span style="display:inline-block;margin-left:8px;font-size:11px;font-weight:700;'
                     f'background:{st["turq"]};color:{st["ink"]};border:1.5px solid {st["ink"]};'
                     f'padding:2px 6px;vertical-align:middle">{_e(tag)}</span>') if tag else ""
            cards.append(
                f'<tr><td style="padding:14px 28px;border-bottom:1px dashed {st["ink"]}33">'
                f'<a href="{_e(url)}" style="font-family:{st["font_body"]};font-size:16px;font-weight:700;'
                f'color:{st["ink"]};text-decoration:none">{_e(title)}</a>{badge}'
                f'<div style="font-family:{st["font_body"]};font-size:14px;color:{st["muted"]};margin-top:2px">'
                f'{_e(company)}</div></td></tr>')
        cards_html = "".join(cards)

    html_body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light"><title>{_e(label)}</title></head>
<body style="margin:0;padding:0;background:{st["cream"]}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{st["cream"]};padding:24px 12px">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:{st["cream"]};border:{st["border"]};box-shadow:{st["shadow"]}">
  {header_html(st)}
  <tr><td style="padding:24px 28px 10px">
    <h1 style="margin:0 0 10px;font-family:{st["font_display"]};font-size:24px;color:{st["ink"]};font-weight:800">{_e(label)}</h1>
  </td></tr>
  <tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cards_html}</table></td></tr>
  <tr><td style="padding:18px 28px 28px">
    <a href="{PUBLIC_BASE_URL}/feed" style="display:block;max-width:220px;box-sizing:border-box;font-family:{st["font_body"]};font-size:15px;font-weight:700;color:{st["ink"]};background:{st["lime"]};text-decoration:none;padding:11px 18px;border:{st["border"]};box-shadow:{st["shadow"]}">Open your feed</a>
  </td></tr>
  <tr><td style="padding:14px 28px;border-top:{st["border"]};background:{st["ink"]};font-family:{st["font_body"]};font-size:12px;line-height:1.6;color:{st["cream"]}">
    You get this because digests are on for your account.
    <a href="{unsub_url}" style="color:{st["cream"]};text-decoration:underline">Turn off this email</a>
  </td></tr>
</table>
</td></tr></table></body></html>"""

    text = f"{label}\n\n" + "\n".join(lines) + f"\n\nOpen your feed: {PUBLIC_BASE_URL}/feed" \
           f"\nTurn off this email: {unsub_url}"
    return label, text, html_body


def render_telegram(roles: list[dict], plan_tier: str) -> str:
    """The digest as a Telegram message (HTML parse mode): a bold heading, then each role as a
    linked title with its company and match, then the feed. Under Telegram's 4,096 limit."""
    label = LABEL[cadence_for(plan_tier)]
    feed = f'<a href="{PUBLIC_BASE_URL}/feed">Open your feed</a>'
    if not roles:
        return (f"<b>{_e(label)}</b>\n\nNo new roles matched your profile this period. "
                f"Your profile is still live.\n\n{feed}")
    lines = [f"<b>{_e(label)}</b>", ""]
    for i, r in enumerate(roles, 1):
        title, company = str(r.get("title") or "Role"), str(r.get("company") or "")
        match = r.get("match")
        url = str(r.get("url") or f"{PUBLIC_BASE_URL}/feed")
        line = f'{i}. <a href="{_e(url)}">{_e(title)}</a>\n    {_e(company)}'
        if match is not None:
            line += f" · {int(match)}% match"
        lines.append(line)
    lines += ["", f"{feed} · /help for settings"]
    text = "\n".join(lines)
    return text if len(text) <= 4000 else text[:3990].rsplit("\n", 1)[0] + "\n…"


def run_due(conn, accounts: list[dict], feed, now: datetime | None = None,
            send_email=None, send_telegram=None, dry_run: bool = False) -> dict:
    """Send every due digest. `accounts` rows: clerk_id, plan_tier, email, telegram_chat.

    dry_run counts what would be due and changes nothing: no ranking, no sends, no records. An
    account that unsubscribed from "digest" email still gets its Telegram digest if configured;
    the two channels are independent."""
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
            email = acct.get("email")
            if email and not notification_prefs.is_enabled(cur, acct["clerk_id"], "email", "digest", email=email):
                email = None
            telegram_chat = acct.get("telegram_chat")
            if telegram_chat and not notification_prefs.is_enabled(cur, acct["clerk_id"], "telegram", "digest"):
                telegram_chat = None
            subject, text, body = render(roles, plan, to_email=acct.get("email") or "")
            headers = email_unsubscribe.mail_headers(PUBLIC_BASE_URL, acct.get("email") or "", "digest")
            result = user_notify.deliver(email, telegram_chat, subject, text,
                                         send_email=send_email or _email_sender(headers, body),
                                         send_telegram=send_telegram,
                                         telegram_text=render_telegram(roles, plan))
            if result["email"] == "sent" or result["telegram"] == "sent":
                report["sent"] += 1
                for channel in ("email", "telegram"):
                    if result[channel] == "sent":
                        cur.execute("INSERT INTO digest_sends (clerk_id, sent_at, channel, roles) "
                                    "VALUES (%s, %s, %s, %s);", (acct["clerk_id"], now, channel, len(roles)))
                if notification_prefs.is_enabled(cur, acct["clerk_id"], "in_app", "digest"):
                    import company_alerts
                    company_alerts.add_notice(
                        cur, acct["clerk_id"], "digest", subject,
                        f"{len(roles)} role" + ("s" if len(roles) != 1 else "") + " ranked for you this period.", "")
            else:
                report["failed"] += 1
        if not dry_run:
            conn.commit()
    return report


def _email_sender(headers: dict, styled_html: str):
    """The default send_email for run_due: ignores user_notify's own HTML, since the digest has
    already built a styled one, and attaches the List-Unsubscribe headers."""
    import email_alerts

    def sender(to, subject, text, _plain_html):
        return email_alerts.send_campaign(to, subject, text, styled_html, headers=headers)
    return sender
