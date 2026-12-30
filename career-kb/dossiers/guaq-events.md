---
type: note
title: "guaq events"
---

# Guaq AI Events: Ticketing Platform, Venue OS and the Prism Data Marketplace

```yaml
id: guaq-events
org: guaq_ai
role_held: Founder / lead engineer (204 of 216 commits; two small contributions from Faiz Jamal, plus bots)
period: 2026-06-18 -> 2026-09-06
public: true (buddywhitman/events), deployed at events.guaqai.me / guaqai.vercel.app (web), Railway / SSH VM (API)
also: buddywhitman/guaq-events-api   # an earlier FastAPI lead-intelligence service (see section 9)
tracks: [full-stack, backend, swe, payments, mobile, data-platform, product]
tier: A
```

## 0. The 30-second version

A multi-tenant event-ticketing SaaS for Indian organisers and venues, built in a **Turborepo +
pnpm monorepo**: a **NestJS** API (~25 modules), a **Next.js 14** web app for attendees and
organisers, and an **Expo React Native** app for attendees and gate staff (QR/OTP scanner). It sits
on **Prisma/PostgreSQL (65 models)**, **Redis + BullMQ**, and a provider-agnostic payments layer
(**Razorpay, Stripe, Cashfree, PayU**). On top: **Venue OS** (CRM-to-booking for open-air venues:
spaces, zones, rates, availability, installments, run-of-show, vendors, staff, guests), and
**Prism**, a consent-first data marketplace (DPDP/GDPR) where attendees earn a revenue share when
their anonymized segments sell. **471 API test cases.**

## 1. Architecture

```mermaid
flowchart TB
  subgraph Monorepo[Turborepo + pnpm]
    WEB[apps/web · Next.js 14 · Tailwind · Framer Motion]
    MOB[apps/mobile · Expo · NativeWind<br/>tickets · scanner]
    API[apps/api · NestJS]
    PK[packages: db Prisma · dtos · ui · config · tsconfig]
  end
  WEB & MOB -->|JWT; Clerk sync| API
  API --> PG[(PostgreSQL · Prisma · 65 models)]
  API --> R[(Redis: Lua ticket reservations<br/>BullMQ events-queue)]
  API --> PAY[Payment factory<br/>Razorpay · Stripe · Cashfree · PayU]
  API --> R2[(Cloudflare R2 uploads)]
  API --> AI[LLM via LiteLLM / OpenRouter<br/>free-tier fallbacks]
  API --> WS[Socket gateway: event chat]
  API --> SEN[Sentry]
  CK[Clerk webhooks: user/org/membership] --> API
  API --> CRON[@Cron hourly reminders]
```

**Modules:** auth (JWT strategy, `roles.guard`, `org.guard`, `@Public`), users, organizations
(invites, members, bank accounts, subscriptions), events, ticketing (orders, ticket types, PDF
invoices and tickets with QR, check-in), coupons, waitlist, loyalty (points transactions),
affiliates (programs, links, profiles), invitations, forms (schema + submissions), chat
(WebSocket gateway + rooms), notifications (preferences, reminder logs, hourly cron), reviews,
social (follows, likes), uploads, venues (Venue OS), event-ops (checklists, run-of-show, vendors,
staff, budget lines), ai, prism, queue, webhooks.

## 2. Ticketing integrity (the drill-worthy part)

- **Oversell prevention under burst:** availability is seeded into Redis per ticket type (stock
  minus sold), and orders reserve **before any DB write** using **Lua scripts** (atomic
  GET-check-DECRBY; release = INCRBY capped at capacity). A **pipelined batch** reserves every
  line item; if any fails, every successful hold in the batch is released and the order fails
  ("Sold out: X"). If Redis is down, it falls back to per-item reservation with rollback. Then a
  **DB guard** re-checks `sold + qty ≤ quantity`, and the order, items and tickets are written in
  a **Prisma `$transaction`**.
- **Payments:** `payment.factory` + a `payment.interface` adapter per provider; Razorpay order
  creation and **signature verification** (`verifyPayment(orderId, paymentId, signature)`,
  otherwise `BadRequest`); `OrderPaymentShare` for split payouts (co-hosts / affiliates);
  surcharges; free-ticket path.
- **Tickets:** nanoid(24) QR codes, or 6-character OTP codes for OTP validation; PDFKit
  ticket/invoice PDFs with embedded QR; `checkIn(qrCode)` at the gate via the mobile scanner.
- **Webhooks:** Clerk events (`user.*`, `organization.*`, `organizationMembership.created`) mapped
  to org roles (`org:admin`/`owner`/`gatekeeper`/`promoter`/`finance`) and plans.
- **Plan limits:** Starter 10 members / 20 events / 3 venue spaces; Growth 25/50/10 + AI; Pro
  50/200/25 + AI + Prism; Enterprise effectively unlimited.
- **Ops scripts:** `flip-to-inr`, `migrate-r2-urls`, `check-urls`, `activate-affiliate`,
  `restore-test-event`.

## 3. Venue OS (Mangalore open-air venues)

19 models: Venue → VenueSpace → VenueZone / VenueSpaceRate (dynamic and seasonal pricing) /
VenueAvailability (calendar with double-booking prevention); VenueInquiry (CRM) + notes +
communications; VenueBooking + PaymentInstallment, BookingChecklist, RunOfShow, vendors, staff,
guests; VenuePackage, VenueAddOn, VenueVendor, VenueReview, VenueAmenity. 14 enums (venue type,
event type such as Mehendi / Sangeet / Reception / corporate / religious, booking and inquiry
status, season). **24 REST endpoints** in the first phase. The venue dashboard page alone is
~2,250 lines.

