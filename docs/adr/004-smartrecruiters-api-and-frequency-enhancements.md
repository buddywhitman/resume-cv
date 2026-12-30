---
type: note
title: "004 smartrecruiters api and frequency enhancements"
---

# ADR 004: SmartRecruiters API Integration and Scraper Frequency Enhancements

## Status
Accepted

## Context
BrowserStack and Renesas Electronics are key targets hosted on SmartRecruiters. The system currently scrapes them using the generic `playwright_html` method, which is slow (15-30s per page load), susceptible to network timeouts, and only detects page-level changes (e.g. `[PAGE CHANGED] renesas careers page updated`) rather than parsing individual role titles.

In addition, the scraper was previously configured to run once daily via a Windows Task Scheduler task named `JobScraper` at 9:00 AM. In competitive internship hunting, a daily delay is often too slow; checking multiple times a day ensures hot listings are flagged promptly.

## Decision
1. **Implement `SmartRecruitersScraper`**: Add a native JSON API scraper in `scraper.py` that queries `https://api.smartrecruiters.com/v1/companies/{company_id}/postings` directly. This maps to the `smartrecruiters_api` scrape method.
2. **Auto-Expansion Integration**: Update `target_resolver.py` to recognize SmartRecruiters URLs/slugs and automatically resolve them to the `smartrecruiters_api` method during auto-expansion.
3. **Re-register Scraper Schedule**: Delete the old `JobScraper` scheduled task and create a new task configured to run every 8 hours (3x daily) starting at 7:30 AM IST using interactive mode.
4. **Update Documentation**: Update the `README.md` to document the 3x daily run recommendation for both cron and systemd.

## Consequences
- **Role-Level Precision**: We now extract specific titles and direct links for roles on SmartRecruiters instead of generic page-changed notifications.
- **Improved Performance**: API requests take milliseconds and consume negligible memory compared to running a full headless browser instance.
- **Higher Signal Frequency**: The scraper runs every 8 hours, allowing the user to apply to newly posted roles within a day's notice.
