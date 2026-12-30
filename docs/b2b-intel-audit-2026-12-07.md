---
type: note
title: "b2b intel audit 2026 12 07"
---

# B2B workspace audit (`/?view=intel`), 2026-12-07

Scope: every tab of the organisation workspace (4 personas, 28 tabs), at desktop (1440x900)
and phone (iPhone 13). Method: Playwright drives `iaShow(tab)` for each tab against a local
dashboard on a 40,826-row copy of the index, then records a screenshot, axe-core violations,
every `/api/` call (status, latency), console errors, horizontal overflow and the visible text.
Harness: `intel_audit.js` (session scratchpad; same approach as the B2C design brief).
Production data was not used: the local copy has no `company_daily` panel, so time-series
panels show "no data in this window" here and are **not** a finding.

## Mechanical results

| Check | Before | After #386 |
|---|---|---|
| Console errors / page errors | 0 | 0 |
| Failed or >2.5 s API calls | 0 of ~50 | 0 |
| Horizontal overflow on phone | 0 tabs | 0 |
| axe-core violations | 7 tab-views: label contrast 4.2:1 (`.kvk` opacity over `--muted`), unnamed action-column headers, keyboard-unreachable scroll regions | **0** across 56 tab-views |

The workspace is technically sound. The problems are first-run and go-to-market ones.

## Findings, most important first

1. **A new organisation lands on empty screens.** 10 of 28 tabs open to an input with nothing
   under it: Watchlist, Compare, News, Compare regions, and **all five Investor tabs**
   (Portfolio board, Peer benchmark, Thesis map, Threat radar need a portfolio or thesis
   keywords first; the screener is the only one with data on open). A trial buyer who signs in
   as an investor sees five blank forms before one chart. Fix: one-click examples on every
   empty state ("Try: a Series B fintech portfolio", "Bengaluru vs Hyderabad", "LLM serving vs
   distributed training") that fill the inputs and run, plus the intel wizard asking for the
   one thing each persona needs (portfolio names, home region, a programme) at org creation.
2. **Org sign-in did not route by audience** — fixed in #380: an organisation now carries an
   `audience` tag (edu/gov/vc/quant) set in the admin console, and every member (org_admin,
   analyst, viewer, matched by Clerk id or verified email) lands on `/?view=intel` in that
   persona.
3. **No email-domain auto-join.** Members are added one by one (`organizations.py` has no
   domain field). A university placement office or a fund has 5-20 people; asking an operator
   to add each one is friction in exactly the trial window. Add `organizations.email_domains`
   (verified by the org admin) so anyone signing in with a verified `@iitb.ac.in` email joins as
   `viewer` until the seat cap.
4. **The trial has no "aha" artefact to forward.** Buyers in every segment forward a PDF/slide
   to a committee (deans, IPA boards, ICs). Each persona home should export a one-page brief
   (region scorecard, entry-level snapshot, portfolio board) with the method notes attached.
5. **Coverage is invisible at the point of decision.** The "How this is measured" disclosure is
   collapsed and generic. Each table should state its own denominator ("2,598 employers we read
   daily; N% of rows in this region are aggregator copies, excluded") because coverage is the
   first DDQ question every buyer asks (docs/gtm/ddq-answer-bank.md).

## Better use of the data we already have

- **Freshness as a product feature.** The staleness audit (PRs #382, #383, #385) gives each row a
  `last_seen_at` and a liveness state. Investors and governments pay for "who stopped hiring";
  a *closed-role* series (roles taken down per employer per week) is a stronger distress /
  slowdown signal than open-role counts and nobody sells it from first-party ATS reads.
- **Time-to-fill proxy.** `last_seen_at - scraped_at` per closed role, by function and level, is a
  hiring-difficulty index (universities: which skills employers cannot fill; governments: where
  the talent shortage is). Label it a proxy; the board taking a role down is not a hire.
- **Cross-board duplicates as a signal.** An employer posting the same role on its own board,
  LinkedIn and Naukri is spending to fill it; repost counts per role are an urgency measure.
- **Entry-level share by employer** (already derived for B2C eligibility) is exactly the
  placement office's call list ranking: "employers whose entry-level share rose this month".
- **Visa sponsorship stated vs inferred** by employer and region is a gov/FDI attraction lever
  and a university international-students metric; keep the stated/inferred split visible.

## New features, by segment (smallest first)

| Segment | Feature | Data | Effort |
|---|---|---|---|
| All | Example-filled empty states; per-persona wizard step | none new | S |
| All | Email-domain auto-join, seat cap | `organizations` column | S |
| All | One-page PDF brief per persona home, weekly email of it | existing endpoints | M |
| Universities | Placement CRM-lite: call list → contact status → roles opened at that employer since | entry-level share, follows | M |
| Universities | Student-facing white-label feed (their students, their eligibility) | B2C feed + org seat | M |
| Government | FDI outreach list export with HQ country and expansion evidence per employer | `company_entities`, flows | S |
| Government | Closed-role and time-to-fill proxies per region | `job_liveness`, `last_seen_at` | M |
| Investors | Portfolio import from a CSV / Crunchbase list; weekly "who changed" digest | entities, panel | S |
| Investors | Talent-poaching map: which employers hire the same skills in the same cities as each portfolio company | skills, geo | M |
| Investors / founders | **Bridge to B2C**: a portfolio company can publish roles and see matched candidates (the "create your own opportunity" half of the B2C vision) | feed index, profiles (consented) | L |
| Markets | Closed-role series and repost-urgency series in `/v1/datasets` | as above | M |

## What this audit could not see

Real panel history, real organisation seats and the production DB; the persona text was read
for tone, not checked against production numbers. Re-run `intel_audit.js` against the beta
channel (`docs/deployment/beta.md`) once its data clone is refreshed, which has the panel.
