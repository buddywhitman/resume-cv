---
type: note
title: "b2b personas api"
---

# Persona analytics API: `/api/intel/lm_*` (labour_market.py)

Contract for the four-audience workspace described in [b2b-personas.md](b2b-personas.md).
Every endpoint is `GET /api/intel/<name>` (browser, session auth, same gate as the rest of
`/api/intel/*`) and `GET /v1/intel/<name>` (API key). Query values are plain strings; list
values are comma-separated. Responses are JSON objects. Numbers are plain JSON numbers
(shares are fractions 0..1, rounded to 4 places; percentages are fractions too, `0.12` =
+12 %, unless a key ends in `_pct`).

This file is the source of truth for the frontend. If a shape changes it is edited here in the
same commit.

## Persona tab ids

`intel.TABS` accepts all of these for `default_tab` and `saved_views[].tab`, next to the
existing `overview watchlist compare movers sectors skills geography visa roles news data
settings`:

| persona | tab ids |
|---|---|
| edu | `edu_home edu_skills edu_concepts edu_catalogue edu_curriculum edu_programmes edu_insights edu_compare edu_outreach edu_report` |
| gov | `gov_home gov_compare gov_fdi gov_clusters gov_forecast` |
| vc | `vc_home vc_peers vc_screener vc_map vc_radar` |
| quant | the existing tabs |

Suggested data sources: `edu_home` lm_meta + lm_breakdown, `edu_skills` lm_skills, `edu_concepts`
lm_concepts, `edu_curriculum` lm_curriculum, `edu_programmes` lm_breakdown (by function/category)
+ lm_curriculum, `edu_catalogue` lm_programmes + `POST /api/intel/syllabus/parse`, `edu_insights` lm_programme / lm_unit,
`edu_compare` lm_programme_compare / lm_unit_compare, `edu_skills` lm_skill_groups + lm_match, `edu_report` lm_programme + lm_unit,
`edu_outreach` lm_employers, `gov_home` lm_region, `gov_compare` lm_regions,
`gov_fdi` lm_fdi, `gov_clusters` lm_clusters, `gov_forecast` lm_flow, `vc_home` lm_portfolio,
`vc_peers` lm_peers, `vc_screener` lm_screener, `vc_map` lm_market_map, `vc_radar` lm_radar.

## Settings keys (`GET/PUT /api/intel/settings`, validated, unknown keys dropped)

```json
{
  "persona": "edu",
  "persona_prefs": {
    "edu":  {"regions": ["country:india", "city:bengaluru"], "programmes": ["cse_it", "ece"],
             "outreach": ["Acme Corp"], "sectors": [], "functions": [], "portfolio": [],
             "competitors": [], "thesis": [], "tickers": []},
    "gov":  {"regions": ["country:india"], "sectors": ["Information Technology"], "functions": ["engineering"]},
    "vc":   {"portfolio": ["Stripe", "Databricks"], "competitors": ["Snowflake"], "thesis": ["vllm", "rag"]},
    "quant": {"tickers": ["T:NVDA"]}
  },
  "tours_done": ["edu", "gov"],
  "taught_skills": ["python", "sql", "machine learning"],
  "concepts": [{"name": "LLM serving", "keywords": ["vllm", "tensorrt", "inference optimization"]}],
  "custom_skills": ["wound care"],
  "edu_cities": ["bengaluru", "pune"],
  "edu_units": [{"label": "North campus", "cities": ["bengaluru"], "programmes": ["cse", "mba", "cat:healthcare/nursing"]}],
  "edu_programmes": [{"id": "b-sc-nursing-ug", "name": "B.Sc Nursing", "source": "document", "level": "ug",
                      "catalogue_id": "nursing_prog", "skills": ["patient care"], "courses": [{"code": "NUR101", "title": "Fundamentals of Nursing", "credits": 4, "semester": 1}]}]
}
```

Limits: `persona` one of `edu|gov|vc|quant` (else dropped), `persona_prefs` keys limited to those
personas, each list max 30 strings of 80 chars (`portfolio` max 50), `tours_done` max 4 persona ids,
`level` (`entry|mid|experienced`) and
`education` (`high_school|diploma|bachelors|masters|phd|unspecified`) are the saved filter choices
(`[]` = all), `level_focus` (`entry|all`) and `talent_focus` (`experienced|entry|both`) the wizard
answers; the browser keeps `localStorage` only as a cache,
`taught_skills` max 200 strings, `concepts` max 30 objects, `keywords` max 20 each, `custom_skills` max 60 strings,
`edu_cities` max 20, `edu_units` max 8 units (20 cities and 60 programme tokens each), `edu_programmes` max 30 programmes (200 skills, 150 courses each;
only the confirmed structured result, never the uploaded file).
Keys not set are absent from the saved document (defaults: `persona` absent = show the
onboarding wizard).

## Common filter params (every endpoint except `lm_meta`)

OR within a param, AND across params, all optional. Values are matched case-insensitively.

