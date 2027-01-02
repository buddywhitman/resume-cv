"""Delete a user's account, tombstoning their row.

delete_data (preferences, résumé text, applications, tracked companies, notices, alert
settings, payout details, votes, sessions) is no longer exposed as its own button - the
profile's "Export my data" button emails that same data instead (see data_export.py).
It still runs here as the first step of delete_account/tombstone, so the tombstoned row
has nothing personal left attached to it.

delete_account cancels any live subscription, deletes the Clerk user, and turns the local
row into a tombstone. Payment, referral and Dodo records keep their foreign keys so the
books still balance, but nothing in them names the person any more.

Device fingerprints and the IP log are deleted with the account too; what stays for abuse
control is the hashed denylist (risk_denylist, no raw identifiers) and risk_events (empty
today, keyed by hashes). Payment (dodo_*) and referral_rewards rows stay for the books.
"""
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("job_scraper.account_deletion")

# Rows owned by the user, keyed by the integer user id.
BY_USER_ID = ["user_preferences", "user_job_applications", "referral_payout_details",
              "active_sessions", "user_preference_audit"]
# Rows keyed by the Clerk id.
BY_CLERK_ID = ["tracked_companies", "company_alert_notifications", "user_notices",
               "email_alert_state", "feedback_votes", "apply_events", "intel_user_settings",
               "role_alert_state", "company_alert_sync_state", "digest_sends", "campaign_sends",
               "feed_daily", "api_trial_usage", "api_keys", "device_profiles", "risk_ip_log",
               "organization_members", "gmail_updates", "gmail_links", "work_evidence",
               "resume_corpus", "evidence_requests", "memos"]
# Rows that must stay as records: the user's text and contact details are blanked, the row
# (ticket number, report) remains. Support tickets and replies are handled in delete_data.
REPORTS = ["reported_roles", "reported_feedback"]   # reporter_clerk_id / reporter_email


def linked_identities(cur, user_id: int, clerk_id: str) -> tuple[list, list]:
    """(user ids, Clerk ids) that are this one person: the canonical row, every row merged into
    it (dashboard.merge_accounts_by_email folds identities with the same verified email into one),
    and the identity that asked.

    Deletion and export went by the asking identity's Clerk id alone. Someone who signed up by
    email and later with Google has two: the résumé copy (resume_corpus, keyed by the identity
    that uploaded) and the other row's users.resume_text outlived "delete my account", and the
    export left them out."""
    ids = {user_id}
    clerks = {clerk_id} if clerk_id else set()
    cur.execute("SELECT clerk_id FROM users WHERE id = %s;", (user_id,))
    row = cur.fetchone()
    if row and row[0]:
        clerks.add(row[0])
    # A database that never ran the merge migration (older installs, narrow test schemas) has no merges to follow.
    cur.execute("SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('users') AND attname = 'merged_into' AND NOT attisdropped;")
    if not cur.fetchone():
        return sorted(ids), sorted(clerks)
    frontier = [user_id]
    for _ in range(4):           # merges point at a canonical row; bounded like canonical_user
        cur.execute("SELECT id, clerk_id FROM users WHERE merged_into = ANY(%s);", (frontier,))
        found = [(r[0], r[1]) for r in cur.fetchall() if r[0] not in ids]
        if not found:
            break
        ids |= {i for i, _ in found}
        clerks |= {c for _, c in found if c}
        frontier = [i for i, _ in found]
    return sorted(ids), sorted(clerks)


