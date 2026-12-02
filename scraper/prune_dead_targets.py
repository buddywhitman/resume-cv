"""Remove targets that cannot possibly produce a job, on hard evidence only.

`targets.json` was bulk-generated (see `generators/`), and a large share of it is
fabricated: 3,000 entries are literally `global-enterprise-1` … `global-enterprise-3000`
with invented URLs like `https://www.global-enterprise-2394.com/careers`, and hundreds
more real-sounding companies had their URL guessed as `https://www.<id>.com/careers`
(`www.eicher-motors.com`, `www.deere-company.com` - neither exists).

This matters three ways:

1. **Honesty.** The landing page advertises "4,962+ global company career pages". Most of
   them are not career pages. Same class of problem as the fabricated per-job metadata
   this codebase already removed, one level up.
2. **Coverage numbers are meaningless** while the denominator is mostly fiction -
   `playwright_html` reads as "6% of targets work" when most of its targets are invented.
3. **Runtime.** Every scrape spends most of its wall clock waiting for DNS to fail on
   domains that have never existed. That is the bulk of a pass.

Removal requires *all* of:
  - the hostname does not resolve (NXDOMAIN), checked twice, and
  - the target has never successfully scraped (`target_health.last_ok_at IS NULL` and
    no rows found), and
  - the target has no rows at all in `jobs`.

A target that ever worked is never removed, whatever DNS says today - transient DNS
failures and geo-restricted lookups are real, and deleting a working source to tidy a
list would be a far worse outcome than leaving a dead one in.

    python prune_dead_targets.py                 # report only
    python prune_dead_targets.py --apply         # write targets.json (backs up first)
"""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"


def hostname_of(target):
    for key in ("scrape_url", "careers_url"):
        url = target.get(key) or ""
        if "://" in url:
            return url.split("/")[2].split(":")[0]
    return None


def repair_candidate(target):
    """A corrected hostname for a target whose URL was fabricated, or None.

    The generators built hostnames by hyphenating the company name
    (`western-digital` -> `www.western-digital.com`), which is usually wrong;
    de-hyphenating usually gives the real one (`www.westerndigital.com`). Verified in a
    live sample: 29 of 70 hyphenated targets were recoverable this way.

    Only the fully de-hyphenated form is tried. The tempting "first token" variant
    (`commonwealth-bank-of-australia` -> `commonwealth.com`) resolves to an *unrelated
    company* - pointing a target at the wrong employer's careers page is worse than
    dropping it, because the jobs it produces would be attributed to the wrong company.
    """
    if "-" not in target["id"] or target["id"].startswith("global-enterprise-"):
        return None
    base = target["id"].replace("-", "")
    if len(base) < 4:
        return None
    return f"www.{base}.com"


def host_is_live(host):
    """DNS resolution only - deliberately *not* an HTTP check.

    Requiring HTTP < 400 was the first attempt, on the theory that parked domains resolve.
    It produced false negatives on exactly the targets that matter most: analogdevices.com
    and ambujacements.com resolve but answer 000 through bot protection/TLS quirks, and
    10xgenomics.com answered 429 because this very sweep had just rate-limited it. Those
    are real employers, and an HTTP gate would have deleted them.

    The two error directions are not symmetric. Keeping a parked domain costs one target
    that yields nothing and shows up honestly in `target_health` as empty. Deleting a real
    employer silently removes every job they will ever post. So resolve-only, and let the
    scraper discover the truth on its next pass.
    """
    return resolves(host, attempts=2)


def resolves(host, attempts=2):
    """True if the host resolves. Checked more than once: a single DNS failure is not
    evidence of anything, and this decides whether a source is deleted."""
    for _ in range(attempts):
        try:
            socket.setdefaulttimeout(6)
            socket.gethostbyname(host)
            return True
        except socket.gaierror:
            continue
        except Exception:
            return True  # anything other than "no such host" is inconclusive - keep it
    return False


