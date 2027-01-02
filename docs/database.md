> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Database (Postgres)
- **Every `user_preferences` column must be mirrored as an `ALTER TABLE … ADD COLUMN IF NOT EXISTS`, not just
  declared in the `CREATE TABLE`** (ADR 013). `CREATE TABLE IF NOT EXISTS` is a no-op on an existing table, so
  a column added only to the CREATE block never lands on any database that already exists - the
  `telegram_*` columns were declared for months and existed nowhere, and the Telegram feature failed with
  *column telegram_chat_id does not exist* the first time anything wrote to it. The `jobs` table has this right
  via `db_schema.py`'s migrations block; `user_preferences` now mirrors all of its columns too.
- `jobs` table shape lives in **`db_schema.py`** (`JOBS_TABLE_SQL`/`JOBS_TABLE_MIGRATIONS_SQL`/
  `JOBS_INDEXES_SQL`/`JOBS_FULL_SCHEMA_SQL`), imported by both `scraper.py`'s `DB.__init__` and `dashboard.py`'s
  `init_db_schema()` - these used to be two independently hand-copied `CREATE TABLE`/`ALTER TABLE` blocks that
  had already drifted (different types/defaults for the same columns; whichever process started first against
  a fresh DB silently won the actual shape). Edit `db_schema.py`, not either caller, when the `jobs` table
  needs a new column. Columns: `id`, `fingerprint`, `target_id`, `company`, `title`, `url`, `location`,
  `job_id`, `posted_at`, `scraped_at`, `reviewed`, `applied`, `notes`, `role_type`, `is_active`, `last_seen_at`,
  `industry_domain`, `yoe_min`, `grad_year`, `tech_stack`, `education_req`, `clearance_req`, `citizenship_req`, `employment_type`,
  `certifications`, `shifts` (NULL: not read, `{}`: read and not stated). No `suitability_score` column (see above).
- Also `users`, `user_preferences`, `active_sessions`, `subscriptions`, `referrals`, `admin_users`,
  `feedback_ideas`, `api_keys`, `api_usage`, `tracked_companies` (with `fields TEXT[]`), `organizations`, `org_memberships`.
- Local dev: `postgresql://admin:admin@localhost/job_alerts`. Edge-node: Tailscale `100.109.10.43`
  (= LAN `192.168.1.200`) running the `job-scraper-dashboard` container on `:8050`, publicly routed at
  `https://jobs.guaqai.me`. Adjust `DATABASE_URL` per environment - don't hardcode one over the other. See
  `docs/deployment/edge_node.md` for the full host layout.


## coverage_requests (2026-12)

`coverage_requests.SCHEMA_SQL`: `id, name_norm, name, clerk_id, org_key, persona, note, status (open|scheduled|added|declined), times, created_at, updated_at`,
UNIQUE `(name_norm, clerk_id)`. Created by the schema init and included in the schema fingerprint.

`coverage_requests` also carries (2026-12): `domain`, `stage` (queued|searching|found_board|reading|live|no_board),
`stage_detail`, `target_id`, `roles`, `attempts`, `checked_at`, all `ADD COLUMN IF NOT EXISTS`.

## manual_ingest_audit, manual_roles (2027-01)

What an operator added by hand (`manual_ingest.SCHEMA_SQL`): one `manual_ingest_audit` row per batch (who, when, counts,
`reverted_at`) and one `manual_roles` row per role (`job_id`, `batch_id`, `source`, `admin_id`). Side tables on purpose:
four columns on `jobs` would be empty in every scraped row.

## Applying a schema change to a busy server

`ALTER TABLE ... ADD COLUMN IF NOT EXISTS` takes an exclusive lock before it looks whether the column exists. Behind one long read of
`jobs` it waits, and every query that comes later waits behind it. On 30 Dec 2026 release 1.9.2 added a table elsewhere, which re-ran the
whole script, and the site answered 503 for five minutes.

- The jobs tables go through `db_schema.apply_jobs_schema`, from the dashboard and the scraper alike. It runs only when its script changed
  (`schema_meta.jobs_schema`), commits on its own, waits 2 s for a lock and lets the queue through for 3 s, up to 40 times.
- Never run DDL on `jobs` another way. `tests/test_schema_locks.py` holds a read open and checks that others are still served.
- `FORCE_SCHEMA_INIT=1` runs it again, for a column dropped by hand.

## Migrations

`python migrate.py` applies what is missing, once, and the deploy runs it: the new files are on disk, the old server still answers, then the
new server starts and finds the database ready. If it fails, the old files go back and the server was never touched. Beta runs it too.

- **The shape** is the `CREATE ... IF NOT EXISTS` scripts the modules own. It runs when their text changed.
- **The steps** (`migrate.STEPS`) are numbered and run once ever, recorded in `schema_migrations`. A step only adds, asks for its locks two
  seconds at a time, and is never edited after a release.
- `python migrate.py --check` says what is missing.

## A read writes one row

A complete read of a board confirms all of its open roles at once, so `scraper.DB.confirm_board` closes what the board dropped, reopens what
it lists again, and writes **one** row to `board_seen`. It used to set `last_seen_at` on each of 800,000 wide rows and their 19 indexes, twice
a day. For 40 unchanged boards with 2,771 roles: 39.9 MB of write-ahead log before, 0.01 MB now.

