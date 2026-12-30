---
type: note
title: "hedge funds quants hft"
---

> Part of the outreach packs, issues #227 and #228. Index: [README](README.md). Leads: [../leads/hedge-funds-quants-hft.csv](../leads/hedge-funds-quants-hft.csv). Figures: [../metrics-ledger-2026-12-09.md](../metrics-ledger-2026-12-09.md) (counts) and [../metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md) (skills, datasets, size bands). Pitch source: [../segment-pitches.md](../segment-pitches.md) sections 4, 5 and 9. DDQ answers: [../ddq-answer-bank.md](../ddq-answer-bank.md).

# Outreach pack: hedge funds, quants and HFT

Multi-manager and systematic funds, HFT and prop firms, and the data marketplaces that introduce vendors to them. Approved tier: **Team, US$18,000 to US$30,000 a year**; **Enterprise from US$48,000, quoted** for multi-desk firms or buyers that need S3. Draft for the founder to approve; nothing here has been sent. Refresh every figure on the day of sending.

## 1. Who the buyer is and what they already use

The buyer is a data-sourcing, data-strategy or data-platform team that evaluates vendors for the investment teams and passes them through Compliance. The CSV evidence for the 20 priority-A rows (the leads README says 17, the file has 20) is mostly public job ads that describe the sourcing function, not statements about a job-postings dataset:

- **Multi-managers:** Point72 (Enterprise Data Sourcing, Market Intelligence London and Cubist Data Services are one firm: approach through one route), Citadel (Data Strategies Group), Millennium (equities data science, plus the Hong Kong Systematic Data Group), Balyasny (Data Intelligence Group and its Antenna ingestion tool, per a 2022 article), Polymer Capital (Hong Kong Data Platform team).
- **Quant and systematic:** Two Sigma (source is a third-party profile, so confirm the route), Man Group (Data Scouting and Strategy; formal trial and licence process), WorldQuant (data sourcing specialist ad posted 2026-08-09), QRT (Mumbai data analyst team onboarding with historical backfills).
- **HFT and prop:** Jump Trading Group (Data Strategy Group; the ad is listed under Jump Crypto), Hudson River Trading (data strategist). Segment pitch 9 says HFT is low priority: the data is daily, so do not chase it for revenue.
- **Platform and marketplaces:** Maiden Century (IDEA platform already integrates a LinkUp feed), Neudata (free self-listing, research call, DDQ), Eagle Alpha (vendor listing, no fee, FISD DDQ), BattleFin (Ensemble catalog, paid Discovery Day events; next Miami event 20-22 January 2027 per the CSV), FactSet Open:FactSet Marketplace (onboarding is said to take six months or more), S&P Global Marketplace (Data Partners questionnaire; expect an identifier-mapping step).

Incumbents named in the CSV notes: LinkUp, Revelio and Thinknum. Every buyer here will test point-in-time rigor and history depth first, and an 86-day history will limit backtest interest, so the realistic first deal is a pilot with the coverage report and event study as the first deliverables. Marketplaces are introductions and listings, not buyers.

## 2. Hook per sub-type, with proof point and sample call

| Sub-type | One-sentence hook | Proof point | Sample call |
|---|---|---|---|
| Systematic and quant funds | A daily per-ticker hiring feature, with `asof_ts` and `knowledge_ts`, a dated restatement log and coverage flags, delivered as sha256-catalogued Parquet. | `ticker_features`: 16,994 rows on 2026-11-16; the point-in-time export holds 22,791 rows, 330 symbols, 85 days, latest asof 2026-12-09; 699 tickers mapped (54.3% of live postings by count). | `guaq datasets ticker_features --download ./employed --since 2026-10-01` |
| Fundamental and multi-manager funds | Is this company hiring ahead of or behind its peers, where, and in what functions, and what happened in the weeks before its last earnings report? | `/v1/intel/earnings` shows hiring before each report next to the price move: 9 events, descriptive, with no significance claim. | `g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")` |
| HFT and prop firms | Daily lifecycle data (opened and closed roles) and talent-market intelligence (who is hiring FPGA, low-latency and quant roles), as a slow fundamental covariate. | `/v1/intel/lifecycle`; `skill_trends` and `/v1/jobs` filters for talent-market reads. Time open is a lower bound, not time to fill. | `g.intel("skill_trends", days=30, entity="S:Information Technology")` |
| Data marketplaces and platforms | A provider listing with a full DDQ, a sha256 catalog and a coverage report per vendor universe. | Six daily datasets, about 250 MB total; DDQ answers with status markers. | Provider listing or questionnaire, not a sales email. |

