#!/usr/bin/env python3
"""Mirror job-hunt packets into the repository's own folders, and keep the agent handoff current.

    python jobhunt/vault_export.py            # write files only
    python jobhunt/vault_export.py --push     # also commit and push them (branch from config.yaml -> vault.branch)

Why: the state branch (`jobhunt-state`) is the machine's working store; the owner and local agents look in the main tree.
This copies every live packet to `personal/<category>/<company>/<role>-<id>/`, writes one dossier per company under
`career-kb/companies/`, and regenerates `.agents/handoff/STATE.md` so any agent can resume from files alone.

Live packet = status tailored, held, applied or later. Skipped, closed and overflow roles are not exported; a role that
closes later keeps its folder, marked closed in its README (history is worth more than a tidy tree).
No model calls; safe to run on every routine.
"""
import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, ".jobhunt-state")
PERSONAL = os.path.join(ROOT, "personal")
COMPANIES = os.path.join(ROOT, "career-kb", "companies")
HANDOFF = os.path.join(ROOT, ".agents", "handoff")

LIVE = {"tailored", "held", "applied", "acknowledged", "assessment", "interview", "offer", "rejected"}
COPY = ["resume.pdf", "resume.txt", "answers.json", "answers_custom.json", "research.md", "outreach.md",
        "overrides.yaml", "questions.json", "report.json", "jd.md"]
# Hand-written packet files: one-page notes, cover letters, CVs/notes as PDFs, extra outreach rounds.
COPY_GLOB = re.compile(r"^(note_.*\.md|cover-letter.*\.(md|txt)|Pulkit_Kumar_.*\.(pdf|docx)|outreach-.+\.md)$")
COPY += ["form-answers.json"]
# The state branch keeps the tools' own file names; the mirror under personal/ uses names a person can read at a glance.
HUMAN = {"resume.txt": "resume-text-as-an-ats-reads-it.txt", "answers.json": "identity-and-availability-answers.json",
         "answers_custom.json": "written-answers-drafted-for-this-role.json", "form-answers.json": "form-answers.json",
         "research.md": "company-and-team-research.md", "outreach.md": "outreach-messages-and-send-order.md",
         "overrides.yaml": "resume-tailoring-choices.yaml", "questions.json": "application-form-questions.json",
         "report.json": "tailoring-report.json", "jd.md": "job-posting.md",
         # a hand-written update file must not overwrite the mirror of outreach.md, which already takes this name
         "outreach-messages-and-send-order.md": "outreach-update-after-replies.md"}


def human_name(name, j):
    if name == "resume.pdf":                              # the file the owner uploads: say whose, for which company and role
        return "Pulkit_Kumar_Resume_%s_%s.pdf" % (slug(j["company"], 24).replace("-", "_").title(), slug(j["title"], 36).replace("-", "_").title())
    m = re.match(r"^note_(.*)\.md$", name)
    if m:
        return "one-page-note-%s.md" % m.group(1).replace("_", "-")
    return HUMAN.get(name, name)
# Track -> personal/<category>. An existing personal/*/<company> folder always wins (the owner's own filing).
CATEGORY = {"ml-infra": "ai", "ai-eng": "ai", "ml-eng": "ai", "forward-deployed": "ai", "research": "research-govt",
            "quant-research": "finance", "embedded": "embedded", "vlsi-fpga": "hardware", "platform": "platforms",
            "backend": "software", "full-stack": "software", "founding-eng": "software"}


def slug(text, n=48):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s[:n].rstrip("-") or "unknown"


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def existing_company_dirs():
    found = {}
    for cat in sorted(os.listdir(PERSONAL)):
        p = os.path.join(PERSONAL, cat)
        if os.path.isdir(p) and not cat.startswith("."):
            for co in os.listdir(p):
                if os.path.isdir(os.path.join(p, co)):
                    found.setdefault(co.lower(), []).append(cat)
    return found


def company_dir(job, known):
    """Track's category first; reuse the owner's folder elsewhere only when the company has exactly one."""
    s = slug(job["company"], 40)
    want = CATEGORY.get(job.get("track") or "", "software")
    for key in (s, s.replace("-", ""), s.split("-")[0]):
        cats = known.get(key)
        if cats:
            if want in cats:
                return os.path.join(want, key)
            if len(cats) == 1:
                return os.path.join(cats[0], key)
    return os.path.join(want, s)


