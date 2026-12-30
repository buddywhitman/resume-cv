---
type: note
title: "fettle unified backend"
---

# Fettle: Unified Multi-Tenant Backend (FastAPI) + PWA Sync

```yaml
id: fettle-unified-backend
org: fettle
role_held: Designed and wrote sprints 1-5 of the unified backend (6 commits, ~15.5K lines, 195 test functions), then handed off. Also wrote the MediVoice/Transcribe PWA → hospital-backend sync
period: 2026-06-05 (sprints landed); design work late May - early June 2026. PWA sync 2026-04-08
public: false
repos: [FettleConnect/fettle-backend, FettleConnect/pwa-plan (sync only)]
tracks: [backend, platform, data-modeling, swe, forward-deployed]
tier: A
```

## 0. The 30-second version

Fettle had three products on three backends: hospital voice outreach (Django), Team Thrive
corporate wellness (Django), and a dermatology chatbot plus a MediVoice/Transcribe doctor PWA
(Node/Mongo). I designed the **single multi-tenant FastAPI backend** they were merged onto: one
Postgres schema of **38 tables and 69 indexes**, column-based tenancy keyed by `organization_id`
from the JWT, async SQLAlchemy 2.0, Celery workers, per-hospital LiveKit SIP provisioning, and an
idempotent script that ports every legacy Django table. I wrote it in five sprints with **195
test functions** (unit, integration, E2E per persona), then the team took it over. Transcribe
was later merged into it.

## 1. Context

- **Problem:** duplicate auth, users and patients across products; "Amor" hardcoded throughout
  the agent; no way to onboard hospital #2 without a fork.
- **Goal:** add a hospital by inserting a config row (DID, SIP trunk, WhatsApp channel, prompt
  prefix, branding), with no code change.
- **Constraint:** keep the existing React dashboards working during migration, so legacy-shaped
  compatibility routes were needed (`legacy_hospital.py`, `chatbot_compat.py`).

## 2. What I owned vs the team

| Mine (sprints 1-5) | Team (after handoff) |
|---|---|
| FastAPI scaffold, config (pydantic-settings), security (bcrypt + HS256 JWT), DB layer (async engine, session dependency, `TenantMixin`), Alembic initial migration of every domain | Sushant: repo bootstrap, CI/CD and deploy workflows, Docker setup (May 26-27) |
| Domain models: organizations, hospital/corporate configs, unified users, patients, campaigns, outbound/inbound calls, feedback, escalations, community, MediVoice, dermatology, corporate wellness/booking/social, notifications, global configs | Atulya: the Transcribe module (`api/app/transcribe/*`: sessions, live transcription, report context, PDF delivery, observability), repository layer, later fixes |
| Sprint 2: auth API, patient management (Excel/CSV upload, history, filters), dashboard analytics, tenant branding | Team: renamed `api/app/api` → `api/app/views`, migrated the Transcribe PWA |
| Sprint 3: Celery workers, multi-tenant LiveKit dispatch, Vobiz/LiveKit webhooks, MediVoice, agent migration | |
| Sprint 4: remaining hospital endpoints, `scripts/port_legacy_data.py` | |
| Sprint 5: dermatology chatbot API, agent escalation endpoint, schema docs | |
| Production fix commit: containerization, legacy-compat routes, E2E tests | |
| `docs/schema_design.md`, `sprint2_api.md`, `sprint3_workers_and_agent.md`, `sprint4_remaining_endpoints.md` | |
| Wrote the multi-tenancy/FastAPI migration spec in the hospital repo (`multitenancy_agent_feed.md`) and the Django → FastAPI patch-port notes (`unified_migration_notes.md`) | |

## 3. Architecture

