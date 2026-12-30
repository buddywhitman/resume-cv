---
type: note
title: "pe vc banks family offices"
---

> Part of the outreach packs, issues #227 and #228. Index: [README](README.md). Leads: [../leads/pe-vc-banks-family-offices.csv](../leads/pe-vc-banks-family-offices.csv). Figures: [../metrics-ledger-2026-12-09.md](../metrics-ledger-2026-12-09.md) (counts) and [../metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md) (skills, datasets, size bands). Pitch source: [../segment-pitches.md](../segment-pitches.md) sections 5 to 8. DDQ answers: [../ddq-answer-bank.md](../ddq-answer-bank.md).

# Outreach pack: PE, VC, banks and family offices

Private equity portfolio operations, venture and growth data platforms, family offices and sovereign investors, and bank research data units. Approved tier: **Team, US$18,000 to US$30,000 a year**; **Enterprise from US$48,000, quoted** for multi-desk buyers or buyers needing S3. Draft for the founder to approve; nothing here has been sent. Refresh every figure on the day of sending.

## 1. Who the buyer is and what they already use

The buyer is a data-science, data-platform or research-data team that applies alternative data to deal sourcing, diligence, portfolio monitoring or research notes. The 12 priority-A rows in the CSV:

- **PE portfolio operations:** Blackstone Data Science (BXDS), part of Portfolio Operations (ad is an April 2024 repost, confirm the current team name); EQT Motherbrain (a data and AI team for sourcing and value creation, focused on private-company signals, with job postings not named).
- **VC and growth data platforms:** SignalFire (Beacon AI, 40 datasets, builds in-house so may prefer a raw feed); Forestay Capital (PredictLeads job-opening data integrated by API: incumbent PredictLeads).
- **Family offices and sovereign investors:** Dalio Family Office (public equities group; the likely incumbent per the CSV is RavenPack Jobs Analytics), Temasek (Investment Data Science; government-linked, expect formal procurement), GIC (Private Equity quantitative strategists; Databricks is in their stack, so a Databricks Marketplace route may be relevant).
- **Bank research data units:** Morgan Stanley AlphaWise (FT source is from 2019), UBS Quant Research and Evidence Lab (Evidence Lab may compete on data), Goldman Sachs Global Investment Research Data Strategy (source is a bio page), Barclays Research Data and Investment Sciences (undated publication), Wolfe Research (documented user of job-postings data through RavenPack).

What they lack, and what we cannot supply: PE and VC want private-company coverage; ours exists only where a company runs a public careers board we read. Funding stage and valuation are not available (no licensed source), and size cuts exist only for listed issuers (960 sized entities, cap bands mega 120, large 594, mid 187, small 56, micro 3). Say this plainly to VC and PE.

## 2. Hook per sub-type, with proof point and sample call

| Sub-type | One-sentence hook | Proof point | Sample call |
|---|---|---|---|
| PE diligence and portfolio monitoring | How is a target's or portfolio company's hiring moving against its competitors, by function, seniority and geography? | `compare` takes up to eight entities with function mix; `P:Parent` rollups handle groups; dataset `company_breakdown` (25,927,718 rows) feeds a diligence workbook. | `g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")` |
| VC and growth data platforms | Which startups are hiring fast, in what functions, and which vendors do funded companies adopt? Found by name or sector, with no funding stage. | `company`, `movers` (group=company), `skill_trends` by category and `technologies`; 14,129 boards read. | `g.intel("skill_trends", days=30, category="data_platform")` |
| Family offices and sovereign investors | A daily per-ticker hiring panel for public-equity and private-equity research teams, with coverage flags and point-in-time columns. | 699 tickers mapped (54.3% of live postings by count); `ticker_features` carries `knowledge_ts`; 85 days and 330 symbols in the point-in-time export. | `guaq datasets ticker_features --download ./employed --since 2026-10-01` |
| Bank research data units | Sector-level hiring colour and competitor comparison for coverage notes and pitch books, with a repeatable pull. | `sectors`, `compare`, `skill_trends` and `earnings` (9 events, descriptive); the Data and API tab for repeatable pulls; 13 sectors and 169 industries. | `g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")` |