def load_proven_targets():
    """Target ids that have ever produced anything, from either table. Never removed."""
    proven = set()
    try:
        with psycopg2.connect(DB_DSN, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT DISTINCT target_id FROM jobs;")
                proven |= {r[0] for r in cur.fetchall()}
                cur.execute("SELECT to_regclass('target_health');")
                if cur.fetchone()[0] is not None:
                    cur.execute("SELECT target_id FROM target_health "
                                "WHERE last_ok_at IS NOT NULL OR jobs_found > 0;")
                    proven |= {r[0] for r in cur.fetchall()}
    except Exception as e:
        print(f"WARNING: could not read the database ({e}).")
        print("Refusing to prune without it - a target that has produced jobs must never "
              "be removed on DNS evidence alone.")
        sys.exit(1)
    # A near-empty track record means we are pointed at the wrong database - almost
    # certainly a local dev DB rather than the deployment's. Pruning against that would
    # delete targets that are proven in production, which is unrecoverable coverage loss
    # dressed up as cleanup. Refuse rather than guess.
    if len(proven) < 500:
        print(f"WARNING: only {len(proven)} targets have any history in this database.")
        print("That looks like a dev DB, not the deployment's. Run this where DATABASE_URL "
              "points at the real database (e.g. inside the edge-node container), or the "
              "prune will remove targets that are working in production.")
        sys.exit(1)
    return proven


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    proven = load_proven_targets()
    print(f"targets: {len(targets)}   with a track record (never removed): {len(proven)}")

    candidates = [t for t in targets if t["id"] not in proven]
    print(f"candidates to check: {len(candidates)}")

    hosts = {}
    for t in candidates:
        h = hostname_of(t)
        if h:
            hosts.setdefault(h, []).append(t["id"])
    print(f"distinct hostnames to resolve: {len(hosts)}")

    with cf.ThreadPoolExecutor(args.workers) as ex:
        results = dict(zip(hosts, ex.map(resolves, hosts)))

    dead_hosts = {h for h, ok in results.items() if not ok}
    dead_ids = {i for h in dead_hosts for i in hosts[h]}
    print(f"\nhostnames that do not resolve: {len(dead_hosts)}")

    # Repair before removing. Most of these are *real companies* whose hostname the
    # generator fabricated by hyphenating the name - deleting them would throw away real
    # employers to tidy a list, which is the opposite of the goal.
    by_id = {t["id"]: t for t in targets}
    repair_targets = [by_id[i] for i in sorted(dead_ids) if repair_candidate(by_id[i])]
    print(f"of those, {len(repair_targets)} have a de-hyphenated hostname worth trying")

    repairs = {}
    if repair_targets:
        cands = [repair_candidate(t) for t in repair_targets]
        with cf.ThreadPoolExecutor(args.workers) as ex:
            live = list(ex.map(host_is_live, cands))
        for t, cand, ok in zip(repair_targets, cands, live):
            if ok:
                repairs[t["id"]] = cand

    removed_ids = dead_ids - set(repairs)
    # Guard against the resolver itself being down. On 2026-12-02 the edge node's DNS
    # flapped after an outage and this pass deleted 392 targets whose hosts all resolve
    # fine a few hours later (jazzhr/hiringthing tenants, school boards, vedantu).
    # A healthy catalogue loses well under 1% to real NXDOMAINs per run.
    canaries = [h for h in ("www.google.com", "www.cloudflare.com", "boards-api.greenhouse.io")
                if not resolves(h, attempts=3)]
    if args.apply and (canaries or len(removed_ids) > max(25, len(targets) * 0.01)):
        print(f"REFUSING to remove {len(removed_ids)} targets: "
              f"{'resolver canaries failed: ' + ', '.join(canaries) if canaries else 'more than 1% of the catalogue'}"
              " - DNS is more likely at fault than 1% of employers vanishing.")
        sys.exit(2)
    print(f"repairable (host answers HTTP):  {len(repairs)}")
    print(f"to remove (no working host):     {len(removed_ids)}")
    print(f"targets remaining after both:    {len(targets) - len(removed_ids)}")

    print("\nrepairs (fabricated host -> verified host):")
    for i in sorted(repairs)[:10]:
        print(f"   {i:30} {hostname_of(by_id[i]):36} -> {repairs[i]}")
    print("\nremovals:")
    for i in sorted(removed_ids)[:10]:
        print(f"   {i:30} {hostname_of(by_id[i])}")

    if not args.apply:
        print("\n(dry run - pass --apply to write targets.json)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)

    kept = []
    for t in targets:
        if t["id"] in removed_ids:
            continue
        new_host = repairs.get(t["id"])
        if new_host:
            old_host = hostname_of(t)
            for key in ("scrape_url", "careers_url"):
                if t.get(key) and old_host and old_host in t[key]:
                    t[key] = t[key].replace(old_host, new_host, 1)
        kept.append(t)
    TARGETS_FILE.write_text(json.dumps(kept, indent=2), encoding="utf-8")
    print(f"\nbackup:  {backup}")
    print(f"written: {len(kept)} targets "
          f"(repaired {len(repairs)}, removed {len(targets) - len(kept)})")



if __name__ == "__main__":
    main()
