# Project Context: Resume & Universal 24/7 Off-Campus Job Ingestion Engine

## Overview
This repository serves as a central hub for managing professional profiles (Resumes/CVs) and an automated 24/7 universal off-campus job monitoring engine indexing **30,000+ live open positions** across **4,962+ global target companies** and multi-source job feeds.

## Core Vision & Goal
To put **every single live job that exists online across all MNCs, GCCs, and startups** within 6 hours of posting into the hands of every student and professional—strictly filtered to the exact roles they are qualified for based on their domain, graduation batch year (2024–2028), experience level (0 to 10+ YOE), work authorization (Visa Sponsorship / H1B), and location preference.

## Key Subsystems

### Resume Sources
*   **`software-resume.tex`**: The LaTeX source code for Software Engineering & Systems resumes.
*   **`hardware-resume.tex`**: The LaTeX source code for Hardware & Embedded Engineering resumes.

### Universal Scraper & Referral Platform ([`scraper/`](file:///d:/OneDrive/Documents/repos/resume-cv/scraper))
*   **`scraper.py`**: Asynchronous scraping engine monitoring **4,962 target company portals** across 17 ATS platforms (Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Eightfold, Phenom, Oracle, Jibe, SuccessFactors, etc.).
*   **`job_board_aggregator.py`**: Pluggable multi-source feed aggregator pulling live postings from WeWorkRemotely, RemoteOK, Remotive, Jobspresso, Arbeitnow, HackerNews, and Reddit.
*   **`hierarchical_tagger.py`**: Non-AI progressive parameterizer extracting YOE, graduation batch year (2024–2028), Visa Sponsorship (`H1B`), Relocation Support, Work Arrangement (`remote`/`hybrid`/`on_site`), and Tech Stack.
*   **`referral_dorking.py`**: Automated search dorking and direct LinkedIn URLs (`https://www.linkedin.com/search/results/people/?keywords=...`) targeting 1–5 YOE professionals for cold DM referrals.
*   **`levels_fyi_benchmark.py`**: Levels.fyi compensation benchmarking engine for expected Total Compensation (TC) estimations.
*   **`fast_deep_ats_scanner.py`**: Parallel HTML signature scanner probing DOM nodes and script tags for hidden ATS endpoints.
*   **`dashboard.py`**: Real-time multi-market candidate dashboard.

## Usage

### Building Resumes
```bash
pdflatex software-resume.tex
pdflatex hardware-resume.tex
```

### Running Coverage & Ingestion Engine
```bash
python scraper/verify_multi_domain_coverage.py
python scraper/job_board_aggregator.py
python scraper/dashboard.py --port 8050
```
