import os
import re
import json
import time
import datetime
import hashlib
import urllib.request
import logging
import psycopg2
from typing import Dict, Any, Tuple, Optional, List

try:
    import jwt as _pyjwt
    from jwt import PyJWKClient as _PyJWKClient
except ImportError:  # pragma: no cover - only missing if requirements.txt wasn't installed
    _pyjwt = None
    _PyJWKClient = None

log = logging.getLogger("job_scraper.security")

FIRST_WORLD_COUNTRIES = {"US", "CA", "GB", "DE", "FR", "AU", "JP", "CH", "NL", "SE", "NO", "DK", "SG", "IE", "NZ", "AT", "BE", "FI"}

# LAUNCH WEEK PROMO PRICING CONSTANTS (1-Week Limited Time Offer)
# Anchored to a fixed calendar date (LAUNCH_WEEK_START, default below), not "7 days from
# whenever this process happened to start" — that used to make the promo silently reset
# to a fresh 7 days on every deploy restart, i.e. it never actually ended.
_LAUNCH_WEEK_START_STR = os.getenv("LAUNCH_WEEK_START", "2026-08-21")
try:
    _launch_week_start = datetime.datetime.strptime(_LAUNCH_WEEK_START_STR, "%Y-%m-%d").replace(tzinfo=datetime.timezone.utc)
except ValueError:
    log.warning(f"Invalid LAUNCH_WEEK_START={_LAUNCH_WEEK_START_STR!r}, falling back to now")
    _launch_week_start = datetime.datetime.now(datetime.timezone.utc)
LAUNCH_PROMO_END_TIME = _launch_week_start.timestamp() + (7 * 86400)


# ---------------------------------------------------------------------------
# CLERK SESSION TOKEN VERIFICATION
# ---------------------------------------------------------------------------
# Clerk session tokens are RS256-signed JWTs; the verification key is Clerk's *public*
# JWKS (no secret key needed — this is standard JWT asymmetric verification, the same
# thing every "verify this token server-side" integration does). The frontend API
# domain below must match the publishable key the dashboard serves (pk_live_<base64>,
# which decodes to "<this domain>$").
CLERK_FRONTEND_API = os.getenv("CLERK_FRONTEND_API", "clerk.guaqai.me")
_CLERK_JWKS_URL = f"https://{CLERK_FRONTEND_API}/.well-known/jwks.json"
_jwks_client = None


def _get_jwks_client():
    global _jwks_client
    if _jwks_client is None and _PyJWKClient is not None:
        _jwks_client = _PyJWKClient(_CLERK_JWKS_URL, cache_keys=True, lifespan=3600)
    return _jwks_client


def verify_clerk_session_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Verifies a Clerk session JWT and returns its claims, or None if the token is
    missing, malformed, expired, or fails signature verification. claims['sub'] is the
    real, unforgeable Clerk user id — callers must use that, never a client-supplied
    clerk_id, for anything that reads or writes a specific user's data."""
    if not token or _pyjwt is None:
        return None
    try:
        client = _get_jwks_client()
        if client is None:
            return None
        signing_key = client.get_signing_key_from_jwt(token)
        return _pyjwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            issuer=f"https://{CLERK_FRONTEND_API}",
            options={"require": ["exp", "iat", "sub"]},
        )
    except Exception as e:
        log.info(f"Clerk session token rejected: {e}")
        return None

CLERK_WEBHOOK_SIGNING_SECRET = os.getenv("CLERK_WEBHOOK_SIGNING_SECRET", "")
RESEND_WEBHOOK_SIGNING_SECRET = os.getenv("RESEND_WEBHOOK_SECRET", "")


