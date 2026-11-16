"""Retention for security and abuse telemetry. Run daily from ops/edge-node/bin/maintenance.sh.

Raw IPs, device ids and user-agent strings are not kept indefinitely (privacy policy s.6):
  risk_ip_log            rows older than IP_LOG_DAYS (default 90) are deleted
  device_profiles        rows unseen for DEVICE_DAYS (default 180) are deleted
  user_preference_audit  client_ip / user_agent blanked after AUDIT_DAYS (default 90);
                         the snapshot rows stay (they are the user's own history)
Hashed denylist entries (risk_denylist) are untouched and expire on their own.
"""
import os
import sys

IP_LOG_DAYS = int(os.getenv("RETENTION_IP_LOG_DAYS", "90"))
DEVICE_DAYS = int(os.getenv("RETENTION_DEVICE_DAYS", "180"))
AUDIT_DAYS = int(os.getenv("RETENTION_AUDIT_DAYS", "90"))


def purge(cur) -> dict:
    out = {}
    cur.execute("DELETE FROM risk_ip_log WHERE seen_at < NOW() - make_interval(days => %s);", (IP_LOG_DAYS,))
    out["risk_ip_log"] = cur.rowcount
    cur.execute("DELETE FROM device_profiles WHERE last_seen_at < NOW() - make_interval(days => %s);", (DEVICE_DAYS,))
    out["device_profiles"] = cur.rowcount
    cur.execute("""UPDATE user_preference_audit SET client_ip = NULL, user_agent = NULL
                   WHERE written_at < NOW() - make_interval(days => %s)
                     AND (client_ip IS NOT NULL OR user_agent IS NOT NULL);""", (AUDIT_DAYS,))
    out["user_preference_audit"] = cur.rowcount
    return out


if __name__ == "__main__":
    import psycopg2
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn, conn.cursor() as cur:
            print(purge(cur))
    finally:
        conn.close()
    sys.exit(0)
