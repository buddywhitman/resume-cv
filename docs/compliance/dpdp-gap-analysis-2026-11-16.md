---
type: note
title: "dpdp gap analysis 2026 11 16"
---

> Part of the compliance pack, index: [README](README.md). Compares the code and the published policy (`scraper/legal/privacy-policy.html`, last updated 13 October 2026) with the DPDP Act 2023 and a GDPR-lite checklist. This is a factual comparison, not legal advice. Every legal conclusion is marked [COUNSEL TO CONFIRM]. Rule references follow the Digital Personal Data Protection Rules 2025 as the repository describes them (`docs/gtm/india-fundraising-and-structure.md`); section numbers are not asserted here.

> **Update 2026-11-16:** code fixes for this document's findings are on the remediation branch; see [remediation-status-2026-11-16.md](remediation-status-2026-11-16.md) for what is closed. The text below is the audit as written, before the fixes.

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Notice at or before collection, plain language, itemised data and purpose | **PARTIAL** | Policy sections 2 and 3 list data and purposes. Missing: IP/device/fingerprint logs, Axiom, Telegram, mention of scraped third-party contacts; no itemised-purpose-per-item; English only. |
| 2 | Consent: free, specific, informed, unambiguous, affirmative, withdrawable as easily as given | **GAP** | No consent record table found; the policy is "notice", not consent capture. Clerk signup sets no recorded consent timestamp (grep for `consent` in `scraper/*.py` finds none relevant). Clarity and GTM load without a cookie-consent gate (`dashboard_template.html:8-17`); a cookie policy page exists but gating was not shown. Marketing email has one-click unsubscribe (`email_unsubscribes`). |
| 3 | Legitimate-use alternative basis for some processing | **PARTIAL** | Security/fraud logging is argued as a "security exception" (`account_deletion.py:13`) and "prevent fraud" in policy section 3, but no basis is stated per purpose [COUNSEL TO CONFIRM]. |
| 4 | Purpose limitation and data minimisation | **PARTIAL** | Strong: no resume text retained now (0 rows), tokens scrubbed in telemetry, no description stored. Weak: indefinite IP/UA retention, `apply_events` behavioural logs, Axiom shipping client address. |
| 5 | Right to access and summary of data and processors | **PARTIAL** | "Export my data" emails a ZIP (`data_export.py`), plus email request. Export omits device, IP, audit, apply, support and org tables, and does not list processors shared with. |
| 6 | Right to correction and erasure | **PARTIAL** | Profile edit exists. Account deletion tombstones the user and deletes Clerk user (`account_deletion.py:32-70`). Leaves clerk-id-keyed rows and support email/phone (see PII inventory flag 3). Erasure at processors (PostHog, Axiom, Resend, Dodo) not invoked. |
| 7 | Grievance redressal: published contact, response time | **PARTIAL** | `privacy@guaqai.me` is published (policy section 11). No named Grievance Officer, no response timeline (the Act's rules specify one) [COUNSEL TO CONFIRM]. |
| 8 | Right to nominate | **GAP** | Not in policy or code. |
| 9 | Children: verifiable parental consent under 18, no tracking or targeted ads | **GAP** | Policy says "not intended for children under 16" (section 9). The Act's age is 18. No age gate was found at signup. Job-seekers include under-18 apprentices only rarely, but the stated age is below the statutory one [COUNSEL TO CONFIRM]. |
| 10 | Cross-border transfer | **PARTIAL** | Data sits in India on the edge node; telemetry goes to US (Sentry, PostHog, Axiom likely) and Resend Tokyo. India currently has no blacklist, so transfer is permitted subject to notice. The policy does not state destinations [COUNSEL TO CONFIRM]. |
| 11 | Retention limits and erasure when purpose ends | **GAP** | Policy section 6 gives no periods for logs; no purge jobs found for any telemetry table; 83 days of raw IPs already held. Inactive-account erasure (a rule for certain large processors only) not implemented. |
| 12 | Breach detection, notice to Data Protection Board and affected principals | **GAP** | No breach plan in docs. `edge_node.md` has an incident write-up for an outage but nothing on breach reporting or deadlines (the Rules require intimation without delay and a detailed report within a stated window) [COUNSEL TO CONFIRM]. Inbound reports go to support@guaqai.me (founder-reported). |
| 13 | Reasonable security safeguards (encryption, access control, logs, backups) | **PARTIAL** | Good: HTTPS, hashed api keys (sha256) and suppression emails, telemetry scrubber, risk engine, per-org keys. Weak: plaintext Telegram tokens and invite tokens, single home-LAN node, backup and disk encryption not evidenced, 3 admin accounts with unreviewed hash algorithm. Rules require safeguards to be evidenced in contracts with processors. |
| 14 | Data Protection Officer (only if Significant Data Fiduciary) | **N/A for now** | Not notified as SDF; no DPO needed. Consider naming a contact anyway [COUNSEL TO CONFIRM]. |
| 15 | Contracts with processors that bind them to safeguards | **GAP (evidence)** | No DPA seen for Clerk, Dodo, Resend, PostHog, Sentry, Axiom, Cloudflare. Likely available online; unarchived. |
| 16 | Data of public job posters (recruiters) | **PARTIAL** | Publicly available personal data is carved out of the Act where made public by the principal; status of employer-published recruiter contact is unclear [COUNSEL TO CONFIRM]. About 0.01% of rows carry email-shaped strings. |
| 17 | Records and accountability, audit for SDFs | **PARTIAL** | Audit-style tables exist (`user_preference_audit`, `ops_runs`) but no processing register. This pack is a start. |
| 18 | GDPR-lite: lawful basis, DSAR within one month, DPA with processors, SCCs for EU transfers | **GAP** | If EU/UK users sign up (not measured; Cloudflare country not stored per user), no Article 27 representative, no SCCs, no lawful-basis statement. Policy section 7 mentions "further rights under local law". |

## Priority fixes

1. Publish a Grievance Officer with name, address, email and response time; add nomination right; set minimum age to 18 or adopt a parental-consent flow; list all processors and destinations (Axiom, Telegram, Clarity, GTM) in `privacy-policy.html` and `legal_pages.py`.
2. Record consent: store `consent_version` and timestamp at signup; gate Clarity/GTM/PostHog replay on consent.
3. Retention job for `risk_ip_log`, `user_preference_audit`, `device_profiles` (for example 90 to 180 days), and hash or truncate IPs.
4. Extend `account_deletion.BY_USER_ID/BY_CLERK_ID` and `data_export.collect` to cover the tables flagged in the PII inventory; call PostHog and Resend deletion APIs.
5. Encrypt or stop storing `telegram_bot_token` and `invite_token` in plain text.
6. Write a breach-response runbook with Board and principal notification steps and contacts; test it once.
7. Archive DPAs; add them to the data room.
