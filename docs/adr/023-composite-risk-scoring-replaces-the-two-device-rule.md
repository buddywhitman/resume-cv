---
type: note
title: "023 composite risk scoring replaces the two device rule"
---

# ADR 023 - Composite risk scoring replaces the two-device rule

Date: 2026-08-25
Status: Accepted

## Context

The platform sells access to an aggregated job index that costs real money to build. The
abuse that threatens it is not password guessing; it is account sharing, competitors
scraping the index through a paid login, trial farming, payment fraud, and PPP arbitrage
via VPN.

`security_engine.py` had one control for the first of these:
`enforce_device_session_limit()` - a hard cap of two device fingerprints per account, and
**permanent suspension of the account on the third**. Two things were wrong with it.

**It had never run.** `dashboard.py` imported both it and `generate_device_fingerprint`
and called neither. The feature had existed, on paper, for months. This is the same class
of bug as ADR 013's unwired referral/Telegram routes and the `skill_syncer` that nothing
invoked - the cheap check is to diff what `dashboard.py` imports against what it calls.

**The design would have been wrong if it had run.** The fingerprint was
`sha256(user_agent | canvas_hash | screen_res | timezone)`, so:

- a Chrome auto-update changed the User-Agent and therefore produced a "new device",
  consuming one of the account's two slots;
- travelling changed the timezone and did the same;
- an evader changed one header and got a fresh identity for free.

Combined with an instant, permanent, unappealable suspension on the third device, the
realistic first victim was a paying customer who bought a laptop. Meanwhile the actual
scraper - one account, one device, 9,000 requests an hour - never tripped it at all,
because request behaviour was not a signal.

The other control was a flat rate limit: 600 requests/minute per IP for everything, 120
for sensitive routes. One global number has to be loose enough for the noisiest legitimate
user, which makes it useless against a determined one.

## Decision

Replace the binary rule with a composite score in a new `risk_engine.py`.

**Layered fingerprinting.** `stable_device_id()` hashes only components that survive a
browser update - platform, GPU renderer, CPU cores, device memory, screen geometry, colour
depth. Volatile components (full UA, timezone, language, canvas) are stored alongside and
compared with `device_similarity()`, so "same person, updated browser" is distinguishable
from "different person, identical hardware". An evader now has to change hardware.

**Independent signals, summed to 0–100, mapped to five tiers:**

| Tier | Score | Effect |
|---|---|---|
| ALLOW | <25 | nothing |
| MONITOR | <50 | logged, no user-visible change |
| VERIFY | <70 | 60 req/min, no export, email step-up |
| RESTRICT | <85 | 20 req/min, no export/bulk, phone or captcha |
| BLOCK | ≥85 | request refused |

Signals span device (accounts sharing hardware), network (datacentre/Tor ASN, subnet
sharing, IP velocity, IP-country vs browser-timezone conflict), payment (BIN-country
mismatch, card count, card previously on a banned account, chargebacks), behaviour
(request rate, API volume with zero UI events, sequential record enumeration) and account
(disposable email, fresh account at high volume).

**Two properties are load-bearing and have tests:**

1. **No single signal reaches BLOCK.** Every weight is below 85, so a block always needs
   corroboration from independent signals. This is what keeps a travelling user, an office
   NAT, or a privacy-conscious VPN user out of the ban list. `test_no_single_signal_can_block`
   asserts it over the whole weight table, so a future weight bump can't quietly break it.
2. **Nothing is permanent without a human.** The deny registry stores an expiry, and only
   an admin acting deliberately (`days=0` on `/api/admin/risk-action`) can make an entry
   permanent - automated scoring cannot. The E2E suite asserts a ban is reversible.

**RESTRICT keeps the product working.** A restricted account still reads its feed at 20
req/min; it loses export and bulk access. A suspected user who is in fact a real user must
not lose the thing they paid for while a human looks at it.

**Signup is gated separately**, at a lower threshold (60, not 85) because there is no
account history to weigh - and a deny-registry hit refuses outright rather than adding
points, since the registry records a decision already taken about those exact identifiers.
`/api/security/signup-check` answers before Clerk's form is shown; the `user.created`
webhook branch is the non-bypassable backstop, since the pre-check runs on the client's
side of the wire.

## Consequences

- The per-request budget is now a function of how the caller looks. A datacentre client on
  hardware shared by six accounts gets 20 req/min; an ordinary user keeps 120.
- **The gate fails open.** Any exception in scoring logs and lets the request through. A
  bug in abuse detection must never take the product down.
- `enforce_device_session_limit` and `generate_device_fingerprint` are deleted. The
  `active_sessions` table stays because `admin_manage_user` still clears it.
- ASN classification uses **reverse DNS, not a paid feed**: hosting providers name their
  PTR records after themselves (`ec2-….compute.amazonaws.com`, `….hetzner.cloud`), which
  covers most of the cloud for free. It resolves on a background thread and is cached, so
  the first request from a new address just scores without it.
- Behavioural counters are in-process, like the existing rate limiter - correct for the
  single-container deployment, and marked in the code as needing Redis if the dashboard is
  ever horizontally scaled.
- Identifiers in the deny registry are **salted hashes** (`RISK_HASH_SALT`); no raw email,
  address or card token is stored. Set that variable in the deployment `.env` - changing
  it later invalidates every existing registry entry.
- Assessments are cached 60s per (identity, device, IP) so the four corroborating COUNT
  queries don't run on every feed load, and `risk_events` rows are written only for VERIFY
  and above.

## Ceilings deliberately accepted

- **Client-reported fingerprints can be faked.** They are collected in JS, so a determined
  caller can rotate them. But rotating means never accumulating device history, and
  "hardware first seen today" is itself a signal - evasion costs score rather than saving
  it. Server-side TLS/JA3 fingerprinting would close this and is the upgrade path.
- **Payment signals have no producer yet.** `card_country`, `distinct_cards`,
  `chargeback_count` and `card_seen_on_banned_account` are scored but nothing populates
  them; Clerk Billing would have to surface BIN and dispute data first. They are wired
  through rather than omitted so adding that producer is a one-line change, but until then
  those weights contribute nothing.
- **No GeoIP.** `ip_country` comes from Cloudflare's `CF-IPCountry` header, which is free
  and present in this deployment but absent when the container is reached directly.