```mermaid
flowchart TB
  FE[Hospital dashboard · Thrive web/desktop · Derm chatbot · Transcribe PWA] -->|Bearer JWT<br/>sub, organization_id, role| API
  AG[LiveKit agent] -->|X-Internal-API-Secret| API
  VB[Vobiz webhooks] --> API
  LKW[LiveKit webhooks] --> API
  subgraph API[FastAPI · uvicorn]
    D[deps: get_current_user → get_current_tenant]
    R1[/v1/auth · tenant · patients · calls · escalations · dashboard · inbound · medivoice · chatbot · internal · webhooks/]
    LC[legacy-compat routers<br/>old Django URL shapes]
  end
  API --> DB[(PostgreSQL · SQLAlchemy 2.0 async · psycopg3<br/>38 tables / 69 indexes · Alembic)]
  API --> RQ[(Redis)]
  RQ --> CW[Celery worker<br/>async_to_sync bridges]
  CW --> LKS[LiveKit API<br/>per-tenant SIP trunk + DID]
  CW --> S3[(S3 transcripts)]
  CW --> LLM[OpenRouter analysis]
  CW --> WA[Vobiz WhatsApp]
```

**Stack:** FastAPI ≥0.115, Pydantic v2 + pydantic-settings, SQLAlchemy 2.0 (async), psycopg 3,
Alembic, Celery[redis] 5.4, redis[hiredis], bcrypt, PyJWT, boto3, httpx, uvicorn, asgiref.
Docker Compose with `api`, `agent` (LiveKit runtime) and an `api-test` profile. GitHub Actions:
lint, then tests in Docker (`docker compose --profile test run --rm api-test`), staging deploy
on push to `main`, prod deploy on a published release (envsubst-rendered compose, SSH).

## 4. Design decisions (the drill-worthy part)

| Decision | Alternatives | Why this one |
|---|---|---|
| **Column-based tenancy:** `organization_id` on every domain table via `TenantMixin`, filtered in the app layer | Schema-per-tenant; DB-per-tenant; Postgres RLS | Simple migrations, joins and cross-tenant reporting; 100+ tenants is fine with an index on `organization_id`. RLS skipped to keep query plans simple and debugging obvious |
| **`organization_id` only ever from the JWT**, never from the body | Accept it as a parameter | The frontend can't spoof another tenant; there's no per-request lookup |
| **One `users` table** for superadmin, hospital_admin, hospital_user, doctor, corporate_admin, hr, employee, with role-specific nullable columns and `perm_*` tab flags | Table per role | One auth flow, no JOIN sprawl; perms map one-to-one onto dashboard tabs |
| **`organizations.type`** = hospital / corporate / clinical, plus 1:1 `hospital_configs` / `corporate_configs` | Separate tenant tables per product | One tenant concept across all products |
| **`HospitalConfig`** holds `vobiz_did`, `vobiz_sip_trunk_id`, `whatsapp_channel_id`, `whatsapp_waba_id`, `agent_prompt_prefix`, `branding_json`, reception/pharmacy emails | Hardcoded per hospital | Onboarding is a row. Outbound sends the DID as `X-Caller-DID`, so patients see the hospital's number |
| **Patients merge** `Patient` + `Patient_date`, with `UNIQUE(org, mobile, dept, visit_date)` and nullable `visit_date` | Two tables | Handles both batch and dated imports and dedupes on re-upload |
| **Room metadata carries tenant context** (`organization_id`, `hospital_name`, `agent_prompt_prefix`, `type`, `patient_id`, `campaign_id`, `prompt`) | Agent looks things up | The agent never hardcodes a hospital. Inbound rooms get it injected by a per-DID dispatch rule |
| **Per-hospital SIP provisioning** (`ensure_infrastructure`): creates an `Inbound_{DID}` trunk + `Route_{DID}` dispatch rule, room prefix `inbound_{DID}_`, called by the agent's `infrastructure_guard()` at startup | Manual CLI setup | Self-healing: a wiped LiveKit Redis rebuilds routing on the next boot |
| **Doctor schedules from the DB** via `GET /api/v1/tenant/doctors` | Static `doctors.json` | Always reflects the current roster per tenant |
| **`livekit_call_id`** replaces `vapi_id`; Vobiz correlation via the `X-VH-CorrelationId` SIP header | | Matches what actually exists now |
| **Three auth modes:** user JWT, patient JWT (`role=patient`, derm chatbot), `X-Internal-API-Secret` (agent only; never in a JWT) | One JWT for all | Least privilege for the agent process |
| **Celery calls async SQLAlchemy through `asgiref.async_to_sync`** | Sync engine in workers | One ORM and one model set |
| **Legacy-compat routers** (old Django URL and response shapes) | Big-bang frontend rewrite | Dashboards kept working during the cutover |
| **`branding_json.broadcast_text`** | New table | YAGNI for a single string |

