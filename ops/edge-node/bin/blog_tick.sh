#!/usr/bin/env bash
# Put blog posts whose time has come on the live site (docs/blogging.md). Cron, once a day
# and after a boot; .github/workflows/blog-publish.yml runs the same script as a second chance.
#
# Reads the posts on `main`, builds blog_data.py from those that are due, and replaces that one file
# in the live folder. The server reloads it on the next page view: no deploy, no restart, and never any
# other code from main (a release that is still being tested must not go out with a post).
set -euo pipefail
REPO_URL="${BLOG_REPO_URL:-https://github.com/buddywhitman/resume-cv.git}"
CLONE="${BLOG_CLONE:-/home/buddywhitman/ops/state/blog-main}"
DEST="${BLOG_DEST:-/home/buddywhitman/guaq-ai/employed/scraper}"
SITE="${BLOG_SITE:-https://jobs.guaqai.me}"

exec 9>"${BLOG_LOCK:-/tmp/employed-blog-tick.lock}"
flock -n 9 || exit 0

if [ ! -d "$CLONE/.git" ]; then
  rm -rf "${CLONE:?}"
  git clone -q --depth 1 --branch main --filter=blob:none --sparse "$REPO_URL" "$CLONE"
  git -C "$CLONE" sparse-checkout set scraper/content/blogs scraper/schemas scraper/scripts/maintenance
fi
git -C "$CLONE" fetch -q --depth 1 origin main
git -C "$CLONE" reset -q --hard FETCH_HEAD
python3 "$CLONE/scraper/scripts/maintenance/build_blogs.py" >/dev/null

# Posts that are due and not live, or edited since they went live, one slug a line. Exit 3: the live file has a post this build lacks
# (a release put it there, or it was published by hand); replacing it would take that post down.
due=0
new="$(python3 - "$CLONE/scraper/blog_data.py" "$DEST/blog_data.py" <<'PY'
import runpy, sys
built, live = (runpy.run_path(p)["BLOG_RAW_MARKDOWN"] for p in sys.argv[1:3])
gone = sorted(set(live) - set(built))
if gone:
    print("live but not on main: " + ", ".join(gone), file=sys.stderr)
    sys.exit(3)
print("\n".join(sorted(s for s, text in built.items() if live.get(s) != text)))
PY
)" || due=$?
if [ "$due" != 0 ]; then echo "$(date -Is) nothing published (check failed: $due)"; exit "$due"; fi
[ -n "$new" ] || exit 0

cp "$CLONE/scraper/blog_data.py" "$DEST/blog_data.py.tmp"
chmod 644 "$DEST/blog_data.py.tmp"
mv -f "$DEST/blog_data.py.tmp" "$DEST/blog_data.py"
echo "$(date -Is) published: $(echo $new)"

# Tell search engines once the site itself answers with the newest of them.
first="$(head -1 <<<"$new")"
for _ in $(seq "${BLOG_WAIT_TRIES:-24}"); do
  if curl -sf -o /dev/null --max-time 10 "$SITE/blogs/$first"; then
    curl -fsS -o /dev/null --max-time 20 -X POST https://pubsubhubbub.appspot.com/ -d hub.mode=publish \
      -d hub.url="$SITE/blogs/feed.xml" || echo "WebSub ping failed"
    python3 "$CLONE/scraper/scripts/maintenance/ping_indexnow.py" >/dev/null || echo "IndexNow ping failed"
    exit 0
  fi
  sleep 10
done
echo "$(date -Is) $first is in place but the site does not serve it"
exit 1