def same(a, b):
    if not os.path.exists(b) or os.path.getsize(a) != os.path.getsize(b):
        return False
    with open(a, "rb") as fa, open(b, "rb") as fb:
        return fa.read() == fb.read()


def write_if_changed(path, text):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return True


def role_readme(j):
    e = j.get("elig") or {}
    lines = [f"# {j['company']} · {j['title']}", "",
             f"- Posting: {j.get('url', '')}",
             f"- Location: {j.get('location', '')} ({j.get('work_mode') or j.get('location_scope') or ''})",
             f"- Status: **{j.get('status')}** · tier {j.get('tier')} · score {j.get('score')} · eligibility {e.get('verdict')}"
             + (f" · **deadline {j['deadline']}**" if j.get("deadline") else ""),
             f"- Deep prepared: {'yes' if j.get('deep_ready') else 'no'}" + (f" · contacts: {j['contacts']}" if j.get("contacts") else ""),
             f"- Tracker id: `{j['id']}` (state branch `jobhunt-state`, `applications/{j['id']}/`)"]
    if j.get("note"):
        lines.append(f"- Note: {j['note']}")
    if j.get("hold_reason"):
        lines.append(f"- Hold: {j['hold_reason']}")
    if e.get("reasons"):
        lines.append("- Eligibility reasons: " + "; ".join(e["reasons"]))
    lines += ["", "## What is in this folder",
              "- `Pulkit_Kumar_Resume_*.pdf`: the résumé to upload for this role.",
              "- `form-answers.json`: every question the application form asks, with the answer to give (ready / review / hold).",
              "- `written-answers-drafted-for-this-role.json`: longer answers written for this role (deep tier).",
              "- `identity-and-availability-answers.json`: name, phone (+919003037804), links, start dates, work authorisation.",
              "- `company-and-team-research.md`, `outreach-messages-and-send-order.md`, `one-page-note-*.md`: research, the messages to send and in what order (deep tier).",
              "- `resume-tailoring-choices.yaml`, `tailoring-report.json`, `resume-text-as-an-ats-reads-it.txt`: how the résumé was built and how an ATS reads it.",
              "- `job-posting.md`, `application-form-questions.json`: the posting and its form as read."]
    return "\n".join(lines) + "\n"


def rank(j):
    return (j.get("deadline") or "9999", 0 if j.get("tier") == "deep" else 1, -(j.get("score") or 0))


def role_dirnames(jobs):
    """job id -> folder name: the role title as a slug; a short id is appended only when two roles of one company share a title."""
    groups = {}
    for j in jobs:
        groups.setdefault((j["company"].lower(), slug(j["title"])), []).append(j["id"])
    names = {}
    for (co, sl), ids in groups.items():
        for n, i in enumerate(sorted(ids)):
            names[i] = sl if n == 0 else "%s-%s" % (sl, i[:6])
    return names


