#!/usr/bin/env python3
"""Reconstruct the changelog before v1.0.0 from the git history, one entry per ISO week.

    python3 scripts/release/backfill_changelog.py --repo . --json scraper/data/changelog.json --md CHANGELOG.md

Reads the first-parent commits that touched scraper/ (the product), buckets them by ISO week, classifies each
subject with release_notes.classify, and keeps the most informative lines per bucket (features first, then
fixes). Versions are 0.1.0, 0.2.0, ... in date order, all below 1.0.0. Re-running replaces the 0.x entries and
leaves 1.x untouched. The text is the commit subjects, cleaned, not marketing copy: this is a record of shipping
pace, not release notes written at the time.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
import release_notes as rn  # noqa: E402

CAP = {"features": 8, "fixes": 8, "improvements": 5}
NOISE = re.compile(r"^(merge |revert|wip|bump|update (readme|docs))|blog post|^content", re.I)


def commits(repo, until):
    out = subprocess.run(["git", "-C", repo, "log", "origin/main", "--first-parent", "--reverse",
                          "--format=%ad|%s", "--date=short", f"--until={until}", "--", "scraper/"],
                         capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        d, _, s = line.partition("|")
        if d and s and not NOISE.search(s):
            yield dt.date.fromisoformat(d), s


def score(t):
    n = len(t)
    return (0 if n < 25 else 1 if n <= 120 else 0, min(n, 100))


def clean(t):
    t = re.sub(r"\s*\((?:#\d+[^)]*)\)", "", t)            # (#78 item 4), (#123)
    return re.sub(r"\s+", " ", t).strip()


def short(t, n=70):
    if len(t) <= n:
        return t
    return t[:n].rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"


def pick(items, cap):
    seen, out = set(), []
    for t in sorted((clean(x) for x in items), key=score, reverse=True):
        k = re.sub(r"\W+", " ", t.lower())[:40]
        if k in seen:
            continue
        seen.add(k)
        out.append(t[:140].rstrip(" .,;:"))
        if len(out) == cap:
            break
    return out


def build(repo, until):
    weeks = {}
    for d, s in commits(repo, until):
        weeks.setdefault(d.isocalendar()[:2], []).append((d, s))
    entries = []
    for i, key in enumerate(sorted(weeks), 1):
        rows = weeks[key]
        buckets = {"features": [], "fixes": [], "improvements": [], "internal": []}
        for _, s in rows:
            b, text, _ = rn.classify(s)
            buckets[b].append(text)
        feats, fixes, imps = (pick(buckets[k], CAP[k]) for k in ("features", "fixes", "improvements"))
        if not (feats or fixes or imps):
            continue
        lead = (feats or fixes or imps)[0]
        lead = lead.split(": ", 1)[-1]
        e = {"version": f"0.{i}.0", "date": max(d for d, _ in rows).isoformat(),
             "title": short(lead[:1].upper() + lead[1:]),
             "summary": f"{len(rows)} changes shipped this week ({len(buckets['features'])} features, "
                        f"{len(buckets['fixes'])} fixes). Reconstructed from the commit history.",
             "features": [{"t": t, "d": ""} for t in feats], "fixes": [{"t": t, "d": ""} for t in fixes],
             "improvements": [{"t": t, "d": ""} for t in imps], "internal": []}
        entries.append({k: v for k, v in e.items() if v or k in ("version", "date", "title", "summary")})
    return entries


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", required=True)
    ap.add_argument("--md", required=True)
    ap.add_argument("--until", default="2026-12-08")
    a = ap.parse_args()
    data = json.load(open(a.json, encoding="utf-8"))
    keep = [r for r in data["releases"] if not r["version"].startswith("0.")]
    old = build(a.repo, a.until)
    for r in keep:
        if r["version"] == "1.0.0":
            r["summary"] = ("Employed by Guaq AI is live at jobs.guaqai.me. Every release since the first commit of the "
                            "product (July 2026) is listed below, reconstructed from the git history, newest first.")
    data["releases"] = keep + list(reversed(old))
    json.dump(data, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(a.json, "a").write("\n")
    head = ("# Changelog\n\nEvery production release, newest first. Generated from each promotion pull request "
            "(docs/releasing.md); edit the PR body, not this file. Versions before 1.0.0 are weekly roll-ups "
            "reconstructed from the git history (scripts/release/backfill_changelog.py).\n\n")
    open(a.md, "w", encoding="utf-8").write(head + "\n".join(rn.render_md(r) for r in data["releases"]).rstrip() + "\n")
    print(f"{len(old)} historical releases, {len(data['releases'])} total")


if __name__ == "__main__":
    main()
