---
title: "How the Employed Hiring Index Works: Method, Limits and What It Does Not Say"
slug: "how-the-employed-hiring-index-works"
description: "The Employed Hiring Index is a same-store index of advertised roles on employers' own career boards. How it is built, what it leaves out, and why a fall is not a layoff."
seo_title: "How the Employed Hiring Index Works: Method and Limits"
seo_description: "Method behind the Employed Hiring Index: same-store chaining, new-board and coverage-step exclusions, skill shares, and the limits of advertised-role data."
published_at: "2026-12-13T15:00:00Z"
updated_at: "2026-12-13T15:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Market Intelligence"
tags:
  - "hiring-index"
  - "methodology"
  - "labour-market"
  - "alternative-data"
reading_time_minutes: 5
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "What does the Employed Hiring Index measure?"
    answer: "The number of roles employers advertise on their own applicant-tracking systems, compared with the same employers on an earlier date. It is an index with a base of 100 on the first day of the published series."
  - question: "Does a falling index mean layoffs?"
    answer: "No. It counts advertised roles. Fewer postings can mean fewer openings, filled roles, a paused search or a board that changed. It is not a measure of headcount."
  - question: "Why is the index same-store?"
    answer: "Only employers read on both dates are compared. Adding a new employer board would otherwise look like hiring, so a company's change on the day its board first produced postings is left out."
data_sources:
  - "Employed daily panel of employer career boards, read from each employer's own applicant-tracking system, from 6 September 2026."
cross_links:
  - label: "The Hiring Index"
    url: "/index"
  - label: "Hiring intelligence"
    url: "/intel"
---

**The Employed Hiring Index is a same-store index of advertised roles on employers' own career boards, with a base of 100.** It is refreshed daily and published at [/index](/index), with the data at [/index.json](/index.json). This page explains how it is built and what it cannot tell you.

## 1. What is counted

Each day the panel reads employers' own applicant-tracking systems and records how many roles each employer has open, and what those roles name: the function, the seniority, the country and city, and the skills in the posting. The panel began on 6 September 2026. Reposts on job aggregators are not counted.

## 2. Same-store, not total

A simple total goes up whenever we add an employer. So the index only compares employers we read successfully on both dates. Two further things are left out of the chain, because they are our reading of a board changing rather than an employer hiring:

- an employer's change on the day one of its boards first produced postings;
- an overnight change that doubles or halves an employer's open roles with enough roles moving to matter.

Each day's change is chained onto the previous index value. The method note on every page states the thresholds.

## 3. Skills are shares, not counts

Skill trends use each skill's share of all skill mentions on employers read on both days, not raw counts. When we improve how descriptions are read, mentions rise everywhere and the shares cancel it out. Skills the tagger learned inside the window are left out of both the rows and the total, and no window crosses a known change in tagging.

## 4. What it does not say

- It does not say anything about layoffs. A lower count of advertised roles is not a headcount figure.
- It covers employers with a public applicant-tracking board. Employers that hire without one are not in it.
- Advertised roles are demand for hires, not hires made.
- A few weeks of history is not a cycle. Treat early moves as descriptive.

## 5. Using the data

The index, movers, countries and skills are at [/index](/index) and as JSON and markdown. Research desks and institutions can get the underlying daily panel by API and as Parquet through [hiring intelligence](/intel).
