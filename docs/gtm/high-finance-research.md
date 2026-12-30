---
type: note
title: "high finance research"
---

> Part of the go-to-market material for issue #227. Index: [CLAUDE.md](../../CLAUDE.md).

# High-finance buyers: research findings and what they require of us

Researched 2026-10-16 from public sources (linked) and from this repo. Vendor marketing pages are
interested parties: figures from them are marked as their claims. Nothing here is a customer
fact about us; revenue, users and names of references come from the founder.

## 1. How buyers diligence a data vendor

The industry template is the **FISD Alternative Data Council Due Diligence Questionnaire**
([2024 version with GenAI questions](https://fisd.net/wp-content/uploads/2024/02/FISD-Alternative-Data-Council-Due-Diligence-Questionnaire-with-GenAI-Questions-022824.docx)).
Funds adapt it, and [Neudata benchmarks vendor answers](https://www.neudata.co/sentry-intelligence/2025-ddq-wrap-up-key-factors-in-data-vendor-risk)
by size, sector and geography. Its sections: company information, product information,
dataset information (including a "web scraping" source box), MNPI and personal information,
legal and regulatory, general data collection and dissemination, and appendices for personal
information, **web scraping and APIs**, digital-device data and generative AI.

Questions that apply to us, in the FISD wording where short:
- Does the Data contain any MNPI or inside information, or is it potentially derived from it?
- Does the Company collect any Data through web scraping or other automated data harvesting?
  (If yes, Appendix 2.)
- How does the Company ensure it complies with the terms of use of any data source?
- Does the Company perform any analysis of the terms and conditions of the websites it scrapes?
- **Does the Company scrape data from directories or files specified as disallowed in robots.txt?**
- Does the Company use proxies, including anonymizing proxies? Are the websites able to
  identify and contact the Company?
- Are there third-party dependencies or access restrictions that would affect our use of the
  Data (for example expiring upstream licences or planned changes to website terms)?
- Do you use service providers for web collection (proxies, CAPTCHA solving, third-party scrapers)?
- (GenAI) Do you input PII, MNPI or confidential information into AI tools?

Law-firm guidance says the same thing in prose: buyers expect the vendor to explain every
source and the legal and contractual rights behind it, want a covenant that the vendor will not
supply MNPI or information in breach of a third party's duty, and treat scraped data as the
high-risk exception ([Lowenstein Sandler on alternative-data vendors](https://www.lowenstein.com/news-insights/publications/articles/key-considerations-for-alternative-data-and-ai-vendors-to-investment-firms-demonstrating-compliance-in-the-face-of-an-evolving-regulatory-environment),
[Foley](https://foley.com/?p=49353)). `hiQ v. LinkedIn` is often cited for the proposition that
scraping public pages is permissible; that case was later settled, so counsel must advise, not
this document.

## 2. How buyers evaluate the data itself

Practitioner sources (mostly vendors writing about trials, so indicative only):
[Monda on why trials fail](https://www.monda.ai/blog/selling-data-to-hedge-funds-why-alternative-data-trials-fail-and-how-to-fix-them),
[Guideline on backtesting](https://www.guideline.ai/capital-markets-seo/backtesting-alternative-data),
[why quants pay more for point-in-time data](https://hedgefundalpha.com/education/why-quants-pay-more-for-point-in-time-data/).
- **Point-in-time integrity is the main criterion**: when was each value knowable, what is the
  restatement policy, do companies enter and leave the universe. We already store `asof_ts` and
  `knowledge_ts` and keep a restatement log; the first backtest is a pipeline check only.
- **History**: three years is quoted as a working minimum and five or more as comfortable; many
  vendors have only one or two. **We have weeks** (panel since 2026-09-06). This is the largest
  gap and must be said first, not discovered.
- **Trial length**: funds report needing long trials, up to a year, to win budget approval.
  Design the pilot around that, with success criteria written before it starts.
- **Coverage and consistency**: signal consistency across sectors and time, universe stability.
  We publish a per-ticker coverage score (planned) and the flags for coverage steps.

## 3. Competitors (public positioning; prices are not public for most)

Per [SignalBase's July 2026 vendor guide](https://www.trysignalbase.com/best-job-posting-data-providers)
and [Coresignal's own pages](https://coresignal.com/alternative-data):
- **LinkUp**: indexes postings directly from employer websites nightly, which removes
  aggregator noise; sold to quant funds and researchers. This is the closest to our sourcing.
- **Revelio Labs**: workforce analytics (headcount, hiring flows, attrition) with a large postings
  dataset; sold to investors and research desks. Derived analytics rather than raw postings.
- **Coresignal**: multi-source records sold as datasets and APIs, about a decade of history,
  a published per-record range and a free trial (their claims).
- **Lightcast**: labour-market intelligence for enterprises, universities and governments.
- **Thinknum, Live Data Technologies**: not covered by the sources read; research before quoting.
- Prices: Revelio, LinkUp and Lightcast do not publish. One third-party actor listing claims
  roughly $15k a year for Revelio, $50k for Thinknum and $80k for LinkUp; these are that
  vendor's claims, not verified prices. **Do not put any competitor price in an asset** until
  it is confirmed from a buyer or a quote.

Where we are different (all verifiable in this repo): every ticker mapping is reviewed and
36 rejections are enforced; every series is same-store with coverage and tagging breaks
published; sources are the employers' own boards, verified before use.

## 4. What our own repo says about our diligence answers (read before anyone fills a DDQ)

| DDQ question | What is true today | Action before first send |
|---|---|---|
| Identify and contact the Company when scraping | `scraper.py` sends a generic browser User-Agent (`Mozilla/5.0 ... Chrome`). It does not identify us. | Decide and ship an identifying User-Agent with a contact URL, at least for ATS JSON APIs. Founder/counsel decision. |
| Disallowed in robots.txt | No robots.txt check exists in the scraper (the only robots handling is for our own site). | Either implement a robots check per host or document, with counsel, why public ATS job-board APIs are treated differently. Do not answer "no" without knowing. |
| Proxies / CAPTCHA / third-party scrapers | Playwright (Chromium) plus httpx against public JSON APIs. Proxy and CAPTCHA use not verified in this pass. | Grep and confirm before answering. |
| Terms of use analysis | No per-vendor ToS review is recorded. | Counsel to review the top ATS vendors by volume (Workday, Greenhouse, Lever, SmartRecruiters, iCIMS, Ashby). |
| MNPI | Postings are public. Nothing is behind a login. | Written statement plus the contract covenant buyers ask for. |
| Personal data | Postings can contain recruiter names or emails. Referral features handle contacts. | Document what is stored and what is stripped before a feed is sold. |
| GenAI | Tagging is deterministic regex, no LLM (docs/classification.md). | State exactly where, if anywhere, models touch data. |
| Upstream dependencies | A few ATS vendors carry most volume; the edge node is single-host. | State plainly with the mitigation plan. |

Positive facts that help: nothing is behind a login, no candidate data, deterministic
method, restatement log, point-in-time columns.

## 5. Implications for the issue (#227)

1. **Compliance work moves to the front of the queue**: the identifying User-Agent, the robots
   decision and the ToS review gate the first DDQ. They are cheap now and expensive after a
   buyer's counsel finds them.
2. **Lead with history honestly**: offer a design-partner programme (free or paid pilot, 6 to 12
   months, success criteria fixed up front) and the sample dataset, not a claim of alpha.
3. **Sell trust**: coverage score, flags, regime breaks and the restatement log are the product.
4. **Use the buyer's own template**: answer the FISD DDQ once, fully and truthfully, and version it.

## Sources
- FISD Alternative Data Council DDQ (2024, with GenAI questions).
- Neudata, 2025 DDQ wrap-up (summary page only; the full text was not read).
- Lowenstein Sandler and Foley publications on alternative-data vendor diligence.
- SignalBase vendor guide (July 2026); Coresignal; Monda; Guideline; Hedge Fund Alpha.