```python
from guaq_client import Guaq
g = Guaq()
g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")
g.intel("earnings")   # hiring before each report next to the price move; descriptive
```

```text
guaq datasets ticker_features --download ./employed --since 2026-10-01
# then pandas.read_parquet or DuckDB over the Hive layout; verify the sha256 in _catalog.json
```

Notes: `days=60` and datasets need a paid tier; the 30-day trial is API only. Lead with the restatement log. The NVDA 2026-09-25 coverage step and the Cushman and Wakefield repair (11 to 2,006 roles, briefly read as Real Estate +54%) are the worked cases for why same-store indices matter `[TO VERIFY against coverage-and-cases-2026-10-16.md before quoting]`. The call syntax for `earnings` is `[TO VERIFY]`.

## 3. Four-touch email sequence

Written for a generic data-sourcing or vendor-intake mailbox, a published vendor-onboarding route or a web form; for the marketplaces use the touch 1 text as the cover note on the listing or questionnaire. Greeting is "Hello," because there is no personal contact. Touch 1 is 95 words including the signature. Send on days 1, 5, 12 and 21; stop on any reply. Never send to two routes at the same firm.

**Touch 1: First touch (day 1)**

Subject: Point-in-time hiring panel for your data sourcing intake: DDQ first

```text
Hello,

Employed by Guaq AI publishes a daily per-ticker hiring panel from employer careers boards: 699 tickers mapped, same-store indices that exclude our own coverage changes, and asof_ts and knowledge_ts on every row, with a dated restatement log.

The history is 86 days (since 2026-09-06), so we expect a pilot, not an underwriting decision. We would like to send our DDQ answers and a free coverage report on your universe.

Which vendor-intake route should we use?

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 2: Follow-up 1: coverage-report offer (day 5)**

Subject: Free coverage report on your universe, plus DDQ answers

```text
Hello,

Following up. Give us a ticker list or a sector and we will send a free coverage report: live postings and boards read per name, source mix, last read date, coverage flags and the names where we are thin.

Our DDQ answers (FISD-based, with status markers for open items) can go to your compliance team first if that is your sequence.

After that, a 30-day trial exposes the API (2 seats, 500 calls a day, 30 days of history; no datasets). Parquet delivery, with a sha256 catalog, starts at the paid pilot.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 3: Follow-up 2: method note and caveats (day 12)**

Subject: Method note, caveats and what is not yet finished

```text
Hello,

Plain disclosure before any trial.

1. History is 86 days; ticker_features covers 85 days and 330 exported symbols (US and NSE tickers). Rows backfilled before launch carry backfilled: true.
2. Our earnings event study has 9 events and no significance claim. Our first backtest is a pipeline check on 10 priced names and is not evidence.
3. Raw counts move when our reader gains a board; use the same-store index and the coverage flags.
4. S3-compatible delivery is rolling out; API and Parquet download work today.
5. Sources are public career-site endpoints read within robots.txt; the source-by-source rights review is in our DDQ answers. We will covenant no MNPI.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 4: Break-up (day 21)**

Subject: Closing the loop

```text
Hello,

We have not had a reply, so we will stop writing. If data onboarding sits with a different team, a forward would be welcome. The coverage report, DDQ answers and 30-day trial remain available through hello@guaqai.me.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

## 4. Thirty-minute discovery call script

Purpose: learn whether there is a real use, a budget route and a way to run a written success test. Do not demo for 30 minutes. Send the call agenda in advance and ask who else should join (procurement, legal or compliance, data engineering).