def verify_standard_webhook(raw_body: bytes, headers: Dict[str, str], secret: str,
                            prefix: str = "svix") -> Optional[Dict[str, Any]]:
    """Standard Webhooks signature check. Returns the parsed event, or None if invalid.

    Clerk (via Svix) and Dodo Payments both implement the same specification and differ
    only in header prefix — `svix-id`/`svix-timestamp`/`svix-signature` versus
    `webhook-id`/`webhook-timestamp`/`webhook-signature`. One implementation rather than
    two: a second hand-copied HMAC routine is a security control that can drift.

    Signature is HMAC-SHA256 over "{id}.{timestamp}.{raw_body}" keyed with the base64
    portion of the whsec_ secret, compared against any of the space-separated "v1,<sig>"
    values. No svix package needed — this is stdlib hmac/base64.

    `raw_body` must be the exact bytes the sender signed. A round-tripped
    json.dumps(json.loads(...)) will not verify.
    """
    import hmac
    import base64
    if not secret:
        log.warning(f"{prefix} webhook secret not set — rejecting webhook")
        return None
    msg_id = headers.get(f"{prefix}-id")
    msg_ts = headers.get(f"{prefix}-timestamp")
    msg_sig = headers.get(f"{prefix}-signature")
    if not (msg_id and msg_ts and msg_sig):
        return None
    try:
        if abs(time.time() - int(msg_ts)) > 300:      # 5-minute replay tolerance
            log.info(f"{prefix} webhook rejected: timestamp outside tolerance")
            return None
        # Secrets are conventionally "whsec_<base64>"; tolerate a bare base64 secret too.
        key_part = secret.split("_", 1)[1] if "_" in secret else secret
        secret_bytes = base64.b64decode(key_part)
        signed = f"{msg_id}.{msg_ts}.{raw_body.decode('utf-8')}".encode("utf-8")
        expected = base64.b64encode(
            hmac.new(secret_bytes, signed, hashlib.sha256).digest()).decode()
        for part in msg_sig.split():
            _, _, sig = part.partition(",")
            if sig and hmac.compare_digest(sig, expected):
                return json.loads(raw_body)
        log.info(f"{prefix} webhook rejected: signature mismatch")
        return None
    except Exception as e:
        log.info(f"{prefix} webhook rejected: {e}")
        return None


