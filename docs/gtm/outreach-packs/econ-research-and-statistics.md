---
type: note
title: "econ research and statistics"
---

> Part of the outreach packs, issues #227 and #228. Index: [README](README.md). Leads: [../leads/econ-research-and-statistics.csv](../leads/econ-research-and-statistics.csv). Figures: [../metrics-ledger-2026-12-09.md](../metrics-ledger-2026-12-09.md) (counts) and [../metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md) (skills, datasets, size bands). Pitch source: [../segment-pitches.md](../segment-pitches.md) section 1.

# Outreach pack: economic research and statistics

Central banks, statistical offices, international bodies and research centres. Approved tier: **Research, US$6,000 to US$12,000 a year**. Draft for the founder to approve; nothing here has been sent. Facts and figures are as of the 2026-11-15 ledger and 2026-11-16 founder statements, and must be refreshed on the day of sending.

## 1. Who the buyer is and what they already use

The buyer is a statistical production or research team that already turns online job adverts into vacancy or skills statistics, or a dashboard team serving regions and occupations. The four priority-A rows in the lead file show the pattern, all from the CSV evidence column:

- **Eurostat Web Intelligence Hub:** online-job-ad data goes to ESS members each quarter, and Eurostat produces experimental ICT-specialist demand and OJA-rate statistics. The CSV note says Lightcast collects the existing WIH data and that supply is likely via a formal procurement or national-statistical-institute route.
- **Cedefop:** runs Skills-OVATE (32 countries) from Web Intelligence Hub ads and published a procurement notice for the WIH-OJA data production system. The notice covers 2020 to 2024, so look for a newer call.
- **Office for National Statistics:** uses Textkernel adverts (about 90,000 sources) for monthly labour demand statistics; it used Adzuna for weekly indices until October 2024. A public body, so expect formal procurement.
- **Labour Market Information Council (Canada):** its Canadian Job Trends Dashboard runs on daily Lightcast data, after the council piloted its own tool and tested Vicinity Jobs data.

What the segment says about incumbents (leads/README.md): Lightcast is entrenched at most research buyers; Textkernel supplies ONS; Indeed Hiring Lab and Australia's Internet Vacancy Index are free official-style series that cap willingness to pay. Position Employed as an employer-level, ATS-direct complement, never a replacement.

## 2. Hook per sub-type, with proof point and sample call

Every proof point below comes from the 2026-12-09 ledger (counts) or the 2026-11-15 ledger (skills, datasets, size bands). Run the ledger again before you send.

| Sub-type | One-sentence hook | Proof point | Sample call |
|---|---|---|---|
| Statistical offices (Eurostat, ONS) | A daily, employer-sourced vacancy series by sector, country and city, with our own coverage changes flagged and excluded, to cross-check your online-job-ad statistics. | 753,788 live postings from 14,129 careers boards; `market_breakdown` dataset of 2,874,200 rows carries raw and `roles_ex_coverage` totals. | `g.intel("series", entity="S:Health Care", days=60, dim="country", key="GB")` |
| International and skills bodies (Cedefop) | An employer-board cut of skills as share of all skill mentions, so a change in how we read postings cannot fake a trend. | In the last 30 days of the data-platform category (11,666 then, 12,598 mentions now) Databricks held 39.3% of mentions, Snowflake 33.2%, BigQuery 12.4%. That is demand named in postings, not adoption. | `g.intel("skill_trends", days=30, category="data_platform")` |
| Research centres and dashboards (LMIC) | Employer-board skill and vendor trends by city to extend a regional dashboard, after we check coverage for your country. | 176 location scopes carry live postings; `g.intel("geography", level="city", days=30)` returns them. | `g.intel("geography", level="city", days=30)` |

```python
from guaq_client import Guaq
g = Guaq()
g.intel("series", entity="S:Health Care", days=60, dim="country", key="GB")
g.intel("geography", level="city", days=30)
```

Note: the free trial exposes 30 days of history, so a `days=60` call needs the Research tier. In a trial, run the same call with `days=30`.

