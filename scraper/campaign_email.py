"""Campaign emails: one JSON config per campaign (email_campaigns/<id>.json) rendered with the
platform's own colours and fonts, and sent through Resend. The config is the reusable part; the
template below only lays it out. Table-based markup, inline styles, so mail clients render it."""
import html
import json
import os

import email_unsubscribe
import notification_prefs

HERE = os.path.dirname(os.path.abspath(__file__))
CAMPAIGN_DIR = os.path.join(HERE, "email_campaigns")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me")


def load(campaign_id: str) -> dict:
    if not all(c.isalnum() or c in "-_" for c in campaign_id):
        raise ValueError("bad campaign id")
    with open(os.path.join(CAMPAIGN_DIR, campaign_id + ".json"), encoding="utf-8") as f:
        return json.load(f)


def _e(v) -> str:
    return html.escape(str(v or ""), quote=True)


def render(c: dict, to_email: str = "") -> tuple[str, str, str]:
    """(subject, plain text, html) for one campaign config. `to_email` is embedded in the
    unsubscribe link below, since that link must prove it came from this recipient's own
    message, not another one's."""
    st = c["style"]
    unsub_url = email_unsubscribe.unsubscribe_url(PUBLIC_BASE_URL, to_email, "campaign") if to_email else "#"
    points_html = "".join(
        f'<tr><td style="padding:10px 0;border-bottom:1px dashed {st["ink"]}33;font-family:{st["font_body"]};'
        f'font-size:15px;line-height:1.5;color:{st["ink"]}">'
        f'<span style="display:inline-block;width:10px;height:10px;background:{st["lime"]};'
        f'border:2px solid {st["ink"]};margin-right:10px"></span>{_e(p)}</td></tr>'
        for p in c["points"])
    html_body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light"><title>{_e(c["subject"])}</title></head>
<body style="margin:0;padding:0;background:{st["cream"]}">
<div style="display:none;max-height:0;overflow:hidden;opacity:0">{_e(c["preheader"])}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{st["cream"]};padding:24px 12px">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:{st["cream"]};border:{st["border"]};box-shadow:{st["shadow"]}">
  <tr><td style="background:{st["violet"]};padding:22px 28px;border-bottom:{st["border"]}">
    <span style="font-family:{st["font_display"]};font-size:26px;font-weight:800;color:{st["cream"]};letter-spacing:-0.5px">
      <span style="background:{st["lime"]};color:{st["ink"]};padding:0 6px;border:2px solid {st["ink"]}">E</span>mployed</span>
    <span style="font-family:{st["font_body"]};font-size:12px;color:{st["cream"]};margin-left:8px">by Guaq AI</span>
  </td></tr>
  <tr><td style="padding:30px 28px 8px">
    <div style="display:inline-block;font-family:{st["font_body"]};font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;background:{st["turq"]};color:{st["ink"]};padding:5px 10px;border:2px solid {st["ink"]}">{_e(c["eyebrow"])}</div>
    <h1 style="margin:16px 0 12px;font-family:{st["font_display"]};font-size:34px;line-height:1.1;color:{st["ink"]};font-weight:800">{_e(c["headline"])}</h1>
    <p style="margin:0 0 18px;font-family:{st["font_body"]};font-size:16px;line-height:1.6;color:{st["muted"]}">{_e(c["intro"])}</p>
  </td></tr>
  <tr><td style="padding:0 28px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0">{points_html}</table></td></tr>
  <tr><td style="padding:26px 28px 8px" align="left">
    <!-- Each button is a block so a narrow viewport stacks them instead of crowding one under the other. -->
    <a href="{_e(c["cta_url"])}" style="display:block;max-width:260px;box-sizing:border-box;margin:0 0 14px;font-family:{st["font_body"]};font-size:16px;font-weight:700;color:{st["ink"]};background:{st["lime"]};text-decoration:none;padding:13px 22px;border:{st["border"]};box-shadow:{st["shadow"]}">{_e(c["cta_label"])}</a>
    <a href="{_e(c["secondary_url"])}" style="display:block;font-family:{st["font_body"]};font-size:15px;font-weight:700;color:{st["ink"]};text-decoration:underline">{_e(c["secondary_label"])}</a>
  </td></tr>
  <tr><td style="padding:22px 28px 30px;font-family:{st["font_body"]};font-size:15px;line-height:1.6;color:{st["ink"]}">{_e(c["signoff"])}</td></tr>
  <tr><td style="padding:16px 28px;border-top:{st["border"]};background:{st["ink"]};font-family:{st["font_body"]};font-size:12px;line-height:1.6;color:{st["cream"]}">
    {_e(c["footer"])}<br>{_e(c["address"])}<br>
    <a href="{unsub_url}" style="color:{st["cream"]};text-decoration:underline">Unsubscribe from emails like this</a>
  </td></tr>
