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
| History | Panel since 2026-09-06, 63 days as of 2026-11-15 `[LEDGER]`. Source postings retained since 2026-07 `[LEDGER: earliest scraped_at]`. | true |
| Point-in-time | `asof_ts` and `knowledge_ts` stored; backfilled rows are flagged; a dated restatement log is kept. | true |

## Collection and web scraping (Appendix 2)
| Question | Answer | State |
|---|---|---|
| Do you collect through web scraping or automated harvesting? | Yes: automated reads of public career-site endpoints and public JSON job-board APIs. | true |
| Do you scrape paths disallowed in robots.txt? | `[STATUS: not measured. The scraper has no robots.txt check today. api.smartrecruiters.com disallows generic crawlers; a data-sharing agreement has been requested and is pending. A logged per-host check is planned.]` | **open, do not answer "no"** |
| Can sites identify and contact you? | `[STATUS: the scraper sends a generic browser User-Agent today. An identifying User-Agent with a contact address is a pending decision.]` | **open** |
| Do you use proxies, anonymising proxies, onion routing, CAPTCHA services? | `[TO VERIFY: confirm by code and infrastructure review before answering.]` | open |
| Do you analyse the terms of the sites you read? | Source-by-source review started 2026-10-16 for the largest vendors (docs/gtm/ats-terms-review.md); four vendors not yet reviewed. | in progress |
| How do you comply with terms of use? | Greenhouse and Lever document public read access and are read within it. SmartRecruiters: data-sharing agreement requested. Workday: counsel opinion pending. Others: per the review. | in progress |
| Third-party dependencies or access restrictions that could affect use? | A small number of vendors carry most volume (see source breakdown in the ledger); access terms are under review as above. A single edge host runs ingestion `[FOUNDER: DR facts]`. | true |
| Service providers for collection? | `[TO VERIFY]` | open |

## Legal, regulatory, operations
| Question | Answer | State |
|---|---|---|
| Litigation, enforcement, cease-and-desist letters | `[FOUNDER: none known / disclose]` | open |
| Subprocessors | Clerk (authentication), Dodo Payments (billing), Resend (email), PostHog (analytics), Sentry (errors), Axiom (logs), Cloudflare (edge). `[TO VERIFY: contracts and DPAs]` | draft |
| Security and incident response | `[FOUNDER: policy, access controls, backups, incident history]` | open |
| Uptime and support | `[FOUNDER: targets]` | open |
| Exclusivity and redistribution | `[FOUNDER: stance]` | open |
| Contractual covenants | Willing to covenant no MNPI and no information in breach of a third party's duty. `[FOUNDER: counsel text]` | draft |

## Maintenance
Version this file; date each answer; keep a diff in the data room. Never reuse an answer
across vendors-of-record without re-checking the state column.