## 4. Prism: consent-first data marketplace (data.guaqai.me)

- **Thesis:** five data planes on one identity (demand: orders, likes, waitlists, reviews;
  venue analytics: dwell, zones, check-ins; social graph: follows, co-attendance; CRM; device and
  context via PostHog). None of BookMyShow, District, 8Club or SortMyScene has all five.
- **Legal frame:** GDPR wherever applicable, DPDP 2023 for Indian residents, GDPR by default when
  the jurisdiction is unknown. Guaq is the **Consent Manager**; venues and organisers are Data
  Fiduciaries; attendees are Data Principals.
- **Two tiers:** **Tier A anonymized segments, k-anonymity ≥ 50**, aggregates only; **Tier B
  declared-interest leads**, only for attendees who opted in to a category ("open to offers from
  premium automotive brands"). No selling inferred wealth with contact details.
- **Economics:** 5% platform fee; the attendee's share is the **minimum** share across
  contributing events (any opt-out = 0); net is attributed by match strength (tested: gross 1000 →
  fee 50 → net 950; per-contributor lowest share).
- **Models:** ConsentArtifact, AttributeValue, DeclaredInterest, CoAttendance, Segment,
  DataTransaction, EarningLedgerEntry, ShadowProfile.
- **Pipelines:** `ingestion.service`, `feature-pipeline` (derived attributes), `graph-pipeline`
  (co-attendance graph), `payout.service`.

## 5. Decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Redis Lua reservation before the DB transaction | atomic under burst; the DB stays the final guard | Redis and DB can drift (a seed-on-read reconciles); holds leak if a release fails (TTL on holds is the upgrade) |
| Payment adapter factory | Indian gateways differ by success rate and fees; an organiser can choose | lowest-common-denominator API; refunds and splits differ by provider |
| Clerk + own JWT | org/role management for free; webhooks sync users and orgs | two sources of identity to keep consistent |
| Monorepo with shared DTOs/Prisma | one schema and types across web, mobile and API | heavier CI builds |
| Consent ledger + k ≥ 50 | the legal version of "sell attendee data" | smaller sellable inventory; k-anonymity alone is weak against linkage, so DP noise is the upgrade |

## 6. Metrics

| Metric | Value | Grade |
|---|---|---|
| Commit share | 204/216 | V |
| Code | ~40K lines TS/TSX (apps) | V |
| Prisma models | 65 | V |
| API test cases | 471 (`*.spec.ts`) | V |
| Payment providers | 4 adapters | V |
| Venue OS endpoints | 24 (phase 1) | R |
| Events hosted, tickets sold, GMV, venues onboarded | **collect** | U |

## 7. Bullet bank

- `[full-stack][2-line]` Built a multi-tenant ticketing platform as a Turborepo monorepo (NestJS API, Next.js web, Expo mobile gate scanner) on Prisma/Postgres (65 models) with BullMQ and 471 API tests.
- `[backend][2-line]` Prevented overselling during burst drops with atomic Redis Lua reservations made before the database transaction (batch all-or-nothing with rollback) plus a DB re-check, with Razorpay signature-verified payments behind a four-provider adapter.
- `[product][1-line]` Shipped Venue OS for wedding and event venues (inquiry CRM, seasonal space pricing, availability calendar, installment payments, run-of-show, vendor and staff management).
- `[data-platform][2-line]` Designed a consent-first attendee data marketplace under DPDP/GDPR: k-anonymous (k ≥ 50) segments, opt-in declared-interest leads, a consent ledger, and revenue sharing that pays attendees when their data is sold.

## 8. Keywords
TypeScript, NestJS, Next.js 14, React, Expo, React Native, Turborepo, pnpm, Prisma, PostgreSQL,
Redis, Lua, BullMQ, WebSockets, Razorpay, Stripe, Cashfree, PayU, Clerk, JWT, RBAC, Cloudflare
R2, PDFKit, QR codes, Sentry, GitHub Actions, multi-tenant SaaS, ticketing, payments, DPDP,
GDPR, k-anonymity, consent management, data marketplace.

## 9. Related: `guaq-events-api` (Jan 2026, C tier)
A FastAPI + Alembic + Qdrant + Gemini 1.5 Flash service that ingests CRM CSVs, resolves identity
(OSINT Industries API), enriches from social profiles (SociaVault), runs multimodal tagging and
semantic lead search. ~2K lines, 3 commits; docs include SSoT, cost analysis and data schema. Use
it only as context for Prism's origins.

## 10. Interview drill
- *Why Lua instead of WATCH/MULTI?* One round trip, atomic check-and-decrement with no
  optimistic retry storms during a drop.
- *Redis crashes mid-sale?* The fallback path plus the DB guard keep correctness; the cost is
  throughput.
- *Exactly-once payment capture?* The signature-verified callback is the commit point; payment
  webhooks should be idempotent by order id.
- *k-anonymity limits?* It's vulnerable to linkage and homogeneity attacks; next would be
  l-diversity and differential-privacy noise on counts, plus rate limits on segment queries.

## 11. Progression
Feb → Sep 2026: Prisma models 19 → 65, API modules 13 → 22, test cases 9 → 477, code 8.6K → 42.7K lines (V).
