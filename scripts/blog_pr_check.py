#!/usr/bin/env python3
"""May this blog pull request merge without a person? (.github/workflows/blog-automerge.yml)

Yes only when it adds or edits posts in scraper/content/blogs/, and its scraper/blog_data.py is
exactly what this repository's own builder makes from them. blog_data.py is Python that production
imports, so it is compared as text and never imported here.

Exit 0 with `ok=true` in $GITHUB_OUTPUT: merge. Exit 0 without it: leave it for a person.
Exit 1: the posts do not build, or the generated file is not theirs.
"""
import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POST = re.compile(r"scraper/content/blogs/\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md")
GENERATED = "scraper/blog_data.py"


def other_files(rows: list) -> list:
    """The changes a person has to look at: `rows` is [(status, path)]."""
    return [f"{status} {path}" for status, path in rows
            if not (status in ("added", "modified") and POST.fullmatch(path)
                    or status == "modified" and path == GENERATED)]


def same_as_built(posts: Path, generated: str) -> bool:
    """`generated` is what the builder makes from `posts` at the time the file states."""
    sys.path.insert(0, str(ROOT / "scraper" / "scripts" / "maintenance"))
    import build_blogs
    stamp = re.search(r"^BLOG_AS_OF = '(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)'$", generated, re.M)
    if not stamp:
        return False
    # Posts already live on main stay live even when dated later, as in a normal build.
    return build_blogs.compile_all_blogs(posts, as_of=stamp.group(1)) == generated


def main() -> int:
    ap = argparse.ArgumentParser()
    for name in ("--files", "--posts", "--generated"):
        ap.add_argument(name, required=True, type=Path)
    a = ap.parse_args()
    rows = [tuple(line.split("\t", 1)) for line in a.files.read_text(encoding="utf-8").splitlines() if line]
    other = other_files(rows)
    if other or not rows:
        print("::warning title=Left for a person::This pull request changes more than blog posts: "
              + (", ".join(other[:10]) or "nothing listed"))
        return 0
    if not same_as_built(a.posts, a.generated.read_text(encoding="utf-8")):
        print("::error title=blog_data.py does not match::Run python scraper/scripts/maintenance/build_blogs.py on the "
              "branch, on top of the latest main, and push the result.")
        return 1
    print(f"{len(rows)} files, posts only, generated file matches")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write("ok=true\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
