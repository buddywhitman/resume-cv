#!/usr/bin/env python3
"""Assemble dashboard_template.html from its sources in scraper/src/.

    src/shell.html   the markup, with two include markers
    src/tokens.css   the design tokens (colours, type scale); built in front of app.css
    src/app.css      the shell's one big stylesheet
    src/app.js       the shell's one big script
    consent.js       the analytics banner, shared with dashboard.py's _GTM_HEAD

dashboard_template.html is the committed, generated artifact the server and the test suite
read, exactly as before. Edit the files in src/, then run:

    python scripts/build_template.py            # write dashboard_template.html
    python scripts/build_template.py --check    # exit 1 if it is out of date (CI runs this)

The point of the split is that CSS and JS are now real files: a stylelint token rule can run
on app.css, node can syntax-check app.js, and a diff of one no longer scrolls through a
1.4MB HTML file.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
OUT = ROOT / "dashboard_template.html"
CSS_MARK = "/*@include app.css*/"
JS_MARK = "/*@include app.js*/"
# The consent banner lives beside the server: dashboard.py reads the same file for every other page.
CONSENT_MARK = "/*@include consent.js*/"


def assemble() -> str:
    shell = (SRC / "shell.html").read_text(encoding="utf-8")
    css = (SRC / "tokens.css").read_text(encoding="utf-8") + (SRC / "app.css").read_text(encoding="utf-8")
    js = (SRC / "app.js").read_text(encoding="utf-8")
    consent = (ROOT / "consent.js").read_text(encoding="utf-8").rstrip("\n")
    if shell.count(CSS_MARK) != 1 or shell.count(JS_MARK) != 1 or shell.count(CONSENT_MARK) != 1:
        raise SystemExit("shell.html must hold each include marker exactly once")
    # str.replace with a callable-free literal: no regex escapes to trip on in the content.
    return shell.replace(CONSENT_MARK, consent).replace(CSS_MARK, css).replace(JS_MARK, js)


def main(argv) -> int:
    built = assemble()
    if "--check" in argv:
        have = OUT.read_text(encoding="utf-8")
        if have != built:
            print("dashboard_template.html is out of date: edit src/ and run "
                  "`python scripts/build_template.py`", file=sys.stderr)
            return 1
        print("dashboard_template.html is up to date")
        return 0
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        f.write(built)
    print("wrote", OUT.name, len(built), "chars")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