Method line to include whenever the series is shown: use `roles_ex_coverage` or the chained index, not raw counts; 86 days cannot support seasonal adjustment.

## 3. Four-touch email sequence

Written for a generic role mailbox, a published vendor-onboarding or procurement route, or a web form. Greeting is "Hello," because there is no personal contact. Touch 1 is 105 words including the signature. Send on days 1, 5, 12 and 21; stop on any reply. For a public body that only accepts procurement-portal registration, use touch 1 as the cover note and attach the coverage-report offer.

**Touch 1: First touch (day 1)**

Subject: An employer-board vacancy series to set beside your online-job-ad statistics

```text
Hello,

Employed by Guaq AI reads live postings (753,788 on 2026-12-09) directly from 14,129 employer careers boards and publishes a daily same-store series that leaves out our own coverage changes.

We would like to send your team a free coverage report for the sectors or regions you publish on, so you can judge whether an employer-sourced series is a useful cross-check. Our panel is 86 days old, so this is an evaluation, not a back-series.

Could you point us to the right team or vendor-onboarding route?

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 2: Follow-up 1: coverage-report offer (day 5)**

Subject: Free coverage report for your sectors or regions

```text
Hello,

A short follow-up to my note of last week. The offer stands: a free coverage report for whatever universe you name (sectors, countries, cities or a list of employers).

It shows, per name: live postings found, how many boards we read, which source types carry them, the date of the last read, and any coverage flags. Where we are thin, the report says so.

If an intake form or a generic mailbox is the right place for the list, tell us and we will use it. A 30-day API trial (2 seats, 500 calls a day) can follow if the report looks useful.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 3: Follow-up 2: method note and caveats (day 12)**

Subject: Method note: how to read our series, and where it is weak

```text
Hello,

In case it helps your assessment, here is how to read the series and where it is weak.

1. Use the same-store index or the roles_ex_coverage column, never raw counts: raw counts move when our reader gains or loses a board, and we flag those days.
2. The panel starts on 2026-09-06, so it cannot support seasonal adjustment yet.
3. Coverage differs by employer and source; the report lists thin areas.
4. Sources are public career-site endpoints read within robots.txt; our source-by-source rights review is documented in the DDQ answers, which we can send.

We would value a critical read.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 4: Break-up (day 21)**

Subject: Closing the loop on the employer-board series

```text
Hello,

We have not heard back, so we will assume this is not a priority and stop writing. If another team handles vacancy data or vendor onboarding, a forward would be appreciated; if not, no reply is needed.

The free coverage report and 30-day trial remain available at any time through hello@guaqai.me.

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

1. Which series do you publish today on vacancies, labour demand or skills, and from what source? (Listen for the incumbent and for the published method note.)
2. Is the need a cross-check on an existing statistic, a new experimental series, or a skills view? Who consumes the output?
3. Which sectors, countries or cities matter first, and which would you need before any pilot is worth running?
4. How do you test a new source? Is there a written quality or methodology gate, and does it require a minimum history length?
5. What is the route for a new data source: procurement, a research agreement, a data-sharing request? What value thresholds trigger a formal tender?
6. Who must approve data rights and licensing, and do you need the DDQ answers before a trial?
7. What would a successful 30-day trial look like in a sentence you would put in writing?
8. Do you need the data redistributed, published or cited? (Redistribution needs a separate written agreement.)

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
| Can we publish your numbers in our statistics? | Publication or redistribution needs a written agreement; the standard terms are for internal use `[TO VERIFY: wording]`. Citation of the source name in a methodological note is a conversation to have with the founder. |

## 5. Objection handling

