#!/usr/bin/env python3
"""Which live employer names resolve to an NSE/BSE issuer, and do their postings look Indian?

Read-only. Input is a TSV of `company, live_roles, india_roles` from one prod query:

    SELECT company, COUNT(*), COUNT(*) FILTER (WHERE LOWER(COALESCE(location_scope,''))='india')
    FROM jobs WHERE is_active GROUP BY company;     -- run through a read-only psql session

    python scripts/audits/nse_collision_audit.py employers.tsv [--listed other.json] [--md]

A mapping is SUSPECT when the name resolves to an Indian-exchange ticker but under half of its
roles are located in India (min 3 roles): a US "Avalon" on an Indian ticker is worse than no row.
HARD RULE (exit 1): a name that resolves to an Indian-exchange ticker with 5+ live roles and under
10% of them in India must be quarantined (data/listed_issuers.json "quarantine") unless the issuer
is in "verified_boards", meaning its roles come from a board checked to be the issuer's own.
guard_generic.py applies the rule; this audit proves it holds. The softer list (3+ roles, under
half in India) is printed for review and never fails the run.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("tsv")
ap.add_argument("--listed", help="alternate listed_issuers.json (before/after runs)")
ap.add_argument("--md", action="store_true")
a = ap.parse_args()
if a.listed:
    os.environ["LISTED_ISSUERS_FILE"] = a.listed
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import entities as E  # noqa: E402

INDIA = {"NSE", "BSE"}
rows = []
for ln in Path(a.tsv).read_text(encoding="utf-8").splitlines():
    p = ln.split("\t")
    if len(p) < 3 or not p[1].isdigit():
        continue
    r = E.resolve(p[0])
    if r and r.get("exchange") in INDIA:
        n, ind = int(p[1]), int(p[2])
        rows.append((p[0], r["ticker"], r.get("method", ""), n, ind, ind / n if n else 0.0))
import json  # noqa: E402
_doc = json.loads(E._LISTED_FILE.read_text(encoding="utf-8"))
verified = set(_doc.get("verified_boards") or {})
hard = [r for r in rows if r[3] >= 5 and r[5] < 0.10 and r[1] not in verified]
suspect = [r for r in rows if r[3] >= 3 and r[5] < 0.5]
small = [r for r in rows if r[3] < 3 and r[5] < 0.5]
print(f"{len(rows)} employer names resolve to an NSE/BSE issuer; {len(suspect)} suspect "
      f"(>=3 live roles, under half in India); {len(small)} more with under 3 roles and no India roles")
for r in sorted(suspect, key=lambda r: -r[3]):
    print(("| %s | %s | %s | %d | %d | %.0f%% |" if a.md else "%s\t%s\t%s\t%d\t%d\t%.0f%%") %
          (r[0], r[1], r[2], r[3], r[4], 100 * r[5]))
if hard:
    print("HARD RULE BROKEN (5+ roles, under 10% India, board not verified): quarantine "
          + ", ".join(sorted({r[1] for r in hard})))
sys.exit(1 if hard else 0)
