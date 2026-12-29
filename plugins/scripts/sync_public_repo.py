#!/usr/bin/env python3
"""Mirror plugins/ into the public repositories Guaq-AI/employed-plugins and Guaq-AI/employed-dsh.

    python plugins/scripts/sync_public_repo.py                    # dry run, both repos
    python plugins/scripts/sync_public_repo.py --push             # commit and push both to main
    python plugins/scripts/sync_public_repo.py --repo dsh --push  # just one

employed-plugins gets the public bundle (see build.public_files): never scripts/, dist/, dsh/ or
docs/SUBMISSIONS.md. employed-dsh gets the DeepSeek Harness bundle (build.dsh_files): dsh/, the
skills and the license. The script regenerates and checks derived files first, then clones the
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

TARGETS = {
    # name: (repository, branch, files). `main` is what the Claude directory reads.
    "plugins": (build.PUBLIC_REPO + ".git", "main", build.claude_files),
    "hosts": (build.PUBLIC_REPO + ".git", "hosts",
              lambda: {p.relative_to(build.ROOT).as_posix(): p for p in build.public_files()}),
    "dsh": (build.DSH_REPO + ".git", "main", build.dsh_files),
}


def git(*args, cwd, check=True):
    return subprocess.run(["git", *args], cwd=cwd, check=check, capture_output=True, text=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--push", action="store_true", help="commit and push (default is a dry run)")
    ap.add_argument("--message", default=None, help="commit message")
    ap.add_argument("--repo", choices=["all", *TARGETS], default="all")
    args = ap.parse_args()

    build.cmd_write()
    if build.cmd_check() != 0:
        return 1
    names = list(TARGETS) if args.repo == "all" else [args.repo]
    for name in names:
        print(f"== {name}")
        remote, branch, files = TARGETS[name]
        if sync(remote, branch, files(), args.push, args.message) != 0:
            return 1
    return 0


def sync(remote: str, branch: str, files: dict, push: bool, message: str | None) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "repo"
        r = git("clone", "--quiet", remote, str(work), cwd=tmp, check=False)
        if r.returncode != 0:
            print("clone failed (does the repository exist and do you have access?):", r.stderr.strip())
            return 1
        if git("checkout", "--quiet", branch, cwd=work, check=False).returncode != 0:
            git("checkout", "--quiet", "-b", branch, cwd=work)      # first push of the branch
        for p in work.iterdir():
            if p.name == ".git":
                continue
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for rel, src in files.items():
            dst = work / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        git("add", "-A", cwd=work)
        status = git("status", "--short", cwd=work).stdout
        if not status.strip():
            print("public repository is already up to date")
            return 0
        print(status)
        if not push:
            print("dry run: re-run with --push to commit and push")
            return 0
        msg = message or f"Sync plugin bundle v{build.VERSION} from buddywhitman/resume-cv"
        git("commit", "--quiet", "-m", msg, cwd=work)
        out = git("push", "--quiet", "origin", f"HEAD:{branch}", cwd=work, check=False)
        if out.returncode != 0:
            print("push failed:", out.stderr.strip())
            return 1
        print("pushed:", git("rev-parse", "HEAD", cwd=work).stdout.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
