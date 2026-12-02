# Ticker registry: how `scraper/data/listed_issuers.json` is built

`entities.py` maps company strings to listed issuers. Its hand-written rows cover about 150
issuers; this file adds the index constituents the corpus actually contains (571 on
2026-10-14). Together they cover 841 company strings on 694 tickers, 54.9% of live
postings; before this file it was 240 strings on 148 tickers. Rebuild it when the indices
rebalance or when new employers show up in `unmatched.tsv`.

The rule is the module's own: never guess a merge. A name match is a question for a
reviewer, not an answer. The rejections on 2026-10-14 show why:

- "Tata" normalises onto Tata Technologies.
- "Air India" and "Air Canada" both normalise to "air".
- careers.sig.com is Susquehanna, not SIG Group.
- "Brunswick Group" is a PR firm, not Brunswick Corp.
- "Goodwin" is a law firm, not Goodwin plc.
- "Fortis" on Naukri is Fortis Healthcare, not Fortis Inc.
- The Ashby board "vinci" is a Palo Alto startup, not VINCI SA.

## Steps (work in a scratch directory, never in the repo)

1. **Sources.**
   - Download the constituent pages that `build_universe.py` reads, using `curl -sL -A "Mozilla/5.0"` into the work directory:
     - Wikipedia: List_of_S&P_500/400/600_companies, FTSE_100_Index, FTSE_250_Index, STOXX_Europe_600, TSX_60, S&P/TSX_Composite_Index, Euro_Stoxx_50, DAX, MDAX, CAC_40, Swiss_Market_Index, AEX_index, OMX_Stockholm_30, IBEX_35, FTSE_MIB, BEL_20, OBX_Index, Hang_Seng_Index, KOSPI_200 and S&P/ASX_200 (the `x_` prefix marks the later additions; keep the file names the script opens).
     - `https://niftyindices.com/IndexConstituent/ind_nifty500list.csv` saved as `nifty500.csv`.
     - Nasdaq Trader's `nasdaqlisted.txt` and `otherlisted.txt`. These give every US ticker's exchange, and they are the source for US listings that are not in an index.
2. **Corpus, read-only from production.** Run these with `PGOPTIONS="-c default_transaction_read_only=on"` (never `DB()`):
   - `companies.tsv` is `company<TAB>active postings`.
   - `evidence.tsv` is `company<TAB>host+first path segment` of each company's busiest apply URL. It tells you which board a name comes from.
   - Both queries are in `corpus.sql`.
3. **`python build_universe.py`** writes `universe.json`, one row per constituent: name, local ticker, exchange, country, index.
4. **`python candidates.py`** writes four files:
   - `review.tsv`: exact normalised-name matches among still-unresolved employers, with their board;
   - `unmatched.tsv`: busy employers with no match;
   - `universe_x.json` and `corpus.json`.
5. **Review.** For every line in `review.tsv`, check the board (and sample postings when in doubt). Then:
   - Add a refusal, with its reason, to `REJECT` in `build_registry.py`.
   - Where several listings match, add the right line to `PICK`.
   - For `unmatched.tsv`, add identifications you can defend to `CURATED`: an issuer, or a genuine subsidiary with its parent.
     - Use only tickers present in that day's sources. Marsh McLennan is MRSH now, not MMC.
     - Leave out anything whose ownership you would have to look up and cannot.
6. **`python build_registry.py YYYY-MM-DD`** merges the decisions into the committed file. It is idempotent: a rerun with no new decisions changes nothing. Before keeping the result, read its two reports:
   - `DROPPED`: an accepted row shares a normalised key with a refusal, so the refusal wins. "Compass Group" and the rejected "Compass" are both "compass".
   - `SWEEPS`: every corpus string an accepted key would claim. Each one must be the same issuer.
7. **Verify and ship.**
   - Run `python -m unittest tests.test_entities_symbols tests.test_entities`. It checks unique symbols, that every parent exists, and that no refusal disables a live row.
   - Then deploy. The daily `entity_refresh` maintenance step rewrites `company_entities`.

