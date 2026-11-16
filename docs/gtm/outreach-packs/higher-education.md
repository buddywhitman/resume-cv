> Part of the outreach packs, issues #227 and #228. Index: [README](README.md). Leads: [../leads/higher-education.csv](../leads/higher-education.csv). Figures: [../metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md). Pitch source: [../segment-pitches.md](../segment-pitches.md) section 3.

# Outreach pack: higher education

Universities, colleges, regulators and online-learning teams that design curricula and employability services. Approved tier: **Research, US$6,000 to US$12,000 a year**. Draft for the founder to approve; nothing here has been sent. Refresh every figure on the day of sending.

## 1. Who the buyer is and what they already use

The buyer is a curriculum, portfolio, planning, institutional-research or careers team. All 11 priority-A rows in the CSV already use posting-based labour-market data, and almost all of them say so through a Lightcast case study or their own page:

- **UK universities and colleges:** Falmouth (portfolio review), Huddersfield (Graduate Career Explorer with a custom dashboard), Nottingham Trent (Market and Insights team since 2021), Winchester (CPD course approval, small institution, likely price sensitive), Bath College (curriculum planning and Gatsby Benchmarks, small FE budgets).
- **US institutions:** University of Minnesota Twin Cities ODL (four Lightcast Analyst seats), Dallas College Labor Market Intelligence Center (a vendor blog source), Eastern Connecticut State (small institution), Austin Peay (Career Coach widgets, funded by a grant that may have ended), Virginia Peninsula Community College (Career Coach, 318 institutions use the product per its page).
- **Canada:** LMIC-CIMT's Job Trends Dashboard, used by colleges and career practitioners, sources its postings from Lightcast; the CSV note says Lightcast reports capturing over 98% of Canadian postings by its own estimate, and that Canada is not our strongest region.

Lightcast is the incumbent in every row. Pitch a daily same-store employer panel with ATS-direct freshness, not breadth of history: ours is 64 days. Gaps to say out loud: we have no CIP-to-SOC or CIP-to-O*NET crosswalks. Many of these buyers are small, so lead with the free report and the Research tier, not an enterprise conversation.

## 2. Hook per sub-type, with proof point and sample call

| Sub-type | One-sentence hook | Proof point | Sample call |
|---|---|---|---|
| Curriculum and portfolio teams | Which skills are emerging and declining in the fields your graduates enter, ranked by share of all mentions so a tagging change cannot fake a trend. | Last 30 days, data-platform postings: Databricks 39.3% of mentions, Snowflake 33.2%, BigQuery 12.4%, ClickHouse 4.2% (up 1.0 point), on 12,598 category mentions. A teaching-priority input, not an adoption census. | `g.intel("skill_trends", days=30, category="data_platform")` |
| Careers and employability services | Entry-level roles and the employers posting them, by city, with stated visa-sponsorship flags. | `role_type=new_grad` and `seniority` filters on `/v1/jobs`; stated visa only, never inferred; 175 location scopes with live postings. | `g.intel("skill_trends", days=30, entity="S:Industrials", limit=30)` |
| Programme approval and accreditation | Posting counts by skill and region as evidence of live employer demand in a proposal or accreditation report. | 676,980 live postings from 13,725 employer boards; `roles` lists the live postings behind any view. | `g.intel("facets", days=30)` `[TO VERIFY: facets call parameters]` |

```python
from guaq_client import Guaq
g = Guaq()
g.intel("skill_trends", days=30, category="data_platform")   # Databricks vs Snowflake vs BigQuery share of mentions
g.intel("skill_trends", days=30, entity="S:Industrials", limit=30)
```

Emerging skills in the same window (largest share gains, small bases): good clinical practice, HVAC design, churn reduction, Solidity, technical recruiting, operating model design, Snowpark, static timing analysis, ClickHouse. Declining: LinkedIn Ads, scriptwriting, Fusion 360, terraform_cdk, sheet metal design, New Relic. Present these as 30-day moves on a panel with weeks of history, never as a trend line.

## 3. Four-touch email sequence

Written for a generic role mailbox, a published procurement or partnership route, or a web form. Greeting is "Hello," because there is no personal contact. Touch 1 is 117 words including the signature. Send on days 1, 5, 12 and 21; stop on any reply.

**Touch 1: First touch (day 1)**

