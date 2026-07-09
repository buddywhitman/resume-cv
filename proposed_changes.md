# HR-OS: Autonomous Recruitment Engine - Master Specification

This document outlines the architectural blueprint for upgrading the `hr_os` system.

## 1. System Architecture

The system is a self-hosted, autonomous recruitment engine running on a local Ubuntu server.

### Core Components
*   **Orchestrator:** n8n (Workflow Management)
*   **Intelligence:** **Google Gemini API** (Replacing OpenAI)
    *   `gemini-2.0-flash`: High-speed classification, parsing, and basic scraping.
    *   `gemini-1.5-pro`: Deep reasoning, company research, and resume tailoring.
*   **Database:** PostgreSQL (Port 5432) - Schema: `hr_os`
*   **Action:** Python + Playwright (Stealth Scraping & Form Filling)
*   **Artifacts:** Local LaTeX Compilation (`pdflatex`) using `master/` templates.

---

## 2. Database Schema (PostgreSQL)

The database (conceptually the "Jobs" system) manages the entire lifecycle.

### A. `company_intelligence`
Stores persistent research to minimize API costs and "memory" of companies.
```sql
CREATE TABLE company_intelligence (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) UNIQUE NOT NULL,
    domain VARCHAR(50) CHECK (domain IN ('software', 'hardware', 'hybrid', 'any')),
    tech_stack_json JSONB, -- e.g., {"backend": "Go", "embedded": "RTOS"}
    culture_tone VARCHAR(50), -- 'professional', 'startup', 'academic'
    values_json JSONB, -- extracted company values
    last_researched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### B. `applications` (The Tracker)
Tracks every single application state.
```sql
CREATE TABLE applications (
    id SERIAL PRIMARY KEY,
    company_id INT REFERENCES company_intelligence(id),
    job_url TEXT UNIQUE NOT NULL,
    job_title TEXT,
    track_used VARCHAR(50) CHECK (track_used IN ('software_ai', 'hardware_systems')),
    status VARCHAR(50) DEFAULT 'queued', -- 'queued', 'applied', 'interview', 'rejected', 'offer'
    resume_path TEXT, -- Local path to generated PDF
    cover_letter_path TEXT,
    portal_credentials_json JSONB, -- {user: "pulkit+corp@gmail.com", pass: "..."} (Encrypted)
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### C. `outreach_logs`
Tracks LinkedIn/Email interactions.
```sql
CREATE TABLE outreach_logs (
    id SERIAL PRIMARY KEY,
    application_id INT REFERENCES applications(id),
    contact_name TEXT,
    contact_role TEXT, -- 'Recruiter', 'Engineering Manager'
    channel VARCHAR(50), -- 'linkedin', 'email'
    message_content TEXT,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

---

## 3. Resume Tailoring Engine (Local LaTeX)

**Logic:**
The system selects the base template (`master/software-resume.tex` or `master/hardware-resume.tex`) based on the JD classification.

**Workflow:**
1.  **Read:** n8n reads the `.tex` file content.
2.  **Modify (Gemini 1.5 Pro):**
    *   The LLM analyzes the JD + Company Intelligence.
    *   It generates specific LaTeX replacements for the *Summary*, *Skills*, and *Experience* sections.
    *   *Constraint:* Must maintain the exact LaTeX formatting.
3.  **Write:** Python script saves a temporary file: `/tmp/pulkit_{company}_{track}.tex`.
4.  **Compile:**
    ```bash
    pdflatex -output-directory=/output/path -jobname=pulkit_resume /tmp/pulkit_{company}_{track}.tex
    ```
5.  **Verify:** Check if PDF page count == 1. If not, trigger "Compressor" prompt (Gemini Flash) to shorten bullet points.

---

## 4. Stealth Scraping & Form Filling (Python/Playwright)

Incorporates the "Headless Human" techniques.

**Key Features:**
*   **Angular/React Injection:** Access internal app state to bypass UI-level bot detection (e.g., `angular.element(...).scope().$apply()`).
*   **Stream Download:** For PDFs, use `requests` stream instead of browser rendering.
*   **Stealth Context:**
    *   `navigator.webdriver = undefined`
    *   Randomized User Agents.
    *   **Ghost Cursor:** Bezier curve mouse movements.
    *   **2Captcha/CapSolver Integration:** Auto-solve challenges.

---

## 5. n8n Workflow Logic (Gemini Powered)

### Node 1: Gatekeeper (Gemini 2.0 Flash)
*   **Input:** Job Description Text.
*   **Prompt:** "Extract: Role Title, Company Name, Track (Software/Hardware), Eligibility (Yes/No). Eligibility criteria: [Intern/2026/2027 keywords]. Reject if: [Visa Bans]."

### Node 2: Research & Strategy (Gemini 1.5 Pro)
*   **Input:** Company Name.
*   **Action:**
    *   Check `company_intelligence` DB.
    *   If missing: Perform Google Search (Serper/Google Search Tool).
    *   Analyze Engineering Blog / About Page.
    *   Output: `tech_stack`, `culture_tone`.

### Node 3: The Builder
*   **Action:** Triggers the Local LaTeX Engine described in Section 3.
*   **Action:** Generates Cover Letter (if required) matching `culture_tone`.

### Node 4: The Applicant (Playwright)
*   **Action:** Navigates to `job_url`.
*   **Auth:** Checks DB for existing credentials or creates `pulkit+{company}@gmail.com`.
*   **Fill:** Uses "Ghost Cursor" to fill forms.
*   **Upload:** Uploads the *specific* generated PDF from Section 3.

---

## 6. Implementation Steps

1.  **DB Setup:** Run SQL to create tables in local Postgres.
2.  **Python Script:** Create `resume_builder.py` for LaTeX manipulation and compilation.
3.  **Stealth Module:** Update the Playwright script with the specific anti-detect logic.
4.  **n8n Workflow:** Build the nodes replacing OpenAI calls with **Google Gemini**.
