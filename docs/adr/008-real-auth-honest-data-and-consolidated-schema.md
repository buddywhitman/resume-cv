---
type: note
title: "008 real auth honest data and consolidated schema"
---

# ADR 008: Real Session Verification, Honest Metadata, and Consolidated Schema/Classification

## Context
A round of E2E testing (see ADR history and `docs/deployment/`) found the platform's API had no real authentication boundary at all - `/api/jobs`, `/api/user/profile`, and `/api/user/onboarding` trusted a client-supplied `clerk_id` query/body parameter with zero verification, meaning any caller could read or act as any other user just by knowing (or guessing) their id. Separately, `/admin` and `/api/admin/*` had no auth at all - the full registered-user table (emails, plan tiers, suspension status) was reachable by anyone who found the URL. On the product side, several fields shipped to users were either hardcoded constants dressed up as live data (`avg_time_to_fill_days: 4.2`, a promo countdown that reset to a fresh 7 days on every deploy restart) or silently broken defaults (`ENABLE_DEV_BYPASS` defaulted to `true`, meaning `is_pro` was `true` for every user in any deployment that never explicitly overrode it). Two independently-maintained copies of the Postgres schema and of sector/domain classification regexes had already drifted from each other.

## Decisions

1. **Real Clerk session verification, no secret key required** (`security_engine.verify_clerk_session_token`):
   Clerk session tokens are RS256-signed JWTs; verified against Clerk's public JWKS (`CLERK_FRONTEND_API` env var, derived from the publishable key already baked into `dashboard_template.html`) via `PyJWT[crypto]`. `DashboardHandler.resolve_clerk_id()` uses the verified `sub` claim when a valid `Authorization: Bearer` token is present; without one, a claimed identity other than the anonymous `dev_admin` is refused (demoted to anonymous) unless `ENABLE_DEV_BYPASS` is on. `dashboard_template.html`'s `authFetch()` helper attaches `Clerk.session.getToken()` to every identity-sensitive request.

2. **Admin surface requires real auth** (`DashboardHandler.require_admin_auth()`):
   HTTP Basic Auth against `ADMIN_EMAIL`/`ADMIN_PASSWORD`, gating `/admin`, `/api/admin/users`, and `/api/admin/manage-user`. No hardcoded password fallback - an unset `ADMIN_PASSWORD` generates and logs a random one per process start instead of reusing a known committed value. `/api/dev/bypass-pro` (grants `is_pro` to any clerk_id, no verification) now 404s unless `ENABLE_DEV_BYPASS` is on.

3. **`ENABLE_DEV_BYPASS` now defaults to `false`**, not `true`. The old default meant any deployment that never explicitly set this env var silently gave every user `is_pro = true` - not a hardening nitpick, a real monetization bug.

4. **Correction to ADR 007**: the "institutional analytics endpoints" it describes as `/api/admin/competitors` and `/api/admin/tech-investments` were never actually built under those paths - the real implementation is the single `/api/org/hiring-intel` endpoint (behind the B2B Clerk-org switcher, `view-org`), which this ADR extends: `avg_time_to_fill_days` is now a real average of `(last_seen_at - scraped_at)` over roles that actually went inactive in the last 90 days (`null` when there isn't enough closed-posting data yet, never a hardcoded number); `top_in_demand_skills` is a real aggregate over the `tech_stack[]` column; `ats_market_share` joins live `jobs.target_id` counts against `targets.json`'s per-target `ats` field (new `get_target_ats()` in `dashboard.py`). None of these three existed as real computations before this ADR - two were permanently-empty placeholders, one was a hardcoded constant.

5. **`scraper/db_schema.py`**: single source of truth for the `jobs` table (`JOBS_TABLE_SQL` / `JOBS_TABLE_MIGRATIONS_SQL` / `JOBS_INDEXES_SQL` / `JOBS_FULL_SCHEMA_SQL`), imported by both `scraper.py`'s `DB.__init__` and `dashboard.py`'s `init_db_schema()`. These had already drifted - different types/defaults for `education_req`/`clearance_req`/`employment_type`/`tech_stack`/`certifications` between the two copies, with whichever process initialized the table first silently winning the actual column shape.

6. **`hierarchical_tagger.PRIMARY_DOMAINS`** now imports its 8 shared domains from `sector_adapters.DOMAIN_MATCHERS` instead of an independently hand-copied set that had also drifted (`sector_adapters`'s `tech` pattern recognized ASIC/RTL/digital-verification roles this file's copy didn't). `hierarchical_tagger.py` still classifies two domains `sector_adapters.py` deliberately doesn't (`hardware_engineering`, `hr_people` - the dashboard's domain filter UI only offers `sector_adapters.SECTOR_DOMAINS`' 8 buckets), layered on top of the shared ones. `sector_adapters.py`'s own literal duplicate `SENIOR_EXCLUDES` definition (dead code - the second definition silently shadowed the first) was removed.

7. **`skill_syncer.py` actually does what it claimed**: it used to operate on a hardcoded demo list and discard its output. It now queries real `user_preferences.skills`, and persists newly-promoted skills to `scraper/dynamic_skills.json` (mounted as a volume in `docker-compose.yml` so it survives redeploys), which `suitability_scorer.py` loads at import time to extend `SKILL_DICTIONARY`. `fuzzywuzzy` (unmaintained) swapped for `rapidfuzz` (drop-in API, maintained).

8. **`LAUNCH_PROMO_END_TIME`** is now anchored to a fixed calendar date (`LAUNCH_WEEK_START` env var) instead of `time.time()` at process start - the old version reset to a fresh 7-day window on every deploy restart, so the "launch week" promo never actually ended.

9. **Mobile responsive fixes**: the app shell's `.filters`/`.detail` panes had a CSS cascade-order bug - the `@media` overrides meant to collapse them on narrow viewports were placed *before* the base rule they were supposed to override in the source, so (same specificity, source order decides) the base `position: sticky` rule always won regardless of viewport width. The filters sidebar stayed permanently sticky and visually overlaid the job list on mobile. Fixed the ordering, and added an explicit collapse/expand toggle for the filters panel plus a hamburger menu for the top nav on narrow viewports, rather than leaving both permanently expanded and wrapped.

## Consequences
- No user's profile, résumé-matched jobs, or `is_pro` status can be read by another caller just by knowing their `clerk_id`.
- The admin portal is no longer reachable by anyone who finds the URL.
- Every field the org/hiring-intel view and the job feed show is either real scraped/derived data or explicitly absent - no more fabricated placeholders presented as live stats.
- Editing the `jobs` table shape or the shared domain-classification regexes now has one place to change, not two that silently drift.
- The mobile app shell is actually usable - filters no longer cover the job list, and the nav collapses into a hamburger menu instead of overflowing.
