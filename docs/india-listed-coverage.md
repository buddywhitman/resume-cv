---
type: note
title: "india listed coverage"
---

# Indian listed-equity coverage (public markets)

Goal: every NSE-listed issuer maps to its own ticker, and every index issuer has its hiring read from a verified source. Mapping is sourced, never merged by similarity (`scraper/entities.py` rule).

## Phase 1a: issuer mapping (2026-12-08)

`scraper/scripts/audits/ticker_registry/build_nse_registry.py` adds every NSE issuer from niftyindices.com (Nifty 50/100/500, Midcap 150, Smallcap 250, Microcap 250, Total Market) and the NSE equity directories (main board `EQUITY_L.csv`, Emerge SME `SME_EQUITY_L.csv`) to `scraper/data/listed_issuers.json`, with ISIN and index tags. 3,116 rows added; 111 NSE issuers were mapped before.

- **Exact-only rows (331).** When the normalised name is taken, refused, shared by two NSE rows, ends in "India", or is one generic token left after a legal-form suffix, the canonical carries `[nse:SYMBOL]` and the row resolves only through its legal-name forms (`"exact"` list, `entities.EXACT`, `entities.exact_key`). "Siemens Limited" resolves to SIEMENS (NSE); bare "Siemens" stays SIE.DE. Same for Bosch Ltd, Pfizer Ltd, ABB India, 3M India, Tata Technologies, NMDC Limited.
- **Reviewed refusals** (`REJECT_KEYS`, with reasons): Bosch India (RBEI) is not Bosch Ltd; Ethos, EMS, Delta, Mazda, CURA are other companies; Raymond is ambiguous since the lifestyle demerger.
- **Fixes to existing rows:** Meesho is listed (MEESHO); L&T Technology Services is its own issuer (LTTS), no longer rolled into LT.
- **Deferred:** NSE symbols PTC and TRU collide with US tickers PTC and TRU; adding them would rename those US issuers to `PTC.US` / `TRU.US`. Left out until that is decided.
- **Not sourced:** BSE 500 and BSE-only listings (no stable download without the BSE API); BSE SME. NSE covers every Nifty constituent.
- **Parent roll-up to review:** `hdfc ergo` resolves to HDFCBANK with parent `hdfc bank`, so HDFCBANK's ~1,900 open roles are mostly HDFC ERGO General Insurance (PeopleStrong board). `jiostar` rolls up to RELIANCE the same way. A trader reading HDFCBANK hiring sees the insurer. Split before selling it as bank hiring.

### Measured (prod corpus, active postings, `scripts/audits/nse_coverage.py`)

| index | issuers | mapped before | mapped after | live roles before | live roles after |
|---|---|---|---|---|---|
| Nifty 50 | 50 | 34 | 50 | 24 (48%) | 24 (48%) |
| Nifty 100 | 100 | 47 | 100 | 32 | 34 |
| Nifty 500 | 500 | 112 | 500 | 78 (15%) | 97 (19%) |
| Midcap 150 | 150 | 36 | 150 | 29 | 37 |
| Smallcap 250 | 250 | 29 | 250 | 17 (6%) | 26 (10%) |
| Total Market | 751 | 113 | 751 | 79 (10%) | ~109 (14%) |

Mapping alone raises the live share a little; the remaining ~86% of Nifty 500 need a hiring source (below).

## Collision guard (generic names) - 2026-12-09

Risk: entities.py matches employer names exactly, so a generic canonical ("avalon", "titan", "urban", "birla", "acc") would put a foreign employer's hiring on an Indian ticker. A mis-attributed employer is worse than a missing row.

**Guard** (`scripts/audits/ticker_registry/guard_generic.py`, idempotent). A registry NSE/BSE row is *generic* when its canonical is at most 3 characters, or is a whole word in at least 3 distinct live employer names (the corpus is the dictionary), or is itself a live employer name with a non-India majority. A generic row becomes exact-only and maps through: (1) its legal-name forms of two or more words; (2) employer names seen live with 3+ roles and a majority in India; (3) a short reviewed list with the reason stored in the row's `evidence`. The bare word never maps alone. `tests/test_entities_symbols.py` pins this: bare Avalon/Titan/Urban/Birla/Trent/KSB/ACC/DLF must not map; "Avalon Technologies Limited", "Titan Company Limited", "Urban Company", "Trent Limited", "ACC Limited" must; no NSE/BSE row with a canonical of 3 characters or fewer may stay bare.

