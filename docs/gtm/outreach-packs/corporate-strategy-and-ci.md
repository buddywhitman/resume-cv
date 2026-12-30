---
type: note
title: "corporate strategy and ci"
---

> Part of the outreach packs, issues #227 and #228. Index: [README](README.md). Leads: [../leads/corporate-strategy-and-ci.csv](../leads/corporate-strategy-and-ci.csv). Figures: [../metrics-ledger-2026-12-09.md](../metrics-ledger-2026-12-09.md) (counts) and [../metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md) (skills, datasets, size bands). Pitch source: [../segment-pitches.md](../segment-pitches.md) section 10.

# Outreach pack: corporate strategy and competitive intelligence

Strategy consultancies, staffing and RPO firms, HR-tech platforms and talent-intelligence teams inside large companies. Approved tier: **Team, US$18,000 to US$30,000 a year**. Draft for the founder to approve; nothing here has been sent. Refresh every figure on the day of sending.

## 1. Who the buyer is and what they already use

The buyer is a research, market-intelligence, talent-intelligence or data-partnership team that already turns job postings into published research, client deliverables or an embedded product. From the CSV evidence column:

- **Strategy consultancies:** PwC (Global AI Jobs Barometer, 841 million Lightcast job-ad observations), Boston Consulting Group (joint reports with Lightcast and Burning Glass), Nous Group (DAWN platform dashboard for an Australian university built on Burning Glass data).
- **Staffing and RPO:** Randstad Market Intelligence (analyses of 50 million postings; data supplier not named, so ask first whether it runs its own scraper or a licence), Kelly Services EMEA (Textkernel Labor Market Insights).
- **HR-tech platforms:** Beamery (TalentNeuron partnership), Orgvue (Lightcast embedded, March 2025), One Model (Lightcast alliance, October 2023). These are partner or channel conversations, not a first call, and some are competitors in the broader talent-data market.
- **Talent-intelligence teams inside corporates:** Roche (TalentNeuron), Stryker (Stratigens).

Incumbents named in the CSV: Lightcast, Burning Glass, Textkernel, TalentNeuron, Stratigens. Several evidence rows are vendor marketing or vendor case studies, so re-read each source before quoting it. Our history is 86 days, so pitch a named-employer add-on, a competitor-hiring view and a vendor-share read, not a replacement panel.

## 2. Hook per sub-type, with proof point and sample call

| Sub-type | One-sentence hook | Proof point | Sample call |
|---|---|---|---|
| Strategy consultancies and market-intelligence teams | A named-employer add-on to posting-based skills research: employer-level skill and vendor share of mentions that a broad panel cannot show. | Data-platform vendor share of mentions, last 30 days: Databricks 39.3%, Snowflake 33.2%, BigQuery 12.4%, Redshift 5.7%, ClickHouse 4.2% (up 1.0 point), on 12,598 mentions, with the base set after the last tagging break. | `g.intel("skill_trends", days=30, category="data_platform")` |
| Staffing and RPO market-intelligence teams | Which employers are opening roles, in which functions and cities, read from employers' own boards, to find clients and size demand. | 753,788 live postings from 14,129 boards in 176 location scopes. | `g.intel("movers", group="company", days=30)` |
| HR-tech and people-analytics platforms (partner route) | An employer-board source with function, seniority and skill fields and a sha256-catalogued Parquet delivery for embedding competitor-hiring views. | Six daily Parquet datasets (about 250 MB total, 64 partitions each) with a sha256 catalog; `company_daily` carries cap and employee bands for listed issuers. | `guaq datasets company_daily --download ./employed --since 2026-10-01` |
| Corporate talent-intelligence teams (Roche, Stryker) | Where competitors are expanding, which technologies they hire for, and who competes for your talent. | The `company` view: profile, talent competitors and posting flow; `lifecycle` shows how long roles stay open (a lower bound, not time to fill). | `g.intel("compare", entity="C:Roche,C:Novartis", days=30, dim="function")` `[TO VERIFY: C: entity names resolve]` |

```python
from guaq_client import Guaq
g = Guaq()
g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")
g.intel("skill_trends", days=30, category="data_platform")
```

Note: `days=60` needs a paid tier (the trial exposes 30 days of history). Vendor teams use share of mentions by category as a competitive read; never call it market share.

## 3. Four-touch email sequence

Written for a generic role mailbox, a published partnership or data-integration route, or a web form. Greeting is "Hello," because there is no personal contact. Touch 1 is 105 words including the signature. Send on days 1, 5, 12 and 21; stop on any reply.