</table>
</td></tr></table></body></html>"""
    text = "\n".join([
        c["eyebrow"], "", c["headline"], "", c["intro"], "",
        *[f"- {p}" for p in c["points"]], "",
        f'{c["cta_label"]}: {c["cta_url"]}',
        f'{c["secondary_label"]}: {c["secondary_url"]}', "",
        c["signoff"], "", c["footer"], c["address"],
        f"Unsubscribe: {unsub_url}",
    ])
    return c["subject"], text, html_body


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS campaign_sends (
    campaign_id TEXT NOT NULL,
    clerk_id    TEXT NOT NULL,
    sent_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (campaign_id, clerk_id)
);
"""


def _email_sender(c: dict, headers: dict, styled_html: str, sender):
    """Wraps the real transport (or an injected test double) behind the 4-arg shape
    user_notify.deliver calls send_email with, while keeping the transport's own 7-arg
    call shape unchanged, so a caller's `sender` override works exactly as it did before
    run_campaign grew a Telegram and in-app leg."""
    def inner(to, subject, text, _ignored_html):
        transport = sender
        if transport is None:
            import email_alerts
            transport = email_alerts.send_campaign
        return transport(to, subject, text, styled_html, c.get("from"), c.get("reply_to"), headers)
    return inner


def run_campaign(conn, campaign_id: str, recipients: list[dict], sender=None, send_telegram=None) -> dict:
    """Send one campaign to a list of {clerk_id, email, telegram_chat}. Each (campaign, clerk_id)
    pair sends at most once, ever, so rerunning this after a crash never repeats a send. Each
    channel honours the recipient's own notification preference (notification_prefs), and a
    successful send writes an in-app notice unless that is turned off too."""
    import user_notify
    c = load(campaign_id)
    report = {"total": len(recipients), "sent": 0, "skipped": 0, "failed": 0}
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        for r in recipients:
            cur.execute("SELECT 1 FROM campaign_sends WHERE campaign_id = %s AND clerk_id = %s;",
                        (campaign_id, r["clerk_id"]))
            if cur.fetchone():
                report["skipped"] += 1
                continue
            email = r.get("email")
            if email and not notification_prefs.is_enabled(cur, r["clerk_id"], "email", "campaign", email=email):
                email = None
            telegram_chat = r.get("telegram_chat")
            if telegram_chat and not notification_prefs.is_enabled(cur, r["clerk_id"], "telegram", "campaign"):
                telegram_chat = None
            if not email and not telegram_chat:
                report["skipped"] += 1
                continue
            subject, text, body = render(c, to_email=r.get("email") or "")
            headers = email_unsubscribe.mail_headers(PUBLIC_BASE_URL, r.get("email") or "", "campaign")
            result = user_notify.deliver(email, telegram_chat, subject, text,
                                         send_email=_email_sender(c, headers, body, sender),
                                         send_telegram=send_telegram)
            if result["email"] != "sent" and result["telegram"] != "sent":
                report["failed"] += 1
                continue
            cur.execute("INSERT INTO campaign_sends (campaign_id, clerk_id) VALUES (%s, %s);",
                        (campaign_id, r["clerk_id"]))
            if notification_prefs.is_enabled(cur, r["clerk_id"], "in_app", "campaign"):
                import company_alerts
                company_alerts.add_notice(cur, r["clerk_id"], "campaign", subject, c.get("intro", ""), "")
            conn.commit()
            report["sent"] += 1
    return report


def send(c: dict, to: str, sender=None) -> str:
    """Send one rendered campaign to one address through Resend. Returns the Resend id."""
    if sender is None:
        import email_alerts
        sender = email_alerts.send_campaign
    subject, text, body = render(c, to_email=to)
    headers = email_unsubscribe.mail_headers(PUBLIC_BASE_URL, to, "campaign")
    return sender(to, subject, text, body, c.get("from"), c.get("reply_to"), headers)