| param | values (see `lm_meta` for the live vocabulary) |
|---|---|
| `country` | location_scope code: `us india uk de sg ...`. Aliases accepted: `usa`, `united states`->`us`, `united kingdom`/`gb`->`uk`, `uae`->`ae`, `in`->`india` |
| `city` | resolved city label, lowercase (`bengaluru`, `london`, `new york`) |
| `function` | taxonomy root: `engineering data_ai business finance healthcare hospitality ...` |
| `category` | `function/subfunction`, e.g. `engineering/software` |
| `seniority` | role_type: `internship new_grad junior mid senior lead_exec founding_engineer` |
| `education` | `high_school diploma bachelors masters phd unspecified` |
| `yoe` | `unknown 0-1 2-4 5-9 10+` |
| `level` | `entry experienced mid` (or `all`). entry = internship/new_grad/junior, or yoe 0-1 when the title is not senior; experienced = senior/lead_exec or yoe >= 5; the rest mid. role_type decides first, yoe only fills the gaps |
| `arrangement` | `remote hybrid on_site unspecified` |
| `skill` | any-of skill names (lowercase tagger names) |
| `entity` | `T:NVDA`, `P:Alphabet`, `S:Financials`, `I:Semiconductors`, `M:mega`, `E:10,001+`, `F:Series B`, `C:Name` or a bare employer name; comma list |
| `sector`, `funding_stage`, `listed`, `hq`, `cap_band`, `employee_band` | employer attributes from `company_entities` |
| `exclude_aggregators` | default `1`. Aggregator rows are always excluded from employer-level lists |

`listed` is `listed` (has a ticker or a market cap), `private` (funding data says it is
privately funded and it has no ticker) or `unknown`. `hq` is the **sourced** headquarters
country (as a location_scope code, `US`->`us`, `GB`->`uk`, `IN`->`india`); `home` (returned
by employer lists) is **inferred** from where most of the employer's live postings are and is
always labelled `basis: "inferred_from_postings"`.

A param whose values are all unknown matches nothing and is echoed in `ignored`; known values
next to unknown ones still work. No filter errors are raised.

## Envelope on every response

```json
{
  "as_of": "2026-12-02T09:41:10Z",
  "filters": {"country": ["india"], "level": ["entry"], "exclude_aggregators": true},
  "ignored": {"country": ["narnia"]},
  "total": 18432,
  "method": "How this is measured, one or two sentences."
}
```

`as_of` is when the live index was loaded. `ignored` is present only when something was
ignored. `total` is the number of live roles after the filters (absent on `lm_meta`,
`lm_flow`). "new_30d" always means **first seen by us in the last 30 days**, never posted-on,
and leaves out roles that arrived within 7 days of an employer's earliest role in our index
(a careers board new to us).

Errors: `400 {"error": "..."}` bad parameter, `404 {"error": "..."}` unknown entity,
`503 {"error": "index_not_ready"}` the live index is still building (retry in a minute).

## Metric row (reused below)

```json
{"roles": 1840, "share": 0.0998, "new_30d": 212, "entry_share": 0.31,
 "experienced_share": 0.22, "visa_yes_share": 0.04, "visa_stated": 391, "employers": 402}
```

`visa_yes_share` is among roles that **state** sponsorship either way (`visa_stated` is that
count); `null` when none do. Never inferred.

---

## `lm_meta`

No params. Vocabularies for pickers, with live counts (non-aggregator roles).

```json
{
  "as_of": "2026-12-02T09:41:10Z",
  "roles": 598120, "roles_incl_aggregators": 612345,
  "dims": {
    "country": [{"key": "us", "label": "United States", "roles": 301220},
                {"key": "india", "label": "India", "roles": 61204}],
    "city": [{"key": "bengaluru", "label": "Bengaluru", "country": "india", "roles": 14022}],
    "function": [{"key": "engineering", "label": "Engineering", "roles": 188220}],
    "category": [{"key": "engineering/software", "label": "Engineering / Software", "roles": 90811}],
    "seniority": [{"key": "junior", "label": "Junior", "roles": 40112}],
    "education": [{"key": "bachelors", "label": "Bachelors", "roles": 150233}],
    "yoe": [{"key": "2-4", "label": "2-4 years", "roles": 120322}],
    "level": [{"key": "entry", "label": "Entry", "roles": 90122}],
    "arrangement": [{"key": "remote", "label": "Remote", "roles": 70211}],
    "sector": [{"key": "Information Technology", "label": "Information Technology", "roles": 90211}],
    "industry": [{"key": "Software", "label": "Software", "roles": 40100}],
    "funding_stage": [{"key": "Series B", "label": "Series B", "roles": 5010}],
    "listed": [{"key": "listed", "label": "Listed", "roles": 220100}],
    "hq": [{"key": "us", "label": "United States", "roles": 250222}],
    "cap_band": [{"key": "mega", "label": "Mega", "roles": 90010}],
    "employee_band": [{"key": "10,001+", "label": "10,001+", "roles": 120100}],
    "skill": [{"key": "python", "label": "Python", "roles": 51200}]
  },
  "concepts": [
    {"id": "llm_serving", "name": "LLM serving & inference", "group": "AI & data",
     "keywords": ["vllm", "tensorrt", "triton inference server", "inference optimization"]}
  ],
  "programmes": [
    {"id": "cse_it", "name": "Computer Science & IT", "functions": ["engineering", "data_ai"],
     "skills": ["python", "java", "sql", "data structures"]}
  ],
  "personas": {"edu": ["edu_home"], "gov": ["gov_home"], "vc": ["vc_home"]},
  "limits": {"flow_weeks": 26, "forecast_weeks": 12, "portfolio": 50, "regions": 8,
             "concepts": 30, "keywords_per_concept": 20},
  "flow": {"first_week": "2026-06-08", "last_week": "2026-12-01", "built_at": "2026-12-02T03:00:00Z"}
}
```

