---
title: "How to Check a Job Posting Is Still Open Before You Apply"
slug: "how-to-check-job-posting-still-open"
description: "Five checks that take two minutes and tell you whether a job posting is still taking applications, using the employer's own careers page and the posting's own data."
seo_title: "How to Check a Job Posting Is Still Open"
seo_description: "Five quick checks to see whether a job posting is still taking applications: the employer's own page, closed wording, the expiry date and reposts."
published_at: "2026-12-13T12:00:00Z"
updated_at: "2026-12-13T12:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Career & Hiring"
tags:
  - "global"
  - "job-seekers"
  - "job-search"
  - "applications"
reading_time_minutes: 4
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "Does an old posting date mean the job is closed?"
    answer: "No. Some employers keep a posting open for months because they hire for the same role all year. Check whether the employer's own page still accepts applications rather than judging by the date alone."
  - question: "Where can I see a job posting's expiry date?"
    answer: "Many careers pages include structured data for search engines, and some fill in a validThrough date, which Google's documentation describes as the date the posting will expire. If the date has passed, the posting should be treated as closed."
  - question: "Is a job on a job board still open if it is gone from the employer's site?"
    answer: "Usually not. The employer's own careers page or applicant tracking system is where the role is managed, so if the posting is gone there, a copy elsewhere is most likely out of date."
data_sources:
  - "Google Search Central, job posting structured data documentation (developers.google.com), read 11 December 2026."
  - "Schema.org JobPosting type definition (schema.org/JobPosting), read 11 December 2026."
cross_links:
  - label: "How duplicate postings distort vacancy counts"
    url: "/blogs/job-posting-duplicates-vacancy-counts"
---

**To check that a job is still open, find the posting on the employer's own careers page, not a copy on a job board, and confirm it still shows an apply button.** If the page is gone, shows closed wording, or carries an expiry date in the past, move on. These checks take about two minutes and save the hour a full application costs.

Checked on 11 December 2026.

## 1. Go to the employer's own page

Job boards copy postings and do not always remove them when the employer does. Search the employer's careers site for the job title or the requisition number. Many large employers run their careers pages on an applicant tracking system, so the link may end in a vendor's domain such as myworkdayjobs.com or smartrecruiters.com. That is still the employer's own system. If the role is not on the employer's site, treat the copy you found as out of date.

## 2. Look for an apply button, not just the description

A posting page can stay online after the role closes. Read the top and bottom of the page for wording such as "no longer accepting applications" or "this position has been filled". A page that has the description but no working apply button is usually closed.

## 3. Check the expiry date in the page data

Careers pages often include structured data so search engines can show the job. [Google's job posting documentation](https://developers.google.com/search/docs/appearance/structured-data/job-posting) describes `validThrough` as the date the posting will expire, and tells sites to set it to a past date, return a 404 or 410 error, or remove the data once a job is no longer open. To see it, open the page source in your browser and search for "validThrough". The [schema.org definition](https://schema.org/JobPosting) treats `datePosted` as the publication date of the listing.

## 4. Read the posted date with care

A recent date can be a repost of an older role, and an old date can belong to a role an employer hires for all year. The date tells you when the listing was published, not whether anyone is still reading applications. Use it together with the first two checks, not on its own.

## 5. Compare the requisition number

If you see the same title twice on the employer's site, compare the requisition or job ID. Two IDs can mean two openings, or one role posted in two locations. If the one you saved has disappeared and a new ID has appeared, apply to the live one.

## How Employed handles this

Employed reads postings from employers' own careers pages and applicant tracking systems, and when you click Apply on a role it has not re-confirmed recently, it checks the employer's page first and hides the role if it has been taken down. You can browse roles this way on the [Employed job feed](https://jobs.guaqai.me/feed).

## Limits

These checks tell you whether a posting is open, not whether the employer is actively hiring for it or how many people have applied. Some careers pages do not include structured data at all, and a missing `validThrough` date tells you nothing on its own. An employer can also close a role without updating its page.
