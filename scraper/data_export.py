"""Bundle a user's personal data into a ZIP and email it to them.

Replaces the old "Delete my data" button: nothing is removed here, the account and its
data are untouched. Reuses account_deletion's table lists as the single source of truth
for "what counts as personal data" - export and the account-deletion path must never
drift apart on that list.

Styled like digest.py's email (same platform palette/fonts). Follows the same "unset
RESEND_API_KEY means nothing is sent, never fails" convention as email_alerts/digest.
"""
import base64
import io
import json
import logging
import zipfile

import account_deletion
import email_alerts
from digest import PUBLIC_BASE_URL, STYLE, header_html, EMAIL_DARK_MODE_CSS

log = logging.getLogger("job_scraper.data_export")


def _rows(cur, table: str, column: str, value) -> list[dict]:
    cur.execute(f"SELECT * FROM {table} WHERE {column} = %s;", (value,))
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _rows_any(cur, table: str, column: str, values: list) -> list[dict]:
    cur.execute(f"SELECT * FROM {table} WHERE {column} = ANY(%s);", (list(values),))
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def collect(cur, user_id: int, clerk_id: str) -> dict:
    """Everything account_deletion.delete_data would have removed, as data instead of a delete."""
    # Some tables are created lazily by their own module (intel_user_settings on first use), so
    # a fresh database lacks them; account_deletion.delete_data skips them the same way. Without
    # this the export raised UndefinedTable and dropped the connection (CI red since #278).
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema();")
    have = {r[0] for r in cur.fetchall()}
    data = {table: _rows(cur, table, "user_id", user_id)
            for table in account_deletion.BY_USER_ID if table in have}
    # The export is emailed: show the payee the way the app does, never the full account number.
    if data.get("referral_payout_details"):
        import referral_payouts
        data["referral_payout_details"] = [
            referral_payouts.mask(referral_payouts.unseal_record(r)) for r in data["referral_payout_details"]]
    # Every identity of this person (account_deletion.linked_identities), as deletion removes them.
    user_ids, clerk_ids = account_deletion.linked_identities(cur, user_id, clerk_id)
    data.update({table: _rows_any(cur, table, "clerk_id", clerk_ids)
                 for table in account_deletion.BY_CLERK_ID if table in have})
    if {"support_tickets", "support_ticket_replies"} <= have:
        cur.execute("SELECT id FROM support_tickets WHERE clerk_id = %s;", (clerk_id,))
        ticket_ids = [r[0] for r in cur.fetchall()]
        data["support_tickets"] = _rows(cur, "support_tickets", "clerk_id", clerk_id)
        data["support_ticket_replies"] = [
            r for tid in ticket_ids for r in _rows(cur, "support_ticket_replies", "ticket_id", tid)]
    for table in (t for t in account_deletion.REPORTS if t in have):
        data[table] = _rows(cur, table, "reporter_clerk_id", clerk_id)
    cur.execute("SELECT email, name, resume_text, plan_tier, created_at, consent_version, consent_at FROM users WHERE id = %s;",
                (user_id,))
    cols = [d.name for d in cur.description]
    row = cur.fetchone()
    data["account"] = dict(zip(cols, row)) if row else {}
    others = [i for i in user_ids if i != user_id]
    if others:   # the rows merged into this one keep their own details, résumé included
        cur.execute("SELECT clerk_id, email, name, resume_text, created_at FROM users "
                    "WHERE id = ANY(%s) ORDER BY id;", (others,))
        cols = [d.name for d in cur.description]
        data["linked_accounts"] = [dict(zip(cols, r)) for r in cur.fetchall()]
    if "edu_employers" in have:
        import edu_employers
        data["edu_employers"] = edu_employers.export(cur, clerk_id, data["account"].get("email") or "")
    if "intel_lists" in have:
        import market_brief
        data["intel_lists"] = market_brief.export(cur, clerk_id)
    if "edu_programme_versions" in have:
        import edu_shared
        data["edu_programme_versions"] = edu_shared.export(cur, clerk_id)
    return data


def build_zip(data: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, rows in data.items():
            zf.writestr(f"{name}.json", json.dumps(rows, default=str, indent=2))
    return buf.getvalue()


def render() -> tuple[str, str, str]:
    """(subject, plain text, html) for the export-ready email."""
    st = STYLE
    subject = "Your data export is ready"
    text = ("Attached is a ZIP of the personal data on your Employed by Guaq AI account: "
            "preferences, applications, payout details, tracked companies, notices and more.\n\n"
            "Nothing was deleted - your account is unchanged. If you'd rather remove your data "
            f"or close your account, use the buttons on your profile: {PUBLIC_BASE_URL}/profile")
    html_body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">{EMAIL_DARK_MODE_CSS}<title>{subject}</title></head>
<body class="email-bg" style="margin:0;padding:0;background:{st["cream"]}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="email-bg" style="background:{st["cream"]};padding:24px 12px">
<tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="email-card" style="max-width:600px;background:{st["cream"]};border:{st["border"]};box-shadow:{st["shadow"]}">
  {header_html(st)}
  <tr><td style="padding:24px 28px 10px">
    <h1 class="email-title" style="margin:0 0 10px;font-family:{st["font_display"]};font-size:24px;color:{st["ink"]};font-weight:800">Your data export is ready</h1>
    <p class="email-text-muted" style="margin:0;font-family:{st["font_body"]};font-size:15px;color:{st["muted"]};line-height:1.6">
      Attached is a ZIP of the personal data on your account: preferences, applications, payout
      details, tracked companies, notices and more.</p>
  </td></tr>
  <tr><td style="padding:4px 28px 24px">
    <p class="email-text-muted" style="margin:0;font-family:{st["font_body"]};font-size:14px;color:{st["muted"]};line-height:1.6">
      Nothing was deleted - your account is unchanged. If you'd rather remove your data or close
      your account, use the buttons on your profile.</p>
  </td></tr>
  <tr><td style="padding:0 28px 28px">
    <a href="{PUBLIC_BASE_URL}/profile" class="email-btn-primary" style="display:block;max-width:220px;box-sizing:border-box;font-family:{st["font_body"]};font-size:15px;font-weight:700;color:{st["ink"]};background:{st["lime"]};text-decoration:none;padding:11px 18px;border:{st["border"]};box-shadow:{st["shadow"]}">Open your profile</a>
  </td></tr>
  <tr><td class="email-footer-band" style="padding:14px 28px;border-top:{st["border"]};background:{st["ink"]};font-family:{st["font_body"]};font-size:12px;line-height:1.6;color:{st["cream"]}">
    You get this because you asked us to export your data.
  </td></tr>
</table>
</td></tr></table></body></html>"""
    return subject, text, html_body


def send(to_email: str, zip_bytes: bytes, sender=None) -> str:
    """Emails the export. Returns the Resend id, or "" when RESEND_API_KEY isn't set
    (same no-op-not-a-failure convention as the rest of the mailers)."""
    sender = sender or email_alerts.send_campaign
    if sender is email_alerts.send_campaign and not email_alerts.RESEND_API_KEY:
        log.warning("RESEND_API_KEY not set; data export email not sent")
        return ""
    subject, text, html_body = render()
    attachment = {"filename": "my-data.zip", "content": base64.b64encode(zip_bytes).decode("ascii")}
    return sender(to_email, subject, text, html_body, attachments=[attachment])
