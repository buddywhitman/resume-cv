# Blogging runbook (jobs.guaqai.me)

How a post gets from a Markdown file to jobs.guaqai.me/blogs. Design rationale: [ADR 029](adr/029-automated-seo-geo-blog-infrastructure.md).

These posts live in **this repo** (`buddywhitman/resume-cv`). The separate guaqai.me blog is in `buddywhitman/guaq-ai` and is not covered here.

## Pipeline

1. A post is a Markdown file `scraper/content/blogs/YYYY-MM-DD-<slug>.md` with YAML frontmatter.
2. `python scraper/scripts/maintenance/build_blogs.py` validates every post against `scraper/schemas/blog_post.schema.json` and compiles them into `scraper/blog_data.py`. A post whose `published_at` is in the future is withheld from that build.
3. **Merging needs nobody.** A pull request from a `content/...` branch of this repository merges by itself when its checks pass (`.github/workflows/blog-automerge.yml`), if it only adds or edits files in `scraper/content/blogs/` and its `blog_data.py` is exactly what the builder makes from them (`scripts/blog_pr_check.py`). Anything else in it, a deleted post, a draft or a fork is left for a person.
4. **Publishing needs nobody.** The edge node's cron runs `ops/edge-node/bin/blog_tick.sh` once a day at 15:10 UTC, after the day's last slot, and after a boot. It reads the posts on `main`, builds the ones that are due, and replaces `blog_data.py` on the live site. The server takes the file up on the next blog page view (`reload_blog_if_changed` in `dashboard.py`), so a post costs no deploy and no restart. Then it pings IndexNow and WebSub. An edited post goes out the same way.
5. `.github/workflows/blog-publish.yml` runs the same script once a day as a second chance, and opens a `blog-alert` issue if publishing fails.

A post is therefore live on its own date, by about 15:15 UTC. `published_at` sets the date and the order, not the minute. To publish at once, run the `Publish scheduled blog posts` workflow by hand. A deploy runs the same build before shipping a release, so a release never takes a published post down.

## Adding a post (anyone with push access to resume-cv)

1. Copy an existing file in `scraper/content/blogs/` and edit it. Required frontmatter: `title`, `slug`, `description`, `published_at`, `author`, `tags`, `category`.
2. SEO limits (the build refuses violations): a `title` over 60 characters needs `seo_title` (max 60); a `description` outside 25-160 characters needs `seo_description`.
3. Do not invent metrics. State only what the data supports.
4. Validate locally: `python scraper/scripts/maintenance/build_blogs.py`.
5. Commit the `.md` and the regenerated `scraper/blog_data.py` on a branch named `content/<something>` and open a PR into `main` (`content(blog): ...`). It merges when its checks pass; a future-dated post waits for its time.
6. If it does not merge, the `Merge blog posts` run on the Actions page says why.

## Troubleshooting

- **Post not live after its date:** check `~/ops/logs/blog-tick.log` on the edge node, then the latest `Publish scheduled blog posts` run, which runs the same script (skipped when `EDGE_RUNNER_ONLINE` is not `true`). If the build failed, the log names the frontmatter error. "Live but not on main" means the site has a post that `main` lacks: merge it, or deploy `main`.
- **Push rejected or repo not found:** confirm the right repo. Access to `buddywhitman/guaq-ai` is separate from resume-cv.
- **IndexNow 422:** the key may contain only letters, digits and dashes (fixed in #255).

## Traffic measurement

Blog pages load no PostHog in the browser (only GTM and Clarity, after consent). Since
Dec 2026 the dashboard records one server-side `blog_view` event per `/blogs` request
(`_track_blog_view` in `dashboard.py`, classifiers in `analytics.py`): `kind` (hub, tag, post,
markdown, feed, index_json), `slug`, `agent` / `agent_type` (browser, search_crawler,
ai_crawler, ai_search, ai_assistant, other_bot), `referrer_host` / `referrer_source`
(chatgpt, perplexity, claude, gemini, google, bing, linkedin, ..., internal, direct) and
`utm_source`. No cookie, no IP, no person profile: the distinct id is the constant
`blog-anonymous` and `$process_person_profile` is false, so it counts requests, not people.
Human readers: `agent_type = 'browser'`. GEO signal: `agent_type` in the `ai_*` types, and
`referrer_source` in chatgpt, perplexity, claude, gemini, copilot.

## Sources a writer may use (owner, 30 December 2026)

Any public source, quoted or cited, without asking: statutes and government text (indiacode.gov.in, official gazettes), court decisions, statistics
offices, company career pages and filings, news, research, and our own data. Three things still hold for every post: the quotation is exact and the
source is linked; a figure is one the writer has read, not one it remembers; and a post about law says it is information, not advice.

## The list page

`/blogs` shows the newest 24 posts (`BLOG_CARDS_TOP`) and a "Show all N posts" button. Every post is still linked in the HTML, for crawlers and for
readers without JavaScript. Laying out all of them kept a phone busy for a third of a second, and the time grew with each post.
