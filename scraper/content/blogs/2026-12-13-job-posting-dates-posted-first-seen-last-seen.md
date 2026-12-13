---
title: "Posted, First Seen, Last Seen: Which Date to Use in Job Posting Data"
slug: "job-posting-dates-posted-first-seen-last-seen"
description: "Job posting datasets carry three different dates. What each one measures, which question each answers, and how mixing them up produces wrong trends."
seo_title: "Posted vs First-Seen Dates in Job Posting Data"
seo_description: "What the posted, first-seen and last-seen dates in job posting data measure, which to use for flows and stocks, and the errors mixing them causes."
published_at: "2026-12-13T15:00:00Z"
updated_at: "2026-12-13T15:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Market Intelligence"
tags:
  - "global"
  - "labour-market-data"
  - "data-quality"
  - "research-desks"
reading_time_minutes: 5
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "Which date should I use to count new job postings in a month?"
    answer: "The first-seen date, for a source collected on a steady schedule. The employer's posted date can be missing, reset by reposts or set in the past, so counts built on it shift after the fact."
  - question: "Which date tells me whether a posting is still open?"
    answer: "The last-seen date: the most recent time the posting was confirmed on the employer's page. A posting is part of the live stock on a given day if it was first seen on or before that day and last seen on or after it."
  - question: "Is the posted date useless?"
    answer: "No. It is the employer's own statement of when the listing was published, and it is the right field for questions about how long employers keep roles open. It needs checking for missing values and reposts before use."
data_sources:
  - "Google Search Central, job posting structured data documentation (developers.google.com), read 11 December 2026."
  - "Employed posting record for a UK role (posted, collected and last-seen fields), read 11 December 2026."
cross_links:
  - label: "Point-in-time job posting data and look-ahead bias"
    url: "/blogs/job-posting-data-point-in-time-look-ahead-bias"
  - label: "How duplicate postings distort vacancy counts"
    url: "/blogs/job-posting-duplicates-vacancy-counts"
---

**Job posting data usually carries three dates: the date the employer says it posted the role, the date the collector first saw it, and the date the collector last confirmed it live.** Use first-seen dates to count new postings, first-seen and last-seen together to count the live stock on a given day, and the posted date only for questions about the employer's own behaviour. Mixing them is a common source of trends that change after publication.

Checked on 11 December 2026.

## 1. What each date measures

- **Posted date.** The employer's own statement of when it published the listing. [Google's job posting documentation](https://developers.google.com/search/docs/appearance/structured-data/job-posting) defines `datePosted` as the original date the employer posted the job. It is set by the employer and can be missing, wrong or reset.
- **First-seen date.** When the collector first found the posting on the source. It depends on how often the source is read.
- **Last-seen date.** The most recent time the collector confirmed the posting was still on the source. It moves forward while the role stays open.

## 2. A real record, with all three

One UK hospitality posting in the Employed index, a head chef role on a pub group's applicant tracking system, carried a posted date of 9 December 2026, a collection time on 10 December 2026 and a last-seen time on 11 December 2026. Here the gap between posting and collection is about a day. For a newly added employer board, the first-seen date of every existing posting is the day the board was added, so first-seen counts jump that day for reasons that have nothing to do with hiring.

## 3. Flows, stocks and duration need different dates

1. **New postings in a period (a flow).** Count by first-seen date, and exclude boards added during the period, or report them separately.
2. **Live postings on a day (a stock).** Count postings first seen on or before the day and last seen on or after it.
3. **How long roles stay open (a duration).** Use last-seen minus first-seen. Use posted date only if you have checked how often it is reset.

## 4. Three errors to test for

- **Reposts.** An employer closes a role and posts it again with a new date. Posted-date counts then show a fresh opening that is not new.
- **Back-dated or missing posted dates.** Some boards do not publish a date, so a posted-date series silently drops them.
- **Revisions.** A posted-date series for last month keeps changing as late-collected postings with older dates arrive. A first-seen series does not, which is the point of a [point-in-time dataset](/blogs/job-posting-data-point-in-time-look-ahead-bias).

## 5. What to ask any data supplier

Ask which of the three dates each field holds, how often each source is read, and whether boards added during a period are flagged. Employed's records carry a posted date where the employer gives one, a collection time and a last-seen time for postings it reads from employers' own careers pages, available through its [hiring intelligence service](https://jobs.guaqai.me/hiring-intelligence).

## Limits

The record above is one example chosen to show the three fields, not a measurement of typical gaps. First-seen dates are only as fine as the collection schedule, and last-seen dates can lag a closure until the next read of the board. None of these dates shows when, or whether, a hire was made.