| Minutes | Step | What to do |
|---|---|---|
| 0 to 3 | Frame | Thank them; state the agenda; say up front that the panel is 86 days old (since 2026-09-06) and that you will cover limits before price. |
| 3 to 12 | Their situation | Ask the qualifying questions below; listen for the incumbent, the owner of the budget and the decision route. |
| 12 to 20 | Show, do not tell | Run one sample call on their own universe, from the coverage report. Show the flags, not just the headline series. |
| 20 to 26 | Rights and compliance | Invite their data-rights and compliance questions; answer from the table below; log anything you cannot answer as an action. |
| 26 to 30 | Next step | Agree the trial start date, the success test they would accept in writing, and who will receive the DDQ answers. |

**Qualifying questions**

1. Who owns vendor intake: a central data-sourcing team, or the individual pod or portfolio manager with their own budget? How many gates (sourcing, quant or data science, compliance, legal)?
2. Which job-postings or hiring datasets have you evaluated, and what did the process reveal about your minimum bar (history length, ticker count, point-in-time columns)?
3. What universe matters: US only, US and NSE, a named ticker list? Do you need a security-master join (our `entity_map` carries it as of each day)?
4. How do you test a new dataset: a back-test against company KPIs, an event study, an automated ingestion? What result would make you stop?
5. What delivery do you require: API, Parquet files, S3-compatible bucket, Snowflake or Databricks? (S3 is rolling out; say so.)
6. What does a pilot look like for you: length, price ceiling, who signs? (We offer a 6-month paid pilot at about US$3,000, credited on conversion.)
7. What are your compliance steps: DDQ form, call with compliance, MNPI covenant, rights review, a third-party risk questionnaire?
8. What is the timeline from first meeting to a trial, and which events or marketplaces do you source from?

**Data-rights and compliance questions they will ask, and the honest answers**

