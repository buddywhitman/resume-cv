---
title: "Job Board or ATS Reader? How Employed Finds Jobs Differently"
slug: "job-board-vs-ats-reader-how-employed-finds-jobs"
description: "Most job sites copy listings from each other. Employed reads employer hiring portals directly, which changes how fresh, accurate and complete a search can be."
published_at: "2026-10-17T08:00:00Z"
updated_at: "2026-10-17T08:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Market Intelligence Group"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Engineering & ATS"
tags:
  - "ats"
  - "job-search"
  - "data-quality"
  - "how-it-works"
reading_time_minutes: 5
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "What is the difference between a job board and an ATS reader?"
    answer: "A job board collects listings that employers or other sites send it. An ATS reader fetches the open roles straight from the applicant tracking system an employer already uses to hire, so each role is the employer's own live record."
  - question: "Why does reading the employer's system matter?"
    answer: "The role you see is the same record the recruiter sees. When it closes there, it stops showing here, and the apply link goes to the employer's own application page."
  - question: "Does Employed charge candidates?"
    answer: "No. Candidates never pay to view roles or apply. Apply links go directly to the employer's official application page."
cross_links:
  - label: "Browse live roles"
    url: "/feed"
  - label: "See how the data is built"
    url: "/docs"
data_sources:
  - "Employed by Guaq AI Production Index"
---

## Two ways to build a job search

Most job sites work like a noticeboard. Employers, recruiters or other sites post listings, and the site shows what it was given. That model is simple, but a listing can outlive the job it advertised, and the same role can appear several times under different titles.

Employed works the other way round. Almost every company that hires at scale already keeps its open roles in an **applicant tracking system** (ATS) such as Greenhouse, Lever, Workday, Ashby or SmartRecruiters. Employed reads those systems directly.

## What reading the source changes

| Question | Noticeboard model | ATS reader model |
| :--- | :--- | :--- |
| Where does a listing come from? | Whoever posted it | The employer's own hiring system |
| What happens when a role closes? | It lingers until someone removes it | It disappears on the next read |
| Where does Apply go? | Often another site first | The employer's application page |
| Can the same role appear twice? | Yes, often | Roles are fingerprinted to prevent duplicates |

## What the index looks like today

As of 10 October 2026 the index holds **536,687 active roles across 16,874 companies**. The fixed catalogue behind it is made of employer boards that were each checked to be live before they were kept. It is not a crawler wandering the open web.

The catalogue is dominated by a handful of ATS families, plus a long tail of employer-specific careers pages read with a browser. Boards that stop working are tracked and repaired rather than silently dropped.

## Completeness with accuracy

The goal is not the biggest number. A bigger count that includes expired or mislabelled roles is worse than a smaller honest one. That is why Employed tags each role from the text of the posting (seniority, work arrangement, degree level, location scope) and keeps guesses separate from facts. If a posting does not say whether it sponsors visas, the answer is shown as an estimate with its basis, never as a statement.

> [!NOTE]
> Reading the employer's system does not mean every role is perfect. It means each role is the employer's own live record, which is the best available starting point.

## What this means for you

Search the roles that exist now, apply on the employer's own page, and expect a closed role to drop out of the feed instead of lingering for months.
