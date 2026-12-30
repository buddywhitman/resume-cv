---
type: note
title: "pricing evidence"
---

# Pricing evidence: B2B labour-market and job-postings data

Date read for every source: 2026-11-16. Compiled from web search plus direct page fetches. Nothing here is invented; where a number came only from a search-result summary and was not opened on the source page, it says so.

Evidence grades used:
- PUBLISHED: price list on the vendor's own page, or a signed order form or public procurement record.
- VENDOR-STATED: the vendor says it, but it is not a price list (for example a trial term).
- THIRD-PARTY: a survey, analyst, directory or review site estimate.
- ANECDOTE: single unverified claim or a different product.

## 1. Alternative-data vendors for funds

### Vendors that publish a price
| Vendor / product | Figure | Grade | Source |
|---|---|---|---|
| Revelio Labs, "Terminal" (self-serve) | From $1,250 per month; no-card trial, no sales call. Data, API, MCP and research engagements are quoted individually | PUBLISHED (entry only) | https://www.reveliolabs.com/pricing |
| Coresignal, jobs data API | Mini $49/mo (2,500 credits); Starter $199 (12,000); Pro $499 (35,000); Growth $1,000 (150,000); Premium $1,500 (1,000,000); Scale $3,000 (4,000,000); Elite $5,000 (10,000,000). A job posting is 1 credit; company or employee multi-source record 20 credits. Annual plans 10% off, billed upfront. Trial 7 days, 2,000 credits | PUBLISHED | https://docs.coresignal.com/pricing and https://coresignal.com/pricing |
| PredictLeads | Pay-as-you-go reported as free to 100 calls/mo, then $0.04, $0.02, $0.01 per call by volume band; other directories list $490-$500 per month flat | THIRD-PARTY (conflicting; official page could not be opened) | https://www.g2.com/products/predictleads-predictleads/software_advice_form_fill/new ; https://www.saasworthy.com/product/predictleads/pricing |
| JobsPikr | Sources conflict: $79/$240/$480 monthly tiers, or $250/mo, or from $4,000/yr; another says quote only | THIRD-PARTY (conflicting) | https://capterra.com/p/209085/JobsPikr/ ; https://www.getapp.com/hr-employee-management-software/a/jobspikr-1 |

### Vendors with no published price (quote only)
- LinkUp: datarade says price depends on use case, scope, client and contract length; free samples and trials offered. THIRD-PARTY. https://datarade.ai/data-providers/linkup/profile
- Thinknum (via BattleFin on AWS Marketplace): "pricing depends on contract duration and terms", trial listed. No dollar figure found. VENDOR-STATED. https://aws.amazon.com/marketplace/pp/prodview-m7h5in35nozha
- Revelio Labs enterprise data: no rate card; scoped per dataset, delivery mode and usage rights (internal use vs redistribution priced differently). Per a competitor's write-up, so THIRD-PARTY. https://jobspipe.dev/answers/how-much-does-revelio-labs-cost
- Live Data Technologies: custom pricing, contact sales. THIRD-PARTY. https://datarade.ai/data-providers/live-data/profile
- Adzuna API: no commercial price list; UK G-Cloud listing says pricing and invoicing are agreed in contract. About 1,000 free calls/month is claimed only by a competitor (jobspipe.dev) so treat as ANECDOTE. https://www.applytosupply.digitalmarketplace.service.gov.uk/g-cloud/services/818473309252857
- Lightcast (formerly Burning Glass) AWS Marketplace listings: price scales with "access units", fixed for the term; no figures. VENDOR-STATED. Listed in search results at aws.amazon.com/marketplace (several prodview pages).
- Textkernel (capital markets product), Indeed Hiring Lab (free research data): not priced in anything found. Indeed Hiring Lab being free is known generally but I did not re-verify it on a page in this pass.

### Market-level alt-data subscription ranges
- Neudata, 2020 (reported by Institutional Investor, 9 Jul 2020): subscriptions range from under $25,000 to $500,000+ per year; most datasets fall between $25,000 and $150,000 per year; about 30% of transactional datasets exceed $150,000. THIRD-PARTY (survey). https://www.institutionalinvestor.com/article/2bsx5x6m2pew8jzgavmyo/corner-office/how-much-are-managers-paying-for-data
- Same article, Lowenstein Sandler 2019 survey: more than a third of hedge funds using alt data spent over $1 million per year in total. THIRD-PARTY.
- Neudata 2024 report as summarised by search tool (not opened): average buyer uses about 20 vendors and spends about $1.6m a year (about $80,000 per dataset, a derived ratio); large multi-strategy funds about $5m across 43 vendors; over half of datasets under $50k per year. THIRD-PARTY, secondhand. https://webflow2.neudata.co/blog/the-future-of-alternative-data-report-2024
- Neudata 2026 report (opened): total manager spend about $2.8bn in 2025, up 17%; average dataset used by about 20 clients, down from 25. THIRD-PARTY. https://www.neudata.co/press-release/ai-adoption-is-rising-but-alt-data-vendor-spend-hasn-t-neudata-report-finds
- A vendor buyer's guide lists Dataminr at $50k-$250k+ and YipitData at $100k-$500k+ per year; these are other categories (not jobs data) and ANECDOTE-grade. https://prospeo.io/s/top-alternative-data-providers

