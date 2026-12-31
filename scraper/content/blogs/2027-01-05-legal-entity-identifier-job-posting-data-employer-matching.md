---
title: "Matching Employers in Job Posting Data: Using the Legal Entity Identifier"
slug: "legal-entity-identifier-job-posting-data-employer-matching"
description: "One employer can appear under several names in job posting data. How the free LEI database helps map names to parents, and where it falls short."
seo_title: "Employer Matching in Job Data With the LEI"
seo_description: "One employer can appear under several names in job data. How the free LEI database helps map names to parents."
published_at: "2027-01-05T15:00:00Z"
updated_at: "2027-01-05T15:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Market Intelligence"
tags:
  - "global"
  - "labor-market-data"
  - "entity-resolution"
  - "lei"
reading_time_minutes: 3
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "What is an LEI?"
    answer: "The Legal Entity Identifier is a 20-character alphanumeric code, based on the ISO 17442 standard, that identifies a legal entity."
  - question: "Is LEI data free?"
    answer: "Yes. GLEIF says anyone can access and search the complete data pool free of charge and without registering."
  - question: "Does every employer have an LEI?"
    answer: "No. The database holds entities that obtained one, so many private employers, schools and small firms will be missing."
data_sources:
  - "GLEIF, Introducing the Legal Entity Identifier, read 31 December 2026."
  - "GLEIF, Level 2 Data: Who Owns Whom, read 31 December 2026."
  - "GLEIF, GLEIF API page, read 31 December 2026."
  - "Employed index, foreign-market ledger, 31 December 2026."
cross_links:
  - label: "Job posting data for investors: same-store counts"
    url: "/blogs/job-posting-data-same-store-index"
  - label: "How duplicate postings distort counts"
    url: "/blogs/job-posting-duplicates-vacancy-counts"
---
**Career sites use brand names, while filings and tickers use legal entities, so a count by employer name can be wrong before any analysis starts.** The Legal Entity Identifier gives you [a free, public reference](https://www.gleif.org/en/lei-data/access-and-use-lei-data/level-2-data-who-owns-whom) for linking a legal entity to its direct and ultimate parents. It will not match names for you, and many employers have no identifier. Use it as one layer in a documented mapping.

Checked on 31 December 2026.

## 1. The problem, with an example from our own data

In the Employed index on 31 December 2026, the largest entry-level employers in Ireland included "Cadence Design Systems India" with 11 roles and "Cadence" with 10. A reader ranking employers would see two mid-sized entries. The names suggest one group, so they need review before anyone ranks them.

The label also shows a second trap. A name containing "India" is attached to roles in Ireland, so the label is not evidence of where a job is.

## 2. What the LEI gives you

GLEIF describes the LEI as a [20-character alphanumeric code](https://www.gleif.org/en/about-lei/introducing-the-legal-entity-identifier-lei) based on the ISO 17442 standard. The data comes in two parts:

- **Level 1, who is who:** the [official name and registered address](https://www.gleif.org/en/lei-data/access-and-use-lei-data/level-2-data-who-owns-whom) of the entity.
- **Level 2, who owns whom:** the [direct and ultimate accounting consolidating parents](https://www.gleif.org/en/lei-data/access-and-use-lei-data/level-2-data-who-owns-whom) that the entity reports.

The API offers full-text search and [fuzzy matching on names and addresses](https://www.gleif.org/en/lei-data/gleif-api), plus parent and child lookups.

## 3. A mapping process you can audit

1. Keep the raw employer name exactly as collected. Never overwrite it.
2. Add the career site domain. It is often a stronger key than the name.
3. Propose an LEI match using legal name, country and address.
4. Have a person approve matches above a size you set, and all uncertain ones.
5. Store the direct and ultimate parent with the date you looked them up.
6. Record a reason for every manual override.

Report the share of postings mapped, not only the share of employers. A few large names can make a weak mapping look complete.

## 4. Where it falls short

| Gap | What to do |
|---|---|
| Employer has no LEI | Use a company register number or an internal ID |
| Staffing firm posts for a client | Keep the agency and client as separate fields |
| Franchise uses the brand name | Do not assign the role to the brand owner's headcount |
| Ownership changed mid-series | Date the link, and avoid rewriting history with today's parent |

The last row matters most for backtests. Applying the current parent to past postings leaks later information into earlier periods.

## 5. Questions for a data supplier

- Which identifiers do you attach, and to which level of the company?
- Is the parent link dated, or only current?
- What share of postings has no mapped parent?
- How do you treat staffing firms and franchises?
- Can you show the approved name variants for ten companies we pick?

You can compare a supplier's names with the ones on employer pages through [the Employed feed](https://jobs.guaqai.me/feed).

## Limits

The Ireland example is a labelling issue in our own index, shown because it is easy to check. We have not confirmed the legal relationship of the entities behind the two names. We read GLEIF's overview pages, not its technical standards, and this is not investment advice.