**Result against production (read-only query, 22,142 live employer names).** Before: 158 names resolved to an NSE issuer (12,727 live roles). After: 155 (12,403). Dropped: KSB (290 roles, 40% India: the German KSB group, not provably the Indian issuer), Titan (7 roles, 0% India), Mastek (27 roles, 0% India; "Mastek Limited" still maps). 55 rows were made exact-only; the bare name no longer maps for 51 of them (list in the commit). Known limit: a generic word that appears in fewer than 3 live employer names today (for example "astral") still maps bare until a collision shows up; re-run the audit after every scrape and registry change, it exits 1 on a suspect.

**Audit** (`scripts/audits/nse_collision_audit.py employers.tsv`; the query is in its docstring). Names that still resolve to an NSE issuer with 3+ live roles and under half in India (reviewed: these are distinctive full names of Indian groups with large overseas payrolls, or need a follow-up):

| employer | ticker | method | live roles | India roles | India share |
|---|---|---|---|---|---|
| Tata Capital | TATACAP | registry | 812 | 63 | 8% |
| Wipro | WIPRO | registry | 583 | 180 | 31% |
| Hexaware Technologies | HEXT | registry | 295 | 127 | 43% |
| Indian Oil Corporation | IOC | registry | 197 | 1 | 1% |
| Fractal Analytics | FRACTAL | registry | 128 | 18 | 14% |
| Lupin | LUPIN | exact | 58 | 28 | 48% |
| UPL | UPL | exact | 33 | 5 | 15% |
| LTIMindtree | LTM | registry | 30 | 2 | 7% |
| Nykaa | NYKAA | registry | 18 | 0 | 0% |
| Urban Company | URBANCO | exact | 11 | 5 | 45% |
| Heritage Foods | HERITGFOOD | registry | 9 | 4 | 44% |
| Delhivery | DELHIVERY | exact | 7 | 3 | 43% |
| SAIL | SAIL | alias | 7 | 0 | 0% |
| Tata Elxsi | TATAELXSI | registry | 7 | 1 | 14% |
| Bhel | BHEL | alias | 5 | 0 | 0% |
| Alembic Pharmaceuticals | APLLTD | registry | 3 | 0 | 0% |
| Tech Mahindra | TECHM | registry | 3 | 1 | 33% |

