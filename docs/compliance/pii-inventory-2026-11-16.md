---
type: note
title: "pii inventory 2026 11 16"
---

> Part of the compliance pack, index: [README](README.md). Method: read-only SQL on production `job_alerts` over ssh (`default_transaction_read_only=on`), `information_schema` plus aggregate counts only. No row contents were read or recorded. Counts are as of 2026-11-16 and move daily.

> **Update 2026-11-16:** code fixes for this document's findings are on the remediation branch; see [remediation-status-2026-11-16.md](remediation-status-2026-11-16.md) for what is closed. The text below is the audit as written, before the fixes.

# PII inventory, production Postgres

## Scope

- Database `job_alerts`, schemas `public` and `mem0`. The `marketos` database exists on the same server and is **out of scope** (separate product; also holds no Employed user rows as far as this check went: `marketos.features` is not in `job_alerts`). The same server hosts about 25 other databases (mailcow, paperless, immich, and so on) that belong to other personal or company systems; they were listed, not opened.
- `job_alerts_staging` exists. Not inspected.

## Tables holding personal data

Deletion path column refers to `account_deletion.py` (`BY_USER_ID` lines 21-22, `BY_CLERK_ID` 27-28, `delete_data` 32-44, `tombstone` 47-55) and export to `data_export.py` (`collect` 30-39).

| Table | Rows | Personal columns | In delete | In export | Notes |
|---|---|---|---|---|---|
| `users` | 477 | `email` (471 non-null), `name` (477), `clerk_id`, `verified_email` (399), `resume_text` (0 now), `dodo_customer_id` (21), `dodo_subscription_id`, `referral_code`, `appeal_text` (0), `warning_message`, `password_hash` (0 set) | resume nulled; row tombstoned (email NULL, name replaced) | email, name, resume_text, plan, created_at only | 6 tombstones exist |
| `user_preferences` | 381 | profile, visa, location, `telegram_chat_id` (6), `telegram_bot_token` (0 set) | yes | yes | `telegram_bot_token` stored as plain TEXT (`dashboard.py:1172`); 0 populated today |
| `user_job_applications` | 748 | application tracker | yes | yes | |
| `referral_payout_details` | 1 | `upi_id`, `paypal_email`, `bank_name`, `bank_country` | yes | yes | plaintext; 1 row |
| `active_sessions` | 0 | IP, user agent, device fingerprint | yes | yes | empty |
| `tracked_companies` | 2, `company_alert_notifications` 1982, `user_notices` 782, `email_alert_state` 1, `feedback_votes` 1 | keyed by clerk id | yes | yes | |
| `support_tickets` | 1 | `email`, `phone`, `message`, `subject` | text replaced with "[deleted]"; **email and phone left in place** | no (not in export lists) | gap |
| `support_ticket_replies` | 2 | `message` | **not touched** | no | gap |
| `device_profiles` | 512 | `device_id`, `last_ip`, `last_asn_org`, `clerk_id`, label | **not touched** (security exception) | no | all 512 `last_ip` are plain IPs |
| `risk_ip_log` | 797 | `ip`, `subnet`, `clerk_id`; oldest 2026-08-25 | not touched | no | plain IP; no purge job found |
| `risk_events` | 0 | ip, device id | not touched | no | empty |
| `user_preference_audit` | 2626 | `client_ip`, `user_agent`, user id; oldest 2026-09-12 | not touched | no | all `client_ip` plain |
| `apply_events` | 670 | `clerk_id`, job id, `tz_offset_min`, local hour | not touched | no | behavioural, linkable via clerk id |
| `api_trial_usage` | 47, `api_keys` 29, `api_usage` 189 | `clerk_id`, key hash (64 hex = sha256, hashed), key name, `org_key` (1 non-null) | not touched | no | keys hashed: good |
| `organizations` | 4, `organization_members` 6 | `billing_email`, member `email`, `clerk_id`, `invite_token` (6 of 6 non-null, plain TEXT) | not touched | no | invite tokens stored plain |
| `admin_users` | 3 | `email`, `password_hash` | n/a | n/a | hashed (hex-looking digest prefixes; algorithm not verified here) |
| `digest_sends` 884, `campaign_sends` 79, `email_deliveries` 1141, `company_alert_sync_state` 3, `role_alert_state` 5, `feed_daily` 503 (est) | | `clerk_id` linkage; `email_deliveries` holds provider email id, kind, status, and since 2026-12-16 the recipient `clerk_id` and `topic` so Resend open and click events are credited to the account (`notify_events.py`), no address | partial | no | |
| `email_unsubscribes` | 8 | `email` plain | not touched | no | needed to honor suppression; hash like `email_suppressions` would be better |
| `email_suppressions` | 90 | `address_hash` only | n/a | n/a | hashed: good |
| `dodo_subscription_status` | 7 | `customer_id`, `subscription_id` | not touched | no | financial records, retained for tax |
| `subscriptions` | 0 | legacy `razorpay_payment_id` | n/a | n/a | empty |
| `referrals` 0, `referral_rewards` 1, `reported_roles` 2, `reported_feedback` 0, `feedback_ideas` 4, `intel_user_settings` 1, `onboarding_option_clicks` 1094 | | reporter email or clerk id | not touched | no | |
| `webhook_events` | 4193 | provider, event id, type only | n/a | n/a | no payload; oldest 2026-10-05 |
| `mem0.memories` | 4 | `payload` (free text) + vector | not touched | no | contents not read; confirm whether it holds user data or only developer memory |
| `resume_text` | all 0 | | | | zero resumes retained right now; verify the parser path nulls after import |

