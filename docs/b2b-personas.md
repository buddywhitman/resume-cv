# B2B workspaces for four audiences (spec, 2026-12-02)

The hiring-intelligence workspace (`/app` -> Intelligence, `intelScreen` in
`dashboard_template.html`, data from `/api/intel/*`) was built for one buyer: quants,
hedge funds and banks. This spec adds three more audiences on the same data, and
reorganises the workspace around them. Read `docs/dashboard.md` (Intelligence section)
and `.agent/HANDOFF_B2B_INTEL.md` "Method rules" first: every rule there still holds.

## Audiences and the jobs they hire the product for

| Persona key | Who | Core questions |
|---|---|---|
| `edu` | Universities, colleges, bootcamps, placement/career offices, deans, curriculum committees, skilling missions | What do employers ask of graduates right now, by place, field and degree level? Which skills are rising at entry level (vendor tools like vLLM, and concepts like distributed training)? Where does our syllabus miss demand? Which employers should our placement team call? Which programmes/branches should grow or merge? |
| `gov` | Investment-promotion agencies, SEZ/industrial-park authorities, state IT/industry departments, labour ministries, legislators' research staff, economic-development boards | Which sectors are hiring where, especially experienced professionals? Which foreign employers are expanding in our region, and which are expanding in peer regions but not ours (outreach list)? Where should a sector cluster/SEZ go? What will demand look like next quarter? |
| `vc` | VCs, PE, family offices, angel networks, accelerators, corporate development | How is each portfolio company hiring vs its competitors? Who is breaking out (deal sourcing)? Who is newly hiring for our portfolio's core tech (threat)? Who is shrinking (distress / acquisition target)? Is a vendor in the portfolio gaining mentions in other employers' postings? |
| `quant` | Hedge funds, HFT, IB, equity research, macro | The existing workspace: tickers, same-store series, movers, sectors, visa breaks, datasets, API. |

## Who signs in, inside each audience

Each audience is several roles with different first questions. A workspace view, demo or piece
of copy names the role it is for. Story-level research (what each role needs on screen) is kept
with the business documents in the private `Guaq-AI/guaq` repository
(`ventures/employed/business/user-research/`).

| Audience | Role | First question it should answer |
|---|---|---|
| `edu` | Education group leadership | Demand per field across every campus city and country |
| `edu` | Registrar, planning office | One comparable market pack per institute |
| `edu` | IQAC, accreditation, institutional research | Dated, citable demand evidence |
| `edu` | Dean or institute director | Which specialisations to add or merge |
| `edu` | Head of department, academic director | Where the syllabus misses demand |
| `edu` | Professor or course owner | Which skills this course should add this term |
| `edu` | Placement and careers office | Which employers to call now, with entry-level roles open |
| `edu` | Career counsellor | Roles and skills for one student's field and city |
| `edu` | International office | Which destination employers state visa sponsorship |
| `edu` | Admissions and marketing | What the market asks for, in words that can be published |
| `gov` | Investment promotion agency (head, sector desk, facilitation) | Foreign employers hiring in peer regions but not ours |
| `gov` | Skills mission, labour department, workforce board | In-demand occupations and skills, with a source line |
| `gov` | Industrial park, SEZ and city planners | Which sector cluster the demand supports |
| `gov` | Policy researchers, central banks, think tanks | Series with method and coverage stated |
| `vc` | VC associate or analyst | Private companies ranked by same-store hiring momentum |
| `vc` | Partner | What changed across the portfolio this week |
| `vc` | Platform or talent head | Which portfolio companies are hiring which functions |
| `vc` | PE deal team and operating partner | A target against its peers on size, momentum and seniority |
| `vc` | Family office, LP, corporate development, venture debt | Expansion, freezes and cuts at named companies |
| `quant` | Fundamental analyst, sector PM | Hiring change on the watchlist before earnings |
| `quant` | Quant researcher | Point-in-time panels that survive a backtest |
| `quant` | Data strategist and compliance | Coverage and provenance for every source |
| `quant` | Sell-side and credit analysts | Charts for notes; freezes and cuts at issuers |
| `quant` | Corporate IR and strategy, ESG, Indian PMS and wealth research | Peer hiring compare; location and function shifts; NSE coverage |

## Data principles (non-negotiable, from the mission and the method rules)

- Live-state views read the in-memory `FeedIndex` (`FEED_INDEX.current`, `feed_index.py`),
  never per-click SQL over `jobs`. Trend views read `company_daily` (same-store chained,
  `intel.series`) or the weekly flow aggregate below. Every answer is cached by its
  normalised query (`intel_cached`).
- First-seen is not posted-on. A posting's `scraped_at` is when we first saw it. Weeks in
  which a board was new to us are excluded from flow counts (new-board rule) so coverage
  growth is never read as hiring growth.
- Sourced and inferred are never mixed. HQ country from `company_entities.country` is
  `sourced`; the country holding most of an employer's postings is `home_inferred` and
  always labelled as such. Stated visa only in trend views.
