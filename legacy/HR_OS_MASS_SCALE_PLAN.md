---
type: note
title: "HR OS MASS SCALE PLAN"
---

# HR-OS Mass Scale & Universal Coverage Plan

**Objective:** Achieve 100% autonomous discovery, tailoring, and application submission (up to the final submit button) for:
1.  **Big Tech Portals:** Meta, Amazon, Apple, Netflix, Google, OpenAI.
2.  **All Companies:** Listed in `embedded/`, `finance/`, `hardware/`, `platforms/`, `software/`, and `research-govt/` directories.

## 1. The Challenge
The target sites vary from simple static boards (Lever/Greenhouse) to highly complex Single Page Applications (SPAs) with Shadow DOMs, anti-bot protections, and mandatory account creation flows (Workday, Oracle).

## 2. Strategy: The "Universal" Engine

We cannot hardcode 500+ scrapers. We need a **Heuristic-First** approach with **Custom Overrides** for the giants.

### A. Discovery Layer (`career_crawler.py`)
*   **Standard Mode:** Google Dorking (`site:lever.co "Company"`) - *Already implemented.*
*   **Big Tech Mode:** Custom Playwright handlers for specific domains (`metacareers.com`, `jobs.apple.com`).
    *   *Improvement Needed:* Switch from brittle CSS selectors to **Semantic Selectors** (ARIA labels, Roles) to handle obfuscated React code.
*   **Fallback Mode:** "Visual" Crawling. If specific selectors fail, scan for links containing "Job", "Career", "Apply" and keywords like "Intern".

### B. Application Layer (`stealth_applicant.py`)
*   **Form Filler:** `SmartFiller` class (Already implemented).
*   **Account Manager (New):** A module to detect "Sign In / Create Account" flows.
    *   *Logic:* If "Email" + "Password" + "Create Account" button found -> Generate Credentials -> Store in DB -> Login -> Continue.
*   **Navigation Agent:** A loop that handles "Next", "Continue", and "Review" steps until it sees "Submit".

## 3. Directory Iteration
We need a script to walk the filesystem, load every company name, and feed it into the engine.

## 4. Implementation & Testing Roadmap

### Phase 1: Hardening "Big Tech" Discovery
*   Refactor `career_crawler.py` to use semantic selectors (more robust against UI changes).
*   Add **Debug Snapshots**: Save HTML/PNG on failure to diagnose why Meta/Apple failed.

### Phase 2: The Account Manager
*   Update `stealth_applicant.py` to detect and handle Account Creation screens (common in Finance/Old Tech).

### Phase 3: Mass Verification
*   Create `mass_verification.py` to:
    1.  Read all directories.
    2.  Queue jobs.
    3.  Run Discovery.
    4.  Run Dry-Run Application (Stop before Submit).
    5.  Log Success/Failure rates by Industry/ATS.

---

## 5. Execution Context
This document serves as the anchor. Future steps will reference "Phase X" of this plan.
