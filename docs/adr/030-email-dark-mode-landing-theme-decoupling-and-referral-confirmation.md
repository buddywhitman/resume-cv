---
type: note
title: "030 email dark mode landing theme decoupling and referral confirmation"
---

# ADR 030 - Email Dark Mode, Landing Theme Decoupling, and Onboarding Referral Flow

Status: accepted
Date: 2026-10-09

## Context

Several cross-cutting UX and email delivery regressions were identified across the platform:
1. **Resend Email Asset Rendering & Dark Mode**:
   - Deliveries via Resend were failing to render brand wordmarks (`wordmark-light.png` / `wordmark-dark.png`), falling back to unstyled alt text due to `send_asset()` in `dashboard.py` stripping directory paths (e.g. `brand/`).
   - Email clients forcing dark mode resulted in broken, unstyled inversion because templates were hardcoded to `color-scheme: light` without dark mode stylesheets.
2. **Landing Page Theme Decoupling**:
   - The landing page header previously included a theme toggle (`#landingThemeBtn`) that switched the landing page into dark mode, which conflicted with the intended minimal cream brand aesthetic.
   - Toggling dark mode in the authenticated dashboard persisted across sessions and inadvertently forced the landing page into dark mode.
3. **Onboarding Referral Verification & UX Flow**:
   - When users submitted a referral code during onboarding, there was no visual confirmation indicating whether the code was accepted or rejected.
   - Rejection cases (invalid codes, self-referrals, accounts older than 24 hours) lacked clear feedback and were prone to frustrating redirect loops between `/onboarding/referral` and `/feed`.
4. **Card Component Alignment & Entity Normalization**:
   - Report buttons on expanded feed role cards and tracker cards suffered from distorted aspect ratios and flex wrapping.
   - In-app notifications lacked expandable detail view and clean typography matching the platform design language.
   - Company search suggestions displayed duplicate detection variants (e.g. "TCS" vs "Tata Consultancy Services") instead of canonical deduplicated entities.

---

## Decisions

### 1. Asset Delivery & Email Responsive Dark Mode
- **Asset Path Resolution (`dashboard.py`)**:
  - Updated `send_asset()` to safely resolve subdirectories (e.g. `brand/wordmark-light.png`) while strictly guarding against path traversal (`..`).
  - Added unit test verification in `test_static_assets_e2e.py`.
- **Email Dark Mode Architecture (`digest.py`, `campaign_email.py`, `data_export.py`, `role_alerts.py`)**:
  - Defined `EMAIL_DARK_MODE_CSS` with `:root { color-scheme: light dark; }`, `@media (prefers-color-scheme: dark)`, and Outlook `[data-ogsc]` overrides.
  - Implemented dual-mode header letterhead in `header_html()` with responsive light/dark wordmark images (`WORDMARK_LIGHT_URL`, `WORDMARK_DARK_URL`) and typography fallbacks.
  - Applied `.email-bg`, `.email-card`, `.email-title`, `.email-text-main`, `.email-text-muted`, and `.email-btn-primary` utility classes across all templates.

### 2. Landing Page Strict Light Mode Isolation
- **Theme Toggle Removal**:
  - Removed `#landingThemeBtn` from the landing page header and mobile hamburger menu.
  - Retained `#themeBtn` strictly inside the authenticated dashboard header.
- **CSS Isolation**:
  - Locked `#view-landing` to `color-scheme: light !important` with explicit light palette tokens (`--bg`, `--surface`, `--text`, `--ink`, `--cream`, `--bd`) overriding `:root[data-theme="dark"]`.
- **Runtime Theme Segregation**:
  - Script in `<head>` only applies saved dark theme on authenticated app routes (`/feed`, `/intel`, `?e2e_bypass=1`).
  - On landing routes, `data-theme="light"` is enforced synchronously to avoid dark flashes.
  - Dashboard dark theme is stored in `guaq.dashboard_theme` and applied upon `enterApp()`.

### 3. Onboarding Referral Confirmation Dialog & Feedback Loop
- **Backend Verification (`/api/user/onboarding`)**:
  - Evaluates referral code validity, account age (within 24 hours of creation), paid status, and self-referral checks.
  - Returns structured `referral` payload containing `{ submitted: bool, status: string, message: string }`.
- **Frontend Dialog `#shReferralConfirm` (`dashboard_template.html`)**:
  - **Accepted**: Displays visual success confirmation dialog ("🎉 Referral code accepted!") and smoothly navigates to the feed.
  - **Account Too Old (>24h)**: Completes onboarding to `/feed` while presenting an informational dialog explaining the 24-hour limit for referral bonuses without blocking job access.
  - **Validity Issues (`invalid_code`, `self_referral`, `already_used`)**: Empties the referral code input (`#obReferral`), retains the user on the referral step, and presents a rejection dialog with the specific reason, allowing them to retry or skip.

### 4. UI Alignment & Entity Deduplication
- **Button Aspect Ratio**: Locked report button dimensions (`.repbtn`, `.btn-rep-trk`) to 1:1 aspect ratio with `flex-shrink: 0` and `aspect-ratio: 1`, preventing vertical collapse.
- **In-App Notifications**: Added `#shNotifDetail` floating modal with expandable content and right-aligned "Mark read" button.
- **Canonical Company Search**: Search suggestion dropdowns resolve detection aliases to canonical names (`entities.canonical_name`) and deduplicate cards.

---

## Consequences

- Email clients in both light and dark modes display crisp, correctly themed headers and layouts with zero 404s.
- Landing page maintains its intended minimal cream design regardless of user or system theme preferences.
- Referral onboarding provides transparent, predictable feedback with zero redirect confusion or user entrapment.
- Full test suite (2,018 tests) verified green.
