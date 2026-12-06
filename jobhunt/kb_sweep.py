#!/usr/bin/env python3
"""Sweep EVERY holding area of career-kb for one posting, so nothing relevant is left out of a tailored packet.

    python jobhunt/kb_sweep.py --jd applications/<id>/jd.md --title "<posting title>" --company "<Company>" \
        --resume applications/<id>/resume.txt --out applications/<id>/kb_sweep.md

`tracker.py packet` runs this on every deep or forced packet, so the file is always current. The deep-tier agent reads it before writing
overrides.yaml (see .claude/skills/jobhunt-deep/SKILL.md, step 0). It reads nothing from the network and calls no model.

What it covers, every time: the claims ledger, derived metrics, legacy extras, entries, ALL bullets (not just the ones the tailor picked),
skills and the other taxonomies, answers and blockers, every dossier, the repo catalog, progression, rankings, market strategy, next steps,
the legacy inventory, measurements, writing rules and every company file. The manifest at the top lists each file scanned with its size, so a skipped
area is visible.
"""
import argparse
import os
import re
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kb  # noqa: E402

SKIP_DIRS = {"cv"}                                   # binary and build files: the master CV is generated from the KB
TEXT_EXT = (".md", ".yaml", ".yml")
FDE_WORDS = re.compile(r"\b(customers?|clients?|stakeholders?|deploy\w*|onboard\w*|integrat\w*|implementation|business teams?|work(?:ing)? directly with|solutions?)\b", re.I)


def areas():
    """Every text file of the KB, grouped by holding area."""
    out = []
    for root, dirs, files in os.walk(kb.KB):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if f.endswith(TEXT_EXT):
                p = os.path.join(root, f)
                out.append((os.path.relpath(p, kb.KB), p))
    return out


def group(rel):
    top = rel.split(os.sep)[0]
    return top if os.sep in rel else "root:" + rel


def terms_for(jd, title):
    shared, gaps = kb.jd_terms(jd)
    terms = {}
    for t, w in shared.items():
        terms[t] = w
    for g in gaps:
        terms[g] = 1.0
    for k, v in (kb.find_skills(jd) or {}).items() if isinstance(kb.find_skills(jd), dict) else []:
        form = v.get("form") if isinstance(v, dict) else None
        if form:
            terms.setdefault(form.lower(), 1.5)
    for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.-]{2,}", title or ""):
        if w.lower() not in kb.STOP:
            terms.setdefault(w.lower(), 1.5)
    return terms


def line_terms(line, terms):
    low = " " + " ".join(kb._tokens(line)) + " "
    return [t for t in terms if " " + t + " " in low]


def scan(terms, files):
    hits = {}                                         # rel -> [(score, lineno, text, [terms])]
    for rel, p in files:
        try:
            lines = open(p, encoding="utf-8", errors="replace").read().split("\n")
        except OSError:
            continue
        rows = []
        for i, ln in enumerate(lines, 1):
            if len(ln.strip()) < 25:
                continue
            ts = line_terms(ln, terms)
            if ts:
                rows.append((sum(terms[t] for t in ts) + 0.5 * (len(ts) - 1), i, ln.strip()[:170], ts))
        if rows:
            hits[rel] = sorted(rows, reverse=True)
    return hits


def unused_bullets(terms, resume_txt):
    used = " " + re.sub(r"\W+", " ", resume_txt.lower()) + " "
    out = []
    for b in kb.bullets():
        if b.get("status", "ship") == "risky":
            continue
        key = re.sub(r"\W+", " ", b["text"].lower())[:48].strip()
        if key and (" " + key) in used:
            continue
        ts = line_terms(b["text"], terms)
        if len(ts) >= 2:
            out.append((sum(terms[t] for t in ts) * (1.0 if b.get("status", "ship") == "ship" else 0.85), b, ts))
    return sorted(out, key=lambda x: -x[0])[:12]