`flow` is `null` until the weekly flow aggregate has been computed once (first call to
`lm_flow`, `lm_skills` growth or `lm_concepts` series). `city` and `skill` lists are capped at
300, `industry` at 100, others complete. `roles` in each list sum to the non-aggregator total
except `skill` (a role carries several) and rows without a value (left out).

## `lm_breakdown`

Params: filters, `by=<dim>[,<dim2>]` (dims: `country city function category seniority education
yoe level arrangement skill company sector industry funding_stage listed hq home cap_band
employee_band ticker`), `limit` (default 25, max 200).

One dim:

```json
{
  "as_of": "...", "filters": {}, "total": 18432, "by": ["function"],
  "rows": [
    {"key": "engineering", "label": "Engineering", "roles": 9120, "share": 0.4948, "new_30d": 801,
     "entry_share": 0.28, "experienced_share": 0.25, "visa_yes_share": 0.03, "visa_stated": 210,
     "employers": 1402}
  ],
  "other": {"roles": 1200, "groups": 14},
  "unclassified": {"roles": 310},
  "method": "..."
}
```

`other` sums groups cut by `limit`; `unclassified` roles have no value for the dim (not
in `rows`). Two dims return a pivot for heatmaps:

```json
{
  "by": ["country", "function"], "total": 18432,
  "keys_a": [{"key": "india", "label": "India", "roles": 9000}],
  "keys_b": [{"key": "engineering", "label": "Engineering", "roles": 5000}],
  "rows": [{"keys": ["india", "engineering"], "roles": 3100, "share": 0.1682, "new_30d": 290,
            "entry_share": 0.3, "experienced_share": 0.2, "visa_yes_share": null,
            "visa_stated": 0, "employers": 410}]
}
```

`keys_a`/`keys_b` are the top `limit` of each axis; `rows` holds the non-empty cells among them.
`by=skill` is one-dim only (a role counts under each of its skills, so shares sum above 1).

## `lm_skills`

Params: filters, `limit` (default 40, max 200), `focus=<skill>`, `min_roles` (default 5).

```json
{
  "as_of": "...", "filters": {"level": ["entry"]}, "total": 90122,
  "roles_with_skills": 61200,
  "growth_basis": "weekly first-seen mentions, last 4 complete weeks vs the 4 before",
  "skills": [
    {"skill": "python", "roles": 12010, "share": 0.1333, "new_30d": 990, "growth_4w": 0.082,
     "entry_share": 1.0, "experienced_share": 0.0, "employers": 2210,
     "top_companies": [{"company": "Infosys", "roles": 410}]}
  ],
  "cooccur": [{"skill": "sql", "co_roles": 4100, "lift": 2.41}]
}
```

`share` = roles naming the skill / filtered roles. `growth_4w` is a fraction (0.082 = +8.2 %),
or `null` when the skill has fewer than 30 mentions in 26 weeks, when the count more than
quintuples between the two 4-week windows (a tagging or coverage change, not hiring), or when the filters include
anything the weekly table cannot split by (it holds country, level and skill only).
`cooccur` is present only with `focus` (skills seen in at least min(5, `min_roles`) of the focus skill's roles,
lift = P(skill | focus) / P(skill)); `skills` is then the focus skill's own row first.

## `lm_concepts`

Params: filters, `c` = `Name:kw1|kw2|kw3;Other name:kw4|kw5` and/or preset ids
(`c=llm_serving;rag_retrieval;My topic:ray|vllm`; no `c` returns every preset).
A keyword matches a role when it is one of its skills (exact tagger name) OR a whole word /
phrase in its title.

```json
{
  "as_of": "...", "filters": {"country": ["india"]}, "total": 61204,
  "concepts": [
    {"id": "llm_serving", "name": "LLM serving & inference", "preset": true,
     "roles": 412, "share": 0.0067, "new_30d": 120, "growth_4w": 0.31,
     "levels": {"entry": 40, "mid": 210, "experienced": 162},
     "keywords": [{"keyword": "vllm", "roles": 22, "via": "title"},
                  {"keyword": "tensorrt", "roles": 90, "via": "skill+title"},
                  {"keyword": "triton inference server", "roles": 0, "via": "none"}],
     "top_countries": [{"key": "india", "roles": 150}],
     "top_employers": [{"company": "NVIDIA", "roles": 40}],
     "top_co_skills": [{"skill": "pytorch", "roles": 190}],
     "series": {"unit": "keyword mentions per week of first sight",
                "weeks": ["2026-10-05", "2026-10-12"], "values": [14, 18],
                "basis": "skill-tagged keywords with >= 30 mentions; title-only matches are not in the series"}}
  ]
}
```

