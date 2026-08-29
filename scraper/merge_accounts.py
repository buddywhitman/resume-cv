#!/usr/bin/env python3
"""Fold accounts that share an email into one, keeping the highest plan.

Clerk creates a second user when a social sign-in isn't linked to an existing verified
email. Each identity otherwise carries its own preferences, its own onboarding and its own
`plan_tier`, so someone who paid on one is on the free tier on the other — and neither
they nor we would see why.

Going forward this happens automatically on the `user.created` / `user.updated` webhook,
which is the only source of a *verified* email we can trust. This script clears the
backlog of accounts created before that existed.

**Verification caveat.** The `users` table stores whatever email was current at signup and
does not record whether Clerk had verified it. This script therefore merges on that stored
value, which is a weaker guarantee than the webhook path. Run the dry run, read the list,
and only apply when the pairs look like the same person. `--require-clerk` uses the Clerk
Backend API to confirm each address is verified before merging, and needs CLERK_SECRET_KEY.

    python merge_accounts.py                    # report
    python merge_accounts.py --apply            # merge
    python merge_accounts.py --apply --require-clerk
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
load_dotenv()

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
CLERK_SECRET_KEY = os.getenv("CLERK_SECRET_KEY", "")


def clerk_email_is_verified(clerk_id: str) -> bool | None:
    """True/False from Clerk's Backend API, or None when we cannot ask.

    None is deliberately distinct from False: "we could not check" must not read as
    "not verified" and silently skip every account.
    """
    if not CLERK_SECRET_KEY:
        return None
    req = urllib.request.Request(
        f"https://api.clerk.com/v1/users/{clerk_id}",
        headers={"Authorization": f"Bearer {CLERK_SECRET_KEY}",
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            user = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None
    import dashboard
    return bool(dashboard.verified_primary_email(user))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="actually merge")
    ap.add_argument("--require-clerk", action="store_true",
                    help="confirm each email is verified via the Clerk Backend API first")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    import dashboard

    conn = psycopg2.connect(args.dsn)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT LOWER(email), COUNT(*), array_agg(clerk_id), "
            "       array_agg(COALESCE(plan_tier,'free'))"
            "  FROM users WHERE email IS NOT NULL AND email <> '' AND merged_into IS NULL"
            " GROUP BY 1 HAVING COUNT(*) > 1 ORDER BY 2 DESC;")
        groups = cur.fetchall()

    if not groups:
        print("no email is attached to more than one account")
        return 0

    print(f"{len(groups)} email(s) with more than one account:\n")
    todo = []
    for email, n, ids, tiers in groups:
        best = dashboard.best_tier(tiers)
        flag = ""
        if args.require_clerk:
            checks = [clerk_email_is_verified(cid) for cid in ids]
            if any(c is None for c in checks):
                flag = "  [SKIP: could not verify with Clerk]"
            elif not all(checks):
                flag = "  [SKIP: an address is unverified]"
        if not flag:
            todo.append(email)
        print(f"  {email:<40} {n} accounts  tiers={list(tiers)} -> {best}{flag}")

    if not args.apply:
        print(f"\ndry run — {len(todo)} would be merged. Pass --apply to write.")
        return 0

    merged = 0
    for email in todo:
        result = dashboard.merge_accounts_by_email(conn, email)
        if result:
            merged += 1
            print(f"  merged {result['merged']} into {result['canonical']} "
                  f"at tier={result['tier']}")
    print(f"\ndone — {merged} account group(s) merged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
