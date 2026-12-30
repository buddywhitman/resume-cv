---
type: note
title: "landing revamp 2026 12"
---

# Root landing page revamp: a platform with named products (proposal, 2026-12-11)

Status: proposal. Several choices below are founder decisions and are marked **[DECISION]**; each should become a numbered decision issue like D1-D14 in [2026-12-roadmap.md](2026-12-roadmap.md). Related open decisions: D3 (#445, landing loudness / map-first hero), D5 (#447, sign-in providers), D6 (#448, where the sign-in gate sits), D7 (#449, Pro price). Nothing here changes copy that states a number: every count on the page keeps coming from `/api/stats/live` (`public_numbers.build()`), because a test forbids hardcoded counts in the template.

## What is wrong today
- The root page speaks to one visitor (a job seeker) and bolts the other audiences on as nav links ("For Employers", "Hiring intel"). A fund, a dean or an agency lands on a consumer page and has to guess where they belong.
- The B2B workspaces have four audiences (`edu`, `gov`, `vc`, `quant`; b2b-personas.md) but no names, so each pitch is "hiring intelligence" again.
- One product name ("Employed by Guaq AI") covers seeker, employer, institution and developer. Standard SaaS platforms (Stripe, Atlassian, HubSpot, Notion) name each product and organise the root page around a product switcher plus one shared proof section.

## Proposed architecture
Root `/` becomes a **platform page**: one headline about the shared data asset, an audience selector, one product card per audience, one proof band, one footer. Each product gets its own landing at a stable path and the workspace deep link already in the app.

| Product (working name, **[DECISION]**) | Audience | Job it is hired for | Path (today's route) | Primary CTA |
|---|---|---|---|---|
| **Employed** | Job seekers (B2C) | Find only the roles I am eligible for, live | `/feed`, `/map` | Find roles for me (sign-in at Apply, D6) |
| **Employed Campus** | Universities, colleges, placement offices (`edu`) | Prove placement and curriculum relevance with market evidence | `/?view=intel` edu persona | Start a 30-day workspace |
| **Employed Policy** | Government, investment-promotion and economic-development bodies (`gov`) | See where employers are expanding and what skills are scarce | intel gov persona | Request a regional brief |
| **Employed Portfolio** | VC, PE, family offices, accelerators (`vc`) | Watch portfolio hiring against competitors, source deals | intel vc persona | Load your portfolio |
| **Employed Signal** | Funds, banks, quants (`quant`) | Same-store hiring series and datasets as alternative data | intel quant persona, `/v1`, datasets | Book a data walkthrough |
| **Employed for Employers** | Talent acquisition (the `/employers` page) | Reach eligible candidates; see rivals' hiring | `/employers` | `[FOUNDER]` |
| **Employed API and MCP** | Developers, agents, ChatGPT/Claude users | Use the same index from code and assistants | `/docs`, `/connectors`, `/mcp` | Get an API key |

Names are working labels chosen to be literal and independent of each other; check trademark and domain availability before use `[TO VERIFY]`. Keep "by Guaq AI" as the endorsement line on every product.

## Root page structure (top to bottom)
1. **Header:** wordmark with "by Guaq AI", product menu (the seven above, grouped "For job seekers", "For institutions", "For investors and markets", "For developers"), Pricing, Docs, Sign in. On phones: wordmark, Sign in, menu (done in #586).
2. **Hero:** one sentence on the asset, from the existing `hero_sentence` i18n key, with a role-selector ("I am looking for work / I run a placement office / I work at a fund ..."). Selecting a role scrolls to the matching product card and remembers the choice (localStorage, per-viewer convenience only). Reel and map traffic keeps its map-first variant (D3).
3. **Proof band:** the live numbers from `/api/stats/live` (boards, live postings, countries), the "verified live on the employer's own page" promise, and the method link. Same band on every product page so the trust story is told once.
4. **Product cards:** each with the one job it is hired for, one screenshot from the real app, one proof line, one CTA. No claim without a live number or a dated source.
5. **How it works:** read employer boards, tag with documented rules, check liveness at Apply. Link to the method page and the compliance pack summary.
6. **Pricing:** B2C ladder for Employed; "Talk to us" for institutions with the Research / Team / Enterprise ranges only if approved for publication **[DECISION]** (pricing-strategy.md says enterprise is never published).
7. **Trust and conduct:** DPDP posture, sub-processors, availability statement only at the level the monitoring actually supports (compliance/README.md).
8. **Footer:** per-product links, legal, blog, status.

## Product landing pages
One shared template (hero, three jobs-to-be-done with a screenshot each, a worked example from live data, the proof band, a pricing/CTA block). Educational and government pages lead with a sample **brief** (the print/PDF export shipped in v1.4.2) because that is the artefact buyers forward. Fund and quant pages lead with the method rules and a dataset sample.

## Delivery plan (small PRs into beta)
1. Platform page shell and role selector behind a `?platform=1` flag, shipped dark.
2. Product cards and proof band wired to `/api/stats/live`.
3. One product landing at a time: Campus, Portfolio, Signal, Policy, Employers, API and MCP.
4. Replace the nav links with the product menu; move the old hero into the Employed (B2C) page.
5. Measure with PostHog funnels (selector choice, CTA clicks per product) and decide the flag flip against D3's data.
Each step keeps the existing tests green, including the no-hardcoded-counts test and `test_landing_i18n_coverage.py` (all new strings need the 16-language keys or an explicit English-only exemption).

## Risks
- Seven names dilute a one-founder company's story; start with four live product pages (Employed, Campus, Portfolio, Signal) and fold the rest into "Platform" until each has a buyer.
- Every product page must be true today: Policy and Employers have the weakest proof, so they ship as "Request a brief" pages, not as full products.
- SEO: the existing public hubs (`/map/...`, `/blogs/...`, `/jobs`) must keep their URLs and canonical tags.
