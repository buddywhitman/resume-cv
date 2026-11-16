#!/usr/bin/env python3
"""Find the people who do a specific line of work, from public commit history. No API, no model calls: a blobless,
date-limited clone of a public repository (a few seconds) and `git log` on the paths that matter.

    python jobhunt/people.py repo vllm-project/vllm --path vllm/v1/core/sched [--since 2026-03-01] [--domain inferact.ai] [--top 15]
    python jobhunt/people.py company "Inferact"            # every repo listed for that company in targets.yaml (github: [...])
    python jobhunt/people.py proof                         # the maintainers of the code the candidate's own contributions touch

Each person comes with what they actually worked on (their most recent commit subjects in that path), how much, how recently,
their employer when the commit address is a company domain, and their GitHub profile when the address reveals the login.
Personal addresses are never written out; a company address is shown because the person published it on their own commits.
Output is JSON on stdout and a readable file under .jobhunt-state/people/.
"""
import argparse
import collections
import datetime as dt
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402
import tracker  # noqa: E402

CACHE = os.path.join(os.environ.get("JOBHUNT_CACHE") or os.path.join(os.path.expanduser("~"), ".cache", "jobhunt-people"))
PERSONAL = re.compile(r"@(gmail|googlemail|outlook|hotmail|live|yahoo|icloud|me|proton|protonmail|pm|qq|163|126|foxmail|hey|fastmail|duck|gmx|mail|yandex)\.", re.I)
BOTS = re.compile(r"\[bot\]|dependabot|github-actions|renovate|pre-commit|mergify|copybara", re.I)
# The candidate's own contributions: the code paths each one touches, so their maintainers can be found.
PROOF = [
    {"proof": "oss.01 FlowPrefill (vLLM v1 scheduler, PR #44794)", "repo": "vllm-project/vllm", "paths": ["vllm/v1/core/sched", "vllm/v1/engine"]},
    {"proof": "oss.02 P-EAGLE and oss.03 DSpark (SGLang speculative decoding)", "repo": "sgl-project/sglang", "paths": ["python/sglang/srt/speculative"]},
    {"proof": "oss.04 MoE and prefill/decode disaggregation (Microsoft Vidur, PR #80)", "repo": "microsoft/vidur", "paths": ["vidur"]},
    {"proof": "exp-fettle voice agent (LiveKit Agents, SIP)", "repo": "livekit/agents", "paths": ["livekit-agents/livekit/agents/voice", "livekit-plugins"]},
]


def clone(repo, since):
    os.makedirs(CACHE, exist_ok=True)
    d = os.path.join(CACHE, repo.replace("/", "__") + ".git")
    if os.path.isdir(d):
        subprocess.run(["git", "-C", d, "fetch", "-q", "--shallow-since=" + since, "origin", "+HEAD:refs/heads/_head"], capture_output=True, timeout=300)
        return d
    r = subprocess.run(["git", "clone", "-q", "--bare", "--filter=blob:none", "--shallow-since=" + since, "https://github.com/%s" % repo, d],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise SystemExit("could not read %s: %s" % (repo, (r.stderr or "")[-200:]))
    return d


def contributors(repo, paths=(), since=None, domain=None, match=None, top=15):
    since = since or (dt.date.today() - dt.timedelta(days=270)).isoformat()
    d = clone(repo, since)
    ref = "refs/heads/_head" if subprocess.run(["git", "-C", d, "rev-parse", "-q", "--verify", "refs/heads/_head"], capture_output=True).returncode == 0 else "HEAD"
    cmd = ["git", "-C", d, "log", ref, "--since=" + since, "--no-merges", "--format=%an\t%ae\t%as\t%s", "--"] + list(paths)
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=300).stdout
    people = collections.OrderedDict()
    for line in out.splitlines():
        try:
            name, email, date, subj = line.split("\t", 3)
        except ValueError:
            continue
        if BOTS.search(name) or BOTS.search(email):
            continue
        m = re.match(r"(?:\d+\+)?([\w-]+)@users\.noreply\.github\.com", email)
        key = (m.group(1).lower() if m else None) or name.lower()
        p = people.setdefault(key, {"name": name, "github": None, "employer_domain": None, "work_email": None, "commits": 0, "last": date, "recent_work": []})
        if m:
            p["github"] = "https://github.com/" + m.group(1)
        elif not PERSONAL.search(email) and "@" in email:
            p["employer_domain"] = email.split("@", 1)[1].lower()
            p["work_email"] = email
        p["commits"] += 1
        p["last"] = max(p["last"], date)
        if len(p["recent_work"]) < 4:
            p["recent_work"].append(re.sub(r"\s*\(#\d+\)\s*$", "", subj)[:110])
    rows = list(people.values())
    if domain:
        rows = [r for r in rows if (r["employer_domain"] or "").endswith(domain.lower())]
    if match:
        rx = re.compile(match, re.I)
        rows = [r for r in rows if rx.search(r["name"] + " " + (r["employer_domain"] or "") + " " + (r["github"] or ""))]
    rows.sort(key=lambda r: (-r["commits"], r["last"]), reverse=False)
    return rows[:top]


