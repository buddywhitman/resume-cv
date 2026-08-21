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
"""

JOBS_INDEXES_SQL = """
CREATE INDEX IF NOT EXISTS idx_jobs_scraped_at ON jobs(scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_reviewed ON jobs(reviewed);
CREATE INDEX IF NOT EXISTS idx_jobs_target_id ON jobs(target_id);
CREATE INDEX IF NOT EXISTS idx_jobs_active_scraped ON jobs (is_active, scraped_at DESC);
CREATE INDEX IF NOT EXISTS idx_jobs_domain ON jobs (industry_domain);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs (company);
CREATE INDEX IF NOT EXISTS idx_jobs_role_type ON jobs (role_type);
"""

# Full jobs-table setup in one shot (CREATE + migrations + indexes) for callers that
# just want everything applied in one cursor.execute().
JOBS_FULL_SCHEMA_SQL = JOBS_TABLE_SQL + JOBS_TABLE_MIGRATIONS_SQL + JOBS_INDEXES_SQL