Subject: Which skills are rising in your graduates' fields? A free coverage report

```text
Hello,

Employed by Guaq AI reads live postings (676,980 on 2026-11-15) from employers' own careers boards and ranks skills by share of all skill mentions, so a change in how we read postings cannot fake a trend.

We would like to send your curriculum or careers team a free report for the fields and cities your graduates enter. As an example, in data-platform postings over the last 30 days, Databricks appeared in 39.3% of mentions and Snowflake in 33.2%. That is demand named in postings, not adoption, and our panel is 64 days old.

Who should receive it?

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 99451 17488
```

**Touch 2: Follow-up 1: coverage-report offer (day 5)**

Subject: The free skills and employer report for your programmes

```text
Hello,

A short follow-up. The free report covers any list you give us: programmes, fields, cities or target employers.

For each it shows live postings found, the skills they name with share of mentions and the 30-day change, entry-level (new graduate) roles, and which employers post them. Where our coverage of a field or city is thin we say so.

If a 30-day trial would help your planning or accreditation work (2 seats, 500 calls a day, 30 days of history), we can open one once you have read the report.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 99451 17488
```

**Touch 3: Follow-up 2: method note and caveats (day 12)**

Subject: Method note: what a skills trend can and cannot tell a course team

```text
Hello,

A method note, because skills data is easy to over-read.

1. Postings name tools employers want, not tools they use; treat shares as demand evidence for teaching priorities, not an adoption census.
2. Skills are share of all mentions in the window, so a rise for one skill is a fall for others.
3. A 30-day window is short and small-base skills swing; we label emerging and declining lists as 30-day moves, never trend lines.
4. We have no occupation-code crosswalks (CIP to SOC), so mapping to your programme codes is manual.
5. Sources are public career-site endpoints read within robots.txt; the rights review is in our DDQ answers.

Happy to run a field of your choice live.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 99451 17488
```

**Touch 4: Break-up (day 21)**

Subject: Last note about the skills report

```text
Hello,

We have not heard back, so we will stop writing. If another office owns programme planning, careers or institutional research, a forward would be welcome. The free report and 30-day trial stay available through hello@guaqai.me whenever the timing suits you.

Regards,
[Founder name and title: add at send time]
Employed by Guaq AI | hello@guaqai.me | +91 99451 17488
```

## 4. Thirty-minute discovery call script

Purpose: learn whether there is a real use, a budget route and a way to run a written success test. Do not demo for 30 minutes. Send the call agenda in advance and ask who else should join (procurement, legal or compliance, data engineering).

| Minutes | Step | What to do |
|---|---|---|
| 0 to 3 | Frame | Thank them; state the agenda; say up front that the panel is 64 days old (since 2026-09-06) and that you will cover limits before price. |
| 3 to 12 | Their situation | Ask the qualifying questions below; listen for the incumbent, the owner of the budget and the decision route. |
| 12 to 20 | Show, do not tell | Run one sample call on their own universe, from the coverage report. Show the flags, not just the headline series. |
| 20 to 26 | Rights and compliance | Invite their data-rights and compliance questions; answer from the table below; log anything you cannot answer as an action. |
| 26 to 30 | Next step | Agree the trial start date, the success test they would accept in writing, and who will receive the DDQ answers. |

**Qualifying questions**

1. Who owns programme design and review today (planning, portfolio, institutional research, careers), and how often is it reviewed?
2. Which labour-market tool do you use now, how many seats, what does it cost, and when does it renew?
3. Which fields or programmes and which cities or countries are the first use cases? Which graduate destinations matter?
4. Which output would you actually use: a skills ranking, employer lists, entry-level role counts, evidence for approval or accreditation?
5. Do you need mappings to CIP, SOC, O*NET or a national taxonomy? (We do not have crosswalks; be honest.)
6. How are purchases approved for a data licence of this size, and do you need a vendor questionnaire or security review?
7. Is the budget a grant or central? Does it recur, and does it end?
8. What would a successful 30-day trial look like in one sentence you would write down?

**Data-rights and compliance questions they will ask, and the honest answers**

