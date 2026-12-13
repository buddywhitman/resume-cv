#!/usr/bin/env python3
"""Release notes for the production promotion PR (docs/releasing.md). Stdlib only.

  release_notes.py next  --prev 1.4.2 < subjects     print the next version (SemVer from the commit subjects)
  release_notes.py draft --prev 1.4.2 [--date D] < subjects
                                                     print a publishable PR body, features first, then bug fixes
  release_notes.py apply --body body.md --json scraper/data/changelog.json --md CHANGELOG.md
                                                     fold a PR body into the changelog files (the app reads the JSON)

A subject is a squash-merge title: `feat(map): ...`, `fix: ...` (Conventional Commits), optionally
ending `(#123)`. Bump: always the next patch (a `!` or BREAKING CHANGE is flagged, not a major; --allow-minor and --allow-major,
the owner's approval, makes it one). Titles that are not conventional become "Improvements" (never a bug fix
or a feature by guess), and an agent rewrites the body before it merges (see the release-notes skill).
"""
import argparse
import datetime
import json
import re
import sys

SECTIONS = (("features", "Features"), ("fixes", "Bug fixes"), ("improvements", "Improvements"))
INTERNAL = ("Under the hood",)
_CONV = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^)]*)\))?(?P<bang>!)?:\s*(?P<text>.+)$", re.I)
_PR = re.compile(r"\s*\(#(\d+)\)\s*$")
_HEAD = re.compile(r"^#\s+(?:Employed\s+)?v?(\d+\.\d+\.\d+)\s*[—–:-]\s*(.+?)\s*$", re.M)
_BULLET = re.compile(r"^[-*]\s+(?:\*\*(?P<t>.+?)\*\*\s*(?:[—–:]\s*|-\s+)?(?P<d>.*)|(?P<plain>.+))$")
_INTERNAL_TYPES = {"docs", "chore", "ci", "test", "tests", "build", "refactor", "style", "deploy", "revert"}


def parse_version(v: str):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (v or "").strip())
    if not m:
        raise ValueError(f"not a version: {v!r}")
    return tuple(int(x) for x in m.groups())


def classify(subject: str):
    """(bucket, text, breaking) for one commit subject."""
    s = _PR.sub("", subject.strip())
    m = _CONV.match(s)
    if not m:
        return "improvements", s, "BREAKING CHANGE" in s
    t, text = m.group("type").lower(), m.group("text").strip()
    scope = (m.group("scope") or "").strip()
    if scope:
        text = f"{scope.capitalize()}: {text}"
    text = text[:1].upper() + text[1:]
    breaking = bool(m.group("bang")) or "BREAKING CHANGE" in s
    if t == "feat":
        return "features", text, breaking
    if t in ("fix", "bugfix", "hotfix"):
        return "fixes", text, breaking
    if t == "perf":
        return "improvements", text, breaking
    if t in _INTERNAL_TYPES:
        return "internal", text, breaking
    return "improvements", text, breaking


def bump(prev: str, subjects, allow_major: bool = False, allow_minor: bool = False) -> str:
    """Every release is the next PATCH (owner standing order, 2026-12-13, restated the same day):
    1.8.0 -> 1.8.1 -> 1.8.2. Work accumulates on beta and ships as infrequent patch releases, so the
    patch number is the one that is spent. A minor needs the owner's approval (`allow_minor`) and a
    major too, and only with a breaking title (`allow_major`); both are set only by a manual run of
    promote-beta.yml with the matching box ticked. A breaking title is flagged in the notes."""
    major, minor, patch = parse_version(prev)
    kinds = [classify(s) for s in subjects if s.strip()]
    if allow_major and any(b for _k, _t, b in kinds):
        return f"{major + 1}.0.0"
    if allow_minor:
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def draft(prev: str, subjects, date: str = "", allow_major: bool = False, allow_minor: bool = False) -> str:
    version = bump(prev, subjects, allow_major, allow_minor)
    buckets = {k: [] for k in ("features", "fixes", "improvements", "internal")}
    for s in subjects:
        if s.strip():
            k, text, _b = classify(s)
            if text not in buckets[k]:
                buckets[k].append(text)
    lead = (buckets["features"] or buckets["fixes"] or buckets["improvements"] or ["Maintenance release"])[0]
    out = [f"# Employed v{version} — {lead.rstrip('.')[:70]}", "",
           f"Released {date or datetime.date.today().isoformat()}. "
           f"{len(buckets['features'])} new feature(s), {len(buckets['fixes'])} bug fix(es).", ""]
    for key, title in SECTIONS:
        if buckets[key]:
            out += [f"## {title}", ""] + [f"- **{t}**" for t in buckets[key]] + [""]
    if buckets["internal"]:
        out += [f"## {INTERNAL[0]}", ""] + [f"- {t}" for t in buckets["internal"]] + [""]
    return "\n".join(out).rstrip() + "\n"


