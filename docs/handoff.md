# Handoff: launch state, verified facts, and open blockers

Written so the next person (or agent) can pick up without re-deriving anything. Every
"verified" line below was checked against production or CI on the date shown.
Last updated 2026-10-05.

## Blockers that need a human

1. **Clerk is on its development instance in production.** The landing page ships
   `pk_test_…` and loads `exciting-blowfish-77.clerk.accounts.dev`. Sign-in works, but it
   is Clerk's dev instance: rate-limited, shows a development banner, and not for real
   users. Fix: create the production instance in the Clerk dashboard, add the DNS records
   it asks for on the custom domain, then set `CLERK_PUBLISHABLE_KEY` (`pk_live_…`),
   `CLERK_FRONTEND_API`, `CLERK_SECRET_KEY` (`sk_live_…`) and the webhook signing secret
   on the edge node. `scraper/env.example` ("TEST → LIVE SWITCH") is the runbook.
2. **Security headers never reach the browser.** `dashboard.py`'s `send_security_headers()`
   sends HSTS, a partial CSP, and Permissions-Policy, but production returns only
   `X-Frame-Options: SAMEORIGIN` (the code says `DENY`) and `Referrer-Policy`. The edge
   (Cloudflare) is overriding or stripping them, or production is running a build that
   predates that function. Check with:
   `curl --ssl-no-revoke -sI https://jobs.guaqai.me/feed | grep -iE "strict-transport|content-security|permissions-policy|x-frame"`
   Fix at the edge: Cloudflare → Rules → Transform Rules → Response headers, or confirm the
   deployed image's commit. Add a full CSP only after a report-only rollout (see below).
3. **npm publish token.** `NPM_TOKEN` must be an **Automation**-type token. A Classic or
   publish-restricted token fails with `EOTP`. The current secret works (`employed-mcp@1.0.1`
   is live). Rotate it on npmjs.com if it is ever shared outside the repo's secrets.

## Verified facts (production and CI, 2026-10-05)

| Area | State | How verified |
|---|---|---|
| Dodo payments | configured, INR | `GET /api/pricing` → `configured: true` |
| PostHog | project key present in the page | `phc_…` in the served HTML |
| Sentry | **not visible from outside** (no browser SDK; server DSN is env-only) | Check the Sentry project for recent events and the `SENTRY_DSN` on the edge node |
| npm `employed-mcp` | 1.0.1 live | `npm view employed-mcp version` |
| Lighthouse (prod, mobile profile) | Perf 69, A11y 96, Best practices 58, SEO 100; LCP 4.2s, TBT 510ms, CLS 0.078; 215 KiB unused JS | `npx lighthouse https://jobs.guaqai.me` |
| robots / sitemap | 200 | `curl` |
| Exposed paths | `/.git/config`, `/.env`, debug routes → 404; `/admin`, `/v1/meta`, `/api/admin/observability` → 401 | `curl` |
| CORS | no `Access-Control-Allow-Origin` for foreign origins | `curl -H "Origin: https://evil.example"` |
| Redis | **not used.** Only comments and a skill-keyword list reference it. Nothing to pentest. | `grep -ri redis scraper` |

## Known traps (each cost real time)

- **E2E tests share one dev_admin profile.** `test_resume_reimport_confirmation_e2e.py`
  walks onboarding and saves preferences, which empties the feed for any test that runs
  after it. Run feed-dependent tests (`test_routing_e2e`) before it. The CI step order in
  `.github/workflows/scraper-ci.yml` encodes this.
- **Local dev_admin profile.** A long-lived local Postgres keeps a narrow profile
  (`categories=['engineering/core_eng/mechanical']`, `cities=['pune']`, `exp 4–6`), so the
  feed shows 0 cards locally and feed-dependent tests fail even though CI passes. To test
  locally, widen the profile (`eligibility_routes=['authorized']`, empty cities/categories,
  null experience) and restore it afterwards.
- **Local Postgres service can be stopped.** Check with
  `Get-Service postgresql-x64-18`; start with `Start-Service postgresql-x64-18`.
- **`--top-h` is a min-height, not a measurement.** Feeding the header's measured height
  back into it grows the header every frame. Publish measured heights under a separate
  variable (`--hdr-h`).
- **Windows curl needs `--ssl-no-revoke`.** Schannel fails revocation checks when the
  revocation server is offline, which reports as `curl 000`.
- **Pushing to `main` cancels the run in flight.** Let CI finish before pushing again, or
  you will read a `cancelled` status as a failure.
- **Background monitors expire.** `Monitor` streams stop after 10–15 minutes; re-arm them.

## Performance: what was tried and what is next

- Done: the 2.7MB hero video now loads after the `load` event, so the preloaded poster
  paints first. Hero fullscreen tests pass. Measure after deploy (the change is not live
  until the next green push to `main`).
- Next, by expected payoff:
  1. Cut unused JavaScript (215 KiB). Lighthouse's "unused-javascript" audit lists the
     files. Likely candidates are the inline app bundle and the third-party tags
     (PostHog, Clerk), which should load after first paint.
  2. Reduce main-thread work (TBT 510ms). Split the large inline scripts; defer
     non-critical init until idle.
  3. Serve the hero poster at its real display size with responsive `srcset`.
  4. Confirm which element is the LCP. Lighthouse's `largest-contentful-paint-element`
     audit came back empty from the CLI, so check it in Chrome DevTools → Performance.

## CSP rollout (do not skip the report-only step)

The app is one document with large inline scripts plus Clerk, PostHog and Google Fonts. A
strict `script-src` breaks sign-in. Roll out in this order:

1. Send `Content-Security-Policy-Report-Only` with a `report-uri`/`report-to` endpoint.
2. Load every page (landing, feed, profile, docs, onboarding, admin) in a real browser and
   collect the violations.
3. Allow each real source (Clerk, PostHog, fonts, the app's own inline scripts by hash or
   nonce) until the report is empty.
4. Switch the header from report-only to enforcing.

## Pentest scope

The read-only pass in this document covers headers, exposed paths, CORS and auth gating.
Not covered, and needs an authorized external tester: authenticated IDOR and privilege tests
(profile, applications, referrals, org portal), payment webhook signature and replay tests,
rate limits on `/api/*`, and the admin login brute-force path. Do not run these against
production without written authorization from the account owner.
