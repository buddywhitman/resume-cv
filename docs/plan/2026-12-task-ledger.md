# Task ledger, December 2026

This list gathers every open request from the owner's session prompts (10 to 14 December 2026), the B2C design brief and the EvidenceRank plan.
Each row says where to check it.
Status is one of:

- **done**: merged into `beta`, with the PR number.
- **open**: not started.
- **part**: some of it is merged and the rest is named.
- **owner**: only the owner can do it, and the reason is given.

Update a row in the same PR that changes its status, and keep the evidence specific enough to check: a PR number, a file and function, a test, or a production URL.

## Map

| Item | Status | Evidence / what remains |
|---|---|---|
| Street map (OpenStreetMap tiles, place names, pins) from first paint; never the dotted sketch | done | #666: `map_hubs.py` placeholder is a skeleton, the SVG only in `<noscript>`; `tests/test_map_hubs.py::test_the_dotted_sketch_is_only_for_visitors_without_javascript` |
| Filter pane folded by default, like Google Maps | done | #666: `jobmap.js` `sideSet(sidePref === "1" && ...)`; `test_the_filters_panel_starts_folded` |
| Attribution does not cover the phone CTA | done | #666, #612 |
| Filters and refresh hidden for signed-out visitors | done | #607, #610 (signed-out CTA stack) |
| Office pins at real addresses; unresolved roles at every office in the city, country-only roles at every office in the country, specific first | done | #613 to #619 |
| Campus pin coverage, India first, then other countries | part | India done (#619, Geofabrik extract); Overture offices for 36 countries (#616). Remaining: park gazetteer outside India |
| Map free-role counter, blurred roles and a CTA in the pane, no full-map overlay | done | #596 |
| Coastlines that match the real world | done | #663 (Natural Earth 1:50m land grid) |
| Share image (OG PNG) is still the dotted sketch | won't do | deliberate: a zero-dependency PNG cannot composite OpenFreeMap vector tiles; the dotted card is the share design |
| City entry-level maps and an llms.txt line | done | #606, #593 |
| Search Console tracking of map pages (#466) | owner | needs Search Console access, which the session does not have |

## Feed, cards and mobile

| Item | Status | Evidence / what remains |
|---|---|---|
| Free tier: 10 roles a day, an overlay at the end, no leaks across feed, map and swipe | done | #602, #596 |
| No upgrade CTA for paying users | done | slice 1 (task #7) |
| Mobile vertical space, icon view toggle, sort button, filters drawer | done | task #19 |
| Swipe counts, overlays and referrals on a bottom swipe | done | task #22 |
| Navbar box fatigue (friend's feedback) | done | task #22 |
| Notifications mark-read tick, unread dot | done | #579 |
| Detail pane: tighter, resizable, small report, close cross only | done | #596 |
| Discord icon overflow; footer icons, YouTube link, Reddit removed | to verify | `dashboard_template.html` footer; check on a 360 px phone |
| Skeleton loading and a 404 page | done | #587 |
| Signed-in visitors never see a flash of the landing page; no ghost language picker | done | #586 |

## Landing, pricing and copy that must match the code (audit of 13 Dec)

| Item | Status | Evidence / what remains |
|---|---|---|
| Referral reward: coins and up to 25% off, not cash or 50% | done | #652, #656 |
| /bot page states the headless browser with automation masking | done | #653 |
| Blog says more than 13,000 employers | done | #643 |
| Install instructions point at Guaq-AI/employed-plugins | done | #633 |
| PostHog replay only after consent | done | #651 |
| Merged accounts keep their tracker | done | #646 |
| Revoked OAuth tokens stay revoked across restarts | done | #645 |
| Ultimate copy names employees: check the claim against `referral_finder.py` | done | `PLAN_FEATURES` says "Referral contacts at the company"; no claim of named employees |
| /docs résumé-scoring claim against the code | open | |
| Free MCP copy against what the code allows | done | connector copy is conditional on `api_keys.free_trial_active()`; free is otherwise API-less, as `verify` enforces |
| Datasets copy count (six) against `datasets.py` (seven) | done | `b2b_pages.py` says seven; `tests/test_datasets_copy_count.py` pins it to `len(datasets.DATASETS)` |
| Legal pages still carry template text | done | no template placeholders found in `legal_pages.py` (the `ph_phc_` strings are PostHog cookie names) |
| README counts | done | test count and the private edge-node address fixed in `README.md` and `CLAUDE.md` |
| Email-alerts toggle has no effect | done | #673 schedules `email_alerts.py` daily in `ops/edge-node/crontab`; the owner runs the edge-node installer to activate it |
| PPP pricing always says "not eligible" | done | #674 legacy `/api/pricing/ppp` checked `band == "low"`; bands are per country now, so it uses the band's income tier |
| Freshness checked at only 24% of boards | open | `liveness.py` coverage; the other agent owns Workday staleness |
| Root landing revamp with named products | part | proposal in `docs/plan/landing-revamp-2026-12.md`; not built |

## Security (audit of 13 Dec)

| Item | Status | Evidence / what remains |
|---|---|---|
| Revoked API keys count toward the 10-key limit | done | `api_keys.active_key_count`; `tests/test_api_key_limits.py` |
| A suspended organisation's API keys and seats still work | done | `api_keys.verify` and `entitlements_for` refuse `suspended`; `tests/test_api_key_limits.py` |
| Unsalted SHA-256 admin password hash | done | #672 PBKDF2-HMAC-SHA256, 200k rounds, salted |
| Generated admin password written to the log | done | #672 no longer logged (stderr only on a TTY) |
| Dev-only secret fallbacks (`dev-only-apply-secret`) | done | #672 random per-process fallback in `oauth_flow.py`, `apply_tracking.py`, `email_unsubscribe.py` |
| Payout bank details stored in plain text and included in the export email | done | #676 sealed at rest, masked in the export email; owner sets `SECRETS_ENC_KEY` |
| Account deletion leaves the email somewhere | done | #677 `verified_email` cleared in the tombstone |
| Two-device limit not enforced | part | #678 authorize now runs before the device is recorded; the client still ignores `device_authorized` (product decision) |

## Hiring Index and intelligence

| Item | Status | Evidence / what remains |
|---|---|---|
| /index static, cached, rebuilt daily | done | #644, #642, #648 |
| /intel serves hiring intelligence as well as /index | done | #628, #637 |
| Index redesign (live market dashboard) | done | #658, #661 |
| Market and investor resources | part | /intel teaser; investor brief print (#584) |

## Release, CI and operations

| Item | Status | Evidence / what remains |
|---|---|---|
| Automatic versioning and changelog | done | #525, #630 (patch only) |
| Merge PRs as they go green without waiting | done | merge daemon in the session; GitHub auto-merge cannot gate because the Beta ruleset has no required check |
| Cloudflare log persistence | done | #570 |
| Tracker hang | done | #569 |
| Workflow and test audit | part | #629 (hosted unit tests); a full audit is open |

## Monitoring

| Item | Status | Evidence / what remains |
|---|---|---|
| Resolve every Sentry issue | done | all six unresolved issues resolved or ignored with notes; uptime monitor on /healthz (two more need a seat) |
| PostHog: replays, consent, masking, funnels | part | consent #651 |
| Microsoft Clarity | done | loads with GTM only after consent (`_GTM_HEAD`); data review still open |
| Google Analytics | done | loads via GTM `GTM-N7Z3FWL4` only after consent |
| Axiom: monitors for 5xx, snapshot build failures, scrape gaps | done | 3 monitors added: hiring index build, billing webhook, worker killed; 6 existing |

## EvidenceRank and PersonaBench (docs/evidencerank.md)

| Item | Status | Evidence / what remains |
|---|---|---|
| Employer boilerplate in shadow at ingest (#468) | done | #664 |
| One-pass automaton for boilerplate (#468) | open | |
| Boilerplate from shadow to on, after a PersonaBench run | open | needs a PersonaBench result before and after |
| Research-grade method write-up with versioned results | open | `research/`, `docs/personabench.md` |
