"""BL-01: one agreed payer number, and the person properties that keep it agreed.

The payer count disagreed three ways (14-16 in the database, about 24 in PostHog, 27
billing-created persons, 5 of them probably comps). This reads the users table, sorts every
paid account into how it got the plan and whether it is one of us, prints the reconciled
counts, and with --push writes `plan_source` and `is_internal` onto each person in PostHog so
every insight can filter to real, self-serve payers.

    plan_source   self_serve  - has a Dodo subscription (paid with money)
                  comp        - paid tier with no subscription (given by hand)
    is_internal   true when the email is in INTERNAL_EMAILS or its domain in
                  INTERNAL_EMAIL_DOMAINS (comma-separated), or the account is dev_admin

Run against production from the edge node (read-only unless --push):
    python scripts/audits/reconcile_payers.py
    python scripts/audits/reconcile_payers.py --push
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

PAID = ("pro", "ultimate")


def _set(env: str) -> set:
    return {x.strip().lower() for x in os.getenv(env, "").split(",") if x.strip()}


def classify(rows, internal_emails=None, internal_domains=None) -> list[dict]:
    """rows: (clerk_id, email, plan_tier, dodo_subscription_id). Paid tiers only."""
    emails = internal_emails if internal_emails is not None else _set("INTERNAL_EMAILS")
    domains = internal_domains if internal_domains is not None else _set("INTERNAL_EMAIL_DOMAINS")
    out = []
    for clerk_id, email, tier, sub in rows:
        if (tier or "").lower() not in PAID:
            continue
        e = (email or "").strip().lower()
        internal = clerk_id == "dev_admin" or e in emails or (e.rsplit("@", 1)[-1] in domains if "@" in e else False)
        out.append({"clerk_id": clerk_id, "plan_tier": tier.lower(),
                    "plan_source": "self_serve" if sub else "comp", "is_internal": internal})
    return out


def summary(people: list[dict]) -> dict:
    s = {"paid_accounts": len(people), "self_serve": 0, "comp": 0, "internal": 0, "external_self_serve": 0,
         "by_tier": {}}
    for p in people:
        s[p["plan_source"]] += 1
        s["internal"] += p["is_internal"]
        if p["plan_source"] == "self_serve" and not p["is_internal"]:
            s["external_self_serve"] += 1
            s["by_tier"][p["plan_tier"]] = s["by_tier"].get(p["plan_tier"], 0) + 1
    return s


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--push", action="store_true", help="write plan_source and is_internal to PostHog")
    args = ap.parse_args()
    import psycopg2
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    with conn.cursor() as cur:
        cur.execute("SELECT clerk_id, email, plan_tier, dodo_subscription_id FROM users"
                    " WHERE merged_into IS NULL AND plan_tier = ANY(%s);", (list(PAID),))
        people = classify(cur.fetchall())
    conn.close()
    s = summary(people)
    print(f"Paid accounts: {s['paid_accounts']}  (self-serve {s['self_serve']}, comp {s['comp']}, internal {s['internal']})")
    print(f"The payer number (external, self-serve): {s['external_self_serve']}  {s['by_tier']}")
    if args.push:
        import analytics
        for p in people:
            analytics.identify(p["clerk_id"], plan_source=p["plan_source"], is_internal=p["is_internal"])
        analytics.flush()
        print(f"Pushed plan_source and is_internal for {len(people)} people.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
