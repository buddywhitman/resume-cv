---
type: note
title: "company and team research"
---

# ElevenLabs · Full-Stack Engineer (Backend Leaning) - Payments Engineering · research (2026-11-14)

## Company
- Stage: late stage. The posting states $781M raised at a $22B valuation (a16z, ICONIQ Growth, Sequoia); a job board lists $930M total and 500+ staff with a round in May 2026 (unconfirmed): https://startup.jobs/b2b-marketing-india-elevenlabs-8776533
- India: Bengaluru office announced Oct 2025; Feb 2026 target of 100 India hires across engineering, go-to-market and research, and a 10x forward-deployed team: https://www.businesstoday.in/technology/news/story/elevenlabs-bets-big-on-india-with-100-million-revenue-goal-major-hiring-push-517299-2026-02-20
- Remote: "We prioritize your talent, not your location"; co-working stipend away from hubs. Eligibility verdict: stretch (remote; the description prefers certain regions but leaves the door open).
- Pay: not stated in the posting. No estimate recorded (no public India data found in this run).

## What the team ships
- Payments owns billing, usage tracking, pricing and payments for self-serve and enterprise: accurate metering without latency cost, a migration of enterprise pricing and usage processing to stream-processing services, new payment providers and paying entities, finance/tax compliance, pricing experiments, and billing-incident debugging.
- No public engineering post from this team was found.

## KB items that map
1. exp-guaq.12: billing in six currency bands where only the payment webhook can change a plan; closed a query-string PPP loophole (correctness of money paths).
2. exp-guaq.24: atomic Redis Lua reservations before the DB transaction, Razorpay signature-verified payments behind a four-provider adapter ("supporting new payment providers").
3. exp-teachafy.02 / exp-teachafy.07: signed webhooks into a Redis reliable queue with loop prevention; fixed distributed-lock semantics that duplicated calls (debugging what actually happened).

## Gaps
- No usage metering at ElevenLabs' scale, no stream processing (Kafka/Flink) and no enterprise invoicing or tax work in the KB. "usage tracking" was left off the page on purpose.
- The verdict is a stretch on region: the outreach states India and remote once, plainly.

## People
people_todo: LinkedIn people search: company "ElevenLabs", keywords "payments" OR "billing" OR "monetization", title engineer.
people_todo: LinkedIn people search: company "ElevenLabs", school "Manipal Institute of Technology".
