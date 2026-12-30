---
type: note
title: "006 location filters ui overhaul auth and payments"
---

# ADR 006: Location Scope Filters, Mobbin-Grade UI/UX, Clerk Auth, Razorpay Paywall & Dev Bypasses

## Context
The Job Scraper Dashboard monitors 1,120+ company targets globally. Users require clear distinction between local Indian positions (Bangalore, Hyderabad, Pune, Mumbai, Delhi NCR, Chennai) and international opportunities (US, EU, UK, Remote Global, Visa Sponsored). Additionally, monetizing access beyond preview limits requires authentication, subscription paywalls, onboarding flows, and developer bypass modes for un-blocked active development.

## Decisions

1. **Location Scope Classification**:
   - Added regex classification for India locations (`INDIA_LOCATION_RE`) vs International locations.
   - Introduced `location_scope` filter parameter (`local`, `international`, `all`) to `/api/jobs` and `/api/stats`.

2. **Mobbin / Dribbble SaaS UI & Theme System**:
   - Implemented a CSS design system with CSS custom properties (`--bg-page`, `--bg-card`, `--accent`, `--border-subtle`).
   - Integrated Light Mode & Dark Mode toggle with persistent `localStorage` theme memory.
   - Designed interactive segmented controls, location badges (🇮🇳 India Local vs 🌐 International), status tabs, track filters, and live search.

3. **Clerk Auth & Postgres Schema**:
   - Auto-created Postgres tables: `users`, `user_preferences`, `subscriptions`.
   - Linked Clerk authentication credentials to local user records and user preferences.

4. **Razorpay Payments & 20-Role Paywall**:
   - Restricted non-Pro users to a 20-role preview feed.
   - Integrated Razorpay Checkout SDK for subscription unlocking (`/api/payment/create-order` & `/api/payment/verify`).

5. **Developer Bypass & Safe Mocks**:
   - Introduced `ENABLE_DEV_BYPASS` mode (active when live keys are not set or when dev bypass is toggled).
   - Added a "Dev Bypass: Unlock Free Pro" button allowing developers to test Pro features without live payment credentials.

## Consequences
- Clean separation between Indian and global remote/international roles.
- Modern, responsive, non-AI-looking UI/UX for user interactions.
- Paywall infrastructure ready for production deployment with safe local developer bypasses.