def write(title, rows, slug):
    d = os.path.join(tracker.STATE, "people")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, re.sub(r"[^a-z0-9]+", "-", slug.lower()).strip("-") + ".md")
    lines = ["# %s" % title, "From public commit history, %s. A person's recent commit subjects are the line of work to open a message with." % dt.date.today().isoformat(), ""]
    for r in rows:
        who = r["name"] + (" · " + r["employer_domain"] if r["employer_domain"] else "") + (" · " + r["github"] if r["github"] else "")
        lines.append("- **%s**: %d commits here, last %s%s" % (who, r["commits"], r["last"], (" · " + r["work_email"]) if r["work_email"] else ""))
        lines += ["  - " + w for w in r["recent_work"]]
    open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return p


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("repo"); p.add_argument("repo"); p.add_argument("--path", action="append", default=[]); p.add_argument("--since")
    p.add_argument("--domain"); p.add_argument("--match"); p.add_argument("--top", type=int, default=15)
    p = sub.add_parser("company"); p.add_argument("name"); p.add_argument("--since"); p.add_argument("--top", type=int, default=12)
    p = sub.add_parser("proof"); p.add_argument("--since"); p.add_argument("--top", type=int, default=10)
    a = ap.parse_args()
    if a.cmd == "repo":
        rows = contributors(a.repo, a.path, a.since, a.domain, a.match, a.top)
        f = write("%s %s" % (a.repo, " ".join(a.path)), rows, a.repo + "-" + "-".join(a.path)[:40])
        print(json.dumps({"repo": a.repo, "people": rows, "file": os.path.relpath(f, kb.ROOT)}, ensure_ascii=False))
    elif a.cmd == "company":
        t = tracker.match_target(a.name) or {}
        repos = t.get("github") or []
        if not repos:
            return print(json.dumps({"company": a.name, "error": "no `github: [owner/repo, ...]` listed for this company in jobhunt/targets.yaml; add the repositories its engineers commit to"}))
        out = []
        for spec in repos:
            repo, _, path = spec.partition(":")
            rows = contributors(repo, [path] if path else [], a.since, t.get("email_domain"), None, a.top)
            out.append({"repo": spec, "people": rows, "file": os.path.relpath(write("%s: %s" % (a.name, spec), rows, a.name + "-" + repo), kb.ROOT)})
        print(json.dumps({"company": a.name, "sources": out}, ensure_ascii=False))
    else:
        out = []
        for src in PROOF:
            try:
                rows = contributors(src["repo"], src["paths"], a.since, None, None, a.top)
            except SystemExit as e:
                out.append({"proof": src["proof"], "error": str(e)[:120]})
                continue
            out.append({"proof": src["proof"], "repo": src["repo"], "file": os.path.relpath(write("Maintainers near: " + src["proof"], rows, "proof-" + src["repo"]), kb.ROOT),
                        "employers": collections.Counter(r["employer_domain"] for r in rows if r["employer_domain"]).most_common(6),
                        "top": [(r["name"], r["employer_domain"], r["commits"], r["recent_work"][:1]) for r in rows[:6]]})
        print(json.dumps({"proof_sources": out}, ensure_ascii=False))


if __name__ == "__main__":
    main()