| Question | Honest answer |
|---|---|
| Do you scrape paths that robots.txt disallows? | No. Paths disallowed by robots.txt are not scraped (company position, 2026-11-16). `[TO VERIFY: be ready to show the per-host check log.]` |
| Can sites identify and contact you? Do you use proxies, CAPTCHA solvers or evasion? | The reader uses an honest browser user agent identifying the company with a way to contact it. No proxies and no CAPTCHA solvers. Disclose: headless-browser sessions for JavaScript-rendered pages use a stealth library, disclosed in the DDQ. |
| Is it allowed under each ATS vendor's terms? | We do not claim blanket compliance with every vendor's terms. Sources are public career-site endpoints read within robots.txt, and the source-by-source rights review is documented in the DDQ answers. SmartRecruiters has approved data sharing `[TO VERIFY: written approval]`. Workday customer-hosted sites are subject to a counsel opinion `[TO VERIFY: status]`. |
| Any litigation or cease-and-desist letters? | No litigation to date (company position, 2026-11-16). `[TO VERIFY: confirm no cease-and-desist letters before answering that wider question.]` |
| Is any of it material non-public information? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` |
| Does it contain personal data? | The product is employer-level and role-level counts. Postings can name a recruiter or contact; what is stored and stripped before delivery is `[TO VERIFY]`. The DDQ states the open items. The company is Guaq AI Private Limited, India; the Digital Personal Data Protection Act applies to user accounts, and the position on publicly posted recruiter details is with counsel. |
| Do you use generative AI on the data? | Tagging and classification are deterministic pattern matching, no language model (docs/classification.md). `[TO VERIFY: any model use elsewhere in the pipeline.]` |
| Security and incident response? Uptime? | Inbound security reports go to support@guaqai.me. For Enterprise agreements the company offers a 99.95% availability commitment as a contract target; it is not a measured past figure. Ingestion runs on a single edge host `[FOUNDER: backups and disaster-recovery facts]`. |
| Subprocessors? | Clerk (authentication), Dodo Payments (billing), Resend (email), PostHog (analytics), Sentry (errors), Axiom (logs), Cloudflare (edge). `[TO VERIFY: contracts and DPAs.]` |
| Redistribution and exclusivity? | Standard exclusivity and redistribution terms apply and are stated in the order form `[TO VERIFY: send the current wording]`. |
| How deep is history and is it point-in-time? | The panel starts on 2026-09-06 (86 days as of 2026-12-09). Rows carry `asof_ts` and `knowledge_ts`; backfilled rows are flagged; restatements go in a dated log and `knowledge_ts` is never back-dated. |
| Can we have S3 delivery? | S3-compatible delivery is rolling out and is not serving yet. The API and Parquet download are live today. |
| Does the data predict or lead returns? | We make no performance claims. Our earnings event study has 9 events and no significance claim, and the first back-test is a pipeline check on 10 priced names. A buyer should run their own test on the Parquet, on their own holdout. |
| Where does the ticker mapping come from, and how are errors handled? | Mapping is reviewed against the employer's board and index constituent lists read on the day, with 36 rejections enforced so look-alike names never merge. 699 tickers are mapped, covering 54.3% of live postings by count. |
| What do you do when you change a number? | We restate with a dated log and never back-date `knowledge_ts`. Backfilled rows carry `backfilled: true`. |
| Single point of failure? | Ingestion runs on a single edge host `[FOUNDER: backups, hosting and disaster-recovery facts]`. For Enterprise agreements we offer a 99.95% availability commitment as a contract target, not a measured history. |

## 5. Objection handling

| Objection | Answer |
|---|---|
| Only 86 days of history; we need years. | Yes, and we say so in touch 1. We are not asking you to underwrite a back-series. We offer a pilot with a written success test on your own holdout, the coverage report first, and the restatement log so you see exactly what changed. History grows by a day each day. |
| We already use LinkUp, Revelio, Thinknum or a similar vendor. | Keep them. The difference is the shape: we publish what is not hiring (coverage and tagging flags), map tickers by review, and deliver point-in-time features. A second source is useful if it disagrees usefully, and the coverage report shows where. We do not claim to replace a vendor you trust. |
| Free or official series (government vacancy data) cover macro hiring. | They do at the macro level. Our unit is the employer and the ticker, daily, with function and seniority mix. If a free macro series answers the question, use it. |
| Procurement and DDQ: you are small. | We expect a DDQ and Compliance review before any trial. We can send FISD-based answers, mark each open item, and complete a third-party risk questionnaire. Inbound security reports go to support@guaqai.me. Marketplace listings (Neudata, Eagle Alpha, FactSet, S&P) are a route if you source through them. |
| MNPI: can we be sure it is clean? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` |
| Data rights: is scraping allowed and what if a source objects? | Sources are public career-site endpoints, read within robots.txt: paths that robots.txt disallows are not scraped. The reader uses an honest browser user agent that identifies the company and gives a way to contact it. We use no proxies and no CAPTCHA solvers; headless-browser sessions for JavaScript-rendered pages use a stealth library, disclosed in the DDQ. SmartRecruiters has approved data sharing. We have had no litigation to date. A source-by-source rights review is documented in our DDQ answers (position stated by the company on 2026-11-16; we have not independently verified it). We do not claim blanket compliance with every vendor's terms of use. `[TO VERIFY: written SmartRecruiters approval on file before attributing it to a buyer; Workday customer-hosted sites: counsel opinion status.]` If a source ever objected we would exclude it from the contract, say so in the coverage report and not discount silently. |
| Price. | Team is US$18,000 to US$30,000 a year (5 seats, 20,000 calls a day, full history, datasets). Multi-desk firms or those that need S3 are Enterprise, from US$48,000, quoted after the coverage report. First five logos: 40% off for 12 months; a 6-month paid pilot at about US$3,000 is credited on conversion. Exclusivity and redistribution follow the standard terms `[TO VERIFY: wording]`. We do not discuss other vendors' prices. |

## 6. The offer

Billing is a manual invoice. There is no online checkout. Prospects contact hello@guaqai.me or +91 90030 37804, and the page https://jobs.guaqai.me/hiring-intelligence is being built `[TO VERIFY: do not link it in an email until it is live]`. Tiers below were approved by the founder on 2026-11-16 (USD per year).

