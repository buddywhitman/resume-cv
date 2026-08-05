# Resume Master Hub & Universal 24/7 Off-Campus Job Ingestion Platform

A centralized repository for managing professional profiles (Resumes/CVs) and an automated 24/7 universal off-campus job monitoring & candidate eligibility engine indexing **30,000+ live open positions** across **4,962+ global target companies** and multi-source job feeds.

---

## 📌 Mission & Platform Vision

To put **every single live job that exists online across all MNCs, GCCs, and startups** within 6 hours of posting into the hands of every student and professional—strictly filtered to the exact roles they are qualified for based on their domain, graduation batch year (2024–2028), experience level (0 to 10+ YOE), work authorization (Visa Sponsorship / H1B), and location preference.

---

## 🚀 Core Engine Capabilities

### 1. Zero-Loss Universal Ingestion Engine
- **Deterministic 6-Hour Refresh SLA**: Scrapes **4,962 target MNC portals** across 17 ATS platforms (Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Eightfold, Phenom, Oracle, Jibe, SuccessFactors, etc.) alongside global job feeds (WeWorkRemotely, RemoteOK, Remotive, Jobspresso, Arbeitnow, HackerNews, Reddit).
- **Auto-Purging Lifecycle Management**: Closed or delisted roles are automatically marked `is_active = FALSE` when removed from parent company portals.
- **256-Bit MD5 Fingerprint Deduplication**: Guarantees zero duplicate postings across feeds.

### 2. Intelligent Non-AI Multi-Attribute Parameterization
- **Primary Industry Domains**: Business/Product/Sales (22,913+ roles), Technology/AI (4,106+ roles), Quant Finance/HFT (1,169+ roles), Supply Chain/Logistics (686+ roles), Consulting (562+ roles), Design/Media (475+ roles), Law/Policy (387+ roles), Life Sciences/Pharma (120+ roles).
- **Experience & Batch Segmentation**: Internships (1st/2nd/3rd/final year), New Grad (0-1 YOE, 2024–2028 batches), Junior (1–3 YOE), Mid (3–5 YOE), Senior (5+ YOE).
- **Multi-Market Location Scope**: India Local (1,657+ roles), US Local (4,939+ roles), UK Local (575+ roles), Europe Local (1,163+ roles), Singapore Local (384+ roles), Global Remote (21,700+ roles).
- **Work Authorization & Visa Support**: Direct regex detection of `Visa Sponsorship Available`, `H1B Transfer Supported`, `STEM OPT Eligible`.

### 3. Referral Contact Dorking Engine
- **Targeted Professional Identification**: Generates direct LinkedIn search URLs (`https://www.linkedin.com/search/results/people/...`) and Google Dork queries targeting 1–5 YOE professionals (SDE-2, Senior Analysts, Consultants) who are responsive to cold outreach and senior enough to submit internal HR referral links.
- **Cold DM Outreach Templates**: Auto-generates tailored cold outreach messages per company and domain.

### 4. Levels.fyi Compensation Benchmarking
- **Total Compensation (TC) Estimations**: Embedded compensation estimates (e.g. `$140k - $210k TC`, `₹25L - ₹45L CTC`) based on Levels.fyi benchmark matrices across company tiers (Quant/HFT, Tier-1 Tech, Standard Corporate). Fields are cleanly hidden when confidence is insufficient.

---

## 📁 Repository Structure

```text
.
├── software-resume.tex            # LaTeX source for SDE & Systems resume
├── hardware-resume.tex            # LaTeX source for Hardware & Embedded resume
├── master/                        # Compiled PDFs and master templates
├── docs/adr/                      # Architecture Decision Records (001 - 006)
└── scraper/                       # Universal Job Ingestion & Referral Platform
    ├── scraper.py                 # Core asynchronous scraper engine (4,962 targets)
    ├── dashboard.py               # Real-time multi-market candidate dashboard
    ├── hierarchical_tagger.py     # Hierarchical progressive parameterizer & tagger
    ├── sector_adapters.py         # Multi-domain non-AI regex classification engine
    ├── job_board_aggregator.py    # Multi-source RSS & JSON feed aggregator
    ├── referral_dorking.py        # Referral contact search URL & dork generator
    ├── levels_fyi_benchmark.py    # Levels.fyi compensation benchmarking engine
    ├── fast_deep_ats_scanner.py   # Parallel HTML signature probe for hidden ATS subdomains
    ├── audit_targets_coverage.py  # Comprehensive multi-dimensional audit tool
    ├── targets.json               # Master target directory of 4,962 company portals
    └── deployment/                # Docker Compose, Dockerfile, and systemd units
```

---

## ⚡ Scraper & Platform Architecture (17 ATS Platforms)

| ATS / Platform | Scraper Method | Endpoint / Mechanism |
| :--- | :--- | :--- |
| **Greenhouse** | `greenhouse_api` | `boards-api.greenhouse.io/v1/boards/{id}/jobs` |
| **Lever** | `lever_api` | `api.lever.co/v0/postings/{id}` |
| **Ashby** | `ashby_api` | `api.ashbyhq.com/posting-api/job-board/{id}` |
| **Workday** | `workday_api` | CXS JSON endpoints + Playwright stealth fallback |
| **Jibe ATS** | `jibe_api` | `{url}/api/jobs` (Atlassian, AMD, etc.) |
| **Eightfold.ai** | `eightfold_api` | `{url}/api/pcsx/search` (Qualcomm, Ericsson, etc.) |
| **SmartRecruiters** | `smartrecruiters_api` | `api.smartrecruiters.com/v1/companies/{id}/postings` |
| **Phenom People** | `phenom_api` | Widget POST search API (Cisco, ABB, etc.) |
| **Oracle / Taleo** | `oracle_api` | Oracle HCM REST APIs & Taleo JSON endpoints |
| **SuccessFactors** | `successfactors_api` | SAP SuccessFactors jobs2web endpoints |
| **Multi-Source Feeds**| `job_board_aggregator` | RemoteOK, Remotive, WeWorkRemotely, Jobspresso, Arbeitnow, HN, Reddit |
| **Custom Portals** | `playwright_html` | Stealth Playwright DOM extraction |

---

## 🛠️ Quick Start Guide

### 1. Run Universal Multi-Dimensional Coverage Audit

```bash
python scraper/verify_multi_domain_coverage.py
```

### 2. Run Deep ATS Signature Scanner

```bash
python scraper/fast_deep_ats_scanner.py
```

### 3. Launch Dashboard & Candidate Experience Platform

```bash
python scraper/dashboard.py --port 8050
# Access live at http://localhost:8050
```

---

## 📄 License & ADRs

- Decision records available in `docs/adr/` (ADR 001 - 006).
- See `LICENSE` for repository usage terms.
