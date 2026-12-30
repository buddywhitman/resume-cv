---
type: note
title: "crawling conduct audit 2026 11 16"
---

> Part of the compliance pack, index: [README](README.md). Method: code read of `scraper/` at commit 20bdffdb plus `requirements.txt`; no production traffic was observed. Line numbers are as of that commit.

> **Update 2026-11-16:** code fixes for this document's findings are on the remediation branch; see [remediation-status-2026-11-16.md](remediation-status-2026-11-16.md) for what is closed. The text below is the audit as written, before the fixes.

# Crawling conduct audit, 2026-11-16

## Founder claims versus the code

| Founder claim | Verdict | Evidence |
|---|---|---|
| robots.txt disallow is respected | **DISAGREE** | The scraper never fetches or parses robots.txt. |
| Honest, identifying browser agent | **DISAGREE** | Every production scraper sends a spoofed Chrome User-Agent. No contact URL or email. |
| No proxies, no CAPTCHA solvers | **AGREE, with one caveat** | No proxy, rotating IP or CAPTCHA solver in code, requirements or deploy config. But `playwright-stealth` is applied, which is evasion tooling. |

The DDQ answer bank (`docs/gtm/ddq-answer-bank.md` lines 26-27) and `docs/gtm/ats-terms-review.md` lines 60-61 already say the first two are not true today. The founder statement conflicts with the repository's own prior position and with the code. Do not send a DDQ answer that repeats it.

## 1. robots.txt

- No `robotparser`, `RobotFileParser`, `Crawl-delay` or robots fetch exists anywhere in `scraper/*.py` (grep for `robots` returns only: a one-off sitemap pointer comment at `discover_ats_tenants.py:81`, `<meta name="robots">` tags in served HTML at `oauth_flow.py:514` and `dashboard.py:11474`, our own outbound `ROBOTS_TXT` at `dashboard.py:11807-11816`, and our own ToS clause at `legal_pages.py:29,724` forbidding robots against us).
- Consequence: disallowed paths are fetched. Known case: `api.smartrecruiters.com/robots.txt` is `User-agent: * / Disallow: /` (verbatim in `docs/gtm/ats-terms-review.md:29-30`); the scraper reads `/v1/companies/{id}/postings` on that host (296 boards, 107,226 active roles per that doc). Workday tenants set their own robots and are not checked.
- Lever `Crawl-delay: 1` is not parsed. Pacing is hard-coded instead (below).
- Mitigation claimed by the founder: SmartRecruiters approved data sharing on 2026-11-16. That is founder-reported, not verified, and covers one vendor only; it does not make the code robots-aware.

## 2. User-Agent strings actually sent

None identifies Guaq AI. All are browser look-alikes.

| Where | String (abridged) | Lines |
|---|---|---|
| Main shared httpx client | `Mozilla/5.0 (X11; Linux x86_64) ... Chrome/120.0.0.0 Safari/537.36` | `scraper.py:8373` |
| `BROWSER_UA` constant | Windows Chrome/120 | `scraper.py:185`, used at 3693, 3717, 3886, 3923 |
| Inline per-vendor literals | Windows Chrome/120, /122, /124 | `scraper.py:2516, 2964, 3052, 3232, 3384, 3555, 4035, 4234, 4396, 4518, 5811, 5911, 6001, 6682, 6928, 7022, 7104, 7189, 7283, 7595, 7746` |
| Bare `Mozilla/5.0` | | `scraper.py:5595, 5673, 5760` |
| Resolver | Chrome/120 | `target_resolver.py:27` |
| Offline and maintenance tools | Chrome UAs | `discover_targets.py:44`, `discover_ats_tenants.py:66`, `discover_campus_boards.py:41`, `probe_employer_boards.py:37`, `repair_targets.py:72`, `refresh_postings.py:41`, `backfill_descriptions.py:43`, `verify_targets.py:59`, `scripts/coverage/*.py` |
| Real Chrome binary | `chromium.launch(headless=True, channel="chrome")` | `scraper.py:8382` |

Honest identifiers exist only in non-ingestion tools: `scripts/maintenance/verify_stale_listings.py:43` (`EmployedLinkCheck/1.0; +https://jobs.guaqai.me`, a URL, no email) and `scripts/audits/seo_audit.py:24`. USAJOBS is sent a registered contact value by design (`scraper.py:5468-5474`).

The code comment at `scraper.py:182-185` states the rationale: several vendors "fingerprint the client rather than the headers", which is why a browser UA is used. That is a deliberate choice to present as a browser, so the claim "honest identifying agent" cannot be made.

