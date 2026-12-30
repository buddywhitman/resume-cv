---
type: note
title: "02 market sizing"
---

> Part of the accelerator-application pack (issue #228). Index: [README](README.md). Numbers come from `model/model.py` (`python model.py`); do not edit tables by hand.

# Addressable market: TAM, SAM, SOM with the method behind each number

## How to read this
Two products, two markets, sized separately and never added together without saying so:

1. **B2C**: Indian students and early-career job seekers paying for a head start (Pro INR 199, Ultimate INR 799 a month).
2. **B2B**: institutions that buy posting-level hiring data (funds, portfolio managers, research desks).

Each is sized **top-down** (a public aggregate times a share) and **bottom-up** (people or buyers times what they actually pay), and the two are compared. A layer is only called a TAM, SAM or SOM if the filter that defines it is written next to it. Every input carries a grade:
**A** = primary or official, **B** = secondary summary of an official source (verify before quoting), **C** = our assumption (stated so it can be challenged).

## Inputs and sources (searched 2026-11-13)

| Input | Value | Grade | Source |
|---|---|---|---|
| Higher-education enrolment, 2023-24 | 4.50 crore (UG 3.46 crore, PG 57.9 lakh) | A | AISHE 2023-24, released 8 Jul 2026; [Careers360](https://news.careers360.com/aishe-2023-24-higher-education-enrolment-reaches-4-50-crore-female-enrolment-rises-42-percentage-since-2014-15), [Times Higher Education](https://www.timeshighereducation.com/news/indian-higher-education-enrolment-reaches-new-record) |
| UG pass-outs: B.E./B.Tech 8.2 lakh, B.Sc 11.51 lakh, B.Com 9.6 lakh | 29.3 lakh | B | AISHE out-turn table as summarised in a web search; [TO VERIFY] against the report PDF on dohe-education.gov.in |
| All pass-outs, any programme | about 1.1 crore | B | seed deck slide 14 (AISHE-derived); [TO VERIFY] |
| Engineering students with no job in hand | 85% | B | Unstop Talent Report 2026 (37,000+ students), quoted in the seed deck |
| Share online, English-listing ready, off-campus intent | 60% | C | assumption; test with the profile table (80% of accounts completed a profile) |
| Realised spend per student hunt | INR 466 (INR 212 a month x 2.2 paid months) | A | Dodo charges and `users`, see [03](03-business-model-and-unit-economics.md) |
| Info Edge recruitment billings FY26 | INR 2,374 crore, up about 10% | B | Info Edge Q4 FY26 results, [Whalesbook](https://www.whalesbook.com/corporate-news/English/tech/Info-Edge-FY26-Billings-Climb-103percent-to-indian-rupee3177-Cr-on-Recruitment-Matrimony-Strength/69d6690631d4f2ab4816ef4c), [Indian Startup News](https://indianstartupnews.com/news/from-hiring-to-matchmaking-what-drove-info-edges-fy26-growth-11708048). Mostly employer-paid |
| Internshala FY25 revenue | INR 44.1 crore (FY24 INR 36.9 crore) with about 34 million registered users | B | [Inc42 company profile](https://inc42.com/company/internshala/); [StartupTalky](https://startuptalky.com/news/upgrads-strategic-acquisition-of-internshala-a-deep-dive-into-indias-evolving-edtech-landscape/) |
| Free-to-paid conversion, self-serve freemium | 3% to 5% good, 8% to 12% great (6-month window) | B | [ChartMogul conversion report](https://chartmogul.com/reports/saas-conversion-report/) |
| Monthly churn, consumer subscriptions | about 5% to 12% | B | [PM Toolkit benchmarks](https://pmtoolkit.ai/benchmarks/churn-rate-benchmarks) (mostly non-India) |
| Investment-manager spend on alternative data, 2025 | US$2.8 billion, up about 17% | B | [Neudata state of the market 2026](https://www.neudata.co/blog/state-of-the-alternative-data-market-2026) |
| Analyst totals for the whole alt-data market, 2025 | US$2.2bn to US$18.8bn (definitions differ) | B | Emergen, Credence, Mordor, IMARC, Grand View; see [Credence](https://www.prnewswire.com/news-releases/alternative-data-market-to-reach-usd-40-35-billion-by-2035-as-ai-developers-and-corporations-expand-data-buying-credence-research-finds-302915879.html) |
| Share of buy-side spend going to jobs / workforce data | 2% / 3% / 5% | C | assumption; no primary figure exists |
| Job-posting data price per year | US$30,000 to US$250,000; Revelio US$85,000 to US$120,000 | B | vendor price estimates, none published by the vendors: [Integrity Research](https://www.integrity-research.com/revelio-labs-launches-screener-to-analyze-workforce-data-2/), [Bloomberry](https://bloomberry.com/blog/the-best-job-posting-data-providers/), [Apify listing](https://apify.com/wiry_kingdom/hiring-signal-tracker) |
| SEBI-registered portfolio managers | 515 at 31 May 2026 | B | SEBI consultation paper as reported by [Whalesbook](https://www.whalesbook.com/news/English/bankingfinance/Indias-PMS-Sector-Faces-SEBI-Overhaul-Amid-AIF-Competition/69de80e3b842ce1386bd5c74) |
| Mutual-fund AMCs | 47 | C | [TO VERIFY] on amfiindia.com |
| Category III AIFs | not found | n/a | not used; add from the SEBI AIF list |

## B2C: students

The deck's slide 15 multiplies **45 million enrolled students** by INR 710. That is not a market:
a first-year student is not hunting, and nobody pays for a hunt every year of a degree. The honest
frame is one hunt per person at the end of a programme.

| Layer | Definition | What it is |
|---|---|---|
| TAM | every pass-out in a year buys one hunt | 11,000,000 x INR 466 = **INR 513 crore a year** |
| SAM | B.E./B.Tech, B.Sc and B.Com pass-outs only, still seeking (85%), reachable online in English (60%) | 1,494,810 people = **INR 70 crore a year** |
| SOM | what the base case reaches in year 3 | **INR 0.01 crore** (25 payers) |

(Tables for these rows are generated below.) Four checks on the TAM and SAM:

1. **Internshala cross-check.** The largest student-facing job and internship platform in India
   (about 34 million registered users) earned INR 44.1 crore in FY25, mostly from paid
   courses and employer plans. Any B2C plan that books more than that in year 3 would make
   Employed bigger than the incumbent. The fast case stays below it, and `model.py --check` fails if it does not.
2. **Price discipline.** At INR 199 a month and a hunt of about two months, a payer is worth
   INR 466. Naukri's paid candidate services are quoted anywhere from INR 740 to INR 7,200
   depending on the plan and the source (coupon sites and reviews, so low confidence), so
   our price is at the low end of what students already tolerate.
3. **SAM is narrower than the deck's SAM** (INR 70 crore against INR 780 crore) because it keeps
   only the three programmes with a sourced pass-out figure and applies the two filters. If PG,
   BBA/BCA/MBA/MCA and diploma pass-outs are added with sources, the SAM roughly doubles; that is
   upside to document, not to assume.
4. **What it takes to matter.** B2C ARR of INR 1 crore needs about 88,600 sign-ups a month at the
   base conversion, retention and price; INR 10 crore needs about 886,000. Organic channels give
   about 250 a month today. Therefore B2C is not where the revenue comes from in this plan; it
   is the distribution channel and the proof of the eligibility engine (see [03](03-business-model-and-unit-economics.md)
   for the levers that change this: annual and 5-year plans, college licences, creator campaigns).

## B2B: hiring-intelligence data

| Lens | Method | Result |
|---|---|---|
| Top-down | US$2.8bn buy-side alt-data spend x 2% / 3% / 5% to jobs and workforce data | US$56m / **US$84m** / US$140m global |
| Bottom-up | 300 / 500 / 800 buyers x US$30k / US$100k / US$250k | US$9m / **US$50m** / US$200m global |
| Triangulation | the mid cases agree within a factor of 1.7 | plan on **US$50m to US$85m globally**, treat both ends as unproven |
| India serviceable pool | 515 portfolio managers x 10% + 47 AMCs x 50% = 75 buyers x INR 18 lakh | **INR 13.5 crore (US$1.5m) a year** |
| Year-3 base-case SOM | 6.5 logos | INR 1.26 crore = **9% of the India pool** |

Why start in India when the global pool is larger: the index already covers Indian employers and
global-capability-centre hiring that Western vendors under-cover; Indian funds are reachable by
the founders directly; and an INR 18 lakh (about US$20,000) price is a fifth of Revelio's list, which
makes the first sale a low-risk purchase for a buyer who has no budget line yet. The global pool
is the year-3-to-5 expansion, not a year-1 claim. It also requires resolving the ATS terms-of-use
items in [ats-terms-review.md](../ats-terms-review.md) first.

The seed deck's vision slide (100 fund clients at US$324,000 a year) is above every published
comparable. Use US$20,000 to US$40,000 a logo in year 3 and show the US$85,000 to US$120,000 Revelio
range only as the ceiling the product can grow towards as coverage and history deepen.

## Generated tables (from `model/model.py`)

<!-- generated: python model.py | sed -n '/B2C funnel/,$p' -->

#### B2C funnel (India students, one job hunt per person)

| Layer | People | x Spend per hunt | = Annual pool (INR cr) |
|---|---|---|---|
| TAM: every pass-out, any programme | 11,000,000 | 466 | 513 |
| SAM: B.E./B.Tech, B.Sc, B.Com pass-outs, seeking, reachable | 1,494,810 | 466 | 70 |
| SOM: year-3 base case (25 payers) | 25 | ARPPU x 12 | 0.01 |
| For reference: the seed deck's own slide-15 SAM at INR 710 | 11,000,000 | 710 | 781 |

Year-3 base SOM is 0.01% of this SAM. The deck's year-3 revenue of INR 10.2 cr would be 14.6% of it and needs about 88,889 sign-ups a month; observed is about 250.

Steady-state sign-ups a month needed for INR 1 cr of B2C ARR at the base conversion (2.0%), retention (55%) and ARPPU (INR 212): 88,590.

Steady-state sign-ups a month needed for INR 10 cr of B2C ARR at the base conversion (2.0%), retention (55%) and ARPPU (INR 212): 885,897.

#### B2B funnel (job-posting and workforce datasets)

| Lens | Low | Mid | High |
|---|---|---|---|
| Top-down: US$2.8bn buy-side spend x labour share (2%, 3%, 5%) , US$ m | 56 | 84 | 140 |
| Bottom-up: buyers (300, 500, 800) x price (US$30k / 100k / 250k), US$ m | 9 | 50 | 200 |

India serviceable pool (first market): 515 portfolio managers x 10% + 47 AMCs x 50% = 75 buyers x INR 18 lakh = INR 13.5 cr a year (US$ 1.5 m). Base year-3 B2B ARR is INR 1.26 cr = 9% of it with 6.5 logos.

## Weak points an evaluator will find, and the answer

| Challenge | Answer |
|---|---|
| "India SAM of INR 13.5 crore is tiny" | It is the first-market pool, deliberately conservative. The same index serves global buyers; the global pool is US$50m to US$85m on two independent lenses. Expansion needs the ATS rights work. |
| "Buyers and share assumptions are yours" | Yes: grade C rows are labelled and each changes the result linearly. The India pool is 75 buyers; reaching 7 of them is the year-3 plan. The first signed pilot replaces the assumption with a price. |
| "Alt-data market totals range 8x" | We anchor on the narrowest, Neudata's buy-side spend of US$2.8bn, not the US$18.8bn headline. |
| "Students will not pay" | 12 organic students paid in the first five weeks with no spend; the fair claim is that willingness to pay exists at INR 199, and that 40% to 60% renew once. It is not yet a scalable channel; the plan does not depend on it. |
| "Your TAM changed from the deck" | Yes. The deck's INR 3,200 crore multiplied enrolment, not hunts. Showing the correction ourselves is the point of this document. |

## To tighten before submission
1. Replace grade-B pass-out counts with the AISHE 2023-24 out-turn table (one afternoon).
2. Add Category III AIF and research-desk counts from SEBI and AMFI lists.
3. Replace the 3% labour share with a buyer survey of 10 funds (the founders' B2B conversations are the source).
4. After the first B2B quote, replace INR 18 lakh with the quoted price.
