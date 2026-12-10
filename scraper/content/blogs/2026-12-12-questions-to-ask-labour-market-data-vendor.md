---
title: "Questions to Ask a Labour Market Data Vendor Before You Buy a Job-Posting Feed"
slug: "questions-to-ask-labour-market-data-vendor"
description: "Eight questions a research desk, investor or public body should put to a vendor of job-posting data before paying for it, with the answer each one should produce."
seo_title: "Questions for a Job-Posting Data Vendor"
seo_description: "Eight questions to put to a labour market data vendor before buying job-posting data: sources, duplicates, first-seen dates, coverage and definitions."
published_at: "2026-12-12T15:00:00Z"
updated_at: "2026-12-12T15:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Market Intelligence"
tags:
  - "global"
  - "labour-market-data"
  - "data-vendors"
  - "research-desks"
  - "procurement"
reading_time_minutes: 5
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "What is the most important question to ask a job-posting data vendor?"
    answer: "Ask how a posting is identified over time, and what happens when the same role appears on two job boards or is reposted. The answer decides whether a vacancy count means open roles or repeated copies of them."
  - question: "Should I ask for the raw data or only the dashboard?"
    answer: "Ask for the raw records or a documented sample of them, with the fields and definitions. A dashboard shows one answer to one question, and you cannot check how it was built without the underlying rows."
  - question: "Can a vendor's coverage be checked before I buy?"
    answer: "Yes. Ask for a list of the employers and boards it reads, and test a few of them yourself against the employer's own career page on the same day. Coverage that cannot be listed cannot be checked."
data_sources:
  - "No external figures are quoted. The questions follow from the method notes in the Employed index's own posts on duplicate postings and point-in-time data, published 11 December 2026."
cross_links:
  - label: "How duplicate postings distort vacancy counts"
    url: "/blogs/job-posting-duplicates-vacancy-counts"
  - label: "Point-in-time data and look-ahead bias in job postings"
    url: "/blogs/job-posting-data-point-in-time-look-ahead-bias"
---

**Before you buy a job-posting feed, ask the vendor how it identifies a posting over time, how it treats duplicates, and which employers it reads.** Those three answers decide whether a vacancy count means open roles, repeated copies, or the vendor's own crawl schedule. The eight questions below each produce an answer you can check, and a vendor who cannot answer one of them in writing has told you something useful.

Checked on 10 December 2026.

## 1. How is a posting identified over time?

Ask what key the vendor uses to recognise the same role on a second visit: the employer's requisition number, the URL, or a text match on the title and location. A URL changes when a job board moves, and a text match merges two different roles with the same title. The answer should name the key and the rule for when two records are merged. Without it, you cannot tell a new vacancy from a repost.

## 2. What happens to reposts and duplicates?

Ask how a role that appears on an employer's site and on three aggregators is counted. Our post on [duplicate postings and vacancy counts](/blogs/job-posting-duplicates-vacancy-counts) lists the kinds of duplicate that inflate a count. Ask the vendor which of them it removes, which it leaves in, and whether it reports both counts. A vendor that reports only one number has chosen for you.

## 3. When was a posting first seen?

Ask for the first-seen date and the last-seen date for each record, and what the vendor does when it cannot see a posting for a week. A first-seen date is the date the vendor's crawler found the role, not the date the employer posted it. Those two dates can differ by weeks, and a feed that gives only one of them hides the gap.

## 4. Which employers and boards are read?

Ask for a list of employers and job boards by name, with the date of the last successful read for each. Coverage you cannot list cannot be checked. Pick five employers from the list and compare the vendor's open roles for each with the employer's own career page on the same day. If the numbers differ, ask why.

## 5. What counts as an entry-level role?

Ask how the vendor sets a seniority or entry-level tag and whether it reads the title, the requirements, or a structured field from the employer. Each choice gives a different count. Ask for a sample of twenty roles tagged entry-level and check the titles yourself. A tag that picks up a clinical trainee or a graduate programme in another field is not wrong, but it is not the same thing as a fresher job, and your report should say which one you measured.

## 6. How is pay recorded?

Ask whether a pay figure is recorded only when the posting states it, and whether the vendor converts currencies or periods. A missing pay field is not the same as a role with no pay, because many employers publish a range in a separate section of the page. Ask how the vendor handles that, and whether the share of postings with pay is reported with its denominator.

## 7. What is excluded, and why?

Ask what the vendor drops: roles from staffing agencies, roles in a country the vendor cannot place, and roles marked as expired. Each exclusion should have a reason and a count. A vendor that excludes a large share of records without saying so is shaping the data before you see it.

## 8. Can I see the history of the method?

Ask for the change log for the last twelve months: when the vendor changed its matching rules, its country assignment or its tag definitions. A series that changes method partway through will show a trend that is partly an artefact. Ask whether the vendor can rerun an old period with the current method, so you can compare like with like.

## Limits

- These questions do not judge any one vendor. Employed's own job feed, at [jobs.guaqai.me/feed](https://jobs.guaqai.me/feed), is one such source, and its method is open to the same questions. They are the questions a buyer should be able to answer before a contract, whichever data is bought.
- A written answer is not proof. Test a sample of records against the source site, as the fourth question suggests.
- The questions cover job postings only. A posting is an employer's advertisement, not a completed hire, so no vendor's count of postings is a count of jobs filled.
