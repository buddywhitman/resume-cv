---
type: note
title: "breach response runbook"
---

> Part of the compliance pack, index: [README](README.md). Draft runbook for a personal data breach. Deadlines and notice contents follow the DPDP Rules 2025 as the repository describes them; confirm exact periods with counsel before relying on them [COUNSEL TO CONFIRM]. Test it once with a tabletop run and record the date at the bottom.

# Personal data breach runbook

**Owner:** the Director of Guaq AI Private Limited (also Grievance Officer). **Reports in:** support@guaqai.me, privacy@guaqai.me, Sentry and Axiom alerts, a vendor notice, a user report.

## 1. Detect and triage (first hour)

1. Write down the time you learned of it, who reported it and what they saw. Open a private GitHub issue titled `INCIDENT <date>` (no personal data in it).
2. Decide: is personal data involved (accounts, email, resume text, payout details, IP logs, tokens)? Was it accessed, altered, lost or disclosed without authority? If unsure, treat it as a breach.
3. Contain: rotate the affected secrets (`CLERK_SECRET_KEY`, `DATABASE_URL` password, API keys, `SECRETS_ENC_KEY`, Dodo and Resend keys), revoke sessions in Clerk, block the source in Cloudflare, take the affected route offline. Deploy only through merge to `main`; for an emergency use `scripts/deploy_manual.sh`.
4. Preserve evidence: copy relevant Axiom logs, Postgres logs and the edge-node journal before they age out. Do not delete rows to "fix" it.

## 2. Assess (within 24 hours)

Record: what data, which tables (see [pii-inventory](pii-inventory-2026-11-16.md)), how many people, which countries, how it happened, whether it is still happening, likely harm (financial, identity, profiling, safety).

## 3. Notify

| Who | When | How |
|---|---|---|
| Data Protection Board of India | Without delay on becoming aware, then a detailed report within 72 hours (or the period the Rules set) | Board's intimation channel; contents: nature, extent, timing, location, likely impact, mitigation, findings on cause, remedial steps, who was notified |
| Each affected person | Without delay | Email from privacy@guaqai.me in plain language: what happened, what data, likely consequences, what we did, what they should do, a contact; use Resend; log the send |
| Enterprise customers | Per contract, and within 72 hours as a default promise | Direct email from the founder |
| Processors | If the cause is theirs | Ask for their incident report in writing |
| CERT-In | Within 6 hours for qualifying cyber incidents | incident@cert-in.org.in [COUNSEL TO CONFIRM scope] |
| EU or UK regulator | Within 72 hours, only if EU or UK residents are affected | [COUNSEL TO CONFIRM]; no EU representative exists yet |

## 4. Recover and close

Fix the cause through a normal PR with a test; confirm with the persona and feed audits; write the post-incident note (timeline, cause, impact, fixes, what changed in process) into `docs/compliance/` and the private issue; keep records for at least 1 year (DPDP Rules require logs retained for a year).

## Tabletop test log

| Date | Scenario | Gaps found | Done |
|---|---|---|---|
| not yet run | | | |
