"""Give bare-"Remote" roles the country their title names ("Manager (USA)") - see
scraper.title_country_scope. Existing rows only; new rows get it at ingest.

    python scripts/maintenance/fix_title_country.py           # report
    python scripts/maintenance/fix_title_country.py --apply   # writes undo/title_country_undo_<stamp>.json first
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import scraper  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dsn", default=os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    a = ap.parse_args()
    conn = psycopg2.connect(a.dsn)
    with conn.cursor() as cur:
        cur.execute("SELECT id, title, location_scope, location_scopes FROM jobs WHERE is_active "
                    "AND (location_scope = 'remote' OR (location_scope = 'unspecified' AND COALESCE(btrim(location),'') = '')) AND title ~ '[(\[][^)\]]{2,30}[)\]]'")
        rows = cur.fetchall()
    todo = [(sc, jid, old, olds) for jid, title, old, olds in rows
            for sc in [scraper.title_country_scope(title)] if sc]
    print(f"{len(rows)} candidates; {len(todo)} change")
    for sc, jid, old, _ in todo[:15]:
        print(f"  {jid}: {old} -> {sc}")
    if not a.apply or not todo:
        return
    undo = Path(__file__).resolve().parents[2] / "undo"
    undo.mkdir(exist_ok=True)
    f = undo / f"title_country_undo_{time.strftime('%Y%m%dT%H%M%S')}.json"
    f.write_text(json.dumps([[jid, old, olds] for _sc, jid, old, olds in todo]), encoding="utf-8")
    with conn.cursor() as cur:
        cur.executemany("UPDATE jobs SET location_scope = %s, location_scopes = ARRAY[%s]::text[] WHERE id = %s",
                        [(sc, sc, jid) for sc, jid, _o, _s in todo])
    conn.commit()
    print("done; undo:", f)


if __name__ == "__main__":
    main()
