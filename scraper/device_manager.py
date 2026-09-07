"""Device authorisation: a seat limit that refuses the DEVICE, never the account.

WHY THIS SHAPE
--------------
`security_engine.enforce_device_session_limit` used to do this and was deleted, for two
reasons recorded in risk_engine's docstring:

  * too harsh — a third device *permanently suspended* the account, so buying a laptop
    cost a paying customer their access with no way back;
  * too weak — the fingerprint hashed the full User-Agent, so a Chrome auto-update minted
    a brand-new device and a one-line header change evaded the limit entirely.

Both failures are fixed here rather than reintroduced:

  * The identity is `risk_engine.stable_device_id`, which hashes only platform/GPU/cores/
    memory/screen — things that survive a browser update. The volatile parts (UA,
    timezone, language) are compared separately and never fold into the id.
  * Exceeding the limit blocks THAT DEVICE and nothing else. The account keeps working
    everywhere it already worked, and the user resolves it themselves by revoking a
    device they no longer use. Nothing is suspended, and no support ticket is required.

That is Netflix's actual behaviour, and the distinction is the whole point: the failure
mode of a hard limit is that it punishes the legitimate customer who bought a new
machine, while the abuser — one account, one device, 9,000 requests an hour — never
trips it at all. That abuser is risk_engine's job, not this module's.

THE RULE THAT KEEPS PEOPLE OUT OF A CORNER
------------------------------------------
A device that is refused can still read the device list and revoke — otherwise the only
way to fix "too many devices" would be from a device you have already been locked out of,
which is a trap rather than a limit.
"""
from __future__ import annotations

import logging
import os
from typing import Optional

log = logging.getLogger("job_scraper.devices")

# Two, matching how the product is described. Configurable because the right number is a
# commercial decision, not a technical one.
DEVICE_LIMIT = int(os.getenv("DEVICE_LIMIT", "2"))

# A device unseen for this long stops holding a slot. Without it, every old laptop and
# reinstalled browser is a permanent tax on a real user's allowance, and the limit
# ratchets towards zero over years.
DEVICE_IDLE_RELEASE_DAYS = int(os.getenv("DEVICE_IDLE_RELEASE_DAYS", "45"))

SCHEMA_SQL = """
ALTER TABLE device_profiles ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMPTZ;
ALTER TABLE device_profiles ADD COLUMN IF NOT EXISTS label TEXT;
CREATE INDEX IF NOT EXISTS idx_device_profiles_active
    ON device_profiles (clerk_id, last_seen_at DESC) WHERE revoked_at IS NULL;
"""


def list_devices(conn, clerk_id: str, current_device_id: str = "") -> list[dict]:
    """Every device holding a slot, newest activity first."""
    if not clerk_id:
        return []
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT device_id, label, last_ip, first_seen_at, last_seen_at,
                   (last_seen_at < NOW() - (%s || ' days')::interval) AS idle
            FROM device_profiles
            WHERE clerk_id = %s AND revoked_at IS NULL
            ORDER BY last_seen_at DESC;
            """, (DEVICE_IDLE_RELEASE_DAYS, clerk_id))
        out = []
        for device_id, label, ip, first_seen, last_seen, idle in cur.fetchall():
            out.append({
                "device_id": device_id,
                "label": label or "Unnamed device",
                # Truncated deliberately: the point is "is this the network I'm on",
                # not a precise location trail of the user's own movements.
                "last_ip_prefix": ".".join((ip or "").split(".")[:2]) + ".x.x" if ip else "",
                "first_seen": first_seen.isoformat() if first_seen else None,
                "last_seen": last_seen.isoformat() if last_seen else None,
                "idle": bool(idle),
                "is_current": bool(current_device_id) and device_id == current_device_id,
            })
        return out


def authorize(conn, clerk_id: str, device_id: str, limit: Optional[int] = None) -> dict:
    """May this device use the account?

    Returns {allowed, reason, devices, limit}. `allowed=False` refuses THIS DEVICE only —
    never the account, and never anything already working elsewhere.
    """
    limit = DEVICE_LIMIT if limit is None else limit
    if not clerk_id or not device_id or clerk_id == "dev_admin":
        return {"allowed": True, "reason": "unauthenticated", "devices": [], "limit": limit}

    with conn.cursor() as cur:
        # Already known and not revoked -> always fine, whatever the count is. A limit
        # that could retroactively evict a device the user is actively using would make
        # the product feel broken at random.
        cur.execute(
            """
            SELECT revoked_at IS NULL FROM device_profiles
            WHERE clerk_id = %s AND device_id = %s;
            """, (clerk_id, device_id))
        row = cur.fetchone()
        if row and row[0]:
            return {"allowed": True, "reason": "known_device",
                    "devices": list_devices(conn, clerk_id, device_id), "limit": limit}

        # Idle devices do not hold a slot.
        cur.execute(
            """
            SELECT COUNT(*) FROM device_profiles
            WHERE clerk_id = %s AND revoked_at IS NULL
              AND last_seen_at >= NOW() - (%s || ' days')::interval;
            """, (clerk_id, DEVICE_IDLE_RELEASE_DAYS))
        active = cur.fetchone()[0] or 0

    if active < limit:
        return {"allowed": True, "reason": "within_limit",
                "devices": list_devices(conn, clerk_id, device_id), "limit": limit}

    # Refused. The message has to say what to do, not just that something is wrong: this
    # is recoverable by the user in one action, and saying so is the difference between a
    # limit and a dead end.
    log.info("device limit reached for %s (%d active, limit %d) — refusing new device %s",
             clerk_id, active, limit, device_id[:12])
    return {
        "allowed": False,
        "reason": "device_limit_reached",
        "message": (f"You're signed in on {active} devices, which is the limit for your "
                    f"plan. Sign out one of them below to use this device — your other "
                    f"devices keep working."),
        "devices": list_devices(conn, clerk_id, device_id),
        "limit": limit,
    }


def revoke(conn, clerk_id: str, device_id: str) -> bool:
    """Release a slot. Idempotent; revoking an unknown device is not an error."""
    if not clerk_id or not device_id:
        return False
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE device_profiles SET revoked_at = NOW()
            WHERE clerk_id = %s AND device_id = %s AND revoked_at IS NULL;
            """, (clerk_id, device_id))
        changed = cur.rowcount > 0
    conn.commit()
    if changed:
        log.info("device %s revoked for %s", device_id[:12], clerk_id)
    return changed


def label_device(conn, clerk_id: str, device_id: str, label: str) -> None:
    """A human name, so the list is choosable rather than a column of hashes."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE device_profiles SET label = %s WHERE clerk_id = %s AND device_id = %s;",
            ((label or "")[:60], clerk_id, device_id))
    conn.commit()
