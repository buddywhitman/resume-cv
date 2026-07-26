# Resume & 24/7 Job Monitoring Platform

A centralized repository for managing professional profiles (Resumes/CVs) and an automated 24/7 job monitoring & application tracking engine.

---

## 📌 Repository Overview

This repository serves two primary purposes:
1. **LaTeX Resume Master Hub**: High-quality LaTeX source files for tailored technical resumes across Software Engineering, Systems/Low-Level, Hardware/Embedded, Applied AI, and Quantitative Finance.
2. **Automated ATS Job Monitoring Engine**: A high-performance, 24/7 scraping pipeline that monitors **1,120+ company job portals** for internships, new-grad, and founding engineer roles, backed by a real-time web dashboard.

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
└── scraper/                 # 24/7 Job Monitoring Engine & Web Dashboard
    ├── scraper.py           # Core asynchronous scraper engine (1,120+ targets)
    ├── dashboard.py         # Multi-threaded dark-glassmorphic SPA web dashboard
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

## 🛠️ Performance & Architectural Highlights

- **Multi-Threaded Dashboard Server**: Built with `ThreadingHTTPServer` and 5-second TTL in-memory status caching. Sub-**30ms** API response times; zero Cloudflare 524 host timeouts.
- **Zombie Process Protection**: Integrates Docker container init (`tini`) as PID 1 alongside automated post-run process reaping (`pkill`), completely eliminating `<defunct>` Chromium memory/swap leaks on 24/7 server deployments.
- **Per-Target Bounded Timeouts**: `asyncio.wait_for(..., timeout=45.0)` enforces hard 45-second execution limits per company target, ensuring un-responsive websites never block the master loop.
- **Context Safety**: All browser contexts use `try...finally:` cleanup patterns, preventing V8 heap and file descriptor accumulation over thousands of page evaluations.

---

## 🚀 Quick Start Guide

### 1. Build LaTeX Resumes

```bash
pdflatex software-resume.tex
pdflatex hardware-resume.tex
```

### 2. Run Scraper Locally

```bash
# Install dependencies
pip install playwright psycopg2-binary httpx python-dotenv beautifulsoup4 lxml
playwright install chromium

# Copy environment template
cp scraper/.env.example scraper/.env

# Dry run single target
python scraper/scraper.py --dry-run --target nvidia

# Dry run full target database
python scraper/scraper.py --dry-run
```

### 3. Launch Web Dashboard

```bash
python scraper/dashboard.py --port 8050
# Open http://localhost:8050 in your browser
```

---

## 🐳 24/7 Server Deployment (Docker Compose)

The recommended strategy for continuous 24/7 monitoring on an Ubuntu server:

```bash
# 1. Build and start the container
docker compose -f scraper/deployment/docker-compose.yml up -d --build

# 2. Add cron job for 8-hour execution cycle (crontab -e)
0 */8 * * * docker exec -e SCRAPE_ROLE_TYPE=both job-scraper-dashboard python scraper.py >> /home/buddywhitman/job-alerts/scraper_cron.log 2>&1
```

---

## 📄 License & ADRs

- Decision records available in `docs/adr/`.
- See `LICENSE` for repository usage terms.
