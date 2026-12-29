#!/usr/bin/env bash
# Deploy scraper/ to the edge node without GitHub Actions.
#
# Does exactly what the `deploy` job in .github/workflows/scraper-ci.yml does: stage the named
# files, keep the live copies in <dest>.prev, swap them in by rename, restart
# job-scraper-dashboard, smoke-test /healthz, /v1 and /api/pricing, and restore the previous
# files if the smoke test fails. The file list is read from that workflow's FILES= line, so
# there is one list (scraper/tests/test_deploy_manifest.py keeps it in step with deploy.ps1).
#
# Ships the COMMITTED files of HEAD (git archive), not the working tree: uncommitted edits
# cannot leak into production, and the bytes are the repository's LF content even when this
# runs from a Windows checkout with CRLF working-tree files. Run it with HEAD at origin/main.
#
#   scripts/deploy_manual.sh                 # from a laptop: scp to the edge node, swap there
#   EDGE_LOCAL=1 scripts/deploy_manual.sh    # on the edge node itself (the blog publisher does)
#   EDGE_HOST=user@host scripts/deploy_manual.sh
#
# Do NOT add /v1/jobs/count to the smoke test: it needs an API key and answers 401.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOST="${EDGE_HOST:-buddywhitman@192.168.1.200}"
WF="$ROOT/.github/workflows/scraper-ci.yml"
FILES="$(grep -o 'FILES="[^"]*"' "$WF" | head -1 | sed 's/^FILES="//; s/"$//')"
[ -n "$FILES" ] || { echo "could not read FILES= from $WF" >&2; exit 2; }

cd "$ROOT"
if [ -n "$(git status --porcelain --untracked-files=no -- scraper)" ]; then
  echo "note: uncommitted changes under scraper/ are NOT deployed (only HEAD is)" >&2
fi
PATHS=""
for f in $FILES; do
  git cat-file -e "HEAD:scraper/$f" 2>/dev/null || { echo "not in HEAD: scraper/$f" >&2; exit 2; }
  PATHS="$PATHS scraper/$f"
done

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/x"
# --strip-components drops the leading scraper/ so the bundle matches what remote.sh expects.
# core.autocrlf/eol are forced: with autocrlf=true (Windows) git archive would otherwise
# convert the repository's LF to CRLF, and CI has always shipped LF.
git -c core.autocrlf=false -c core.eol=lf archive --format=tar HEAD $PATHS | tar x --strip-components=1 -C "$TMP/x"
(cd "$TMP/x" && tar czf "$TMP/bundle.tgz" .)
echo "$FILES" > "$TMP/files.txt"
cp "$ROOT/scripts/merge_targets.py" "$TMP/merge_targets.py"

cat > "$TMP/remote.sh" <<'REMOTE'
#!/usr/bin/env bash
set -euo pipefail
DEST=~/guaq-ai/employed/scraper
NEW="$DEST.new"; PREV="$DEST.prev"
FILES="$(cat "$1/files.txt")"
X="$1/x"; rm -rf "$NEW" "$PREV" "$X"; mkdir -p "$NEW" "$PREV" "$X"
: > "$PREV/.added"
tar xzf "$1/bundle.tgz" -C "$X"
for f in $FILES; do mkdir -p "$NEW/$(dirname "$f")"; cp "$X/$f" "$NEW/$f"; done
# Keep boards the edge maintenance discovered that this commit lacks (scripts/merge_targets.py).
[ -e "$NEW/targets.json" ] && python3 "$1/merge_targets.py" "$DEST/targets.json" "$NEW/targets.json"
for f in $FILES; do
  if [ -e "$DEST/$f" ]; then mkdir -p "$PREV/$(dirname "$f")"; cp -p "$DEST/$f" "$PREV/$f"
  else echo "$f" >> "$PREV/.added"; fi
done
CHANGED=0; HANDOFF_CHANGED=0
for f in $FILES; do
  if ! cmp -s "$NEW/$f" "$DEST/$f" && [ "$f" != targets.json ] && [ "$f" != blog_data.py ]; then CHANGED=1; fi
done
[ -e "$NEW/handoff.py" ] && ! cmp -s "$NEW/handoff.py" "$DEST/handoff.py" && HANDOFF_CHANGED=1
for f in $FILES; do mkdir -p "$DEST/$(dirname "$f")"; mv -f "$NEW/$f" "$DEST/$f"; done
# Same reload as scraper-ci.yml's deploy: a supervised container (scraper/handoff.py) swaps
# workers on the open socket (USR2), so a blog publish no longer takes the site down and
# empties every in-memory cache; anything else is a plain restart. No changed file, no reload.
dashboard_gen() {
  curl -s --max-time 5 http://localhost:8050/healthz \
    | python3 -c 'import sys,json; d=json.load(sys.stdin); print(d.get("gen",0) if d.get("supervised") else "")' 2>/dev/null || true
}
reload_dashboard() {
  GEN0=$(dashboard_gen)
  if [ -n "$GEN0" ] && [ "$HANDOFF_CHANGED" = 0 ]; then
    docker update --memory 3g --memory-swap 3584m job-scraper-dashboard >/dev/null 2>&1 || true
    docker kill -s USR2 job-scraper-dashboard >/dev/null
    for i in $(seq 1 240); do
      G=$(dashboard_gen)
      [ -n "$G" ] && [ "$G" != "$GEN0" ] && { echo "zero-downtime handoff: worker $GEN0 -> $G"; return 0; }
      sleep 2
    done
    echo "handoff never completed; the old worker keeps serving"; return 1
  fi
  docker restart job-scraper-dashboard >/dev/null
}
if [ "$CHANGED" = 1 ]; then reload_dashboard || true; else echo "No served file changed: no reload."; fi
smoke() {
  for i in $(seq 1 30); do
    curl -sf -o /dev/null --max-time 5 http://localhost:8050/healthz && break
    [ "$i" = 30 ] && { echo "/healthz never answered 200"; return 1; }
    sleep 2
  done
  for p in /v1 /api/pricing; do
    curl -sf -o /dev/null --max-time 10 "http://localhost:8050$p" || { echo "$p failed"; return 1; }
  done
}
if smoke; then
  echo "Deployment verified: /healthz, /v1 and /api/pricing answer 200"
else
  echo "Smoke test failed - rolling back"
  (cd "$PREV" && find . -type f ! -name .added) | while read -r f; do cp -p "$PREV/$f" "$DEST/$f"; done
  while read -r f; do [ -n "$f" ] && rm -f "$DEST/$f"; done < "$PREV/.added"
  reload_dashboard || docker restart job-scraper-dashboard >/dev/null
  smoke || echo "ROLLBACK ALSO FAILED - production needs a human"
  exit 1
fi
REMOTE

if [ "${EDGE_LOCAL:-}" = "1" ]; then
  bash "$TMP/remote.sh" "$TMP"
else
  scp -q "$TMP/bundle.tgz" "$TMP/files.txt" "$TMP/merge_targets.py" "$TMP/remote.sh" "$HOST:/tmp/"
  ssh "$HOST" 'mkdir -p /tmp/deploy_in && mv -f /tmp/bundle.tgz /tmp/files.txt /tmp/merge_targets.py /tmp/deploy_in/ && bash /tmp/remote.sh /tmp/deploy_in'
fi
