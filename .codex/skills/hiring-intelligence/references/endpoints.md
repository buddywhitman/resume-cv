# Endpoint reference

Parameters are exactly those accepted by the `hiring_intel` tool and `/v1/intel/<name>`. Audience: S = every workspace, U = universities, G = government, PM = private markets, PU = public markets.

## Persona filters (every `lm_*` endpoint)

`country`, `city`, `function` (taxonomy root, e.g. `engineering`), `category`, `seniority` (role type), `education`, `yoe` (`0-1`, `2-4`, `5-9`, `10+`), `career_level` (`entry|mid|experienced`; on the HTTP door and CLI it is passed as `level`), `arrangement`, `skill` (any-of), `entity`, `sector`, `funding_stage`, `listed` (`listed|private|unknown`), `hq` (sourced headquarters country). Paging and size: `limit`, `min_roles`.

## Trends and markets (same-store)

| Endpoint | Aud | Parameters |
|---|---|---|
| `tickers` | PU | `days` |
| `series` | PU | `entity`, `days`, `dim=total|country|city|function|seniority|skill`, `key` |
| `compare` | PU | `entity` (up to 8, comma), `days`, `dim`, `key` |
| `movers` | PU | `kind`, `group=company|ticker|sector|industry|cap_band|employee_band|funding_stage|market`, `days`, `key`, `min_base`, `limit`, `entity`, `include_coverage` |
| `earnings` | PU | hiring before each report, next to the price reaction |
| `lifecycle` | PU | `entity` (required), `days`: days open, same-day closes, repost rate |
| `signals` | PU | `entity` (required), `days` (default 180): change over 7, 28 and 90 days on the same employers (`changes.7d` has before, after and why a change is withheld), `z_7d` against the entity's own earlier weeks (null, with `z_possible_from`, until 12 weeks that do not overlap) and dated events (surge, fall, mass_removal, freeze, new_geography, leadership_hiring) with `q` and basis. Rises, falls and stopped openings are published only for tickers, per week ending Wednesday, when they survive a test against every listed name |
| `sectors` | S | `level=sector|industry|cap_band|employee_band|funding_stage`, `days` |
| `geography` | S | `entity`, `days`, `level=country|city` |
| `visa` | S | `group`, `country`, `min_roles`, `limit`, `entity` (stated only) |
| `visa_series` | S | `entity`, `country`, `days` |
| `visa_breaks` | S | `country` (`*` = market), `entity`, `days`, `min_roles`, `at=YYYY-MM-DD`, `limit`: break date, shift in points, F and bootstrap p-value, `coverage` |
| `skills` | S | `skills=python,rust`, `entity`, `days` |
| `skill_trends` | S | `days`, `limit`, `min_mentions`, `entity`, `category` (vendor share inside a category, e.g. `data_platform`, `cloud`, `bi`, `crm`) |
| `entity` | S | `key` (`T:NVDA`, `S:Financials`, `I:Semiconductors`): resolves to employers |
| `roles`, `facets` | S | live postings / facet counts behind any view, same filters as `/v1/jobs` |
| `overview`, `company` (`name`), `vendors` (`category`), `technologies`, `flow` (`company`, `weeks`), `news` (`entity` or `name`, `topic`) | S | context views |

## Persona analytics

