---
type: note
title: "025 a tree not a list and a profile that is actually read"
---

# ADR 025 - A tree, not a list; and a profile that is actually read

Status: accepted
Date: 2026-08-30

## Context

Onboarding asked eleven questions and the feed offered nine filters, and between them they
could not answer the one thing a job seeker needs answered: *show me the roles I can
actually take.*

Three separate failures, all visible in production.

**The vocabulary was too coarse to search on.** `industry_domain` has 18 buckets. That is
the right granularity for a Field chip and the whole index is tagged with it, but it cannot
express what employers actually organise around: Anthropic lists ~10 distinct teams under
"AI", JPMorgan ~10 under finance, Narayana Health ~20 clinical departments, Rockstar ~10
game teams. All of those collapsed into `tech`, `finance`, `life_sciences`, `design_media`.
A seeker looking for perception engineering, or paediatric nursing, or air freight
coordination, had one chip that returned everything and no way to narrow it. Flattening the
alternative - 300 sibling chips - is not a UI anyone can scan.

**Preferences were collected and then ignored.** This has now happened three times in this
codebase, each time in a new place: `industry_domain` was extracted at ingest and thrown
away by the API (ADR 017); `fields` got a scorer bonus but no SQL pushdown, so a finance
user's row budget went to tech; `kinds` got neither, so a user whose only stated preference
was "Internship" saw a Best-match feed topped by a mid-level ML role. The pattern is always
the same shape: a question is added to onboarding, a column is added to store it, and
nothing reads it. The user experiences this as the product ignoring them, which is worse
than never having asked.

**The filters asked the wrong questions.** "Only what I fully qualify for" was a similarity
threshold (`match >= 65`) wearing an eligibility label, and once the scorer stopped
inflating scores it silently emptied the feed. "Where it came from" asked users to reason
about scraper internals. "Match score" asked them to interpret a number they cannot
calibrate. Meanwhile the things that genuinely decide eligibility - can you legally work
there, do you hold the degree, is your cohort the one this posting names - were either not
asked or not applied.

And the paywall was not a paywall: `/api/jobs` returned every matching row and the browser
hid the tail with `list.slice(0, 8)`.

## Decision

### A tree, matched by longest phrase

`taxonomy.py` holds a 226-node category tree, three levels deep, stored per posting as
`jobs.category_path` ("engineering/software/backend"). A parent filter is a SQL prefix
match, so choosing "Engineering" reaches every child **and** the postings that only matched
the parent - the misc roles no subcategory names. Dropping those is how a category filter
quietly loses real jobs, which is the lesson this codebase keeps re-learning.

Matching is n-gram lookup against a dict, not one compiled alternation of ~1,800 keywords.
The alternation is measurably slower on a description and, more importantly, gives no
longest-match guarantee. Longest-phrase-wins-and-consume *is* the disambiguation strategy,
and it resolves the naming traps without a single negative lookahead:

| Title | Resolves to | Because |
|---|---|---|
| `IT Support Engineer` | `engineering/it_support` | "it support" consumes before "support" |
| `Customer Support Associate` | `business/customer/support` | "customer support" consumes first |
| `Solution Architect` | `engineering/software` | phrase on the software node; no "software" in the name |
| `Security Guard` | `trades/security_services` | "security guard" consumes before "security" |

