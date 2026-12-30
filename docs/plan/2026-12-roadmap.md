---
type: note
title: "2026 12 roadmap"
---

# Roadmap and decisions: December 2026 to March 2027

Written 2026-12-08. This is the single plan that ties together:

- the B2C design brief (claude.ai artifact `ATeQxRBydXCggPqUyPhVdp`: trust fixes T1 to T8, principles, tokens, components, onboarding, five open decisions);
- the map-flow design v2 (artifact `GMjMt6aRqHx7HhTBXGFEhC`: reel to map to "what can I apply for" to Apply to Go Pro);
- [EvidenceRank](../evidencerank.md) phases 0 to 4;
- [PersonaBench](../personabench.md) and its gates;
- the owner's 2026-12-06 brief: a free feed like hiring.cafe; MCP/API from Pro; Pro and Ultimate expansion; profile ingestion from résumé, LinkedIn and GitHub; staleness and cross-board dedup; the "LinkedIn of the future" direction.

**One input is missing.** The Claude Doc `EMjDStyZ5yFmJKduRR15hg` is not shared with the session that wrote this, so nothing here comes from it. When it is readable, check it against the decisions below and amend this file in the same PR as any change it causes.

How to use this file:
- **Each workstream** (W1 to W9) has a GitHub milestone and issues.
- **Each decision** (D1 to D14) has an issue labelled `decision`, with options, a recommendation and the nuances that could change it.
- When a decision is made, record the answer on its issue, close it, and update the table in [section 3](#3-decisions).
- Issue numbers are in [section 6](#6-where-everything-lives).

---

## 1. What we are optimising, in one paragraph

The product promise is **completeness with accuracy**: every live role a person is eligible for, and only those ([mission](../mission.md)). Three loops either reinforce that promise or erode it:

1. **The trust loop.** Tagging (EvidenceRank), measurement (PersonaBench) and liveness keep the feed honest.
2. **The growth loop.** A reel links to a map, the map answers "what can I apply for", then Apply, then sign-in. This turns honesty into word of mouth.
3. **The money loop.** Pro and Ultimate for job seekers; B2B intel for universities, government, investors and markets.

Growth without trust burns the one asset we have. So in every phase below, the trust gates are the definition of done for anything that changes what the feed shows.

## 2. Where we are (verified 2026-12-08)

| area | state |
|---|---|
| Beta channel | `beta` branch deploys to `:8051` (`job_alerts_beta`); promotion to `main` merged (#438). `jobs-beta.guaqai.me` is live (tunnel done) but **public: no Cloudflare Access yet** (see W9). `beta` is not branch-protected. |
| Production | Serves #438 code (`/healthz` and `/api/map/land` 200). The deploy job goes red at `check_image_deps` until the image is rebuilt with `tzdata` (owner action, W9). |
| Design brief phase 1 | T1, T2, T3, T5, T7 and T8 shipped. |
| Feed views | Table (default in `/feed`), cards, map, and swipe on phones. Text listings live in `/jobs`. |
| Public SEO | `/jobs` hubs. `/map` hubs plus share images open as PR #442 (sitemap, IndexNow, footer link). |
| Liveness | Board diff, per-posting sweep, check at the Apply click. Per-probe 45 s cap shipped (#430). |
| Staleness | `retire_unconfirmed_rows.py` built. Production dry run: 4,016 count-aware duplicates, 40,198 orphans without a twin, 4,039 orphans under uncovered employers, 30,500 on failing boards. Nothing applied (D8). |
| EvidenceRank | Phase 0 shipped. Phase 1 partly shipped: zones, cues, negation and modality for education, years and entry; typo rescue. Automaton and boilerplate wiring next. Phases 2 to 4 not started. |
| PersonaBench | 270 personas, gates defined. **Production baseline never run.** Its last offline run had mean recall 0.92 against a 0.98 gate. |

## 3. Decisions

Each row is an issue labelled `decision`. The recommendation is what ships if nobody objects by the date shown.

| # | decision | options | recommendation | by |
|---|---|---|---|---|
| D1 (#443) | Job-board (aggregator) rows in the feed | (a) hide; (b) show, labelled; (c) show only when we hold no direct twin, labelled | **(c)** | 2026-12-15 |
| D2 (#444) | How a match is shown | (a) "meets 4 of 5 of your asks"; (b) % match; (c) both | **(a) now; (b) only after EvidenceRank phase 2 calibration (ECE ≤ 0.03)** | 2026-12-15 |
| D3 (#445) | Landing loudness | (a) one quiet landing; (b) map-first hero for reel traffic (UTM-aware), quiet for organic; (c) loud everywhere | **(b)** | 2026-12-19 |
| D4 (#446) | Is "Get referred" paid? | (a) free; (b) Pro-only; (c) one free request a month, Pro unlimited | **(c)** | 2027-01-12 |
| D5 (#447) | Sign-in providers | (a) LinkedIn and email code now, Google when OAuth is approved; (b) wait for Google | **(a)** | 2026-12-15 |
| D6 (#448) | Where the sign-in gate sits | (a) at Apply (map-flow author's pick); (b) at Save and alerts | **(a), with a kill switch:** move to (b) if fewer than 50% pass the gate over ≥ 400 gate views | 2026-12-19 |
| D7 (#449) | Pro price | (a) ₹199/month; (b) ₹799/month; (c) one Go Pro button, two plans behind it (map-flow author's pick) | **(c), with ₹199 monthly and ₹799 for 6 months shown side by side**; A/B only once traffic gives ≥ 400 checkouts per arm | 2027-01-12 |
| D8 (#450) | Retire unconfirmed rows | (a) apply `orphan_duplicate` (4,016, undo file); (b) also `orphan`/`failing`; (c) wait | **(a) now; (b) only after renamed Workday tenants are re-mapped** (a 200-row probe of failing boards found 95 still open) | owner, now |
| D9 (#451) | Weekly email for free users | (a) none; (b) opt-in weekly digest of new eligible roles; (c) default-on | **(b)**: asked at sign-in, consent stored (DPDP) | 2027-01-05 |
| D10 (#452) | Source-of-truth repository | (a) keep shipping in `resume-cv`; (b) finish the split to `Guaq-AI/employed` first | **(b) before the onboarding rewrite (W5)**. The split script exists; every week of delay adds merge debt | 2026-12-22 |
| D11 (#453) | `/map` default geography | (a) world; (b) visitor's country by Cloudflare `CF-IPCountry` | **(a) for the canonical, crawlable `/map`; reels link `/map/india` directly**; the no-questions app map reads the country header | done in #442 |
| D12 (#454) | Office-level geocoding beyond Bengaluru | (a) city-level everywhere; (b) office-level for the top cities | **Decided 2026-12-22: the most accurate address available**: the employer's stated address, then a mapped building named for it, then a published tech-park tenant list; never a campus without evidence | 2027-02-01 |
| D13 (#455) | MCP/API on the free plan | (a) none; (b) 50 read-only calls a month; (c) unlimited | **(b)**; full API, alerts API and datasets from Pro | 2027-01-12 |
| D14 (#456) | Heavy compute placement | edge node, laptop or hosted runners | **Never the edge node** for LLMs or simulations (no ollama there). Persona simulators and the gold-label annotator run on the laptop (`ops/laptop/drain.py`) or on hosted runners inside the Free-plan budget | done (standing order) |

### Nuances that could flip a recommendation

- **D1.** Aggregator re-posts already count for nothing in public numbers (`LIVE_DIRECT`). Showing them with no direct twin covers employers we cannot read directly (India's graduate employers, see [ingestion](../ingestion.md)). It must never let a re-post outrank the employer's own page.
- **D2.** "Asks met" only works if each ask has a stated, unknown or not-met state. Unknown must read as "not stated", never as "met". This is the same rule as the map cards' "not stated" labels in W1.
- **D3.** Reel traffic arrives on a phone, with no context and a short attention span. Organic search traffic arrives with a query. One loud landing serves the first and hurts the second's bounce rate and Search Console snippet.
- **D4.** Referral payouts exist (`referral_finder.py`, payouts). Charging the job seeker *and* paying the referrer is fine, but the free request keeps the loop visible to free users, who are where future Pro users come from.
- **D6.** The gate at Apply comes at the moment of highest intent, but the employer link is the product's proof of honesty. If the gate feels like a paywall in front of a public posting, trust drops. Track the pass rate per traffic source, not in aggregate.
- **D7.** ₹199 is impulse-priced for students. ₹799 signals a serious tool for experienced hires. Dodo localises prices by Cloudflare country ([billing](../billing.md)), so the INR decision does not have to move USD or EUR prices.
- **D8.** Most orphans sit under renamed Workday tenants (for example `accenture-accenturecareers` was renamed `accenture`). Re-mapping those keeps the roles. Retiring them would delete live roles. The uncovered list (BMO, JPMC, Trane, Harman and others) is a coverage task first.
- **D10.** The `employed` repository's own CLAUDE.md already says it was split on 2026-12. If production still deploys from `resume-cv`, two sources of truth exist. Decide which repository the deploy reads from, then freeze the other.

## 4. Workstreams

### W1. Map growth flow (from map-flow design v2) · milestone M1

**The flow:**
1. A reel says "comment MAP".
2. An automated DM sends a link tagged per reel and per creator.
3. The link opens a map of India with no questions asked.
4. "What can I apply for?" offers three paths: upload a résumé, upload a LinkedIn data export, or answer two questions (work type, experience).
5. The map is filtered to what fits, and anything unknown is labelled "not stated".
6. Company and role cards offer save, share and apply.
7. Free sign-in happens at Apply (LinkedIn or an email code).
8. "Go Pro" is always visible.

**Considerations:**
- **Public layer (shipped in #442).** `/map/<country>[/<city>][/<field>]`, visa and entry-level maps, share images, sitemap, IndexNow, footer link. This is what reels and DMs link to. It is crawlable and costs no SQL per request.
- **App layer (to build).** `/feed?view=map` without sign-in, scoped by `CF-IPCountry` or the link's country. The sheet asks at most two questions.
  - **Résumé path:** reuses `resume_parser` (scored by `scripts/audits/score_resume_corpus.py`).
  - **LinkedIn path:** a data-export ZIP (Positions.csv, Skills.csv, Education.csv). LinkedIn's OIDC sign-in returns only name, email and photo, so it cannot fill a profile.
- **Honesty on the map.** The map only knows offices where postings name a city. Office-level geocoding exists only for Bengaluru (81 of its top 160 employers). Everywhere else a dot is a city, and the UI must say so.
- **Attribution.** The DM link carries `utm_source`, `utm_campaign` (reel) and `utm_content` (creator). PostHog builds a funnel per creator: map view, then sheet, then filtered map, then Apply, then sign-in, then Pro. Never reuse `?ref=` or the referral code.
- **Comment-to-DM automation.** This needs an Instagram professional account and a Meta-approved tool. It is outside this codebase, and the owner sets it up.
- **Creators.** 50 personal outreaches before any 1,000-creator programme. Measure per-creator conversion before paying anyone.
- **Pre-launch testing.** Persona simulators (TinyTroupe, UXAgent, MatrAIx) are cheap, but they run offline on the laptop (D14). Treat them as a smoke test, not evidence.
- **Build order.** Clickable prototype, then the real map, then Go Pro.

**Done when:** a reel link opens the right country map on a phone in under 2 s (LCP), the two-question path yields a filtered map with no leaks (PersonaBench Leak@50 ≤ 0.2% for those personas), and the funnel is visible per creator.

### W2. Search and AI discovery · milestones M1–M2

**Considerations:**
- `/jobs` and `/map` stay complementary. `/jobs` is the listing layer; `/map` is the visual, shareable layer and links to its twin. They must never carry the same list of roles, or they compete for the same query.
- **Next pages:** new-grad and entry-level by city (`/map/<country>/<city>/entry-level`, shipped); a finer land bitmap for country frames (0.5° Natural Earth, `build_land_mask.py`, shipped); hreflang only once pages are translated (today they are English-only, on purpose).
- **IndexNow** submits only from the production database. Bing feeds ChatGPT search and Copilot, so `/llms.txt` should list `/map` and `/jobs` roots.
- **Measure:** Search Console and Bing Webmaster impressions per hub family, `seo_audit.py` clean on every release, and the share-image click-through from DMs (UTM).

### W3. Trust and accuracy · milestone M2

1. **PersonaBench production baseline, first.** No ranking or tagging change ships without it. Run it weekly (600 packets).
   - Gates: Leak@50 ≤ 0.2%, recall ≥ 98%, nDCG@20 ≥ 0.85, inversions ≤ 3, ECE ≤ 0.03.
   - Recall was 0.92 offline. Expect the first production run to fail the recall gate. That is the point: it sets the target list.
2. **EvidenceRank phase 1 finish.** One-pass automaton and boilerplate wiring.
3. **EvidenceRank phase 2.** Gold sets by active learning, a label model, calibration, and top-k plus epistemic type per field. The LLM annotator runs offline only (laptop). Calibrated confidence is the precondition for D2(b).
4. **Phase 3.** GA2M intent ranker on IPS-weighted `apply_events` with interleaving. Needs enough apply events, which needs W1 traffic, so it cannot start before M2 ends.
5. **Phase 4.** JobGraph propagation and a self-healing rule ledger, nightly. Later.
6. **Staleness.** D8; Workday tenant re-mapping (#93); liveness sweep coverage; a `closed` 200-page audit.

### W4. Design system (brief phases 2–4) · milestone M3

**Plan:**
- Weeks 2–3: tokens (restructure slice 6).
- Weeks 3–4: components.
- Each slice passes the golden-master harness (`GOLDEN_STRICT=1`, [restructure](../restructure.md)).

**Considerations:**
- Tokens first, because the map pages, feed and intel share colours and type. `/map` uses the site's `--surface`, `--line` and lime today and will move onto tokens without new values.
- Dark mode is per token, not per page.
- No visual change without a before/after screenshot at 390 and 1280 px.

### W5. Onboarding and profile ingestion · milestone M3

**Plan:**
- Brief phase 5–6 onboarding rewrite.
- Profile = the exact set the feed filters on (every onboarding axis needs a SQL pushdown and a scorer term, [dashboard](../dashboard.md)).

**Sources:**
- résumé (parser exists);
- LinkedIn export;
- GitHub (repos, languages, contributions; career-kb's catalog is the prototype);
- labelled defaults inferred from those (#194);
- experience matching against work history (#49);
- structured history and credentials (#77).

**Considerations:**
- Every inferred field is shown as inferred, and the person can correct it.
- Uploads are personal data: DPDP consent, retention, deletion ([compliance](../compliance/README.md)).
- Never store a raw LinkedIn export beyond parsing.

### W6. Monetisation: Free, Pro, Ultimate · milestone M4

**Tiers:**
- **Free:** the full feed, all views, alerts by email (D9), one referral request a month (D4), 50 API/MCP calls (D13).
- **Pro:**
  - full MCP/API;
  - tailored résumés and cover letters from the profile (career-kb and jobhunt are the prototype);
  - referral outreach with named overlaps (shared school, employer or repository), each contact with a public source;
  - unlimited referral requests;
  - application tracker analytics (#150).
- **Ultimate:**
  - startup and founder matching;
  - funding tracking (rounds, hiring velocity per company, from the intel data);
  - done-with-you application packets;
  - priority liveness on saved roles.

**Considerations:**
- Payments: Dodo, tier-name-only checkout, webhook-only `plan_tier` writes ([billing](../billing.md)).
- Telemetry follow-ups: checkout 502s and involuntary churn (#342).
- Never gate the employer's own Apply link: the posting is public, and our value is finding it and filtering it.

### W7. Community: "the LinkedIn of the future" · milestone M5

**Principles:**
- Profiles are proofs, not claims: verified repositories, papers, shipped work and employer-verified roles.
- The graph is built from real overlaps that a referral needs, not follower counts.

**Alpha scope:**
- public profile pages, opt-in;
- follow a company (exists);
- a referral graph from accepted referrals;
- anonymous hiring-signal posts per company, moderated.

**Considerations:**
- Moderation and abuse: the risk engine, ADR 023.
- Privacy defaults: everything private until published.
- Don't build a feed of posts before the job feed is trusted.

### W8. B2B intel · ongoing

Universities, government, investors and markets workspaces (#335); time series and entity hierarchy (#78); market-os export; datasets. GTM (#227) and fundraising (#228) consume W3's public numbers, so those numbers must stay `LIVE_DIRECT` and honest.

### W9. Platform and operations · milestone M0

**Owner actions** (the session cannot do these; steps are in [section 5](#5-owner-actions-that-cannot-be-done-from-a-session)):
- Cloudflare Access on `jobs-beta.guaqai.me` (the tunnel hostname is done);
- protect `beta`;
- check the runner;
- rebuild the production image for `tzdata`.

**Standing rules:**
- No LLM or simulation work on the edge node (D14).
- Hosted runners stay inside the Free-plan budget (`scripts/hosted_budget.py`).
- Performance epics (#94 to #98) are scheduled after M1, unless the map flow's LCP target fails.

## 5. Owner actions that cannot be done from a session

1. **Cloudflare, beta hostname: done.** `jobs-beta.guaqai.me` resolves and `/healthz` answers 200 (checked 2026-12-08). It is one level below `guaqai.me`, so Universal SSL covers it. Do not rename it to `beta.jobs.guaqai.me`: a second-level subdomain needs Advanced Certificate Manager.
2. **Cloudflare Access in front of beta: still missing.** Today beta serves 200 to anyone. Only `robots.txt` (`Disallow: /`) keeps crawlers out, and a disallowed URL that is linked can still be indexed without its content.
   - Zero Trust → Access → Applications → Add an application → Self-hosted.
   - Application domain `jobs-beta.guaqai.me`, session duration 24 h.
   - Policy: Action Allow, Include → Emails → your addresses (and the team's).
   - Leave `/healthz` behind Access too: the deploy smoke test runs on the edge node against `localhost:8051` and never goes through Cloudflare.
   - Webhooks (Clerk, Dodo) are not configured for beta, so nothing external needs a bypass.
3. **Branch protection for `beta`.**
   - Settings → Branches → Add rule.
   - Pattern `beta`; require status checks: `unit-tests`.
   - Block force pushes.
4. **Runner.**
   - Settings → Actions → Runners: the edge runner must show Idle, not Offline.
   - Repository variable `EDGE_RUNNER_ONLINE=true`.
   - If you changed Actions → General, keep "Allow GitHub Actions to create and approve pull requests" on (`promote-beta.yml` opens the promotion PR). Test it with Actions → Promote beta → Run workflow.
5. **Production image rebuild for `tzdata`** (restarts production for about a minute):
   `cd ~/guaq-ai/employed/scraper/deployment && docker compose build && docker stop job-scraper-dashboard && docker rm job-scraper-dashboard && docker compose --env-file ../.env up -d`
6. **D8.** Approve, or not, `retire-unconfirmed.yml` with `apply=true` and `categories=orphan_duplicate` (4,016 rows; an undo file is written).
7. **Optional.** Clerk development keys for beta in `~/guaq-ai/beta/env/overrides.env`, then `scripts/beta/make_env.sh --force`.

## 6. Where everything lives

- **This file.** Decisions and workstreams. Update it in the same PR as the change it describes.
- **Milestones** M0 to M5 hold the issues in order.
- **Issues** labelled `decision` are D1 to D14; `roadmap` labels every planning issue.
- **GitHub Projects (v2).** The session's GitHub access has no GraphQL, and Projects v2 is GraphQL-only, so no board was created.
  - Create one at github.com → your profile → Projects → New project → Roadmap layout.
  - Add the issues with the filter `repo:buddywhitman/resume-cv label:roadmap`.
  - Group by milestone.
  - Until then, the milestone pages are the roadmap.

### Issue index (created 2026-12-08)

| milestone | issues |
|---|---|
| [M0 Ops unblock](https://github.com/buddywhitman/resume-cv/milestone/1) | #450 (D8), #452 (D10), #456 (D14), #457, #458, #459 |
| [M1 Map growth flow v1](https://github.com/buddywhitman/resume-cv/milestone/2) | #443 (D1), #444 (D2), #445 (D3), #447 (D5), #448 (D6), #451 (D9), #453 (D11), #460, #461, #462, #463, #464, #465, #466 |
| [M2 Trust gates](https://github.com/buddywhitman/resume-cv/milestone/3) | #467, #468, #469, #470, #93 |
| [M3 Design system and onboarding](https://github.com/buddywhitman/resume-cv/milestone/4) | #454 (D12), #471, #472, #473, #194, #77, #49 |
| [M4 Monetisation v2](https://github.com/buddywhitman/resume-cv/milestone/5) | #446 (D4), #449 (D7), #455 (D13), #474, #150, #342 |
| [M5 Community alpha](https://github.com/buddywhitman/resume-cv/milestone/6) | #475 |

Related open work labelled `roadmap` without a milestone: #335 (B2B workspaces), #78 (intel time series), #94 (performance epic), #100 (social and gig ingestion), #151 (marketplace connectors).
