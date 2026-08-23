"""Single source of truth for the `jobs` table shape, shared by scraper.py (writes) and
dashboard.py (reads + the rest of the app's tables). These used to be two independently
maintained copies that had already drifted — scraper.py's CREATE TABLE didn't know about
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
    employment_type VARCHAR(50) DEFAULT 'full-time',
    certifications  JSONB DEFAULT '[]'::jsonb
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
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS employment_type VARCHAR(50) DEFAULT 'full-time';
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS certifications JSONB DEFAULT '[]'::jsonb;
-- Market scope ('us', 'india', 'remote', 'unspecified', ...) persisted at ingest so the
-- location filter can run in SQL. It used to be derived from the free-text location at
-- read time, which meant filtering happened in Python *after* the row LIMIT — the exact
-- bug that made non-tech domains unreachable (ADR 010) applied to location too.
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS location_scope VARCHAR(24);
-- Eligibility signals the tagger has always produced but nothing persisted, so no user
-- could filter on them. Visa sponsorship in particular is a hard gate for this platform's
-- core audience (India -> global), and work_arrangement replaces a `mode` value that was
-- guessed from the location string alone and came out 99.3% "Onsite".
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS work_arrangement VARCHAR(16);
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS visa_supported BOOLEAN;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS relocation_supported BOOLEAN;
"""

JOBS_INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_jobs_scraped_at ON jobs(scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_reviewed ON jobs(reviewed);
CREATE INDEX IF NOT EXISTS idx_jobs_target_id ON jobs(target_id);
CREATE INDEX IF NOT EXISTS idx_jobs_active_scraped ON jobs (is_active, scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_domain ON jobs (industry_domain);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs (company);
CREATE INDEX IF NOT EXISTS idx_jobs_role_type ON jobs (role_type);
CREATE INDEX IF NOT EXISTS idx_jobs_location_scope ON jobs (location_scope);
CREATE INDEX IF NOT EXISTS idx_jobs_work_arrangement ON jobs (work_arrangement);
CREATE INDEX IF NOT EXISTS idx_jobs_visa ON jobs (visa_supported);
"""

# One row per configured target, rewritten on every scrape run. Exists because the only
# signal a target was broken used to be a WARNING line in a log nobody reads: ~3,100 of
# ~4,960 configured targets produce zero rows, and nothing distinguished "this employer
# genuinely has no open roles" from "this scraper has been throwing for a month". You
# cannot honestly claim to index every job while being unable to name which sources are
# down, so coverage work starts here.
TARGET_HEALTH_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS target_health (
    target_id       TEXT PRIMARY KEY,
    name            TEXT,
    scrape_method   TEXT,
    last_run_at     TIMESTAMPTZ,
    last_ok_at      TIMESTAMPTZ,
    status          TEXT,          -- ok | empty | error | timeout
    jobs_found      INTEGER DEFAULT 0,
    jobs_inserted   INTEGER DEFAULT 0,
    error_message   TEXT,
    consecutive_failures INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_target_health_status ON target_health (status);
CREATE INDEX IF NOT EXISTS idx_target_health_fails ON target_health (consecutive_failures DESC);
"""

# Full jobs-table setup in one shot (CREATE + migrations + indexes) for callers that
# just want everything applied in one cursor.execute().
JOBS_FULL_SCHEMA_SQL = (
    JOBS_TABLE_SQL + JOBS_TABLE_MIGRATIONS_SQL + JOBS_INDEXES_SQL + TARGET_HEALTH_TABLE_SQL
)
