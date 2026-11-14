#!/usr/bin/env python3
"""One command for everything that needs no judgment. A routine runs this once and reads one short JSON summary,
so the model spends tokens only on what a script cannot do (web search, research, outreach).

    python jobhunt/run.py scout [--packets 25] [--no-sync]
    python jobhunt/run.py status                      # the queue in ~15 lines, for a report

scout, in order:
  1. state: check out and update the jobhunt-state branch
  2. pasted links: URLs under "## To add" in .jobhunt-state/inbox.md → intake → moved under "## Done"
  3. feed: Employed's API when a key is present (incremental since the last pull); otherwise the direct board
     readers (targets, then one rotating slice of the catalogue). Targets Employed does not cover are read directly either way
  4. eligibility for anything still undecided (reads postings over HTTP)
  5. mass packets (résumé + answers + gate) for eligible mass-tier roles
  6. sync state
It also works with no network judgment at all in GitHub Actions (.github/workflows/jobhunt-scout.yml): zero model tokens.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402
import tracker  # noqa: E402

PY = sys.executable
HERE = kb.HERE


def sh(args, timeout=1500):
    r = subprocess.run([PY] + args, capture_output=True, text=True, timeout=timeout, cwd=kb.ROOT)
    line = next((l for l in reversed((r.stdout or "").strip().splitlines()) if l.startswith("{")), None)
    try:
        return json.loads(line) if line else {"error": (r.stderr or r.stdout)[-300:]}
    except ValueError:
        return {"error": (r.stderr or r.stdout)[-300:]}


def inbox_urls():
    p = os.path.join(tracker.STATE, "inbox.md")
    if not os.path.exists(p):
        return [], None
    text = open(p, encoding="utf-8").read()
    m = re.search(r"(?s)## To add\s*\n(.*?)(?=\n## |\Z)", text)
    urls = re.findall(r"https?://[^\s<>\"')\]]+", m.group(1)) if m else []
    if urls:
        stamp = dt.date.today().isoformat()
        text = text.replace(m.group(1), "\n")
        text = text.rstrip("\n") + "\n" + "\n".join("- %s (queued %s)" % (u, stamp) for u in urls) + "\n" if "## Done" in text else text + "\n## Done\n" + "\n".join("- %s (queued %s)" % (u, stamp) for u in urls) + "\n"
        open(p, "w", encoding="utf-8").write(text)
    return urls, p


def status():
    jobs = tracker.all_jobs()
    by = {}
    for j in jobs:
        by[j.get("status")] = by.get(j.get("status"), 0) + 1
    today = dt.date.today()
    due = sorted([(j["deadline"], j.get("company"), j.get("title"), j["id"], j.get("status")) for j in jobs
                  if j.get("deadline") and j.get("status") not in ("applied", "skipped", "closed") and str(j["deadline"]) >= today.isoformat()])[:5]
    ready_deep = [(j["id"], j.get("company"), j.get("title")[:50]) for j in jobs if j.get("tier") == "deep" and j.get("status") == "scored"]
    ready_deep.sort()
    return {"by_status": by, "packets_ready": by.get("tailored", 0), "deep_waiting_for_research": len(ready_deep), "deep_top": ready_deep[:6],
            "deadlines": [list(d) for d in due],
            "needs_stage": sorted({j.get("company") for j in jobs if j.get("status") == "needs_check" and "stage" in ((j.get("elig") or {}).get("needs") or [])})[:12],
            "held": [(j["id"], j.get("company"), str(j.get("hold_reason"))[:70]) for j in jobs if j.get("status") == "held"][:6]}


def scout(packets, do_sync):
    t0 = time.time()
    out = {}
    tracker.init()
    tracker._g("pull", "-q", "--rebase", "origin", "jobhunt-state")
    urls, _ = inbox_urls()
    if urls:
        r = tracker.intake(urls, "manual")
        out["pasted_links"] = {"urls": len(urls), "added": len(r["added"]), "not_eligible": [x[4:6] + x[-1:] for x in r["not_eligible"]][:5], "unreadable": r["unreadable"][:3]}
    import employed
    if employed.available():
        out["employed"] = employed.pull()
        out["targets"] = sh([os.path.join(HERE, "discover.py"), "--targets"])          # read_company() uses Employed where it covers a target
    else:
        out["employed"] = "no API key: direct board readers used"
        out["targets"] = sh([os.path.join(HERE, "discover.py"), "--targets"])
        out["catalogue_slice"] = sh([os.path.join(HERE, "discover.py"), "--sweep", "greenhouse,ashby,lever", "--limit", "200", "--rotate"])
    for k in ("targets", "catalogue_slice"):
        if isinstance(out.get(k), dict):
            out[k] = {kk: vv for kk, vv in out[k].items() if kk in ("companies", "boards_read", "new_queued", "error")}
    chk = tracker.check_pending(200)
    chk["capped"] = tracker.apply_caps()
    tracker.prune()
    out["eligibility"] = {k: chk[k] for k in ("checked", "ok", "stretch", "watch", "no", "unknown", "unreadable")}
    cap = packets
    todo = sorted([j for j in tracker.all_jobs() if j.get("status") == "scored" and j.get("tier") == "mass"], key=lambda j: -(j.get("score") or 0))[:cap]
    passed = held = 0
    for j in todo:
        try:
            ok = tracker.packet(j["id"])
        except Exception as e:
            tracker.set_fields(j["id"], ["status=held", "hold_reason=packet crashed: %s" % str(e)[:80]])
            ok = False
        passed += bool(ok)
        held += not ok
    out["mass_packets"] = {"attempted": len(todo), "passed": passed, "held_or_rejected": held}
    out["queue"] = status()
    out["seconds"] = round(time.time() - t0)
    if do_sync:
        try:
            tracker.sync("scout (script): %d packets, %d checked" % (passed, chk["checked"]))
            out["state"] = "synced"
        except SystemExit as e:
            out["state"] = "NOT synced: %s" % str(e)[:120]
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["scout", "status"])
    ap.add_argument("--packets", type=int, default=25)
    ap.add_argument("--no-sync", action="store_true")
    a = ap.parse_args()
    if a.cmd == "status":
        tracker.init()
        print(json.dumps(status(), ensure_ascii=False))
    else:
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):                 # the helpers print per-role lines; the caller only needs the summary
            res = scout(a.packets, not a.no_sync)
        print(json.dumps(res, ensure_ascii=False))