| Step | What the buyer gets | Cost |
|---|---|---|
| 1. Free coverage report | A report for the buyer's own universe (named employers, sectors, regions or tickers): live postings found, boards read, source mix per name, last read date, coverage flags and thin names listed as thin. Built by the founder from the production panel and checked against the metrics ledger the day it is sent. | Free |
| 2. 30-day trial | An organisation trial on a 30-day clock: 2 seats, 500 calls a day, 30 days of history, no datasets. Enough to run the sample calls in this pack against their universe. | Free |
| 3. Team tier | The same entitlements as Research: 5 seats, 20,000 calls a day, full history, datasets. | US$18,000 to US$30,000 a year |
| Enterprise (multi-desk, or a buyer that needs S3) | 25 seats, unlimited calls, datasets, S3-compatible delivery once live (it is rolling out; today files download over the API), DDQ and security support. Quote only after the coverage report. | From US$48,000 a year, quoted; do not publish |

**Design-partner terms (first five logos across all segments, not five per pack):** 40% off list for 12 months, which on this tier works out to US$10,800 to US$18,000 for the first 12 months (arithmetic on the approved range); in return, a named reference, a written success test agreed before the start, and feedback calls. For buyers who want a longer look than 30 days, a 6-month paid pilot at about US$3,000, credited to the annual contract if they convert. `[TO VERIFY: pricing-strategy.md also proposes a second-year price lock; it was not in the 2026-11-16 approval, so do not offer it.]`

- Quants who need Parquet: the trial has no datasets, so a sample extract before the pilot is the founder's call `[TO VERIFY: confirm a sample extract may be shared]`. Keys for a real team organisation on production have not been tested against `/v1/datasets` and should be before a paid pilot (pricing-strategy.md).
- Marketplaces are routes, not buyers: complete their questionnaires, list without fee where they allow, and do not expect revenue from the listing itself. FactSet onboarding is said to take six months or more.
- HFT: no pricing effort. A sourcing contact is enough.

Rules for this offer: never quote a competitor's price; quote an enterprise price only after the coverage report; say "S3-compatible delivery, rolling out" and never "live" until a customer read-only token has been tested end to end; GST registration and invoice tax treatment are not settled `[TO VERIFY with the accountant before the first invoice]`.

## 7. Priority-A leads

The opening sentences cite only what the CSV evidence column says. There are 20 priority-A rows. Several evidence rows are aggregator copies of job ads (re-read before use) and none names a job-postings dataset in use unless the opener says so.