```python
from guaq_client import Guaq
g = Guaq()
g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")
g.intel("skill_trends", days=30, category="data_platform")
```

Notes: `days=60` and datasets need a paid tier; the trial is API with 30 days of history. Sector labels: 5,354 employers carry a sector, 867 sourced and 4,487 inferred, never mixed unless asked (append `|sourced` to drop inferred rows).

## 3. Four-touch email sequence

Written for a generic data-sourcing, research-data or vendor-intake mailbox, a published vendor route (including marketplace partner questionnaires) or a web form. Greeting is "Hello," because there is no personal contact. Touch 1 is 109 words including the signature. Send on days 1, 5, 12 and 21; stop on any reply.

**Touch 1: First touch (day 1)**

Subject: Hiring panel for deal teams and portfolio monitoring: free coverage report

```text
Hello,

Employed by Guaq AI reads live postings (753,788 on 2026-12-09) from 14,129 employer careers boards, mapped to 699 tickers, and shows hiring by function, seniority and geography with our own coverage changes excluded.

We would like to send your data team a free coverage report on a list of companies you name: public names, or private companies that run a public board we read. We cannot show funding stage, and our history is 86 days, so we expect a pilot.

Could you point us to the right vendor-intake route?

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 2: Follow-up 1: coverage-report offer (day 5)**

Subject: The free coverage report: what it shows per company

```text
Hello,

Following up. For any list of companies or tickers, the free coverage report shows live postings and boards read, function, seniority and country mix, which sources carry each name, last read date, and the names where we are thin or have no public board.

With the report you can judge fit for diligence or portfolio monitoring before a call. A 30-day API trial follows if useful: 2 seats, 500 calls a day, 30 days of history.

If a vendor questionnaire or data-sourcing intake form is the right first step, tell us and we will complete it.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 3: Follow-up 2: method note and caveats (day 12)**

Subject: Method note: what the panel covers and what it does not

```text
Hello,

Caveats first.

1. History is 86 days (since 2026-09-06): no multi-year view.
2. Private companies appear only if they run a public board we read. Funding stage and valuation are not available, and size bands (market cap, employees) exist for listed issuers only.
3. Same-store change counts only employers read on both days; raw counts move when our reader gains a board.
4. Sector labels are sourced for listed issuers and labelled inferred otherwise.
5. Sources are public career-site endpoints read within robots.txt; our rights review is in the DDQ answers, and we will covenant that the data contains no MNPI.

We can send the DDQ to compliance first.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 4: Break-up (day 21)**

Subject: Closing this thread

```text
Hello,

We have not had a reply, so we will stop writing. If data sourcing or research data sits with another team, a forward would be welcome. The coverage report and 30-day trial stay available through hello@guaqai.me.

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

1. Who evaluates new data: a central data-science team, portfolio operations, research data or an individual desk? Who signs?
2. Which job-postings or hiring-intelligence sources have you used or tested, and what was missing (private-company coverage, history, point-in-time columns, geography)?
3. Is the use diligence on a target, portfolio monitoring, sourcing of startups, or research notes? What would a good result look like?
4. Which companies or tickers would the pilot cover first? Public only, or private with public boards?
5. Do you need funding stage, valuation or company age? (We cannot supply funding stage; size bands are listed issuers only.)
6. What delivery do you want: API, Parquet files, S3-compatible bucket, a marketplace (Databricks, FactSet, S&P)? (S3 is rolling out.)
7. What are your compliance steps: DDQ, MNPI covenant, rights review, third-party risk questionnaire? Is there a formal procurement route?
8. What is the budget owner, size and timeline for a 6-month paid pilot (about US$3,000, credited on conversion)?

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
| Can sell-side desks redistribute the data or derived notes to clients? | Redistribution needs a written agreement; the standard terms are for internal use `[TO VERIFY: wording]`. Derived research notes that cite the source are a conversation to have before use. |
| Do you cover private companies? | Only those that run a public careers board we read. We carry no funding stage or valuation, and size bands exist for listed issuers only. |
| Does the data predict returns or deal outcomes? | No performance claims. The earnings event study has 9 events and no significance claim. A buyer should run their own test on their own holdout. |

