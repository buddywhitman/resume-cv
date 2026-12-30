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
  `industry_domain`, `yoe_min`, `grad_year`, `tech_stack`, `education_req`, `clearance_req`, `employment_type`,
  `certifications`. No `suitability_score` column (see above).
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

## Applying a schema change to a busy server

`ALTER TABLE ... ADD COLUMN IF NOT EXISTS` takes an exclusive lock before it looks whether the column exists. Behind one long read of
`jobs` it waits, and every query that comes later waits behind it. On 30 Dec 2026 release 1.9.2 added a table elsewhere, which re-ran the
whole script, and the site answered 503 for five minutes.

- The jobs tables go through `db_schema.apply_jobs_schema`, from the dashboard and the scraper alike. It runs only when its script changed
  (`schema_meta.jobs_schema`), commits on its own, waits 2 s for a lock and lets the queue through for 3 s, up to 40 times.
- Never run DDL on `jobs` another way. `tests/test_schema_locks.py` holds a read open and checks that others are still served.
- `FORCE_SCHEMA_INIT=1` runs it again, for a column dropped by hand.