def delete_data(cur, user_id: int, clerk_id: str) -> dict:
    """Remove the user's personal data. Runs inside the caller's transaction."""
    counts = {}
    user_ids, clerk_ids = linked_identities(cur, user_id, clerk_id)
    cur.execute("SELECT to_regclass('gmail_links') IS NOT NULL;")
    there = cur.fetchone()
    if there and there[0]:
        import gmail_tracker
        gmail_tracker.disconnect(cur, clerk_id)   # revokes at Google before the rows go
    # Some tables are created lazily by their own module; skip any that do not exist yet
    # rather than abort the whole transaction.
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = current_schema();")
    have = {r[0] for r in cur.fetchall()}
    for table in BY_USER_ID:
        if table not in have:
            continue
        cur.execute(f"DELETE FROM {table} WHERE user_id = %s;", (user_id,))
        counts[table] = cur.rowcount
    # api_usage is keyed by key hash, so it goes before the keys it belongs to.
    if {"api_usage", "api_keys"} <= have:
        cur.execute("DELETE FROM api_usage WHERE key_hash IN (SELECT key_hash FROM api_keys WHERE clerk_id = %s);",
                    (clerk_id,))
        counts["api_usage"] = cur.rowcount
    cur.execute("SELECT email FROM users WHERE id = %s;", (user_id,))
    row = cur.fetchone()
    email = (row[0] if row else None) or ""
    for table in BY_CLERK_ID:
        if table not in have:
            continue
        cur.execute(f"DELETE FROM {table} WHERE clerk_id = ANY(%s);", (clerk_ids,))
        counts[table] = cur.rowcount
    if email and "organization_members" in have:  # an invited seat that was never accepted has no clerk_id yet, only the email
        cur.execute("DELETE FROM organization_members WHERE lower(email) = lower(%s);", (email,))
        counts["organization_members"] = counts.get("organization_members", 0) + cur.rowcount
    if "edu_employers" in have:      # their own placement list goes; a shared one only loses their name
        import edu_employers
        counts["edu_employers"] = edu_employers.forget(cur, clerk_id, email)
    if "intel_lists" in have:         # a shared watchlist stays with the organisation, without their name
        import market_brief
        counts["intel_lists"] = market_brief.forget(cur, clerk_id)
    if "edu_programme_versions" in have:      # an organisation's programmes stay; the person's name comes off
        import edu_shared
        counts["edu_programme_versions"] = edu_shared.forget(cur, clerk_id)
    cur.execute("UPDATE users SET resume_text = NULL WHERE id = ANY(%s);", (user_ids,))
    if {"support_tickets", "support_ticket_replies"} <= have:
        cur.execute("UPDATE support_ticket_replies SET message = '[deleted]' "
                    "WHERE ticket_id IN (SELECT id FROM support_tickets WHERE clerk_id = %s);", (clerk_id,))
        cur.execute("UPDATE support_tickets SET message = '[deleted]', subject = '[deleted]', "
                    "email = '[deleted]', phone = NULL WHERE clerk_id = %s;", (clerk_id,))
    for table in (t for t in REPORTS if t in have):
        cur.execute(f"UPDATE {table} SET reporter_clerk_id = '', reporter_email = '' "
                    "WHERE reporter_clerk_id = %s;", (clerk_id,))
    return counts


def tombstone(cur, user_id: int, clerk_id: str) -> None:
    """Replace the identity on the user row. Foreign keys from payments and referrals still resolve."""
    delete_data(cur, user_id, clerk_id)
    cur.execute("""
        UPDATE users SET clerk_id = %s, email = NULL, verified_email = NULL, name = 'Deleted account',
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


def erase_posthog_person(clerk_id: str) -> bool:
    """Delete the PostHog person (and their events) for this Clerk id. Best effort.

    Needs POSTHOG_PERSONAL_API_KEY and POSTHOG_PROJECT_ID (a personal key with person:write,
    not the project ingest key). False when unconfigured or when PostHog refuses; the caller
    logs it. Axiom, Resend and Dodo have no per-person delete we can call: Axiom ages out by
    dataset retention, Resend logs by Resend's retention, Dodo records are kept for the books.
    """
    key = os.getenv("POSTHOG_PERSONAL_API_KEY", "")
    project = os.getenv("POSTHOG_PROJECT_ID", "")
    if not key or not project or not clerk_id:
        return False
    host = os.getenv("POSTHOG_APP_HOST", "https://us.posthog.com").rstrip("/")
    headers = {"Authorization": f"Bearer {key}"}
    try:
        q = urllib.parse.urlencode({"distinct_id": clerk_id})
        req = urllib.request.Request(f"{host}/api/projects/{project}/persons/?{q}", headers=headers)
        with urllib.request.urlopen(req, timeout=10) as r:
            results = json.loads(r.read().decode("utf-8")).get("results", [])
        for person in results:
            d = urllib.request.Request(
                f"{host}/api/projects/{project}/persons/{person['id']}/?delete_events=true",
                method="DELETE", headers=headers)
            urllib.request.urlopen(d, timeout=10).close()
        return True
    except Exception as e:
        log.warning("PostHog person delete failed for %s: %s", clerk_id, e)
        return False
