"""Re-home job rows owned by targets that the 2026-09-28 dedupe removed.

`discover_targets.py --dedupe --apply` removed 833 targets that scraped the exact same
board as another target (see targets_dedupe_20260928.json: each entry names the removed
target and `kept_as`, the one that stays). Rows in `jobs` belong to ONE target_id, and a
re-seen posting does not change its owner — so rows still owned by a removed id would
never be refreshed or retired by the kept target's stale purge. This moves them.

Dry run by default; prints what it would move. Idempotent: a second --apply moves 0.

    python adopt_deduped_targets.py            # report
    python adopt_deduped_targets.py --apply    # write

target_health rows for removed ids are left alone (historical record, never read for a
target that no longer exists).
"""
import argparse
import json
import os
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

HERE = Path(__file__).parent.parent.parent
UNDO = HERE / "targets_dedupe_20260928.json"


def mapping() -> dict:
    entries = json.loads(UNDO.read_text(encoding="utf-8"))
    return {e["target"]["id"]: e["kept_as"] for e in entries
            if e.get("kept_as") and e.get("target", {}).get("id")}


def main(apply: bool) -> int:
    load_dotenv(HERE / ".env")
    moves = mapping()
    live_ids = {t["id"] for t in json.loads((HERE / "targets.json").read_text(encoding="utf-8"))}
    bad = {k: v for k, v in moves.items() if v not in live_ids}
    if bad:
        print(f"refusing: {len(bad)} kept_as ids are not in targets.json, e.g. "
              f"{list(bad.items())[:3]}")
        return 1
    conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    total = 0
    with conn, conn.cursor() as cur:
        for removed, kept in sorted(moves.items()):
            cur.execute("SELECT COUNT(*) FROM jobs WHERE target_id = %s", (removed,))
            n = cur.fetchone()[0]
            if not n:
                continue
            total += n
            print(f"{removed:55s} -> {kept:40s} {n:6d} rows")
            if apply:
                cur.execute("UPDATE jobs SET target_id = %s WHERE target_id = %s",
                            (kept, removed))
        if not apply:
            conn.rollback()
    print(f"\n{'moved' if apply else 'would move'} {total} rows "
          f"from {len(moves)} removed targets" + ("" if apply else "  (dry run — pass --apply)"))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    sys.exit(main(ap.parse_args().apply))
