#!/usr/bin/env python3
"""Named contacts for a packet, read from files the packet already holds. No model calls, no network, no guessing.

    python jobhunt/contacts.py            # summary over every packet
    python jobhunt/contacts.py <id>       # one packet as JSON

Sources, in order of trust:
  research.md  the sections headed "Named contacts" or "People": one bullet per person, `Name: role. Source: url`.
  outreach*.md the drafted note for each person, found by their name in a bold heading.
Emails are only ever copied from text that already contains the address (a person's published address, a jobs@ inbox);
an address is attached to a person only when it sits in that person's own bullet. Nothing is derived from a name or a domain.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tracker  # noqa: E402

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
OWN = {"pulkit.talks@gmail.com"}
SECTION = re.compile(r"^##\s+(named contacts|people)\b", re.I)
URL = re.compile(r"https?://[^\s)\]>,;]+|(?<![\w/@.])(?:[\w-]+\.)+(?:com|ai|io|org|net|in|dev|co|me|app)(?:/[^\s)\]>,;]*)?")
NOT_PERSON = re.compile(r"^(also|note|verify|order|source|do not|none|no |an? |the )", re.I)


def _clean_emails(text):
    return sorted({e.lower().rstrip(".") for e in EMAIL.findall(text)} - OWN)


def _sources(text):
    out = []
    for u in URL.findall(text):
        u = u.rstrip(".")
        if "@" in u or u.lower().endswith((".md", ".json")):
            continue
        out.append(u if u.startswith("http") else "https://" + u)
    return list(dict.fromkeys(out))


def research_contacts(path):
    if not os.path.exists(path):
        return []
    people, active = [], False
    for line in open(path, encoding="utf-8").read().splitlines():
        if line.startswith("## "):
            active = bool(SECTION.match(line))
            continue
        m = re.match(r"^\s*[-*]\s+\**([^:*\n]{3,60}?)\**\s*[:,(]\s*(.*)$", line) if active else None
        if not m or NOT_PERSON.match(m.group(1)) or len(m.group(1).split()) > 5 or not m.group(1)[0].isupper():
            continue
        name, rest = re.sub(r"\s*\(.*?\)\s*$", "", m.group(1)).strip(), m.group(2)
        parts = re.split(r"\s+Sources?:\s*", rest, maxsplit=1, flags=re.I)
        role, src = parts[0], (parts[1] if len(parts) > 1 else "")
        people.append({"name": name, "role": role.strip().rstrip(".")[:240], "sources": _sources(src or rest),
                       "source_text": (src or "").strip()[:200], "emails": _clean_emails(line),
                       "hiring_contact": not re.search(r"not a hiring contact|\ba user\b|unverified|unmatched", rest, re.I)})
    seen, out = set(), []
    for p in people:
        if p["name"].lower() not in seen:
            seen.add(p["name"].lower())
            out.append(p)
    return out


def drafts(d):
    """name -> drafted note, from bold headings in outreach*.md"""
    notes = {}
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not re.match(r"^outreach.*\.md$", f):
            continue
        text = open(os.path.join(d, f), encoding="utf-8").read()
        for m in re.finditer(r"\*\*([^*\n]{3,70})\*\*[^\n]*\n+([^\n#*][^\n]{40,400})", text):
            name = re.split(r"[,(/]", m.group(1))[0].strip()
            if "<" in m.group(2) or not name[:1].isupper():
                continue
            notes[name.lower()] = m.group(2).strip()
    return notes


def packet(jid):
    d = os.path.join(tracker.APPS, jid)
    people = research_contacts(os.path.join(d, "research.md"))
    notes = drafts(d)
    for p in people:
        p["note"] = notes.get(p["name"].lower()) or next((v for k, v in notes.items() if k.split()[0] == p["name"].lower().split()[0] and k.split()[-1] == p["name"].lower().split()[-1]), "")
    text = "".join(open(os.path.join(d, f), encoding="utf-8").read() for f in sorted(os.listdir(d)) if f == "research.md" or re.match(r"^outreach.*\.md$", f)) if os.path.isdir(d) else ""
    attached = {e for p in people for e in p["emails"]}
    return {"people": people, "other_emails": [e for e in _clean_emails(text) if e not in attached],
            "placeholders": "<first name>" in text}


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(packet(sys.argv[1]), indent=1, ensure_ascii=False))
    else:
        n = {"packets": 0, "with_people": 0, "people": 0, "with_email": 0, "placeholders_only": 0}
        for j in tracker.all_jobs():
            if not os.path.isdir(os.path.join(tracker.APPS, j["id"])):
                continue
            c = packet(j["id"])
            n["packets"] += 1
            n["with_people"] += bool(c["people"])
            n["people"] += len(c["people"])
            n["with_email"] += bool(c["other_emails"] or any(p["emails"] for p in c["people"]))
            n["placeholders_only"] += bool(c["placeholders"] and not c["people"])
        print(json.dumps(n))
