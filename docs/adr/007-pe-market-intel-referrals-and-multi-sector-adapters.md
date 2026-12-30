---
type: note
title: "007 pe market intel referrals and multi sector adapters"
---

# ADR 007: PE Market Intelligence, Competitor Peer Benchmarking, Referral Tracking, and Multi-Sector Adapters

## Context
Institutional investors (Hedge Funds, Private Equity, Quants, HFTs) require real-time talent and technology investment signals extracted from corporate hiring postings. Concurrently, users require multi-sector job coverage (Tech, Finance/Quant, Life Sciences/Pharma, Business/Sales), zero-cost resume suitability scoring, OpenClaw-style UI self-serve Telegram notifications, and referral conversion tracking.

## Decisions

1. **PE Market Intelligence Admin Portal (`/admin`)**:
   - Built institutional analytics endpoints (`/api/admin/competitors` & `/api/admin/tech-investments`).
   - Tracks weekly/monthly hiring growth velocity and technology investment signals (Python, C++, CUDA, PyTorch, FPGA, Rust, LLM, Clinical, Trading).
   - Seeded default admin credentials: `admin@marketintel.local` / `MarketIntel2026!Pro`.

2. **User Referral & Affiliate Engine**:
   - Auto-generates unique user referral codes (`referral_code`) stored in `users` and `referrals` Postgres tables.
   - Tracks referral link signups and converted paid Pro subscriptions.

3. **Multi-Sector Modular Pluggable Eligibility Adapters (`scraper/sector_adapters.py`)**:
   - Implemented pluggable domain adapters: `TechAdapter`, `FinanceQuantAdapter`, `LifeSciencesAdapter`, and `BusinessSalesAdapter`.

4. **PDF Resume Suitability Scorer (`scraper/suitability_scorer.py`)**:
   - Built zero-cost TF-IDF + Cosine Vector similarity matcher scoring candidate suitability (0-100%) against job postings.
   - Enables **Sort by Suitability Score** in dashboard.

5. **OpenClaw UI Self-Serve Telegram Notifications (`scraper/telegram_bot.py`)**:
   - Users configure Chat ID and custom alert settings directly inside the UI without editing `.env`.

6. **Stale Listing Purging Engine**:
   - Scraper updates `last_seen_at` on every target scan and marks removed postings as `is_active = FALSE`.

## Consequences
- High-value data monetization engine ready for PE and hedge fund subscriptions.
- Seamless candidate experience with instant suitability sorting and personalized Telegram alerts.
- Stale postings automatically filtered out from active user feeds.