`via` is `skill`, `title`, `skill+title` or `none` (the keyword is not in the data at all,
shown so users see vocabulary gaps). `series` is `null` when the weekly table is unavailable or
no keyword is a tracked skill. A role naming two keywords counts twice in `series` (it is a
mention count) but once in `roles`.

## `lm_curriculum`

Params: filters, `taught=skill1,skill2,...` (or `programme=<preset id>`; both merge), `limit`
(default 25, max 100). With `programme` and no `function` filter, the preset's functions are
applied (`function=*` disables that).

```json
{
  "as_of": "...", "filters": {"function": ["engineering", "data_ai"], "level": ["entry"]},
  "total": 41000, "roles_with_skills": 30100,
  "programme": {"id": "cse_it", "name": "Computer Science & IT",
                "functions": ["engineering", "data_ai"]},
  "taught": ["python", "java", "sql"], "taught_unknown": ["cobol"],
  "coverage": 0.62, "coverage_of_tagged": 0.84,
  "demand_weighted_coverage": 0.41,
  "missing": [{"skill": "docker", "roles": 5100, "share": 0.1244, "new_30d": 600,
               "growth_4w": 0.12, "entry_share": 0.4, "employers": 900}],
  "low_demand": [{"skill": "perl", "roles": 3, "share": 0.0001, "new_30d": 0, "growth_4w": null}],
  "skills": [{"skill": "python", "taught": true, "roles": 12010, "share": 0.29, "new_30d": 980,
              "growth_4w": 0.05, "entry_share": 0.45, "employers": 2000}],
  "method": "..."
}
```

* `coverage` = filtered roles naming at least one taught skill / filtered roles.
* `coverage_of_tagged` = the same over roles that name any skill at all.
* `demand_weighted_coverage` = taught-skill mentions / all skill mentions in the filtered roles.
* `missing` = most demanded skills not taught; `low_demand` = taught skills asked for by fewer
  than 0.1 % of filtered roles (ascending); `skills` = every taught skill with its demand.
* `taught_unknown` = names not in the live skill vocabulary (no demand data).

## `lm_employers`

Params: filters, `sort=roles|new_30d|entry|growth` (default roles), `limit` (default 50, max
200), `min_roles` (default 1).

```json
{
  "as_of": "...", "filters": {}, "total": 18432, "employers_total": 3120, "sort": "roles",
  "employers": [
    {"company": "Infosys", "roles": 910, "new_30d": 80, "entry_roles": 430, "experienced_roles": 120,
     "growth_30d": 0.04, "growth_flag": null,
     "functions": [{"key": "engineering", "roles": 700}],
     "cities": [{"key": "bengaluru", "roles": 300}],
     "sector": "Information Technology", "industry": "IT Services", "ticker": "INFY",
     "listed": "listed", "funding_stage": null, "cap_band": "large", "employee_band": "10,001+",
     "hq": {"value": "india", "basis": "sourced"},
     "home": {"value": "india", "basis": "inferred_from_postings"}}
  ]
}
```

`growth_30d` is the same-store change in the employer's open roles over 30 days from the daily
panel (fraction); `null` with `growth_flag` = `new_board` (a board new to us or a coverage
step), `unobserved` or `thin_base` (fewer than 10 roles at the start) when it cannot be stated honestly. `hq` and
`home` are objects, `hq.value` null when unsourced. Employers are raw company names (a parent
rolled up from several names appears once per name).

## `lm_flow`

Params: filters limited to `country city function seniority education level skill` (any other
filter is not available in the weekly table and is echoed in `unsupported_filters`; with
`by=skill` only `country` and `level` apply, the rest are echoed there),
`by=country|city|function|seniority|education|level|skill` (optional), `keys=a,b,c` (which values
of `by`; default top 6 by volume), `weeks` (default 26, max 26), `forecast` (default 8, max 12,
`0` disables).

```json
{
  "as_of": "...", "filters": {"country": ["india"]}, "unsupported_filters": [],
  "weeks": ["2026-06-08", "2026-06-15"], "partial_week": {"week": "2026-12-01", "roles": 1120}, "history_starts": "2026-09-07",
  "unit": "roles first seen by us per week",
  "series": [
    {"key": "total", "label": "All roles", "values": [3100, 3320],
     "forecast": {"method": "Holt damped-trend exponential smoothing (additive trend, damped), 80% interval from one-step residuals",
                  "weeks": ["2026-12-08", "2026-12-15"], "point": [3300.2, 3290.7],
                  "lo": [2800.1, 2650.4], "hi": [3800.3, 3930.9], "interval": 0.8,
                  "params": {"alpha": 0.4, "beta": 0.1, "phi": 0.9}, "history_weeks": 25, "rmse": 210.2},
     "forecast_refused": null}
  ],
  "excluded_new_board_roles": 41210,
  "method": "..."
}
```

