---
type: note
title: "incident 2026 12 prod saturation"
---

# Incident: production saturation and 502s after restarts (2026-12-08 to 2026-12-11)

Status: mitigated. Reconstructed from the merged fixes (#541, #552, #558, #560, #563) and their commit
messages; request-level numbers are not in this repository, so this page states what the fixes prove
and lists what still needs measuring.

## What users saw

- A 502 for 60-90 seconds on every deploy.
- After each restart, `/jobs` and `/map` took 30-150 s to load and the feed showed "Couldn't load jobs".
- Edge-node CPU stayed high around deploys.
- Tracker, upgrade and plans buttons appeared to freeze the page (a separate front-end cause, below).

## Causes

1. **Restart closed the port.** `docker restart` closed port 8050 for the whole cold start, so every
   deploy was a visible outage.
2. **Cold-index stampede.** Requests that queued behind a cold hub or map index each re-ran the whole
   aggregation one after another. They held the connections the feed needed, which produced the 502s
   and the 30-150 s pages (#552).
3. **Warm loop on every restart.** The intel warm pass runs about a dozen heavy panel queries (the market
   series alone takes about a minute). With frequent deploys it ran on every restart in prod and beta
   (d9a996bd), and a deploy that changed nothing still restarted the container (#541).
4. **Front-end hang, unrelated to load.** The modal sheets were nested inside the hidden profile screen and
   `#view-app` closed early, so the tracker, upgrade and plans sheets rendered at 0x0 (#563). This looked
   like a server stall but was a markup bug; `tests/test_template_nesting.py` now guards it.
5. **No client timeout.** A request that never answered left the UI waiting forever. `authFetch` now aborts
   after 45 s (#569).

## Fixes shipped

| Change | Effect |
| --- | --- |
| #541 skip swap and restart when staged files equal live files | no restart at all for a no-op deploy |
| d9a996bd no intel warm on beta, prod waits 5 min | warm queries no longer overlap the restart |
| #552 build each cold hub/map index once | queued requests share one build instead of repeating it |
| #558 `handoff.py` owns the listening socket, workers adopt it (USR2) | a new worker warms on the same socket and the old one retires only when it is ready: no closed port, no 502 |
| #560 workers adopt the socket non-blocking | the losing worker no longer blocks in `accept()` and ignores SIGTERM |
| #563 modal sheets moved out of the hidden screen | tracker/upgrade/plans open again |
| #569 optimistic tracker save and 45 s fetch timeout | a save shows at once and a hung call cannot freeze the UI |

The container memory limit is 3 GB so that two workers can overlap during a handoff. The edge node has
8 GB RAM plus 40 GB swap (owner, 2026-12-11), so the limit fits; confirm `docker stats` peak during a
handoff stays under it.

## Still to verify (no data here)

- Peak memory and CPU during a USR2 handoff on the edge node.
- p95 of `/api/jobs`, `/jobs` and `/map` in the first 5 minutes after a deploy, from Axiom, before and
  after #552 and #558.
- That `/healthz` reports `gen` incrementing and `supervised: true` in production.

## Rules going forward

- Never restart the container to ship dashboard code; use the handoff (see `docs/deployment/deploy-and-ci.md`).
- Anything heavy that runs at startup waits until the new worker is serving.
- A cold index is built once; waiters share the result.
- Bulk work (Overpass, PersonaBench, LLM annotation) stays off the edge node.
