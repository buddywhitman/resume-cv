"""Daily sweep: downgrade paid users whose Dodo subscription has stopped paying.

Webhooks are the fast path (subscription.cancelled / expired / on_hold / failed / paused and
refunds all revoke as they arrive). This sweep is the backstop for the events that never
arrive: a delivery Dodo gave up on, a webhook that landed while the database was down, or a
subscription that lapsed while the dashboard was being redeployed. It asks Dodo, for every
paid user, what they are entitled to now, and writes that tier. It never upgrades past what
Dodo reports, and it reuses apply_dodo_event so the plan write is the one the webhooks use.

    python reconcile_subscriptions.py           # dry run: lists who would change, writes nothing
    python reconcile_subscriptions.py --apply   # writes

Cron (daily, 03:30 IST, server time):
    30 3 * * * docker exec job-scraper-dashboard python /app/reconcile_subscriptions.py --apply >> ~/reconcile.log 2>&1
"""
import argparse
import json
import logging
import os
import sys

log = logging.getLogger("job_scraper.reconcile")

# Accounts the sweep must never change, e.g. test accounts kept on a paid tier for QA.
EXCLUDED_CLERK_IDS = {c.strip() for c in os.getenv("RECONCILE_EXCLUDE_CLERK_IDS", "").split(",") if c.strip()}


def paid_users(conn) -> list[tuple[str, str, str]]:
    # Also sweeps legacy rows that carry is_pro=TRUE with a Dodo customer but a free
    # plan_tier. The feed no longer trusts is_pro, so Dodo decides for these accounts: a
    # real subscriber is re-entitled here, and the rest are downgraded to free.
    with conn.cursor() as cur:
        cur.execute(
            "SELECT clerk_id, dodo_customer_id, COALESCE(plan_tier, 'free') FROM users "
            "WHERE (COALESCE(plan_tier, 'free') IN ('pro', 'ultimate') OR COALESCE(is_pro, FALSE)) "
            "AND dodo_customer_id IS NOT NULL AND dodo_customer_id <> '';")
        return [(r[0], r[1], r[2]) for r in cur.fetchall()]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    # Imported here: the dashboard module connects to Postgres and loads the billing config.
    import dashboard
    import dodo_payments

    if not dodo_payments.is_configured():
        print(json.dumps({"skipped": "Dodo is not configured (DODO_API_KEY unset)"}))
        return 0

    conn = dashboard.db_pool.getconn()
    try:
        users = paid_users(conn)
    finally:
        dashboard.db_pool.putconn(conn)

    report = {"checked": 0, "unchanged": 0, "would_change": [], "changed": [], "errors": []}
    for clerk_id, customer_id, current in users:
        if clerk_id in EXCLUDED_CLERK_IDS:
            continue
        report["checked"] += 1
        try:
            subs = dodo_payments.list_subscriptions(customer_id)
            want, _primary = dodo_payments.entitlement_from_subscriptions(subs)
        except Exception as e:  # a Dodo outage must never downgrade anyone
            report["errors"].append({"clerk_id": clerk_id, "error": str(e)[:200]})
            continue
        if want == current:
            report["unchanged"] += 1
            continue
        change = {"clerk_id": clerk_id, "from": current, "to": want}
        if not args.apply:
            report["would_change"].append(change)
            continue
        ident = {"type": "reconcile", "clerk_id": clerk_id, "customer_id": customer_id,
                 "subscription_id": "", "payment_id": "", "is_partial": False, "tier": ""}
        try:
            dashboard.apply_dodo_event(ident)
            report["changed"].append(change)
            log.info("reconciled %s: %s -> %s", clerk_id, current, want)
        except Exception as e:
            report["errors"].append({"clerk_id": clerk_id, "error": str(e)[:200]})

    print(json.dumps(report, indent=2))
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
