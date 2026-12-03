#!/usr/bin/env python3
"""Write the research ledger out as committed JSONL: research/results/ledger-YYYY-MM.jsonl.

    python scripts/research/export_ledger.py                      # DATABASE_URL, every month present
    python scripts/research/export_ledger.py --month 2026-12 --out research/results

The database is the source of truth; the export is how the history survives it and how a paper
cites it. Months are rewritten whole and deterministically (ordered by id), so re-running is
idempotent and a diff shows only entries added since. Entries are never edited.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def export(conn, out_dir: Path, month: str = "") -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('research_ledger')")
        if cur.fetchone()[0] is None:
            return written
        cur.execute("SELECT id, to_char(at AT TIME ZONE 'UTC', 'YYYY-MM'), payload FROM research_ledger "
                    "WHERE (%s = '' OR to_char(at AT TIME ZONE 'UTC', 'YYYY-MM') = %s) ORDER BY id", (month, month))
        by_month = {}
        for rid, m, payload in cur.fetchall():
            by_month.setdefault(m, []).append({"id": rid, **payload})
    for m, rows in by_month.items():
        path = out_dir / f"ledger-{m}.jsonl"
        text = "".join(json.dumps(r, sort_keys=True, default=str) + "\n" for r in rows)
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
        written[m] = len(rows)
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=os.environ.get("DATABASE_URL", ""))
    ap.add_argument("--out", default=str(ROOT / "research" / "results"))
    ap.add_argument("--month", default="")
    args = ap.parse_args(argv)
    import psycopg2
    conn = psycopg2.connect(args.dsn, connect_timeout=15)
    conn.set_session(readonly=True)
    print(json.dumps(export(conn, Path(args.out), args.month)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
