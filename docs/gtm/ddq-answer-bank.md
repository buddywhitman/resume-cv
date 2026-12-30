---
type: note
title: "ddq answer bank"
---

> Part of the GTM pack, issues #227 and #228. Index: [README](README.md). Template: FISD Alternative Data Council DDQ (2024).

# DDQ answer bank (draft, counsel review required before any send)

Each answer states what is true today. Where the truthful answer is unfinished it says so
and carries a `[STATUS]`; do not soften it. Re-verify on the day it is used.

## Company and product
| Question | Answer | State |
|---|---|---|
| What does the Data contain? | Public job postings read from employers' own applicant-tracking systems, a daily per-company panel of counts by function, seniority, country, city, skill and stated visa, reviewed ticker mapping, and sector/industry labels (sourced GICS/ICB/NSE or labelled inferred). Delivered by REST API and as daily Parquet with a sha256 catalog. | true |
| Is it derived from MNPI or inside information? | No. Inputs are postings the employer has published. Nothing is read from behind a login. | true; `[FOUNDER: counsel to approve wording]` |
| Does it contain personal information? | Postings may name a recruiter or contact. `[TO VERIFY: what fields are stored and what is stripped before a feed is licensed.]` | open |
| Entity and jurisdiction | Guaq AI Private Limited, India. `[FOUNDER: registered address, CIN]` | true |
| Data protection law | India DPDP Act and Rules 2025 apply to user accounts; position on publicly posted recruiter details pending counsel (docs/gtm/india-fundraising-and-structure.md). | open |
| How is the Data delivered and who can access which part? | `/v1/intel/*` over an organisation API key (trial orgs: 30 days of history, 500 calls a day); `/v1/datasets` Parquet for team and enterprise orgs only. Entitlements are enforced in code (`organizations.TIERS`). Keys are per organisation and revocable. | true |
| Are labels or classifications inferred? | Sector and industry are sourced where a reviewed index source exists and labelled `inferred:*` otherwise; the two are never mixed unless the user asks. Tagging is deterministic, no language model. | true |
| Do you use generative AI on the Data? | Tagging and classification are deterministic pattern matching, no language model (docs/classification.md). `[TO VERIFY: any model use elsewhere in the pipeline.]` | true; verify |
| History | Panel since 2026-09-06, 86 days as of 2026-12-09 `[LEDGER]`. Source postings retained since 2026-07 `[LEDGER: earliest scraped_at]`. | true |
| Point-in-time | `asof_ts` and `knowledge_ts` stored; backfilled rows are flagged; a dated restatement log is kept. | true |

## Collection and web scraping (Appendix 2)
| Question | Answer | State |
|---|---|---|
| Do you collect through web scraping or automated harvesting? | Yes: automated reads of public career-site endpoints and public JSON job-board APIs. | true |
| Do you scrape paths disallowed in robots.txt? | No. Every request is checked against the host's robots.txt (cached 24 hours) and disallowed paths are skipped and logged; Crawl-delay is honored. The one exception is a vendor that has given written permission (SmartRecruiters, approved 2026-11-16, founder-reported). `[FILE the written approval in the data room. Answer true only after the branch that ships crawl_policy.py (PR #278) is deployed.]` | true after deploy |
| Can sites identify and contact you? | Yes. Every request sends `EmployedBot/1.0 (+https://jobs.guaqai.me/bot; support@guaqai.me)`; the /bot page explains what the crawler reads and how to block it by robots.txt or by email. `[Answer true only after PR #278 is deployed.]` | true after deploy |
| Do you use proxies, anonymising proxies, onion routing, CAPTCHA services? | No proxies, rotating IPs or CAPTCHA solvers appear in the code or deploy files (audit 2026-11-16); ingestion runs from one fixed edge-node address. Disclose: headless-browser sessions for JavaScript-rendered careers pages apply the `playwright-stealth` library, which masks headless-browser signals (they still send the EmployedBot User-Agent and obey robots.txt). Do not answer "no bot-detection evasion". `[TO VERIFY: container env for proxy variables.]` | true, with disclosure |
| Do you analyse the terms of the sites you read? | Source-by-source review started 2026-10-16 for the largest vendors (docs/gtm/ats-terms-review.md); four vendors not yet reviewed. | in progress |
| How do you comply with terms of use? | Greenhouse and Lever document public read access and are read within it. SmartRecruiters: data sharing reported approved by the founder on 2026-11-16 (written approval and scope to be filed). Workday: counsel opinion pending. Others: per the review. Do not claim compliance with every vendor's terms. | in progress |
| Third-party dependencies or access restrictions that could affect use? | A small number of vendors carry most volume (see source breakdown in the ledger); access terms are under review as above. A single edge host runs ingestion `[FOUNDER: DR facts]`. | true |
| Service providers for collection? | No paid scraping vendor appears in the code or requirements (audit 2026-11-16). `[FOUNDER: confirm none used manually]` | partial |

## Legal, regulatory, operations
| Question | Answer | State |
|---|---|---|
| Litigation, enforcement, cease-and-desist letters | None to date (founder-reported 2026-11-16; counsel confirmation for the data room). | founder-reported |
| Subprocessors | Clerk (authentication), Dodo Payments (billing), Resend (email, Tokyo), PostHog (analytics), Sentry (errors, US), Axiom (logs), Cloudflare (edge), plus Microsoft Clarity, Google Tag Manager and Telegram (docs/compliance/subprocessors-2026-11-16.md). `[TO VERIFY: DPAs]` The privacy policy now lists the same set and the destinations (PR #278). Clarity and GTM load only after the visitor accepts a consent banner. | draft |
| Security and incident response | Inbound reports go to support@guaqai.me and are triaged with a standard reply; a false-alarm MCP bug report was handled this way (founder-reported 2026-11-16). `/.well-known/security.txt` is published. A breach-response runbook is written (docs/compliance/breach-response-runbook.md; tabletop test not yet run). Raw IPs, device ids and audit user-agents are purged on a 90 to 180 day schedule; account deletion covers the personal-data tables; secrets (Telegram bot token) are encrypted and invite tokens hashed (PR #278, after deploy). `[FOUNDER: backups, restore test, disk encryption]` | partial |
| Uptime and support | `[FOUNDER 2026-11-16: 99.95% offered in Enterprise agreements. Not supportable today: one home-LAN edge node, a roughly six-hour outage on 2026-11-05, no external uptime probe (docs/compliance/ddq-closure-2026-11-16.md). Recommend quoting a lower target until a 30-day external measurement exists; do not state 99.95% as achieved.]` | **open, risk** |
| Exclusivity and redistribution | Standard terms: licence for internal use, no redistribution or resale, no exclusivity granted (founder-reported 2026-11-16). `[FOUNDER: clause text from counsel]` | founder-reported |
| Contractual covenants | Willing to covenant no MNPI and no information in breach of a third party's duty (founder-confirmed 2026-11-16). `[COUNSEL: covenant text]` | draft |

## Maintenance
Version this file; date each answer; keep a diff in the data room. Never reuse an answer
across vendors-of-record without re-checking the state column.
