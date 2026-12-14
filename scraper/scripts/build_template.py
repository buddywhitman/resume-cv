#!/usr/bin/env python3
"""Assemble dashboard_template.html from its sources in scraper/src/.

    src/shell.html   the markup, with two include markers
    src/app.css      the shell's one big stylesheet
    src/app.js       the shell's one big script

dashboard_template.html is the committed, generated artifact the server and the test suite
read, exactly as before. Edit the files in src/, then run:

    python scripts/build_template.py            # write dashboard_template.html
    python scripts/build_template.py --check    # exit 1 if it is out of date (CI runs this)
    python scripts/build_template.py --split    # one-off: cut the template into src/ (migration)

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


def assemble() -> str:
    shell = (SRC / "shell.html").read_text(encoding="utf-8")
    css = (SRC / "app.css").read_text(encoding="utf-8")
    js = (SRC / "app.js").read_text(encoding="utf-8")
    if shell.count(CSS_MARK) != 1 or shell.count(JS_MARK) != 1:
        raise SystemExit("shell.html must hold each include marker exactly once")
    # str.replace with a callable-free literal: no regex escapes to trip on in the content.
    return shell.replace(CSS_MARK, css).replace(JS_MARK, js)


def split() -> None:
    s = OUT.read_text(encoding="utf-8")
    style = max(re.finditer(r"<style\b[^>]*>([\s\S]*?)</style>", s), key=lambda m: len(m.group(1)))
    script = max(re.finditer(r"<script>([\s\S]*?)</script>", s), key=lambda m: len(m.group(1)))
    assert style.end() < script.start(), "expected the stylesheet before the script"
    css, js = style.group(1), script.group(1)
    assert CSS_MARK not in s and JS_MARK not in s
    shell = (s[:style.start(1)] + CSS_MARK + s[style.end(1):script.start(1)]
             + JS_MARK + s[script.end(1):])
    SRC.mkdir(exist_ok=True)
    (SRC / "shell.html").write_text(shell, encoding="utf-8", newline="")
    (SRC / "app.css").write_text(css, encoding="utf-8", newline="")
    (SRC / "app.js").write_text(js, encoding="utf-8", newline="")
    assert assemble() == s, "split does not round-trip"
    print("split ok:", {p.name: p.stat().st_size for p in sorted(SRC.iterdir())})


def main(argv) -> int:
    if "--split" in argv:
        split()
        return 0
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
