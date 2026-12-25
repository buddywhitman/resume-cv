#!/usr/bin/env bash
# Rebuild the production image when a release changes what is installed in it.
#
#   ensure_image.sh <checkout>/scraper     prints "rebuilt" or "current" as its last line
#
# A deploy copies files onto a bind mount, which installs nothing: a new pin in requirements.txt
# used to turn the deploy red until someone rebuilt by hand (v1.8.9, 25 Dec 2026). The question
# "does the image satisfy these requirements?" is asked of the image itself
# (check_image_deps.py), so an image rebuilt any other way counts too. The Dockerfile has no such
# check, so its hash is stamped. Both services build from the same Dockerfile: one build, two tags.
# The image that was live is kept as :rollback for the deploy's own rollback.
set -euo pipefail
SRC="$1"
STAMP="${EMPLOYED_IMAGE_STAMP:-$HOME/guaq-ai/employed/.dockerfile-sha}"
NAMES="${EMPLOYED_IMAGE_NAMES:-deployment-dashboard deployment-scraper}"
MAIN="${NAMES%% *}"
want=$(sha256sum "$SRC/deployment/Dockerfile" | cut -d' ' -f1)
satisfied() {
  docker run --rm -i --entrypoint python -v "$SRC/requirements.txt:/app/requirements.txt:ro" \
    "$MAIN" - < "$SRC/deployment/check_image_deps.py"
}
[ -f "$STAMP" ] || echo "$want" > "$STAMP"
if satisfied && [ "$(cat "$STAMP")" = "$want" ]; then
  echo current; exit 0
fi
for n in $NAMES; do docker tag "$n" "$n:rollback" 2>/dev/null || true; done
echo "building the image (requirements or Dockerfile changed)"
# Niced, and only the changed layers run: the browser and system layers are cached on the box.
nice -n 15 docker build -q -f "$SRC/deployment/Dockerfile" $(printf -- "-t %s " $NAMES) "$SRC"
satisfied || { echo "::error::the rebuilt image still misses a pin" >&2; exit 1; }
echo "$want" > "$STAMP"
echo rebuilt