## 5. Data model (38 tables)

- **Tenant:** `organizations`, `hospital_configs`, `corporate_configs`, `global_configs`
- **Identity:** `users` (bcrypt hash, role, `perm_patient_engagement` / `community` / `revisit` / `escalation` / `calllog` / `upload` / `pdf`, doctor fields such as `availability_json`, `consultation_fee NUMERIC(10,2)`, employee fields)
- **Hospital:** `patients`, `hospital_upload_logs` (PENDING/SUCCESS/FAILED), `campaigns` (template_type, audience_type, `patient_ids` JSONB, purpose, date range), `outbound_calls`, `call_feedback`, `escalations`, `community_engagements`, `inbound_calls` + inbound feedback/escalation/community mirrors, `medivoice_sessions`, `medivoice_transcriptions`, `dermatology_patients` (email unique per org), `dermatology_threads`
- **Corporate (Team Thrive):** `therapists`, `packages`, `therapist_bookings`, `activity_bookings`, wellness tables, `user_saved_posts`, `post_likes` `UNIQUE(post_id, user_id)`, `comment_likes`, `notifications`

## 6. Workers (sprint 3)

| Task | Does |
|---|---|
| `run_campaign_task(campaign_id)` | iterates campaign patients, waits on the Redis concurrency gate, dispatches per patient |
| `call_outbound_task(payload)` | creates the `OutboundCall`, dispatches via LiveKit SIP with the tenant's `vobiz_did` and `sip_trunk_id` |
| `process_outbound_calls` / `process_inbound_calls` | S3 transcript → OpenRouter analysis → feedback / escalation / community rows |
| `send_prescription_notifications` | MediVoice summary to the patient over WhatsApp |
| `reminder_task`, `schedule_reminder_calls` | 24 h and 1 h revisit reminders |

**Known gap I documented for the port:** the sprint-3 version used a single counter key
(`active_outbound_calls_count`, 300 s expiry, default limit 3) and a 10 s polling wait. In the
Django system I'd already replaced that with per-call key locks after it leaked slots, and
`unified_migration_notes.md` tells the team to port the key-lock version, the answer-rate
denominator fix, the empty-string cast guard, and non-blocking retries in place of `sleep`.

## 7. Legacy data port (`scripts/port_legacy_data.py`)

Async SQLAlchemy, source and target DSNs, `--dry-run`, **idempotent** (keyed by the original
UUID where possible, so a re-run creates no duplicates). Ported in dependency order:
`Hospital_model` → organizations + hospital_configs; hospital users / admins / doctors → `users`
with roles; `Patient_model` + `Patient_date_model` → `patients` (merged); upload logs,
feedback, escalations, community, outbound, inbound, campaigns, MediVoice sessions and
transcriptions.

## 8. MediVoice / Transcribe PWA sync (pwa-plan, mine)

The doctor-facing PWA (React + Vite + an Express/TypeScript API, Soniox transcription, an
editable clinical draft, PDF) produced consultation records the hospital dashboard couldn't
see. I added `syncWithFettle()` in `session-service.ts`: after transcription **and** after PDF
generation, it POSTs to the hospital backend's `/api/medivoice/sync/` with a sync secret
(`FETTLE_SYNC_SECRET`, `FETTLE_BACKEND_URL` validated by zod). Payload: doctor email, patient
name / mobile / email, overall clinical summary, speaker-labelled transcript segments with
timestamps, and metadata (diagnosis, medicines, revisit date, tests prescribed, next steps,
cautions). Failures are swallowed so the doctor's workflow never blocks. On the Django side,
`MediVoiceSyncView` stores sessions and transcriptions and powers doctor-wise transcripts,
prescription PDFs, and the 24 h / 1 h reminder calls.