**Quarantine (2026-12-09).** Rule: a name that resolves to an Indian-exchange ticker with 5+ live roles and under 10% of them in India does not map unless the issuer is in `verified_boards` (its roles come from a board checked to be the issuer's own). Stored in `listed_issuers.json` as `quarantine` {ticker: reason}; `entities.resolve` returns no ticker for it. `guard_generic.py` applies the rule; `nse_collision_audit.py` exits 1 if it is broken.

Quarantined: Indian Oil Corporation (197 roles, 1% India, iocl.com playwright board), Nykaa (18, 0%), Alembic Pharmaceuticals (3 roles, 0%, listed by reviewer request). The hand aliases `sail` (it matched an unrelated Ashby "sail" board) and `bhel` (careers.bhel.in, 0% India) were removed from `entities.ALIASES`; "Steel Authority of India" and "Bharat Heavy Electricals" still map.

Verified boards kept (each checked against the production target and posting host): Wipro (careers.wipro.com SuccessFactors, 559 roles), Hexaware (own Oracle HCM tenant, 294), LTIMindtree (careers.ltm.com, 30), Tech Mahindra (techmahindra.com/careers), Fractal (own Workday tenant `fractal`, 128 roles, locations unset so the India share reads low), Tata Elxsi (own SmartRecruiters company, 6 roles), Tata Capital (own PeopleStrong tenant `tatacapital-careers`, 801 roles; locations are Indian states, so `location_scope` under-tags: 6% India is a tagging gap, not a foreign employer). Tata Capital was on the reviewer's quarantine list; its board is the issuer's own, so it stays mapped. Flip it with one line in `quarantine` if that is not enough.

## Phase 1b: hiring sources

### Landed (batch 1, 2026-12-08)

20 NSE issuers gained a verified board (each re-read through the production scraper class before the text edit). Sources: Darwinbox tenant probe (`scripts/coverage/darwinbox_tenants.py`), Keka and PeopleStrong tenant probe (`scripts/coverage/india_ats_tenants.py`), both over the 642 NSE issuers with no board. Each is a tenant slug derived from the issuer's own name, resolved in DNS, then one polite POST/GET; a name check by a reviewer followed.

Darwinbox: Akums, Arvind, Ather Energy (replaces two empty `playwright_html` rows), Data Patterns, Datamatics Global Services, Dixon, Emcure, Honasa, Latent View, SBI Life, Sai Life Sciences, Tega Industries, V-Guard, Wakefit. Keka: Clean Max, Onesource Specialty Pharma, Shakti Pumps. PeopleStrong: ABFRL, Premier Energies, V-Mart.

Rejected after review, with reason:
- `apollo.darwinbox.in` (one "3D Visualizer" role): slug matches Apollo Micro Systems by name only, and the id `apollo` is already taken by Apollo Global Management. Not attributed.
- `tatamotorscareers.peoplestrong.com` (2 roles): Tata Motors demerged into passenger and commercial vehicle issuers; the board cannot be tied to one. Not attributed.
- `lodhacareers.peoplestrong.com`: already in `targets.json` as `lodha`.

Live-role counts for these 20 appear after the next scrape; re-run `scripts/audits/nse_coverage.py` then and replace the table above.

### Prod dry run, 2026-12-10 (inside `job-scraper-worker`)
`python scraper.py --dry-run --target <id>` for each of the 20 boards. Read fine from prod: Arvind (Darwinbox, 20 new), Emcure (Darwinbox, 12 jobs), ABFRL (69), Clean Max (38), Onesource (6), Premier Energies (5), Shakti Pumps (89), V-Mart (1). The other 12 Darwinbox tenants (Akums, Ather, Data Patterns, Datamatics, Dixon, Honasa, Latent View, SBI Life, Sai Life, Tega, V-Guard, Wakefit) answered **403 Forbidden from the edge IP** (they had answered from the laptop), so the scraper fell back to Playwright and found 0. Darwinbox's WAF blocks some tenants by client or IP reputation. We do not work around a WAF: those 11 new rows were removed from `targets.json` and Ather's old `playwright_html` row restored. Re-probe from the edge before re-adding any of them.

Prod dry run of the #518 readers, 2026-12-10, inside `job-scraper-worker` after deploy: HDFC Bank 489 roles (`ripplehire_api`), Axis Bank 4,632 new (capped read), L&T 3,217 (PeopleStrong), Titan 289 (Phenom), Sun Pharma 278 (SuccessFactors). All five read from the production edge.

### Gaps and why

Nifty 50 issuers still unread after the site-reader pass (2026-12-10; each reason was checked, nothing guessed):
- **TCS**: iBegin, blocked (unchanged).
- **ICICI Bank**: careers live at `icicicareers.com` (a JS app that shows "Developer tools are disabled" and serves no list in plain HTML). Not read: no inspection-evasion.
- **SBI**: `sbi.bank.in` / `bank.sbi` answer 404 with a 315-byte body to EmployedBot on every careers path tried. Not worked around.
- **Reliance (RIL)**: `ril.com/careers` links to `careers.ril.com` and `rcareers.ril.com` (SAP BSP); neither host accepted a connection from the dev machine. Retry from the edge node.
- **ITC**: Zoho Recruit custom domain `recruitment.itcportal.com`; the tenant's `robots.txt` disallows `/recruit/v2/public/`, the only JSON feed, and the HTML list has no JobPosting markup. Not read.
- **Bajaj Finance**: `bajajfinserv.in/careers` answers 403 to the bot (WAF). Left alone; `bajajfinance.in` does not resolve.
- **Tata Steel**: RippleHire tenant `tatasteel.ripplehire.com` exists (linked from tatasteel.com/careers) but the job list returns 0 roles; leave unmapped until it lists openings. The old `playwright_html` entry stays.
- **HCLTech** (robots disallows the jobs API), **Wipro** (degraded), **BEL** (DNS NXDOMAIN): unchanged.

Landed in the site-reader pass (each read through the production scraper class, board host shown on the issuer's own careers page): HDFC Bank (RippleHire `hdfcbank.ripplehire.com`, new `ripplehire_api` reader, 491 roles), Axis Bank (RippleHire `axisbank.ripplehire.com`, 5,000 = reader cap), L&T (PeopleStrong `larsentoubrocareers.peoplestrong.com`, 3,215), Titan (Phenom `careers.titan.in`, ref `TVPTITIN`, 281), Sun Pharma (SuccessFactors `careers.sunpharma.com`, 276; target renamed "Sun Pharmaceutical Industries" so it maps to SUNPHARMA). All five are in `listed_issuers.json` `verified_boards`. Indian banks moved to `*.bank.in` domains; several old `playwright_html` entries pointed at dead hosts.
Static discovery from issuer homepages found 0 verified boards of 642 (563 no ATS link in plain HTML, 74 blocked): Indian corporate careers pages are JavaScript-rendered. Tenant-slug probing is the productive route.
Not yet probed: Zoho Recruit, Freshteam, SuccessFactors, Oracle HCM, Workday tenants by slug; BSE-only listings; SME-platform issuers beyond name mapping.

Coordinate with the coverage-expansion session before adding ids.

## Phase 2 (not started)

Signals layer: point-in-time features, events, evidence, datasets, alerts, UI. Design notes to be written to this folder's follow-up doc.
