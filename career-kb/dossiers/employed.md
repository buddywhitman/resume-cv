# Employed by Guaq AI

```yaml
id: employed
org: guaq_ai
role_held: Founder and sole engineer. Every line of scraper/, the plugins and the infrastructure.
period: 2023-10 -> present (665 commits)
tracks: [swe, backend, data-eng, platform, full-stack, ai-eng, product, founding-engineer, devops]
tier: S
links:
  live: https://jobs.guaqai.me
  repo: https://github.com/buddywhitman/resume-cv (scraper/)
  plugins: https://github.com/Guaq-AI/employed-plugins
  npm: https://www.npmjs.com/package/employed-mcp
  mcp: https://jobs.guaqai.me/mcp
```

## 1. Context

Job boards and aggregators show stale, duplicated and mis-tagged listings, and they miss most
employers outside big tech. Employed reads postings straight from each employer's own
applicant-tracking system, re-checks that every one is still live, and tags each by domain,
seniority, location scope, work mode and visa signal. A person's feed then contains only the
roles they can actually apply for. The hard part is completeness *with* accuracy: more rows are
worthless if they're fabricated, duplicated or stale.

## 2. What I owned

All of it: ingestion, discovery, classification, ranking, the feed engine, auth, payments,
abuse scoring, the B2B portal, the public API and MCP server, agent plugins on every
marketplace, SEO/GEO, CI/CD, deployment and observability. No team. The one caveat: AI coding
agents did much of the typing (Claude Code, Codex, Gemini all have config in the repo). The
architecture, the ADRs and the debugging decisions are yours. Say so when asked.

## 3. Architecture

```mermaid
flowchart LR
  subgraph Discovery
    V[Vendor tenant directories<br/>JazzHR, HiringThing] --> C[Candidate boards]
    I[ATS URLs inside ingested rows] --> C
    C --> VF{verify_targets:<br/>answers its API<br/>and returns live roles?}
  end
  VF -- yes --> T[(targets.json<br/>14,395 boards)]
  T --> S[scraper.py<br/>~35 ATS integrations + Playwright<br/>concurrent, DNS pre-check, backoff]
  S --> Q[JobPosting.__post_init__<br/>quality gate: title clean,<br/>URL validation, role-noun check]
  Q --> E[enrich: deterministic tagger<br/>226-node taxonomy, seniority,<br/>location scope, visa inference]
  E --> DB[(PostgreSQL<br/>fingerprint = sha1 of URL)]
  DB --> H[target_health<br/>drift classification] --> S
  DB --> F[feed_index.py<br/>in-memory feed engine]
  F --> W[Web app<br/>Clerk, Dodo, PostHog]
  F --> API[/v1 API, CLI, remote MCP<br/>OAuth 2.1 + PKCE + DCR/]
```

| Decision | Alternatives rejected | Why |
|---|---|---|
| Deterministic regex/taxonomy tagging at ingest, no LLM in the classification path (ADR 011) | LLM classification per row | Cheap enough for every row on every scrape. Failures show up in a diff and get fixed there. Fully reproducible. |
| A posting's identity is its apply URL (ADR 020) | `sha1(target:url:title)`, `(company, title)`, `(company, title, location)` | The old key made 6,429 duplicates. Title-based dedup would have deleted 10,077 real requisitions (Cisco has 30 distinct "Software Engineer, Bangalore" URLs). |
| Add a board only after it proves live (ADR 015/019/022) | Guess `{company}.com/careers`, search-engine fallback | Guessing is how 3,335 of 4,962 targets came to point at hosts that don't resolve |
| Backoff, never disable (ADR 018) | Disable broken targets | A board that recovers comes back by itself. Broken ones stop eating the scrape budget. |
| Composite risk score (ADR 023) | Hard two-device cap with permanent suspension | The old rule had never run, and if it had, a Chrome update or a trip abroad would have suspended paying users |
| In-memory feed index | A SQL query per filter click | Every feed request answered from memory; SQL pushdown only for the profile's exact set |

## 4. Hard problems

