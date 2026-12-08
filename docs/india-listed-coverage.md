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

## Phase 1b: hiring sources (next)

Of Nifty 50 issuers with no live roles: TCS (iBegin, blocked), HDFC Bank, ICICI, SBI, Axis, Bajaj Finance, Reliance, L&T, ITC, Tata Steel, Sun Pharma, Titan (all `playwright_html` returning empty), HCLTech (successfactors error), Wipro (degraded), BEL (DNS NXDOMAIN). Plan: official-site URL per issuer from Wikidata by ISIN (P946 -> P856), `discover_site_boards.py` for ATS links, `custom_site.py` for portals, Indian HRMS readers (Darwinbox, Keka, Zoho, PeopleStrong, SuccessFactors, Oracle HCM already exist). Coordinate with the coverage-expansion session before adding ids.

## Phase 2 (not started)

Signals layer: point-in-time features, events, evidence, datasets, alerts, UI. Design notes to be written to this folder's follow-up doc.
