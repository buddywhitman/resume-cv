"""Score resume_parser's real-world hit rate: every .pdf/.tex in the repo's personal
resume vault (not synthetic fixtures), posted to the *live* /api/onboarding/import-resume
endpoint, scored on how many onboarding fields it actually filled in.

This is not tests/test_resume_import_formats_e2e.py (one handcrafted doc per claimed
format, asserting exact values). This is "how well does the parser do across every real
variation and convention the personal vault happens to contain" - different template
authors, section headers, date formats, degree phrasings, LaTeX escaping quirks - a
completeness score, not a pass/fail suite. Plain script, not unittest - no assertions,
just a report, same pattern as test_multi_domain_ingestion.py.

Needs a checkout with the personal vault dirs (ai/, master/, hardware/, ...) alongside
scraper/ - those don't exist on every clone, hence not a CI-gated test.

Usage (from scraper/):
    python score_resume_corpus.py
    python score_resume_corpus.py --base http://127.0.0.1:8050 --limit 10
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import argparse
import base64
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent

UA = (BOT_UA)

# Core onboarding fields a resume should be able to yield. Not every doc can yield every
# field (a resume with no "Present" job has no stage signal from experience alone) - this
# is a completeness proxy, not a hard per-file requirement.
CORE_FIELDS = ["education", "education_status", "field_of_study", "grad_year",
               "stage", "skills", "categories", "cities", "location_countries"]

# Non-resume documents that share the vault (cover letters, diagrams, recruiter lists,
# scanned images) - scored separately, since "parses to ~nothing" is the correct outcome
# for these, not a parser defect.
_NON_RESUME_RE = re.compile(
    r"cover.?letter|diagrams|recruiter.?list|company_list|headless_scraping|solnn", re.I)
# Genuine CVs/resumes among the vault's incidental paperwork (application forms,
# passports, certificates, factsheets) - those score lower for a legitimate reason (less
# resume-shaped content) and would otherwise drag the aggregate down misleadingly.
_RESUME_HINT_RE = re.compile(
    r"resume|\bcv\b|_mts|_mlss|_fde|_mlde|healthcare|backend_api|full_stack_ai|"
    r"quant-intern|swe-intern|swe_intern|ml-intern|ai-sys|amd26resume|"
    r"appl-sci-intern|aiml|controls|mlsys|robotics", re.I)


def post_import(base, payload, timeout=60):
    req = urllib.request.Request(
        base + "/api/onboarding/import-resume",
        data=json.dumps(payload).encode(),
        # Cloudflare answers the default urllib UA with a 403 before the request reaches
        # the app - see tests/test_resume_import_formats_e2e.py.
        headers={"Content-Type": "application/json", "User-Agent": UA},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {"error": "<non-json response>"}
    except Exception as e:
        return -1, {"error": f"<network error: {e}>"}


def score_fields(fields: dict) -> tuple[int, list]:
    present = [k for k in CORE_FIELDS if fields.get(k)]
    return len(present), present


def summarize(name, subset):
    ok = [r for r in subset if r["status"] == 200]
    failed = [r for r in subset if r["status"] != 200]
    print(f"\n=== {name}: {len(subset)} files ===")
    print(f"  200 OK: {len(ok)}   non-200: {len(failed)}")
    if ok:
        avg = sum(r["n_present"] for r in ok) / len(ok)
        perfect = sum(1 for r in ok if r["n_present"] == len(CORE_FIELDS))
        print(f"  avg fields/{len(CORE_FIELDS)}: {avg:.2f} ({100*avg/len(CORE_FIELDS):.1f}%)  "
              f"perfect: {perfect}/{len(ok)} ({100*perfect/len(ok):.1f}%)")
        for f in CORE_FIELDS:
            n = sum(1 for r in ok if r["fields"].get(f))
            print(f"    {f:20s} {n:3d}/{len(ok)} ({100*n/len(ok):5.1f}%)")
    if failed:
        print("  non-200:")
        for r in failed:
            print(f"    {r['path']}: {r['status']} {r['error'][:90]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://jobs.guaqai.me")
    ap.add_argument("--repo", default=str(REPO_ROOT))
    ap.add_argument("--limit", type=int, default=0, help="cap file count, 0 = all")
    ap.add_argument("--sleep", type=float, default=0.25, help="seconds between requests")
    ap.add_argument("--out", default="resume_corpus_scores.json")
    args = ap.parse_args()

    repo = Path(args.repo)
    files = sorted(
        p for p in repo.rglob("*")
        if p.is_file() and p.suffix.lower() in (".pdf", ".tex")
        and "scraper" not in p.relative_to(repo).parts and ".git" not in p.parts)
    if args.limit:
        files = files[:args.limit]
    if not files:
        print(f"No .pdf/.tex found under {repo} (personal vault dirs not in this checkout?)")
        return

    print(f"Scoring {len(files)} files against {args.base}\n")
    results = []
    for i, path in enumerate(files, 1):
        rel = str(path.relative_to(repo))
        status, body = post_import(args.base, {
            "filename": path.name,
            "data_base64": base64.b64encode(path.read_bytes()).decode()})
        fields = body.get("fields") or {}
        n_present, present = score_fields(fields)
        row = {"path": rel, "status": status, "not_resume": bool(_NON_RESUME_RE.search(rel)),
               "n_present": n_present, "present": present,
               "error": body.get("error", ""), "fields": fields}
        results.append(row)
        tag = ("SKIP" if row["not_resume"] else
               "FAIL" if status != 200 else f"{n_present}/{len(CORE_FIELDS)}")
        print(f"[{i}/{len(files)}] {rel}  ->  {tag}"
              + (f"  ({row['error'][:70]})" if row["error"] else ""))
        time.sleep(args.sleep)

    Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nWrote {args.out}")

    real = [r for r in results if not r["not_resume"]]
    genuine = [r for r in real if _RESUME_HINT_RE.search(r["path"])]
    paperwork = [r for r in real if r not in genuine]
    summarize("GENUINE resumes/CVs", genuine)
    summarize("Incidental paperwork (forms, certs, passports, factsheets)", paperwork)


if __name__ == "__main__":
    main()
