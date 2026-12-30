---
type: note
title: "README"
---

> Part of the GTM pack, issue #227. Index: [../README.md](../README.md). Drafts, lists and schedules only: nothing here is sent without the founder's explicit approval in the session. Role mailboxes only; named personal contacts and Apollo need an explicit yes. Never give prospects e2e test accounts or sign-in links.

# University outreach scale-up (2026-12-06)

**MAHE and Amity: ON HOLD (2026-12-07), in active talks, founder-led. Nothing goes to any of their campuses. Focus: universities abroad first ([abroad.md](abroad.md)), then the Indian lookalike list.**

| File | What |
|---|---|
| [warm-accounts.md](warm-accounts.md) | MAHE and Amity campus maps, decision-maker roles, per-campus sequence |
| [accreditation-angle.md](accreditation-angle.md) | NAAC / NIRF angle, message lines, never-say list, demo gate |
| [abroad.md](abroad.md), [abroad-routes.csv](abroad-routes.csv) | Universities abroad first: hook, sequence, per-country counts (198 listed, 74 verified + 88 unverified mailboxes) |
| [lookalike-routes.csv](lookalike-routes.csv) | 422 private/deemed/other Indian institution domains, 151 with a published route (80 role mailboxes, rest generic), CRM state |
| [lookalike-domains.csv](lookalike-domains.csv) | Candidate domains by region (`_build_domains.py` regenerates; edit the region lists there) |

Routes come from `scraper/scripts/audits/contact_routes.py` (robots.txt obeyed, own-domain role mailboxes, 8 pages a site) plus the official-page mailboxes in the MAHE and Amity research pass. 28 of the 151 were already sent in earlier batches (`../expansion/crm.csv`); 123 are unsent. Domains marked `unreachable` or `none` in the CSV need a browser pass for a contact form or another page; do not guess addresses. Note: a few candidate domains were guessed and are wrong (40+ unreachable), fix in `_build_domains.py`.

## Proposed schedule (needs approval; first touch sizes assume the digest cap of 30 a day, Resend free tier 100 a day, 3,000 a month)
| Dates | Action | Count |
|---|---|---|
| Mon 7 Dec | Touch 2 for 12-03 and 12-04 sends (existing plan), excluding Amity and the bounced address | about 20 |
| Tue 8 to Fri 11 Dec | First touches to unsent lookalikes, role mailboxes first, 25 a day; MAHE units (manipal.edu quality, MUJ, SMU, MIT, MSIS) in the first batch | about 100 |
| Mon 14 Dec | Remaining unsent lookalikes, touch 2 for 12-06 sends | about 23 + 30 |
| After Amity meeting | Amity campus sequence (Ranchi, Kolkata, then others) as ATPC allows | 2 to 10 |
| 15 to 31 Dec | Touches 2, 3, 4 on the schedule (days 5, 12, 21), stop on any reply | about 400 |
Estimated Resend: about 600 sends over the next 3.5 weeks on top of about 170 used, well under 3,000. Daily peak about 25 outreach plus 30 digests, under 100. Pause on 2 bounces or 1 complaint in a batch. Syllabus-upload demo is only offered after the `feat/universities-tab` owner says it is live.

## Gates
1. Founder approval in the session.
2. Warm accounts: Amity waits on the placement meeting; MAHE goes unit by unit.
3. Per-institution PDF: add the new city or university slugs to `institution_report.py` `ORGS`, regenerate in the worker container, check the figures against the dated snapshot.