**Touch 1: First touch (day 1)**

Subject: Named-employer hiring data to complement your labour-market sources

```text
Hello,

Employed by Guaq AI reads live postings (753,788 on 2026-12-09) directly from 14,129 employer careers boards, and shows where named competitors are expanding, in which functions, and which technologies and vendors they hire for.

We would like to send your team a free coverage report on the employers or sectors you track, as a complement to your current sources rather than a replacement. Our history is only 86 days, so we would suggest a short trial first.

Which team or partnership route should we use?

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 2: Follow-up 1: coverage-report offer (day 5)**

Subject: Free coverage report for the employers you track

```text
Hello,

Following up on my note. Send us a list of employers, sectors or competitor sets and we will return a free coverage report: live postings found per employer, function and seniority mix, which sources carry each name, last read date, and a flag wherever we are thin.

If useful, a 30-day trial follows (2 seats, 500 calls a day, 30 days of history), including the compare, company, technologies and vendor-share views.

A partnership or data-integration route is also fine if that is how new sources are evaluated.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 3: Follow-up 2: method note and caveats (day 12)**

Subject: Method note and what our vendor shares do and do not mean

```text
Hello,

A method note with the caveats first.

1. History starts 2026-09-06 (86 days). We cannot show multi-year trends.
2. Vendor and skill figures are share of mentions in postings in a window, a demand signal, not installed base or adoption.
3. Same-store change counts only employers read on both days, so a new board never reads as expansion.
4. Sector labels are sourced for listed issuers; others are labelled inferred. Size bands exist for listed issuers only.
5. Sources are public career-site endpoints read within robots.txt. Our rights review is documented in the DDQ answers, which we can send with an NDA if you prefer.

We would value your read.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 4: Break-up (day 21)**

Subject: Closing this thread

```text
Hello,

We have not had a reply, so we will stop writing. If competitive intelligence or data partnerships sits with another team, a forward would be welcome. The free coverage report and 30-day trial remain available through hello@guaqai.me.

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

1. Which labour-market or posting sources do you use today, and for which deliverable (a published report, client work, a product, an internal brief)?
2. Is the need a named-employer view, a skills or vendor-share view, a location-planning input, or data to embed in your own product?
3. Which employers, sectors, cities or competitor sets would you want covered first?
4. Who owns the incumbent contract, when does it renew, and is this additive budget or a swap?
5. How would you evaluate a new source: a trial dataset, an API pull, a side-by-side against the incumbent? What would make it fail?
6. Do you need to redistribute or embed the data (client deliverables, a product)? That needs a separate written agreement.
7. What are your procurement and security steps for a vendor of our size (a young company, single edge host)?
8. Is there a timeline, an event or a deliverable this has to land for?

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
| Can we embed it in a client deliverable or our product? | Client deliverables that cite derived figures are a conversation about attribution; embedding raw or near-raw data in a product is redistribution and needs a written agreement `[TO VERIFY: wording]`. The standard terms are for internal use. |
| Are you a competitor to our data supplier? | We are an employer-board source with a short history, not a replacement for a broad panel. For HR-tech partners we would structure it as an added source. |

## 5. Objection handling

