---
type: note
title: "remediation status 2026 11 16"
---

> Part of the compliance pack, index: [README](README.md). Tracks the code fixes for the findings in the crawling, PII and DPDP documents. Status is for the branch that adds this file; nothing here is live until it is merged and deployed.

# Remediation status, 2026-11-16

| # | Finding | Status | Where |
|---|---|---|---|
| 1 | No robots.txt check, no Crawl-delay | **Closed in code** | `scraper/crawl_policy.py`: per-host robots.txt fetch (24h cache); disallowed requests are skipped and logged (`robots.txt disallows <url>; skipped`); Crawl-delay honored (cap 60 s). Installed as an httpx request hook on the shared client (`scraper.py`), wrapped around every Playwright `goto` and every urllib POST. Allowlist: `api.smartrecruiters.com` (founder-reported written approval 2026-11-16; attach the document here) plus env `ROBOTS_ALLOWLIST_HOSTS`. Fails open when robots.txt cannot be read (note 1). |
| 2 | Spoofed Chrome User-Agent | **Closed in code** | `EmployedBot/1.0 (+https://jobs.guaqai.me/bot; support@guaqai.me)` is `crawl_policy.BOT_UA`, used by `scraper.py` (shared client, `BROWSER_UA`, all inline literals, Playwright contexts), `target_resolver.py`, `repair_targets.py` and the discovery, probe and verify tools. Public page: `/bot` (`scraper/legal/bot.html`). `tests/test_crawl_policy.py` fails on any `Mozilla/5.0` or `Chrome/N` in those files. Not changed: `dodo_payments.py` (our own payment API calls; Cloudflare blocks the default urllib agent), `resume_parser.py` and `intel.py` (single user-triggered fetches, not crawling), and `scripts/` tools (offline coverage probes, still browser-like; move to `BOT_UA` before running them against a vendor). |
| 3 | playwright-stealth | **Kept, by founder decision; disclosed** | A first pass removed it; the founder reverted that. `Stealth()` remains on seven Playwright flows (`scraper.py`, `repair_targets.py`) and `playwright-stealth` stays in `requirements.txt`. The DDQ row discloses it and does not claim "no bot-detection evasion". Sessions still send the EmployedBot User-Agent and pass the robots check. |
| 4 | Account deletion and export miss clerk-id tables | **Closed in code** | `account_deletion.py` now also deletes `apply_events`, `intel_user_settings`, `role_alert_state`, `company_alert_sync_state`, `digest_sends`, `campaign_sends`, `feed_daily`, `api_trial_usage`, `api_keys` (and their `api_usage`), `device_profiles`, `risk_ip_log`, `user_preference_audit`, `organization_members` (by clerk id and by email); blanks support ticket email, phone and replies; blanks reporter ids on `reported_roles` and `reported_feedback`. `data_export.collect` returns the same tables plus tickets, replies and reports. Kept on purpose: payment records, `referral_rewards`, `email_unsubscribes` (suppression), hashed denylists. Not done: erasure at processors (PostHog, Axiom, Resend, Dodo APIs) and review of `mem0.memories`. |
| 5 | Plaintext `telegram_bot_token`, `invite_token` | **Closed in code; one env var to set** | `secret_box.py` Fernet-encrypts the bot token (reads go through `role_alerts.accounts`; legacy plaintext still readable). Nothing in the app writes the column today (0 populated); any future writer must call `secret_box.seal`, which needs `SECRETS_ENC_KEY` in the container env. Invite tokens are stored as sha256 and shown once at invite time; the schema migration hashes the 6 existing plaintext values on next start. |
| 6 | No retention for `risk_ip_log`, `device_profiles`, `user_preference_audit` | **Closed in code** | `scraper/retention.py`, run daily from `ops/edge-node/bin/maintenance.sh`: IP log rows deleted after 90 days, device profiles after 180 days, audit `client_ip` and `user_agent` blanked after 90 days. Env overrides `RETENTION_*_DAYS`. The IP log spans 83 days today, so its purge does nothing until about 2026-11-23. |
| 7 | Privacy policy gaps | **Closed in text; founder to confirm** | `scraper/legal/privacy-policy.html` (regenerated into `legal_pages.py`): grievance path with 2 working day acknowledgement and 30 day resolution, nominee right, minimum age 18, retention periods for security logs, encryption statement. The officer is named by role only. Add the person's name and postal address, and confirm the response times, before relying on it [COUNSEL TO CONFIRM]. |

## Added in the second pass

- Per-host concurrency cap: `crawl_policy.PoliteTransport` (env `HOST_CONCURRENCY`, default 4), installed on the shared client.
- Offline `scripts/` tools use `BOT_UA`.
- Consent: Google Tag Manager and Microsoft Clarity (app shell and public pages) load only after the visitor accepts a banner; the GTM noscript iframe is gone. `users.consent_version` and `consent_at` record acceptance of the privacy notice on finishing onboarding (`privacy-2026-11-16`); existing users have no record.
- Privacy policy lists Axiom and Telegram, transfer destinations and the consent record.
- Account deletion also asks PostHog to erase the person (needs `POSTHOG_PERSONAL_API_KEY` and `POSTHOG_PROJECT_ID`; response field `posthog_erased`). Axiom (dataset retention), Resend (provider retention) and Dodo (kept for the books) have no per-person delete we can call.
- Breach runbook: [breach-response-runbook.md](breach-response-runbook.md). Tabletop test not yet run.
- DDQ rows on robots.txt, identification, proxies and bot detection, subprocessors and incident response updated in `docs/gtm/ddq-answer-bank.md`. Robots and identification answers are true only after PR #278 deploys.

## Still open

- Existing users have no consent record; an in-app re-accept prompt was not built.
- DPAs not archived (DPDP gap 15); `mem0.memories` not reviewed; Axiom region unconfirmed; backups and disk encryption unchecked.
- Robots check is not applied to the offline `scripts/` tools or to `resume_parser` and `intel` single fetches.
- Confirm the container proxy env is empty (`docker inspect job-scraper-worker`) and the admin password hash algorithm.
- Tabletop test of the breach runbook.

## User-Agent change risk

The code comment at `scraper.py` says Darwinbox's WAF and some Cloudflare-fronted pages block non-browser clients. Stealth is kept, but the honest User-Agent can still cause more 403 or 429 responses and empty results on vendors that fingerprint the client, and hosts that disallow EmployedBot in robots.txt are now skipped. They show as `target_health` `degraded` or `error`; the stale-row purge is already suppressed for incomplete reads. After the next scrape (cron `0 */8 UTC`) compare per-method counts with the previous run; for a lost vendor, ask for permission and add the host to the allowlist, or accept the gap.

## Notes

1. RFC 9309 says a 5xx on robots.txt should mean disallow-all. We treat an unreadable robots.txt as no rules so one flaky fetch does not blank a vendor; revisit if a vendor objects.
2. The standard-library `robotparser` does not understand `*` and `$` wildcards inside paths; such a rule may be read literally. Replace it with `protego` if that matters.

## 2026-12-11 addendum: data.usajobs.gov added to ROBOTS_ALLOWLIST
The `usajobs` target read 5,000 roles at peak and 75 on 2026-12-10: `crawl_policy` honoured robots.txt on
`data.usajobs.gov` (`/api` disallowed to anonymous crawlers) and skipped the call, even though the call is OPM's
documented Search API made with our registered `Authorization-Key` and a contact `User-Agent`
(developer.usajobs.gov). The key is valid (HTTP 200 from the worker on 2026-12-11). The registered key and the
published API terms are the grant for this endpoint, so the host is allowlisted; Crawl-delay is still honoured.