- Forecasts are labelled forecasts with intervals and the method name; never shown
  without the history they extrapolate.
- Aggregator rows (`is_aggregator`) are excluded from every employer-level view.

## Backend: `scraper/labour_market.py` + `/api/intel/lm_*`

One module. It derives per-row analytic codes from the current FeedIndex once per index
build (cached on `(id(ix), ix.loaded_at)`), joins employer attributes from
`company_entities` (refreshed hourly), and answers group-by queries with numpy.

### Derived per-row dimensions

| dim | source | values |
|---|---|---|
| `country` | `scope` | location_scope codes (`us`, `india`, `uk`, ...) |
| `city` | `loc` -> `city_resolver.label` (memoised per loc code) | lowercase city |
| `state` | (`loc`, `scope`) -> `state_regions.state_of` | `in-ka`, `us-tx`; India and the US only |
| `function` | `cat_root` | top-level taxonomy root |
| `category` | `cat` first two path segments | `engineering/software` |
| `seniority` | `rt` | role_type ladder |
| `education` | `edu` | education_req |
| `yoe` | `yoe` | `unknown`, `0-1`, `2-4`, `5-9`, `10+` |
| `level` | derived | `entry` (internship/new_grad/junior, or yoe 0-1 and not senior/lead), `experienced` (senior/lead_exec or yoe >= 5), `mid` |
| `arrangement` | `arr` | onsite/hybrid/remote |
| `skill` | skills CSR | tech_stack entries |
| `company` | `company` | employer |
| `sector`, `industry`, `ticker`, `cap_band`, `employee_band`, `funding_stage`, `hq` (sourced country), `home` (inferred), `listed` (`listed`/`private`/`unknown`) | `company_entities` by raw company | |

### Common filter params (all endpoints)

Comma lists, OR within a param, AND across params: `country`, `city`, `function`,
`category`, `seniority`, `education`, `yoe`, `level` (`entry|experienced|mid|all`),
`arrangement`, `skill` (any of), `entity` (existing T:/P:/S:/I:/F:/C: keys via
`intel.resolve_entity`), `sector`, `funding_stage`, `listed`, `hq`, `exclude_aggregators`
(default 1). Unknown values are ignored, not errors.

### Endpoints (all GET `/api/intel/<name>`, mirrored at `/v1/intel/<name>`)

