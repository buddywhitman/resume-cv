#!/usr/bin/env python3
"""Turn "I applied" clicks on the Apply Queue artifact into tracker state.

    python jobhunt/applied_sync.py            # process .jobhunt-state/applied-inbox/*.json, then remove them

The artifact writes one small JSON file per click to `applied-inbox/` on the `jobhunt-state` branch (through the viewer's GitHub connector):
    {"id": "<job id>", "action": "applied" | "undo", "at": "<ISO time>", "company": "...", "title": "..."}
Files are applied in time order. "applied" moves the role to status=applied and starts its follow-up state:
    gmail_tracking=True      the inbox routine now watches the mailbox for replies to it
    referral_outreach        "pending" when the packet has outreach messages that are not sent yet, "none" when it has none, "sent" once outreach_sent is set
"undo" returns an applied role (no later stage reached) to tailored. Applied roles drop out of the next queue page's "To apply" list.
Run by `run.py scout`, and safe to run on its own: it is idempotent and ignores unknown ids.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tracker  # noqa: E402

LATER = ("acknowledged", "assessment", "interview", "offer", "rejected", "ghosted")


def inbox_dir():
    return os.path.join(tracker.STATE, "applied-inbox")


def run():
    d = inbox_dir()
    out = {"applied": [], "undone": [], "ignored": []}
    if not os.path.isdir(d):
        return out
    events = []
    for fn in sorted(os.listdir(d)):
        p = os.path.join(d, fn)
        if not fn.endswith(".json"):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                e = json.load(f)
            e["_path"] = p
            events.append(e)
        except (OSError, ValueError):
            out["ignored"].append(fn)
    events.sort(key=lambda e: str(e.get("at") or ""))
    for e in events:
        jid, action = str(e.get("id") or ""), e.get("action")
        if not os.path.exists(tracker.path(jid)) or action not in ("applied", "undo"):
            out["ignored"].append(jid or e["_path"])
            os.remove(e["_path"])
            continue
        j = tracker.load(jid)
        if action == "applied" and j.get("status") not in LATER + ("applied",):
            j.setdefault("history", []).append({"at": tracker.NOW(), "from": j.get("status"), "to": "applied"})
            j["status"] = "applied"
            j["applied_at"] = e.get("at") or tracker.NOW()
            j["gmail_tracking"] = True
            has_outreach = os.path.exists(os.path.join(tracker.APPS, jid, "outreach.md"))
            j["referral_outreach"] = "sent" if j.get("outreach_sent") else ("pending" if has_outreach else "none")
            tracker.save(j)
            out["applied"].append(jid)
        elif action == "undo" and j.get("status") == "applied":
            j.setdefault("history", []).append({"at": tracker.NOW(), "from": "applied", "to": "tailored"})
            j["status"] = "tailored"
            for k in ("applied_at", "gmail_tracking", "referral_outreach"):
                j.pop(k, None)
            tracker.save(j)
            out["undone"].append(jid)
        os.remove(e["_path"])
    return out


if __name__ == "__main__":
    tracker.init()
    print(json.dumps(run()))
