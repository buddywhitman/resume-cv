---
title: "Job Posting Data for Investors: Why a Raw Count Can Mislead"
slug: "job-posting-data-same-store-index"
description: "A rise in a company's job posting count can come from the data collector, not the company. How same-store series, first-seen dates and point-in-time rows guard against it."
seo_title: "Job Posting Data for Investors: Same-Store Basics"
seo_description: "Why a raw job posting count can show hiring growth that never happened, and the checks to run on any hiring dataset before you use it."
published_at: "2026-12-08T15:00:00Z"
updated_at: "2026-12-08T15:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Market Intelligence"
tags:
  - "global"
  - "alternative-data"
  - "investors"
  - "hiring-signals"
  - "job-posting-data"
reading_time_minutes: 5
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "What is a same-store job posting index?"
    answer: "It compares only the careers boards observed in both periods, so adding or repairing a board in the data collection does not show up as hiring growth."
  - question: "Is the posting date the date the job was written?"
    answer: "Not necessarily. In Employed's panel the date is when the posting was first seen on the employer's board, so treat it as an observation date."
  - question: "Can job posting data predict share prices?"
    answer: "Employed makes no such claim. The panel is descriptive, and any signal has to be tested by the person using it."
cross_links:
  - label: "Hiring data for research desks"
    url: "/hiring-intelligence/markets"
  - label: "Hiring intelligence for investors"
    url: "/hiring-intelligence/investors"
data_sources:
  - "Employed hiring intelligence pages describing the panel method (jobs.guaqai.me/hiring-intelligence/markets and /investors), read 7 December 2026."
---

**A raw count of job postings can rise when nothing at the company changed.** If your data provider adds a careers board, fixes a broken one or starts reading a new region, the count jumps. Before you read hiring into a series, ask for a same-store version that compares only the boards observed in both periods, and for the date each value became known.

Checked on 7 December 2026.

## 1. Coverage changes look exactly like hiring

Suppose a company runs separate boards for two regions and a collector reads only one. The week the second is added, the company appears to have opened many roles. Nothing happened except that the collector looked in one more place. The reverse happens when a board breaks: postings vanish and the company seems to freeze hiring.

## 2. Same-store chaining removes that step

A same-store series links period to period using only boards present in both. A board that is new or repaired joins the series later. Raw counts can still be useful for sizing, as long as they are labelled raw.

## 3. First seen is not the same as posted

Careers pages do not always give a reliable posting date. Employed records when it [first saw a posting](https://jobs.guaqai.me/hiring-intelligence/markets) on the employer's board. That is honest about what was observed, and it matters for backtests: a value should be usable only from the moment it was known.

## 4. Questions to ask any hiring data vendor

- Which boards are read for each company, and since when?
- Is there a same-store series, and how are new or repaired boards handled?
- Does each row carry the time it became known, so a test does not look ahead?
- Is the company-to-ticker mapping reviewed, and stored as of each day?
- Which fields are stated in the posting and which are inferred?
- How much history exists, and where are the gaps?

## 5. How Employed handles it, and where it is young

Employed's [hiring intelligence panel](https://jobs.guaqai.me/hiring-intelligence/markets) reads employer boards directly, chains same-store indices and stores an as-of time and a knowledge time on its point-in-time rows. Its history starts on [6 September 2026](https://jobs.guaqai.me/hiring-intelligence/markets), so it suits current demand and recent movement, not multi-year studies. Coverage differs by employer and country, so check the names you care about first. You can [request a coverage report](https://jobs.guaqai.me/hiring-intelligence/investors) for your own list.

## Limits

A posting is a request for applicants, not a hire. Employers repost, leave roles open and hire without posting. Treat posting data as one input alongside filings and your own research. This post is not investment advice.