def parse_body(body: str, date: str = "") -> dict:
    """A promotion PR body -> one changelog entry. Raises ValueError with what is missing."""
    m = _HEAD.search(body or "")
    if not m:
        raise ValueError("the body needs a first heading like `# Employed v1.2.0 — Headline`")
    version, title = m.group(1), m.group(2)
    rest = body[m.end():]
    first = re.search(r"^##\s", rest, re.M)
    summary = re.sub(r"\s+", " ", (rest[:first.start()] if first else rest)).strip()
    entry = {"version": version, "date": date or datetime.date.today().isoformat(), "title": title, "summary": summary}
    heads = {name.lower(): key for key, name in SECTIONS}
    heads.update({n.lower(): "internal" for n in INTERNAL})
    parts = re.split(r"^##\s+(.+?)\s*$", rest, flags=re.M)
    for i in range(1, len(parts) - 1, 2):
        key = heads.get(parts[i].strip().lower())
        if not key:
            continue
        items = []
        for line in parts[i + 1].splitlines():
            b = _BULLET.match(line.strip())
            if not b:
                if items and line.startswith("  ") and line.strip():      # a wrapped bullet
                    items[-1]["d"] = (items[-1]["d"] + " " + line.strip()).strip()
                continue
            if b.group("plain"):
                items.append({"t": b.group("plain").strip(), "d": ""})
            else:
                items.append({"t": b.group("t").strip(), "d": b.group("d").strip()})
        entry[key] = items
    if not any(entry.get(k) for k in ("features", "fixes", "improvements", "internal")):
        raise ValueError("the body lists nothing under Features, Bug fixes or Improvements")
    return entry


def render_md(entry: dict) -> str:
    out = [f"## [{entry['version']}] - {entry['date']}", "", f"**{entry['title']}**", ""]
    if entry.get("summary"):
        out += [entry["summary"], ""]
    names = dict(SECTIONS)
    names["internal"] = INTERNAL[0]
    for key in ("features", "fixes", "improvements", "internal"):
        if entry.get(key):
            out += [f"### {names[key]}", ""]
            out += [f"- **{i['t']}**" + (f" — {i['d']}" if i["d"] else "") for i in entry[key]] + [""]
    return "\n".join(out)


def apply(body: str, json_path: str, md_path: str, date: str = "") -> dict:
    entry = parse_body(body, date)
    try:
        with open(json_path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {"schema": 1, "releases": []}
    rel = [r for r in data["releases"] if r["version"] != entry["version"]]
    if rel and parse_version(entry["version"]) <= parse_version(rel[0]["version"]):
        raise ValueError(f"v{entry['version']} is not newer than v{rel[0]['version']}")
    if any(r["version"] == entry["version"] for r in data["releases"]):
        entry["date"] = next(r["date"] for r in data["releases"] if r["version"] == entry["version"]) if not date else entry["date"]
    data["releases"] = [entry] + rel
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    head = ("# Changelog\n\nEvery production release, newest first. Generated from each promotion pull request "
            "(docs/releasing.md); edit the PR body, not this file.\n\n")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(head + "\n".join(render_md(r) for r in data["releases"]).rstrip() + "\n")
    return entry


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("next", "draft", "apply"))
    ap.add_argument("--prev", default="1.0.0")
    ap.add_argument("--date", default="")
    ap.add_argument("--body")
    ap.add_argument("--json")
    ap.add_argument("--md")
    ap.add_argument("--allow-major", action="store_true", help="owner-approved major bump")
    ap.add_argument("--allow-minor", action="store_true", help="owner-approved minor bump")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "apply":
            with open(a.body, encoding="utf-8") as f:
                e = apply(f.read(), a.json, a.md, a.date)
            print(f"v{e['version']}: {len(e.get('features', []))} features, {len(e.get('fixes', []))} fixes")
            return 0
        subjects = sys.stdin.read().splitlines()
        print(bump(a.prev, subjects, a.allow_major, a.allow_minor) if a.cmd == "next" else draft(a.prev, subjects, a.date, a.allow_major, a.allow_minor), end="" if a.cmd == "draft" else "\n")
        return 0
    except (ValueError, OSError) as e:
        print(f"release_notes: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