### Most of the target list was fabricated, and the resolver kept re-fabricating it
- **Symptom:** the Playwright scraper reported 6% OK across 4,562 targets. It looked like a broken scraper.
- **Diagnosis:** the targets themselves were invented (`global-enterprise-2394.com`, `10x-genomics.com`): 3,335 of 4,962 hostnames didn't resolve (ADR 015). After cleanup, the next scrape re-added junk such as `https://new folder (3).com`. The real source was `target_resolver.sync_targets()`, which ran on every scrape and fell back to `https://{company}.com` and to the first Yahoo result (ADR 022).
- **Fix:** deleted both fallbacks. Every new target must now answer its own ATS API and return live roles before it's written. Discovery switched to evidence: ATS URLs already in ingested rows, plus vendor tenant directories.
- **Result:** the catalogue grew from 2,143 verified entries to 14,395. The live index now holds 616K postings, 92% of them re-confirmed in the past week.

### Seed-bound discovery could never see whole vendors
- **Symptom:** JazzHR (`applytojob.com`) appeared in 0 of 386,014 live rows.
- **Diagnosis:** URL mining only reaches boards that some ingested posting already links to.
- **Fix:** read the tenant directories ATS vendors publish for search engines, then verify each tenant on its own. HiringThing is white-labelled across 55 registrable domains, so the host can only come from the vendor's sitemap. Guessing isn't even possible.
- **Result:** 7,073 JazzHR and 4,575 HiringThing employers added. 91% passed on the first batch, and 34 lapsed tenants were correctly refused. These are restaurants, dealerships and home-care agencies that no other source reaches.

### Duplicates and over-dedup
- **Symptom:** 13% of the feed was duplicates. One Toast error page was stored 23 times under 23 titles.
- **Fix:** fingerprint = `sha1(url)`, after measuring what title-based keys would have deleted (ADR 020).
- **Result:** 6,429 duplicates removed across 5,850 URLs, with no real requisitions lost.

### Preferences collected and then ignored (three times)
- **Symptom:** a user whose only stated preference was "Internship" got a feed topped by a mid-level ML role.
- **Fix (ADR 025):** replaced 18 flat domains with a 226-node category tree. Rule: every onboarding axis needs both a SQL pushdown and a scorer term, and a persona feed audit test enforces it.
- **Result:** `test_persona_feeds_e2e` builds real onboarding profiles and checks every returned row against what that person is eligible for.

### CI too slow to keep green
- **Fix (ADR 027/028):** consolidated to 2,094 tests in modular runners. The DB-free unit tier (~1,950 tests in ~25 s) is split from the integration and Playwright tiers. Added Playwright browser caching and cancel-in-progress on non-main branches.

## 5. Metrics

| Metric | Value | Grade | Source |
|---|---|---|---|
| Live postings | 616,381 | V | Employed API `count_jobs`, 2026-10-26 |
| Re-confirmed live in the last 7 days | 566,198 (92%) | V | `count_jobs seen_after=2026-10-19` |
| India postings | 50,283 | V | `count_jobs location_scope=india` |
| Employer boards configured | 14,395 (JazzHR 7,073; HiringThing 4,575; custom 1,342; Greenhouse 226; SmartRecruiters 204; Workday 157; SuccessFactors 87; Ashby 61; ...) | V | `scraper/targets.json` |
| ATS / board integrations | ~35 types | V | `targets.json` |
| Taxonomy | 226-node category tree | R | `docs/classification.md` |
| Fabricated targets removed | 3,335 of 4,962 non-resolving hosts | R | ADR 015 |
| Duplicates removed | 6,429 rows across 5,850 URLs | R | ADR 020 |
| Code | ~98K lines Python + 16.7K HTML/JS | V | `git ls-files` |
| Tests | 225 modules, 2,683 test functions; 15 Playwright suites; 18 integration suites | V | `scraper/tests` |
| ADRs | 30 | V | `docs/adr` |
| npm `employed-mcp` | 620 downloads in 30 days | V | api.npmjs.org |
| Traffic (90 days) | 1,029 visitors, 1,287 sessions, 5.6 min average session, 25% bounce | V | PostHog |
| Lighthouse (mobile) | SEO 100, A11y 96, Perf 69 | R | `docs/handoff.md` |
| Signups, paid users, MRR, MCP calls/week | **to collect** | U | Clerk, Dodo, PostHog |

