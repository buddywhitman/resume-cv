---
type: note
title: "abroad"
---

> Part of the GTM pack, issue #227. Index: [README](README.md). Drafts, lists and schedules only: nothing here is sent without the founder's explicit approval in the session. Role mailboxes only; no named personal contacts and no Apollo without an explicit yes. Never give prospects e2e test accounts or sign-in links. MAHE and Amity campuses (including overseas) are on hold and are excluded from every list here.

# Universities abroad: lists, hook and sequence (drafted 2026-12-07)

Routes: [abroad-routes.csv](abroad-routes.csv) (built by `contact_routes.py`: robots.txt obeyed, own-domain role mailboxes only). Candidates: [abroad-domains.csv](abroad-domains.csv); regenerate with `_build_abroad.py`. Counts per country are in the README table.

## Why abroad fits
Careers services at UK, Irish, Australian, Canadian, Singaporean, Malaysian, Gulf and US universities serve large international and Indian cohorts whose first question is not "who is hiring" but "who will hire me and sponsor me". Our postings carry employer-stated visa and work-authorisation signals and an entry-level tag, and the view is eligibility-aware.

## The hook (state only what the product measures)
- Live entry-level roles by field and city that state visa sponsorship or are open to international graduates. Visa shown is the stated text only; "likely" sponsorship is a labelled inference, never a fact.
- Roles open to international graduates in the cohort's likely home markets (India-based graduate roles and abroad roles side by side), from employers' own careers boards.
- Skills named in live postings by field and city, for employability teams and curriculum review.
- Free coverage report cut to the university's own cities, programmes or cohorts.
- Not claimed: placement outcomes, graduate salaries, sponsorship success rates, immigration advice. We do not hold, infer or publish any institution's outcomes.

## Country notes (check the local rules before first send)
| Region | Careers route usually called | Fit and caution |
|---|---|---|
| UK, Ireland | careers and employability service | Graduate Route and skilled-worker sponsor lists make visa-stated roles the lead. UK sender needs the postal address in the signature (already there). PECR allows corporate-subscriber B2B email, role mailbox only. |
| Australia, New Zealand | careers and employment, work-integrated learning | Large Indian cohorts; temporary graduate visa. State coverage limits: strongest in US, UK, Europe, India. |
| Canada | career centre, co-op office | CASL: B2B cold email needs an identified sender, address, a working unsubscribe and relevance to the recipient's role. Role mailbox on a published page counts as conspicuous publication only if the page does not say otherwise. Review before first send. |
| Singapore, Malaysia | career centre, industry relations | PDPA: business contact info; include opt-out. Many Singapore institutes are polytechnics: the pitch is entry-level roles, not research. |
| Gulf (UAE, Qatar, Saudi, Oman) | career services, corporate relations | Includes other Indian universities' overseas campuses (BITS Dubai, etc.), not Manipal or Amity. UAE data coverage: use `ae_all` report and check live count before quoting. |
| US | career center, global/international student services | CAN-SPAM: postal address and opt-out already in every touch. The hook is CPT/OPT-era international STEM students; do not give immigration advice. |

## Sequence (same cadence as India: touches on days 0, 5, 12, 21; stop on any reply; "reply no" opt-out)
1. Day 0, careers service: the country-or-city report (attached PDF) plus one line on visa-stated live entry-level roles. Subject example: "Entry-level roles open to international graduates, {city}: free report".
2. Day 5: one number from the report (script-filled from the snapshot, never typed).
3. Day 12: the segment page and the free 30-day trial offer with 2 seats; demo by the founder on a call. The university workspace (programme catalogue, syllabus gap) is offered only after the owner session says the universities tab is live.
4. Day 21: last note; ask for a forward to the owner.

## Before any send
1. Founder approval in this session; send Tuesday to Thursday, local time of the recipient where possible.
2. Re-read each route's source page the day of the send; use only the published role mailbox.
3. Add per-country slugs (`gb_all`, `ie_all`, `au_all`, `ca_all`, `ae_all`, `sg_all`, `us_all` exist in `institution_report.py`; add `qa_all`, `sa_all`, `om_all`, `my_all`, `nz_all` and a visa-stated roles panel to the report before use) and regenerate PDFs in the worker container. The visa-stated roles panel does not exist yet: until it does, offer it as a free cut on request, not as an attachment.
4. Compliance read: CASL (Canada) and PDPA (Singapore) wording to be checked by counsel or the founder before the first send in those countries; the crawl-conduct audit in `docs/compliance/` applies to every claim about scraping.

## Counts by country (2026-12-07)
Routes in [abroad-routes.csv](abroad-routes.csv): research pass over each institution's own pages plus the `contact_routes.py` crawl. "Verified" = mailbox read on the institution's own page; "unverified" = seen only in a search snippet or partial fetch: open the page before any send. "Form" = careers page with a contact form and no published mailbox.

| Country | Institutions listed | Verified mailbox | Unverified mailbox | Form only |
|---|---|---|---|---|
| United Kingdom | 34 | 11 | 21 | 1 |
| Ireland | 10 | 6 | 4 | 0 |
| Australia | 20 | 2 | 12 | 5 |
| New Zealand | 7 | 1 | 5 | 1 |
| Canada | 28 | 25 | 2 | 0 |
| Singapore | 11 | 8 | 1 | 2 |
| Malaysia | 13 | 12 | 0 | 0 |
| United Arab Emirates | 17 | 3 | 7 | 1 |
| Qatar | 6 | 0 | 3 | 0 |
| Saudi Arabia | 5 | 0 | 2 | 0 |
| Oman | 3 | 0 | 1 | 0 |
| United States | 44 | 6 | 30 | 3 |
| Total | 198 | 74 | 88 | 13 |

Gulf, US, UK and Australia are mostly unverified or form-only: a browser verification pass is the next job. Canada and Malaysia are best covered. The crawler alone found only 35 of 341 candidate domains abroad (many sites block bots or use contact forms), so the research pass is the main source.