Measured against the live index, this placed 91.4% of postings from the title alone; the
remainder are genuinely unclassifiable without a description ("Internship", "Intern and
Grads") and correctly return `""` rather than a guess.

### Every axis gets both a pushdown and a score

Nothing is collected that is not read. Each onboarding answer has a SQL condition applied
before the row LIMIT *and* a term in `score_job_match()`:

- `categories` → path prefix; scorer ranks exact leaf > inside-a-picked-parent > generic
  parent of the pick > sibling.
- `work_auth` → roles outside authorised countries require an explicit sponsorship
  statement.
- `grad_year`/`grad_month` → new-grad postings hidden beyond an 18-month horizon; a posting
  naming the user's own cohort outranks any generic early-career listing.
- `leadership_track`, `employment_types`, `location_countries`, `cities`, `education` →
  the same treatment.

Two rules govern absence, and they are not the same rule:

- **A saved preference must never exclude on an absent signal.** A posting that states no
  education requirement, no visa position and no cohort is open to everyone, and most
  postings state none of them.
- **An explicitly clicked chip may narrow strictly.** ORing unknowns back into `org_type`
  was tried and made "Startup" and "Large company" both return the entire feed.

### Cascading columns, and questions that branch

One Miller-column component renders all three deep pickers. Opening a card reveals its
children to the right; selection is multi and allowed at any level; a chip row summarises
what is chosen three columns deep. Region cards navigate without being selectable - a
continent is not somewhere you are authorised to work.

The flow branches on stage. A student is asked for a graduation month and year and never
sees a years slider; someone working gets the slider, and the IC-versus-people-manager
question only past three years, because below that it is asking them to guess.

### The band is advisory; Dodo charges by billing country

Two price bands, ₹199/₹799 and $19/$79. Client-side or IP-based detection cannot be made
foolproof - a $3 VPN defeats it - so the split is enforced by Dodo's localized pricing with
`pricing_mode = by_country`, resolved from the billing country of the payment method.
Changing that means holding a card issued in another country.

Our own band decides only what the page *shows*, and is derived from Cloudflare's
`CF-IPCountry` (added by our edge after the connection, so a client cannot set it), with
hosting/VPN networks and unknown countries both resolving to the high band. The old
`/api/pricing/ppp` read `country` off the query string: anyone could ask for Indian pricing
by typing `?country=IN`.

## Consequences

Three production bugs were found by measuring against live rows while building this, each
the same shape - a rank word used as a modifier:

- **`partner`** put 73 rows at `lead_exec` that are ordinary sales jobs ("Partner Sales
  Manager", "Partner Account Manager, DACH", "Cloud Partner Enablement Lead"), and every
  "HR Business Partner" with them.
- **`staff`** made "Staff Nurse" (a base-grade RN) and "Kitchen Staff" senior.
- **`part_time`** was offered as a filter that could never match: the tagger emitted only
  internship / contract / full-time, so six chips - Part time, Apprenticeship, Trainee,
  Fellowship, Postdoc, Volunteer - matched nothing at all.

The first two lived in `hierarchical_tagger.EXP_LEVELS` as well as the new ladder, so the
rule (`strip_non_rank_senses`) has one home and both classifiers call it. Neither is
expressible as a lookbehind (variable width in Python) or as a lookahead qualifier (the
rank sense puts unbounded words before the role noun - "Staff Memory Circuit Design
Engineer"), which is why the non-rank sense is *removed* before matching rather than
excluded during it. Measured: 85 of 8,884 rows change `role_type`, 69 of them these
corrections.

Rank and leadership are now separate passes. One table forced an impossible precedence -
the generic "manager" rule above "senior" made "Senior Product Manager" mid, below it made
"Engineering Manager" an IC. `leadership` deliberately stays *unknown* for Product /
Program / Project / Account Manager: those are normally individual contributors, and
asserting otherwise hides every PM from anyone filtering for IC roles.

Known limits, stated rather than hidden:

- `category_path` is NULL on rows ingested before this. `retag_jobs.py --apply` fills it
  from the title; description-derived placement arrives as each target is re-scraped.
- `org_type` resolves to `unspecified` on backfilled rows - the board-size proxy is only
  available at scrape time - so the Company filter is thin until the next full pass.
- The category tree is Latin-script for now. `industry_domain` keeps its non-English
  vocabulary (ADR 016 era), so a Korean or Portuguese posting still classifies at the
  coarse level; it just may not reach a leaf.
- `discover_campus_boards.py` exists and verifies, but has not been run against production
  yet, so the separate student boards it is meant to find are not in `targets.json`.
