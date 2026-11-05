"""Does the running image actually have what requirements.txt pins?

Runs INSIDE the container (`docker exec -i job-scraper-dashboard python - < this`),
reading the requirements.txt the compose mount already exposes at /app.

Both deploy paths copy files onto a bind mount and `docker restart` - neither installs
anything, so a new pip dependency reaches disk and is never present in the interpreter.
That fails silently: the import is lazy precisely so one optional feature's missing
dependency can't crash-loop the app, which means the only symptom is that feature
answering "Could not read that resume." forever. pypdf/defusedxml shipped this way and
resume PDF and DOCX upload were dead in production from the day they launched until
someone ran the format E2E suite against the live host.

Exit 1 with the offending package names, so the deploy goes red instead of green-and-broken.
"""
import sys
from importlib.metadata import PackageNotFoundError, version

REQUIREMENTS = "/app/requirements.txt"

problems = []
for raw in open(REQUIREMENTS, encoding="utf-8"):
    line = raw.split("#")[0].strip()
    if not line or line.startswith("-"):
        continue
    # Only `==` pins are checked. A range is deliberately loose, and resolving one here
    # would mean reimplementing pip's specifier logic to catch a case we don't have.
    line = line.split(";")[0].strip()          # environment marker
    name, sep, want = line.partition("==")
    name = name.split("[")[0].strip()          # extras: PyJWT[crypto] is distribution PyJWT
    try:
        have = version(name)
    except PackageNotFoundError:
        problems.append(f"  {name}: not installed in the image at all")
        continue
    if sep and have != want.strip():
        problems.append(f"  {name}: image has {have}, requirements.txt pins {want.strip()}")

if problems:
    print("Image is behind requirements.txt:")
    print("\n".join(problems))
    print("\nA file copy + `docker restart` cannot install these. Rebuild on the edge node:")
    print("  cd ~/guaq-ai/employed/scraper/deployment")
    print("  docker compose build && docker stop job-scraper-dashboard "
          "&& docker rm job-scraper-dashboard && docker compose --env-file ../.env up -d")
    sys.exit(1)

print("Image satisfies every pin in requirements.txt")
