---
type: note
title: "029 automated seo geo blog infrastructure"
---

# ADR 029 - Automated SEO/GEO Blogging Infrastructure

Status: accepted
Date: 2026-10-09

## Context

Organic search (SEO) and generative search engine optimization (GEO - ChatGPT Search, Perplexity, Claude, Google Gemini/AI Overviews) are critical growth engines for the **Employed by GuaqAI** platform (jobs.guaqai.me).

Previously, the platform had:
1. No dedicated content or engineering blog publishing architecture.
2. No machine-readable documentation of platform ingestion metrics or data architecture for LLM crawlers.
3. No automated schema-compliant JSON-LD publishing or instant index submission mechanisms.

To solve this (Issue #76), we needed a publishing subsystem with strict architectural constraints:
1. **Zero New Runtime Pip Dependencies**: Production containers at edge-node `192.168.1.200` are validated on every deploy with `check_image_deps.py`. Adding external packages like `markdown`, `mistletoe`, `pyyaml`, or `frontmatter` would fail automated deployments.
2. **Deterministic Pre-Compilation**: Builds must produce deterministic, reproducible artifacts (`blog_data.py`) with 0 runtime compilation latency and zero server boot overhead.
3. **Dual Content Ingestion (Human + LLM)**: Every article must be accessible as semantic HTML and clean GitHub-flavored Markdown (`/blogs/<slug>.md` and content negotiation via `Accept: text/markdown`).
4. **Rich Structured Data (E-E-A-T)**: Automatic emission of `BlogPosting`, `BreadcrumbList`, and `FAQPage` JSON-LD graphs with author credentials, job titles, and canonical platform URLs.
5. **Direct GEO Ingestion**: Full support for `/llms.txt`, `/llms-full.txt`, IndexNow instant notification, RSS 2.0 / Atom feed (`/blogs/feed.xml`), and machine-readable index (`/blogs/index.json`).

---

## Decisions

### 1. Zero-Pip Standard Library Markdown Compiler (`build_blogs.py`)
Implemented a standalone, pure standard library compiler in `scraper/scripts/maintenance/build_blogs.py`:
- Parses YAML frontmatter headers safely without `pyyaml` (handles nested arrays, scalars, and dictionaries).
- Validates frontmatter against `scraper/schemas/blog_post.schema.json`.
- Compiles Markdown into semantic HTML with:
  - Header slugification and auto-generated Table of Contents.
  - Responsive tables wrapped in `.table-wrap` with `.reftable` styling.
  - GitHub-style callouts (`> [!NOTE]`, `> [!TIP]`, `> [!IMPORTANT]`, `> [!WARNING]`).
  - Code blocks with inline "Copy" actions.
  - Word count and reading time estimation (at 200 wpm).
- Deterministically generates `scraper/blog_data.py` with sorted dictionaries and timestamps keyed off article modification dates.

### 2. Dual Presentation & Content Negotiation
In `scraper/dashboard.py`:
- Routes `/blogs/<slug>` serve responsive, styled HTML. If the client sends `Accept: text/markdown`, the server transparently responds with the raw Markdown.
- Direct endpoint `/blogs/<slug>.md` serves the raw Markdown with `Content-Type: text/markdown; charset=utf-8` and `X-Robots-Tag: noindex, follow`.
- Integrated an Action Toolbar atop every article with 1-click actions:
  - "Copy as Markdown"
  - "Download .md"
  - "Open in ChatGPT" (deep links prompt into `chatgpt.com/?hints=search&q=...`)
  - "Open in Claude" (deep links prompt into `claude.ai/new?q=...`)

### 3. SEO & GEO Discoverability Engine
- **JSON-LD Schema**:
  - `BlogPosting`: headlines, descriptions, author E-E-A-T, word count, dates, license, publisher.
  - `BreadcrumbList`: Home > Blogs > [Post Title].
  - `FAQPage`: Automatically emits `FAQPage` schema when articles contain structured FAQ frontmatter.
- **`llms.txt` and `llms-full.txt`**:
  - `/llms.txt` advertises the blog index and core platform capabilities.
  - `/llms-full.txt` inlines the full markdown text of all published articles for instant single-fetch indexing by frontier LLM models.
- **Sitemap & Robots**:
  - `generate_sitemap_xml()` dynamically indexes `/blogs` and all `/blogs/<slug>` posts with `<changefreq>weekly</changefreq>` and priority `0.8`.
  - `ROBOTS_TXT` explicitly includes `Allow: /blogs/` and links to `/sitemap.xml`.
- **Instant Indexing (IndexNow)**:
  - Serves key verification endpoint `/{INDEXNOW_KEY}.txt` (`employed-indexnow-4a8b792c68f1418e9508bf0304d44549.txt`).
  - Added `scraper/scripts/maintenance/ping_indexnow.py` to notify IndexNow search engines (Bing, Yandex, Seznam, Naver) immediately upon publication.

- **Short search titles and descriptions (rule, 2026-10-13)**: Bing Webmaster's Site Scan
  flagged long blog `<title>`s and meta descriptions. The headline can stay long, but what
  search engines show must not: a post whose `title` is over 60 characters needs a
  `seo_title` (60 max) in its frontmatter, and one whose `description` is outside 25-160
  characters needs an `seo_description`. `build_blogs.py` refuses to build a post that breaks
  either, so write them when you write the post. The page adds " | Employed" only when it
  still fits in 60 (`job_hubs.fit_title`). `python scripts/audits/seo_audit.py` checks every
  public page against the same limits after a deploy.

### 4. Responsive UI & Mobile Overflow Invariants
- Styled with pure high-contrast SaaS typography (matches platform minimalist aesthetic).
- Strict mobile overflow protection:
  - Header links collapsed into minimal layout on screens `< 900px`.
  - Blog post grid uses `1fr` column template on mobile devices.
  - Code blocks and data tables wrapped in `overflow-x: auto` containers with `min-width: 0`.
  - Verified across 320px, 360px, 390px, 768px, and 1280px via Playwright E2E suite (`test_blog_ui_e2e.py`).

---

## Consequences

- **Performance**: Zero runtime markdown parsing overhead. Pre-compiled `blog_data.py` imports as native Python structures, enabling sub-millisecond route response times.
- **Maintainability**: Blog authors can write native Markdown articles in `scraper/content/blogs/`. Running `python scraper/scripts/maintenance/build_blogs.py` recompiles all artifacts.
- **Deploy Safety**: `blog_data.py` is included in both `deploy.ps1` and `.github/workflows/scraper-ci.yml`, validated continuously by `test_deploy_manifest.py`.