| # | Organisation (segment) | Route to approach (from the CSV) | Tailored opening sentence | Source URL (read 2026-11-15) |
|---|---|---|---|---|
| 1 | Point72 (multi-manager) | Enterprise Data Sourcing (Strategy team) and Market Intelligence proprietary research | We saw a public job ad describing an Enterprise Data Sourcing team that evaluates new data ecosystems and onboards content providers with Compliance, so we would like to start with your vendor-intake and compliance process. | https://boards.greenhouse.io/point72/jobs/8885528002?gh_jid=8885528002 |
| 2 | Point72 (London Market Intelligence) (multi-manager) | Market Intelligence proprietary research team (London) | We saw a public job ad saying the London Market Intelligence team works on alternative data sets with the Compliance team; this is the same firm as the Enterprise Data Sourcing row, so send once through one route only. | https://careers.point72.com/CSJobDetail?jobCode=PIT-0013870&jobName=data-scientist-proprietary-research&locale=English&location=London&retURL=%2FCSCareerSearch |
| 3 | Citadel (multi-manager) | Data Strategies Group (DSG) | We read that the Data Strategies Group identifies, assesses and enhances alternative datasets, and we would like to submit a point-in-time hiring dataset for evaluation with its 86-day history stated up front. | https://www.citadel.com/careers/details/quantitative-researcher-data-strategies-group/ |
| 4 | Millennium Management (multi-manager) | Equities data science team working with the data sourcing team | We saw a public job ad saying the equities data science team back-tests datasets against company KPIs with the data sourcing team, so we would lead with our earnings event study as a first deliverable. | https://jobs.alooba.com/gb/job/millennium-management-data-scientist-equities-850653/ |
| 5 | Two Sigma (quant / systematic) | Alternative data team and Data Sourcing function | A third-party profile describes an alternative data team and a long-built data sourcing function, so we would first confirm your current vendor-submission route before sending anything. | https://www.rebellionresearch.com/2025-top-15-wall-street-data-minds-of-the-year |
| 6 | Balyasny Asset Management (multi-manager) | Data Intelligence Group (data sourcing) and the Antenna data ingestion tool | We read press reports that the Data Intelligence Group runs a data sourcing team and an ingestion tool (Antenna, described in a 2022 article) for provider datasets, and we would like to confirm the current route. | https://www.efinancialcareers.com/news/hedge-funds-and-market-makers-need-data-strategists-as-war-heats-up |
| 7 | Man Group (quant / systematic) | Data and AI group, Data Sourcing and Strategy team | We saw a public job ad saying the Data Scouting and Strategy team manages trial and licence processes and vets new sources with compliance and legal, so we would like to begin that process with our DDQ answers. | https://builtin.com/job/data-sourcing-strategy-analyst-12m-ftc/8426241 |
| 8 | WorldQuant (quant / systematic) | Data sourcing team | We saw a job ad (posted 2026-08-09) for a data sourcing specialist covering alternative-data procurement and onboarding, and we would like to offer coverage for US and NSE-listed tickers (330 exported symbols). | https://www.career.com/job/worldquant/data-sourcing-specialist-broker-alternative-data/j202606031030457303100 |
| 9 | Jump Trading Group (HFT / prop) | Data Strategy Group (data scout / vendor intake) | We saw a Data Scout ad, listed under Jump Crypto on an aggregator, saying the group sources datasets via marketplaces and events and keeps a vendor pipeline, so we would first confirm the Jump data-vendor route. | https://www.jobleads.com/gb/job/data-scout-sourcing-vetting-alternative-data--greater-london--e473413dd04dbccec3b8b6ee920fe4ce1 |
| 10 | Qube Research & Technologies (QRT) (quant / systematic) | Data Analyst team (dataset onboarding), Mumbai | We saw a Greenhouse ad (2026-08-07) saying the Mumbai data analyst team onboards vendor datasets including alternative datasets, and we would offer our Parquet schema and sha256 catalog for that review. | https://job-boards.greenhouse.io/quberesearchandtechnologies/jobs/8675448002 |
| 11 | Maiden Century (IDEA platform) (multi-manager) | IDEA platform content and partnerships | We read your partner announcement that a LinkUp job-listings feed is integrated into the IDEA platform, and we would offer an additional source for your content team to review. | https://www.linkup.com/partners/maiden-century |
| 12 | Neudata (data marketplace) | Provider self-listing (free) and analyst research call; AltDating vendor meetings | We read your articles on job-postings data vendors and investor adoption, and we would like to self-list as a provider and book a research call, understanding that a DDQ is required. | https://www.neudata.co/blog/how-do-data-providers-work-with-the-financial-services-industry |
| 13 | Eagle Alpha (data marketplace) | Vendor listing (no fee, no commission) and Data Sourcing and Advisory team | We read that your Employment Data category lists a Job Postings subcategory, and we would like to apply to list through the vendor route, stating our 86-day history plainly. | https://dsg.eaglealpha.com/employment-alternative-data/ |
| 14 | BattleFin (Ensemble catalog and Discovery Day) (data marketplace) | Ensemble provider profile and New Data Provider Showcase | We read that Discovery Day events match hedge fund sourcing teams with providers, and we would like to create an Ensemble provider profile and enquire about the New Data Provider Showcase. | https://www.battlefin.com/data-providers-finance |
| 15 | FactSet (Open:FactSet Marketplace) (data marketplace) | Open:FactSet Product Management (partner questionnaire and registration) | We read your partner brochure listing Human Capital: Job Listings as a priority theme, and we would like to request the partner questionnaire, knowing that onboarding can take six months or more. | https://go.factset.com/hubfs/Website/Resources%20Section/Brochures/benefits-of-becoming-an-open-factset-marketplace-partner-brochure.pdf |
| 16 | S&P Global Marketplace (data marketplace) | Data Partners questionnaire | We read that S&P Global has an Alternative Data Vetting team and a Data Partners route, and we would like to submit the questionnaire and expect a mapping step to your identifiers. | https://www.marketplace.spglobal.com/en/support/data-partners |
| 17 | Millennium (Systematic Data Group, Hong Kong) (multi-manager) | Systematic Data Group / systematic data platform team | We saw an aggregator copy of an ad saying the Systematic Data Group onboards, validates and maintains external datasets, and we would offer coverage reports and our restatement log for that validation. | https://hk.hire.moi/companies/millennium/data-science-professionals-systematic-data-platform--161db0da4c |
| 18 | Cubist Systematic Strategies (Point72) (multi-manager) | Cubist Data Services group (data scientists, Singapore and Hong Kong) | We saw an aggregator copy of an ad saying Data Services identifies new datasets and tracks new vendor offerings with Compliance, so we would like to be considered, noting this is the same group of firms as the Point72 rows. | https://www.tradermath.org/firms/cubist-point72/jobs/cubist-senior-data-scientist-in-singapore-80d25f |
| 19 | Polymer Capital Management (multi-manager) | Data Platform team (data specialist / vendor evaluation) | We saw an aggregator copy of an ad listing dataset due diligence including point-in-time availability and proof-of-concept exercises, so we would offer a rolling pilot with our point-in-time columns documented up front. | https://hk.hire.moi/companies/polymer-capital-hong-kong/data-specialist-analyst-risk-quant-analytics--1ffbb5d551 |
| 20 | Hudson River Trading (HFT / prop) | Data Strategy / data sourcing function | We saw an aggregator copy of an ad saying the Data Strategist role acquires datasets and leads commercial discussions with vendors, so we would lead with the daily lifecycle and earnings event-study data. | https://www.tradinginterview.com/company/hudson-river-trading/job/data-strategist/ |

