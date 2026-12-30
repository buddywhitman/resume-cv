---
type: note
title: "fettle other products"
---

# Fettle: Teledermatology, Team Thrive, Amor Diagnostics

Three smaller Fettle products. They count toward the **20K+ users across Fettle products**
(grade A). All are private repos (`public: false`): riskier to name or link them.

---

## A. Teledermatology platform (Dr. Attili): LangGraph consultation flow

```yaml
id: fettle-teledermatology
repos: [FettleConnect/fettle_oss_backend (11 of 331 commits), FettleConnect/fettle_oss_frontend (4 of 534)]
also: [FettleConnect/fettle_oss_backend-1 (4 of 6 commits; +2.1K/-0.8K lines, Feb 8-16), FettleConnect/fettle_oss_frontend-1 (4 of 5; +3.9K/-1.2K)]   # the Feb 2026 snapshot where your version lives most cleanly; both commit .env files, so rotate the keys
period: 2026-02-08 -> 2026-02-26 (early architecture); team (fettledevops, Atulya, Harshitha) owns it after
tracks: [ai-eng, llm-apps, backend, healthtech]
tier: B
```

### What it is
A patient chats with an AI about a skin problem. The free phase is educational only. After a
payment (PayPal, later fixed at $49 USD), the AI runs a structured clinical intake with photos.
A dermatologist reviews the case in a doctor portal, where an AI assistant drafts the
diagnosis and plan for the doctor to edit and send.

### Stack
Django 5.2 + DRF, LangGraph `StateGraph` with a checkpointer (MemorySaver in my version;
persistent SQLite/Postgres checkpoints later), LangChain + OpenAI (GPT-4.1 family), Celery +
Redis, S3 (Pillow-optimized symptom images), PayPal REST SDK (server-side order verification),
Google OAuth, Railway deploy (Procfile, `railway.toml`, gunicorn). Frontend: React 18 + Vite,
Tailwind/shadcn, React Query, Supabase magic link + Google auth, Playwright.

### What I built (Feb 2026)
- **Mode state machine on the thread:** `general_education` → `payment_page` → `post_payment_intake` → `dermatologist_review`, plus a `doctor` / `internal-consultation` mode for the doctor portal. Global triggers (`payment_confirmed`, `intake complete`/`DONE`) are failsafes for when the mode lags.
- **"Clinical mode" context purge:** in the doctor consultation flow, strip system prompts and earlier "educational / cannot provide" AI turns from history, inject the structured `intake_data`, and switch the model to clinician-facing output (ICD-10 differentials, drug names and regimens) for the **doctor**, never the patient. *Interview framing:* audience-scoped prompting with a context-purge step, so the model's earlier patient-safe refusals don't anchor the clinician answer. Put that way, it's a deliberate safety boundary rather than a "jailbreak".
- **Multi-thread consultations:** many concurrent and archived threads per patient; on archive, an LLM generates a 3-5 word case title (e.g. "Erythematous rash on back").
- **Unread tracking for doctors:** `is_read` flag, blue-dot indicators, recency sorting.
- **Multimodal intake:** images uploaded, optimized, sent to S3, and passed as `image_url` parts with the text (master prompt v6.0).
- **Doctor-editable master prompt:** `SystemPromptView` lets the dermatologist version the system prompt (v5.2 → v6.0) without a deploy.
- **PayPal verification** server-side (INR, then USD), Google login fixes, Railway deployment.

### What the team did later (don't claim)
`case_agent.py` (a structured case agent with slots: location, onset, progression,
appearance, symptoms, treatments, exposures, history, red_flags; `ready_for_doctor`;
validators that repair unsafe patient-facing output), `prompt_registry.py`, an SSE sync
stream replacing polling, `ai_retry.py`, and ~1,900 lines of tests.

### Bullets
- `[ai-eng][2-line]` Built the first version of a paid teledermatology assistant: a LangGraph state machine (education → payment → AI clinical intake with photos → dermatologist review) with mode-specific prompting and a doctor-only clinical context.
- `[llm][1-line]` Added multi-thread consultations with LLM-generated case titles, doctor unread tracking, multimodal image intake via S3, and a prompt the doctor can version without a deploy.

### Drill
- *Why a state machine around the LLM?* Payment, privacy and visibility rules must be
  deterministic; the LLM only owns the conversational turn. The team later pushed this further
  with the structured case agent.