## 9. Metrics

| Metric | Value | Grade |
|---|---|---|
| Lines written in sprints 1-5 | ~15.5K (+15,545 / -44) across 6 commits | V |
| Tables / indexes in the initial migration | 38 / 69 | V |
| Test functions I wrote | 195 (unit: config, models, security, tasks; integration: auth, calls, dashboard, db, health, patients, tenant, webhooks, sprint4, sprint5; E2E: agent webhooks, doctor, hospital admin, hospital staff, patient chatbot) | V |
| Repo test functions today | 233 | V |
| Legacy tables ported | 15 Django models → the unified schema | V |
| Products unified | hospital outreach, Team Thrive, dermatology chatbot, MediVoice/Transcribe | V |
| Users served across these products | 20K+ | A |
| Tenant onboarding | config row instead of code fork (P: from days of forking to under an hour) | P |

## 10. Bullet bank

- `[backend][2-line]` Designed Fettle's multi-tenant FastAPI backend, merging four healthcare products onto one PostgreSQL schema (38 tables, 69 indexes) with JWT-derived column tenancy, async SQLAlchemy 2.0 and Alembic. A new hospital became a config row instead of a code fork.
- `[platform][2-line]` Built per-tenant telephony provisioning: each hospital's DID gets its own LiveKit SIP trunk and dispatch rule, rebuilt automatically at agent startup, with tenant context carried in room metadata so the agent never hardcodes a customer.
- `[data-eng][1-line]` Wrote an idempotent async migration that ports 15 legacy Django models (users, patients, calls, campaigns, consultations) into the unified schema, with dry-run support.
- `[swe][1-line]` Delivered the backend in five sprints with 195 tests across unit, integration and per-persona E2E suites (admin, staff, doctor, patient, agent webhooks), running in Docker in CI.
- `[full-stack][1-line]` Connected the doctors' transcription PWA to the hospital platform, syncing transcripts, diagnoses, medicines and revisit dates, which enabled automated 24 h / 1 h reminder calls.

## 11. Keywords

FastAPI, Pydantic v2, SQLAlchemy 2.0 async, Alembic, PostgreSQL, multi-tenancy, column-based
isolation, JWT (HS256), bcrypt, RBAC, Celery, Redis, LiveKit SIP, webhooks, idempotent
migration, ETL, Docker Compose, GitHub Actions, staging/prod pipelines, TDD, pytest, domain
modeling, API design, backward compatibility.

## 12. Interview drill

- *Why column tenancy and not RLS?* Simpler, fewer surprises, and easy to test (every query
  goes through `get_current_tenant`). RLS is the defence-in-depth upgrade once the access
  layer is stable.
- *How do you stop cross-tenant leaks?* The tenant comes only from the JWT. A dependency
  returns a session/query helper scoped to that org, there are tests per persona, and no
  endpoint accepts `organization_id`.
- *Unified users vs per-role tables?* One auth path and one unique email per org; the cost is
  nullable columns. Acceptable at this scale; split into profile tables if roles diverge a lot.
- *How did you avoid breaking the old dashboards?* Compatibility routers with the old URLs and
  payload shapes, then cut the frontends over one at a time.
- *What would you change?* Port the key-lock concurrency in from day one (I documented it but it
  shipped later); add RLS; replace polling waits with a scheduler or delayed retries; use
  outbox-style webhooks.
- *Weakness to own:* I wrote it fast in one burst of sprints and handed it off, so later
  production fixes and the Transcribe module are the team's.

## 13. Progression
0 → 184 test functions across my sprint commits; 233 in the repo today (V). See `../progression.md` §3.