## 5. Objection handling

| Objection | Answer |
|---|---|
| Only 86 days of history. | True. We say it first. It matters less for diligence and monitoring questions (who is hiring now, in what functions and where) than for back-tests. We offer a coverage report, a 30-day trial and a 6-month paid pilot with a written success test, and the panel grows daily. |
| We already use LinkUp, Revelio, RavenPack, PredictLeads or a similar vendor. | Keep it. We complement: direct-from-ATS freshness, per-employer function and seniority splits, same-store change with flags, reviewed ticker mapping, and point-in-time delivery. The coverage report shows overlap and gaps on your list before you decide. We do not claim to replace a vendor you trust. |
| Free sources (company websites, public filings, official statistics) cover this. | Public careers pages are free to read for one company. We read 14,129 boards daily, keep a same-store panel and tag function and seniority. For a handful of names, do it yourself; the trial shows where scale matters. |
| Procurement and DDQ: banks and sovereign funds have heavy onboarding. | We expect formal procurement and compliance review, and will complete DDQ and third-party risk questionnaires; the DDQ answers carry status markers for open items. Marketplace routes (FactSet, S&P, Databricks) are an option but slow: FactSet onboarding is said to take six months or more. |
| MNPI: how do we know it is clean? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` |
| Data rights: is scraping allowed? | Sources are public career-site endpoints, read within robots.txt: paths that robots.txt disallows are not scraped. The reader uses an honest browser user agent that identifies the company and gives a way to contact it. We use no proxies and no CAPTCHA solvers; headless-browser sessions for JavaScript-rendered pages use a stealth library, disclosed in the DDQ. SmartRecruiters has approved data sharing. We have had no litigation to date. A source-by-source rights review is documented in our DDQ answers (position stated by the company on 2026-11-16; we have not independently verified it). We do not claim blanket compliance with every vendor's terms of use. `[TO VERIFY: written SmartRecruiters approval on file before attributing it to a buyer; Workday customer-hosted sites: counsel opinion status.]` |
| Price. | Team is US$18,000 to US$30,000 a year (5 seats, 20,000 calls a day, full history, datasets). Multi-desk buyers or those needing S3 are Enterprise, from US$48,000, quoted after the coverage report. First five logos: 40% off for 12 months; a 6-month paid pilot at about US$3,000 is credited on conversion. We do not discuss other vendors' prices. |

## 6. The offer

Billing is a manual invoice. There is no online checkout. Prospects contact hello@guaqai.me or +91 90030 37804, and the page https://jobs.guaqai.me/hiring-intelligence is being built `[TO VERIFY: do not link it in an email until it is live]`. Tiers below were approved by the founder on 2026-11-16 (USD per year).

| Step | What the buyer gets | Cost |
|---|---|---|
| 1. Free coverage report | A report for the buyer's own universe (named employers, sectors, regions or tickers): live postings found, boards read, source mix per name, last read date, coverage flags and thin names listed as thin. Built by the founder from the production panel and checked against the metrics ledger the day it is sent. | Free |
| 2. 30-day trial | An organisation trial on a 30-day clock: 2 seats, 500 calls a day, 30 days of history, no datasets. Enough to run the sample calls in this pack against their universe. | Free |
| 3. Team tier | The same entitlements as Research: 5 seats, 20,000 calls a day, full history, datasets. | US$18,000 to US$30,000 a year |
| Enterprise (multi-desk, or a buyer that needs S3) | 25 seats, unlimited calls, datasets, S3-compatible delivery once live (it is rolling out; today files download over the API), DDQ and security support. Quote only after the coverage report. | From US$48,000 a year, quoted; do not publish |

**Design-partner terms (first five logos across all segments, not five per pack):** 40% off list for 12 months, which on this tier works out to US$10,800 to US$18,000 for the first 12 months (arithmetic on the approved range); in return, a named reference, a written success test agreed before the start, and feedback calls. For buyers who want a longer look than 30 days, a 6-month paid pilot at about US$3,000, credited to the annual contract if they convert. `[TO VERIFY: pricing-strategy.md also proposes a second-year price lock; it was not in the 2026-11-16 approval, so do not offer it.]`

- Sell-side units often resell derived research: scope redistribution before quoting; do not offer redistribution terms in the first meeting.
- Sovereign and government-linked investors (Temasek, GIC) may require a formal tender or registration; ask for the supplier-registration route rather than pressing.
- VC and PE buyers: pitch the coverage report on a list of companies they name; do not promise private-company coverage beyond what the report shows.

Rules for this offer: never quote a competitor's price; quote an enterprise price only after the coverage report; say "S3-compatible delivery, rolling out" and never "live" until a customer read-only token has been tested end to end; GST registration and invoice tax treatment are not settled `[TO VERIFY with the accountant before the first invoice]`.

## 7. Priority-A leads

The opening sentences cite only what the CSV evidence column says. There are 12 priority-A rows. Several sources are old, undated or aggregator reposts (Blackstone, Morgan Stanley, Barclays, Goldman Sachs bio): confirm the team still exists before sending.

| # | Organisation (segment) | Route to approach (from the CSV) | Tailored opening sentence | Source URL (read 2026-11-15) |
|---|---|---|---|---|
| 1 | Blackstone (PE portfolio ops / data science) | Blackstone Data Science (BXDS), part of Portfolio Operations | We saw a job ad (an April 2024 aggregator repost) saying Blackstone Data Science applies alternative datasets to deepen understanding of assets and markets, so we would first confirm the current team name and route. | https://www.karkidi.com/job-details/77006-portfolio-operations-blackstone-data-science-artificial-intelligence-management-program-job |
| 2 | EQT (Motherbrain) (PE portfolio ops / data science) | Motherbrain data and AI team | We read that Motherbrain is a dedicated data and AI team embedded in sourcing and portfolio value creation, drawing on about 40 data sources including third-party databases per a 2020 press piece, and we would like to offer a hiring panel for review. | https://eqtgroup.com/about/motherbrain |
| 3 | SignalFire (VC / growth data platform) | Beacon AI data and engineering team | We read that Beacon AI tracks company talent and hiring momentum and uses 40 datasets, and we would like to offer a per-employer hiring feed for your data and engineering team to evaluate. | https://www.signalfire.com/blog/signalfire-beacon-ai |
| 4 | Forestay Capital (VC / growth data platform) | Internal data layer and investment team | We read a PredictLeads case study saying job-opening data is integrated into your sourcing recommendation engine by API, and we would like to offer a direct-from-ATS second source with per-employer function and seniority splits. | https://predictleads.com/case_studies/forestay_capital |
| 5 | Dalio Family Office (family office) | Public Equities research and data analysts | We saw a job ad (2026-07-15) saying the public equities group evaluates alternative data, and we would like to offer a coverage report for a per-ticker hiring panel. | https://job-boards.greenhouse.io/dforeferrals/jobs/6115859004 |
| 6 | Temasek (sovereign / direct investor) | Investment Data Science (Portfolio Strategy and Risk Group) | We saw a (now closed) job ad saying the Investment Data Science team applies alternative datasets and engages external suppliers on sourcing and evaluation, so we would like to start with a formal supplier route. | https://www.foundit.sg/job/associate-investment-data-science-investment-researcher-temasek-singapore-48155203 |
| 7 | GIC (Private Equity quantitative strategists) (sovereign / direct investor) | Private Equity quantitative strategy team and Investment Insights Group | We saw a job ad saying the Private Equity quantitative strategy team identifies and uses alternative data sources for deal and portfolio insight, and we would like to offer a per-employer hiring panel. | https://careers.gic.com.sg/job/Singapore-AssociateAVP%2C-Quantitative-Strategist%2C-Private-Equity/1362725766/ |
| 8 | Morgan Stanley (AlphaWise) (bank research data unit) | AlphaWise and Research Data and Modernization team | We read an FT report (2019, to be re-confirmed) that AlphaWise is a research data unit of about 100 data scientists, coders and analysts, and we would like to offer a hiring panel for its research data work. | https://www.ft.com/content/8d3aaf42-108b-11ea-a7e6-62bf4f9e548a?syn-25a6b1a6=1 |
| 9 | UBS (Quant Research and Evidence Lab) (bank research data unit) | UBS Quant Research and Evidence Lab | We read that UBS Quant Research uses traditional and alternative data and that Evidence Lab collects, cleans and sells data, so we would first ask whether Evidence Lab buys from vendors. | https://www.integrity-research.com/convergence-investment-research-alternative-data/ |
| 10 | Goldman Sachs (Global Investment Research Data Strategy) (bank research data unit) | Data Strategy team, Global Investment Research | We read an author bio saying the Data Strategy team in Global Investment Research collaborates with research teams to embed alternative data sources, and we would like to offer a hiring panel. | https://rpc.cfainstitute.org/author/ingridtierens |
| 11 | Barclays Research (Data and Investment Sciences) (bank research data unit) | Data and Investment Sciences teams | We read an (undated) Barclays publication saying the Data Science and Investment Sciences teams use alternative data and cover vetting vendors, and we would like to offer a coverage report once the team is confirmed. | https://www.ib.barclays/content/dam/barclaysmicrosites/ibpublic/documents/research/data-science/barclays-introducing-data-science-notes-updated-589kb.pdf |
| 12 | Wolfe Research (bank research data unit) | Quantitative research team | We read a RavenPack post saying Wolfe built a stock-selection model on a job-postings database covering nearly 4,000 companies, and we would like to offer a point-in-time add-on for names in Asia and India. | https://www.ravenpack.com/blog/wolfe-research-job-data-stock-performance |

## 8. Compliance and tone checklist

- [ ] Re-verify the row on the day you send: organisation, team name, route and source URL still current (every row was read 2026-11-15). Write the re-verification date in the CRM.
- [ ] Read the ledger the same day (docs/gtm/metrics-ledger-2026-12-09.md or a newer one) and refresh every number you quote; keep 86 days of history in the first message or the second at the latest.
- [ ] Send only to a generic role mailbox or a published vendor-onboarding, procurement or partnership route. No personal names, no personal emails, no LinkedIn messages to individuals. If the only route is a web form, use the form.
- [ ] Do not send without the founder's explicit approval of the batch (leads/README.md rule).
- [ ] Say the limits early: 86 days of history, coverage differs by employer and source, time open is a lower bound, stated visa only, skills are share of mentions not headcount or adoption.
- [ ] Never use the never-say words or claims listed in README.md. No competitor prices. No performance claims.
- [ ] Attribute the company's own statements on rights and compliance as the company's position dated 2026-11-16, and mark unconfirmed items `[TO VERIFY]`.
- [ ] Stop on any reply, any unsubscribe request or any "not us". Log it and do not re-contact.
- [ ] Never state or imply funding-stage, valuation or company-age coverage. Size bands are for listed issuers only.
- [ ] Make no performance claims; do not tell a research unit its notes can be improved by the data.
- [ ] UBS: Evidence Lab may compete on data; ask whether it buys from vendors before pitching.
- [ ] Wolfe Research: the evidence is a vendor's (RavenPack's) post; attribute it as such and do not criticise the incumbent.
- [ ] Sell-side and sovereign buyers: send nothing that looks like an inducement or a request for non-public information about their holdings.
- [ ] Dalio Family Office and other family offices value privacy: use the careers or vendor route only and keep the first message short.
