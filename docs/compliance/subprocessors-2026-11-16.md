---
type: note
title: "subprocessors 2026 11 16"
---

> Part of the compliance pack, index: [README](README.md). Sources: code (`scraper/*.py`, `dashboard_template.html`), the privacy policy dated 13 October 2026, and read-only provider calls on 2026-11-16. Regions not shown by a provider call are marked unverified. No contracts or DPAs were seen.

# Sub-processors and collection inventory

| Provider | Personal data sent | Purpose | Region | Export / deletion API | Checked read-only |
|---|---|---|---|---|---|
| Clerk | email, name, Google profile (name, email, picture, Google id), session data; Clerk id is our key | sign-in, accounts, orgs (`clerk_orgs.py:25`, `clerk_oauth.py:19`) | Clerk is US-hosted by default; not shown in the call [verify] | Backend API delete user; used by `account_deletion.delete_clerk_user` (`account_deletion.py:58`). Clerk data export is a dashboard/support feature | Yes: application "Employed by GuaqAI" has a development and a production instance; a second app "GuaqAI Events" is development only. Users were not enumerated |
| Dodo Payments | customer name/email, billing country, payment metadata; we hold `customer_id`, `subscription_id` | billing, merchant of record (`dodo_payments.py`) | not stated [verify] | Customer and subscription delete/cancel via API (subscription cancel used on account deletion). Payment records retained for tax | Connector failed to connect this session; unchecked |
| Resend | recipient email, name in body, subject, digest content | transactional and digest email (`email_alerts.py:133,155`) | `ap-northeast-1` (Tokyo) for domain `guaqai.me`, sending enabled, receiving off, open and click tracking on since 2026-12-16 (disclosed in the privacy policy, "Email opens and clicks") | Contacts and emails deletable by API; we store only `email_id`, status, and address hashes (`email_suppressions`) | Yes (domain list only; no emails or contacts read) |
| PostHog | Clerk id as distinct id, plan, onboarded flag, page and feature events, exceptions; browser SDK persists in sessionStorage (no cookie) until the visitor accepts the analytics banner, then in localStorage and cookie (changed 2026-12-14); replay only after acceptance | product analytics, error capture (`analytics.py`, template `:3771-3830`) | default `us.i.posthog.com` (US) unless `POSTHOG_HOST` is set [verify prod env] | Person delete API and data deletion requests | Not checked (read would touch user records; skipped) |
| Sentry | stack traces, URL, browser type; PII off by default and scrubbed | error and performance monitoring (`telemetry.py`) | US (`us.sentry.io`), organization `guaq-ai-private-limited` | Delete event/issue API; GDPR user-delete endpoint | Yes (organization lookup only) |
| Axiom | every log line and HTTP request (path, status, **client address**), every analytics event with Clerk id; emails redacted in text | logs and monitors (`axiom_sink.py`) | org `guaq-ai-d1h8`; dataset `employed-server`; region not shown [verify] | Trim/delete dataset APIs; no per-user delete | Yes (dataset list, aggregate counts) |
| Cloudflare | visitor IP, requests, country header (`CF-IPCountry`), DNS, WAF, tunnel to the home node | edge, security, localized price display | global network | Logs/analytics retention settings; no per-user API | Not checked |
| Microsoft Clarity | IP, clicks, scrolls, page views; text masked | session insight (`dashboard_template.html:15-17`) | not stated | Clarity data deletion request | Not checked. In the privacy policy, **missing from the DDQ list** |
| Google Tag Manager | whatever tags are configured in container `GTM-N7Z3FWL4` | tag loading | US | Google | Not checked. In policy, missing from DDQ list; contents of the container unknown [FOUNDER] |
| Telegram | chat id, bot token, alert text | alert delivery (`telegram_bot.py:18`) | Telegram global | none for us; user removes bot | Not in privacy policy [GAP] |
| GitHub, Vercel, Neon, others | none in the production data path found | repo, CI | | | Not applicable |

## Collection inventory by data subject

- **Account holders** (477 rows): all providers above. Collected from the user, from Google if used for sign-in, and automatically.
- **Recruiters or contacts named in postings**: collected from employers' public ATS endpoints into `jobs` (title, url, location). 0 in free-text notes; some emails in titles/urls (see PII inventory). Not mentioned in the privacy policy, which describes only users.
- **Visitors**: IP, device id and fingerprint, user agent into `risk_ip_log`, `device_profiles`, `user_preference_audit`; policy silent.
- **Third-party scraped sources**: employer boards, Reddit public JSON, Naukri pages via browser (`scraper.py:6678`); see crawling audit.

## Observations

- Hosting is a single home-LAN edge node in India; in-country storage, no storage cross-border except the telemetry processors above (US, Japan).
- The DDQ lists seven processors; the policy lists eight (adds Clarity, GTM, drops Axiom). The union is ten with Telegram. All three documents should be reconciled.
- No signed DPA was seen for any processor [FOUNDER to supply]. Most of these vendors publish a standard DPA accepted by the account owner online; confirm acceptance and archive PDFs in the data room.
- Retention at each processor is not configured or recorded here [FOUNDER].

## Added 2026-12-09: map tiles and library

| Provider | What it receives | Why |
|---|---|---|
| OpenFreeMap (`tiles.openfreemap.org`) | The viewer's IP address and the map tiles they request (so roughly where they are looking), from their own browser | OpenStreetMap vector tiles for the job map. Free, no key, no account. |
| cdnjs (Cloudflare) | The viewer's IP address when loading the MapLibre GL script and stylesheet | Library delivery (pinned version) |

No user identifier, profile or search is sent to either. [COUNSEL TO CONFIRM] whether the privacy notice needs a line for them.