`values` align with `weeks` (complete weeks only, oldest first); the in-progress week is in
`partial_week` and is never plotted or forecast. `history_starts` is the first week our corpus was read at scale (total first-seen volume at least 10% of its recent median); earlier weeks are our coverage starting, not hiring, so they are neither returned nor fitted. With a `city` filter or `by=city` the same rule is also applied to each shown city's own volume and `history_starts` is the latest of those, so a city we began reading later never appears as a rise. Cities are resolved from the posting's location text exactly as in the live index; `excluded_new_board_roles` counts all places. A forecast needs at least 8 weeks of history
after leading empty weeks; otherwise `forecast` is `null` and `forecast_refused` says why
("needs at least 8 weeks of history, have 5"). Trial seats get `weeks` clamped to their
window, so they see no forecast. A forecast is only ever shown with the history it extends.

## `lm_region`

Params: filters; the region is whatever `country` / `city` select (several values = one
combined region). `limit` (default 10, max 50) for the top lists.

```json
{
  "as_of": "...", "filters": {"country": ["india"]}, "total": 61204,
  "region": {"id": "country:india", "kind": "country", "key": "india", "label": "India"},
  "share_of_market": 0.1023, "new_30d": 4210,
  "levels": {"entry": 0.31, "mid": 0.47, "experienced": 0.22},
  "functions": [{"key": "engineering", "label": "Engineering", "roles": 21000, "share": 0.343}],
  "sectors": [{"key": "Information Technology", "roles": 11000, "share": 0.18}],
  "sector_unclassified_share": 0.52,
  "top_employers": [{"company": "Infosys", "roles": 910, "share": 0.0149}],
  "top_skills": [{"skill": "python", "roles": 9100, "share": 0.1487}],
  "foreign": {
    "sourced": {"employers_with_hq": 1800, "foreign_employers": 640, "foreign_roles": 15000,
                "known_roles": 48000, "foreign_share": 0.31, "basis": "sourced headquarters country (company_entities)"},
    "inferred": {"employers": 2900, "foreign_employers": 800, "foreign_roles": 17000,
                 "known_roles": 60000, "foreign_share": 0.28,
                 "basis": "inferred: country holding most of the employer's live postings"}
  },
  "new_entrants": [{"company": "Acme AI", "roles": 14, "first_seen": "2026-11-02", "hq": "us"}],
  "salary": [{"currency": "INR", "period": "year", "median": 1800000, "n": 220}],
  "salary_note": "Median of the stated midpoint, country level only, roles that state pay."
}
```

`foreign` always carries both bases; `foreign_share` is foreign roles / roles at employers whose country is known on that basis (`known_roles`). For a `city` region `foreign` is relative to the city's
dominant country. `new_entrants` are employers first appearing in the region within 90 days
that were already in the index before (an employer new to the whole index is a new board,
never an entrant). `salary` is `[]` for city regions and thin countries (n < 5).

## `lm_regions`

Params: filters, `regions=country:india,city:bengaluru,country:de` (max 8; `kind:key`), `limit`
(top-list length, default 5, max 20).

```json
{
  "as_of": "...", "filters": {"function": ["engineering"]},
  "regions": [ { "...": "each item is exactly the lm_region body, minus as_of/filters/method" } ],
  "method": "..."
}
```

## `lm_fdi`

Params: filters; region via `country`/`city`; optional `sector`, `function` (these are common
filters and apply to every list); `peers=country:us,country:uk` (default: the 5 largest other
countries by live roles), `min_peer_roles` (default 10), `limit` (default 25, max 100).

```json
{
  "as_of": "...", "filters": {"country": ["india"], "sector": ["Information Technology"]},
  "region": {"id": "country:india", "kind": "country", "key": "india", "label": "India"},
  "peers": [{"id": "country:us", "label": "United States"}],
  "foreign_sourced": [
    {"company": "Acme Corp", "roles": 120, "new_30d": 40, "growth_30d": 0.2, "growth_flag": null,
     "hq": {"value": "us", "basis": "sourced"}, "sector": "Information Technology",
     "ticker": "ACME", "listed": "listed", "cap_band": "large", "employee_band": "10,001+",
     "entry_roles": 30, "experienced_roles": 55}
  ],
  "foreign_inferred": [
    {"company": "Beta Labs", "roles": 40, "new_30d": 12, "home": {"value": "us", "basis": "inferred_from_postings"},
     "sector": null, "funding_stage": "Series B"}
  ],
  "entrants": [{"company": "Gamma Inc", "roles": 9, "first_seen_in_region": "2026-11-10",
                "roles_elsewhere": 400, "hq": {"value": "us", "basis": "sourced"}}],
  "prospects": [
    {"company": "Delta Corp", "peer_roles": 310, "peer_new_30d": 60, "by_peer": [{"region": "country:us", "roles": 250}],
     "growth_30d": 0.08, "growth_flag": null, "hq": {"value": "us", "basis": "sourced"},
     "home": {"value": "us", "basis": "inferred_from_postings"}, "sector": "Information Technology",
     "ticker": null, "funding_stage": "Series C", "employee_band": "1,001-5,000"}
  ],
  "method": "..."
}
```

