---
type: note
title: "020 url is the identity of a posting"
---

# 020 - A Posting's Identity Is Its URL

Date: 2026-08-23

## Context

Adding the 321 verified boards from ADR 019 turned out to be unsafe, and investigating why
exposed a defect that was already costing 13% of the feed.

`compute_fingerprint` was `sha1(target_id:url:title)`. Two consequences:

1. **The same URL re-scraped with a different title became a new row.** Card innerText
   shifts, a page renders a different heading, `clean_job_title` improves - any of those
   produce a second copy of the same job. Measured live: **6,429 duplicate rows across
   5,850 URLs**, including one Toast error-page URL stored **23 times under 23 different
   titles**.
2. **Two targets covering the same employer each kept their own copy of every shared
   role.** Several of ADR 019's discovered boards are second ATSs for companies already
   scraped (`cisco-cisco-careers` alongside the existing Phenom `cisco`), so acquisition
   would have multiplied listings in the feed.

### What is *not* a duplicate

Worth stating, because the obvious dedup key is wrong. Cisco has **31 rows titled
"Software Engineer" in Bangalore** - and **30 distinct URLs**. Those are thirty genuinely
different requisitions that happen to share a generic title and location. Deduping on
`(company, title)` would have deleted 10,077 rows, most of them real jobs; even
`(company, title, location)` would have deleted 6,199.

The only key that means "this is the same posting" is the apply URL.

## Decisions

`fingerprint = sha1(url.strip().rstrip("/"))`.

- Re-scraping upserts onto the same row instead of adding one.
- A job seen from two sources collapses to one, which is what makes ADR 019's acquisition
  safe.
- The trailing slash is normalised; **the query string is deliberately preserved** -
  `?gh_jid=` and equivalents identify the role on several ATSs, so stripping the query
  would merge genuinely different jobs.

`dedupe_by_url.py` collapses the rows that already exist, keeping the most recently seen
row per URL (freshest `last_seen_at`, most current title) and soft-deleting the rest with
an undo file. Applied to production: **49,329 → 42,900 active rows**.

## Consequences

- Rows written before this change keep their old fingerprints, so the first re-scrape of
  each target inserts one URL-keyed row and the stale title-keyed one ages out via
  `purge_stale_target_listings`. `dedupe_by_url.py` handles the backlog immediately.
- The feed shrank by 6,429 rows. None of them were jobs a user could not already see -
  they were the same posting listed more than once.
- `deduplicate_regional_jobs()` is unrelated and still per-target; it collapses
  same-title postings within one scrape based on locality, not identity.
