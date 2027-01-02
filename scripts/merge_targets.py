#!/usr/bin/env python3
"""Merge the live targets.json into the one a deploy is about to ship.

The edge node's weekly maintenance adds verified employer boards to the live
scraper/targets.json and sends them to beta as a pull request (data/targets-sync). Until
that reaches a release, main's copy lacks them, and a deploy that copied main's file over
the live one would silently drop every discovery (issue #195). So a deploy ships main's
entries (main wins where both have an id: repo edits and prunes made by hand apply) plus
every live entry main does not have yet, except a second entry for a board we dropped
(data/employer_names.json, "boards").

    python3 scripts/merge_targets.py <live targets.json> <staged targets.json> [<released targets.json>]

The third file is for the way back (.github/workflows/data-sync-pr.yml): what the node changed since
the release it runs, and nothing else, goes into beta's list. Without it, the node's whole file
replaced beta's every day and undid each board edit that waited there for a release.

Rewrites the staged file in place; prints how many live-only entries it kept. Stdlib only.
"""
import json
import os
import sys


def merge(live, staged, dropped=()):
    have = {t.get("id") for t in staged} | set(dropped)
    extra = [t for t in live if t.get("id") and t.get("id") not in have]
    return staged + extra, len(extra)


def merge_changes(live, staged, released, dropped=()):
    """(staged with the changes live made since released, how many). Where both changed the same field of an entry, staged wins."""
    live_by, base = ({t.get("id"): t for t in x} for x in (live, released))
    out, n = [], 0
    for mine in staged:
        tid = mine.get("id")
        theirs, was = live_by.get(tid), base.get(tid)
        if was is None or theirs == was:
            out.append(mine)
        elif theirs is None:                    # the node pruned it; an entry edited here since is kept
            if mine == was:
                n += 1
            else:
                out.append(mine)
        else:
            new = dict(mine)
            for k in {**was, **theirs}:
                if theirs.get(k) != was.get(k) and mine.get(k) == was.get(k):
                    if k in theirs:
                        new[k] = theirs[k]
                    else:
                        new.pop(k, None)
            n += new != mine
            out.append(new)
    have = {t.get("id") for t in staged} | set(base) | set(dropped)
    extra = [t for t in live if t.get("id") and t.get("id") not in have]
    return out + extra, n + len(extra)


def dropped_boards(staged_path):
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(staged_path)), "data", "employer_names.json"), encoding="utf-8") as f:
            return set(json.load(f)["boards"])
    except (OSError, ValueError, KeyError):
        return set()


def main(argv):
    if len(argv) not in (3, 4):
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
    gone = dropped_boards(argv[2])
    if len(argv) == 4:
        with open(argv[3], encoding="utf-8") as f:
            out, n = merge_changes(live, staged, json.load(f), gone)
    else:
        out, n = merge(live, staged, gone)
    if n:
        with open(argv[2], "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2, ensure_ascii=False)
            f.write("\n")
    print(f"targets.json: kept {n} " + ("change(s) the node made" if len(argv) == 4 else "live-only board(s) not yet in this release"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
