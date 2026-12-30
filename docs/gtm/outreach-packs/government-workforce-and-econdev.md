---
type: note
title: "government workforce and econdev"
---

> Part of the outreach packs, issues #227 and #228. Index: [README](README.md). Leads: [../leads/government-workforce-and-econdev.csv](../leads/government-workforce-and-econdev.csv). Figures: [../metrics-ledger-2026-12-09.md](../metrics-ledger-2026-12-09.md) (counts) and [../metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md) (skills, datasets, size bands). Pitch source: [../segment-pitches.md](../segment-pitches.md) section 2.

# Outreach pack: government workforce and economic development

State labour-market-information units, workforce boards, economic-development agencies and local skills bodies. Approved tier: **Research, US$6,000 to US$12,000 a year**. Draft for the founder to approve; nothing here has been sent. Refresh every figure on the day of sending.

## 1. Who the buyer is and what they already use

The buyer is a labour-market-information or research unit that already pays for job-posting analytics to inform local workforce boards, skills funding or investment attraction. The three priority-A rows show the pattern, from the CSV evidence column:

- **Massachusetts Executive Office of Labor and Workforce Development:** its annual report says Workforce Information Grant funds pay for Conference Board HWOL Analytics and Lightcast Labor Developer for local boards. Funded from US Department of Labor grants; state procurement.
- **Illinois Department of Employment Security:** runs Conference Board-Lightcast Help Wanted OnLine reports by region (October 2026 edition) and, per the CSV, publishes monthly job-ad counts by employer and occupation.
- **New Jersey Department of Labor and Workforce Development:** a January 2026 report analyses 2025 New Jersey job-posting data using Lightcast.

Incumbents are Lightcast and the Conference Board HWOL series. The segment pitch is a regional employer-level supplement: which employers are expanding, which skills and sectors are growing, who competes for the same talent. Do not pitch national totals (outreach.md). Budgets are small, and funding often comes from grants with their own purchase rules.

## 2. Hook per sub-type, with proof point and sample call

| Sub-type | One-sentence hook | Proof point | Sample call |
|---|---|---|---|
| State labour-market-information units | A daily employer-level panel of who is opening roles in your state, by function and skill, to supplement your existing posting analytics. | 753,788 live postings from 14,129 employer boards; 176 location scopes carry live postings. | `g.intel("movers", group="industry", days=30, entity="S:Information Technology")` |
| Workforce boards and skills bodies | Skills rising and falling in your region, ranked by share of all skill mentions so a change in how we read postings cannot fake a trend. | In the last 30 days of one vendor category, Databricks 39.3%, Snowflake 33.2%, BigQuery 12.4% of mentions: an example of the read, not a regional finding. | `g.intel("skill_trends", days=30, entity="S:Information Technology")` |
| Economic-development agencies | Which employers are expanding in your region, in which functions, and who competes with them for talent. | The `company` view gives profile, talent competitors and posting flow; `roles` lists the live postings behind any view. | `g.intel("movers", group="company", days=30)` |

```python
from guaq_client import Guaq
g = Guaq()
g.intel("movers", group="industry", days=30, entity="S:Information Technology")
g.intel("skill_trends", days=30, entity="S:Information Technology")
```

Limits to state in the first or second message: strongest coverage is in the US, UK, Europe and India, so check the target region before any pilot and send the coverage report first. Sector labels: 5,354 employers carry a sector, of which 867 are sourced from GICS, ICB or NSE labels and 4,487 are inferred and labelled `inferred:*`; append `|sourced` to an entity key to drop the inferred rows.

## 3. Four-touch email sequence

Written for a generic role mailbox, a published vendor-registration or procurement route, or a web form. Greeting is "Hello," because there is no personal contact. Touch 1 is 114 words including the signature. Send on days 1, 5, 12 and 21; stop on any reply.

**Touch 1: First touch (day 1)**

Subject: Employer-level hiring data for your region: free coverage report

```text
Hello,

Employed by Guaq AI reads live postings (753,788 on 2026-12-09) directly from employers' own careers boards and shows, for any region, which employers are opening roles, in which functions and skills, and who they compete with for talent.

We would like to send your labour market information team a free coverage report for your state or region, so you can see how well we cover it before any discussion. Our panel is 86 days old, so this is a supplement to your existing sources.

Could you tell us the right team or vendor-registration route?

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 2: Follow-up 1: coverage-report offer (day 5)**

Subject: Your region: the free coverage report

```text
Hello,

Following up on my earlier note. The free coverage report for your region is ready to build once you name the area: a state, a set of counties or cities, or a list of target employers.