def verify_dodo_webhook(raw_body: bytes, headers: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Dodo Payments subscription webhook. Same spec as Clerk's, `webhook-` prefixed."""
    import dodo_payments
    return verify_standard_webhook(raw_body, headers, dodo_payments.WEBHOOK_KEY,
                                   prefix="webhook")


def verify_clerk_webhook(raw_body: bytes, headers: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Verifies a Clerk (Svix) webhook signature and returns the parsed event dict, or
    None if unset/missing/malformed/expired/forged. Svix spec: HMAC-SHA256 over
    "{svix-id}.{svix-timestamp}.{raw_body}" with the base64 portion of the whsec_
    secret, checked against any of the space-separated "v1,<sig>" values in
    svix-signature. No svix package needed — this is ~15 lines of stdlib hmac/base64.
    Real webhook bodies must be verified against the exact raw bytes Clerk signed, not
    a round-tripped json.dumps(json.loads(...)) reserialization, so callers must pass
    the untouched request body.

    Implementation now lives in verify_standard_webhook(), shared with the Dodo Payments
    webhook, which is the same specification under a different header prefix."""
    return verify_standard_webhook(raw_body, headers, CLERK_WEBHOOK_SIGNING_SECRET,
                                   prefix="svix")


def verify_resend_webhook(raw_body: bytes, headers) -> Optional[Dict[str, Any]]:
    """Verifies a Resend webhook. Resend signs with Svix, the same scheme as Clerk, under its
    own whsec_ secret. Returns the parsed event, or None if unset, unsigned, forged or stale."""
    return verify_standard_webhook(raw_body, headers, RESEND_WEBHOOK_SIGNING_SECRET, prefix="svix")


PRICING_MATRIX = {
    "tier1_us_eu": {
        "pro": {"monthly": 19, "annual": 149, "currency": "USD"},
        "ultimate": {"monthly": 49, "annual": 399, "currency": "USD"}
    },
    "tier2_ppp_india": {
        "pro": {"monthly_regular": 699, "monthly_launch_promo": 199, "annual": 5499, "currency": "INR"},
        "ultimate": {"monthly_regular": 1799, "monthly_launch_promo": 699, "annual": 14999, "currency": "INR"}
    }
}

def verify_ppp_eligibility(ip_country: str, client_timezone: str, client_language: str, card_bin_country: Optional[str] = None) -> Dict[str, Any]:
    """
    Foolproof Purchasing Power Parity (PPP) Verification:
    Cross-checks IP Geolocation, Timezone, Locale, and Card Issuer BIN.
    Calculates Launch Week Promotional Pricing for Tier 2 PPP.
    """
    ip_country = (ip_country or "US").upper()
    is_promo_active = time.time() < LAUNCH_PROMO_END_TIME

    # Check for First World or BIN Fraud
    is_first_world = ip_country in FIRST_WORLD_COUNTRIES
    if card_bin_country and card_bin_country.upper() in FIRST_WORLD_COUNTRIES:
        is_first_world = True

    if "America/" in client_timezone or "Europe/London" in client_timezone or "Europe/Berlin" in client_timezone:
        if ip_country in ["IN", "BR", "ID", "PH", "VN", "PK", "BD"]:
            is_first_world = True  # Disallow PPP for VPN Timezone Mismatch

    if is_first_world:
        return {
            "eligible_for_ppp": False,
            "country": ip_country,
            "currency": "USD",
            "pro_monthly": 19,
            "ultimate_monthly": 49,
            "launch_promo_active": False
        }

    # Tier 2 PPP (India / SE Asia / LATAM)
    pro_price = 199 if is_promo_active else 699
    ultimate_price = 699 if is_promo_active else 1799

    return {
        "eligible_for_ppp": True,
        "country": ip_country,
        "currency": "INR",
        "pro_monthly": pro_price,
        "ultimate_monthly": ultimate_price,
        "launch_promo_active": is_promo_active,
        "seconds_remaining": max(0, int(LAUNCH_PROMO_END_TIME - time.time()))
    }


# Device fingerprinting and the max-2-device rule that used to live here moved to
# risk_engine.py. The old pair had never been called from anywhere — dashboard.py
# imported both and invoked neither — so the feature had never actually run; see
# docs/adr/023 for why the replacement is a graded score rather than a binary limit.

# ---------------------------------------------------------------------------
# ADMIN MANAGEMENT ENGINE (Suspend, Unsuspend, Warning, Tier & Password Reset)
# ---------------------------------------------------------------------------

def admin_manage_user(conn, action: str, target_user_id: int, extra_data: Dict[str, Any] = None) -> Dict[str, Any]:
    extra_data = extra_data or {}
    try:
        with conn.cursor() as cur:
            if action == "suspend":
                # A reason is required, not defaulted — it is shown to the user verbatim
                # (see /api/user/profile) and an admin who cannot state one shouldn't be
                # taking the action. `duration_days` unset or 0 means no end date: a ban,
                # not a suspension. Anything positive lifts itself at read time, the same
                # "compare against NOW(), no cron needed" shape as risk_engine's
                # deny-registry expiry.
                reason = (extra_data.get("reason") or "").strip()
                if not reason:
                    return {"error": "A reason is required — it is shown to the user."}
                days = extra_data.get("duration_days")
                try:
                    days = int(days) if days else 0
                except (TypeError, ValueError):
                    days = 0
                if days > 0:
                    cur.execute(
                        "UPDATE users SET is_suspended = TRUE, suspension_reason = %s, "
                        "suspended_at = NOW(), suspended_until = NOW() + (%s || ' days')::interval, "
                        "appeal_text = NULL, appeal_submitted_at = NULL WHERE id = %s;",
                        (reason, days, target_user_id))
                else:
                    cur.execute(
                        "UPDATE users SET is_suspended = TRUE, suspension_reason = %s, "
                        "suspended_at = NOW(), suspended_until = NULL, "
                        "appeal_text = NULL, appeal_submitted_at = NULL WHERE id = %s;",
                        (reason, target_user_id))
                cur.execute("DELETE FROM active_sessions WHERE user_id = %s;", (target_user_id,))
                cur.execute("SELECT clerk_id FROM users WHERE id = %s;", (target_user_id,))
                _u = cur.fetchone()
                if _u and _u[0]:
                    from company_alerts import add_notice
                    add_notice(cur, _u[0], "account",
                               "Account banned" if days <= 0 else "Account suspended",
                               reason + ("" if days <= 0 else f" Suspended for {days} days.")
                               + " To appeal, write to " + os.getenv("SUPPORT_EMAIL", "support@guaqai.me") + ".",
                               action="appeal")
            elif action == "unsuspend":
                cur.execute(
                    "UPDATE users SET is_suspended = FALSE, suspension_reason = NULL, "
                    "suspended_until = NULL, suspended_at = NULL, appeal_text = NULL, "
                    "appeal_submitted_at = NULL WHERE id = %s;", (target_user_id,))
                cur.execute("SELECT clerk_id FROM users WHERE id = %s;", (target_user_id,))
                _u = cur.fetchone()
                if _u and _u[0]:
                    from company_alerts import add_notice
                    add_notice(cur, _u[0], "account", "Account restored",
                               "Your account is active again.")
            elif action == "issue_warning":
                msg = extra_data.get("warning_message", "Warning: Unauthorized activity detected on your account.")
                cur.execute("UPDATE users SET warning_message = %s WHERE id = %s;", (msg, target_user_id))
            elif action == "update_tier":
                new_tier = extra_data.get("plan_tier", "pro")
                is_pro = new_tier in ["pro", "ultimate"]
                cur.execute("UPDATE users SET plan_tier = %s, is_pro = %s WHERE id = %s;", (new_tier, is_pro, target_user_id))
            elif action == "reset_password":
                new_pass = extra_data.get("new_password", "TempPass2026!")
                p_hash = hashlib.sha256(new_pass.encode("utf-8")).hexdigest()
                cur.execute("UPDATE users SET password_hash = %s WHERE id = %s;", (p_hash, target_user_id))
            elif action == "submit_appeal":
                # Called by the suspended user themselves (see /api/user/appeal in
                # dashboard.py, which is NOT behind require_admin_auth — it verifies the
                # caller's own clerk session instead) as well as by an admin acting on
                # their behalf. Kept in its own column rather than folded into
                # suspension_reason as a prefixed string, so the admin queue can list and
                # query appeals without parsing text back out of a field meant for the
                # ban reason.
                appeal_text = (extra_data.get("appeal_text") or "").strip()
                cur.execute(
                    "UPDATE users SET appeal_text = %s, appeal_submitted_at = NOW() "
                    "WHERE id = %s;", (appeal_text, target_user_id))
            elif action == "resolve_appeal":
                approved = extra_data.get("approved", True)
                if approved:
                    cur.execute(
                        "UPDATE users SET is_suspended = FALSE, suspension_reason = NULL, "
                        "suspended_until = NULL, suspended_at = NULL, appeal_text = NULL, "
                        "appeal_submitted_at = NULL WHERE id = %s;", (target_user_id,))
                else:
                    # The appeal is cleared either way — a rejected appeal must not keep
                    # showing as "pending review" to the user or in the admin queue.
                    cur.execute(
                        "UPDATE users SET appeal_text = NULL, appeal_submitted_at = NULL "
                        "WHERE id = %s;", (target_user_id,))
            elif action == "delete_account":
                cur.execute("DELETE FROM users WHERE id = %s;", (target_user_id,))
            elif action == "process_referral_payout":
                ref_id = extra_data.get("referral_id")
                cur.execute("UPDATE referrals SET converted_pro = TRUE WHERE id = %s;", (ref_id,))
            elif action == "issue_api_key":
                # Support/ops needs a way to mint a key on someone's behalf — a trial for
                # an enterprise prospect, a replacement when a user has locked themselves
                # out of email, or (as built) standing up an internal integration under a
                # real account rather than SSHing a raw INSERT into production. Before
                # this the only issuer was the user's own authenticated profile page, so
                # every one of those cases needed direct database access.
                #
                # Deliberately a thin pass-through to the same issuer the profile page
                # calls — api_keys.issue() — so there is exactly one code path that ever
                # mints a key, not a second one that could drift (wrong prefix, no hash,
                # etc). Requires a real clerk_id, not just the numeric row id: a key
                # belongs to an identity api_keys.verify() can look up later, and
                # target_user_id alone is meaningless to that table.
                import api_keys as _api_keys
                cur.execute("SELECT clerk_id FROM users WHERE id = %s;", (target_user_id,))
                row = cur.fetchone()
                if not row or not row[0]:
                    return {"error": "That user has no clerk_id on file — cannot issue "
                                     "a key for an identity api_keys.verify() would "
                                     "never resolve."}
                key = _api_keys.issue(conn, clerk_id=row[0],
                                      name=extra_data.get("name") or "issued-by-admin")
                return {"success": True, "action": action, "user_id": target_user_id,
                        "key": key["key"], "key_prefix": key["key_prefix"],
                        "key_id": key["id"]}

            conn.commit()
        return {"success": True, "action": action, "user_id": target_user_id}
    except Exception as e:
        log.error(f"Error in admin_manage_user: {e}")
        return {"error": str(e)}
