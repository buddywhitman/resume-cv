# Resume & 24/7 Job Monitoring Platform

A centralized repository for managing professional profiles (Resumes/CVs) and an automated 24/7 job monitoring & application tracking engine.

---

## 📌 Repository Overview

This repository serves two primary purposes:
1. **LaTeX Resume Master Hub**: High-quality LaTeX source files for tailored technical resumes across Software Engineering, Systems/Low-Level, Hardware/Embedded, Applied AI, and Quantitative Finance.
2. **Automated ATS Job Monitoring Engine**: A high-performance, 24/7 scraping pipeline that monitors **1,120+ company job portals** for internships, new-grad, and founding engineer roles, backed by a Mobbin-grade real-time web dashboard.

---

## 📁 Directory Structure

```text
.
├── software-resume.tex      # LaTeX source for SDE & Systems resume
├── hardware-resume.tex      # LaTeX source for Hardware & Embedded resume
├── master/                  # Compiled PDFs and master templates
├── ai/                      # Application targets for AI/ML labs (OpenAI, Anthropic, Scale, etc.)
├── software/                # Application targets for Big Tech & Systems companies
├── hardware/                # Application targets for Semiconductor & Hardware firms
├── embedded/                # Application targets for Embedded Systems & Robotics
├── finance/                 # Application targets for Quantitative Trading & HFT firms
├── bounty/                  # Bug bounty programs & security targets
├── bschools/                # Business schools & postgraduate targets
├── research-govt/           # Government & Academic research labs
├── docs/adr/                # Architecture Decision Records (001 - 006)
└── scraper/                 # 24/7 Job Monitoring Engine & Web Dashboard
    ├── scraper.py           # Core asynchronous scraper engine (1,120+ targets)
    ├── dashboard.py         # Multi-threaded Mobbin/Dribbble dark & light mode dashboard
    ├── audit_targets_coverage.py # Target coverage & database audit tool
    ├── target_resolver.py   # Automatic repository target directory sync
    ├── targets.json         # Master database of target companies and ATS endpoints
    └── deployment/          # Docker Compose, Dockerfile, and systemd units
```

---

## ⚡ Scraper & Job Monitor Engine

The job monitoring engine continuously queries official company job boards without external LLM dependencies, using direct public JSON APIs and headless Chromium (Playwright) fallback rendering.

### Supported ATS Platforms (14+ Integrations)

| ATS / Platform | Scraper Method | Endpoint / Mechanism |
| :--- | :--- | :--- |
| **Greenhouse** | `greenhouse_api` | `boards-api.greenhouse.io/v1/boards/{id}/jobs` |
| **Lever** | `lever_api` | `api.lever.co/v0/postings/{id}` |
| **Ashby** | `ashby_api` | `api.ashbyhq.com/posting-api/job-board/{id}` |
| **Jibe ATS** | `jibe_api` | `{url}/api/jobs` (Atlassian, AMD, etc.) |
| **Eightfold.ai** | `eightfold_api` | `{url}/api/pcsx/search` (Qualcomm, Ericsson, etc.) |
| **SmartRecruiters** | `smartrecruiters_api` | `api.smartrecruiters.com/v1/companies/{id}/postings` |
| **Phenom People** | `phenom_api` | Widget POST search API (Cisco, etc.) |
| **TalentBrew** | `talentbrew_api` | `{url}/search-jobs/results` (Arm, Credit Karma, etc.) |
| **Cohesity** | `cohesity_api` | `cohesity.com/bin/cohesity/open-positions/` |
| **Oracle Cloud HCM** | `oracle_api` | `fa-extu-.../hcmRestApi/resources/latest/...` |
| **Workday** | `workday_api` | CXS JSON endpoints + Playwright fallback |
| **Google & Microsoft** | Custom APIs | Google Careers API & Microsoft GCS API |
| **Aggregators & Social** | Custom scrapers | LinkedIn, Naukri, Reddit (r/hiring, r/forhire), Unstop |
| **Custom Portals** | `playwright_html` | Stealth Playwright DOM extraction |

---

## 🛠️ Performance & UI/UX Highlights

- **Mobbin / Dribbble SaaS Aesthetic**: Handcrafted UI with Light Mode & Dark Mode toggle, micro-interactions, badge indicators, and smooth card grids.
- **Location Scope Filtering**: Toggle between **🇮🇳 Local (India: Bangalore, Hyderabad, Pune, Mumbai, Delhi NCR)** and **🌐 International (US, EU, UK, Remote Global, Visa Sponsored)**.
- **Clerk Auth & User Preferences**: Integrated Clerk authentication linked to local Postgres user profiles and onboarding preferences (`users`, `user_preferences`).
- **Razorpay Paywall & 20-Role Preview**: 20-role preview feed for free users with Razorpay Checkout modal for Pro access.
- **Developer Bypass Mode**: Automatic dev mode (`ENABLE_DEV_BYPASS=true` or missing live keys) with a one-click "Dev Bypass: Unlock Free Pro" toggle so active development is never blocked.
- **Zombie Process Protection**: Docker container init (`tini`) as PID 1 alongside post-run process reaping (`pkill`), eliminating `<defunct>` Chromium memory/swap leaks.

---

## 🚀 Quick Start Guide

### 1. Run Target Coverage Audit

```bash
python scraper/audit_targets_coverage.py
```

### 2. Launch Dashboard Server

```bash
python scraper/dashboard.py --port 8050
# Open http://localhost:8050 in your browser
```

### 3. Run Scraper Locally

```bash
# Dry run single target
python scraper/scraper.py --dry-run --target stripe

# Dry run full target database
python scraper/scraper.py --dry-run
```

---

## 📄 License & ADRs

- Decision records available in `docs/adr/` (ADR 001 - 006).
- See `LICENSE` for repository usage terms.
