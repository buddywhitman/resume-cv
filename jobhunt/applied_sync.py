#!/usr/bin/env python3
"""Turn "I applied" clicks on the Apply Queue artifact into tracker state.

    python jobhunt/applied_sync.py            # process .jobhunt-state/applied-inbox/*.json, then remove them
    python jobhunt/applied_sync.py --events marks.json   # same, from a JSON list read out of the Apply Queue's shared store (see below)

Where the clicks arrive: the page saves each click as a document in its own `applied` collection (artifact `db` capability), id = job id,
body {id, action, at, company, title}. The scout session lists that collection with the ArtifactData tool, writes the documents to a JSON list
and passes it to `--events`. (The older route, a click written to `applied-inbox/` through the viewer's GitHub connector, stopped working when
the GitHub MCP server was retired, so no click arrived for weeks. `applied-inbox/*.json` files are still honoured.)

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


def load_events(path):
    """Write each event of a JSON list into applied-inbox/ so run() handles it exactly like a click file."""
    with open(path, encoding="utf-8") as f:
        events = json.load(f)
    os.makedirs(inbox_dir(), exist_ok=True)
    for e in events:
        if not isinstance(e, dict) or not e.get("id") or e.get("action") not in ("applied", "undo"):
            continue
        at = str(e.get("at") or tracker.NOW())
        fn = "%s-%s-%s.json" % (at.replace(":", "-").replace(".", "-"), e["id"], e["action"])
        with open(os.path.join(inbox_dir(), fn), "w", encoding="utf-8") as f:
            json.dump({k: e.get(k) for k in ("id", "action", "at", "company", "title")}, f)


if __name__ == "__main__":
    tracker.init()
    if len(sys.argv) > 2 and sys.argv[1] == "--events":
        load_events(sys.argv[2])
    print(json.dumps(run()))
