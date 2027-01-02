"""Scheduled role digests, sent by Telegram and email.

Who gets what (one cadence per plan, never two):
  * Free: quarterly, the same roles the feed shows them (FREE_TIER_ROWS), in the feed's order.
  * Pro: monthly. Ultimate: weekly. The top roles, in the feed's order.

Email volume is capped per run (DAILY_EMAIL_CAP) so the Resend free tier (100 a day, 3,000 a
month) also covers alerts, account mail and outreach. The most overdue go first, paid before
free; the rest stay due and roll into the next day, which spreads everyone across the month.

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
import hunt_plan
import notification_prefs
import notify_events

FREE_ROWS = int(os.getenv("FREE_TIER_ROWS", "15"))
PAID_ROWS = int(os.getenv("DIGEST_PAID_ROWS", "15"))
PERIOD = {"free": timedelta(days=90), "pro": timedelta(days=30), "ultimate": timedelta(days=7)}
DAILY_EMAIL_CAP = int(os.getenv("DIGEST_DAILY_EMAIL_CAP", "30"))
LABEL = {"free": "Your quarterly job digest", "pro": "Your monthly job digest",
         "ultimate": "Your weekly job digest"}
HOW_OFTEN = {"free": "every three months", "pro": "once a month", "ultimate": "once a week"}
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me")

STYLE = {"ink": "#14110F", "cream": "#FFF9EC", "violet": "#6C3BF4", "lime": "#CCFF33",
        "turq": "#4FC9A8", "muted": "#544F47",
        "font_display": "'Bricolage Grotesque', 'Helvetica Neue', Arial, sans-serif",
        "font_body": "'Hanken Grotesk', 'Helvetica Neue', Arial, sans-serif",
        "border": "2px solid #14110F", "shadow": "5px 5px 0 rgba(20,17,15,.16)"}

# The actual wordmark, exported pixel-exact from the live site (see assets/brand/README.md) -
# available in both light and dark background variants.
WORDMARK_LIGHT_URL = f"{PUBLIC_BASE_URL}/assets/brand/wordmark-light.png"
WORDMARK_DARK_URL = f"{PUBLIC_BASE_URL}/assets/brand/wordmark-dark.png"
WORDMARK_URL = WORDMARK_LIGHT_URL

EMAIL_DARK_MODE_CSS = """<style>
  :root { color-scheme: light dark; supported-color-schemes: light dark; }
  @media (prefers-color-scheme: dark) {
    body, .email-bg { background-color: #14110F !important; }
    .email-card { background-color: #211D19 !important; border-color: rgba(255,249,236,0.25) !important; box-shadow: 4px 4px 0 rgba(255,249,236,0.12) !important; }
    .email-header-band { background-color: #211D19 !important; border-bottom: 2px solid rgba(255,249,236,0.25) !important; }
    .wordmark-light-img { display: none !important; }
    .wordmark-dark-img { display: block !important; }
    .email-title, .email-text-main, h1, h2, h3 { color: #FFF9EC !important; }
    .email-text-muted, p, .email-company { color: #BDB4A6 !important; }
    .email-card-row { border-bottom-color: rgba(255,249,236,0.18) !important; }
    .email-btn-primary { background-color: #CCFF33 !important; color: #14110F !important; border-color: #14110F !important; }
    .email-footer-band { background-color: #14110F !important; border-top: 2px solid rgba(255,249,236,0.25) !important; color: #BDB4A6 !important; }
    .email-footer-band a { color: #FFF9EC !important; }
  }
  [data-ogsc] body, [data-ogsb] body, [data-ogsc] .email-bg, [data-ogsb] .email-bg { background-color: #14110F !important; }
  [data-ogsc] .email-card, [data-ogsb] .email-card { background-color: #211D19 !important; border-color: rgba(255,249,236,0.25) !important; }
  [data-ogsc] .email-header-band, [data-ogsb] .email-header-band { background-color: #211D19 !important; }
  [data-ogsc] .wordmark-light-img { display: none !important; }
  [data-ogsc] .wordmark-dark-img { display: block !important; }
  [data-ogsc] h1, [data-ogsc] .email-title { color: #FFF9EC !important; }
  [data-ogsc] p, [data-ogsc] .email-text-muted { color: #BDB4A6 !important; }
</style>"""


def header_html(st: dict | None = None) -> str:
    """The shared email header: the real wordmark on its own band, supporting both light and
    dark mode email clients seamlessly. Used by digest, campaign_email, data_export and role_alerts."""
    st = st or STYLE
    return (
        f'<tr><td class="email-header-band" style="background:{st["cream"]};padding:20px 28px;border-bottom:{st["border"]}">'
        f'<a href="{PUBLIC_BASE_URL}" style="text-decoration:none;display:inline-block;border:0;outline:0">'
        f'<img class="wordmark-light-img" src="{WORDMARK_LIGHT_URL}" width="190" height="42" alt="Employed by Guaq AI" '
        f'style="display:block;border:0;outline:0;max-width:190px;height:auto;font-family:\'Bricolage Grotesque\',Arial,sans-serif;font-size:20px;font-weight:800;color:{st["ink"]};">'
        f'<!--[if !mso]><!-->'
        f'<img class="wordmark-dark-img" src="{WORDMARK_DARK_URL}" width="190" height="42" alt="Employed by Guaq AI" '
        f'style="display:none;border:0;outline:0;max-width:190px;height:auto;font-family:\'Bricolage Grotesque\',Arial,sans-serif;font-size:20px;font-weight:800;color:#FFF9EC;">'
        f'<!--<![endif]-->'
        f'</a></td></tr>'
    )

def letter_html(subject: str, intro: str, rows: list[tuple[str, str, str]], cta: tuple[str, str],
                unsub: tuple[str, str], more: tuple[str, str] | None = None, why: str = "", postal: str = "") -> str:
    """One short letter: a sentence, roles as (url, title, line under it), one button, and a way out.
    `more` is a quieter second link, `unsub` the (label, url) that stops this kind of email."""
    st = STYLE
    cards = "".join(
        f'<tr class="email-card-row"><td style="padding:12px 28px;border-bottom:1px dashed {st["ink"]}33">'
        f'<a href="{_e(url)}" class="email-text-main" style="font-family:{st["font_body"]};font-size:16px;font-weight:700;'
        f'color:{st["ink"]};text-decoration:none">{_e(title)}</a>'
        f'<div class="email-company" style="font-family:{st["font_body"]};font-size:14px;color:{st["muted"]};margin-top:2px">'
        f'{_e(line)}</div></td></tr>' for url, title, line in rows)
    second = (f'<p style="margin:14px 0 0;font-family:{st["font_body"]};font-size:15px"><a href="{_e(more[1])}" '
              f'class="email-text-main" style="color:{st["ink"]}">{_e(more[0])}</a></p>') if more else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">'
            f'{EMAIL_DARK_MODE_CSS}<title>{_e(subject)}</title></head>'
            f'<body class="email-bg" style="margin:0;padding:0;background:{st["cream"]}">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="email-bg" '
            f'style="background:{st["cream"]};padding:24px 12px"><tr><td align="center">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="email-card" '
            f'style="max-width:600px;background:{st["cream"]};border:{st["border"]}">{header_html(st)}'
            f'<tr><td style="padding:24px 28px 10px"><p class="email-text-main" style="margin:0;font-family:{st["font_body"]};'
            f'font-size:16px;line-height:1.5;color:{st["ink"]}">{_e(intro)}</p></td></tr>{cards}'
            f'<tr><td style="padding:20px 28px 24px"><a href="{_e(cta[1])}" class="email-btn-primary" '
            f'style="display:inline-block;font-family:{st["font_body"]};font-size:15px;font-weight:700;color:{st["ink"]};'
            f'background:{st["lime"]};text-decoration:none;padding:12px 18px;border:{st["border"]}">{_e(cta[0])}</a>{second}</td></tr>'
            f'<tr><td class="email-footer-band" style="padding:14px 28px;background:{st["ink"]};color:{st["cream"]};'
            f'font-family:{st["font_body"]};font-size:12px;line-height:1.6">{_e(why)} '
            f'<a href="{_e(unsub[1])}" style="color:{st["cream"]};text-decoration:underline">{_e(unsub[0])}</a>'
            f'{"<br>" + _e(postal) if postal else ""}</td></tr></table></td></tr></table></body></html>')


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
    """"free" (quarterly), "pro" (monthly) or "ultimate" (weekly). Anything unknown is free."""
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
    # A few hours' slack, so a run that starts a little earlier than the last one
    # still sends rather than slipping a whole day.
    return now - last_sent_at >= PERIOD[cadence_for(plan_tier)] - timedelta(hours=3)


def _e(v) -> str:
    return html.escape(str(v or ""), quote=True)


def tracked_url(role: dict, clerk_id: str, surface: str, rank: int) -> str:
    """The role's link through /go/<id> (apply_tracking.go_url), so a click from an email or a
    Telegram message is recorded like a click in the feed. The raw URL when there is no job id
    or no account to attribute it to."""
    raw = str(role.get("url") or "")
    if not clerk_id or not role.get("id"):
        return raw
    import apply_tracking
    return apply_tracking.go_url(PUBLIC_BASE_URL, clerk_id, role["id"], surface, rank) or raw


def render(roles: list[dict], plan_tier: str, to_email: str = "", clerk_id: str = "",
           hunt: dict | None = None) -> tuple[str, str, str]:
    """(subject, plain text, html) for one digest. Roles are already ranked by the caller.
    `to_email` is embedded in the unsubscribe link, same reasoning as campaign_email.render.
    `clerk_id` signs each role link so its click is recorded (tracked_url)."""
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
            url = tracked_url(r, clerk_id, "digest_email", i)
            tag = f"{match}% match" if match is not None else ""
            lines.append(f"{i}. {title} - {company}" + (f" ({tag})" if tag else "") + f"\n   {url}")
            badge = (f'<span style="display:inline-block;margin-left:8px;font-size:11px;font-weight:700;'
                     f'background:{st["turq"]};color:{st["ink"]};border:1.5px solid {st["ink"]};'
                     f'padding:2px 6px;vertical-align:middle">{_e(tag)}</span>') if tag else ""
            cards.append(
                f'<tr class="email-card-row"><td style="padding:14px 28px;border-bottom:1px dashed {st["ink"]}33">'
                f'<a href="{_e(url)}" class="email-text-main" style="font-family:{st["font_body"]};font-size:16px;font-weight:700;'
                f'color:{st["ink"]};text-decoration:none">{_e(title)}</a>{badge}'
                f'<div class="email-company" style="font-family:{st["font_body"]};font-size:14px;color:{st["muted"]};margin-top:2px">'
                f'{_e(company)}</div></td></tr>')
        cards_html = "".join(cards)

    # BL-16: the week's plan (hunt_plan.build) above the roles, when there is one.
    plan_text = hunt_plan.text_block(hunt) if hunt else ""
    plan_html = ""
    if plan_text:
        items = "".join(f'<li style="margin:0 0 4px">{_e(hunt_plan.step_line(x))}</li>' for x in hunt["steps"])
        plan_html = (f'<tr><td style="padding:4px 28px 14px;font-family:{st["font_body"]};font-size:15px;color:{st["ink"]}">'
                     f'<div style="font-weight:700;margin:0 0 6px">Your plan this week</div>'
                     f'<ol style="margin:0;padding-left:20px">{items}</ol>'
                     f'<a href="{PUBLIC_BASE_URL}/saved?utm_source=digest&amp;utm_medium=email&amp;utm_content=plan" '
                     f'style="color:{st["ink"]}">Open your plan</a></td></tr>')
        cards_html = plan_html + cards_html
        lines = [plan_text, f"Open your plan: {PUBLIC_BASE_URL}/saved?utm_source=digest&utm_medium=email&utm_content=plan", ""] + lines

    html_body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">{EMAIL_DARK_MODE_CSS}<title>{_e(label)}</title></head>
<body class="email-bg" style="margin:0;padding:0;background:{st["cream"]}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="email-bg" style="background:{st["cream"]};padding:24px 12px">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="email-card" style="max-width:600px;background:{st["cream"]};border:{st["border"]};box-shadow:{st["shadow"]}">
  {header_html(st)}
  <tr><td style="padding:24px 28px 10px">
    <h1 class="email-title" style="margin:0 0 10px;font-family:{st["font_display"]};font-size:24px;color:{st["ink"]};font-weight:800">{_e(label)}</h1>
  </td></tr>
  <tr><td><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{cards_html}</table></td></tr>
  <tr><td style="padding:18px 28px 28px">
    <a href="{PUBLIC_BASE_URL}/feed?utm_source=digest&amp;utm_medium=email" class="email-btn-primary" style="display:block;max-width:220px;box-sizing:border-box;font-family:{st["font_body"]};font-size:15px;font-weight:700;color:{st["ink"]};background:{st["lime"]};text-decoration:none;padding:11px 18px;border:{st["border"]};box-shadow:{st["shadow"]}">Open your feed</a>
  </td></tr>
  <tr><td class="email-footer-band" style="padding:14px 28px;border-top:{st["border"]};background:{st["ink"]};font-family:{st["font_body"]};font-size:12px;line-height:1.6;color:{st["cream"]}">
    You get this {HOW_OFTEN[cadence_for(plan_tier)]} because digests are on for your account.
    <a href="{unsub_url}" style="color:{st["cream"]};text-decoration:underline">Turn off this email</a>
  </td></tr>
</table>
</td></tr></table></body></html>"""

    text = f"{label}\n\n" + "\n".join(lines) + f"\n\nOpen your feed: {PUBLIC_BASE_URL}/feed?utm_source=digest&utm_medium=email" \
           f"\nYou get this {HOW_OFTEN[cadence_for(plan_tier)]} because digests are on for your account." \
           f"\nTurn off this email: {unsub_url}"
    return label, text, html_body


def render_telegram(roles: list[dict], plan_tier: str, clerk_id: str = "") -> str:
    """The digest as a Telegram message (HTML parse mode): a bold heading, then each role as a
    linked title with its company and match, then the feed. Under Telegram's 4,096 limit."""
    label = LABEL[cadence_for(plan_tier)]
    feed = f'<a href="{PUBLIC_BASE_URL}/feed?utm_source=digest&amp;utm_medium=telegram">Open your feed</a>'
    if not roles:
        return (f"<b>{_e(label)}</b>\n\nNo new roles matched your profile this period. "
                f"Your profile is still live.\n\n{feed}")
    lines = [f"<b>{_e(label)}</b>", ""]
    for i, r in enumerate(roles, 1):
        title, company = str(r.get("title") or "Role"), str(r.get("company") or "")
        match = r.get("match")
        url = tracked_url(r, clerk_id, "digest_telegram", i) or f"{PUBLIC_BASE_URL}/feed"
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
    report = {"due": 0, "sent": 0, "skipped": 0, "failed": 0, "deferred": 0}
    emailed = 0
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        if not dry_run:
            conn.commit()
        seen = []
        inbox: dict = {}            # address -> its last digest email, whichever of its accounts it was for
        for acct in accounts:
            cur.execute("SELECT MAX(sent_at), MAX(sent_at) FILTER (WHERE channel = 'email') FROM digest_sends "
                        "WHERE clerk_id = %s;", (acct["clerk_id"],))
            last, mailed = cur.fetchone()
            seen.append((acct, last))
            address = (acct.get("email") or "").lower()
            if address and mailed and (address not in inbox or mailed > inbox[address]):
                inbox[address] = mailed
        # paid first, then never sent, then longest waiting
        seen.sort(key=lambda x: (cadence_for(x[0].get("plan_tier")) == "free", x[1] is not None,
                                 x[1].timestamp() if x[1] else 0))
        for acct, last in seen:
            plan = acct.get("plan_tier") or "free"
            if not is_due(plan, last, now):
                report["skipped"] += 1
                continue
            address = (acct.get("email") or "").lower()
            if address and not is_due(plan, inbox.get(address), now):
                # Two accounts, one inbox (2 Jan 2027: the same weekly digest twice in a minute).
                acct = {**acct, "email": None}
                if not acct.get("telegram_chat"):
                    report["skipped"] += 1
                    continue
            report["due"] += 1
            if acct.get("email") and emailed >= DAILY_EMAIL_CAP and not acct.get("telegram_chat"):
                report["deferred"] += 1
                continue
            if dry_run:
                emailed += bool(acct.get("email"))
                if address:
                    inbox[address] = now
                continue
            roles = feed(acct["clerk_id"], rows_for(plan))[:rows_for(plan)]
            email = acct.get("email")
            if email and not notification_prefs.may_email(cur, acct["clerk_id"], "digest", email):
                email = None
            if email and emailed >= DAILY_EMAIL_CAP:
                email = None            # over today's cap: Telegram still goes
            emailed += bool(email)
            telegram_chat = acct.get("telegram_chat")
            if telegram_chat and not notification_prefs.is_enabled(cur, acct["clerk_id"], "telegram", "digest"):
                telegram_chat = None
            try:
                hunt = hunt_plan.build(roles, hunt_plan.load_apps(cur, acct["clerk_id"]), plan, now)
            except Exception:
                conn.rollback()
                hunt = None
            subject, text, body = render(roles, plan, to_email=acct.get("email") or "",
                                         clerk_id=acct["clerk_id"], hunt=hunt)
            headers = email_unsubscribe.mail_headers(PUBLIC_BASE_URL, acct.get("email") or "", "digest")
            email_ids = []
            base_sender = send_email or _email_sender(headers, body)

            def counted_sender(*a, _base=base_sender, _ids=email_ids, **k):
                rid = _base(*a, **k)
                _ids.append(rid)
                return rid
            result = user_notify.deliver(email, telegram_chat, subject, text,
                                         send_email=counted_sender,
                                         send_telegram=send_telegram,
                                         telegram_text=render_telegram(roles, plan, acct["clerk_id"]))
            if result["email"] == "sent" or result["telegram"] == "sent":
                report["sent"] += 1
                if result["email"] == "sent":
                    inbox[address] = now
                for channel in ("email", "telegram"):
                    if result[channel] == "sent":
                        cur.execute("INSERT INTO digest_sends (clerk_id, sent_at, channel, roles) "
                                    "VALUES (%s, %s, %s, %s);", (acct["clerk_id"], now, channel, len(roles)))
                        rid = email_ids[-1] if channel == "email" and email_ids else ""
                        notify_events.sent(cur, acct["clerk_id"], "digest", channel, len(roles),
                                           email_id=rid if isinstance(rid, str) else "", now=now)
                if notification_prefs.is_enabled(cur, acct["clerk_id"], "in_app", "digest"):
                    import company_alerts
                    company_alerts.add_notice(
                        cur, acct["clerk_id"], "digest", subject,
                        f"{len(roles)} role" + ("s" if len(roles) != 1 else "") + " ranked for you this period.", "digest")
            else:
                report["failed"] += 1
            # One account, one transaction. Held open for the whole run, the rows for emails already
            # sent stayed locked, and every Resend webhook about one of them waited in a request
            # slot until none was left: the site answered 503 for 2.5 minutes each morning (25 and
            # 26 Dec 2026). A run that dies also keeps its records, so nobody is sent two.
            conn.commit()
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
