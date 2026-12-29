---
title: "ESCO, ISCO-08 and O*NET: Comparing Job Data Across Borders"
slug: "esco-isco-onet-occupation-codes-job-data"
description: "How ESCO occupations sit inside ISCO-08, how a published crosswalk links them to O*NET, and what to ask a data supplier."
seo_title: "ESCO, ISCO-08 and O*NET for Job Posting Data"
seo_description: "Using ESCO, ISCO-08 and O*NET to compare job posting data across countries, and the questions to put to a labour data supplier."
published_at: "2027-01-03T15:00:00Z"
updated_at: "2027-01-03T15:00:00Z"
author:
  name: "Guaq AI Research Team"
  role: "Career and Hiring Research"
  url: "https://jobs.guaqai.me"
  avatar_url: "/assets/brand/wordmark-light.png"
category: "Career & Hiring"
tags:
  - "global"
  - "labour-market-data"
  - "occupation-codes"
  - "buyers"
reading_time_minutes: 4
featured: false
og_image: "https://jobs.guaqai.me/assets/hero-product.jpg"
faqs:
  - question: "Is ESCO the same as ISCO-08?"
    answer: "No. ISCO-08 gives the top levels of the hierarchy, and ESCO adds more detailed occupations beneath them."
  - question: "Can ESCO codes be converted to O*NET?"
    answer: "The O*NET Resource Center publishes a crosswalk between ESCO and O*NET-SOC, built with AI techniques and human validation."
  - question: "Will a crosswalk give exact matches?"
    answer: "Do not assume so. Occupations are defined differently, so test a sample before comparing counts."
data_sources:
  - "European Commission, ESCO, What is ESCO and Occupations pillar, read 27 December 2026."
  - "O*NET Resource Center, Crosswalk Files, read 27 December 2026."
cross_links:
  - label: "O*NET and SOC codes for posting data"
    url: "/blogs/onet-soc-codes-for-job-posting-data"
  - label: "Questions to ask a data supplier"
    url: "/blogs/questions-to-ask-labour-market-data-vendor"
---
**To compare job postings between Europe and the United States, code each one to a published classification and keep the version.** ESCO places every occupation in [one ISCO-08 unit group](https://esco.ec.europa.eu/en/about-esco/escopedia/escopedia/occupations-pillar), and the O*NET Resource Center publishes an [ESCO crosswalk](https://www.onetcenter.org/crosswalks.html) to O*NET-SOC. A crosswalk supports comparison; it does not make the definitions identical.

Checked on 27 December 2026.

## 1. What ESCO contains

ESCO is the European Commission's classification of skills, competences and occupations. Its [overview page](https://esco.ec.europa.eu/en/about-esco/what-esco) gives 3,039 occupations and 13,939 linked skills, in 28 languages. Another [ESCO page](https://esco.ec.europa.eu/en/about-esco/escopedia/escopedia/occupations-pillar) gives a lower occupation count of 2,942, so record the version you use and count from that file. The version shown when we read was v1.2.1.

## 2. How ISCO-08 fits

The [occupations pillar page](https://esco.ec.europa.eu/en/about-esco/escopedia/escopedia/occupations-pillar) says ISCO-08 supplies the top four levels of the hierarchy, and each ESCO occupation belongs to exactly one unit group. This lets you roll detailed postings up to a level that other international statistics also use.

## 3. The link to O*NET

The [O*NET crosswalk page](https://www.onetcenter.org/crosswalks.html) says the ESCO to O*NET-SOC mapping combined artificial intelligence techniques with human validation. O*NET also publishes a file mapping its 2019 occupations to 2018 SOC codes.

## 4. Where errors enter

1. A posting is assigned the wrong occupation from a vague title.
2. A detailed occupation is mapped to a broader one, so two roles merge.
3. Versions change between two periods and look like a change in demand.
4. Skills are inferred from the occupation and then counted as if the posting named them.

## 5. Questions for a data supplier

- Which classification and version is each record coded to?
- Is the code assigned from the title, the full text or both?
- What share of records has no code?
- Can we audit a random sample against the original adverts?
- Are skills read from the text or filled from the occupation profile?
- What happens to history when the classification is updated?

[The Employed feed](https://jobs.guaqai.me/feed) shows postings with links to the employer's page, which helps when checking how a title was read. Employed does not claim ESCO coding here.

## Limits

This describes three public classifications, not the quality of any supplier's coding. We have not tested the crosswalk ourselves. Licence terms and attribution rules apply when you reuse the files.
