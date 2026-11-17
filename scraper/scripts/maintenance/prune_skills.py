"""Drop skills a posting's field does not own (taxonomy.SKILL_ROOTS) from rows already stored.

Drop-only and description-free: it needs just the stored tech_stack, category_path and title,
so it runs over the whole index in a minute. New rows are filtered at ingest (JobPosting.enrich).

    python scripts/maintenance/prune_skills.py            # report, writes nothing
    python scripts/maintenance/prune_skills.py --apply    # writes undo/prune_skills_undo_<stamp>.json first
"""
import argparse
import collections
import json
import os
import sys
import time
from pathlib import Path

import psycopg2
import psycopg2.extras

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import taxonomy  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dsn", default=os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    args = ap.parse_args()
    conn = psycopg2.connect(args.dsn)
    with conn.cursor() as cur:
        cur.execute("SELECT id, title, category_path, tech_stack FROM jobs "
                    "WHERE is_active AND category_path IS NOT NULL AND category_path <> '' "
                    "AND tech_stack && %s::text[]", (list(taxonomy.SKILL_ROOTS),))
        rows = cur.fetchall()
    todo, undo, dropped = [], [], collections.Counter()
    for jid, title, path, stack in rows:
        kept = taxonomy.filter_skills(list(stack or []), path, title or "")
        if len(kept) != len(stack or []):
            todo.append((kept, jid))
            undo.append((jid, list(stack)))
            for s in set(stack) - set(kept):
                dropped[s] += 1
    print(f"scanned {len(rows)} rows holding a gated skill; {len(todo)} change; {sum(dropped.values())} skills dropped")
    for s, n in dropped.most_common(30):
        print(f"  {s:28} -{n}")
    if not args.apply or not todo:
        print("(dry run - pass --apply to write)" if not args.apply else "")
        return
    undo_dir = Path(__file__).resolve().parents[2] / "undo"
    undo_dir.mkdir(exist_ok=True)
    path = undo_dir / f"prune_skills_undo_{time.strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(undo), encoding="utf-8")
    with conn.cursor() as cur:
        for i in range(0, len(todo), 2000):
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET tech_stack = %s WHERE id = %s", todo[i:i + 2000])
            conn.commit()
    print(f"done; undo ([id, previous tech_stack]): {path}")


if __name__ == "__main__":
    main()