It lists live postings found, the employers with the most open roles, the functions and skills they name, and the sources we read them from. Where our coverage is thin we say so, and we do not count thin areas toward any total.

A 30-day API trial (2 seats, 500 calls a day, 30 days of history) can follow if it helps your analysts.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 3: Follow-up 2: method note and caveats (day 12)**

Subject: Method note and limits of the regional panel

```text
Hello,

A short method note, including where the panel is weak.

1. History starts 2026-09-06 (86 days), so there is no year-on-year comparison yet.
2. Coverage differs by employer and source; strongest in the US, UK, Europe and India, and we check the target region before any pilot.
3. Same-store change counts only employers we read on both days, so a new board never looks like a hiring surge.
4. Sources are public career-site endpoints read within robots.txt. The source-by-source rights review is documented in our DDQ answers, which we can send to your procurement or legal team.

We are glad to be told where this falls short.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 90030 37804
```

**Touch 4: Break-up (day 21)**

Subject: Stopping here unless useful

```text
Hello,

We have not had a reply, so we will stop writing. If a different unit handles labour market information or vendor registration, a forward would be welcome. The free coverage report and the 30-day trial stay available through hello@guaqai.me.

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

1. Which posting analytics do you buy or receive today, who pays (state funds or a grant), and when does it renew?
2. Who uses the output: local workforce boards, economic-development staff, training-funding panels, ministers' briefings?
3. Which region, counties or cities and which sectors matter most, and which employers do you track by name?
4. What decision would employer-level data change: investment attraction, training funding, skills-gap evidence?
5. What is the purchasing route and value threshold for a pilot, and are grant rules a constraint (allowable cost, vendor registration, sole-source justification)?
6. Do you have a vendor-registration or security questionnaire we should complete before a trial?
7. Which currency and invoicing method do you need? (We invoice manually; local-currency invoicing is `[FOUNDER]`.)
8. What would you want to see in a 30-day trial to justify a Research-tier purchase?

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
| Can we use it to evidence a funding application or publish a regional report? | Internal analysis is covered by the licence. Publishing figures in a public report needs a written agreement on attribution and redistribution `[TO VERIFY: wording]`. Always state the 86-day history and the coverage caveats. |

## 5. Objection handling

| Objection | Answer |
|---|---|
| Only 86 days of history. | True. There is no year-on-year view yet. The panel suits employer-level questions that a stock of current postings can answer today: who is hiring, in what functions and skills, where. History grows daily and the 30-day trial costs nothing, so you can test it on your own region. |
| We already pay for Lightcast or Conference Board HWOL. | Keep them. We are a supplement: postings read directly from employers' own careers pages, no aggregator duplicates, same-store change, and per-employer function and seniority views. The coverage report shows where our region view agrees or disagrees with what you already hold. |
| Free official series already cover this (for example state job-ad counts). | If a free series answers your question you should use it. Ours adds employer, skill and seniority detail by region. The trial is how you check whether that detail changes a decision. |
| Procurement and DDQ: we need a formal process. | We expect that. We can send FISD-based DDQ answers with status markers, complete a vendor questionnaire, and keep the first step free so no contract is needed. Billing is a manual invoice, not an online checkout, which usually suits a purchase-order process. |
| Is any of this material non-public information? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` |
| Data rights: is scraping allowed? | Sources are public career-site endpoints, read within robots.txt: paths that robots.txt disallows are not scraped. The reader uses an honest browser user agent that identifies the company and gives a way to contact it. We use no proxies and no CAPTCHA solvers; headless-browser sessions for JavaScript-rendered pages use a stealth library, disclosed in the DDQ. SmartRecruiters has approved data sharing. We have had no litigation to date. A source-by-source rights review is documented in our DDQ answers (position stated by the company on 2026-11-16; we have not independently verified it). We do not claim blanket compliance with every vendor's terms of use. `[TO VERIFY: written SmartRecruiters approval on file before attributing it to a buyer; Workday customer-hosted sites: counsel opinion status.]` |
| Price: grant budgets are tight. | The Research tier is US$6,000 to US$12,000 a year (5 seats, 20,000 calls a day, full history, datasets). The first five logos get 40% off for 12 months, and a 6-month paid pilot at about US$3,000 is credited if you convert. We will not quote another vendor's price. |

## 6. The offer

Billing is a manual invoice. There is no online checkout. Prospects contact hello@guaqai.me or +91 90030 37804, and the page https://jobs.guaqai.me/hiring-intelligence is being built `[TO VERIFY: do not link it in an email until it is live]`. Tiers below were approved by the founder on 2026-11-16 (USD per year).

