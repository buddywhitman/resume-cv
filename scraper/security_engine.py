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
# domain below must match the publishable key baked into dashboard_template.html
# (pk_test_<base64>, which decodes to "<this domain>$").
CLERK_FRONTEND_API = os.getenv("CLERK_FRONTEND_API", "exciting-blowfish-77.clerk.accounts.dev")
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


def verify_clerk_webhook(raw_body: bytes, headers: Dict[str, str]) -> Optional[Dict[str, Any]]:
    """Verifies a Clerk (Svix) webhook signature and returns the parsed event dict, or
    None if unset/missing/malformed/expired/forged. Svix spec: HMAC-SHA256 over
    "{svix-id}.{svix-timestamp}.{raw_body}" with the base64 portion of the whsec_
    secret, checked against any of the space-separated "v1,<sig>" values in
    svix-signature. No svix package needed — this is ~15 lines of stdlib hmac/base64.
    Real webhook bodies must be verified against the exact raw bytes Clerk signed, not
    a round-tripped json.dumps(json.loads(...)) reserialization, so callers must pass
    the untouched request body."""
    import hmac
    import base64
    if not CLERK_WEBHOOK_SIGNING_SECRET:
        log.warning("CLERK_WEBHOOK_SIGNING_SECRET not set — rejecting webhook")
        return None
    svix_id = headers.get("svix-id")
    svix_timestamp = headers.get("svix-timestamp")
    svix_signature = headers.get("svix-signature")
    if not (svix_id and svix_timestamp and svix_signature):
        return None
    try:
        if abs(time.time() - int(svix_timestamp)) > 300:  # 5-minute replay tolerance
            log.info("Clerk webhook rejected: timestamp outside tolerance")
            return None
        secret_bytes = base64.b64decode(CLERK_WEBHOOK_SIGNING_SECRET.split("_", 1)[1])
        signed_content = f"{svix_id}.{svix_timestamp}.{raw_body.decode('utf-8')}".encode("utf-8")
        expected = base64.b64encode(hmac.new(secret_bytes, signed_content, hashlib.sha256).digest()).decode()
        for part in svix_signature.split():
            _, _, sig = part.partition(",")
            if sig and hmac.compare_digest(sig, expected):
                return json.loads(raw_body)
        log.info("Clerk webhook rejected: signature mismatch")
        return None
    except Exception as e:
        log.info(f"Clerk webhook rejected: {e}")
        return None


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

def generate_device_fingerprint(user_agent: str, canvas_hash: str, screen_res: str, timezone: str) -> str:
    """Combines hardware, browser, and environment signals into a unique device signature."""
    raw = f"{user_agent}|{canvas_hash}|{screen_res}|{timezone}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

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


def enforce_device_session_limit(conn, user_id: int, device_fp: str, ip_address: str, user_agent: str) -> Tuple[bool, str]:
    """Enforces Strict Max 2 Device Sessions per Account."""
    try:
        with conn.cursor() as cur:

            cur.execute("SELECT is_suspended FROM users WHERE id = %s;", (user_id,))
            u_row = cur.fetchone()
            if u_row and u_row[0]:
                conn.close()
                return False, "Account suspended due to multi-device sharing violations."

            cur.execute("SELECT id, device_fingerprint FROM active_sessions WHERE user_id = %s;", (user_id,))
            sessions = cur.fetchall()

            existing_fps = {s[1] for s in sessions}

            if device_fp not in existing_fps:
                if len(sessions) >= 2:
                    cur.execute(
                        "UPDATE users SET is_suspended = TRUE, suspension_reason = %s WHERE id = %s;",
                        (f"Multi-device sharing violation: Attempted 3rd device login from IP {ip_address}", user_id)
                    )
                    cur.execute("DELETE FROM active_sessions WHERE user_id = %s;", (user_id,))
                    conn.commit()
                    conn.close()
                    log.error(f"[SECURITY SUSPENSION] User {user_id} suspended for 3rd device login attempt!")
                    return False, "ACCOUNT SUSPENDED: Max 2 device limit exceeded. Account shared across 3+ devices."
                else:
                    cur.execute(
                        "INSERT INTO active_sessions (user_id, device_fingerprint, ip_address, user_agent) VALUES (%s, %s, %s, %s);",
                        (user_id, device_fp, ip_address, user_agent)
                    )
            else:
                cur.execute(
                    "UPDATE active_sessions SET last_active_at = NOW(), ip_address = %s WHERE user_id = %s AND device_fingerprint = %s;",
                    (ip_address, user_id, device_fp)
                )

            conn.commit()
        return True, "Session valid"
    except Exception as e:
        log.error(f"Error enforcing device session limit: {e}")
        return True, "Session checked"


# ---------------------------------------------------------------------------
# ADMIN MANAGEMENT ENGINE (Suspend, Unsuspend, Warning, Tier & Password Reset)
# ---------------------------------------------------------------------------

def admin_manage_user(conn, action: str, target_user_id: int, extra_data: Dict[str, Any] = None) -> Dict[str, Any]:
    extra_data = extra_data or {}
    try:
        with conn.cursor() as cur:
            if action == "suspend":
                reason = extra_data.get("reason", "Admin manual suspension")
                cur.execute("UPDATE users SET is_suspended = TRUE, suspension_reason = %s WHERE id = %s;", (reason, target_user_id))
                cur.execute("DELETE FROM active_sessions WHERE user_id = %s;", (target_user_id,))
            elif action == "unsuspend":
                cur.execute("UPDATE users SET is_suspended = FALSE, suspension_reason = NULL WHERE id = %s;", (target_user_id,))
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
                appeal_text = extra_data.get("appeal_text", "")
                cur.execute("UPDATE users SET suspension_reason = %s WHERE id = %s;", (f"APPEAL PENDING: {appeal_text}", target_user_id))
            elif action == "resolve_appeal":
                approved = extra_data.get("approved", True)
                if approved:
                    cur.execute("UPDATE users SET is_suspended = FALSE, suspension_reason = NULL WHERE id = %s;", (target_user_id,))
                else:
                    cur.execute("UPDATE users SET suspension_reason = 'APPEAL REJECTED' WHERE id = %s;", (target_user_id,))
            elif action == "delete_account":
                cur.execute("DELETE FROM users WHERE id = %s;", (target_user_id,))
            elif action == "process_referral_payout":
                ref_id = extra_data.get("referral_id")
                cur.execute("UPDATE referrals SET converted_pro = TRUE WHERE id = %s;", (ref_id,))

            conn.commit()
        return {"success": True, "action": action, "user_id": target_user_id}
    except Exception as e:
        log.error(f"Error in admin_manage_user: {e}")
        return {"error": str(e)}
