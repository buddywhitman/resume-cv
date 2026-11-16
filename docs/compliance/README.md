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