| Question | Honest answer |
|---|---|
| Do you scrape paths that robots.txt disallows? | No. Paths disallowed by robots.txt are not scraped (company position, 2026-11-16). `[TO VERIFY: be ready to show the per-host check log.]` |
| Can sites identify and contact you? Do you use proxies, CAPTCHA solvers or evasion? | The reader uses an honest browser user agent identifying the company with a way to contact it. No proxies, no CAPTCHA solvers, no bot-detection evasion (company position, 2026-11-16). |
| Is it allowed under each ATS vendor's terms? | We do not claim blanket compliance with every vendor's terms. Sources are public career-site endpoints read within robots.txt, and the source-by-source rights review is documented in the DDQ answers. SmartRecruiters has approved data sharing `[TO VERIFY: written approval]`. Workday customer-hosted sites are subject to a counsel opinion `[TO VERIFY: status]`. |
| Any litigation or cease-and-desist letters? | No litigation to date (company position, 2026-11-16). `[TO VERIFY: confirm no cease-and-desist letters before answering that wider question.]` |
| Is any of it material non-public information? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` |
| Does it contain personal data? | The product is employer-level and role-level counts. Postings can name a recruiter or contact; what is stored and stripped before delivery is `[TO VERIFY]`. The DDQ states the open items. The company is Guaq AI Private Limited, India; the Digital Personal Data Protection Act applies to user accounts, and the position on publicly posted recruiter details is with counsel. |
| Do you use generative AI on the data? | Tagging and classification are deterministic pattern matching, no language model (docs/classification.md). `[TO VERIFY: any model use elsewhere in the pipeline.]` |
| Security and incident response? Uptime? | Inbound security reports go to support@guaqai.me. For Enterprise agreements the company offers a 99.95% availability commitment as a contract target; it is not a measured past figure. Ingestion runs on a single edge host `[FOUNDER: backups and disaster-recovery facts]`. |
| Subprocessors? | Clerk (authentication), Dodo Payments (billing), Resend (email), PostHog (analytics), Sentry (errors), Axiom (logs), Cloudflare (edge). `[TO VERIFY: contracts and DPAs.]` |
| Redistribution and exclusivity? | Standard exclusivity and redistribution terms apply and are stated in the order form `[TO VERIFY: send the current wording]`. |
| How deep is history and is it point-in-time? | The panel starts on 2026-09-06 (64 days as of 2026-11-16). Rows carry `asof_ts` and `knowledge_ts`; backfilled rows are flagged; restatements go in a dated log and `knowledge_ts` is never back-dated. |
| Can we have S3 delivery? | S3-compatible delivery is rolling out and is not serving yet. The API and Parquet download are live today. |
| Can students and staff use it? Can we put it in a student-facing tool? | Seats are named per organisation (5 on the Research tier). Embedding the data in a student-facing tool is a redistribution question and needs a written agreement `[TO VERIFY: wording]`. |
| Do you have occupation or CIP crosswalks? | No. We tag function, seniority and skills deterministically, and do not map to CIP or O*NET. Mapping to your programme codes is manual today. |

## 5. Objection handling

| Objection | Answer |
|---|---|
| Only 64 days of history. | True, and the report says it. Curriculum questions are about what employers name now, which a current stock of postings answers; long history matters for trend claims and we do not make them. The panel grows a day at a time and the 30-day trial is free. |
| We already use Lightcast (Analyst, Career Coach or a custom dashboard). | We do not ask you to drop it. The Lightcast data is the broad advert universe; ours is an employer-board complement, with each posting read from the employer's own careers page, a daily same-store panel and named-employer trends. The report shows where it adds employer detail for your fields. |
| Free or official sources exist (national vacancy data, employer surveys). | Use them. They answer different questions. If a free source settles your approval case, do not buy ours; the free report and trial are how you find out. |
| Procurement and DDQ for a software licence. | Billing is a manual invoice for a Research-tier licence. We can send DDQ answers and complete a vendor questionnaire; the free steps need no purchase order. |
| Is any of this material non-public information? | Inputs are postings that employers themselves published on their own careers pages. Nothing is read from behind a login. We are willing to covenant in the order form that the data contains no material non-public information and nothing obtained in breach of a third party's duty. `[TO VERIFY: counsel to approve the covenant text.]` For a university this is rarely the concern, but the answer is the same. |
| Data rights: is scraping allowed? | Sources are public career-site endpoints, read within robots.txt: paths that robots.txt disallows are not scraped. The reader uses an honest browser user agent that identifies the company and gives a way to contact it. We use no proxies, no CAPTCHA solvers and no bot-detection evasion. SmartRecruiters has approved data sharing. We have had no litigation to date. A source-by-source rights review is documented in our DDQ answers (position stated by the company on 2026-11-16; we have not independently verified it). We do not claim blanket compliance with every vendor's terms of use. `[TO VERIFY: written SmartRecruiters approval on file before attributing it to a buyer; Workday customer-hosted sites: counsel opinion status.]` |
| Price: our budget is small. | The Research tier is US$6,000 to US$12,000 a year (5 seats, 20,000 calls a day, full history, datasets). The first five logos get 40% off for 12 months. We will not quote another vendor's price. If the budget is a grant that may end, say so and we will design the pilot around it. |

## 6. The offer

Billing is a manual invoice. There is no online checkout. Prospects contact hello@guaqai.me or +91 99451 17488, and the page https://jobs.guaqai.me/hiring-intelligence is being built `[TO VERIFY: do not link it in an email until it is live]`. Tiers below were approved by the founder on 2026-11-16 (USD per year).

| Step | What the buyer gets | Cost |
|---|---|---|
| 1. Free coverage report | A report for the buyer's own universe (named employers, sectors, regions or tickers): live postings found, boards read, source mix per name, last read date, coverage flags and thin names listed as thin. Built by the founder from the production panel and checked against the metrics ledger the day it is sent. | Free |
| 2. 30-day trial | An organisation trial on a 30-day clock: 2 seats, 500 calls a day, 30 days of history, no datasets. Enough to run the sample calls in this pack against their universe. | Free |
| 3. Research tier | 5 seats, 20,000 calls a day, full history, datasets. | US$6,000 to US$12,000 a year |

**Design-partner terms (first five logos across all segments, not five per pack):** 40% off list for 12 months, which on this tier works out to US$3,600 to US$7,200 for the first 12 months (arithmetic on the approved range); in return, a named reference, a written success test agreed before the start, and feedback calls. For buyers who want a longer look than 30 days, a 6-month paid pilot at about US$3,000, credited to the annual contract if they convert. `[TO VERIFY: pricing-strategy.md also proposes a second-year price lock; it was not in the 2026-11-16 approval, so do not offer it.]`

- Academic price: the Research tier is the approved academic price. Pricing-strategy.md still lists "academic pricing" as a founder question; treat the Research range as final unless the founder says otherwise.
- A 90-day evaluation was proposed in pricing-strategy.md; the approved trial is a 30-day clock. Use 30 days and extend only with the founder's say-so `[TO VERIFY]`.

Rules for this offer: never quote a competitor's price; quote an enterprise price only after the coverage report; say "S3-compatible delivery, rolling out" and never "live" until a customer read-only token has been tested end to end; GST registration and invoice tax treatment are not settled `[TO VERIFY with the accountant before the first invoice]`.

## 7. Priority-A leads

The opening sentences cite only what the CSV evidence column says. There are 11 priority-A rows. LMIC appears in both this file and the economic research file; approach it once, through one route.

| # | Organisation (segment) | Route to approach (from the CSV) | Tailored opening sentence | Source URL (read 2026-11-15) |
|---|---|---|---|---|
| 1 | Falmouth University (higher-education) | Course portfolio development (the Lightcast case-study programme) | We read the Lightcast case study on your course portfolio review with an impact-effort matrix, and we would like to offer a daily same-store employer panel that shows skills by employer, seniority and city as a second view. | https://lightcast.io/resources/blog/how-falmouth-university-is-shaping-a-future-ready-curriculum |
| 2 | University of Huddersfield (higher-education) | Graduate Career Explorer / university planning and portfolio team | We read that your Graduate Career Explorer and course-planning dashboard embed Lightcast data, and we would like to offer live roles by employer with seniority and visa-sponsorship flags as a complementary feed. | https://lightcast.io/resources/case-studies/university-of-huddersfield |
| 3 | Nottingham Trent University (higher-education) | Market and Insights team (NTU Mansfield portfolio work) | We read that the Market and Insights team has used Lightcast data since 2021 to build the NTU Mansfield course portfolio, and we would like to add named-employer hiring trends to that evidence. | https://lightcast.io/resources/blog/using-lightcast-to-launch-a-new-university-hub |
| 4 | University of Winchester (higher-education) | CPD course approval process and strategy team | We read that course approval for CPD provision cites posting evidence (six relevant postings in two years for one proposal), and we would like to offer posting counts by skill and region to settle proposals quickly. | https://lightcast.io/resources/blog/the-university-of-winchester-using-data-to-redefine-community-impact |
| 5 | Bath College (higher-education) | Curriculum planning and careers strategy (Gatsby Benchmarks work) | We read that your curriculum planning, staff development and careers work uses skills data, and we would like to offer local and national skills demand and employer lists for planning courses. | https://lightcast.io/resources/blog/how-bath-college-took-the-plunge-into-data-to-shape-future-careers |
| 6 | University of Minnesota Twin Cities (Office of Distributed Learning) (higher-education) | Office of Distributed Learning with College of Continuing and Professional Studies | We read that your Office of Distributed Learning administers four Lightcast Analyst seats to forecast demand for online programmes, and we would like to show which tools employers name by share of mentions. | https://odl.umn.edu/using-lightcast-forecast-demand-online-programs |
| 7 | Labour Market Information Council (LMIC-CIMT) (higher-education) | Canadian Job Trends Dashboard team | We read in your FAQ that the Canadian Job Trends Dashboard sources its job-posting data from Lightcast, and once we have checked Canada coverage we would like to offer employer-level data to extend it. | https://lmic-cimt.ca/canadian-job-trends-dashboard/faq/ |
| 8 | Dallas College (Labor Market Intelligence Center) (higher-education) | Labor Market Intelligence Center (LMIC) and Employer Resource Center | We read that your Labor Market Intelligence Center checks proposed programmes against employment, growth and wages, and we would like to offer posting-level skills and employer lists as proof of live demand. | https://lightcast.io/resources/blog/3-ways-postsecondary-institutions-using-lmi |
| 9 | Eastern Connecticut State University (higher-education) | Academic departments (for example biology) using labour market information | We read that the university uses real-time job-opening skills data to show prospective students what majors lead to, and we would like to offer employer-level data to support that message. | https://lightcast.io/resources/blog/3-ways-postsecondary-institutions-using-lmi |
| 10 | Austin Peay State University (higher-education) | Career Coach and Academic Program Finder labour market widgets (Title III funded) | We read that your Career Coach and Academic Program Finder widgets show job openings and top employers for each programme, updated every other day, and we would like to offer ATS-direct postings as a possible feed. | https://www.apsu.edu/news/sept-2023-labor-market-tools-0919.php |
| 11 | Virginia Peninsula Community College (higher-education) | Advising and Career Coach service | We read that your Career Coach service uses a labour-market skills library for students, and we would like to offer a richer employer feed to supplement it. | https://www.vpcc.edu/academics/advising/career-coach/ |

## 8. Compliance and tone checklist

- [ ] Re-verify the row on the day you send: organisation, team name, route and source URL still current (every row was read 2026-11-15). Write the re-verification date in the CRM.
- [ ] Read the ledger the same day (docs/gtm/metrics-ledger-2026-11-15.md or a newer one) and refresh every number you quote; keep 64 days of history in the first message or the second at the latest.
- [ ] Send only to a generic role mailbox or a published vendor-onboarding, procurement or partnership route. No personal names, no personal emails, no LinkedIn messages to individuals. If the only route is a web form, use the form.
- [ ] Do not send without the founder's explicit approval of the batch (leads/README.md rule).
- [ ] Say the limits early: 64 days of history, coverage differs by employer and source, time open is a lower bound, stated visa only, skills are share of mentions not headcount or adoption.
- [ ] Never use the never-say words or claims listed in README.md. No competitor prices. No performance claims.
- [ ] Attribute the company's own statements on rights and compliance as the company's position dated 2026-11-16, and mark unconfirmed items `[TO VERIFY]`.
- [ ] Stop on any reply, any unsubscribe request or any "not us". Log it and do not re-contact.
- [ ] Do not describe skills data as adoption or as headcount. Do not claim the data shows what courses should teach; say it is one input.
- [ ] Small institutions (Winchester, Eastern Connecticut, Bath College) are price sensitive: lead with the free report and the Research range, and do not push seats.
- [ ] Austin Peay's grant may have ended and the Dallas College source is a vendor blog: re-read both before referring to them.
- [ ] Do not name student or staff individuals from case studies. Use team names only.