`foreign_sourced`: employers in the region whose sourced HQ country differs from the region's.
`foreign_inferred`: employers with no sourced HQ whose inferred home differs (never mixed into
the first list). `entrants`: see `lm_region`. `prospects`: employers with at least
`min_peer_roles` roles across the peer regions and **zero** in this region, ranked by peer
roles then growth. For a `city` region "zero in this region" means zero in that city.

## `lm_clusters`

Params: filters; `candidates=country|city` (default `country`), `within=<country>` (restricts
city candidates), `min_roles` (default 30), `limit` (default 30, max 100), weights `w_demand`
(0.4), `w_growth` (0.25), `w_experienced` (0.2), `w_competition` (0.15).

```json
{
  "as_of": "...", "filters": {"function": ["engineering"], "sector": ["Information Technology"]},
  "candidates": "city", "within": "india",
  "weights": {"demand": 0.4, "growth": 0.25, "experienced": 0.2, "competition": 0.15},
  "rows": [
    {"key": "bengaluru", "label": "Bengaluru", "country": "india", "score": 82.4,
     "roles": 14022, "new_30d": 1100, "growth": 0.06, "growth_basis": "same_store_all_functions",
     "experienced_share": 0.31, "employers": 1900, "top_employer_share": 0.04,
     "components": {"demand": 1.0, "growth": 0.6, "experienced": 0.8, "competition": 1.0}}
  ],
  "method": "Each component is min-max scaled across the candidates (0..1); score = weighted mean x 100."
}
```

`demand` = roles after the filters; `growth` = for countries the last 4 complete weeks vs the 4
before (weekly flow table, honours function/level/seniority/education filters), for cities the
30-day same-store change of the whole city (all functions; `growth_basis` says which);
`experienced` = share of experienced-level roles; `competition` = breadth of the employer base
(distinct employers, log-scaled): a high score means demand is spread across many employers,
not that hiring is contested. `growth` null scales as the candidate median.

## `lm_portfolio`

Params: `companies=` names or entity keys, comma list, max 50 (a key like `T:NVDA` rolls up
every employer name mapped to it). Common filters narrow the roles counted.

```json
{
  "as_of": "...", "filters": {},
  "companies": [
    {"query": "Stripe", "company": "Stripe", "matched": ["Stripe"],
     "roles": 410, "new_30d": 38, "entry_roles": 60, "experienced_share": 0.34, "exec_roles": 12,
     "exec_share": 0.029,
     "growth_30d": 0.07, "growth_90d": 0.19, "growth_flag": null,
     "functions": [{"key": "engineering", "roles": 250}],
     "countries": [{"key": "us", "roles": 200}],
     "new_cities_30d": ["dublin"], "top_skills": [{"skill": "python", "roles": 120}],
     "sector": "Information Technology", "funding_stage": "Series C", "listed": "private", "ticker": null,
     "rank": {"group": "sector: Information Technology", "n": 192, "by_roles": 14, "by_growth_30d": 40}}
  ],
  "unmatched": ["Nonexistent Co"],
  "method": "..."
}
```

`growth_30d` / `growth_90d` are same-store changes from the daily panel (fractions) with the
new-board and coverage-step exclusions; `null` plus `growth_flag` / `growth_90d_flag`
(`new_board`, `thin_base`, `unobserved`) when not stateable. Every employer row that carries a
growth figure (employers, FDI, screener, market map, radar overlap) carries its flag, and the UI
shows the reason on screen and in a separate CSV column.
Trial seats get `growth_90d: null` when it would exceed their history window.
`rank` places the company among employers of the same sector (`null` when sector unknown).

## `lm_peers`

Params: `company=` (one name or entity key), `peers=` (optional comma list, max 12), `limit`
(auto peers, default 8, max 12).

```json
{
  "as_of": "...", "filters": {},
  "company": {"query": "Stripe", "company": "Stripe", "roles": 410, "...": "same fields as an lm_portfolio entry"},
  "peers": [
    {"query": "Adyen", "company": "Adyen", "peer_source": "talent_overlap",
     "shared_skill_city_pairs": 41, "overlapping_postings": 300,
     "roles": 220, "growth_30d": -0.02, "...": "same fields as an lm_portfolio entry"}
  ],
  "benchmarks": [
    {"metric": "roles", "company": 410, "peer_median": 220, "rank": 1, "of": 9},
    {"metric": "growth_30d", "company": 0.07, "peer_median": 0.01, "rank": 2, "of": 8}
  ],
  "method": "..."
}
```

`peer_source`: `given`, `talent_overlap` (employers asking for the same skills in the same
cities, computed from the live index, same definition as `signals.talent_competitors`) or
`same_sector` (same sector and funding stage / cap band, roles within 0.25x-4x).

## `lm_screener`

Params: filters, `listed=private` (default; `private,unknown` allowed), `min_roles` (default
20), `min_base` (default 10, growth needs this many roles 30 days ago), `sort=growth|roles|new_30d`
(default growth), `limit` (default 50, max 200).

