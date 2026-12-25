#!/usr/bin/env python3
"""data/reader_changes.json: when we changed how a board is read, from git.

target_reads records this from now on; before it existed only git knows. Two kinds of change,
each with its commit date: a target's own config in targets.json (cap, url, reader), and the code
of a vendor's reader class in scraper.py (comments and docstrings ignored). intel.py leaves the
employers behind them out of Movers and /index for any window that holds one.

    python scripts/maintenance/build_reader_changes.py [--since 2026-09-06]

Run it from a checkout with history. Not needed again once target_reads covers the longest window.
"""
import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "reader_changes.json"
sys.path.insert(0, str(ROOT))


def git(*args) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def commits(path: str, since: str) -> list[tuple[str, str]]:
    """(sha, date) oldest first, starting with the last commit before `since`."""
    before = git("log", "-1", f"--until={since}", "--format=%H %cs", "--", path).split()
    rows = [l.split() for l in git("log", "--reverse", f"--since={since}", "--format=%H %cs", "--", path).splitlines()]
    return ([tuple(before)] if before else []) + [tuple(r) for r in rows]


def classes(src: str) -> dict:
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, ast.ClassDef) and n.name.endswith("Scraper"):
            for m in ast.walk(n):
                if isinstance(m, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(m, clean=False) is not None:
                    m.body = m.body[1:] or [ast.Pass()]
            out[n.name] = hashlib.sha1(ast.dump(n).encode()).hexdigest()
    return out


def method_of(src: str) -> dict:
    """{reader class: scrape_method} read from scrape_target's signature and dispatch table."""
    body = src[src.index("async def scrape_target("):]
    arg = dict((a, c) for a, c in re.findall(r"^\s+(\w+_scraper): (?:Optional\[)?\"?(\w+Scraper)", body, re.M))
    return {arg[a]: m for m, a in re.findall(r'"(\w+)": (\w+_scraper),', body) if a in arg}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-09-06")
    since = ap.parse_args().since
    from scraper import _NOT_READER_CONFIG
    targets, methods, prev = {}, {}, None
    for sha, day in commits("targets.json", since):
        rows = json.loads(git("show", f"{sha}:./targets.json"))
        now = {t["id"]: {k: v for k, v in t.items() if k not in _NOT_READER_CONFIG}
               for t in (rows if isinstance(rows, list) else rows["targets"])}
        for tid, cfg in now.items():
            if prev is not None and tid in prev and prev[tid] != cfg:      # a new target is a new board, seen elsewhere
                targets.setdefault(tid, []).append(day)
        prev = now
    to_method, prev = method_of((ROOT / "scraper.py").read_text(encoding="utf-8")), None
    for sha, day in commits("scraper.py", since):
        try:
            now = classes(git("show", f"{sha}:./scraper.py"))
        except SyntaxError:
            continue
        for c in now:
            if prev is not None and c in prev and prev[c] != now[c] and c in to_method:
                methods.setdefault(to_method[c], []).append(day)
        prev = now
    clean = lambda d: {k: sorted(set(v)) for k, v in sorted(d.items())}      # noqa: E731
    OUT.write_text(json.dumps({"since": since, "until": git("log", "-1", "--format=%cs").strip(),
                               "methods": clean(methods), "targets": clean(targets)}, indent=0) + "\n", encoding="utf-8")
    print(f"{len(targets)} targets, {len(methods)} readers -> {OUT}")


if __name__ == "__main__":
    main()