## 8. Compliance and tone checklist

- [ ] Re-verify the row on the day you send: organisation, team name, route and source URL still current (every row was read 2026-11-15). Write the re-verification date in the CRM.
- [ ] Read the ledger the same day (docs/gtm/metrics-ledger-2026-12-09.md or a newer one) and refresh every number you quote; keep 86 days of history in the first message or the second at the latest.
- [ ] Send only to a generic role mailbox or a published vendor-onboarding, procurement or partnership route. No personal names, no personal emails, no LinkedIn messages to individuals. If the only route is a web form, use the form.
- [ ] Do not send without the founder's explicit approval of the batch (leads/README.md rule).
- [ ] Say the limits early: 86 days of history, coverage differs by employer and source, time open is a lower bound, stated visa only, skills are share of mentions not headcount or adoption.
- [ ] Never use the never-say words or claims listed in README.md. No competitor prices. No performance claims.
- [ ] Attribute the company's own statements on rights and compliance as the company's position dated 2026-11-16, and mark unconfirmed items `[TO VERIFY]`.
- [ ] Stop on any reply, any unsubscribe request or any "not us". Log it and do not re-contact.
- [ ] Make no performance claims of any kind. Say the earnings event study is descriptive with 9 events, and the first back-test is a pipeline check.
- [ ] Send one route per firm: Point72, Cubist (Point72) and the Millennium rows are the same firm or group; choose the best single route.
- [ ] Do not reveal or imply knowledge of any named person at a firm; the sources are job ads and press, not contacts.
- [ ] State 86 days of history and the 85-day, 330-symbol feature coverage in the second message at the latest.
- [ ] Do not claim S3 is live. Do not quote a marketplace's or competitor's price.
- [ ] Re-read the BattleFin event date and every aggregator-copy job ad before sending; ads close and teams rename.