```json
{
  "as_of": "...", "filters": {"listed": ["private"]}, "total": 14000,
  "rows": [
    {"company": "Acme AI", "roles": 120, "new_30d": 50, "growth_30d": 0.62, "growth_flag": null,
     "funding_stage": "Series B", "sector": "Information Technology", "employee_band": "201-500",
     "focus": {"function": "engineering", "share": 0.71},
     "cities": [{"key": "san francisco", "roles": 70}],
     "hq": {"value": "us", "basis": "sourced"}, "listed": "private"}
  ],
  "excluded": {"flagged_new_board": 41, "thin_base": 310, "unobserved": 90},
  "method": "..."
}
```

## `lm_market_map`

Params: filters, `kw=` comma list of skills/phrases or concept preset ids (required), `min_roles`
(default 3), `sort=roles|focus|growth|new_30d` (default roles), `limit` (default 50, max 200).

```json
{
  "as_of": "...", "filters": {}, "total": 18432,
  "keywords": [{"keyword": "vllm", "roles": 22, "via": "title"}],
  "matching_roles": 412, "companies_total": 120,
  "rows": [
    {"company": "NVIDIA", "matching_roles": 90, "roles": 1900, "focus": 0.0474,
     "theme_new_30d": 22, "growth_30d": 0.03, "growth_flag": null,
     "countries": [{"key": "us", "roles": 60}],
     "levels": {"entry": 8, "mid": 50, "experienced": 32},
     "listed": "listed", "ticker": "NVDA", "funding_stage": null, "sector": "Information Technology",
     "hq": {"value": "us", "basis": "sourced"}}
  ],
  "method": "..."
}
```