## 3. Proxies, CAPTCHA, stealth, evasion

- Proxy: no `proxy=`, no `HTTP(S)_PROXY`, no rotating pool in `scraper/*.py`, `deployment/`, `env.example` or `ops/`. httpx 0.26 reads proxy env vars by default (`trust_env`), so the container environment should be confirmed empty on the edge node [FOUNDER/OPS to check `docker inspect job-scraper-worker`]. A mitmproxy CA mention in `mem0_store.py:21-25` is a developer-machine workaround, not scraping.
- Egress is a single home-LAN edge node IP; no IP rotation.
- CAPTCHA: no solver, no vendor SDK (2captcha, capsolver and similar). `risk_engine.py` mentions captcha only as a step-up for abusive signups.
- **Stealth: present.** `playwright-stealth==2.0.3` is a hard requirement (`requirements.txt:2`), imported at `scraper.py:63` and applied via `Stealth().apply_stealth_async(page)` at `scraper.py:6005, 6937, 7031, 7116, 7201, 7290` and `repair_targets.py:529-530`. This patches `navigator.webdriver` and related headless tells to look like a human browser. It is not a CAPTCHA solver or proxy, but it contradicts "honest identifying browser agent" and is exactly what a vendor's bot-detection terms prohibit. Applies to Playwright-driven targets only (Naukri-style and JS career pages), not the JSON API vendors.
- Reddit is read through public JSON with a browser UA (`scraper.py:5888-5915`).

## 4. Rate limiting and backoff (this part is reasonable)

- Global ceiling `SCRAPE_CONCURRENCY=12` (`scraper.py:132`), Playwright 4 (`:139`), description fetches 6 (`:160`), Workday pages 8 with 0.4 s delay (`:197`, `:164`).
- Per-vendor politeness: JazzHR and HiringThing global semaphores plus delays (`scraper.py:4750-4790`, `:5351-5401`); Taleo and BrassRing delays (`:3816`, `:3995`); 0.15 to 0.5 s sleeps between pages in most scrapers.
- 403/429 handling with `Retry-After` and exponential backoff on Workday and others (`scraper.py:2545-2575`, `3416-3434`); transport retries only on connect errors (`:8368`).
- Per-target failure backoff, never a disable: `backoff_hours` (`scraper.py:273`), `target_health`.
- Gap: no per-host global limiter outside JazzHR/HiringThing, and no `Crawl-delay` honoring. 12 concurrent targets may land on one vendor host (Greenhouse, Workday) at once.

## 5. Bypass and spoofing paths (exact list)

1. Robots bypass: all fetching (no check at all).
2. UA spoofing: all ingestion scrapers (section 2).
3. Headless-detection evasion: playwright-stealth on six Playwright flows plus `repair_targets.py`.
4. Explicit retry after 403 (WAF block) on Workday after a delay (`scraper.py:2545-2565`): honors the block as a rate signal rather than evading it; not an evasion.
5. `channel="chrome"` launches the real Chrome binary, which reduces headless fingerprint differences.

## Fixes that need code changes (do not apply from this pack)

1. Add a per-host robots.txt fetch/cache and `Crawl-delay` reader in the shared client path (`scraper.py` near `:8366-8376`, and `target_resolver.py:27`), log every decision, skip disallowed paths unless a recorded vendor permission (SmartRecruiters) exists in a config allowlist.
2. Replace the ingestion User-Agent with an identifying one, for example `EmployedBot/1.0 (+https://jobs.guaqai.me/bot; support@guaqai.me)`, via the single `BROWSER_UA` and the 20-odd inline literals (list in section 2). Publish `/bot` page.
3. Remove or gate `Stealth()` calls (`scraper.py:6005, 6937, 7031, 7116, 7201, 7290`, `repair_targets.py:529`) and drop `playwright-stealth` from `requirements.txt:2` unless counsel accepts it.
4. Add a per-host global concurrency cap.
5. Add an automated test asserting no Chrome-spoofing UA and a robots check, so the DDQ answer stays true.

## Interim honest DDQ wording

"The ingestion system does not currently check robots.txt and identifies itself as a standard browser. A remediation (robots check, identifying agent, removal of headless-evasion tooling) is planned [date]. No proxies, rotating IPs or CAPTCHA solvers are used. For SmartRecruiters, a data-sharing arrangement is [founder-reported, 2026-11-16]." [COUNSEL TO CONFIRM wording]