No `created_at` retention jobs for any table were found (grep for purge/retention in `scraper/*.py`); `risk_ip_log` spans 83 days, `user_preference_audit` 65 days, `device_profiles` 83 days, and are kept indefinitely "under the security exception" (`account_deletion.py:13-14`). The privacy policy does not mention IP logs, device fingerprints or these tables at all.

## Job postings data

- `jobs` (1,775,957 rows by exact count, 1,807,073 estimated; oldest `scraped_at` 2026-07-22). Columns are structured; there is **no description column** (the table stores title, company, url, location, tags). `notes` is empty on every row.
- Email-shaped strings: 0 in `notes`, 216 in `url` (including 242 `mailto:` URLs overall), 173 in `title`. That is about 0.01% of rows but it is real personal or role-account data (often `jobs@` style addresses; individual versus role was not examined because that needs reading values). `url_at_in_path` 78. No URLs with embedded credentials (`user:pass@`: 0).
- `leadership` has 2 distinct values (a short flag), not names.
- Source with highest personal-data risk: Reddit and aggregator posts (`scraper.py:5888`), which carry usernames and contact lines. Not measured here because descriptions are not stored; confirm what `JobPosting.description` is persisted to anywhere else (`jobs.description_fetched_at` exists, so descriptions are fetched; confirm they are not stored in another table or object store).
- Open action: strip or decline to license the 216/173/242 rows to buyers, or document a legitimate-interest position for publicly posted business contacts [COUNSEL TO CONFIRM]. This closes the DDQ row "Does it contain personal information?" only partly.

## Flags (risks)

1. **Plaintext secrets at rest**: `user_preferences.telegram_bot_token` (user-supplied bot tokens, 0 today), `organization_members.invite_token` (6), payout details. Hash or encrypt tokens; 0 bot tokens exist now so the change is cheap.
2. **Indefinite retention** of raw IPs, UA strings and device ids; no retention schedule and no mention in the policy.
3. **Deletion is incomplete**: `support_tickets.email/phone`, `support_ticket_replies`, `organization_members`, `apply_events`, `device_profiles`, `risk_ip_log`, `user_preference_audit`, `api_keys`, `digest_sends`, `campaign_sends`, `reported_*` retain a clerk id or contact value after "delete account".
4. **Export is incomplete** versus what is held (omits security tables, apply_events, support tickets). The export is a ZIP emailed to the account address (`data_export.py:89`), reasonable, but the list is smaller than the data.
5. **Telemetry sinks**:
   - Sentry: `send_default_pii` defaults off (`telemetry.py:34`), a recursive scrubber removes secrets and `resume_text` (`telemetry.py:35-75`), traces 10%. IP and users are not attached by default. Good. Sentry region is US (`us.sentry.io`).
   - Axiom: free-text emails redacted to `[email]` and token fields redacted (`axiom_sink.py:34-41`); but `distinct_id` (Clerk id) and "client address" for every HTTP request are sent (`axiom_sink.py` docstring lines 7-9). IP is personal data. Also every `analytics.capture` event is mirrored to Axiom.
   - PostHog: `analytics.py:33` defaults to the US host; `posthog.identify(clerkId, {plan, onboarded})` (`dashboard_template.html:15601`) so no email or name is sent from the browser; autocapture/session-recording settings in the template were not audited in full. Server `_scrub` removes secret-like property names (`analytics.py:45`).
   - Microsoft Clarity and Google Tag Manager load on every page (`dashboard_template.html:8-17`); GTM can load arbitrary further tags. These are in the privacy policy but not in the DDQ subprocessor list.
   - Telegram: user-supplied bot token and chat id used to call `api.telegram.org` (`telegram_bot.py:18`); Telegram is a recipient of alert content and is not in the privacy policy list.
6. Admin password hashes: algorithm not verified; check it is a slow KDF (bcrypt/argon2/scrypt), not a bare hash.
7. No application-level encryption; disk or volume encryption of the home-LAN edge node was not checked [FOUNDER].
8. Backups: not inspected. Whether backups of Postgres exist off the node, where, and whether deleted users remain in them is unknown [FOUNDER].
