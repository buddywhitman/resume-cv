"""Delete a user's account, tombstoning their row.

delete_data (preferences, résumé text, applications, tracked companies, notices, alert
settings, payout details, votes, sessions) is no longer exposed as its own button - the
profile's "Export my data" button emails that same data instead (see data_export.py).
It still runs here as the first step of delete_account/tombstone, so the tombstoned row
has nothing personal left attached to it.

delete_account cancels any live subscription, deletes the Clerk user, and turns the local
row into a tombstone. Payment, referral and Dodo records keep their foreign keys so the
books still balance, but nothing in them names the person any more.

Security and abuse records (device fingerprints, IP log, risk events) are kept under the
security exception in the privacy policy. Those tables are not touched here.
"""
import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger("job_scraper.account_deletion")

# Rows owned by the user, keyed by the integer user id.
BY_USER_ID = ["user_preferences", "user_job_applications", "referral_payout_details",
              "active_sessions"]
# Rows keyed by the Clerk id.
BY_CLERK_ID = ["tracked_companies", "company_alert_notifications", "user_notices",
               "email_alert_state", "feedback_votes"]


def delete_data(cur, user_id: int, clerk_id: str) -> dict:
    """Remove the user's personal data. Runs inside the caller's transaction."""
    counts = {}
    for table in BY_USER_ID:
        cur.execute(f"DELETE FROM {table} WHERE user_id = %s;", (user_id,))
        counts[table] = cur.rowcount
    for table in BY_CLERK_ID:
        cur.execute(f"DELETE FROM {table} WHERE clerk_id = %s;", (clerk_id,))
        counts[table] = cur.rowcount
    cur.execute("UPDATE users SET resume_text = NULL WHERE id = %s;", (user_id,))
    cur.execute("UPDATE support_tickets SET message = '[deleted]', subject = '[deleted]' WHERE clerk_id = %s;",
                (clerk_id,))
    return counts


def tombstone(cur, user_id: int, clerk_id: str) -> None:
    """Replace the identity on the user row. Foreign keys from payments and referrals still resolve."""
    delete_data(cur, user_id, clerk_id)
    cur.execute("""
        UPDATE users SET clerk_id = %s, email = NULL, name = 'Deleted account',
            is_pro = FALSE, plan_tier = 'free', is_suspended = FALSE,
            suspension_reason = NULL, appeal_text = NULL, referral_code = NULL
        WHERE id = %s;
    """, (f"deleted-{user_id}", user_id))


def delete_clerk_user(clerk_id: str, secret_key: str | None = None) -> bool:
    """Delete the Clerk user. False when it could not be done; the caller logs and says so."""
    key = secret_key if secret_key is not None else os.getenv("CLERK_SECRET_KEY", "")
    if not key or not clerk_id.startswith("user_"):
        return False
    req = urllib.request.Request(f"https://api.clerk.com/v1/users/{clerk_id}", method="DELETE",
                                 headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8") or "{}").get("deleted", True)
    except urllib.error.HTTPError as e:
        if e.code == 404:  # already gone in Clerk: the goal is met
            return True
        log.warning("Clerk user delete failed (%s) for %s", e.code, clerk_id)
        return False
    except Exception as e:
        log.warning("Clerk user delete failed for %s: %s", clerk_id, e)
        return False