## Symbols

`company_entities.ticker` holds a symbol that is unique across exchanges, in Yahoo's format.

- US and NSE listings are bare.
- Every other exchange carries its suffix: BARC.L, SIE.DE, 0700.HK, 005930.KS.
- Halliburton is HAL.US because the NSE's HAL (Hindustan Aeronautics) keeps the bare symbol.

`entities.resolve_symbol()` turns what a person typed into a stored symbol: "sie" becomes "SIE.DE". It accepts a bare local ticker only when exactly one listing has it, so "SAN" (Santander and Sanofi) stays ambiguous.

## Known gaps

No usable constituent lists for Tokyo, Singapore or Bursa Malaysia. Wikipedia has no table for them, and Nikkei's page is rendered by script. So Bridgestone, Dentsu, Nidec, Sharp, Trend Micro, UOB, Keppel, CapitaLand and Hong Leong Bank stay unresolved until a source is added.

## Sectors (`build_sectors.py` -> `scraper/data/issuer_sectors.json`)

Run after the registry is rebuilt, from the same work directory:
`python build_sectors.py <workdir> YYYY-MM-DD`. The file names it opens are short:
`sp500.html`, `sp400.html`, `sp600.html`, `kospi200.html`, `omxs30.html`, `cac40.html`,
`tsx.html`, `tsx60.html`, `asx200.html`, `nifty500.csv`, `ftse250.html`, `aex.html`, `ftsemib.html`,
`bel20.html`, `obx.html`, `stoxx600.html`, `dax.html`, `mdax.html`, `smi.html`, `ibex.html` and
`es50.html`. Each is the Wikipedia constituent page for that index.

- **Ordering.** GICS sources come first, and the first row for a symbol wins.
- **Mapping.** ICB, NSE and free-text labels are mapped onto a GICS sector through `LABEL_MAP`.
  The original label is kept as `industry`, and `scheme` records where the label came from.
- **Unmapped labels.** The script prints them. Extend `LABEL_MAP`; never let one through as None.
- **Unclassified symbols.** The script prints these too. On 2026-11-13 there were 74, mostly
  Nasdaq-only listings and ADRs, such as SNOW, MDB, NET and TSM. They stay unclassified (or
  inferred) until a constituent list that carries them is added. Never fill them from memory.

## Firm size (`build_size.py` -> `scraper/data/issuer_size.json`)

Market cap (USD, with its band), full-time employees (with the usual B2B company-size band) and
founding year for every mapped listed issuer. Sources: Yahoo Finance quote and profile through
`yfinance` (FX to USD the same day), Wikidata P571 inception matched on exchange + ticker (the
exchange Wikidata items were checked by label on 2026-11-15; VIE has none, so no founding years
there). Run monthly: `pip install yfinance && python build_size.py`. A symbol the source cannot
quote is printed and left out; fix the registry row rather than the size file. The 2026-11-15
misses were fixed on 2026-11-27: renames LTIM -> LTM and ZOMATO -> ETERNAL, the Tata Motors demerger
(TMPV / TMCV; a bare "Tata Motors" posting is now rejected as ambiguous), NTT Data's delisting (its
hiring rolls up to parent NTT, 9432.T), TomTom's real Euronext code TOM2, and Roche, which is not
delisted: Yahoo only stopped quoting ROG.SW, so `YAHOO_ALIAS` reads RO.SW for the size file.

## build_funding.py

Writes `data/startup_funding.json` (funding stage, last round, total raised for private employers)
from Crunchbase rows (MCP TSV or CSV export). A row is kept only when its site's registrable domain is
exactly one target's own domain in `targets.json` AND `entities.normalize(name)` equals the target's name.
Run `python build_funding.py rows.tsv [more.tsv|export.csv]` (incremental, `--selfcheck` to test). Funding
data: Crunchbase; shipped in datasets (`company_daily`, `entity_map`) with `funding_source`. Fetch recipe and
token costs are in the script docstring.
