---
type: note
title: "README"
---

# Compliance pack, 2026-11-16

Evidence-backed review of crawling conduct, personal data held, sub-processors, DPDP Act and GDPR-lite posture, and the open DDQ rows. Produced from code read, read-only production SQL (aggregates only) and read-only provider checks. Not legal advice; legal conclusions are marked [COUNSEL TO CONFIRM].

| Document | Use it for |
|---|---|
| [crawling-conduct-audit-2026-11-16.md](crawling-conduct-audit-2026-11-16.md) | robots.txt, User-Agent, stealth and proxy findings with file and line, plus the code fixes needed |
| [pii-inventory-2026-11-16.md](pii-inventory-2026-11-16.md) | Which tables hold personal data, row counts, deletion and export coverage, plaintext risks |
| [subprocessors-2026-11-16.md](subprocessors-2026-11-16.md) | Each provider, what it receives, region, deletion route |
| [dpdp-gap-analysis-2026-11-16.md](dpdp-gap-analysis-2026-11-16.md) | Requirement by requirement MET, PARTIAL or GAP, with a fix list |
| [remediation-status-2026-11-16.md](remediation-status-2026-11-16.md) | Which findings the code fixes close, what is still open, what may break |
| [ddq-closure-2026-11-16.md](ddq-closure-2026-11-16.md) | Each open DDQ row, whether evidence closes it, who acts; availability finding |

## Verdict

The founder statements are only partly supported. The scraper does not read or obey robots.txt (it fetches `api.smartrecruiters.com`, whose robots disallow all generic crawlers) and every ingestion client sends a spoofed Chrome User-Agent with no contact details, while playwright-stealth is applied to browser-driven sources; no proxy, rotating IP or CAPTCHA solver exists, which is the one claim that holds. On data protection the platform holds modest personal data (477 accounts, no resume text retained, hashed API keys) with sensible telemetry scrubbing, but it keeps raw IPs and device ids indefinitely, leaves several clerk-id-keyed tables out of deletion and export, stores Telegram bot and invite tokens in plain text, and lacks a named grievance officer, consent records, a nominee right, an 18-year age line, a breach plan and archived processor DPAs. The 99.95% availability offer is not supportable on a single home-LAN node (the Nov 5 incident alone puts the last 30 days at about 99.2% or lower, and no external uptime probe exists). Several DDQ rows can be closed now with honest answers; the robots and identification rows must be answered "not today" until the code changes land.

## Legal pages against the product (2026-12-16)

The legal pages had drifted from what the product does. Fixed in `scraper/legal/*.html` (then
`scripts/maintenance/build_legal_pages.py`):

- **Privacy policy:**
  - GitHub, LinkedIn and Microsoft sign-in (only Google was named).
  - PostHog's consent split: no cookie before consent, server-side events always, replays only after consent.
  - Google Analytics through Tag Manager, with the account id passed to GA and Clarity.
  - Hunter logos, OpenFreeMap tiles and Google Fonts (they see the browser's IP).
  - AI assistants the person connects over MCP.
  - Résumé import from a Drive, Docs or Dropbox link.
  - The BL-17 answers (when they want a job by, when a US status ends).
  - The countries each provider processes in.
- **Terms of service:**
  - Linked `employed.guaqai.me`, which does not resolve, as did the EULA, the acceptable-use policy and the accessibility statement.
  - Offered a 7-day free trial; Dodo checkouts set `trial_period_days: 0`.
  - Allowed users from 13, while the privacy policy says 18. Now 18 in both.
  - Traded as "GuaqAI".
- **Cookie policy:** a current summary on top of the October scan (essential cookies, what PostHog
  keeps before consent, and the GA, Clarity and PostHog cookies set after it).

`scraper/tests/test_legal_drift.py` (fast suite, so it blocks the merge) keeps it that way:
- every vendor the code loads or sends data to must be named in the privacy policy, and so must each social sign-in that is on;
- both pages must give one minimum age;
- no page may promise a trial the checkout does not give;
- no page may link a guaqai.me host we do not serve.

Adding a vendor or a sign-in method means adding it to the test's `VENDORS` or `SIGN_IN` and to the policy in the same PR.

Not changed, owner's call: the refund policy ("all sales are final") and the terms' refund lines.
Dodo is the merchant of record and has its own refund rules for disputes.
