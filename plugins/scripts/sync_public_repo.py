#!/usr/bin/env python3
"""Mirror plugins/ into the public repository Guaq-AI/employed-plugins.

    python plugins/scripts/sync_public_repo.py            # dry run: show what would change
    python plugins/scripts/sync_public_repo.py --push     # commit and push to main

Only the public bundle is mirrored (see build.public_files): never scripts/, dist/ or
docs/SUBMISSIONS.md. The script regenerates and checks derived files first, then clones the
public repo into a temporary directory, replaces its contents with the bundle, and commits
only when something changed. Requires git and a GitHub login with push access (gh auth).
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build  # noqa: E402

REMOTE = "https://github.com/Guaq-AI/employed-plugins.git"


def git(*args, cwd, check=True):
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="commit and push (default is a dry run)")
    ap.add_argument("--message", default=None, help="commit message")
    args = ap.parse_args()

    build.cmd_write()
    if build.cmd_check() != 0:
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        r = git("clone", "--quiet", REMOTE, str(work), cwd=tmp, check=False)
        if r.returncode != 0:
            print("clone failed (does the repository exist and do you have access?):", r.stderr.strip())
            return 1
        for p in work.iterdir():
            if p.name == ".git":
                continue
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for src in build.public_files():
            dst = work / src.relative_to(build.ROOT)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        git("add", "-A", cwd=work)
        status = git("status", "--short", cwd=work).stdout
        if not status.strip():
            print("public repository is already up to date")
            return 0
        print(status)
        if not args.push:
            print("dry run: re-run with --push to commit and push")
            return 0
        msg = args.message or f"Sync plugin bundle v{build.VERSION} from buddywhitman/resume-cv"
        git("commit", "--quiet", "-m", msg, cwd=work)
        out = git("push", "--quiet", "origin", "HEAD:main", cwd=work, check=False)
        if out.returncode != 0:
            print("push failed:", out.stderr.strip())
            return 1
        print("pushed:", git("rev-parse", "HEAD", cwd=work).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
