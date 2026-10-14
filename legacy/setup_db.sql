-- Database: hr_os

-- 1. Company Intelligence Table
-- Stores persistent research about companies to avoid re-scraping/re-analyzing.
CREATE TABLE IF NOT EXISTS company_intelligence (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) UNIQUE NOT NULL,
    domain VARCHAR(50) CHECK (domain IN ('software', 'hardware', 'hybrid', 'any')),
    tech_stack_json JSONB, -- e.g., {"backend": "Go", "embedded": "RTOS", "frontend": "React"}
    culture_tone VARCHAR(50), -- e.g., 'professional', 'startup', 'academic'
    values_json JSONB, -- extracted company values for cover letter alignment
    last_researched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Credentials Vault
-- Stores site-specific login details (e.g., Workday, Lever user accounts).
CREATE TABLE IF NOT EXISTS credentials_vault (
    id SERIAL PRIMARY KEY,
    domain VARCHAR(255) NOT NULL, -- e.g., 'myworkdayjobs.com'
    company_id INT REFERENCES company_intelligence(id),
    username VARCHAR(255) NOT NULL,
    password_encrypted TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 3. Application Tracker
-- The core table tracking every job application.
CREATE TABLE IF NOT EXISTS applications (
    id SERIAL PRIMARY KEY,
    company_id INT REFERENCES company_intelligence(id),
    job_url TEXT UNIQUE NOT NULL,
    job_title TEXT,
    track_used VARCHAR(50) CHECK (track_used IN ('software_ai', 'hardware_systems')),
    status VARCHAR(50) DEFAULT 'queued', -- 'queued', 'applied', 'interview', 'rejected', 'offer', 'ghosted'
    resume_path TEXT, -- Local path to the generated PDF for this specific application
    cover_letter_path TEXT, -- Local path to the generated Cover Letter PDF
    portal_credentials_id INT REFERENCES credentials_vault(id),
    match_score DECIMAL(5, 2), -- 0-100 score of resume vs JD
    applied_at TIMESTAMP,
    last_updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 4. Outreach Logs
-- Tracks warm outreach messages sent to recruiters/engineers.
CREATE TABLE IF NOT EXISTS outreach_logs (
    id SERIAL PRIMARY KEY,
    application_id INT REFERENCES applications(id),
    contact_name TEXT,
    contact_role TEXT, -- 'Recruiter', 'Engineering Manager', 'Alumni'
    contact_profile_url TEXT,
    channel VARCHAR(50), -- 'linkedin', 'email', 'twitter'
    message_content TEXT,
    status VARCHAR(50) DEFAULT 'sent', -- 'sent', 'replied', 'converted'
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Learned Keywords
-- Stores keywords extracted from JDs to improve non-LLM tailoring over time.
CREATE TABLE IF NOT EXISTS learned_keywords (
    keyword TEXT PRIMARY KEY,
    track VARCHAR(50) CHECK (track IN ('software_ai', 'hardware_systems', 'general')),
    frequency INT DEFAULT 1,
    last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_company_name ON company_intelligence(name);
CREATE INDEX IF NOT EXISTS idx_app_status ON applications(status);
CREATE INDEX IF NOT EXISTS idx_app_url ON applications(job_url);