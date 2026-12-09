#!/usr/bin/env python3
"""CLI for targets_edit.apply_items: write verified board resolutions into targets.json as TEXT edits.

Input: a JSON list of {"id", "name", "scrape_method", "scrape_url", "careers_url", "ats", ...extra}.
Each entry is re-verified (the board must answer and return roles) before anything is written; the file is
never loaded and re-dumped, so every other entry's bytes stay as they were. See targets_edit.py.

    python scripts/coverage/apply_resolved.py resolved.json            # dry run
    python scripts/coverage/apply_resolved.py resolved.json --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRAPER = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(SCRAPER))
from targets_edit import TARGETS, apply_items, block_span, verify  # noqa: E402,F401


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("resolved")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    items = json.loads(Path(a.resolved).read_text(encoding="utf-8"))
    done = apply_items(items, a.apply)
    print(f"{len(done)} written" if a.apply else "dry run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
