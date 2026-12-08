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

## Phase 1b: hiring sources

### Landed (batch 1, 2026-12-08)

20 NSE issuers gained a verified board (each re-read through the production scraper class before the text edit). Sources: Darwinbox tenant probe (`scripts/coverage/darwinbox_tenants.py`), Keka and PeopleStrong tenant probe (`scripts/coverage/india_ats_tenants.py`), both over the 642 NSE issuers with no board. Each is a tenant slug derived from the issuer's own name, resolved in DNS, then one polite POST/GET; a name check by a reviewer followed.

Darwinbox: Akums, Arvind, Ather Energy (replaces two empty `playwright_html` rows), Data Patterns, Datamatics Global Services, Dixon, Emcure, Honasa, Latent View, SBI Life, Sai Life Sciences, Tega Industries, V-Guard, Wakefit. Keka: Clean Max, Onesource Specialty Pharma, Shakti Pumps. PeopleStrong: ABFRL, Premier Energies, V-Mart.

Rejected after review, with reason:
- `apollo.darwinbox.in` (one "3D Visualizer" role): slug matches Apollo Micro Systems by name only, and the id `apollo` is already taken by Apollo Global Management. Not attributed.
- `tatamotorscareers.peoplestrong.com` (2 roles): Tata Motors demerged into passenger and commercial vehicle issuers; the board cannot be tied to one. Not attributed.
- `lodhacareers.peoplestrong.com`: already in `targets.json` as `lodha`.

Live-role counts for these 20 appear after the next scrape; re-run `scripts/audits/nse_coverage.py` then and replace the table above.

### Gaps and why

Nifty 50 issuers with no live roles: TCS (iBegin, blocked), HDFC Bank, ICICI, SBI, Axis, Bajaj Finance, Reliance, L&T, ITC, Tata Steel, Sun Pharma, Titan (all `playwright_html` returning empty; each needs its own `custom_site.py` portal reader), HCLTech (successfactors board errors), Wipro (degraded), BEL (DNS NXDOMAIN).
Static discovery from issuer homepages found 0 verified boards of 642 (563 no ATS link in plain HTML, 74 blocked): Indian corporate careers pages are JavaScript-rendered. Tenant-slug probing is the productive route.
Not yet probed: Zoho Recruit, Freshteam, SuccessFactors, Oracle HCM, Workday tenants by slug; BSE-only listings; SME-platform issuers beyond name mapping.

Coordinate with the coverage-expansion session before adding ids.

## Phase 2 (not started)

Signals layer: point-in-time features, events, evidence, datasets, alerts, UI. Design notes to be written to this folder's follow-up doc.
