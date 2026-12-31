# Bulk datasets (`datasets.py`, `/v1/datasets`, #78 item 8)

Daily point-in-time Parquet panels for quant and research ingestion. They are built on the edge
node by the daily maintenance step `run datasets` (`ops/edge-node/bin/maintenance.sh`), served by
`GET /v1/datasets`, and mirrored to Cloudflare R2 when `R2_*` is configured.

## Datasets

| Name | Grain | What |
|---|---|---|
| `company_daily` | employer x day | open roles, opened, closed, median age, issuer/ticker mapping, sector/industry/sector_source, market_cap_usd/cap_band/employees/employee_band/founded_year, funding_stage/funding_last_round/funding_last_round_on/funding_total_usd/funding_source/funding_as_of (private employers), `read_state`, `prev_open_roles`, `coverage_step`, `first_seen` |
| `company_breakdown` | employer x day x dimension x key | roles by function, seniority, country, city, skill (roles mentioning it), visa (stated), country_visa_stated_yes |
| `market_breakdown` | day x dimension x key | market totals, raw and `roles_ex_coverage` (that day's coverage steps and first-seen boards removed), companies |
| `entity_map` | raw employer x day | security master as we held it that day (`mapping_known_ts`, `reconstructed`): canonical, ticker, exchange, country, parent, sector, industry, sector_source (GICS/ICB/NSE/index, parent:*, inferred:*), market_cap_usd, cap_band, employees, employee_band, founded_year, size_as_of, funding_stage, funding_last_round, funding_last_round_on, funding_total_usd, funding_source, funding_as_of, method, reviewed. `postings` is the employer's open roles that day |
| `ticker_signals` | ticker x day | 7d/28d change and `z_7d` against the ticker's own earlier weeks: 12 weeks that do not overlap are needed, so it is null with `z_blank_reason` and `z_possible_from` until then. Only rows written under the current rule (`change_rule` in `ticker_features`) count towards it |
| `ticker_features` | ticker x day | the market-os `employed_hiring` row: chained same-store index, 7d/28d change, coverage events, `knowledge_ts`. `below_floor` rows (under 10 roles) carry the count and no percentage |
| `earnings_events` | report (snapshot) | hiring before each earnings report next to the share move |
| `universe` | ticker (snapshot) | every ticker ever published: first and last day, days, last open roles, status `active`, `below_floor` or `ended` (no row on the newest day; we do not know why) |
| `method_changes` | change (snapshot) | our own changes in reading, tagging and mapping, by day: `intel.METHOD_CHANGES` plus the first day of each stored fact |

Funding columns are filled only for private employers matched by `scripts/audits/ticker_registry/build_funding.py`
(own-domain AND name match; null otherwise). Funding data: Crunchbase (`funding_source`), as of `funding_as_of`;
shown with attribution "Funding data from Crunchbase". `funding_total_usd` is total raised, not a valuation.

Counts in `company_*` and `market_breakdown` are raw, not same-store. Use `coverage_step` and
`first_seen` to drop our reading changes. The definitions match `intel.STEP_MIN` and
`intel.BIG_STEP_MIN`, so the result agrees with the workspace's chained indices.
`ticker_features.idx_same_store` is chain-linked across days (see docs/dashboard.md,
"market-os export").

## What was known when

- **A finished day never changes.** A partition is `final` once it was written after its day ended (the
  next morning's run). Later runs, `--backfill` included, skip it. Today's partition may still change.
- **`knowledge_ts`** is on every row: when we computed it. For what was known at T, keep
  `knowledge_ts <= T`. The catalog gives its span per file and `first_knowledge_date` per dataset.
- **The mapping has its own history.** `entities.refresh` appends to `company_entity_versions` when an
  employer's ticker, sector, size or funding changes, and never updates a row; `company_entity_history`
  adds `valid_from` and `valid_to`. A partition joins the newest version stored by the morning after
  its day. Where none existed yet it uses the first one and sets `reconstructed`.
- **A correction is a second file.** `python datasets.py --date D --revise "why"` writes
  `_revisions/<dataset>/date=D/part-0.rN.parquet` with its own sha256, listed in the catalog under
  `revisions` with the reason. It sits outside the dataset's folder, so a glob never reads a day twice.
- **Ticker rows** in market-os settle the same way: after the morning after its day, `write_features`
  leaves a row alone. `market_export.py --backfill --revise` replaces it, raises `revision` and keeps
  `first_knowledge_ts`. The published partition stays as it was.
- **Files from before this (2026-12)** got `knowledge_ts` from the time they were written, once, and
  `reconstructed` where that was later than the morning after their day. No value was changed.
- A change of ours that moves numbers gets a row in `intel.METHOD_CHANGES`; the charts take their
  re-tag days from the same list.

## Layout

`<DATASETS_DIR>/<dataset>/date=YYYY-MM-DD/part-0.parquet` (Hive layout, zstd).
`earnings_events` is `<dataset>/snapshot.parquet`. The partition date is not repeated inside
the files, because a copy inside makes Hive readers refuse to merge the two.
`_catalog.json` lists columns and every partition with rows, bytes and sha256.

- The default `DATASETS_DIR` is `scraper/datasets_store/`, which is gitignored and on the host
  under `~/guaq-ai/employed/scraper/`.
- Deploys copy files one by one and never delete, so the store survives deploys.
- One day is about 600k breakdown rows. A full backfill of the panel (60 days on 2026-11-13) is
  well under a GB.

Build commands:
- Daily: `python datasets.py` writes the newest panel day and finishes any of the last 14 that are not final.
- One day: `python datasets.py --date 2026-11-12`.
- Every day without a finished file: `python datasets.py --backfill`.
- A corrected copy of a finished day: `python datasets.py --date 2026-11-12 --revise "why"`.
- Some datasets only: `--only company_daily,entity_map`.
- Both databases are opened read-only.

## Access

- `organizations.TIERS[*].datasets`: Team and Enterprise only. A trial gets a 403 with an upgrade hint.
- `GET /v1/datasets` returns the catalog with a download `url` per partition, `read_with`
  snippets, and an `s3` block when R2 is on.
- `GET /v1/datasets/<name>/<path>` returns the file. With R2 configured it is a 302 to a 15-minute
  presigned R2 URL (SigV4, stdlib, checked against AWS's reference vector in
  `tests/test_datasets.py`). Without R2 it streams from disk.
- Clients:
  - `Guaq().download_dataset(name, dest, since, until)` mirrors the tree and skips files whose
    sha256 matches. It does not forward our bearer token on the redirect.
  - CLI: `guaq datasets company_daily --download ./employed --since 2026-10-01`.

## R2 (S3-compatible) mirror

Off until all four of `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` and
`R2_BUCKET` are set. `R2_PREFIX` defaults to `v1`. Set them in the edge `.env`. They are already
in the `docker-compose.yml` environment allowlist. Recreate `job-scraper-dashboard` after setting
them. Uploads use `pyarrow.fs.S3FileSystem` (no new dependency).

Since 2026-12-25: bucket `employed-datasets`, with its keys in the edge `.env`. A second bucket,
`employed-private`, holds the archive in [corpus.md](corpus.md) and is never shared. For
`aws s3 sync`, Athena, Spark or a Snowflake stage, make a read-only token per customer, scoped to
`employed-datasets` only. Containers read `.env` when they are created, so a running container picks
the keys up at its next recreate.

## Gotchas

- Never repeat a partition column inside the file (see Layout).
- `urllib` forwards `Authorization` on redirects. R2 rejects a request that carries both a
  presigned query and a header, and it would also leak the key, so the client follows the 302 by hand.
- `read_state` says how completely the employer's boards were read that day: `complete`, `partial`,
  `failed`, `not_read`, or `unknown` for every day before we recorded it. `observed` is true when at
  least one board was read completely. **`closed` steps up on the first day with a `read_state`**:
  before it, a role that vanished since the previous run was usually missed, and rows our own
  de-duplication hid were counted. Do not compare `closed` across that day. Past rows were not changed.
- The `first_seen` flag is the employer's first row in `company_daily`. It is not the
  `jobs.scraped_at` board-level test that `intel` uses, so it is slightly coarser.