| name | params beyond filters | returns |
|---|---|---|
| `lm_meta` | none | dimension vocabularies with counts (for pickers), programme presets, concept presets, index `as_of` |
| `lm_breakdown` | `by=dim[,dim2]`, `limit` | `{total, rows:[{key|keys, roles, share, new_30d, entry_share, experienced_share, visa_yes_share, employers}]}`; 2 dims = pivot for heatmaps |
| `lm_skills` | `limit`, `focus=<skill>` | ranked skills `{skill, roles, share, new_30d, growth_4w, entry_share, employers, top_companies}`; with `focus`: `cooccur` list (lift) |
| `lm_concepts` | `c=Name:kw1|kw2;Name2:kw3` (or preset ids) | per concept: roles, share, entry/mid/experienced split, top countries, top employers, top co-skills, weekly flow series |
| `lm_curriculum` | `taught=skill1,skill2` or `programme=<preset>` | coverage (share of filtered postings asking >=1 taught skill), demand-weighted coverage, `missing` (top demanded not taught), `low_demand` (taught, little demand), per-skill table |
| `lm_employers` | `sort=roles|new_30d|entry|growth`, `limit` | employers with roles, new_30d, entry roles, experienced roles, functions, cities, sector, hq/home (labelled), ticker, funding_stage, size bands |
| `lm_flow` | `city`, `by=<dim>` optional, `keys`, `weeks` (<=26), `forecast=8` | weekly first-seen counts (new-board weeks excluded), optional Holt damped-trend forecast with 80% interval, `method` text |
| `lm_region` | region via `country`/`city` | scorecard: roles, entry/experienced share, function + sector mix, top employers, top skills, foreign-employer share (sourced and inferred separately), new entrants (employers first appearing in the region in the panel within 90 days), salary medians where stated (by currency/period, with n) |
| `lm_regions` | `regions=country:india,city:bengaluru,...` | scorecards side by side |
| `lm_fdi` | region + optional `sector`/`function` | `foreign` employers in region ranked, `entrants`, `prospects` (employers hiring >= N in peer regions/sector but 0 in this region, ranked by size and growth) |
| `lm_clusters` | `candidates=country|state|city`, `within=<country>`, weights `w_demand,w_growth,w_experienced,w_competition,w_balance` | per-region metrics + composite score (min-max normalised, weights shown) |
| `lm_portfolio` | `companies=` names or entity keys (<=50) | per company: roles, 30d/90d same-store change (company_daily), function mix, exec share, countries, new cities 30d, top skills, rank vs peers |
| `lm_changes` | `companies=`, `days` | dated events at those companies from the `company_events` table (`company_events.py`, daily), movers, and how many were read |
| `lm_company` | `company=`, `postings=` | one company's record, and the postings behind each of its numbers (`lm_company.py`) |
| `lm_peers` | `company=`, optional `peers=` | benchmark table, auto peers from `signals.talent_competitors` + same sector/stage |
| `lm_screener` | `listed` (default no listing on record), `min_roles`, `sort`, `q` | unlisted employers ranked by 30d same-store growth, how many could not be ranked and why, and any employer by name |
| `lm_market_map` | `kw=` skills/concept keywords | companies hiring for the theme: matching roles, focus (share of their roles), growth, listing/stage |
| `lm_programmes` `lm_programme` `lm_programme_compare` `lm_unit` `lm_unit_compare` `lm_match` `lm_skill_groups` | see [b2b-personas-api.md](b2b-personas-api.md#universities-workspace-labour_market_edupy-programmespy-syllabus_parserpy) | the universities workspace: generic programme taxonomy, per-programme and per-unit demand, how custom skills are matched |
| `lm_radar` | `kw=` + `companies=` (portfolio) | `entrants` (matching roles now, none in the 60 days before the 30-day window, closed roles included), `contracting` (same-store down >= 30% over 30d on base >= 20), `overlap` (competitors hiring for the portfolio's top skills) |

## Frontend: persona workspaces inside `intelScreen`

- Header: persona switcher (Universities, Government, Investors, Markets), global
  filter chips that persist per persona, "Take the tour" button, help.
- First visit (no `persona` in settings): onboarding wizard - pick persona, then 2-3
  persona questions (edu: region + programmes; gov: home region + priority sectors; vc:
  portfolio companies + thesis keywords; quant: tickers) - saved to `/api/intel/settings`.
- Interactive tour per persona: lightweight overlay engine (steps: selector, title, text),
  keyboard accessible, re-runnable, completion stored in settings `tours_done`.
- Each persona has its own grouped nav; shared tools (Role explorer, Geography, Data &
  API, Settings) appear in every persona under "Tools". Markets keeps today's tabs.
- Every table: sort, CSV export, empty and error states, "how this is measured" note.
  Dark mode via existing CSS variables; responsive down to 360 px.

Settings keys added (validated in `intel.clean_settings`): `persona`
(`edu|gov|vc|quant`), `persona_prefs` (object per persona: regions, programmes, sectors,
portfolio, thesis keywords, outreach list), `tours_done` (list), `taught_skills` (list),
`concepts` (list of `{name, keywords}`).

## Delivery

- `/v1/intel/lm_*` for API keys (a tier's history cap, if it has one, applies to any `days`/`weeks`; no tier has one today).
- Each `lm_*` view is its own MCP tool (`guaq_mcp._INTEL`).
- Marketing: `/hiring-intelligence` gets a section per audience, plus
  `/hiring-intelligence/universities`, `/government`, `/investors`, `/markets` pages.
- Test accounts: one org per persona on prod (`e2e-edu`, `e2e-gov`, `e2e-vc`,
  `e2e-quant`), created by the owner-approved session on 2026-12-02.

## Audience tagging, enforcement and help (2026-12-07)

An organisation is tagged with one audience by staff. A seat sees that audience's workspace
only. Written from the code in `scraper/audience_access.py`, `organizations.py`, `help_pages.py`
and `help_content.py`; the tests are `tests/test_audience_access.py` and `tests/test_help_pages.py`.

**Tag.** `organizations.audience` is `university`, `government`, `private_markets`,
`public_markets` or NULL (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS` in `organizations.SCHEMA_SQL`).
Staff set it in the ops console (Organisations: a select on create, a select and Set button per
org, and a red NO AUDIENCE warning when it is empty). `POST /api/admin/orgs {action: "audience"}`
changes it; clearing asks for confirmation. `organizations.AUDIENCE_PERSONA` maps it to the
workspace pill (`edu`, `gov`, `vc`, `quant`).

**One rule for every sign-in route.** Registered email, domain match and SSO all end in an
`organization_members` row (`_membership_upserted`), so the audience is read from the org, not from
how the person arrived. `membership_for` and `api_keys.entitlements_for` both return it.

**Enforcement is on the server, by URL.** `audience_access.decide(ctx, endpoint)` is the single
decision. Every `/api/intel/<name>` and `/v1/intel/<name>` name sits in exactly one set: shared
(`SHARED`: settings, data, roles, geography, visa, news and the other tools) or one audience's
(`BY_AUDIENCE`). A test fails when a new endpoint is not classified.

| Caller | Result |
|---|---|
| Staff (admin, analyst) and the dev bypass | everything, plus `/?view=intel` |
| Seat, endpoint of its audience or shared | allowed |
| Seat, another audience's endpoint | 403 `audience_forbidden` |
| Seat, org has no audience | 403 `workspace_pending` (only `settings` answers, so the page can say so) |

The legacy `/api/org/hiring-intel` is allowed for staff and `public_markets` seats. The `/v1` index
lists only the caller's endpoints. The browser is presentation: `IA.locked` pins the pill, drops a
deep link into another audience's tab and shows "Your workspace is being set up" for an untagged org.

**Roll-out.** Orgs that existed before the column have NULL and show the set-up state until tagged.
Run `scripts/maintenance/backfill_org_audience.py` (dry run) to get a proposal from members' saved
workspace choice, then tag in the console. It never overwrites a tag and skips split orgs.

**Help.** Public pages `/help`, `/help/basics`, `/help/universities`, `/help/government`,
`/help/investors`, `/help/markets` (`help_pages.py`, content in `help_content.py`; in the sitemap and
`llms.txt`; HowTo and FAQ JSON-LD). Signed in, `/help/center.js` adds a Help menu (tour, guide,
reset tips), a first-run tip card per tab (`localStorage guaq.help.seen.<tab>`), a "?" on each card
(measures, source, caveat) and next-step text in empty states. `GET /api/help` returns the caller's
own audience help only; staff pick with `?persona=`. `help_content.RECHECK` lists what to re-read
when a screen is renamed (the universities tab, investor pickers and responsive layout have merged).
A new tab or card needs an entry in `help_content.TABS`, `TAB_HELP` and `CARD_HELP`; a test enforces it.

## Endpoint index by audience (2026-12-09)

Every name below is `GET /api/intel/<name>` on the web and `GET /v1/intel/<name>` over a key or its `intel_*` MCP tool. The groups are `audience_access.SHARED` and `audience_access.BY_AUDIENCE`; `tests/test_b2b_docs_sync.py` fails when an endpoint is missing from this page. Web-only (session, not on `/v1`): `POST /api/intel/syllabus/parse`, `POST /api/intel/coverage-request` (name, website or domain), `POST /api/intel/coverage-status` (request stage), and the POST form of `lm_portfolio`, `lm_resolve`, `lm_portfolio_skills`, `lm_radar` and `lm_changes` for long lists. Detail per `lm_*` endpoint: [b2b-personas-api.md](b2b-personas-api.md).

**Shared (every audience)**

| Endpoint | What it returns |
|---|---|
| `company` | One employer's profile, talent competitors and posting flow |
| `entity` | Resolve one key to its employers |
| `facets` | Counts of live postings by facet for the same filters |
| `flow` | Weekly opened/closed postings |
| `geography` | Where an entity or the market hires |
| `lm_breakdown` | Live roles grouped by one or two dimensions (pivot) |
| `lm_concept_check` | Live preview of one custom concept: count, how it is matched (fields, rule, patterns), a count per keyword, ... |
| `lm_concepts` | Concept demand (skills or title phrases): c=Name:kw1|kw2;preset_id |
| `lm_employers` | Employers ranked by roles, new_30d, entry roles or same-store growth; sourced hq and inferred home labelled ... |
| `lm_flow` | Weekly first-seen postings (new boards excluded) with an optional Holt damped-trend forecast and 80% interval |
| `lm_match` | How custom skills or concept keywords are matched, before saving: terms=a,b |
| `lm_meta` | Vocabularies with live counts, concept and programme presets, limits |
| `lm_resolve` | Resolve a pasted list of company names to our employers with a status per name (matched, suggested, ... |
| `lm_search` | Typeahead over every employer, city, country, skill and sector in the live index, with aliases (Bangalore = ... |
| `lm_roles` | The postings behind any number: the same query narrowed by pick=dim:value |
| `lm_skill_groups` | Every tracked skill grouped by taxonomy area with live roles, entry share, growth and new roles |
| `lm_skill_tree` | Skills grouped by taxonomy skill area with live counts, new_30d and share |
| `lm_skills` | Ranked skills with share, new_30d, 4-week growth, top employers; focus=<skill> adds co-occurrence |
| `news` | Workforce news for an entity |
| `overview` | Market overview and panel health |
| `roles` | Live postings behind any view (filters as /v1/jobs), entity |
| `sectors` | Every group at level=sector|industry|cap_band|employee_band|funding_stage with open roles, same-store change ... |
| `skill_trends` | Emerging, declining and new skills by share of all mentions, same-store; with category=<vendor category>, ... |
| `skills` | Skill share-of-mentions momentum |
| `technologies` | Technology adoption across employers |
| `vendors` | Vendor share within a category |
| `visa` | Stated visa sponsorship share (stated only, never inferred) |
| `visa_breaks` | Structural breaks in the stated sponsorship share, same-store, per country (country=* for the market): break ... |
| `visa_series` | Stated sponsorship share over time |

**`university` only**

| Endpoint | What it returns |
|---|---|
| `lm_curriculum` | Syllabus coverage against demand: taught=a,b or programme=<preset> |
| `lm_programme` | Demand for one programme's graduates: entry roles, education stated, internship mix, countries, cities, ... |
| `lm_programme_compare` | Programmes side by side under the same filters |
| `lm_programmes` | Tiered programme catalogue (level > discipline > programme > specialisation), a reviewed generic taxonomy on ... |
| `lm_unit` | Market-side demand for a unit you define (campus, school or department): unit=Label~city1+city2~prog1+prog2 ... |
| `lm_unit_compare` | Units, campuses or peers side by side and programme by programme, from market data only |

**`government` only**

| Endpoint | What it returns |
|---|---|
| `lm_clusters` | Rank countries, states or cities for a sector cluster |
| `lm_coverage` | What a region's figures rest on, with a grade (`labour_market_gov.py`, which also measures the regional change, arrivals and employers gone quiet from `company_daily`) |
| `lm_fdi` | Foreign employers in a region, entrants and prospects hiring in peer regions but not here |
| `lm_region` | Scorecard for a region (country= and/or city=): mix, employers, skills, foreign share, new entrants, salary ... |
| `lm_regions` | Scorecards side by side |

**`private_markets` only**

| Endpoint | What it returns |
|---|---|
| `lm_changes` | What changed in a list of companies: dated events with before and after numbers and confidence, movers, companies read |
| `lm_company` | One company's record: match, open roles, same-store change, daily line with gaps, dated events, stuck and reposted roles, peers, and the postings behind each number |
| `lm_market_map` | Employers hiring for a theme |
| `lm_peers` | One company against talent-overlap and same-sector peers |
| `lm_portfolio` | Hiring profile of up to 500 companies, paged: roles, same-store 30/90 day change (null with growth_flag / ... |
| `lm_portfolio_skills` | What a portfolio asks for: skills with lift against the market, vendor/tool mentions, thesis keyword mentions ... |
| `lm_radar` | Theme entrants, contracting employers and competitors hiring for the portfolio's skills |
| `lm_screener` | Private employers ranked by same-store growth |

**`public_markets` only**

| Endpoint | What it returns |
|---|---|
| `compare` | Up to eight entities on one axis, with their function mix |
| `earnings` | Hiring before each earnings report, next to the price reaction |
| `lifecycle` | Days open, same-day closes, repost rate |
| `signals` | Change over 7, 28 and 90 days on the same employers, `z_7d` once 12 weeks that do not overlap exist, and dated events (surge, fall, mass_removal, freeze, new_geography, leadership_hiring) with q and basis; `entity` required. Changes across a change of ours are blank and say why |
| `screener` | Every ticker's change over 7 days and N days with before and after counts, the reason a change is withheld, and z and q from a test over all listed names; percentiles need a group of 8. `days`, `min_roles`, `sector`, `country`, `index` (exact tag, e.g. `Nifty 50`), `sort`, `limit` |
| `brief` | One week (or 28 or 90 days) for up to 50 names: four numbers, a row per name with unusual ones first, `not_measured` with a reason each, dated events, reports due in 45 days, headlines already held, and `quiet` |
| `brief_roles` | The postings behind one row: `state` opened, closed or open over the same two reads as the change, with first seen, last seen, reason and link, the reads by day, and `tie`, the sentence that adds them up |
| `name` | One name in full: same-store line with the state of each day's read, sector median, our own dated changes, events, report dates, mix of functions, places and skills, growth against replacement (our proxy, with its rule and both counts), and the employers and boards behind the ticker |
| `evidence` | Read quality by day, our own changes, coverage by index, datasets with the first day each was known, every price test run, and provenance statements with the setting or test each rests on |
| `check_names` | A verdict for each of up to 1,000 pasted names: read completely, partly read, no board, not listed, ambiguous |
| `movers` | Largest same-store changes |
| `signals` | Per ticker: change, dated events that survived the week's test, and how the mix moved (hiring signals, not price predictions) |
| `series` | Daily same-store index for an entity, a dimension or the market |
| `tickers` | Every ticker we map, with open roles and same-store change |


## Status (2026-12-03)

- Shipped: PR #337 (workspaces, `labour_market.py`, wizard, tours, audience pages) and
  PR #339 (fixes from prod testing: deep links, level shares, screener default, tour
  placement over the consent banner, persona pills, Clerk listener ejecting analysts,
  forecast fitted on pre-coverage weeks, tagger vocabulary jumps read as growth).
- Prod-tested with the four `e2e-*` seats (Clerk sign-in tokens, never passwords) at
  1280 px and 375 px: every tab loads, no horizontal overflow, no console errors apart
  from the trial earnings gate (403 by design).
- PR #343: every view uses the newest *measured* panel day (the morning backstop row is
  unmeasured), and a trial's plan-gated card explains the plan instead of offering Retry.
- `persona_prefs` level/education are saved server-side (localStorage is only a cache).
- `lm_flow` filters and splits by city (UI: Government forecast and compare).
- Refused employer growth shows its reason on every view and CSV (`iaGrowthCols`).
- Visa breaks overlay coverage events (`intel.market_coverage_events`): each row's `coverage`
  says whether the break is within 2 days of a day with unusually many newly read boards,
  overnight board steps or a re-tag (checked on prod 2026-12-03: 10-23, 11-05..07, 11-16
  and 11-19 all coincide).

## Private vs public markets, pickers and portfolio mode (2026-12)

- Persona keys are unchanged (`vc`, `quant`, URLs `/hiring-intelligence/investors|markets`), the labels changed: `vc` is
  "Private markets" (VC, PE, angels, accelerators, family offices, corporate development) and `quant` is "Public
  markets" (funds, quant, research, IB).
- Every picker is a combobox (ARIA listbox, arrow keys, Enter, Esc). Choosing an option applies it at once; there are no
  Add buttons. Suggestions come from `lm_search` (in memory, any employer of any size, any city or country).
- Portfolio mode (`vc_home`): paste or upload any number of companies (up to 500 per call, paged). Each name gets a
  status: `matched`, `suggested` (spelling, needs a click to accept), `ambiguous`, `no_open_roles`, `not_covered`.
  "Request coverage" records the name in `coverage_requests` (admin: `GET /api/admin/coverage-requests`).
- Aggregates cover the whole portfolio: same-store trend, new roles, levels, functions, locations, skills with lift,
  vendor mentions, JD mention trends (description coverage is partial and always stated), competitors of any size.
- Concepts: every concept states how it matches (title/skill/description patterns), previews its live count with
  sample postings, and when thin or zero it says so and offers a broader parent (`lm_concept_check`). Skills are
  browsable by taxonomy category (`lm_skill_tree`). The weekly first-seen series is built from matched live roles, so
  it is never empty when roles exist.
- Region scorecard shows the full live region count, then the filters applied and how many roles they excluded.
  (Bangalore ~6k: the previous card applied the active filters silently; the unfiltered city count is now shown.)

Audit of the shipped workspace (every tab, both viewports, axe-core) and the recommendations it led to: `b2b-intel-audit-2026-12-07.md` (private, `Guaq-AI/guaq`, `ventures/employed/business/`).

## Coverage requests act, competitors of any size (2026-12)

- A request is worked, not just listed. `scraper/coverage_worker.py` runs on the edge node's daily maintenance tick
  and moves each request through `queued -> searching -> found_board -> live` (or `no_board`, retried weekly). The
  requester sees the stage in the portfolio board ("Coverage requests": `POST /api/intel/coverage-status`).
- Input can be a name, a website or a domain (`acme.io`, `https://www.acme.io/careers`, a CSV column named website).
  A domain is read on the employer's own pages for a link to an ATS we read (`discover_site_boards.read_seed`: robots.txt,
  2 s gaps, EmployedBot UA), the board must answer with live roles, then it is added to `targets.json` by text edit
  (`scripts/coverage/apply_resolved.apply_items`, which re-verifies). A name alone only produces a candidate in the
  status detail, never a write: a slug on a shared ATS host is not proof the board is theirs.
- Competitors are size-normalised (`labour_market.similar_employers`): shared skill-city pairs divided by sqrt(candidate
  roles), x1.5 for the same sector, peers within 10x of the company's own live roles first. A 30-role startup gets
  3-300-role peers; `size_ratio` is on each peer.
- Role explorer Employer, City and Skill are `lm_search` comboboxes; phone tables get a sort control.
## Universities workspace (2026-12-07)

Product rule: nothing in the UI, code defaults, seeds or fixtures names an institution. A university uploads its brochures, course plans and syllabi (PDF, DOCX, TXT) or picks
programmes from a generic taxonomy (level, discipline, programme, specialisation); its own campuses, schools and cities are defined by the user.

Five tabs: **Overview** (`edu_home`: every programme as a point and a row, two to four compared as weekly lines, from one `lm_unit` call),
**Programmes** (`edu_insights`: the portfolio, or one programme opened), **Curriculum** (`edu_curriculum`: role-level coverage, what to add first and
to which course, a draft list until saved, the Board of Studies note), **Employers** (`edu_outreach`: the shared placement list, `edu_employers.py`) and
**Reports** (`edu_report`: printable market demand report; CSV of every figure with basis and date under suggested NAAC / NIRF evidence slots, not an official mapping).
The programme is a filter (`f.prog=<saved id>@<catalogue id>`) kept in the address and across tabs; someone who has not saved it opens the
catalogue's reading. Pages under a tab, opened from its More row or an old link: My programmes (`edu_catalogue`; one list per organisation with versions, proposals and departments, `edu_shared.py`), Compare campuses and peers (`edu_compare`),
Degree and place tables (`edu_programmes`) under Programmes; Skill demand (`edu_skills`) and Compare concepts (`edu_concepts`) under Curriculum
(`IA_PERSONAS.edu.sub`). `persona_prefs.edu.desk` (leadership, dean, hod, faculty, placement) picks the tab that opens first. The left strip is the same for
every audience, so scopes there wait for shared units.

Rules specific to this workspace: thin programmes widen in labelled steps with the count at each step; stated and inferred stay apart (pay and visa are stated only; batches are a floor);
peers are compared on market demand only; every list is dense or says exactly why it is empty and what to do; secondary controls sit behind a Filters button below 700 px; cards are native
`<details>` (`iaCollapseCard`, `iaCollapsible`), tables collapse into labelled rows on phones (`iaTableCards`); dropdowns act the moment a value is chosen (the one shared picker: `iaCombo` for a single choice, `iaChipField` for chips; local option lists or remote `lm_search` kinds, strict or free).

## `/intel` as the data-engine front door (2026-12-22)

`/intel` is the link for decks, cold email and accelerator forms; `/` stays the job-seeker page.
The hero leads with the panel (`b2b_pages._hero`): boards read daily, CTAs to `/index` and a
hiring-diff request, and a "Looking for a job?" link back to `/`. Under it a live strip
(`_telemetry`) shows the Hiring Index and its 30-day change, live roles, roles first seen in the
last 24 hours (`public_numbers.build_b2b` `new_24h`, optional: the tile is left out when the read
failed) and the three largest 30-day product share moves with 50+ mentions (`b2b_pages.movers`,
from the same index snapshot `/index` serves; no snapshot, no index tiles). Then the four team
doors, a three-step "why the data company runs a job board" block (`_flywheel`), and the rest of
the page as before. Category names read through `vendors.category_label`. Tests:
`tests/test_b2b_front_door.py`.

## New adopters (GTM triggers): `/intel/adopters/<tool>` and `/api/admin/adopters.csv` (2026-12-22)

"Who just started hiring for Snowflake?" is the trigger outbound sales buys from intent vendors; a
role that names a tool is budget already spent on it. `adopters.compute_all(conn)`
reads `company_daily.by_skill` (the jobs' `tech_stack` tags, the same keys as `vendors.VENDOR_DEFS`):
employers whose live roles name the tool on the latest observed day and named it on no day in the
`LOOKBACK` (60) days up to the start of the `DAYS` (14) window. Same-store: the employer must be
observed at the start of the window too, and boards added inside it (`intel._new_board_companies`)
are left out. A tool the tagger learned inside the window returns a note, not a list. `first_seen`
is the first day inside the window the tool appears.

- `/intel/adopters` lists every tool by category; `/intel/adopters/<tool>` shows the top
  `PUBLIC_ROWS` (5) employers by name and the rest as unnamed rows (the names are not in the HTML),
  with a mailto for the full list. In the sitemap; a tool page with no employer to list (or a note) is
  served `noindex`.
- Requests never scan the panel. `adopters.refresh()` computes every tool in one pass (one query per
  snapshot day, 30 s timeout each) and stores it in `adopters_cache`; a background thread runs it at
  dashboard start and when a request finds the stored copy older than `TTL_S` (1 h), and it does the
  work only when the panel has a newer observed day. A failed read serves the last good result; with
  none yet the page is a 503 with `Retry-After`, never a 404.
- `/intel/adopters` shows the sales film when `demo_store/saas/teaser.mp4` exists (docs/demo-videos.md).
- `GET /api/admin/adopters.csv?tool=<slug>&country=<scope>` (admin): every row, CSV, from the same stored result.

Tests: `tests/test_adopters.py`. The SQL was exercised on Postgres with scratch `company_daily` rows
(long-time user, never-user, new adopter, new adopter in another country, new board): only the two
new adopters come back, with the right first-seen days.

## Shareable briefs: `/brief/vc/<slug>`, `/brief/uni/<slug>` and `/brief/gov/<slug>` (2026-12-20, gov 2026-12-25)

One printable page to send a partner or a placement head before a call (`scraper/briefs.py`).
A brief is a stored question, not a stored answer: the `briefs` row keeps the title and which
employers or programme it covers, and the page reads the cached intel endpoints every time it is
opened, so a link sent on Monday shows Friday's numbers on Friday.

- **VC** (`kind=vc`): portfolio companies and peers (8 at most). Per company: open roles,
  same-store index change over 30 and 60 days (`compare`), repost rate, median days open and
  share open longer than 60 days (`lifecycle`), and skills newly named in its postings
  (`skill_trends` scoped to the company). Up to three one-line headlines on top.
- **Uni** (`kind=uni`): a programme preset (`labour_market.PROGRAMMES`), target countries and
  optional recruiters. Entry-level roles open, syllabus coverage (`lm_curriculum` with
  `level=entry`), the fastest-growing untaught skills (five open roles or more), taught skills
  with almost no demand, stated-sponsorship breaks at p <= 0.10 (`visa_breaks`), and each
  recruiter's entry-level openings.
- **Gov** (`kind=gov`): one region (any `country:`/`state:`/`city:` ids taken together), up to three peers, optional
  sector and level. One A4 page upright: four numbers, weekly line against peers, up to five changes with before and
  after, employers hiring in the peers and not seen here, the base line and the method. Sentences are templates over
  checked figures; below a usable base there is no share, change or line. **Freeze** writes a second row holding the
  figures (`briefs.snapshot`) with their date: that page never reads the index again and links to the live one.
  Analysts and admins of a government organisation make, freeze and revoke their own from the Region scorecard
  (`POST /api/intel/brief`, `action=list|create|freeze|revoke`); a viewer can list and open; another organisation's
  brief answers 404, as does a revoked link.
- Unlisted, not secret: the slug ends in 8 random hex characters, the page sends
  `X-Robots-Tag: noindex` and a robots meta, and it shows only market data seat holders already
  see. Views are counted on the row.
- Make one with `POST /api/admin/briefs` (admin session; body as `briefs.normalise`) or
  `python briefs.py vc --title "Fund" --portfolio "A,B" --peers "C"` /
  `python briefs.py uni --title "College" --programme cse_it --country india,uk`. List them at
  `GET /api/admin/briefs`. "Save as PDF" prints one A4 page (landscape for vc and uni, portrait for gov).

## Investment memos: `/brief/memo/<slug>` (2026-12-25)

One A4 page from a company record or the portfolio, made by a private-markets analyst seat (`scraper/memos.py`,
table `memos`). Unlike a brief it stores its answer: the snapshot taken when it was made never changes, and
`?view=live` shows current figures. Each view is labelled "As of <day>" or "Live".

- `POST /api/intel/memo` with `action`: `create` (`company` or `companies`, `peers`, `note` up to 400 characters, `days`
  7, 30 or 90), `list`, `revoke`, `expire`. Web session only, not on `/v1`. Viewer seats get 403.
- The maker, or an `org_admin` of the same organisation, can revoke a link or move its expiry. Revoked and expired
  links answer 410. Every state is noindex, and the address holds no company name.
- Suggested peers leave out companies in the maker's own portfolio; a peer the maker picks is kept.
- The page holds counts, dates, titles and the maker's note, plus a fixed "What this cannot tell you". Nothing is
  generated text. The snapshot is computed fresh, never taken from a stale cache.
- `account_deletion.py` and `data_export.py` cover the table through `BY_CLERK_ID`.

Tests: `tests/test_memos.py`, `Memos` in `tests/test_private_markets_db.py`, and the one-page print check in
`tests/test_private_markets_e2e.py`.

CSV downloads in every workspace carry `as_of`, `window_start`, `basis` and `blank_reason` on each row
(`iaCsvText` in `src/app.js`); numbers are plain and text that starts like a formula is quoted.

## Weekly reel data pack: `GET /api/admin/reel-pack` (2026-12-20)

Five short lists for short-form video and posts (`scraper/reel_pack.py`), each row with a `hook`
sentence written from its own numbers so nobody paraphrases a statistic into one we did not
measure: biggest 7-day pullbacks and surges (same-store `movers`, 50+ roles, coverage steps out),
new-grad surges, 30-day skill share winners and losers (`skill_trends`), stated-sponsorship breaks
at p < 0.05 that are not near a coverage change (`visa_breaks`), and the largest employers' repost
rates over 90 days (`lifecycle`, 20+ closed roles, daily-rotating feeds left out). Admin only,
kept six hours (`?fresh=1` rebuilds). `python reel_pack.py > reel-pack-YYYY-MM-DD.json` prints the
same pack from the database for the Monday drop.

## Official figures (`official_stats.py`, 2026-12-31)

The Evidence tab of the government workspace shows what a statistical office publishes beside our own weekly line. Two charts, two
axes, never a ratio: an office estimates open vacancies from a survey of every kind of employer, we count adverts on careers pages.

| Source | Covers | Published | Note |
|---|---|---|---|
| US Bureau of Labor Statistics, JOLTS | United States | monthly | The state series ended in December 2025, so a US state shows the country's figure |
| Statistics Canada, 14-10-0432-01 | Canada | monthly | Provinces are in the file; we have no province level to set them beside |
| Eurostat, `jvs_q_r21` | 31 European countries | quarterly | Replaced `jvs_q_nace2`, which stopped at 2025-Q4 |

- `official_stats` keeps every revision as its own row with the day we read it. The page shows the latest and the first.
- The loader runs weekly (`ops/edge-node/bin/maintenance.sh`), reads robots.txt first and says who we are. An office that does not
  answer changes nothing: its last figure stays, with the day it was last checked, and the job reports the failure.
- India: we found no official count of vacancies. EPFO and DPIIT refuse automated requests, so we do not read them. Figures a person
  reads from a publication go in with `--file figures.csv --apply`; a PLFS figure is refused without its relative standard error.
- Australia's jobsandskills.gov.au refuses automated requests too. The UK's ONS is not read yet.

## Seat roles

`organizations.ROLE_ACTIONS` is the one place that says what a seat may do beyond reading; the web
app hides what a role cannot use and the server decides.

| Role | Read the workspace, keep own lists and views | Export CSV | Create and revoke organisation API keys |
|---|---|---|---|
| `viewer` | yes | no | no (403) |
| `analyst` | yes | yes | no (403); can see the list of keys |
| `org_admin` | yes | yes | yes |

Keys that analysts or viewers made before this rule keep working until an admin revokes them, and a
personal key (no organisation) can always be stopped by its owner. Our staff are not seats and are
unchanged. CSV files are made in the browser from rows the seat can already read, so the export rule
is a control on the product, not a barrier against copying what is on screen.