### Trials and pilots in alt data
- Trials commonly run from a few weeks to about three months, no fixed standard (Institutional Investor, "Unlocking alpha with alt data"). THIRD-PARTY. https://www.institutionalinvestor.com/article/2bw307dz431tofhcblvy8/innovation/unlocking-alpha-with-alt-data
- One vendor, TickerTrends, offers qualified clients a 60-day trial after compliance clears. VENDOR-STATED. https://tickertrends.io/quant
- Lowenstein notes trials on aged data reduce MNPI risk. THIRD-PARTY. https://www.lowenstein.com/media/11088/how-to-ensure-better-contracts-with-alternative-data-providers-1.pdf
- Neudata-cited coverage (secondhand): about a quarter of dataset trials convert to paid; price negotiation is a barrier for 58% of buyers. THIRD-PARTY, not verified on the primary page.
- Monda argues the total cost of running a trial can approach the data price for large funds. THIRD-PARTY opinion. https://www.monda.ai/blog/selling-data-to-hedge-funds-why-alternative-data-trials-fail-and-how-to-fix-them
- No Eagle Alpha or Quandl-era figures on entry versus institutional pricing were found.

## 2. Government, academic and central-bank buying

All of these are PUBLISHED (procurement records or order forms) unless noted.

| Buyer | Product | Amount | Date | Source |
|---|---|---|---|---|
| Sauk Valley Community College (IL) | Lightcast Analyst, state level, higher-ed data | $13,905 yr 1; $14,323 yr 2; $14,752 yr 3 (about 3% annual escalator); one-year-at-a-time approval, funds-appropriation clause | Board item 27 Jul 2026 | https://www.svcc.edu/about/board-of-trustees/board-meetings/jul2026packet/4.13%20Action.pdf |
| College of Charleston (SC) | Lightcast Analyst plus Alumni Pathways bundle, sole source | $30,050 per year; $150,250 over five years; expires 30 Jun 2029 | Signed Jun 2024 | https://charleston.edu/ebid/sole-source/24.75.jcb.ss.t5-analyst-and-alumni-pathways-software-solution.pdf |
| William Rainey Harper College (IL) | Lightcast labour-market SaaS renewal | $70,754 (FY26) | May 2026 | https://civiciq.com/public-contract/1fffcfe4-0445-4212-8193-5bbe27004249 (via search summary; page not opened, product scope unclear) |
| Los Angeles County Dept of Economic Opportunity | Lightcast Developer, via reseller | $9,000 for Feb-Jul 2026 (six months) | 2026 | https://app.govly.com/public/awards/a2016ec40e84d0c1f8dbd15f3e49e9e2 (via search summary; not opened) |
| Cook County CCD 508 (IL) | Lightcast-related labour-market data agreement | not to exceed $139,982 (product not confirmed as Analyst) | Nov 2023 | https://apps.ccc.edu/brpublic/2023/nov/34951.pdf (via search summary; not opened) |
| CareerSource Florida (state workforce board) | Lightcast, "credential sequencing" staged deliverables | $245,000 total (3 lines: $85,000, $85,000, $75,000), 9 Nov 2022 to 30 Jun 2023. This is a services project, not a seat subscription, so do not read it as a subscription price | 2022 | https://careersourceflorida.com/wp-content/uploads/2023/06/Purchase-Order-Contract-PO1163-Economic-Modeling-LLC.-dba-Lightcast.pdf |
| UK Home Office | Lightcast online job vacancy data, awarded without competition under threshold | value not visible in what I could read | 2025 | https://www.find-tender.service.gov.uk/Notice/059045-2025 |

Observations: Lightcast does multi-year lock-ins with a small escalator (Sauk Valley, Charleston). Education buyers pay roughly $14k to $71k a year. A state workforce agency subscription value and any central-bank purchase were not found. Revelio university or community-college reseller pricing was not found; Revelio's own page says no academic rate is published and academic work usually starts as a scoped project pull (VENDOR-STATED, https://www.reveliolabs.com/pricing), and a competitor says academics get discounted one-time delivery (THIRD-PARTY).

