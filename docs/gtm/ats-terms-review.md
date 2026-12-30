---
type: note
title: "ats terms review"
---

> Part of the go-to-market material for issue #227. Index: [CLAUDE.md](../../CLAUDE.md). Companion: [high-finance-research.md](high-finance-research.md).

# ATS vendors: terms-of-use and robots.txt review

Reviewed 2026-10-16. **This is a factual inventory for counsel, not legal advice.** Primary sources
were read where they could be fetched; where only a search summary was available the row says so.
Volumes are active roles by `target_health.scrape_method` on production the same day.

## Summary

| Vendor | Active roles | Boards | How we read it | Official stance on public reads | robots.txt on the host we hit | Risk |
|---|---|---|---|---|---|---|
| Workday | 189,480 | 322 | tenant career sites (`*.myworkdayjobs.com`), JSON endpoints | Workday's own site terms and end-user agreement prohibit scraping, data mining and bypassing robots.txt; scope for customer-hosted career sites is unclear | tenant file allows the career-site path, disallows internal paths (one tenant read) | **High, needs counsel** |
| SmartRecruiters | 107,226 | 296 | public `api.smartrecruiters.com/v1/companies/{id}/postings` | Docs describe the Posting API as authenticated (API key or OAuth); the unauthenticated endpoint answers 200 (one request verified) but is not documented as public | **`User-agent: * / Disallow: /`**, only LinkedInBot allowed `/v1/companies/` | **High** |
| JazzHR | 85,267 | 6,722 | tenant pages on `*.applytojob.com` | Customer terms bar reverse engineering and non-internal use by customers; no applicant or visitor rule found | tenant file disallows only `/cb` (two SEO bots fully); advertises Google-for-Jobs sitemaps | Low to medium |
| Greenhouse | 33,182 | 342 | public Job Board API | Documented: "Job Board data is publicly available, so authentication is not required for any GET endpoints" | disallows only `/embed/` | **Low** |
| HiringThing | 20,015 | 4,056 | white-labelled HTML | **Not reviewed** | not reviewed | Unknown |
| SuccessFactors | 17,469 | 86 | customer-hosted domains | **Not reviewed** (SAP API policy applies) | not reviewed | Unknown |
| Phenom | 16,260 | 14 | customer-hosted domains | **Not reviewed** | not reviewed | Unknown |
| Oracle | 8,528 | 15 | customer-hosted domains | **Not reviewed** | not reviewed | Unknown |
| Lever | 8,142 | 69 | public Postings API | Documented: "all job postings in the `published` state are publicly viewable"; intended for display on the customer's site | `Allow: /` with **`Crawl-delay: 1`** | **Low** |
| Ashby | 8,051 | 134 | public posting API (`api.ashbyhq.com/posting-api/job-board/{org}`) | Documented as a public, unauthenticated postings endpoint; `jobs.ashbyhq.com/robots.txt` disallows `/api/` on the *careers* host | API host does not serve a robots.txt (401) | Low to medium |

About half of all active roles (296,706 of roughly 600k) sit in the two high-risk rows.

## Findings by vendor

### SmartRecruiters (highest practical exposure)
- `api.smartrecruiters.com/robots.txt` is, verbatim: `User-agent: LinkedInBot / Allow: /v1/companies/ / User-agent: * / Disallow: /`.
  Any other crawler is disallowed everywhere on that host. We are another crawler and use the host.
- The developer documentation describes the Posting API as available with an API key or OAuth 2.0
  client credentials and says any use of the APIs is governed by the SAP API Policy (not read in
  this pass). The same documentation calls it the API for customers to build their own career sites.
- The unauthenticated public endpoint responds 200; it is not described as a public interface.
- The candidate terms prohibit harvesting other users' data and automated access to user content;
  they address candidate accounts, not employer postings.
- **Why it matters**: this is the second-largest source and the single clearest answer to the
  DDQ question "does the Company scrape paths disallowed in robots.txt".

### Workday
- Workday's [site terms](https://www.workday.com/en-us/legal/site-terms.html) and
  [end-user agreement](https://www.workday.com/en-us/legal/end-user-agreement.html) (section 4.3,
  per a search summary) prohibit data mining, robots and scraping, bypassing robots.txt and using
  applications that interact with the Sites without written consent. They define the "Sites" as
  Workday's own; the page text was only partly retrievable, so scope for `*.myworkdayjobs.com`
  career sites hosted for customers was not confirmed.
- One tenant's robots.txt (`nvidia.wd5.myworkdayjobs.com`) allows its career-site path and
  disallows internal paths and refresh facets. The rule for the JSON path we call was not verified.
- Tenants set their own robots rules, so this needs a per-tenant check, not one answer.

### JazzHR, Greenhouse, Lever, Ashby
- Greenhouse and Lever document public read access and publish permissive robots files. Honour
  Lever's `Crawl-delay: 1` (one request a second per host).
- JazzHR's terms govern customers. Its tenant robots.txt is permissive and it publishes search
  feeds for crawling.
- Ashby documents the public postings endpoint; confirm the exact host and path we call against
  its documentation, because the careers host disallows `/api/`.

## What is true of our own behaviour (from the repo)
- `scraper.py` sends a generic browser User-Agent and does not identify us.
- There is no robots.txt check on the scraping side.
- Reads are per-employer, public, and use the vendors' own JSON endpoints where they exist.

## Recommended decisions (for the founder and counsel)
1. **Do not answer "no" to the robots question** until SmartRecruiters is decided. Options, in
   order of preference: (a) approach SmartRecruiters for a data-use or partner arrangement (the
   LinkedInBot exception shows they grant access commercially); (b) read employers' own
   career-site pages where their robots permit; (c) suspend the source for the buyer-facing
   product and keep it for the consumer feed only if counsel agrees.
2. **Workday**: counsel to read the full site terms and end-user agreement and give an opinion on
   customer-hosted career sites; add a per-tenant robots check regardless.
3. **Ship an identifying User-Agent** with a contact URL and take-down address.
4. **Implement a robots.txt and `Crawl-delay` check per host**, logged, so the DDQ answer is a
   measured fact. Cost is small and the log is the evidence.
5. Finish the unreviewed rows (HiringThing, SuccessFactors, Phenom, Oracle) before any buyer sees
   the coverage list.
6. Decide whether the institutional product is sold on the low-risk sources first and the rest
   added as rights are confirmed. Coverage then reads honestly as "N boards across vendors with
   permission", which is a stronger diligence answer than a larger number.

## Limits of this review
- Search summaries stood in for some primary text (Workday end-user agreement, SAP API Policy).
- robots.txt was read from one tenant per vendor where tenants differ.
- Terms change; each row needs a dated re-read before it is quoted to a buyer.
- Two documentation fetches contained embedded instructions about quoting and song lyrics; they
  were ignored and are unrelated to the vendors' terms.
