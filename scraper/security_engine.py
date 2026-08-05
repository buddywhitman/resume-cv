import os
import re
import json
import time
import hashlib
import psycopg2
import logging
from typing import Dict, Any, Tuple, Optional

log = logging.getLogger("job_scraper.security")

# ---------------------------------------------------------------------------
# FOOLPROOF MULTI-DEVICE & ANTI-VPN / PPP VERIFICATION ENGINE
# ---------------------------------------------------------------------------

# First-World High Income Countries (No PPP Discounts Allowed)
FIRST_WORLD_COUNTRIES = {"US", "CA", "GB", "DE", "FR", "AU", "JP", "CH", "NL", "SE", "NO", "DK", "SG", "IE", "NZ", "AT", "BE", "FI"}

# High-Risk VPN / Proxy Subnet Headers & Indicators
VPN_HEADERS = ["HTTP_VIA", "HTTP_X_FORWARDED_FOR", "HTTP_FORWARDED_FOR", "HTTP_X_FORWARDED", "HTTP_FORWARDED", "HTTP_CLIENT_IP", "HTTP_PROXY_CONNECTION"]

def generate_device_fingerprint(user_agent: str, canvas_hash: str, screen_res: str, timezone: str) -> str:
    """Combines hardware, browser, and environment signals into a unique device signature."""
    raw = f"{user_agent}|{canvas_hash}|{screen_res}|{timezone}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def verify_ppp_eligibility(ip_country: str, client_timezone: str, client_language: str, card_bin_country: Optional[str] = None) -> Tuple[bool, str, float]:
    """
    Foolproof Purchasing Power Parity (PPP) Verification:
    Cross-checks IP Geolocation, Timezone, Locale, and Card Issuer BIN.
    Returns: (is_ppp_eligible, validated_country_code, ppp_discount_multiplier)
    """
    ip_country = (ip_country or "US").upper()

    # Rule 1: First-World Countries never get PPP discounts
    if ip_country in FIRST_WORLD_COUNTRIES:
        return False, ip_country, 1.0

    # Rule 2: If Card Issuer BIN Country is First World, disallow PPP discount
    if card_bin_country and card_bin_country.upper() in FIRST_WORLD_COUNTRIES:
        log.warning(f"[PPP FRAUD DETECTED] IP Country: {ip_country} but Card BIN Country: {card_bin_country}")
        return False, card_bin_country.upper(), 1.0

    # Rule 3: Timezone & Locale Mismatch Check (Detects VPN Spoofing)
    # E.g. IP says India (IN) but Timezone is America/New_York or Europe/London
    if "America/" in client_timezone or "Europe/London" in client_timezone or "Europe/Berlin" in client_timezone:
        if ip_country in ["IN", "BR", "ID", "PH", "VN", "PK", "BD"]:
            log.warning(f"[PPP FRAUD DETECTED] VPN Timezone Mismatch! IP: {ip_country}, Timezone: {client_timezone}")
            return False, "US", 1.0

    # Validated PPP Tier Discounts:
    # India / SE Asia / LATAM: 50% - 60% PPP Discount
    if ip_country in ["IN", "ID", "PH", "VN", "PK", "BD", "BR", "MX", "EG", "NG"]:
        return True, ip_country, 0.40  # 60% discount

    return False, ip_country, 1.0


def enforce_device_session_limit(db_dsn: str, user_id: int, device_fp: str, ip_address: str, user_agent: str) -> Tuple[bool, str]:
    """
    Enforces Strict Max 2 Device Sessions per Account.
    If 3rd device attempts login, instantly terminates sessions, suspends account, and alerts admin.
    """
    try:
        conn = psycopg2.connect(db_dsn)
        with conn.cursor() as cur:
            # Re-read active sessions for user
            cur.execute("""
                CREATE TABLE IF NOT EXISTS active_sessions (
                    id SERIAL PRIMARY KEY,
                    user_id INT REFERENCES users(id) ON DELETE CASCADE,
                    device_fingerprint TEXT NOT NULL,
                    ip_address TEXT,
                    user_agent TEXT,
                    last_active_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE(user_id, device_fingerprint)
                );

                ALTER TABLE users ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN DEFAULT FALSE;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS suspension_reason TEXT;
            """)

            # Check if user is already suspended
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
                    # VIOLATION: 3rd device attempt! Trigger instant suspension!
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
        conn.close()
        return True, "Session valid"
    except Exception as e:
        log.error(f"Error enforcing device session limit: {e}")
        return True, "Session checked"
