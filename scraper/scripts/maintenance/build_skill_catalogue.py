#!/usr/bin/env python3
"""Grow the onboarding skills list from what employers actually write.

skill_syncer.mine_candidates() counts skill-shaped phrases ("experience with X, Y and Z")
in the job descriptions of every scrape and keeps the best single-run tally per phrase in
the `skill_candidates` table. This script turns the frequent, multi-employer, stable ones
into `skill_catalogue.json` ({area id: [skill, ...]}), which taxonomy.SKILL_AREAS reads at
import time. Offline and reviewed on purpose: the file is committed, so a new skill is a
diff somebody looked at, and serving it costs nothing per request.

    python scripts/maintenance/build_skill_catalogue.py                 # report only
    python scripts/maintenance/build_skill_catalogue.py --write         # update the file
    python scripts/maintenance/build_skill_catalogue.py --min-postings 40 --min-employers 8
    python scripts/maintenance/build_skill_catalogue.py --from-json rows.json --write

Reads only (SELECT on skill_candidates, via DATABASE_URL). Run it against a read-only copy
or the production database with default_transaction_read_only=on; never constructs DB().
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

SCRAPER_DIR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRAPER_DIR))

import taxonomy  # noqa: E402
from skill_syncer import promotable  # noqa: E402

CATALOGUE = SCRAPER_DIR / "skill_catalogue.json"
DEFAULTS = {"min_postings": 25, "min_employers": 5, "min_runs": 2, "per_area": 40}

# Short all-letter names that are acronyms rather than words ("sap", "etl", "gis").
_ACRONYM_MAX = 4


def display_label(term: str) -> str:
    """"google analytics" -> "Google Analytics", "gis" -> "GIS", "node.js" -> "Node.js"."""
    words = []
    for w in term.split():
        if re.fullmatch(r"[a-z]{2,%d}" % _ACRONYM_MAX, w) and len(term.split()) == 1:
            words.append(w.upper())
        elif w.islower():
            words.append(w.capitalize())
        else:
            words.append(w)
    return " ".join(words)


def select_candidates(rows, min_postings=None, min_employers=None, min_runs=None, per_area=None):
    """rows: (term, postings, employers, area, runs). -> {area id: [label, ...]}, best first.

    A phrase is kept when enough postings AND enough different employers use it, across
    more than one scrape, it names a known area, it is promotable (no PII, no stopword) and
    the onboarding list does not already offer it in any spelling."""
    min_postings = DEFAULTS["min_postings"] if min_postings is None else min_postings
    min_employers = DEFAULTS["min_employers"] if min_employers is None else min_employers
    min_runs = DEFAULTS["min_runs"] if min_runs is None else min_runs
    per_area = DEFAULTS["per_area"] if per_area is None else per_area
    areas = {aid for aid, _l, _i in taxonomy.SKILL_AREAS if aid != "ways_of_working"}
    have = {taxonomy._skill_norm(s) for _a, _l, items in taxonomy.SKILL_AREAS for s in items}
    have.update(taxonomy.SKILL_ALIASES)
    picked = {}
    for term, postings, employers, area, runs in sorted(rows, key=lambda r: (-r[1], r[0])):
        if area not in areas or postings < min_postings or employers < min_employers \
                or runs < min_runs or not promotable(term):
            continue
        key = taxonomy._skill_norm(term)
        if not key or key in have:
            continue
        have.add(key)
        bucket = picked.setdefault(area, [])
        if len(bucket) < per_area:
            bucket.append(display_label(term))
    return picked


def merge(existing: dict, new: dict) -> dict:
    """Never removes: a skill already in the file stays, a new one is appended."""
    out = {}
    for aid in sorted(set(existing) | set(new)):
        seen, items = set(), []
        for s in list(existing.get(aid, [])) + list(new.get(aid, [])):
            k = taxonomy._skill_norm(s)
            if k and k not in seen:
                seen.add(k)
                items.append(s)
        out[aid] = items
    return out


def load_rows(from_json):
    if from_json:
        return [tuple(r) for r in json.loads(Path(from_json).read_text(encoding="utf-8"))]
    import psycopg2
    try:
        from dotenv import load_dotenv
        load_dotenv(SCRAPER_DIR / ".env")
    except ImportError:
        pass
    conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            cur.execute("SELECT term, postings, employers, area, runs FROM skill_candidates;")
            return cur.fetchall()
    finally:
        conn.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="update skill_catalogue.json (default: report only)")
    ap.add_argument("--from-json", help="read [[term, postings, employers, area, runs], ...] instead of the database")
    for k, v in DEFAULTS.items():
        ap.add_argument("--" + k.replace("_", "-"), type=int, default=v)
    a = ap.parse_args(argv)
    rows = load_rows(a.from_json)
    new = select_candidates(rows, a.min_postings, a.min_employers, a.min_runs, a.per_area)
    existing = json.loads(CATALOGUE.read_text(encoding="utf-8")) if CATALOGUE.exists() else {}
    merged = merge(existing, new)
    added = sum(len(v) for v in merged.values()) - sum(len(v) for v in existing.values())
    print(f"{len(rows)} candidate phrases read; {added} new skill(s) across {len(new)} area(s).")
    for aid, items in sorted(new.items()):
        print(f"  {aid}: {', '.join(items)}")
    if a.write:
        CATALOGUE.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"wrote {CATALOGUE.name} ({sum(len(v) for v in merged.values())} skills).")
    else:
        print("(report only; pass --write to update the file)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