- *Safety?* Patients never see diagnosis language; that boundary is enforced in code by mode.
  Clinical detail goes only to a licensed doctor, who edits before sending.

---

## B. Team Thrive: corporate wellness platform

```yaml
id: fettle-thrive
repos: [FettleConnect/final_team_thrive_backend (17/75), FettleConnect/final_team_thrive_f_frontend (21/78); desktop is a teammate's]
period: 2025-12-20 -> 2026-06-04
tracks: [full-stack, backend]
tier: C
```

- **Product:** a B2B wellness platform for companies. Roles: admin, HR, employee. Includes video
  content, sessions, therapist consultations, packages, outdoor and cultural activities and their
  bookings, a social feed (posts, comments, likes, saved posts), mental-health assessments with
  AI suggestions, body-composition tracking, support tickets, notifications, and HR analytics.
- **Backend:** Django 5.2 + DRF, **24 models** (User, BodyComposition, Video, Session,
  BookingSession, Therapist, BookingTherapist, Package, OutdoorActivity, BookingOutdoorActivity,
  Post, UserSavedPost, Comment, PostLike, CommentLike, Notification, SupportTicket,
  MentalHealthAssessment, MentalHealthAnswer, AISuggestion, CulturalDemoBooking,
  CulturalActivity, CulturalBooking, Team), a `views.py` of ~5,500 lines, JWT, S3 for video.
- **My work:** the Sprint 3 backend refactor (schema refactor and security fixes; one commit of
  +2,492/-438 in views); restored S3 and frontend-backend sync and fixed auth persistence;
  large-file (video) upload limits; CMS CRUD; request toggles; notification views with null-date
  and timezone handling; JWT header and URL-routing fixes (`APPEND_SLASH` redirect loops). On the
  frontend: the admin-panel refactor, the full Tasks.pdf feature list, company search and
  scheduling, ₹ localization, scrollable dialogs, and cache-busting version bumps.
- **Bullet:** `[full-stack][1-line]` Shipped Sprint 3 of a corporate-wellness platform (24-model Django API + React admin): schema and security refactor, video CMS with S3 uploads, bookings, notifications and HR analytics.
- **Later:** these tables were ported into the unified FastAPI backend's corporate domain
  (see `fettle-unified-backend.md`).

---

## C. Amor Diagnostics: Android diagnostics-booking app

```yaml
id: amor-diagnostics
repo: FettleConnect/amor-diagnostics (5 commits, sole)
period: 2026-06-04
tracks: [mobile, android]
tier: C
```

- **What:** an offline-first Kotlin + Jetpack Compose app for booking diagnostic tests and
  health packages. Three personas: **patient** (phone auth, profile with a DOB picker that blocks
  future dates, family profiles, saved addresses, a catalog with TAT and fasting info, filters,
  pincode serviceability check, order review, promo code, Razorpay with local fallback, native UPI
  `upi://pay` intent); **admin** (catalog and category CRUD, NABL badges, package builder, order
  pipeline, field-staff assignment, report URL upload, refunds on cancellation, analytics:
  revenue, order volume, cancellation risk); **field staff** (orders filtered to their phone).
- **Architecture:** MVVM (`AppViewModel`), repository layer (`AmorRepository`), Room (`AmorDao`,
  schema version 3), Navigation Compose, Coil, Retrofit + Moshi + OkHttp (ready for backend),
  CameraX, Play Services location, DataStore, Accompanist permissions; tests via Robolectric and
  Roborazzi screenshot tests. Migration guides for Supabase, Firebase, KMP and SwiftUI are in
  `docs/`. ~4K lines of Kotlin.
- **Honest scope:** the backend, auth and payments are **mocked locally**. It's a fully modelled
  client, not a live service.
- **Bullet:** `[mobile][1-line]` Built a three-persona Android app (patients, admins, field staff) for diagnostic-test booking in Kotlin/Jetpack Compose with Room, MVVM, Razorpay/UPI checkout and an order-fulfilment pipeline.

---

## Keywords (all three)
LangGraph, LangChain, OpenAI, multimodal LLM, prompt management, state machine, Django, DRF,
JWT, PayPal, S3, Railway, React, Vite, React Query, Supabase auth, Playwright; Kotlin, Jetpack
Compose, Room, MVVM, Retrofit, Moshi, CameraX, Razorpay, UPI; healthtech, telemedicine,
corporate wellness, diagnostics.