| Objection | Answer |
|---|---|
| Only 86 days of history. | True. Our value for you is the named-employer view and the freshness of postings read directly from employer boards, not history depth. A 30-day trial or a paid 6-month pilot tests that on your own list while the panel grows. |
| We already have Lightcast, Textkernel, TalentNeuron, Burning Glass or Stratigens. | Keep it. We pitch a named-employer, ATS-direct complement: no aggregator duplicates, same-store change, function and seniority splits per employer and vendor share by category. The coverage report shows overlap and differences on your list before you decide. We will not criticise your supplier. |
| A free official series or our own scraper already covers this. | Where a free series answers the question, use it. If you run your own scraper, ask whether you want to maintain 14,129 boards and the tagging and coverage flags; the trial is how you compare. |
| Procurement and DDQ. | We can send DDQ answers (FISD-based, with state markers), sign an NDA and complete a vendor questionnaire. Billing is a manual invoice. For an enterprise purchase we quote only after the coverage report. |
| Is any of this material non-public information? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` |
| Data rights: is scraping allowed? | Sources are public career-site endpoints, read within robots.txt: paths that robots.txt disallows are not scraped. The reader uses an honest browser user agent that identifies the company and gives a way to contact it. We use no proxies and no CAPTCHA solvers; headless-browser sessions for JavaScript-rendered pages use a stealth library, disclosed in the DDQ. SmartRecruiters has approved data sharing. We have had no litigation to date. A source-by-source rights review is documented in our DDQ answers (position stated by the company on 2026-11-16; we have not independently verified it). We do not claim blanket compliance with every vendor's terms of use. `[TO VERIFY: written SmartRecruiters approval on file before attributing it to a buyer; Workday customer-hosted sites: counsel opinion status.]` |
| Price. | Team is US$18,000 to US$30,000 a year (5 seats, 20,000 calls a day, full history, datasets). The first five logos get 40% off for 12 months; a 6-month paid pilot at about US$3,000 is credited if you convert. Embedding or redistribution is quoted separately. We do not discuss another vendor's price. |

## 6. The offer

Billing is a manual invoice. There is no online checkout. Prospects contact hello@guaqai.me or +91 90030 37804, and the page https://jobs.guaqai.me/hiring-intelligence is being built `[TO VERIFY: do not link it in an email until it is live]`. Tiers below were approved by the founder on 2026-11-16 (USD per year).

| Step | What the buyer gets | Cost |
|---|---|---|
| 1. Free coverage report | A report for the buyer's own universe (named employers, sectors, regions or tickers): live postings found, boards read, source mix per name, last read date, coverage flags and thin names listed as thin. Built by the founder from the production panel and checked against the metrics ledger the day it is sent. | Free |
| 2. 30-day trial | An organisation trial on a 30-day clock: 2 seats, 500 calls a day, 30 days of history, no datasets. Enough to run the sample calls in this pack against their universe. | Free |
| 3. Team tier | The same entitlements as Research: 5 seats, 20,000 calls a day, full history, datasets. | US$18,000 to US$30,000 a year |
| Enterprise (multi-desk, or a buyer that needs S3) | 25 seats, unlimited calls, datasets, S3-compatible delivery once live (it is rolling out; today files download over the API), DDQ and security support. Quote only after the coverage report. | From US$48,000 a year, quoted; do not publish |

**Design-partner terms (first five logos across all segments, not five per pack):** 40% off list for 12 months, which on this tier works out to US$10,800 to US$18,000 for the first 12 months (arithmetic on the approved range); in return, a named reference, a written success test agreed before the start, and feedback calls. For buyers who want a longer look than 30 days, a 6-month paid pilot at about US$3,000, credited to the annual contract if they convert. `[TO VERIFY: pricing-strategy.md also proposes a second-year price lock; it was not in the 2026-11-16 approval, so do not offer it.]`

- HR-tech and staffing partners that want to embed or resell: do not quote a price on the first call; scope the redistribution rights, then quote as an Enterprise or partnership agreement from US$48,000 `[FOUNDER: partnership pricing is not approved]`.
- Corporate talent-intelligence teams are the cleanest Team-tier buyers: internal use, a named competitor list, a written success test.

Rules for this offer: never quote a competitor's price; quote an enterprise price only after the coverage report; say "S3-compatible delivery, rolling out" and never "live" until a customer read-only token has been tested end to end; GST registration and invoice tax treatment are not settled `[TO VERIFY with the accountant before the first invoice]`.

## 7. Priority-A leads

The opening sentences cite only what the CSV evidence column says. There are 10 priority-A rows; the CSV marks some as competitors or channel partners, so choose the route to match.

| # | Organisation (segment) | Route to approach (from the CSV) | Tailored opening sentence | Source URL (read 2026-11-15) |
|---|---|---|---|---|
| 1 | PwC (strategy-consultancy) | Global AI Jobs Barometer research team | We read in the methodology appendix that the Global AI Jobs Barometer draws on 841 million Lightcast job-ad observations and reports skill share of mentions, and we would like to offer a named-employer add-on to that work. | https://www.pwc.com/gx/en/issues/artificial-intelligence/job-barometer/2025/methodology-report.pdf |
| 2 | Boston Consulting Group (strategy-consultancy) | Skills and workforce research (joint reports with Lightcast and Burning Glass) | We read that your skills and workforce research has been published jointly with Lightcast on a 22-million-posting analysis, and we would like to offer employer-level trends that could feed client work. | https://lightcast.io/resources/reports/bcg-paper-ceiling |
| 3 | Nous Group (strategy-consultancy) | DAWN data-assets platform and labour market analytics team | We read the case study on the labour market dashboard built for RMIT in your DAWN platform from job-ad data, and we would like to offer a daily employer-board feed that your analytics team could evaluate. | https://nousgroup.com/case-studies/labour-market-data-course-development |
| 4 | Randstad (Market Intelligence) (staffing-rpo) | Randstad Market Intelligence team | We read your March 2026 press release on an analysis of 50 million job postings for skilled trades, and we would like to offer a named-employer feed to add depth to your market intelligence work. | https://www.randstad.com/press/2026/ai-cant-build-data-centers-global-demand-for-skilled-trades-soars-in-the-ai-era/ |
| 5 | Kelly Services (EMEA) (staffing-rpo) | EMEA service and market-vacancy team | We read on a Textkernel page that the head of Kelly Services UK and Ireland is quoted on Textkernel Labor Market Insights across EMEA, and we would like to offer employer-board postings as a second view. | https://www.textkernel.com/jobfeed/ |
| 6 | Beamery (hr-tech) | Talent Market Insights product | We read that Beamery and TalentNeuron formed a partnership to bring labour-market data into Talent Market Insights, and we would like to explore whether an employer-board source could sit alongside it. | https://www.businesswire.com/news/home/20240806523727/en/Transforming-Talent-Decisions-Beamery-and-TalentNeuron-Form-Strategic-Partnership-Bringing-AI-and-Labor-Market-Intelligence-Together |
| 7 | Orgvue (hr-tech) | Partner integrations (Lightcast data inside Orgvue) | We read that Orgvue embeds Lightcast job-demand and skills data in workforce planning (March 2025), and we would like to explore an employer-level feed that adds competitor hiring views. | https://www.prnewswire.com/news-releases/orgvue-partners-with-lightcast-to-embed-market-intelligence-in-workforce-transformation-and-skills-based-workforce-planning-302403863.html |
| 8 | One Model (hr-tech) | Partnership and data integration team | We read that One Model brings Lightcast labour-market data into people analytics (October 2023), and we would like to explore a second feed for customers who want competitor hiring. | https://lightcast.io/resources/blog/one-model-press-release-10-09-2023 |
| 9 | Roche (talent-intelligence) | Talent competitive intelligence team | We read that Roche's talent competitive intelligence team uses external data for talent supply, demand and competitor workforces, and we would like to offer ATS-direct competitor hiring data for evaluation. | https://www.talentneuron.com/blog/how-roche-is-turning-competitive-intelligence-into-a-business-capability |
| 10 | Stryker (talent-intelligence) | Talent intelligence function | We read that your talent intelligence function uses an external platform for location and competitive intelligence, and we would like to offer employer-level competitor hiring data for evaluation. | https://www.stratigens.com/stryker |

## 8. Compliance and tone checklist

- [ ] Re-verify the row on the day you send: organisation, team name, route and source URL still current (every row was read 2026-11-15). Write the re-verification date in the CRM.
- [ ] Read the ledger the same day (docs/gtm/metrics-ledger-2026-12-09.md or a newer one) and refresh every number you quote; keep 86 days of history in the first message or the second at the latest.
- [ ] Send only to a generic role mailbox or a published vendor-onboarding, procurement or partnership route. No personal names, no personal emails, no LinkedIn messages to individuals. If the only route is a web form, use the form.
- [ ] Do not send without the founder's explicit approval of the batch (leads/README.md rule).
- [ ] Say the limits early: 86 days of history, coverage differs by employer and source, time open is a lower bound, stated visa only, skills are share of mentions not headcount or adoption.
- [ ] Never use the never-say words or claims listed in README.md. No competitor prices. No performance claims.
- [ ] Attribute the company's own statements on rights and compliance as the company's position dated 2026-11-16, and mark unconfirmed items `[TO VERIFY]`.
- [ ] Stop on any reply, any unsubscribe request or any "not us". Log it and do not re-contact.
- [ ] Several rows are competitors or channel partners (Beamery, Orgvue, One Model): use the partnership route and do not send them the discount or trial offers meant for end customers.
- [ ] Do not disparage a named supplier (Lightcast, Textkernel, TalentNeuron, Burning Glass, Stratigens). State what we add.
- [ ] Do not say "market share" for vendor share of mentions; say share of mentions in postings in the last 30 days.
- [ ] Randstad: the data supplier is not named in the source; ask, do not assume.
- [ ] Vendor-marketing sources (Kelly, Roche, Stryker, Beamery, Orgvue, One Model) are not the buyer's own statement: attribute precisely ("we read that...") and re-read before use.