`focus` = matching roles / all the company's live roles. `growth_30d` is the company's total
same-store change (not the theme's).

## `lm_radar`

Params: filters, `kw=` (skills/phrases/concept ids; defaults to the portfolio's top skills when
`companies` is given), `companies=` portfolio (names or entity keys, max 50), `min_base` (default
20), `limit` (default 25, max 100).

```json
{
  "as_of": "...", "filters": {},
  "theme": {"keywords": ["vllm", "rag"], "source": "kw"},
  "entrants": [
    {"company": "Newco", "matching_roles": 6, "first_seen": "2026-11-20", "roles": 40,
     "listed": "private", "funding_stage": "Seed", "sector": null, "hq": {"value": "us", "basis": "sourced"},
     "ticker": null}
  ],
  "contracting": [
    {"company": "Oldco", "before": 150, "after": 90, "growth_30d": -0.4, "in_portfolio": true,
     "listed": "private", "funding_stage": "Series C", "sector": "Information Technology"}
  ],
  "overlap": [
    {"company": "Rivalco", "overlap_roles": 120, "skills": [{"skill": "python", "roles": 60}],
     "roles": 800, "growth_30d": 0.1, "listed": "listed", "ticker": "RVL"}
  ],
  "method": "..."
}
```

* `entrants`: employers whose first live role matching the theme was first seen in the last 30
  days with none earlier among live roles (employers new to the index in that window are left
  out: that is a new board, not new hiring).
* `contracting`: same-store open roles down 30 % or more over 30 days from a base of at least
  `min_base` (default 20), market-wide, `in_portfolio` marks the user's companies. Employers
  whose move is a new board or a coverage step are excluded.
* `overlap`: employers outside the portfolio with the most roles naming the portfolio's top ten
  skills.

## Search, resolve, portfolio paging, concepts (2026-12)

All go through `intel_cached` and the warm loop. Mirrors exist under `/v1/intel/<name>` and the MCP `intel` tool.

* `lm_search?kind=company|location|city|country|skill|sector&q=...&limit=` returns `{results:[{value,label,roles,status,aliases...}]}`.
  Company results are grouped by canonical employer, ranked by match then live roles; aggregator-only names are
  excluded; tracked employers with no live roles are returned with status `tracked`. Locations resolve aliases
  (Bangalore=Bengaluru, Gurgaon=Gurugram, Bombay=Mumbai).
* `lm_resolve?companies=a,b,c` (or POST body `companies`) returns one row per name with `status`
  (`matched|suggested|ambiguous|no_open_roles|not_covered`), the entity `value`, and suggestions. `accept=<input>=<value>` confirms one.
* `lm_portfolio?companies=...&offset=&page_size=&sort=&export=1` pages up to 500 names; `aggregate` carries roles,
  new_30d, levels, same-store growth, functions, countries, cities, sectors, funding stages, top skills, weekly new roles
  and competitors; `resolution` and `counts` report match statuses.
* `lm_portfolio_skills` skills with lift vs market, new in 30d vs previous 30d, vendors, description mentions.
* `lm_concept_check?terms=...` how a custom concept matches, live count, samples, did-you-mean and broader parents.
* `lm_skill_tree` skills grouped by taxonomy area with counts.
* `POST /api/intel/coverage-request {name}` records a coverage request; `GET|POST /api/admin/coverage-requests` lists / sets status.

## Universities workspace (`labour_market_edu.py`, programmes.py, syllabus_parser.py)

No institution is built in. A university's own structure (programmes, campuses, schools, cities) comes only from what it uploads or picks.
The catalogue is a reviewed generic taxonomy on the Indian regulators' degree nomenclature (UGC, AICTE, NMC, DCI, PCI, INC, BCI, COA, NCHM): 113
programmes in 29 disciplines, 480 specialisations, levels certificate / diploma / ug / pg / doctoral. Rebuild with
`scripts/maintenance/build_programmes.py` from `programme_catalogue_spec.py` (`--check` fails when `data/programmes.json` is stale). Taught skills are a
generic reading of each field and are resolved to the exact keys postings are tagged with; a skill with no key is kept as a topic with no demand figure.

Every endpoint below is cached through `intel_cached` (see `INTEL_TTL`), is mirrored at `/v1/intel/<name>`, and answers from the in-memory index. The only SQL
is one bounded 6 h aggregate (stated entry pay by function and country, named graduating years). `lm_programmes` and `lm_skill_groups` and the `cse` and `mba`
programme views are in the warm loop.

| endpoint | params | returns |
|---|---|---|
| `lm_programmes` | `plevel`, `discipline`, `q`, `limit`; `id=<programme>[&specialisation=]` | levels, disciplines, programmes (search by name, alias, specialisation or the degree itself such as `B.Des`), `meta` with sources and caveats; with `id` the detail incl. taught skills |
| `lm_programme` | `programme=<id>` or `taught=`/`pfunction=`/`pcategory=`/`name=`; `plevel`, `specialisation`, `widen=off`, `priority_cities=`, filters | every demand section for one programme (below) |
| `lm_programme_compare` | `programmes=a,b` (2-6) | rows side by side, skill overlap (Jaccard) |
| `lm_unit` | `unit=Label~city1+city2~prog1+prog2` or `programmes=a,b`+`city=`; places are `city:<key>`, `country:<key>` (from `lm_search kind=location`) or a bare city key, and several places mean any of them (`priority_cities=` takes the same values); programme tokens are catalogue ids, `fn:<function>`, `cat:<category>`; `taught=`, `priority_cities=` | the same sections for a campus, school or department the caller defines (union of its programmes, optionally only in its cities) |
| `lm_unit_compare` | `units=` 2-6 unit specs separated by `\|` | units side by side, programme-by-unit matrix, programmes only in one unit |
| `lm_match` | `terms=a,b` (<=12), filters | per term: `in_vocabulary`, `how` (skill-tag pattern and synonyms; title rule), role counts by skill tag / title / both, entry roles, sample roles (title, company, city, matched_by), `suggestions` when the count is 0 |
| `lm_skill_groups` | `q`, `sort=roles\|growth\|name\|entry`, `min_roles`, `per_group`, `area`, filters | every tracked skill grouped by taxonomy area with roles, share, entry share, new 30 d, growth |

URL-encode `+` as `%2B` in unit specs (a bare `+` is read as a space).

`lm_programme` and `lm_unit` sections: `entry_roles`, `employers_count`, `new_30d`, `levels`, `education` and `education_fit` (stated only, unstated shown apart),
`role_types`, `internship_share`, `graduate_role_share`, `employment_types`, `student_programmes` (internship, apprenticeship, trainee, graduate programme counts),
`arrangements`, `countries`, `cities` (priority cities first), `employers` (outreach list), `new_employers`, `skills` (`top`, `missing`, `emerging`, `low_demand`,
coverage, demand-weighted coverage), `salary_entry` (STATED pay quartiles with n, groups of 5 or more only, never converted), `batches` (named graduating years: a floor),
`trend` (weekly first-seen, function level, says so), `visa` (roles abroad that STATE sponsorship; inferred is never used), `widening`.

**Widening.** When fewer than 30 entry-level roles match, the view widens one step at a time (programme categories, then discipline categories, then parent
functions; units go programme categories then parent functions). `widening` = `{used, steps:[{basis, entry_roles}], min_roles, widened, note}`: the count of every step
is shown and the page labels the widened view. `widen=off` or an explicit `function`/`category` filter pins the first step.

**Custom skills and concepts.** A role matches a keyword when the keyword is a skill tag read from its description (patterns shown) or a whole word of its title
(words are not stemmed). Nothing else is searched. `lm_match` states this, previews the count and samples, and suggests the closest tracked skills, a shorter phrase or the
singular when nothing matches. The UI shows it before a custom skill or a custom concept is saved.

### `POST /api/intel/syllabus/parse`

Body `{clerk_id, filename, data_base64}` (PDF, DOCX or TXT, 15 MB, 21 MB body cap). Org seat or staff only (same gate as `/api/intel/*`), refuses anonymous callers,
8 uploads per seat per 10 minutes and two parses at a time (503 busy). The file is parsed from memory and never stored; the parsed structure is kept in a bounded
per-seat in-memory cache (24 entries, 1 h) keyed by the SHA-256 of the bytes, so a re-upload is instant, not rate limited and flagged `"cached": true`. Deterministic: headings,
course rows (code, title, credits, semester) and skills read with `hierarchical_tagger.extract_skills`, concepts from `labour_market.CONCEPTS`, catalogue `match`
candidates with a score, `suggested_skills` kept apart from found skills, `warnings`. No AI model, no image reading (a scanned PDF gets a clear refusal). The caller reviews and
saves the confirmed result as `edu_programmes` through `/api/intel/settings`.