def export():
    jobs = [load_json(os.path.join(STATE, "jobs", f)) for f in os.listdir(os.path.join(STATE, "jobs")) if f.endswith(".json")]
    jobs = [j for j in jobs if j]
    stages = load_json(os.path.join(STATE, "companies.json"), {}) or {}
    known = existing_company_dirs()
    live = sorted([j for j in jobs if j.get("status") in LIVE], key=rank)
    changed, by_company, chosen = 0, {}, {}
    dirnames = role_dirnames(jobs)
    for j in sorted(jobs, key=rank):
        src = os.path.join(STATE, j.get("packet") or f"applications/{j['id']}")
        cdir = chosen.get(j["company"].lower()) or company_dir(j, known)
        dest = os.path.join(PERSONAL, cdir, dirnames[j["id"]])
        old = os.path.join(PERSONAL, cdir, f"{slug(j['title'])}-{j['id']}")      # earlier naming: title-slug plus the full tracker id
        if os.path.isdir(old) and old != dest:
            if os.path.isdir(dest):
                shutil.rmtree(old)
            else:
                shutil.move(old, dest)
            changed += 1
        if j.get("status") not in LIVE:
            # Not live: keep an existing folder (history) but refresh its README so it says why; never create one.
            if os.path.isdir(dest):
                changed += write_if_changed(os.path.join(dest, "README.md"), role_readme(j))
            continue
        chosen.setdefault(j["company"].lower(), cdir)
        if os.path.isdir(src):
            for name in sorted(os.listdir(src)):
                if name in COPY or COPY_GLOB.match(name):
                    os.makedirs(dest, exist_ok=True)
                    hn = human_name(name, j)
                    if hn != name and os.path.exists(os.path.join(dest, name)):
                        os.remove(os.path.join(dest, name)); changed += 1                 # drop the old machine-style name
                    for stale in (f for f in os.listdir(dest) if f.startswith("Pulkit_Kumar_Resume_") and f.endswith(".pdf") and f != hn and name == "resume.pdf"):
                        os.remove(os.path.join(dest, stale)); changed += 1                # company or role was renamed
                    if not same(os.path.join(src, name), os.path.join(dest, hn)):
                        shutil.copy(os.path.join(src, name), os.path.join(dest, hn))
                        changed += 1
        if os.path.isdir(dest):
            changed += write_if_changed(os.path.join(dest, "README.md"), role_readme(j))
            by_company.setdefault(j["company"], []).append((j, os.path.relpath(dest, ROOT)))

    # personal/INDEX.md: everything ready to act on, deadline first, deep before mass.
    rows = ["| Deadline | Company | Role | Tier | Status | Deep | Folder |", "|---|---|---|---|---|---|---|"]
    for j in live:
        folder = next((p for jj, p in by_company.get(j["company"], []) if jj["id"] == j["id"]), "")
        rows.append(f"| {j.get('deadline') or ''} | {j['company']} | [{j['title']}]({j.get('url', '')}) | {j.get('tier')} | {j.get('status')} | "
                    f"{'yes' if j.get('deep_ready') else ''} | [{os.path.basename(folder)}]({os.path.relpath(os.path.join(ROOT, folder), PERSONAL)}) |")
    changed += write_if_changed(os.path.join(PERSONAL, "INDEX.md"),
                                "# Application packets (generated by `jobhunt/vault_export.py`; do not edit by hand)\n\n"
                                "Sorted: deadline first, then deep tier, then fit score. Each folder holds the résumé to submit, form answers and, "
                                "for deep-tier roles, research, outreach and one-page notes.\n\n" + "\n".join(rows) + "\n")

    # career-kb/companies/<slug>.md: one dossier per company, with funding stage and every role worked.
    idx = ["| Company | Stage | Roles | Deep-prepared |", "|---|---|---|---|"]
    for co in sorted(by_company, key=str.lower):
        roles = by_company[co]
        st = stages.get(co) or ({"kind": roles[0][0].get("company_kind")} if roles[0][0].get("company_kind") else {})
        body = [f"# {co}", "",
                f"- Stage: {st.get('stage', 'not on file')} ({st.get('kind', '?')})" + (f", raised ${st['raised']}M" if st.get("raised") else "")
                + (f" · source: {st['source']} (checked {st.get('checked', '?')})" if st.get("source") else ""), "",
                "## Roles worked", ""]
        for j, path in sorted(roles, key=lambda x: rank(x[0])):
            body.append(f"- [{j['title']}](../../{path}/README.md) · {j.get('status')} · {j.get('tier')}"
                        + (" · deep-prepared" if j.get("deep_ready") else "") + (f" · deadline {j['deadline']}" if j.get("deadline") else ""))
        deep = [p for j, p in roles if os.path.exists(os.path.join(ROOT, p, "research.md"))]
        if deep:
            body += ["", "## Research and people", "", "Company research, contacts and messages live with each deep-prepared role:"]
            body += [f"- [{os.path.basename(p)}/research.md](../../{p}/research.md) · [outreach](../../{p}/outreach.md)" for p in deep]
        changed += write_if_changed(os.path.join(COMPANIES, f"{slug(co, 40)}.md"), "\n".join(body) + "\n")
        idx.append(f"| [{co}]({slug(co, 40)}.md) | {st.get('stage', '')} | {len(roles)} | {sum(1 for j, _ in roles if j.get('deep_ready'))} |")
    changed += write_if_changed(os.path.join(COMPANIES, "INDEX.md"),
                                "# Companies worked (generated by `jobhunt/vault_export.py`)\n\n" + "\n".join(idx) + "\n")
    changed += write_state(jobs, live)
    return changed, len(live), len(by_company)


