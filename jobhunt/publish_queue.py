#!/usr/bin/env python3
"""Everything about refreshing the Apply Queue artifact that a script can do. Only the two Artifact calls (read the live head, publish) stay with the session.

    python jobhunt/publish_queue.py prepare [--events applied.json]   # init state, pull, fold in "I applied" clicks, rebuild the page
    python jobhunt/publish_queue.py guard <live-head.txt>             # exit 0 = publish, exit 3 = live page is newer or identical: do not publish
    python jobhunt/publish_queue.py stamp                             # the stamp this build carries

The page starts with `<!-- apply-queue state=<sha> at=<commit time> -->`: the head commit of `jobhunt-state` that the page was built from.
A run publishes only when its state commit is newer than the one stamped on the live page, so a slow or older run can never overwrite a newer page.
A live page with no stamp (built by older code) is always replaced. "Newer" is the state commit time; a tie with the same sha is a no-op.
No model calls, no network beyond git.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tracker  # noqa: E402

OUT = os.environ.get("QUEUE_OUT") or "/tmp/apply-queue.html"
STAMP = re.compile(r"<!--\s*apply-queue state=([0-9a-f]{7,40}) at=(\S+)\s*-->")


def git(*a):
    return subprocess.run(["git", "-C", tracker.STATE] + list(a), capture_output=True, text=True).stdout.strip()


def stamp():
    return {"sha": git("rev-parse", "--short=12", "HEAD"), "at": git("log", "-1", "--format=%cI")}


def prepare(events=None):
    tracker.init()
    subprocess.run(["git", "-C", tracker.STATE, "stash", "-q", "--include-untracked"], capture_output=True)   # generated files from an earlier build
    pull = subprocess.run(["git", "-C", tracker.STATE, "pull", "-q", "--rebase", "origin", "jobhunt-state"], capture_output=True, text=True)
    if pull.returncode != 0:
        return {"ok": False, "error": "could not pull jobhunt-state: " + pull.stderr[-200:]}
    import applied_sync
    if events and os.path.exists(events):
        applied_sync.load_events(events)
    moved = applied_sync.run()
    if moved["applied"] or moved["undone"]:
        tracker.sync("applied clicks: %s" % ", ".join(moved["applied"] + moved["undone"]))
    import queue_page
    built = queue_page.build()
    s = stamp()
    html = open(os.path.join(tracker.STATE, "queue.html"), encoding="utf-8").read()
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("<!-- apply-queue state=%s at=%s -->\n%s" % (s["sha"], s["at"], html))
    return {"ok": True, "file": OUT, "stamp": s, "ready": built["ready"], "applied_now": moved["applied"], "undone": moved["undone"]}


def guard(live_head):
    text = open(live_head, encoding="utf-8", errors="replace").read()
    m = STAMP.search(text)
    mine = stamp()
    if not m:
        return 0, "live page has no stamp: replace it"
    if m.group(1) == mine["sha"]:
        return 3, "live page was built from the same state commit (%s)" % mine["sha"]
    if dt.datetime.fromisoformat(m.group(2)) > dt.datetime.fromisoformat(mine["at"]):
        return 3, "live page is built from newer state (%s > %s)" % (m.group(2), mine["at"])
    return 0, "state %s is newer than live %s" % (mine["at"], m.group(2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "prepare":
        ev = sys.argv[sys.argv.index("--events") + 1] if "--events" in sys.argv else None
        print(json.dumps(prepare(ev)))
    elif cmd == "guard":
        code, why = guard(sys.argv[2])
        print(why)
        sys.exit(code)
    elif cmd == "stamp":
        print(json.dumps(stamp()))
    else:
        sys.exit(__doc__)
