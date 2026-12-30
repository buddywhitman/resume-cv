---
type: note
title: "005 jibe ats scraper and target updates"
---

# ADR 005: Jibe ATS Scraper Integration and Target Updates

## Status
Accepted

## Context
Multiple key targets were previously configured to use the `workday_api` scraper. However, several of these companies have deactivated or migrated their Workday talent portals:

1. **Atlassian**: Workday deactivated. Migrated to a Jibe-powered site at `join.atlassian.com`. Headless browsers get blocked by reCAPTCHA, but the underlying public API `/api/jobs` is accessible via simple HTTP.
2. **Qualcomm**: Workday deactivated. Migrated to an Eightfold-powered site at `qualcomm.eightfold.ai`.
3. **Databricks**: Workday deactivated. Migrated to a Greenhouse-powered site at `boards.greenhouse.io/databricks`.
4. **Cohesity**: Workday deactivated. Migrated to a custom portal using a client-side JSON endpoint at `https://www.cohesity.com/bin/cohesity/open-positions/`.
5. **Robert Bosch India**: Workday deactivated. Migrated to a SmartRecruiters-powered page under the company ID `BoschGroup`.
6. **Cisco & Cisco Silicon One**: Workday deactivated. Migrated to a Phenom People-powered site at `careers.cisco.com` using the `refNum = CISCISGLOBAL` widget API.

## Decision
1. **Implement `JibeScraper`**: Add a public API scraper in `scraper.py` that queries `https://join.atlassian.com/api/jobs` directly. Maps to `jibe_api`.
2. **Implement `CohesityScraper`**: Add a custom JSON scraper for Cohesity's `/bin/cohesity/open-positions/` API. Maps to `cohesity_api`.
3. **Implement `PhenomPeopleScraper`**: Add a general POST-based widget scraper for Phenom People portals. Maps to `phenom_api`.
4. **Update target configurations in `scraper/targets.json`**:
   - **Atlassian**: Change `scrape_method` to `jibe_api` and `scrape_url` to `https://join.atlassian.com/api/jobs`.
   - **Qualcomm & Qualcomm India**: Change `scrape_method` to `eightfold_api` and `scrape_url` to `https://qualcomm.eightfold.ai/api/pcsx/search`.
   - **Databricks**: Change `scrape_method` to `greenhouse_api` and `scrape_url` to `https://boards-api.greenhouse.io/v1/boards/databricks/jobs`.
   - **Cohesity**: Change `scrape_method` to `cohesity_api` and `scrape_url` to `https://www.cohesity.com/bin/cohesity/open-positions/`.
   - **Robert Bosch India**: Change `scrape_method` to `smartrecruiters_api` and `scrape_url` to `https://api.smartrecruiters.com/v1/companies/BoschGroup/postings`.
   - **Cisco & Cisco Silicon One**: Change `scrape_method` to `phenom_api` and `scrape_url` to `https://careers.cisco.com/widgets`, configuring `ref_num` to `"CISCISGLOBAL"`.

## Consequences
- **Target Recovery**: Qualcomm, Atlassian, Databricks, Cohesity, Bosch, and Cisco targets are fully recovered.
- **Improved Performance**: API-driven requests consume minimal network/memory resources compared to Playwright rendering.
- **Increased Job Yield**: Correctly fetches active, entry-level, and internship roles directly from company talent platforms.
