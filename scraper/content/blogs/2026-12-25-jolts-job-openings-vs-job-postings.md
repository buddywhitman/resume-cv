---
title: "JOLTS Job Openings vs Job Postings: Why the Two Counts Differ"
slug: "jolts-job-openings-vs-job-postings"
description: "JOLTS estimates US job openings from a survey with a 30-day start rule. Posting data counts adverts. What each can answer and how to use them together."
seo_title: "JOLTS vs Job Postings Data: What Each One Measures"
seo_description: "How the BLS defines a job opening, what posting data counts instead, and five checks before you put both on one chart."
published_at: "2026-12-25T15:00:00Z"
updated_at: "2026-12-25T15:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Market Intelligence"
tags:
  - "global"
  - "united-states"
  - "labour-market-data"
  - "research"
reading_time_minutes: 4
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "What does JOLTS count as a job opening?"
    answer: "A specific position with work available, that could start within 30 days, and for which the employer is actively recruiting from outside the establishment."
  - question: "Does an opening need an online advert to count in JOLTS?"
    answer: "No. The BLS list of active recruiting includes networking, word of mouth, help wanted signs and interviewing."
  - question: "Can posting data replace JOLTS?"
    answer: "No. Posting data shows employer, title and place in detail, but it is not a sample designed to estimate the whole economy."
data_sources:
  - "US Bureau of Labor Statistics, Handbook of Methods, JOLTS concepts, last modified 21 July 2026."
  - "US Bureau of Labor Statistics, JOLTS summary for October 2026, released 1 December 2026."
  - "Employed index: foreign-market ledger, snapshot of 24 December 2026."
cross_links:
  - label: "Questions to ask a labour market data vendor"
    url: "/blogs/questions-to-ask-labour-market-data-vendor"
  - label: "How duplicate postings distort vacancy counts"
    url: "/blogs/job-posting-duplicates-vacancy-counts"
---

**JOLTS estimates how many jobs were open in the US economy on one day of the month. Job posting data counts adverts that a provider could read.** The first is the better measure of level and trend. The second is the better source for employer, title, location and wording. Neither converts into the other with a fixed ratio.

Checked on 24 December 2026.

## 1. JOLTS applies three tests to an opening

The [Bureau of Labor Statistics](https://www.bls.gov/opub/hom/jlt/concepts.htm) counts a job as open on the last business day of the month only if all of these hold:

- A specific position exists and there is work available for it.
- The job [could start within 30 days](https://www.bls.gov/opub/hom/jlt/concepts.htm).
- The employer is actively recruiting from outside the establishment.

Active recruiting can be an internet notice, but it can also be a sign in a window, networking or interviewing. So an opening can exist with no online advert.

## 2. Some adverts are not JOLTS openings

The [BLS definition](https://www.bls.gov/opub/hom/jlt/concepts.htm) excludes positions with start dates more than 30 days ahead, positions open only to internal candidates, and positions to be filled by temporary help agency staff.

Our inference: a graduate programme or summer internship advertised months ahead would usually sit outside the JOLTS count until its start date is near, while a posting dataset shows it at once. Seasonal patterns for early-career roles can therefore differ between the two for a sound reason.

## 3. The latest official figures

For October 2026 the [BLS release](https://www.bls.gov/news.release/jolts.nr0.htm) reported 7.7 million job openings, a rate of 4.6 percent, and 5.4 million hires. It called openings little changed over the month. The release for November is scheduled for January 5, 2027.

## 4. What a posting index shows on one day

The [Employed index](https://jobs.guaqai.me/jobs/united-states) held 366,420 live US roles from 12,530 employers on 24 December 2026. That is a count of roles on the career sites Employed reads. It is not an estimate of national openings, and dividing one number by the other says more about coverage than about the economy.

Concentration matters too. In the Employed index on the same day, CVS Health alone had 23,296 US roles and Jacobs had 10,146, so one employer's posting habits can move a national total.

## 5. Five checks before you chart them together

1. **Compare changes, not levels.** Index both series to a common month.
2. **Hold employers constant.** Use the same set of employers across the period in the posting series.
3. **Match the timing.** JOLTS is a single day at month end, so use the posting stock on that day, not a monthly flow.
4. **Remove duplicates.** One job advertised in several cities can appear several times.
5. **Keep revisions.** The [BLS](https://www.bls.gov/news.release/jolts.nr0.htm) revised September when it published October, so store the vintage you used.

## 6. Which one to use

| Question | Better source |
|---|---|
| Is national demand for workers rising or falling? | JOLTS |
| Which employers are advertising a given role this week? | Posting data |
| What skills or pay do adverts state? | Posting data |
| How do openings compare with hires and quits? | JOLTS |

You can inspect the underlying postings on [the Employed feed](https://jobs.guaqai.me/feed).

## Limits

Employed covers employers whose sites it reads, not a statistical sample. We have not tested how closely its series tracks JOLTS over time.
