#!/usr/bin/env python3
"""Merge the live targets.json into the one a deploy is about to ship.

The edge node's weekly maintenance adds verified employer boards to the live
scraper/targets.json and sends them to beta as a pull request (data/targets-sync). Until
that reaches a release, main's copy lacks them, and a deploy that copied main's file over
the live one would silently drop every discovery (issue #195). So a deploy ships main's
entries (main wins where both have an id: repo edits and prunes made by hand apply) plus
every live entry main does not have yet.

    python3 scripts/merge_targets.py <live targets.json> <staged targets.json>

Rewrites the staged file in place; prints how many live-only entries it kept. Stdlib only.
"""
import json
import sys


def merge(live, staged):
    have = {t.get("id") for t in staged}
    extra = [t for t in live if t.get("id") and t.get("id") not in have]
    return staged + extra, len(extra)


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as f:
            live = json.load(f)
    except (OSError, ValueError):
        print("no readable live targets.json: shipping the staged one as is")
        return 0
    with open(argv[2], encoding="utf-8") as f:
        staged = json.load(f)
    if not isinstance(live, list) or not isinstance(staged, list):
        print("unexpected targets.json shape: shipping the staged one as is")
        return 0
    out, n = merge(live, staged)
    if n:
        with open(argv[2], "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)
            f.write("\n")
    print(f"targets.json: kept {n} live-only board(s) not yet in this release")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
