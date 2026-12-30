---
type: note
title: "003 scraper dashboard and eligibility"
---

# ADR 003: Scraper Dashboard and Eligibility Checks

## Status
Proposed

## Context
As the scraper tracks job postings across 800+ companies, the volume of raw postings will increase. Many postings are for international offices that do not offer visa sponsorship or require active government security clearances / US citizenship, making them ineligible for the user. We need an automated way to parse job descriptions for these work authorization and citizenship requirements.

Additionally, managing and reviewing new postings via a command-line interface (`review.py`) is cumbersome as the list of companies grows. A premium web-based dashboard is required to search, filter, and track (reviewed/applied) newly scraped internship postings.

## Decision
1. **Work Authorization & Citizenship Filtering**: We will expand the `is_eligible` logic in `scraper.py` to inspect the job description (retrieved in the API payloads of Greenhouse, Lever, and Ashby). We will filter out roles that explicitly state visa sponsorship is not offered or require US citizenship/security clearance, but only if the role is not already located in India or remote-friendly.
2. **Local Web Dashboard**: We will build a lightweight Python web server (`dashboard.py`) using the built-in `http.server` module to avoid third-party dependency friction. It will serve a single-page application (SPA) with a glassmorphic dark-themed UI. The dashboard will allow the user to:
   - Filter jobs by Status (Unreviewed, Reviewed, Applied), Track (AI, Software, Systems, etc.), and search keywords.
   - Click to mark jobs as Reviewed or Applied, which updates the PostgreSQL database in real-time.
   - View visual statistics of job alerts.

## Consequences
- **Improved Signal-to-Noise**: Ineligible international roles will be filtered out before hitting the database, saving review time.
- **Portability and Ease of Use**: The dashboard has no NPM build steps or framework configurations, running instantly with Python's built-in libraries.
- **Premium User Experience**: Translucent panels, glows, and smooth transitions will create a premium web dashboard experience.