def ledger_flags(terms):
    """Ledger claims that are stretch, risky or awaiting the owner and touch the posting's terms: easy to miss, often decisive."""
    out = []
    led = kb.ledger() or {}
    for k, v in led.items():
        if not isinstance(v, dict):
            continue
        st = str(v.get("status", ""))
        txt = " ".join(str(x) for x in (v.get("canonical"), v.get("seen"), v.get("safe_wording"), v.get("note"), v.get("todo")) if x)
        ts = line_terms(txt, terms)
        if ts and st in ("stretch", "risky", "confirm", "ship-labelled"):
            out.append((len(ts), k, st, ts[:4], (v.get("safe_wording") or v.get("canonical") or v.get("seen") or "")[:140]))
    return sorted(out, reverse=True)[:8]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jd", required=True)
    ap.add_argument("--title", default="")
    ap.add_argument("--company", default="")
    ap.add_argument("--resume", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    jd = open(a.jd, encoding="utf-8", errors="replace").read()
    resume = open(a.resume, encoding="utf-8", errors="replace").read() if a.resume and os.path.exists(a.resume) else ""
    files = areas()
    terms = terms_for(jd, a.title)
    hits = scan(terms, files)
    total_kb = sum(os.path.getsize(p) for _, p in files)

    L = ["# KB sweep: %s · %s" % (a.title, a.company), "",
         "Generated by `jobhunt/kb_sweep.py`; regenerated on every packet build. Read this before writing `overrides.yaml`.", ""]
    # manifest
    by = {}
    for rel, p in files:
        g = group(rel)
        by.setdefault(g, [0, 0]); by[g][0] += 1; by[g][1] += os.path.getsize(p)
    L += ["## Manifest: every holding area scanned (%d files, %d KB)" % (len(files), total_kb // 1024),
          "| Area | Files | KB | Files with a hit |", "|---|---|---|---|"]
    for g in sorted(by):
        n = sum(1 for rel in hits if group(rel) == g)
        L.append("| %s | %d | %d | %d |" % (g, by[g][0], by[g][1] // 1024, n))
    L += ["", "## Posting terms searched (%d)" % len(terms), ", ".join(sorted(terms, key=lambda t: -terms[t])[:45]), ""]

    # title / forward-deployed hint
    fde = len(FDE_WORDS.findall(jd))
    fn = kb.jd_function(a.title) if a.title else None
    L += ["## Role title", "Posting title `%s` maps to function `%s`. Customer, deployment or stakeholder words in the posting: %d." % (a.title, fn, fde)]
    if fde >= 8 or fn == "forward_deployed":
        L.append("**Customer-facing role: set `title_as: Forward Deployed Engineer` in overrides.yaml** (allowed by titles.yaml for exp-dcpr, exp-fettle and exp-guaq; the official titles stay on forms) and lead the summary with customer deployments.")
    L.append("")

    # ledger flags
    fl = ledger_flags(terms)
    L += ["## Ledger claims that touch this posting and are not plain `ship` (read each before deciding to use or skip)"]
    L += ["- `%s` [%s] %s: %s" % (k, st, "/".join(ts), txt) for _, k, st, ts, txt in fl] or ["- none"]
    L.append("")

    # unused bullets
    ub = unused_bullets(terms, resume)
    L += ["## Bullets NOT on the page that match the posting (pin the best, or say why not)"]
    L += ["- `%s` [%s/%s] terms: %s | %s" % (b["id"], b.get("status", "ship"), b.get("grade", "?"), ", ".join(ts[:4]), b["text"][:130]) for _, b, ts in ub] or ["- none"]
    L.append("")

    # company file
    slug = re.sub(r"[^a-z0-9]+", "-", (a.company or "").lower()).strip("-")
    comp = [rel for rel, _ in files if rel.startswith("companies" + os.sep) and slug and slug in rel.lower()]
    L += ["## Company file", ("- `career-kb/%s`: read it (earlier research and people)" % comp[0]) if comp else "- none yet", ""]

    # dossiers ranked
    dos = sorted(((len({t for r in rows for t in r[3]}), rel) for rel, rows in hits.items() if rel.startswith("dossiers" + os.sep)), reverse=True)[:6]
    L += ["## Dossiers to open (most posting terms first)"] + ["- `career-kb/%s` (%d terms)" % (rel, n) for n, rel in dos] + [""]

    # per-area hit lines
    L += ["## Best matching lines per file (top 3 each; every file with a hit is listed)"]
    for rel in sorted(hits, key=lambda r: -hits[r][0][0]):
        if rel.startswith("companies" + os.sep) and rel not in comp:
            continue
        rows = hits[rel][:3]
        L.append("### %s (%d matching lines)" % (rel, len(hits[rel])))
        L += ["- L%d [%s] %s" % (i, "/".join(ts[:3]), txt) for _, i, txt, ts in rows]
    text = "\n".join(L) + "\n"
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    print("kb_sweep: %d files, %d terms, %d files with hits, %d unused matching bullets, %d ledger flags, fde_words=%d"
          % (len(files), len(terms), len(hits), len(ub), len(fl), fde))
    return 0


if __name__ == "__main__":
    sys.exit(main())
