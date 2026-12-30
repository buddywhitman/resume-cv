---
type: note
title: "04 eligibility and gates"
---

# 04: Eligibility and packet gates

Reference: `jobhunt/eligibility.py`, `jobhunt/config.yaml → eligibility`, `jobhunt/tracker.py` (check, packet, elig). In the product, the constants become the user's `profile.yaml`.

## Profile inputs
Citizenship/work authorisation by country; graduation date; remote/on-site windows by date; contract vs permanent; pay floor; years-of-experience ceiling and floor; company-stage floor (e.g. Series A+ or stated pay); exclusions (internships after a date, countries, sectors).

## Decision per posting: `ok | stretch | no | watch`
All from the posting's own words:
- **Years asked**: parse ranges; judge by the top number against the user's ceiling ("2-5" fails a "reject 3+" rule; "0-2", "1-2", "2" pass). Structured `yoe_min` from an aggregator is only an estimate and counts only when no readable text exists.
- **Residency/authorisation**: "must be located in X", "authorised to work in US/UK/CA" without sponsorship, clearances -> `no`.
- **Arrangement vs window**: in-office abroad without sponsorship `no`; remote abroad ok as contractor if the user can contract.
- **Seniority**: intern/new-grad/early vs the user's level.
- **Company stage/pay**: stated funding or stated pay meets the floor; unknown funding -> `watch` until a public source is recorded.
- A `no` or `watch` is never overridden by automation. A human may force with a recorded reason.

## Packet gates (a packet is "ready" only if all pass)
1. Eligibility is `ok` or `stretch`; 2. posting text is fresh and from the employer's own page (cache < 5 days, questions captured); 3. liveness re-checked on the employer's board API before the user is told to apply; 4. résumé: one page, fill >= 0.95, coverage >= 0.9 where the KB allows, `context_warnings` empty, no result printed twice; 5. every form question answered from `answers.yaml` (`ready`), or flagged `review`/`hold`; 6. >= 2 named contacts with public sources (05); 7. outreach limits pass the length asserts.

## Never automated
Submitting, sending, accepting or declining, creating accounts, entering payment or identity numbers. The system prepares and queues; the person clicks. Drafts only for email.

## Funnel metrics
Per role family, track and source: applied, replies, interviews; used by the weekly review to propose (not apply) changes to targets and KB gaps.
