"""Single source of truth for the `jobs` table shape, shared by scraper.py (writes) and
dashboard.py (reads + the rest of the app's tables). These used to be two independently
maintained copies that had already drifted - scraper.py's CREATE TABLE didn't know about
several columns dashboard.py added via ALTER TABLE, and dashboard.py's schema had no
`notes` column that scraper.py's did. Import from here instead of hand-copying columns
into a new SCHEMA_SQL string.
"""

JOBS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    id              SERIAL PRIMARY KEY,
    fingerprint     TEXT UNIQUE NOT NULL,
    target_id       TEXT NOT NULL,
    company         TEXT NOT NULL,
    title           TEXT NOT NULL,
    url             TEXT NOT NULL,
    location        TEXT,
    job_id          TEXT,
    posted_at       TEXT,
    scraped_at      TIMESTAMPTZ DEFAULT NOW(),
    reviewed        BOOLEAN DEFAULT FALSE,
    applied         BOOLEAN DEFAULT FALSE,
    notes           TEXT,
    role_type       TEXT DEFAULT 'internship',
    is_active       BOOLEAN DEFAULT TRUE,
    last_seen_at    TIMESTAMPTZ DEFAULT NOW(),
    industry_domain TEXT DEFAULT 'tech',
    yoe_min         INTEGER DEFAULT 0,
    grad_year       INTEGER,
    tech_stack      TEXT[],
    education_req   VARCHAR(50) DEFAULT 'bachelors',
    clearance_req   VARCHAR(50) DEFAULT 'none',
    citizenship_req VARCHAR(20) DEFAULT 'none',
    employment_type VARCHAR(50) DEFAULT 'full-time',
    certifications  JSONB DEFAULT '[]'::jsonb,
    shifts          TEXT[]
);
"""

# ADD COLUMN IF NOT EXISTS for every non-original-CREATE column above, so a jobs table
# created before a given column existed (i.e. anyone whose DB predates this file) still
# gets it. Harmless no-ops on a freshly created table.
JOBS_TABLE_MIGRATIONS_SQL = """
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS notes TEXT;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS role_type TEXT DEFAULT 'internship';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS industry_domain TEXT DEFAULT 'tech';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS yoe_min INTEGER DEFAULT 0;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS grad_year INTEGER;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS tech_stack TEXT[];
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS education_req VARCHAR(50) DEFAULT 'bachelors';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS clearance_req VARCHAR(50) DEFAULT 'none';
-- Who the posting says may hold the job: 'citizen', 'resident' (citizens and permanent residents, a "U.S. person")
-- or 'none'. hierarchical_tagger.classify_citizenship.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS citizenship_req VARCHAR(20) DEFAULT 'none';
-- When the work is done, as the posting says it: any of shift_tags.SHIFTS. NULL: nobody has read the posting's text for
-- it. Empty: read, and it does not say.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS shifts TEXT[];
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS employment_type VARCHAR(50) DEFAULT 'full-time';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS certifications JSONB DEFAULT '[]'::jsonb;
-- Market scope ('us', 'india', 'remote', 'unspecified', ...) persisted at ingest so the
-- location filter can run in SQL. It used to be derived from the free-text location at
-- read time, which meant filtering happened in Python *after* the row LIMIT - the exact
-- bug that made non-tech domains unreachable (ADR 010) applied to location too.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS location_scope VARCHAR(24);
-- Eligibility signals the tagger has always produced but nothing persisted, so no user
-- could filter on them. Visa sponsorship in particular is a hard gate for this platform's
-- core audience (India -> global), and work_arrangement replaces a `mode` value that was
-- guessed from the location string alone and came out 99.3% "Onsite".
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS work_arrangement VARCHAR(16);
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS visa_supported BOOLEAN;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS relocation_supported BOOLEAN;
-- The nested job-category path from taxonomy.py ("engineering/software/backend").
-- `industry_domain` stays: 18 coarse buckets is the right granularity for a Field chip
-- and the whole index is already tagged with it. This is the finer axis the onboarding
-- card cascade and the feed's category filter run on, stored as a path so a parent filter
-- is a prefix match and therefore reaches every child for free.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS category_path TEXT;
-- The employer's own seniority word ("vp", "associate", "principal"), kept alongside the
-- normalised role_type. Careers portals filter on these and they do not agree with each
-- other: a bank VP and a tech VP are years apart. Storing both means the normalised
-- ladder can drive matching while the original word stays available.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS seniority_label VARCHAR(24);
-- 'ic' | 'manager' | NULL. Orthogonal to role_type on purpose: a Staff Engineer and an
-- Engineering Manager sit at the same rung and are completely different jobs.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS leadership VARCHAR(12);
-- 'startup' | 'midsize' | 'mnc' | 'unspecified'.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS org_type VARCHAR(16);
-- Came from a student / early-careers board (higher.gs.com/campus and friends) rather
-- than the employer's main search. These are the roles this platform's core audience
-- wants and the main board frequently does not list them at all.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS is_campus BOOLEAN DEFAULT FALSE;
-- Every graduation cohort the posting names. `grad_year` (a single int) predates this and
-- stays as the first one; postings routinely say "2026/2027 batch" and matching a
-- student's own cohort exactly is the strongest relevance signal they have.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS grad_years INTEGER[];
-- When backfill_descriptions.py last fetched this posting's page. Without it the backfill
-- is not resumable: its candidate query selects rows *lacking* description-derived
-- signals, so a row whose description turned out to state none of them stays a candidate
-- for ever and every subsequent chunk re-fetches the same newest rows. Set on every
-- attempt, success or not.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS description_fetched_at TIMESTAMPTZ;
-- How likely it is that this posting would sponsor a foreign hire, 0..1, and why.
-- `visa_supported` stays as the tri-state the posting actually stated; it is non-null on
-- well under 1% of rows, and that is not an extraction bug - an Indian role advertised to
-- Indians has no reason to mention a visa, and a Singapore role at a global firm does not
-- either because an Employment Pass is the ordinary route there. Filtering only on the
-- stated value showed candidates three roles when tens of thousands were open to them.
-- See inference.sponsorship_likelihood(). Explicit always outranks inferred.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS visa_likelihood REAL;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS visa_basis VARCHAR(24);
-- Which signals on this row were inferred rather than read from the text. The feed ranks
-- a stated fact above a deduced one, and this is what it reads to know the difference.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS inferred_signals TEXT[];
-- The employer STATES it engages people wherever they live - an employer-of-record, a
-- contractor agreement, "work from anywhere". This is the whole basis of the BORDERLESS
-- eligibility route (see dashboard.eligibility_route_sql): such a role is takeable from
-- another country with no visa at all, because work authorisation in the employer's
-- country is not part of the arrangement.
--
-- A STATED fact, never inferred, and deliberately tri-state like visa_supported: NULL is
-- "the posting did not say", which is not evidence either way. It is never written from
-- a guess about company size, remoteness or employment_type - "remote contract" is a W2
-- staffing contract in Ohio as often as it is a global one, and there are ~50k contract
-- rows to get wrong.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS hires_globally BOOLEAN;
-- The posting requires the candidate to ALREADY live in a particular place ("must be
-- based in the New York metro area", "only candidates residing in Germany"). Stated,
-- tri-state, never inferred.
--
-- Deliberately NOT folded into visa_supported, which was the obvious move and is wrong:
-- a residency requirement is perfectly ordinary for someone who already works there, so
-- marking it as a sponsorship refusal would delete those roles from the AUTHORIZED
-- route too - the one route they belong in, and most of the index. It decides only the
-- two routes that start from somewhere else: BORDERLESS ("I stay where I am") where it
-- is an absolute no, and SPONSORED ("I move there") where an employer saying you must
-- ALREADY reside there is saying it is not handling the move.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS requires_local_residence BOOLEAN;
-- The apply link points at a job board (Unstop, LinkedIn, Naukri, WeWorkRemotely, HN)
-- rather than the employer's own ATS. Not junk - discover_targets.py mines exactly these
-- rows for the employer boards behind them - but a different kind of result: a second
-- account to create, a listing that often outlives the original, and no guarantee the
-- employer ever sees the application.
--
-- Persisted at ingest and filtered in SQL, like location_scope and for the same reason:
-- deriving it at read time would put the filter after the row LIMIT, which is ADR 010's
-- starvation bug. Set from the HOST SUFFIX only (scraper.is_aggregator_url) - a
-- substring test matches `rumbleboxing….applytojob.com` on "xing".
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS is_aggregator BOOLEAN DEFAULT FALSE;
-- Pay the EMPLOYER STATED in the posting, parsed by compensation.py. Not an estimate and
-- not a benchmark: pay-transparency law means ~26% of live postings (43% of US ones)
-- publish a real range, and the tagger was already finding it and throwing it away.
-- All four columns move together or none of them is meaningful - a number without its
-- currency and period is worse than no number, since "$25" reads as a salary.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS salary_min NUMERIC;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS salary_max NUMERIC;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS salary_currency TEXT;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS salary_period TEXT;   -- year|month|week|day|hour
-- The opposite fact to the four above, and the one the feed could not show: a posting
-- that STATES the role pays no salary. NULL means the posting did not say so - which is
-- also what a silent posting gets, because silence is not "unpaid" and the two must
-- never collapse into one badge. Set only from employer wording (compensation.detect_pay_kind),
-- never deduced from salary_min being absent. 'unpaid'|'equity_only'|'commission_only'.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS pay_kind TEXT;
-- Every country the role can be worked from (sector_adapters.location_scopes). location_scope
-- holds one value; a role in "Bengaluru; Singapore" or "Remote - APAC" needs all of them so
-- work authorisation and place preferences match when ANY fits. Empty: nothing known.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS location_scopes TEXT[];
-- When refresh_postings.py last re-read the posting and re-derived every signal with the
-- current code (pay wording, places, field, level). NULL: not yet; the pass is resumable.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS refreshed_at TIMESTAMPTZ;
"""

# One role, one row (role_identity.py). job_roles holds the key "this employer, this title" of each posting, beside `jobs`
# and not in it: filling a column would have rewritten 800,000 wide rows. job_sources lists the other places a role was
# found, which used to be rows of their own.
ROLE_SOURCES_SQL = """
CREATE TABLE IF NOT EXISTS job_roles (
    job_id   BIGINT PRIMARY KEY,
    role_key BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_job_roles_key ON job_roles (role_key);
CREATE TABLE IF NOT EXISTS job_sources (
    fingerprint TEXT PRIMARY KEY,             -- of the copy's own address
    job_id      BIGINT NOT NULL,              -- the row that stands for the role
    kind        TEXT NOT NULL,                -- repost | copy
    target_id   TEXT NOT NULL,
    url         TEXT NOT NULL,
    first_seen  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_job_sources_job ON job_sources (job_id);
"""

JOBS_INDEXES_SQL = """
-- The aggregator filter is a chip on a feed that already filters on is_active;
-- a partial index keeps it cheap without carrying the 98% of rows it never selects.
CREATE INDEX IF NOT EXISTS idx_jobs_aggregator ON jobs (is_aggregator) WHERE is_active;
-- The feed index reads every active id once a minute. Without this it fetched each heap row
-- (9 s on the edge's disk); an index-only scan of this one takes 0.3 s.
CREATE INDEX IF NOT EXISTS idx_jobs_active_id ON jobs (id) WHERE is_active;
CREATE INDEX IF NOT EXISTS idx_jobs_scraped_at ON jobs(scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_reviewed ON jobs(reviewed);
CREATE INDEX IF NOT EXISTS idx_jobs_target_id ON jobs(target_id);
CREATE INDEX IF NOT EXISTS idx_jobs_active_scraped ON jobs (is_active, scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_domain ON jobs (industry_domain);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs (company);
-- The map's pin panel reads the newest few live roles at each of a city's location strings, so
-- the index is ordered that way: one city was a sort of every matching row (p95 18 s on the
-- edge, 24 Dec 2026). scraped_at, not last_seen_at: a column rewritten by every scrape would
-- churn the index.
DROP INDEX IF EXISTS idx_jobs_live_location;
CREATE INDEX IF NOT EXISTS idx_jobs_live_loc_recent ON jobs (location, scraped_at DESC, id DESC)
    WHERE is_active AND is_aggregator IS NOT TRUE;
CREATE INDEX IF NOT EXISTS idx_jobs_role_type ON jobs (role_type);
CREATE INDEX IF NOT EXISTS idx_jobs_location_scope ON jobs (location_scope);
CREATE INDEX IF NOT EXISTS idx_jobs_work_arrangement ON jobs (work_arrangement);
-- text_pattern_ops, not the default: the category filter is a prefix match
-- (category_path LIKE 'engineering/%') and the default collation's opclass cannot serve
-- a LIKE prefix scan. Without this the filter degrades to a seq scan over the whole index.
CREATE INDEX IF NOT EXISTS idx_jobs_category_path ON jobs (category_path text_pattern_ops);
-- Partial: the backfill only ever asks for rows it has not tried yet.
CREATE INDEX IF NOT EXISTS idx_jobs_desc_pending ON jobs (scraped_at DESC)
  WHERE description_fetched_at IS NULL;
-- Never once used by any query in production (pg_stat_user_indexes, lifetime, Oct 2026):
-- booleans and 4-value enums the planner will not pick over a scan of the active rows,
-- and a GIN/partial pair the feed and refresh queries never chose. Each still cost a write
-- on every UPDATE (the refresher touches thousands of rows an hour), ~133MB of cache, and
-- refresh_pending's predicate on refreshed_at made every refresh UPDATE non-HOT.
DROP INDEX IF EXISTS idx_jobs_visa;
DROP INDEX IF EXISTS idx_jobs_org_type;
DROP INDEX IF EXISTS idx_jobs_campus;
DROP INDEX IF EXISTS idx_jobs_visa_likelihood;
DROP INDEX IF EXISTS idx_jobs_location_scopes;
DROP INDEX IF EXISTS idx_jobs_refresh_pending;
-- 20% of jobs was dead tuples: refreshes update rows far faster than the default 20%
-- scale factor triggers a vacuum. 2% keeps the heap and the feed's index scans tight.
ALTER TABLE jobs SET (autovacuum_vacuum_scale_factor = 0.02, autovacuum_analyze_scale_factor = 0.02);

"""

# Text search indexes, kept OUT of JOBS_FULL_SCHEMA_SQL on purpose.
#
# /api/jobs?search= runs LOWER(col) LIKE '%term%' against company, title and location.
# A leading wildcard can never use a btree index, so every search was a parallel seq
# scan over the whole table: measured on 485k live rows, 542ms per search with three CPU
# workers saturated - search cost scaled with catalogue size and collapsed under
# concurrency, exactly the wrong shape for a public launch. Trigram GIN turns each into a
# bitmap index scan: the same query drops to 20ms, "google" to 3.5ms.
#
# Separate because callers run JOBS_FULL_SCHEMA_SQL as ONE cur.execute(), which is one
# transaction: if CREATE EXTENSION fails for want of privileges (very normal on a managed
# Postgres, where creating extensions is superuser-only) the whole statement aborts and
# takes the jobs table and every migration down with it. So this runs in its own
# try/except and a failure costs only search speed.
JOBS_TRGM_SQL = """
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS idx_jobs_company_trgm
  ON jobs USING gin (LOWER(company) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_jobs_title_trgm
  ON jobs USING gin (LOWER(title) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_jobs_location_trgm
  ON jobs USING gin (LOWER(COALESCE(location, '')) gin_trgm_ops);
"""

# One row per configured target, rewritten on every scrape run. Exists because the only
# signal a target was broken used to be a WARNING line in a log nobody reads: ~3,100 of
# ~4,960 configured targets produce zero rows, and nothing distinguished "this employer
# genuinely has no open roles" from "this scraper has been throwing for a month". You
# cannot honestly claim to index every job while being unable to name which sources are
# down, so coverage work starts here.
TARGET_HEALTH_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS company_offices (
    id        SERIAL PRIMARY KEY,
    company   TEXT NOT NULL,
    label     TEXT NOT NULL,
    address   TEXT,
    city      TEXT,
    country   TEXT,
    lat       DOUBLE PRECISION NOT NULL,
    lng       DOUBLE PRECISION NOT NULL,
    source    TEXT,
    UNIQUE (company, label)
);
CREATE TABLE IF NOT EXISTS target_health (
    target_id       TEXT PRIMARY KEY,
    name            TEXT,
    scrape_method   TEXT,
    last_run_at     TIMESTAMPTZ,
    last_ok_at      TIMESTAMPTZ,
    status          TEXT,          -- ok | degraded | empty | error | timeout
    jobs_found      INTEGER DEFAULT 0,
    jobs_inserted   INTEGER DEFAULT 0,
    error_message   TEXT,
    consecutive_failures INTEGER DEFAULT 0
);
-- `status = ok` used to mean only "the scraper didn't throw", which is not the same as
-- "this source still works". Microsoft moved its board to a different vendor and the
-- configured target went on returning exactly one row - a Bing search URL - and was
-- recorded ok on every run for weeks. These columns exist so that class of silent drift
-- is detectable: what survived the quality gate, what this target used to be worth, and
-- where its apply links actually point. See classify_health_status().
ALTER TABLE target_health ADD COLUMN IF NOT EXISTS jobs_kept INTEGER DEFAULT 0;
ALTER TABLE target_health ADD COLUMN IF NOT EXISTS jobs_found_max INTEGER DEFAULT 0;
ALTER TABLE target_health ADD COLUMN IF NOT EXISTS apply_host TEXT;
ALTER TABLE target_health ADD COLUMN IF NOT EXISTS prev_apply_host TEXT;
ALTER TABLE target_health ADD COLUMN IF NOT EXISTS degraded_reason TEXT;
CREATE INDEX IF NOT EXISTS idx_target_health_status ON target_health (status);
CREATE INDEX IF NOT EXISTS idx_target_health_fails ON target_health (consecutive_failures DESC);
-- "How many systems were read this week" is on public pages (public_numbers.py).
CREATE INDEX IF NOT EXISTS idx_target_health_ok ON target_health (last_ok_at, scrape_method);

-- Audit trail for automated repairs. Every unattended change to targets.json lands here
-- with the config it replaced, which is what makes an automatic repair safe to run on a
-- cron: a repair that doesn't help can be identified and reverted from this table rather
-- than reconstructed from a diff nobody took.
-- One row per platform whose access terms set a minimum interval between scraping
-- attempts (targets carrying `min_interval_hours`, keyed by `rate_window`). A run claims the
-- window once; every target of that platform in the same run shares the claim, and any
-- other run inside the interval -- cron, `--target`, a dry run -- skips them.
CREATE TABLE IF NOT EXISTS source_windows (
    platform        TEXT PRIMARY KEY,
    last_attempt_at TIMESTAMPTZ NOT NULL,
    run_id          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS target_repairs (
    id              SERIAL PRIMARY KEY,
    target_id       TEXT NOT NULL,
    repaired_at     TIMESTAMPTZ DEFAULT NOW(),
    trigger_status  TEXT,
    trigger_reason  TEXT,
    prev_config     JSONB,
    new_config      JSONB,
    jobs_before     INTEGER DEFAULT 0,
    jobs_after      INTEGER,       -- NULL until the next scrape of this target
    outcome         TEXT           -- pending | improved | no_change | reverted
);
CREATE INDEX IF NOT EXISTS idx_target_repairs_target ON target_repairs (target_id, repaired_at DESC);
CREATE INDEX IF NOT EXISTS idx_target_repairs_outcome ON target_repairs (outcome);
"""

# ---------------------------------------------------------------------------
# MARKET PANEL - the point-in-time record the investment-signal product is built on.
# ---------------------------------------------------------------------------
#
# The `jobs` table cannot answer "how many roles was Nvidia advertising on 12 August".
# It holds one mutable row per posting with `scraped_at` / `last_seen_at`, and
# `last_seen_at` only advances when the scraper actually revisits that target. Trying to
# reconstruct a daily panel from it produces the shape of the CRAWLER, not the employer.
# Measured on live data before this table existed:
#
#     Aug 23  46,658      Aug 29 171,191  <- "peak"
#     Aug 25 106,542      Sep 02  18,568  <- "collapse"
#     Aug 27 148,168      Sep 05  10,490
#
# Nothing happened in the labour market on 2 September; that is the tail of postings
# whose targets had not been re-crawled yet. A signal built on that curve measures our
# own coverage. It is the same "a default masquerading as a finding" trap this codebase
# has hit repeatedly, and for a product sold to funds it would be the whole product.
#
# So the panel is WRITTEN, never inferred: one immutable row per company per day, plus an
# explicit record of whether that company was actually observed. Three properties matter
# more than anything else here, because they are what makes a panel backtestable:
#
#   1. APPEND-ONLY / POINT-IN-TIME. A row states what we believed on that date. It is
#      never revised later, because a series that silently restates history cannot be
#      backtested against - the backtest sees knowledge the trader could not have had.
#   2. ABSENCE IS EXPLICIT. `observed = FALSE` means "we did not look", which is a
#      different fact from `open_roles = 0` ("we looked and they had none"). Collapsing
#      the two manufactures fake hiring freezes, which is precisely the event a fund
#      would trade on.
#   3. COVERAGE IS PART OF THE DATA. `panel_coverage` records what the run actually
#      reached, so any series can be quality-filtered instead of trusted blindly.
MARKET_PANEL_SQL = """
CREATE TABLE IF NOT EXISTS company_daily (
    snapshot_date   DATE NOT NULL,
    company         TEXT NOT NULL,
    -- The headline series: postings we could see open on this date.
    open_roles      INTEGER NOT NULL DEFAULT 0,
    -- Flow, not just stock. Gross opens/closes are what separate "hiring 20 and losing
    -- 20" from "static at 20" - the same net number, completely different companies.
    opened          INTEGER NOT NULL DEFAULT 0,
    closed          INTEGER NOT NULL DEFAULT 0,
    -- Mix, for the shift signals: sales-led expansion vs engineering build-out vs a
    -- backfill-only quarter all look identical in a headcount total.
    by_function     JSONB,
    by_seniority    JSONB,
    by_country      JSONB,
    by_city         JSONB,
    by_skill        JSONB,
    -- Median days a posting had been open on this date: a tightness/difficulty proxy
    -- that moves before the headline count does.
    median_age_days NUMERIC(6,1),
    -- FALSE = we did not crawl this employer on this date. See property 2 above.
    observed        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (snapshot_date, company)
);
-- Company time series ("give me Nvidia's last 400 days") is THE access pattern.
CREATE INDEX IF NOT EXISTS idx_company_daily_company ON company_daily (company, snapshot_date DESC);
CREATE INDEX IF NOT EXISTS idx_company_daily_date ON company_daily (snapshot_date DESC);

-- What the run actually reached, per day. Without this a series cannot tell a hiring
-- freeze from a broken scraper, which is the difference between a signal and a lawsuit.
CREATE TABLE IF NOT EXISTS panel_coverage (
    snapshot_date     DATE PRIMARY KEY,
    targets_total     INTEGER NOT NULL DEFAULT 0,
    targets_attempted INTEGER NOT NULL DEFAULT 0,
    targets_ok        INTEGER NOT NULL DEFAULT 0,
    companies_observed INTEGER NOT NULL DEFAULT 0,
    jobs_active       INTEGER NOT NULL DEFAULT 0,
    -- Fraction of configured targets that produced a healthy read. Any series crossing a
    -- day below the caller's threshold should be treated as interpolated, not measured.
    coverage_ratio    NUMERIC(5,4),
    notes             TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
-- Stated visa sponsorship per day (market_panel: never the inferred likelihood).
ALTER TABLE company_daily ADD COLUMN IF NOT EXISTS by_visa JSONB;
ALTER TABLE company_daily ADD COLUMN IF NOT EXISTS by_country_visa JSONB;
-- How completely the employer's boards were read that day (market_panel.READ_STATES). NULL on
-- every day before the column existed: unknown, never back-filled.
ALTER TABLE company_daily ADD COLUMN IF NOT EXISTS read_state TEXT;
ALTER TABLE panel_coverage ADD COLUMN IF NOT EXISTS read_states JSONB;

-- Whether what we read, or how, changed for the employer that day (target_reads.reader_hash).
ALTER TABLE company_daily ADD COLUMN IF NOT EXISTS reader_changed BOOLEAN;
CREATE INDEX IF NOT EXISTS idx_company_daily_reader_changed ON company_daily (snapshot_date, company) WHERE reader_changed;

-- Every read of every board, one row each: target_health keeps only the latest, so a past change
-- could not be told apart from a change in our reading. Older than 60 days, one row per board
-- and day is kept (market_panel.roll_up_reads).
CREATE TABLE IF NOT EXISTS target_reads (
    target_id      TEXT NOT NULL,
    run_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    day            DATE NOT NULL DEFAULT CURRENT_DATE,
    status         TEXT NOT NULL,          -- ok | empty | degraded | error | timeout
    jobs_found     INTEGER,
    jobs_kept      INTEGER,
    fetched        INTEGER,                -- postings read from the vendor, before our own filters
    reported_total INTEGER,                -- how many the vendor says it has
    capped         BOOLEAN NOT NULL DEFAULT FALSE,
    duration_s     REAL,
    source_group   TEXT,                   -- the vendor, or the one feed
    reader_hash    TEXT,                   -- the board's config and its reader's code
    PRIMARY KEY (target_id, run_at)
);
-- What the quality gate refused, by reason, with a few of the titles: {"link": 2, "title": 5, "titles": ["..."]}.
ALTER TABLE target_reads ADD COLUMN IF NOT EXISTS dropped JSONB;
CREATE INDEX IF NOT EXISTS idx_target_reads_day ON target_reads (day);

-- Overnight jumps nobody believes until somebody looks (hiring_signals.is_step). 'checking' until
-- the pages behind them answer; 'employer' puts the change back, 'ours' keeps it out for good.
CREATE TABLE IF NOT EXISTS panel_steps (
    company       TEXT NOT NULL,
    snapshot_date DATE NOT NULL,
    before_roles  INTEGER NOT NULL,
    after_roles   INTEGER NOT NULL,
    status        TEXT NOT NULL DEFAULT 'checking',
    checked       INTEGER NOT NULL DEFAULT 0,
    confirmed     INTEGER NOT NULL DEFAULT 0,
    decided_at    TIMESTAMPTZ,
    PRIMARY KEY (company, snapshot_date)
);

-- One version per panel day, moved by ANY write to that day's company_daily rows, whoever makes
-- it (the snapshot, a repair script, a hand-typed UPDATE). The whole-market series keeps its
-- per-day results against these versions (intel._market_rows): a day that did not change is
-- never read again, and one that did can never be served stale.
CREATE SEQUENCE IF NOT EXISTS panel_version_seq;
CREATE TABLE IF NOT EXISTS panel_versions (
    snapshot_date DATE PRIMARY KEY,
    version       BIGINT NOT NULL DEFAULT nextval('panel_version_seq')
);
CREATE OR REPLACE FUNCTION panel_touch() RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
    IF TG_OP = 'TRUNCATE' THEN
        DELETE FROM panel_versions;
        RETURN NULL;
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') THEN
        INSERT INTO panel_versions (snapshot_date)
        SELECT DISTINCT snapshot_date FROM new_rows ORDER BY 1
        ON CONFLICT (snapshot_date) DO UPDATE SET version = nextval('panel_version_seq');
    END IF;
    IF TG_OP IN ('DELETE', 'UPDATE') THEN
        UPDATE panel_versions SET version = nextval('panel_version_seq')
        WHERE snapshot_date IN (SELECT DISTINCT snapshot_date FROM old_rows);
        DELETE FROM panel_versions v
        WHERE snapshot_date IN (SELECT DISTINCT snapshot_date FROM old_rows)
          AND NOT EXISTS (SELECT 1 FROM company_daily c WHERE c.snapshot_date = v.snapshot_date);
    END IF;
    RETURN NULL;
END $fn$;
CREATE OR REPLACE TRIGGER panel_touch_ins AFTER INSERT ON company_daily
    REFERENCING NEW TABLE AS new_rows FOR EACH STATEMENT EXECUTE FUNCTION panel_touch();
CREATE OR REPLACE TRIGGER panel_touch_upd AFTER UPDATE ON company_daily
    REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows FOR EACH STATEMENT EXECUTE FUNCTION panel_touch();
CREATE OR REPLACE TRIGGER panel_touch_del AFTER DELETE ON company_daily
    REFERENCING OLD TABLE AS old_rows FOR EACH STATEMENT EXECUTE FUNCTION panel_touch();
CREATE OR REPLACE TRIGGER panel_touch_trunc AFTER TRUNCATE ON company_daily
    FOR EACH STATEMENT EXECUTE FUNCTION panel_touch();
-- Days written before the triggers existed. Runs once: afterwards the table is not empty.
INSERT INTO panel_versions (snapshot_date)
SELECT DISTINCT snapshot_date FROM company_daily WHERE NOT EXISTS (SELECT 1 FROM panel_versions)
ON CONFLICT DO NOTHING;

-- The whole-market series, one row per day and dimension key: the sums a day contributes, and
-- the versions they were computed from.
CREATE TABLE IF NOT EXISTS market_series_daily (
    dim            TEXT NOT NULL,
    key            TEXT NOT NULL,
    snapshot_date  DATE NOT NULL,
    prev_date      DATE,
    source_sig     TEXT NOT NULL,
    result         JSONB NOT NULL,
    computed_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (dim, key, snapshot_date)
);
"""

# Dated hiring events per employer (company_events.py): written once a day from company_daily, read by
# the private-markets "This week" page and the weekly email. A row states what the detector saw that day.
COMPANY_EVENTS_SQL = """
CREATE TABLE IF NOT EXISTS company_events (
    company          TEXT NOT NULL,
    event_date       DATE NOT NULL,
    type             TEXT NOT NULL,
    magnitude        REAL NOT NULL,
    confidence       TEXT NOT NULL,
    basis            JSONB NOT NULL,
    detector_version INTEGER NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (company, type, event_date)
);
CREATE INDEX IF NOT EXISTS idx_company_events_date ON company_events (event_date DESC);
"""

# Vacancy figures from statistical offices (official_stats.py). A revision is a new row; the earlier value stays.
OFFICIAL_STATS_SQL = """
CREATE TABLE IF NOT EXISTS official_stats (
    source       TEXT NOT NULL,
    series       TEXT NOT NULL,
    region       TEXT NOT NULL,                 -- country:us, state:in-ka
    period       TEXT NOT NULL,                 -- 2026-10, 2026-Q3, 2026
    value        DOUBLE PRECISION NOT NULL,
    rse          REAL,                          -- relative standard error, where the office gives one
    flag         TEXT,
    unit         TEXT NOT NULL,
    url          TEXT NOT NULL,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    checked_at   TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (source, series, region, period, retrieved_at)
);
CREATE INDEX IF NOT EXISTS idx_official_stats_region ON official_stats (region);
"""

# Live progress for the ops console. One row per long-running job (a scrape run today),
# updated by the job itself every few seconds, so the console can draw a progress bar
# without parsing logs. `ops_resources` holds one row per source (a container, the host
# process list), refreshed by a host-side tick because the dashboard container cannot see
# its siblings.
OPS_PROGRESS_SQL = """
CREATE TABLE IF NOT EXISTS ops_runs (
    run_id      TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    label       TEXT,
    status      TEXT NOT NULL DEFAULT 'running',   -- running | finished | failed
    started_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    total       INTEGER DEFAULT 0,
    done        INTEGER DEFAULT 0,
    detail      JSONB
);
CREATE INDEX IF NOT EXISTS idx_ops_runs_kind_started ON ops_runs (kind, started_at DESC);
CREATE TABLE IF NOT EXISTS ops_resources (
    source      TEXT PRIMARY KEY,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    data        JSONB
);
"""

# Phase 0 of EvidenceRank (docs/evidencerank.md): the description text itself, kept OFF the
# hot `jobs` row so the feed index's COPY and every refresh UPDATE stay as narrow as before.
# Descriptions used to be read at ingest and thrown away, so a better tagger could only
# re-read titles and nothing could be learned from text we no longer had. TOAST compresses
# the text; lz4 where the server supports it (PG14+ built with lz4), pglz otherwise.
# `evidence` is the EvidenceRank trace for the tags written with this text.
JOB_DESCRIPTIONS_SQL = """
CREATE TABLE IF NOT EXISTS job_descriptions (
    fingerprint  TEXT PRIMARY KEY,
    description  TEXT NOT NULL,
    desc_sha1    TEXT NOT NULL,
    chars        INTEGER NOT NULL,
    source       TEXT NOT NULL DEFAULT 'ingest',
    evidence     JSONB,
    stored_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    changed_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
DO $$ BEGIN
    ALTER TABLE job_descriptions ALTER COLUMN description SET COMPRESSION lz4;
EXCEPTION WHEN others THEN NULL;
END $$;
""" + """
-- Every earlier text of a posting (description_store.py, docs/corpus.md "Versions in the database").
-- job_descriptions keeps the current text; an edit moves the old one here, once per distinct text,
-- usually as the few lines that differ from the text that replaced it (base_sha, found through base_fp).
CREATE TABLE IF NOT EXISTS jd_texts (
    sha         BYTEA PRIMARY KEY,
    base_sha    BYTEA,
    base_fp     TEXT,
    body        TEXT NOT NULL,
    chars       INTEGER NOT NULL,
    first_seen  TIMESTAMPTZ NOT NULL,
    moved_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
DO $$ BEGIN
    ALTER TABLE jd_texts ALTER COLUMN body SET COMPRESSION lz4;
EXCEPTION WHEN others THEN NULL;
END $$;
CREATE INDEX IF NOT EXISTS idx_jd_texts_base_fp ON jd_texts (base_fp) WHERE base_fp IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_jd_texts_moved ON jd_texts (moved_at);
-- One row per edit (and, at a posting's first edit, one for the text it had before): what changed and when.
CREATE TABLE IF NOT EXISTS jd_versions (
    fingerprint   TEXT NOT NULL,
    seen_at       TIMESTAMPTZ NOT NULL,
    sha           BYTEA NOT NULL,
    prev_sha      BYTEA,
    kind          TEXT NOT NULL,             -- first | format | edit | rewrite
    lines_added   INTEGER NOT NULL DEFAULT 0,
    lines_removed INTEGER NOT NULL DEFAULT 0,
    chars_delta   INTEGER NOT NULL DEFAULT 0,
    changes       JSONB,
    source        TEXT,
    PRIMARY KEY (fingerprint, seen_at, sha)
);
CREATE INDEX IF NOT EXISTS idx_jd_versions_seen ON jd_versions (seen_at);
"""

# Liveness (docs/liveness.md): the employer's careers site is the source of truth, so a
# posting it took down must leave the feed before anyone spends a minute applying. Board-level
# diffs (touch_seen + purge_stale_target_listings) cover boards whose scrape succeeded; the
# per-posting checker (liveness.py) covers everything else and the moment of the Apply click.
# Check bookkeeping lives in its own table so a sweep of 100k rows does not rewrite 100k
# `jobs` rows; `jobs` only changes when a posting actually closes.
JOB_LIVENESS_SQL = """
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS closed_at TIMESTAMPTZ;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS closed_reason TEXT;
CREATE TABLE IF NOT EXISTS job_liveness (
    job_id        BIGINT PRIMARY KEY,
    checked_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    state         TEXT NOT NULL,          -- open | closed | unknown
    http_status   INTEGER,
    reason        TEXT,
    unknown_runs  INTEGER NOT NULL DEFAULT 0,
    next_check_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_job_liveness_next ON job_liveness (next_check_at);
"""

# When each board was last read to the end (docs/database.md, "A read writes one row"). Such a read confirms every
# open role of the board at once, so it is one small row here, where it used to rewrite `last_seen_at` on each of
# 800,000 wide `jobs` rows twice a day, and all their indexes with it. `jobs.last_seen_at` is the row's own stamp
# (first seen, reopened, closed, or confirmed by a partial read). Read the true value from the view `jobs_now`: the
# same columns, with last_seen_at = the later of the two. A query that does not use the column pays nothing for the
# join, because Postgres drops it.
BOARD_SEEN_SQL = """
CREATE TABLE IF NOT EXISTS board_seen (
    target_id TEXT PRIMARY KEY,
    seen_at   TIMESTAMPTZ NOT NULL,
    listed    INTEGER NOT NULL DEFAULT 0      -- roles the board listed
) WITH (fillfactor = 70);

DO $do$
DECLARE cols TEXT;
BEGIN
    SELECT string_agg(CASE WHEN column_name = 'last_seen_at'
               THEN 'CASE WHEN j.is_active THEN GREATEST(j.last_seen_at, b.seen_at) ELSE j.last_seen_at END AS last_seen_at'
               ELSE 'j.' || quote_ident(column_name) END, ', ' ORDER BY ordinal_position)
      INTO cols FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'jobs';
    EXECUTE 'CREATE OR REPLACE VIEW jobs_now AS SELECT ' || cols ||
            ' FROM jobs j LEFT JOIN board_seen b ON b.target_id = j.target_id';
END $do$;

-- A role that closes keeps the last time it was really seen, whichever of the many closers closes it.
CREATE OR REPLACE FUNCTION jobs_keep_seen() RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
    NEW.last_seen_at := GREATEST(NEW.last_seen_at, (SELECT seen_at FROM board_seen WHERE target_id = OLD.target_id));
    RETURN NEW;
END $fn$;
CREATE OR REPLACE TRIGGER jobs_keep_seen BEFORE UPDATE OF is_active ON jobs
    FOR EACH ROW WHEN (OLD.is_active AND NOT NEW.is_active) EXECUTE FUNCTION jobs_keep_seen();
"""

# A counter that moves when a role opens, closes or goes: whoever keeps a copy of the live roles (feed_index.LiveIndex) reads one
# number to know whether there is anything new, where it used to read all the ids every time.
JOBS_CHANGED_SQL = """
CREATE SEQUENCE IF NOT EXISTS jobs_change_seq;
CREATE OR REPLACE FUNCTION jobs_changed() RETURNS trigger LANGUAGE plpgsql AS $fn$
BEGIN
    PERFORM nextval('jobs_change_seq');
    RETURN NULL;
END $fn$;
CREATE OR REPLACE TRIGGER jobs_changed_ins AFTER INSERT ON jobs FOR EACH ROW EXECUTE FUNCTION jobs_changed();
CREATE OR REPLACE TRIGGER jobs_changed_del AFTER DELETE ON jobs FOR EACH ROW EXECUTE FUNCTION jobs_changed();
CREATE OR REPLACE TRIGGER jobs_changed_upd AFTER UPDATE OF is_active ON jobs
    FOR EACH ROW WHEN (OLD.is_active IS DISTINCT FROM NEW.is_active) EXECUTE FUNCTION jobs_changed();
"""

# Append-only log of every benchmark and sweep that could end up in a publication
# (research_ledger.py, research/README.md). `payload` holds the whole entry as written to JSONL.
# Which numbered steps of migrate.py ran here and when. Also in the schema so that intel.change_log can read a date from it
# on a database no deploy has touched yet.
MIGRATIONS_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (step INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), ms INTEGER);
"""

RESEARCH_LEDGER_SQL = """
CREATE TABLE IF NOT EXISTS research_ledger (
    id        BIGSERIAL PRIMARY KEY,
    at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    kind      TEXT NOT NULL,
    git_sha   TEXT,
    code_hash TEXT,
    runner    TEXT,
    payload   JSONB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_research_ledger_kind ON research_ledger (kind, at DESC);
"""

# The Hiring Index track record (hiring_index.py): what was published on a day, and the issue
# for a completed month, written once and never rewritten (ON CONFLICT DO NOTHING).
HIRING_INDEX_SQL = """
CREATE TABLE IF NOT EXISTS hiring_index_published (
    kind         TEXT NOT NULL,          -- 'daily' | 'month'
    key          TEXT NOT NULL,          -- '2026-12-13' | '2026-11'
    payload      JSONB NOT NULL,
    published_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (kind, key)
);
"""

# Full jobs-table setup in one shot (CREATE + migrations + indexes) for callers that
# just want everything applied in one cursor.execute().
JOBS_FULL_SCHEMA_SQL = (
    JOBS_TABLE_SQL + JOBS_TABLE_MIGRATIONS_SQL + ROLE_SOURCES_SQL + JOBS_INDEXES_SQL + TARGET_HEALTH_TABLE_SQL
    + MARKET_PANEL_SQL + COMPANY_EVENTS_SQL + OFFICIAL_STATS_SQL + OPS_PROGRESS_SQL + JOB_DESCRIPTIONS_SQL + JOB_LIVENESS_SQL + RESEARCH_LEDGER_SQL
    + HIRING_INDEX_SQL + BOARD_SEEN_SQL + JOBS_CHANGED_SQL + MIGRATIONS_SQL
)


def apply_jobs_schema(conn, log, tries: int = 40, wait: str = "2s", pause: float = 3.0) -> bool:
    """Apply the two scripts above when they changed since the last time; True when they ran.

    An ALTER TABLE takes an exclusive lock before it looks whether the column is there. Behind any long
    read of `jobs` it waits, and every query that comes after waits behind it: on 30 Dec 2026 a release that
    added one small table elsewhere stopped the site for five minutes. So a script that is already in is not
    run, and one that is not asks for its lock for `wait` at a time and lets the others through in between.
    """
    import hashlib
    import os
    import time

    import psycopg2
    want = hashlib.sha256((JOBS_FULL_SCHEMA_SQL + JOBS_TRGM_SQL).encode("utf-8")).hexdigest()
    was = conn.autocommit
    if not was:
        conn.rollback()
    conn.autocommit = False
    try:
        for attempt in range(1, tries + 1):
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT set_config('lock_timeout', %s, true)", (wait,))
                    cur.execute("SELECT to_regclass('public.schema_meta') IS NOT NULL")
                    if not cur.fetchone()[0]:
                        cur.execute("CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT,"
                                    " updated_at TIMESTAMPTZ DEFAULT NOW())")
                    cur.execute("SELECT value FROM schema_meta WHERE key = 'jobs_schema'")
                    row = cur.fetchone()
                    if row and row[0] == want and not os.getenv("FORCE_SCHEMA_INIT"):
                        conn.rollback()
                        return False
                    # Two shards and the dashboard take these locks in different orders: one at a time.
                    cur.execute("SELECT pg_advisory_xact_lock(727401)")
                    cur.execute(JOBS_FULL_SCHEMA_SQL)
                    cur.execute("INSERT INTO schema_meta (key, value) VALUES ('jobs_schema', %s)"
                                " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()", (want,))
                conn.commit()
                break
            except (psycopg2.errors.LockNotAvailable, psycopg2.errors.DeadlockDetected) as e:
                conn.rollback()
                if attempt == tries:
                    raise
                log.info("jobs schema waits for a free moment (%d of %d): %s", attempt, tries, str(e).splitlines()[0])
                time.sleep(pause)
        # Its own failure domain: CREATE EXTENSION is for superusers on many servers. Without it search is slower.
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT set_config('lock_timeout', '30s', true)")
                cur.execute(JOBS_TRGM_SQL)
            conn.commit()
        except psycopg2.Error as e:
            conn.rollback()
            log.warning("pg_trgm search indexes unavailable (%s) - text search will fall back to sequential scans", e)
        return True
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.autocommit = was