## 3. Developer and API pricing patterns

- Coresignal (PUBLISHED, table above): the ladder runs from $49 to $5,000 per month, so the top plan is about 100 times the entry price. Credits per dollar improve steeply (Mini about 51 credits per dollar, Elite 2,000). Rate limits step from 5 to 100+ requests per second. Annual billing gives a 10% discount; higher tiers add 3-month credit rollover. Cost per job record is 1 credit, so a posting costs about $0.02 on Mini down to about $0.0005 on Elite.
- People Data Labs: free tier 100 records/month; Pro widely reported at $98/month for 350 records (about $0.28 each); enterprise by quote from about 100,000 person records per year. THIRD-PARTY, sources disagree; the official pricing-detail doc page returned 404 when fetched. https://pipeline.zoominfo.com/sales/people-data-labs-pricing (note: published by a competitor, ZoomInfo).
- Apollo: Basic $49, Professional $79, Organization $119 per seat per month on annual billing; API access tied to the top tier with a three-seat minimum per one source. THIRD-PARTY. https://www.apollo.io/insights/zoominfo-alternatives ; https://crustdata.com/blog/zoominfo-vs-apollo
- ZoomInfo: no price list; one aggregator reports a median annual contract near $33,500, range about $7,200 to over $150,000. THIRD-PARTY (the cited page returned 410 Gone when I tried to open it, so unverified). https://www.casrai.org/guides/zoominfo-pricing
- Pattern across all of them: tiers are keyed to record or credit volume, plus rate limit and delivery mode (API versus bulk or warehouse feed); history depth and redistribution rights are negotiated at the top end rather than listed.

## 4. Pricing for new vendors with short history

- No source found that is specific to data vendors with a short track record. What exists is general startup advice.
- A startup pricing guide suggests free access during design, then locked-in discount of typically 30-50% off list for 12 to 24 months; this is one author's recommendation, not a benchmark. https://gtmnow.com/how-to-price-your-ai-product-a-practical-guide-for-early-stage-founders/ (via search summary). ANECDOTE.
- Design-partner cohorts are described as 5 to 15 customers over 3 to 12 months, with a written conversion date. THIRD-PARTY, same search. Other guides argue for charging real money from the start (Amplify Partners argues the opposite, to delay pricing). https://www.amplifypartners.com/blog-posts/dont-price-your-product-until-you-absolutely-have-to
- Risk noted by one guide: raising price after customers anchor low is hard.

## What the evidence supports

Ranges only where two or more independent sources agree.

1. Per-dataset institutional alt-data subscriptions mostly sit in the $25,000 to $150,000 per year band. Neudata 2020 (via Institutional Investor) says this directly; the secondhand Neudata 2024 summary gives about $80,000 per dataset average and over half under $50,000. Both are the same research house at different dates, so this is two data points from one source family, not fully independent. Treat as moderate confidence.
2. US higher-education buyers pay low five figures up to about $70,000 per year for Lightcast labour-market subscriptions: $13,905 (Sauk Valley, state-level Analyst), $30,050 (Charleston, two-product bundle), $70,754 (Harper, scope unclear). Three records, all PUBLISHED or near-PUBLISHED. Annual escalator about 3% where stated.
3. Self-serve developer entry for jobs data runs from tens to roughly $500 per month: Coresignal $49 to $499 (PUBLISHED), Revelio Terminal from $1,250 (PUBLISHED), JobsPikr and PredictLeads third-party listings from about $79 to $500 per month. Coresignal's published ladder and the directory listings overlap in the $50 to $500 per month band.
4. Trials of a few weeks to about three months are normal in alt data; the 7-day self-serve trial is standard in API products (Coresignal 7 days).
5. Multi-year deals with annual approval and small escalators are the public-sector norm.

## What we could not find

- Any published price for LinkUp, Thinknum, Live Data Technologies, Adzuna commercial, Textkernel, Lightcast Burning Glass historical products, or Revelio enterprise data.
- Eagle Alpha commentary on entry-level versus institutional ranges, and any Quandl-era figures.
- A state workforce agency Lightcast subscription value; any central bank, Federal Reserve or US federal award for labour-market-information subscriptions (only a UK Home Office notice without a visible value).
- Revelio reseller pricing to universities or community colleges.
- Primary-source confirmation of the Neudata 2024 per-buyer spend and the roughly 25% trial conversion rate (secondhand via search summary).
- Any guidance on pricing for brand-new data vendors specific to labour-market or alt data; only generic startup advice (30-50% design-partner discount) exists, and it is ANECDOTE grade.
- Confirmed current PredictLeads, JobsPikr and People Data Labs prices (directories conflict; official pages not read).