## 6. Bullet bank

- `[swe,backend,data-eng] [2-line] [616K, 14,395, 92%]` Built Employed (jobs.guaqai.me), a live index of 616K+ job postings read straight from 14,395 employer applicant-tracking boards across ~35 ATS integrations, with 92% re-verified live every week.
- `[data-eng,platform] [2-line] [3,335, 14,395]` Traced 3,335 dead targets to a resolver that guessed hostnames on every run. Replaced guessing with verify-before-write discovery from ATS vendor tenant directories and ingested URLs, growing coverage from 2.1K to 14.4K verified employer boards.
- `[data-eng,backend] [1-line] [6,429]` Made the apply URL a posting's identity, removing 6,429 duplicate rows without deleting real requisitions. Title-based keys would have deleted 10,077.
- `[backend,platform,security] [2-line]` Shipped the commercial layer solo: Clerk auth, Dodo payments with webhook-only plan writes, a composite abuse-risk engine that replaced a never-wired device cap, and a B2B hiring-intelligence portal.
- `[ai-eng,platform] [2-line] [620/mo]` Published a remote MCP server (OAuth 2.1, PKCE, dynamic client registration, MCP Apps result widget) with agent plugins for Claude, ChatGPT, Copilot, Cursor and Gemini, plus an npm CLI/MCP package (620 downloads/month).
- `[ml,search] [1-line] [226]` Designed deterministic, auditable classification (a 226-node taxonomy, seniority ladder, location scope, visa inference labelled as inference), with persona-feed audits checking that every returned row is one the user is eligible for.
- `[devops,platform] [1-line] [2,094 tests]` Consolidated CI to 2,094 tests across fast, integration and Playwright tiers, with caching and concurrency control, auto-deploying to an edge node behind Cloudflare.
- `[founding-engineer,product] [1-line]` Wrote 30 architecture decision records covering every reversal (fabricated data, unwired features, dedup keys), so the system's reasoning survives handoff.

## 7. Keyword map

| Track | Keywords |
|---|---|
| Backend / SWE | Python, PostgreSQL, REST API, OAuth 2.1, webhooks, concurrency, rate limiting, caching, in-memory index, testing, CI/CD |
| Data engineering | web scraping, Playwright, ETL, ingestion, deduplication, data quality, backfill, idempotency, schema migrations |
| AI engineering | MCP, Model Context Protocol, agent plugins, tool design, ChatGPT Apps SDK, LLM evals, agent skills |
| Search / ranking | TF-IDF, relevance, taxonomy, classification, faceted search, filters |
| Platform / DevOps | Docker, GitHub Actions, Cloudflare, Sentry, Axiom, PostHog, edge deployment, observability |
| Product / founder | 0→1, pricing, payments, B2C + B2B, SEO, GEO, growth |

## 8. Interview prep

- **60-second pitch:** "I built a job index that reads directly from about 14,000 employers' applicant-tracking systems instead of scraping aggregators. It holds about 616K live postings, 92% re-verified weekly. What I'm proudest of is the accuracy work: I found most of my early target list was fabricated by my own resolver, ripped out every guessing path, and switched to discovery that only keeps a board after it proves it's live. That took coverage from 2K to 14K employers."
- **5-minute deep dive:** discovery and verification → URL-identity dedup → deterministic tagging and why there's no LLM in that path → feed engine → MCP/OAuth.
- **Likely questions:**
  - Why no LLM for classification? (Cost per row on every scrape, reproducibility, failures fixable in a diff. LLMs are for the agent surface, not the data.)
  - How do you know a posting is live? (Re-seen on each scrape; `seen_after` windows; backoff schedule.)
  - Scaling limits? (Single edge node; in-memory index; next step would be sharding by location scope.)
  - Where is AI-generated code a risk? (ADR 013/023 found features that were written but never wired. The fix was a check that diffs what's imported against what's called, plus E2E tests that confirm the wiring.)
- **Weaknesses to own:** small user base so far; one-person bus factor; security headers being stripped at the Cloudflare edge (handoff blocker 2); heavy use of AI coding agents.
