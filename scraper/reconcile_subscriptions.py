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


def past_customers(conn) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT DISTINCT dodo_customer_id FROM users WHERE COALESCE(plan_tier, 'free') = 'free' "
                    "AND NOT COALESCE(is_pro, FALSE) AND COALESCE(dodo_customer_id, '') <> '';")
        return [r[0] for r in cur.fetchall()]


def sweep_paused(conn, list_subscriptions, apply: bool) -> dict:
    """Free accounts that paid before: note whose plan is on hold, for the app and the "paused" letter.
    Never changes a plan."""
    import dodo_payments
    out = {"checked": 0, "paused": 0, "updated": 0, "errors": 0}
    for customer_id in past_customers(conn):
        out["checked"] += 1
        try:
            tier = dodo_payments.paused_tier(list_subscriptions(customer_id))
            out["paused"] += bool(tier)
            if apply:
                with conn.cursor() as cur:
                    out["updated"] += dodo_payments.save_paused(cur, customer_id, tier)
                conn.commit()
        except Exception as e:  # noqa: BLE001 - Dodo unreachable leaves what we knew
            conn.rollback()
            out["errors"] += 1
            log.warning("paused check failed: %s", type(e).__name__)
    return out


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

    conn = dashboard.db_pool.getconn()
    try:
        report["paused"] = sweep_paused(conn, dodo_payments.list_subscriptions, args.apply)
    finally:
        dashboard.db_pool.putconn(conn)
    print(json.dumps(report, indent=2))
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