| Step | What the buyer gets | Cost |
|---|---|---|
| 1. Free coverage report | A report for the buyer's own universe (named employers, sectors, regions or tickers): live postings found, boards read, source mix per name, last read date, coverage flags and thin names listed as thin. Built by the founder from the production panel and checked against the metrics ledger the day it is sent. | Free |
| 2. 30-day trial | An organisation trial on a 30-day clock: 2 seats, 500 calls a day, 30 days of history, no datasets. Enough to run the sample calls in this pack against their universe. | Free |
| 3. Research tier | 5 seats, 20,000 calls a day, full history, datasets. | US$6,000 to US$12,000 a year |

**Design-partner terms (first five logos across all segments, not five per pack):** 40% off list for 12 months, which on this tier works out to US$3,600 to US$7,200 for the first 12 months (arithmetic on the approved range); in return, a named reference, a written success test agreed before the start, and feedback calls. For buyers who want a longer look than 30 days, a 6-month paid pilot at about US$3,000, credited to the annual contract if they convert. `[TO VERIFY: pricing-strategy.md also proposes a second-year price lock; it was not in the 2026-11-16 approval, so do not offer it.]`

- Public bodies: ask for the purchase-order route and the pilot threshold in the discovery call; do not assume the free trial avoids a security review.
- Regional coverage report first: if our coverage of the target region is thin, say so and offer to revisit in a month rather than selling a gap.

Rules for this offer: never quote a competitor's price; quote an enterprise price only after the coverage report; say "S3-compatible delivery, rolling out" and never "live" until a customer read-only token has been tested end to end; GST registration and invoice tax treatment are not settled `[TO VERIFY with the accountant before the first invoice]`.

## 7. Priority-A leads

The opening sentences cite only what the CSV evidence column says. There are 3 priority-A rows. The CSV records that Invest India and state economic-development corporations were dropped because nothing was confirmed, so do not add them without a source.

| # | Organisation (segment) | Route to approach (from the CSV) | Tailored opening sentence | Source URL (read 2026-11-15) |
|---|---|---|---|---|
| 1 | Massachusetts Executive Office of Labor and Workforce Development (state_lmi) | Department of Economic Research (Workforce Information Grant) | We read in the 2024 ETA annual performance report that Workforce Information Grant funds pay for HWOL Analytics and Lightcast Labor Developer for local boards, and we would like to offer a daily employer-board panel as a supplement. | https://www.mass.gov/doc/2024-eta-annual-performance-report/download |
| 2 | Illinois Department of Employment Security (state_lmi) | Labor Market Information HWOL program | We saw that IDES runs Conference Board-Lightcast Help Wanted OnLine reports by region (October 2026 edition on your Labor Market Information page), and we would like to offer employer-board skills and seniority cuts alongside them. | https://ides.illinois.gov/resources/labor-market-information/hwol.html |
| 3 | New Jersey Department of Labor and Workforce Development (state_lmi) | Office of Research and Information (Division of Economic and Demographic Research) | We read your January 2026 report analysing 2025 New Jersey job-posting data with Lightcast, and we would like to offer same-store employer-level skills and sector cuts for the state. | https://www.nj.gov/labor/labormarketinformation/assets/PDFs/JOLTS/Lightcast%20Region%202025.pdf |

## 8. Compliance and tone checklist

- [ ] Re-verify the row on the day you send: organisation, team name, route and source URL still current (every row was read 2026-11-15). Write the re-verification date in the CRM.
- [ ] Read the ledger the same day (docs/gtm/metrics-ledger-2026-12-09.md or a newer one) and refresh every number you quote; keep 86 days of history in the first message or the second at the latest.
- [ ] Send only to a generic role mailbox or a published vendor-onboarding, procurement or partnership route. No personal names, no personal emails, no LinkedIn messages to individuals. If the only route is a web form, use the form.
- [ ] Do not send without the founder's explicit approval of the batch (leads/README.md rule).
- [ ] Say the limits early: 86 days of history, coverage differs by employer and source, time open is a lower bound, stated visa only, skills are share of mentions not headcount or adoption.
- [ ] Never use the never-say words or claims listed in README.md. No competitor prices. No performance claims.
- [ ] Attribute the company's own statements on rights and compliance as the company's position dated 2026-11-16, and mark unconfirmed items `[TO VERIFY]`.
- [ ] Stop on any reply, any unsubscribe request or any "not us". Log it and do not re-contact.
- [ ] Public-sector rules: send no gifts or hospitality offers, and keep every claim modest and sourced.
- [ ] Do not use national totals as the headline; lead with the region the team serves.
- [ ] Do not state that Lightcast or HWOL data is deficient. Say what we add.
- [ ] Grant-funded purchases may require sole-source or competitive justification: offer the documents, never press for a shortcut.
