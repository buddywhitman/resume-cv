---
type: note
title: "ddq closure 2026 11 16"
---

> Part of the compliance pack, index: [README](README.md). Walks every open row of `docs/gtm/ddq-answer-bank.md` (46 lines, read 2026-11-16) against the evidence in this pack. Items marked **founder-reported** were stated on 2026-11-16 and are not independently verified.

# DDQ closure

Legend: CLOSED = evidence settles it; PARTIAL; OPEN.

| DDQ row (line) | Result | Evidence and what is still needed | Who acts |
|---|---|---|---|
| Does it contain personal information? (13) | PARTIAL | `jobs` has no description or notes text; 216 `url` and 173 `title` values contain email-shaped strings, 242 `mailto:` URLs (aggregates, see PII inventory). Answer can state "stored fields are structured; a small fraction contain contact emails; policy position pending counsel". Need decision to strip or exclude from licensed feeds. | Founder, counsel; code change to strip (ingestion at `JobPosting.__post_init__`, see `docs/data-quality.md`) |
| Data protection law (15) | PARTIAL | DPDP gap analysis done: 5 GAP, many PARTIAL. Position on public recruiter data still needs counsel. | Counsel |
| Gen-AI on the Data (18, "verify") | PARTIAL | `requirements.txt` has no LLM SDK; `resume_parser.py` is regex/dictionary only (per comments); `mem0_store.py` uses a local model for developer memory, 4 rows in `mem0.memories`. Not exhaustive across `ops/`. | Founder to confirm |
| Scrape paths disallowed in robots.txt? (26) | **OPEN, and the answer is "yes, today"** | Code has no robots check (crawling audit section 1). SmartRecruiters "data sharing approved" is founder-reported; need a copy of the written approval. Remediation needs code. | Founder (agreement copy), engineering |
| Can sites identify and contact you? (27) | **OPEN, answer is "no"** | Spoofed Chrome UA everywhere (crawling audit section 2). Needs identifying UA plus `/bot` page. | Engineering |
| Proxies, CAPTCHA services? (28) | CLOSED (with caveat) | No proxy, rotating IP or CAPTCHA solver in code or deploy files. Single home-node IP. Caveats: playwright-stealth is used; container env not inspected for proxy variables. | Founder to run `docker inspect` check and decide on stealth |
| Analyse terms of sites (29), comply with terms (30) | PARTIAL | `docs/gtm/ats-terms-review.md` exists; four vendors unreviewed; Workday needs counsel. SmartRecruiters now founder-reported approved. | Counsel |
| Third-party dependencies (31) | PARTIAL | Single edge node on home LAN; Nov 5 outage (below). Need DR facts: backups, restore test, off-site copy. | Founder |
| Service providers for collection (32) | PARTIAL | The collection path uses no paid scraping vendor in code (no Bright Data or similar SDK in requirements). Infrastructure: Cloudflare tunnel, GitHub Actions. Confirm no external scraping service used manually. | Founder |
| Litigation, C&D (37) | OPEN, founder-reported "none to date" | Not verifiable from code. Record as founder-reported with date; ask for written confirmation from counsel for the data room. | Founder |
| Subprocessors (38) | PARTIAL | Inventory now exists (subprocessors doc): list is ten, not seven (add Clarity, GTM, Telegram). Regions known for Resend (Tokyo) and Sentry (US); others unverified. DPAs not seen. | Founder |
| Security and incident response (39) | PARTIAL, founder-reported | Inbound reports go to support@guaqai.me and a false-alarm MCP bug report was triaged with a standard reply (founder-reported). No written incident policy, no breach runbook, no backup evidence. Incident write-up exists for 2026-11-05 (`docs/deployment/edge_node.md:188-215`). Needs a short written policy and a breach plan (DPDP row 12). | Founder, engineering |
| Uptime and support (40) | OPEN, risk | 99.95% offered in Enterprise agreements (founder-reported). See availability below. | Founder |
| Exclusivity and redistribution (41) | OPEN, founder-reported "standard terms" | Needs the actual clause text. | Founder, counsel |
| Contractual covenants (42) | PARTIAL, founder-reported willing | Covenant text pending counsel. | Counsel |
| MNPI (12) | PARTIAL | Code supports "public postings only"; wording needs counsel approval. | Counsel |
| History (19) | PARTIAL | `jobs.scraped_at` earliest 2026-07-22 (`min` aggregate on production) matches "since 2026-07". | none |

## Availability (item 40): what can be said about the last 30 days

Measured source: Axiom dataset `employed-server`, `kind == "http"` events by day. The licence limit allows about 31 days (2026-10-17 to 2026-11-16).

- Request volume was non-zero every day: 358,292 requests; 5,963 responses with status 500 or above (1.66% of requests, 5xx counted per request, not per time).
- 5xx concentrated on four days: Oct 27 (1,378), Oct 31 (2,301), Nov 1 (2,186), Nov 5 (95). Oct 28 shows a volume dip (3,768 against a typical 10,000 to 15,000), consistent with partial downtime or a gap, not proven.
- The 2026-11-05 incident (`edge_node.md:188`): about 6 hours with no database. The dashboard answered `/` and some profile calls with 200 or 503 during it, so HTTP logs under-count the outage. Six hours is 0.83% of a 30-day month, so **measured availability for the last 30 days is at most about 99.2% on that incident alone**, against a 99.95% target (which allows about 21.9 minutes a month, or about 4.4 hours a year in total).
- No uptime monitor evidence: Sentry organization has no verified uptime monitors checked here (the read returned only the organization); the Axiom monitor "Employed: dashboard has no database" was created after Nov 5 and is not a continuous availability measure. Without an external probe, the true figure is **unmeasured**.
- Risk: a single home-LAN node, one Postgres, no standby. Offering 99.95% with service credits is a contractual exposure. Recommend a lower offered target (for example 99.5% best effort, measured by an external probe) or an SLA that excludes planned maintenance and defines credits [COUNSEL TO CONFIRM], and start an external uptime probe now so a 30-day figure exists.

## Statements to record as founder-reported (not verified)

- SmartRecruiters approved data sharing (2026-11-16): obtain the written approval and its scope (which endpoints, volume, redistribution).
- No litigation to date.
- Security and incident response reports at support@guaqai.me; a false-alarm MCP bug report was triaged with a standard reply.
- 99.95% availability offered in Enterprise agreements.
- Standard exclusivity and redistribution terms.
- Willing to covenant no MNPI.
