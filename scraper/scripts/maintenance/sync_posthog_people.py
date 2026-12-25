#!/usr/bin/env python3
"""Give PostHog's People and Groups tabs names.

Sends each account's name and email as person properties, and each organisation as a
`organization` group with its name. The browser and request paths send neither, so both
tabs showed bare ids. Daily run: accounts and memberships changed in the last two days;
`--all` once to fill what already exists.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

import analytics

# 'User' and 'Dev Admin' are placeholders the app writes when it knows no name.
PLACEHOLDERS = {"", "user", "dev admin"}

PEOPLE_SQL = """
SELECT clerk_id, name, COALESCE(email, verified_email) FROM users
WHERE clerk_id <> 'dev_admin' AND COALESCE(is_suspended, FALSE) = FALSE
  AND (%(all)s OR created_at > NOW() - INTERVAL '2 days' OR consent_at > NOW() - INTERVAL '2 days')
"""
ORGS_SQL = "SELECT id, org_key, name, tier FROM organizations WHERE is_active"
MEMBERS_SQL = """
SELECT clerk_id, role FROM organization_members
WHERE org_id = %s AND is_active AND clerk_id IS NOT NULL
"""


def person_props(name, email) -> dict:
    name = (name or "").strip()
    props = {}
    if name.lower() not in PLACEHOLDERS:
        props["name"] = name[:200]
    if email and "@" in email:
        props["email"] = email.strip()[:254]
        props.setdefault("name", props["email"])
    return props


def sync(cur, everyone: bool) -> tuple[int, int]:
    cur.execute(PEOPLE_SQL, {"all": everyone})
    people = 0
    for clerk_id, name, email in cur.fetchall():
        props = person_props(name, email)
        if props:
            analytics.identify(clerk_id, **props)
            people += 1
    cur.execute(ORGS_SQL)
    orgs = cur.fetchall()
    for org_id, org_key, name, tier in orgs:
        analytics.capture("$groupidentify", f"organization_{org_key}", **{
            "$group_type": "organization", "$group_key": org_key,
            "$group_set": {"name": name, "tier": tier}})
        cur.execute(MEMBERS_SQL, (org_id,))
        for clerk_id, role in cur.fetchall():
            analytics.capture("organization_member_synced", clerk_id,
                              **{"$groups": {"organization": org_key}, "org_role": role})
    return people, len(orgs)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--all", action="store_true", help="every account, not only recent ones")
    args = ap.parse_args()
    if not analytics.init("people_sync"):
        print("PostHog is not configured; nothing sent")
        return 0
    import psycopg2
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with conn.cursor() as cur:
            people, orgs = sync(cur, args.all)
    finally:
        conn.close()
        analytics.flush()
    print(f"sent {people} people and {orgs} organisations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