| Objection | Answer |
|---|---|
| Only 86 days of history. | True, and we say so in the first message. We cannot support seasonal adjustment or a long back-series. What a cross-check needs first is method and flags, and the series grows by a day each day. A 30-day trial or the 6-month paid pilot lets you test it on your own holdout without underwriting the future. |
| We already use Lightcast, Textkernel or a similar vendor. | We do not ask you to replace it. Those vendors cover the broad advert universe. We are an employer-board complement: each posting is read from the employer's own careers page, with no aggregator duplicates, same-store indices and coverage flags printed. A complement is judged on whether it disagrees usefully, and the coverage report shows where. |
| Official or free series (for example Indeed Hiring Lab or a national vacancy index) already exist. | Agreed, they are good and free. Ours adds employer-level, sector and city cuts with seniority and skill fields, and a method note you can audit. If a free series covers your question, you should not buy ours; the trial is how you find out. |
| Procurement and DDQ: we cannot onboard a vendor quickly. | Understood. We can send DDQ answers (FISD-based, with state markers) before any trial, register on a procurement portal, and keep the first step at the free tier so no contract is needed to evaluate. For a formal tender we would rather wait for the right call than rush it. |
| Is any of this material non-public information? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` |
| Data rights: is scraping allowed? | Sources are public career-site endpoints, read within robots.txt: paths that robots.txt disallows are not scraped. The reader uses an honest browser user agent that identifies the company and gives a way to contact it. We use no proxies and no CAPTCHA solvers; headless-browser sessions for JavaScript-rendered pages use a stealth library, disclosed in the DDQ. SmartRecruiters has approved data sharing. We have had no litigation to date. A source-by-source rights review is documented in our DDQ answers (position stated by the company on 2026-11-16; we have not independently verified it). We do not claim blanket compliance with every vendor's terms of use. `[TO VERIFY: written SmartRecruiters approval on file before attributing it to a buyer; Workday customer-hosted sites: counsel opinion status.]` |
| Price: public budgets are small. | The Research tier is US$6,000 to US$12,000 a year (5 seats, 20,000 calls a day, full history, datasets), set for universities, statistical agencies and government workforce bodies. The first five logos get 40% off for 12 months. Public bodies often have a lower-value or pilot route `[TO VERIFY per body]`; we invoice manually in USD and will discuss local-currency invoicing `[FOUNDER]`. |

## 6. The offer

Billing is a manual invoice. There is no online checkout. Prospects contact hello@guaqai.me or +91 90030 37804, and the page https://jobs.guaqai.me/hiring-intelligence is being built `[TO VERIFY: do not link it in an email until it is live]`. Tiers below were approved by the founder on 2026-11-16 (USD per year).

| Step | What the buyer gets | Cost |
|---|---|---|
| 1. Free coverage report | A report for the buyer's own universe (named employers, sectors, regions or tickers): live postings found, boards read, source mix per name, last read date, coverage flags and thin names listed as thin. Built by the founder from the production panel and checked against the metrics ledger the day it is sent. | Free |
| 2. 30-day trial | An organisation trial on a 30-day clock: 2 seats, 500 calls a day, 30 days of history, no datasets. Enough to run the sample calls in this pack against their universe. | Free |
| 3. Research tier | 5 seats, 20,000 calls a day, full history, datasets. | US$6,000 to US$12,000 a year |

**Design-partner terms (first five logos across all segments, not five per pack):** 40% off list for 12 months, which on this tier works out to US$3,600 to US$7,200 for the first 12 months (arithmetic on the approved range); in return, a named reference, a written success test agreed before the start, and feedback calls. For buyers who want a longer look than 30 days, a 6-month paid pilot at about US$3,000, credited to the annual contract if they convert. `[TO VERIFY: pricing-strategy.md also proposes a second-year price lock; it was not in the 2026-11-16 approval, so do not offer it.]`

- Statistical offices and international bodies: a formal tender or ESS-member-only channel (Eurostat, ONS) may mean the free coverage report and trial are the only realistic first steps; log the procurement route rather than pressing.
- A statistical agency can run the whole evaluation at the free tier; the paid step is the Research tier.

Rules for this offer: never quote a competitor's price; quote an enterprise price only after the coverage report; say "S3-compatible delivery, rolling out" and never "live" until a customer read-only token has been tested end to end; GST registration and invoice tax treatment are not settled `[TO VERIFY with the accountant before the first invoice]`.

## 7. Priority-A leads

The opening sentences cite only what the CSV evidence column says. Replace with the live team name after you re-verify the source. There are 4 priority-A rows in this file.

| # | Organisation (segment) | Route to approach (from the CSV) | Tailored opening sentence | Source URL (read 2026-11-15) |
|---|---|---|---|---|
| 1 | Eurostat (Web Intelligence Hub) (statistical_office) | Web Intelligence Hub OJA team (Eurostat / CROS portal) | We read that the Web Intelligence Hub releases online-job-ad data to ESS members each quarter and produces experimental ICT-specialist demand statistics, and we would like to offer an employer-board series to set beside them. | https://cros.ec.europa.eu/wih/oja |
| 2 | Cedefop (intl_org) | Skills in online job advertisements project / Skills-OVATE (public procurement page) | We read that Cedefop runs Skills-OVATE from Web Intelligence Hub online job ads and has published a procurement notice for the WIH-OJA data production system, so we would like to offer an ATS-sourced skill share-of-mentions cut for your review. | https://www.cedefop.europa.eu/en/about-cedefop/public-procurement/towards-european-web-intelligence-hub-european-system-collection-and-analysis-online-job |
| 3 | Office for National Statistics (statistical_office) | Vacancy Survey team / Labour demand volumes release (Textkernel-based) | We read that ONS publishes monthly labour demand volumes from Textkernel adverts, and we would like to offer a same-store employer panel with seniority and stated-visa fields as a second, employer-sourced series. | https://www.ons.gov.uk/employmentandlabourmarket/peopleinwork/employmentandemployeetypes/methodologies/measuringlabourdemandvolumesacrosstheukusingtextkerneldatauserguide |
| 4 | Labour Market Information Council (LMIC) (think_tank) | Canadian Job Trends Dashboard team | We read that the Canadian Job Trends Dashboard is built on daily-updated Lightcast posting data, and once we have checked our Canada coverage we would like to offer employer-board skill and vendor trends alongside it. | https://lmic-cimt.ca/canadian-job-trends-dashboard/faq/ |

## 8. Compliance and tone checklist

- [ ] Re-verify the row on the day you send: organisation, team name, route and source URL still current (every row was read 2026-11-15). Write the re-verification date in the CRM.
- [ ] Read the ledger the same day (docs/gtm/metrics-ledger-2026-12-09.md or a newer one) and refresh every number you quote; keep 86 days of history in the first message or the second at the latest.
- [ ] Send only to a generic role mailbox or a published vendor-onboarding, procurement or partnership route. No personal names, no personal emails, no LinkedIn messages to individuals. If the only route is a web form, use the form.
- [ ] Do not send without the founder's explicit approval of the batch (leads/README.md rule).
- [ ] Say the limits early: 86 days of history, coverage differs by employer and source, time open is a lower bound, stated visa only, skills are share of mentions not headcount or adoption.
- [ ] Never use the never-say words or claims listed in README.md. No competitor prices. No performance claims.
- [ ] Attribute the company's own statements on rights and compliance as the company's position dated 2026-11-16, and mark unconfirmed items `[TO VERIFY]`.
- [ ] Stop on any reply, any unsubscribe request or any "not us". Log it and do not re-contact.
- [ ] Statistical bodies are bound by procurement rules: send nothing that reads as an inducement, and keep the first ask to a coverage report.
- [ ] Do not say the series predicts, leads or nowcasts official figures. Say it is a high-frequency covariate to cross-check, with 86 days of history.
- [ ] Cedefop: the CSV notice covers 2020 to 2024; check for a newer call before referring to any tender. ONS: the Adzuna series was discontinued in October 2024 per the CSV; do not mention a competitor beyond what the source says.
- [ ] LMIC (Canada): check our Canada coverage first and say plainly that Lightcast is the supplier its FAQ names.
