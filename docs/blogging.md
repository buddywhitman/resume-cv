# Blogging runbook (jobs.guaqai.me)

How a post gets from a Markdown file to jobs.guaqai.me/blogs. Design rationale: [ADR 029](adr/029-automated-seo-geo-blog-infrastructure.md).

These posts live in **this repo** (`buddywhitman/resume-cv`). The separate guaqai.me blog is in `buddywhitman/guaq-ai` and is not covered here.

## Pipeline

1. A post is a Markdown file `scraper/content/blogs/YYYY-MM-DD-<slug>.md` with YAML frontmatter.
2. `python scraper/scripts/maintenance/build_blogs.py` validates every post against `scraper/schemas/blog_post.schema.json` and compiles them into `scraper/blog_data.py`. A post whose `published_at` is in the future is withheld from that build.
3. `.github/workflows/blog-publish.yml` runs hourly (minute 7) on the edge-node self-hosted runner. It checks out `main` fresh (no `git pull` needed on the edge node), rebuilds `blog_data.py`, and if the file changed it commits to `main`, deploys with `EDGE_LOCAL=1 scripts/deploy_manual.sh`, and pings IndexNow.
4. When nothing is due the run ends with "Nothing due". When no scheduled posts remain it also raises the warning "Blog queue empty".

A post is therefore live within about 30 minutes of its `published_at`.

## Adding a post (anyone with push access to resume-cv)

1. Copy an existing file in `scraper/content/blogs/` and edit it. Required frontmatter: `title`, `slug`, `description`, `published_at`, `author`, `tags`, `category`.
2. SEO limits (the build refuses violations): a `title` over 60 characters needs `seo_title` (max 60); a `description` outside 25-160 characters needs `seo_description`.
3. Do not invent metrics. State only what the data supports.
4. Validate locally: `python scraper/scripts/maintenance/build_blogs.py`.
5. Commit the `.md` and the regenerated `scraper/blog_data.py`, then push to `main` (not protected) or open a PR.
6. Check the next hourly run: `gh run list --repo buddywhitman/resume-cv --workflow blog-publish.yml`.

## Troubleshooting

- **Post not live after its date:** check the latest `Publish scheduled blog posts` run. If `EDGE_RUNNER_ONLINE` is not `true` the job is skipped; if the build failed, the log names the frontmatter error.
- **Push rejected or repo not found:** confirm the right repo. Access to `buddywhitman/guaq-ai` is separate from resume-cv.
- **IndexNow 422:** the key may contain only letters, digits and dashes (fixed in #255).