- **Ask `jobs_now` when a role was last seen, never `jobs`.** It is `jobs` with `last_seen_at` = the later of the row's own stamp and its
  board's read. A query that does not use the column pays nothing for the join. `tests/test_board_seen.py` fails on a query that asks `jobs`.
- A role that closes keeps its last sighting: the trigger `jobs_keep_seen` copies it, whoever closes the row.
- A partial read (capped board, failed page) stamps the rows it saw, at most once in ten hours, and closes nothing.
- An upsert of a known row writes only when something differs.

## One role, one row

`role_identity.py` decides whether a posting is a role we already hold: a job board's re-post of the employer's own live role, or the same
requisition number, title and place on the employer's second board. Ingest (`DB.drop_known_roles`) then writes a line to `job_sources` and
no row. Two openings with the same title stay two roles.

- `job_roles` holds the key of each posting (a side table: a new column would have rewritten every row of `jobs`).
- `dedupe_roles.py --apply` runs nightly: it fills keys, closes copies stored before (`cleanup:duplicate`), and drops lines whose role is gone.
  A copy somebody saved, clicked or reported is left alone. It writes an undo file.
- When the role closes, the next read of the other source stores its own row.

## History by month

`company_daily` is partitioned by month. The rows written before the split are its first partition, `company_daily_first`.
`migrate.ensure_months` adds the coming months before each daily snapshot. Dumping it needs `-t 'company_daily_*'`: the parent holds no rows.

## The spare

The main database answers everything. `DATABASE_REPLICA_URL` may name a streaming copy on another machine (set one up with `ops/replica/`), and
`read_pool.ReadPool` turns to it only in trouble. The machine may be a laptop that is often off.

- **When.** Every 5 seconds a thread asks the main database for one row of `jobs`. No answer in 2 seconds means it is overloaded, gone, or
  somebody holds a lock on the table. Only then does it look at the copy, and uses it if that machine is on and at most `REPLICA_MAX_LAG_S` (an
  hour) behind. Three good answers in a row and reads go back.
- **What.** The feed index, the lists of `/jobs` and `/map` pages, the pages themselves, the map and the hiring-intelligence answers. Accounts,
  applications, billing and anything a person has just changed never read from it, and neither do demos.
- **While all is well** nobody connects to it. When it is needed and off, everything stays as if there were none.
- **A new place that may read from it** calls `dashboard.read_db()` and goes on the list in `tests/test_read_pool.py`, on purpose.
- `/healthz` shows `"spare_db": {"used": ..., "main": ..., "lag_s": ..., "spare": ...}` when one is set.
- A connection goes back with `readonly="DEFAULT"`. `False` means "read write", which a replica refuses.

## The index is built once

The feed answers from an index in memory (`feed_index.py`). Building one inside the web server held two at once and got it killed for memory,
so `build_index.py` builds it in the worker after each scrape and writes a snapshot with its warm tables. The server sees the newer file
within `FEED_INDEX_DELTA_S`, loads it and switches (`LiveIndex.adopt`). It builds one itself only when none has come for `FEED_INDEX_FULL_S`
(26 h). With 884,000 roles and six crawlers at work the server peaked at 1.8 GB while switching; production had reached 2.9 GB building its own.
Its tables were warm 2.5 s after loading, where making them took 41.

- **Between builds** it adds and drops roles, and only when there are any: the triggers `jobs_changed_*` move the sequence `jobs_change_seq` when
  a role opens, closes or goes, and the server reads that one number. The number moves before its transaction commits, so after a move the server
  looks once more when it stands still, and every sixth time whatever it says.
- **A deploy** writes the file before it starts the new server, when the code that reads it changed and no scrape is running.
- **On more than one machine** the snapshot goes through the private R2 bucket (`blobs.py`), when `INDEX_SIGNING_KEY` is set. It is a pickle, and
  opening one runs what is in it, so a file whose HMAC does not match that key is never opened.

## Caches drop what changed

A cached answer can carry tags for what it is about: `co:<employer>`, `city:<country>/<city>`. When the index sees roles open or close it calls
`dashboard.drop_changed_pages`, which forgets the pages with those tags and no others. So an employer's or a city's page keeps for 12 hours when
nothing happened there, where every page used to be made again each hour. The last copy still goes to the next visitor while the new one is made.
Country pages change with every board read and keep their hour.

## What leaves

`retention.py --closed-roles --apply` runs every night after the archive:

| What | When | Condition |
|---|---|---|
| A posting's text (`job_descriptions`) | 60 days after the role closed (`RETENTION_CLOSED_TEXT_DAYS`) | the archive file with that text is in the private bucket at its full size, and nobody applied to, saved or reported the role |
| Page checks (`job_liveness`) | the same 60 days, or the role is gone | none |

A closed role's earlier texts and edit log (`jd_texts`, `jd_versions`, docs/corpus.md) go with its text, when all of them
are archived. The `jobs` row stays, because the hiring history is made of it. Without `R2_PRIVATE_BUCKET` no text leaves. Without `--apply` it only counts.

## The front

The site can be served from Cloudflare (a Worker or a Pages project) or Vercel, with this server behind it: `web/` in `Guaq-AI/employed`. The
front keeps copies of what is the same for everyone (the public pages, the app's document and scripts), passes the rest on, and goes on
answering from its copies while this server restarts. It can be deleted and deployed again at any time.

A front outside our Cloudflare zone cannot send Cloudflare's headers. It proves itself with `EDGE_PROXY_KEY`, the same on both sides, and then says
who the visitor is; without it all its visitors would share one rate limit and one price band.