| Endpoint | Aud | Parameters and notes |
|---|---|---|
| `lm_meta` | S | Vocabularies with live counts, concept and programme presets, limits |
| `lm_breakdown` | S | `by=country,function` (one or two dimensions), filters |
| `lm_skills` | S | `focus=<skill>` adds co-occurrence, `limit`, `min_roles` |
| `lm_concepts` | S | `c=Name:kw1|kw2;preset_id` |
| `lm_concept_check` | S | `c=` exactly one concept: count, matching rule, per-keyword counts, did-you-mean |
| `lm_employers` | S | `sort`, `limit`, `min_roles`: roles, new_30d, entry roles, same-store growth |
| `lm_flow` | S | `by` (country, state, city, function, seniority, education, level, skill), `keys`, `weeks` (<=26), `forecast` (0-12) |
| `lm_match` | S | `terms=a,b`: how custom skills or keywords are matched, sample titles, suggestions at 0 |
| `lm_roles` | S | The postings behind a number: repeat the parameters of the call that gave it, add `pick=skill:docker`, `pick=city:pune`, `pick=company:Name`, `pick=new`; `basis=` its `widening.used`. `total` equals the number |
| `lm_skill_groups` | S | `q`, `sort=roles|growth|name|entry`, `min_roles`, `per_group` (<=400), `area` |
| `lm_skill_tree` | S | `q`, `sort=roles|name|new_30d` |
| `lm_search` | S | `kind=company|location|city|country|skill|sector`, `q`, `limit` (<=50) |
| `lm_resolve` | S | `companies=` (comma) or `companies_nl=` (one per line, for names with commas), up to 500 |
| `lm_curriculum` | U | `taught=a,b` or `programme=<preset id>`: coverage, missing and low-demand skills |
| `lm_programmes` | U | tiered catalogue (level > discipline > programme > specialisation). `plevel=certificate|diploma|ug|pg|doctoral`, `discipline`, `q`, `limit`, `id=<programme>` for taught skills |
| `lm_programme` | U | `programme=<id>` or `taught=`, `pfunction=`, `pcategory=`; `plevel`, `specialisation`, `widen=off`, `limit`. Entry roles, internships, cities, employers, skill gap, stated entry pay, `widening` |
| `lm_programme_compare` | U | `programmes=cse,ece` (2 to 6) |
| `lm_unit` | U | `unit=Label~city1+city2~prog1+prog2` (or `programmes=` and `city=`); tokens are catalogue ids, `fn:<function>` or `cat:<category>`; `priority_cities`, `taught` |
| `lm_unit_compare` | U | `units=Label~city+city~prog+prog|Label2~city~prog` (2 to 6) |
| `lm_region` | G | `region=state:in-ka,city:hosur` (any of these countries, states and cities), or `country=`, `state=`, `city=`: mix, employers, skills, foreign share, new entrants, salary medians |
| `lm_regions` | G | `regions=state:in-ka,state:in-tn`, `peers=auto` adds the three largest places of the same kind in the same country |
| `lm_fdi` | G | `region=state:in-ka` (or `country`, `state`, `city`), `peers=state:in-tn,state:in-ts`, `min_peer_roles`: foreign employers, entrants, prospects |
| `lm_clusters` | G | `candidates=country|state|city`, `within`, weights `w_demand`, `w_growth`, `w_experienced`, `w_competition` (many employers), `w_balance` (not dominated by one employer) |
| `lm_coverage` | G | any filters or `region=`: what a region's figures rest on. Employers and boards read, largest employers' share, share of roles with each field known, days read, days our own reading changed, and a grade (`good`, `usable`, `thin`, `too_few`) |
| `lm_portfolio` | PM | `companies=` or `companies_nl=` (<=500), `offset`, `page_size` (<=100), `sort`, `accept=<input>=<value>`: per-company roles, same-store 30/90 day change, mix, new cities, resolution status, aggregate with competitors |
| `lm_portfolio_skills` | PM | `companies=`, `kw=`, `limit`: skills with lift vs market, vendors, thesis keywords, new roles 30d vs prior 30 |
| `lm_changes` | PM | `companies=` or `companies_nl=`, `days` (default 7, max 90): dated events at those companies (hiring stopped, postings removed, jump, new place, leadership) with basis numbers, confidence and a `postings` query; movers; how many were read. Removed postings are not layoffs |
| `lm_company` | PM | `company=`, `days`, `peers=`: one company's record (open roles, same-store change, daily line, dated events, stuck and reposted roles, peers). `postings=open\|stuck\|opened\|closed\|moved` with `from=`, `to=` lists the postings behind a number, closed ones included |
| `lm_peers` | PM | `company=`, `peers=`: talent-overlap and same-sector peers, size-normalised (peers within 10x of the company's own live roles first; `size_ratio` on each) |
| `lm_screener` | PM | `listed`, `min_roles`, `min_base`, `sort`, `q`: private employers by same-store growth; `excluded` counts those not ranked |
| `lm_market_map` | PM | `kw=` skills, phrases or preset ids; `min_roles`, `sort` |
| `lm_radar` | PM | `kw=`, `companies=`, `min_matches` (default 2), `min_base`: theme entrants (`basis` tag or title), contracting employers, competitors |
