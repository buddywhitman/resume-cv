---
type: note
title: "002 scraper target auto expansion"
---

# ADR 002: Scraper Target Auto-Expansion

## Status
Proposed

## Context
The repository organizes applications into categorized subfolders (e.g. `ai/`, `software/`, `hardware/`, etc.). Previously, the job alert scraper in `scraper/` was limited to a static list of 109 companies manually defined in `targets.json`. However, there are over 800+ unique company folders across the repository. Maintaining this list manually is unsustainable. We need an automated target discovery and verification system that runs seamlessly prior to the daily scraper execution.

## Decision
We will build a self-expanding scraper system. Before any scraping starts, a preprocessing step will scan the repo categories, identify new subfolders, resolve their Applicant Tracking System (ATS) and career URLs, and update `targets.json` dynamically and idempotently.

To make the resolution fast, robust, and resilient to rate limits, we implement a 4-phase resolution process:
1. **Directory Scanning & Track Merging**: Scan category directories (`ai`, `software`, `hardware`, `embedded`, `research-govt`, `finance`) for new subfolders. Track names are matched to folder locations (e.g., a company in `ai/` gets `ai` track; if in both `ai/` and `software/`, tracks are merged to `["ai", "software"]`).
2. **Fast Concurrent API Probing**: Probes Greenhouse, Lever, and Ashby JSON API endpoints directly using the company name and slugified variations. Because these JSON APIs return 404 for non-existent companies, we can accurately and rapidly check candidates.
3. **Common Careers Domain Probing**: Checks common patterns directly using HTTP HEAD/GET (e.g., `company.com/careers`, `company.ai/careers`, `company.io/careers`).
4. **Search Engine Discovery Fallback**: Scrapes Yahoo Search for `"{company} careers"` with rate-limit delays to extract organic URLs, and parses them for known ATS slugs.
5. **Default Fallback**: If everything else fails, defaults to `https://{company}.com` under `playwright_html`.

## Consequences
- **Dynamic Updates**: Creating a folder in any of the categories automatically configures the scraper to track it on the next run.
- **Efficiency**: Direct API probing resolves ~20%+ of new companies in seconds without hitting search engines.
- **Stealth / Resiliency**: Probing domains and Yahoo Search ensures fallback detection for custom sites.
- **Preservation of Manual Tweak**: Existing manual configurations in `targets.json` are fully preserved and untouched.