def write_state(jobs, live):
    from collections import Counter
    st = Counter(j.get("status") for j in jobs)
    deadlines = [j for j in live if j.get("deadline")]
    deep_ready = [j for j in live if j.get("deep_ready")]
    deep_todo = sorted([j for j in jobs if j.get("tier") == "deep" and j.get("status") in ("scored", "tailored") and not j.get("deep_ready")
                        and (j.get("elig") or {}).get("verdict") in ("ok", "stretch")], key=rank)
    lines = ["# Job hunt: live state (generated by `jobhunt/vault_export.py` on every routine; do not edit by hand)", "",
             f"Generated: {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", "",
             "## Queue", "", ", ".join(f"{k} {v}" for k, v in st.most_common()), "",
             "## Deadlines (act first)", ""]
    lines += [f"- {j['deadline']} · {j['company']} · {j['title']} · `{j['id']}` · {'deep-prepared' if j.get('deep_ready') else 'NOT deep-prepared'}" for j in deadlines] or ["- none"]
    lines += ["", f"## Deep-prepared, ready for the owner to apply and send outreach ({len(deep_ready)})", ""]
    lines += [f"- {j['company']} · {j['title']} · `{j['id']}` · contacts {j.get('contacts', 0)}" for j in deep_ready]
    lines += ["", f"## Deep tier still to prepare, in order ({len(deep_todo)}; next agent takes from the top)", ""]
    lines += [f"- `{j['id']}` · {j['company']} · {j['title']} · score {j.get('score')} · {(j.get('elig') or {}).get('verdict')}" for j in deep_todo[:25]]
    if len(deep_todo) > 25:
        lines.append(f"- … {len(deep_todo) - 25} more: `python jobhunt/tracker.py list --tier deep --status scored`")
    return write_if_changed(os.path.join(HANDOFF, "STATE.md"), "\n".join(lines) + "\n")


def push(message):
    cfg = {}
    try:
        import yaml
        cfg = (yaml.safe_load(open(os.path.join(ROOT, "jobhunt", "config.yaml"))) or {}).get("vault") or {}
    except Exception:
        pass
    branch = os.environ.get("VAULT_BRANCH") or cfg.get("branch")
    if not branch:
        sys.exit("vault.branch is not set in jobhunt/config.yaml")
    paths = ["personal", "career-kb/companies", ".agents/handoff"]
    git = lambda *a, **k: subprocess.run(["git", "-C", ROOT, *a], check=k.get("check", True), capture_output=True, text=True)
    # Commit on a temporary worktree of the vault branch so the caller's checkout (often detached) is untouched.
    import tempfile
    wt = os.path.join(tempfile.mkdtemp(prefix="jobhunt-vault-"), "wt")
    base = cfg.get("base") or "beta"
    have = git("ls-remote", "--exit-code", "--heads", "origin", branch, check=False).returncode == 0
    git("fetch", "-q", "origin", branch if have else base)
    if os.path.isdir(wt):
        git("worktree", "remove", "--force", wt, check=False)
    git("worktree", "add", "-q", "--detach", wt, f"origin/{branch if have else base}")
    try:
        for p in paths:
            src, dst = os.path.join(ROOT, p), os.path.join(wt, p)
            if p == "personal":
                for sub in ("INDEX.md",):
                    shutil.copy(os.path.join(src, sub), os.path.join(dst, sub))
                for cat in os.listdir(src):
                    if os.path.isdir(os.path.join(src, cat)):
                        shutil.copytree(os.path.join(src, cat), os.path.join(dst, cat), dirs_exist_ok=True, copy_function=shutil.copy)
            elif os.path.isdir(src):
                shutil.copytree(src, dst, dirs_exist_ok=True, copy_function=shutil.copy)
        w = lambda *a, **k: subprocess.run(["git", "-C", wt, *a], check=k.get("check", True), capture_output=True, text=True)
        w("add", *paths)
        if not w("status", "--porcelain").stdout.strip():
            return "vault: nothing to push"
        w("commit", "-q", "-m", message)
        for attempt in range(4):
            r = w("push", "-q", "origin", f"HEAD:{branch}", check=False)
            if r.returncode == 0:
                return f"vault: pushed to {branch}"
            w("fetch", "-q", "origin", branch)
            w("rebase", "-q", f"origin/{branch}", check=False)
        return "vault: push failed: " + r.stderr.strip()[-300:]
    finally:
        git("worktree", "remove", "--force", wt, check=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true")
    ap.add_argument("-m", "--message", default="vault: packets, company dossiers, handoff state")
    a = ap.parse_args()
    if not os.path.isdir(os.path.join(STATE, "jobs")):
        sys.exit("state not checked out: run python jobhunt/tracker.py init")
    n, live, cos = export()
    out = {"changed_files": n, "live_roles": live, "companies": cos}
    if a.push:
        out["push"] = push(a.message)
    print(json.dumps(out))
