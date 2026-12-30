---
type: note
title: "teachafy"
---

# Teachafy Labs: WhatsApp HR Automation + Frappe ↔ Supabase Sync

```yaml
org: teachafy                    # AI Engineering Intern, Jul 2025 - Dec 2025, Bengaluru
public: false                    # riskier to name or link the repos
repos:
  - buddywhitman/robin           # WhatsApp clock-in + birthday worker + Frappe shift scheduler app (sole, 16 commits, Jul 14-20 2025)
  - buddywhitman/hr_agent        # unified HR WhatsApp bot (35 of 106 commits; the ADK agent itself is a teammate's)
  - Teachafy/frappe_supabase_sync  # two-way ERP sync (sole, 16 commits, Sep 19-21 2025)
tracks: [ai-eng, backend, integration, forward-deployed, automation, data-eng]
tier: A
```

> **Also at Teachafy:** you productized, improved and published the DCPR-built distributed OCR pipeline (PyPI releases, v2 Redis locks, K8s HPA, Drive backend, benchmarked 6.5× vs n8n and 2.61× at 3 replicas). Details: dcpr-pdf-pipeline.md; attribution split: ledger `pipeline_attribution`.

## 0. The 30-second version

Teachafy runs HR operations for client companies on **Frappe HRMS / ERPNext**, with employees
using **WhatsApp**. I replaced a fragile **n8n** attendance flow with Python services:
- **WhatsApp clock-in/out** with multi-site **geofencing**, shift validation, duplicate
  protection and HR alerts.
- A **Frappe app** that pushes shift, employee and geofence data ahead of each shift.
- An automated **birthday worker**.
- A **single WhatsApp webhook** that routes each message to clock-in or to the AI HR agent
  (Google ADK + Gemini).
- A **bidirectional Frappe ↔ Supabase sync service**: webhook-triggered, Redis-queued,
  conflict-resolving and loop-proof, with 109 tests.

## 1. Who did what

| Component | Owner |
|---|---|
| WhatsApp clock-in/out (`business_logic.py` 1,138 lines, `integrations.py` 534) | **me** (sole) |
| Birthday worker | **me** |
| `shift_webhook_scheduler` Frappe app (robin) | **me** |
| Unified webhook + routing in `hr_agent_main.py` | **me** (11 of 18 commits on the file) |
| Phone normalization standard (Frappe = last 10 digits, WhatsApp = E.164) | **me** |
| ADK HR agent (`hr_agent/agent.py`, `tools.py`: leave, attendance, admin tools) and the Task agent | teammate Kavirajar B (data-overflow) + singhharmanjot17 + afrid1997 |
| Frappe ↔ Supabase sync | **me** (sole) |
| Deployment on EasyPanel (Docker, supervisord), CI | shared |

---

## A. WhatsApp clock-in/out (n8n → Python)

### Context
The original attendance flow was an n8n workflow exported as ~10 JSON parts. It was hard to
version, test or debug, and broke on phone-number formats and Meta's 24-hour window. I wrote a
source-anchored spec of every n8n node (`.cursor/n8n_flow_features_and_logic.md`: message
handling, user lookup, shift assignment, geofence, clock-in/out persistence, templates, edge
cases) and ported it feature by feature.

### Flow
```mermaid
sequenceDiagram
  participant E as Employee (WhatsApp)
  participant M as Meta WhatsApp Cloud API v22
  participant H as FastAPI /whatsapp/webhook
  participant C as Clock-in service
  participant F as Frappe HRMS
  participant HR as HR / admin alert
  E->>M: "Clock in" / button / location pin
  M->>H: webhook
  H->>H: is_clockin_related_message? (keywords, location, button ids, context)
  H->>C: route (else → ADK HR agent)
  C->>F: employee by phone (last 10 digits), Shift Assignment, attendance today
  C->>C: shift active today? (day_of_the_week), already clocked in?
  C->>C: haversine to each geofence; inside radius?
  C->>F: create Employee Checkin (IN/OUT, lat/lng, distance, site)
  C->>E: template confirmation (clockin / clockout) or error text
  C-->>HR: geofence miss: name, phone, lat/lng, closest site, distance
```

### Logic details (drill-ready)
- **Geofence:** haversine with R = 6,371,000 m against every geofence of the shift; inside if
  `d < radius`. The closest site is reported even on a miss. Multi-site via `geofences[]`,
  supplied by a "Site Location Mapping" / "Shift Location" DocType.
- **Shift checks:** an active Shift Assignment for the employee; `day_of_the_week` must include
  today, otherwise "No shift scheduled for today"; "No active shift found" falls back to a live
  Frappe API call when the cache misses. Only the first active shift is used (a TODO: handle
  several).
- **Duplicate protection:** `already_clocked_in_today` plus the latest attendance fetched live
  from Frappe; clock-in vs clock-out is detected automatically from today's state.
- **Caching:** `frappe_data_cache` filled by the scheduler pushes, and Redis (`cache.py`, async
  `init_redis`/`close_redis`). Employee lookup bypasses the cache (always live) after stale-cache
  bugs.
- **Phone numbers (the bug that kept coming back):** Frappe stores 10-digit numbers, WhatsApp
  sends `91XXXXXXXXXX`, Twilio legacy sends `whatsapp:+91…`. The final rule: **Frappe lookups
  always use the last 10 digits; WhatsApp API calls use E.164 without `+`**. International
  country-code support was restored afterwards. Documented in `PHONE_NUMBER_FIX_SUMMARY.md`.
- **24-hour window:** interactive location requests fail outside Meta's session window, so we
  use approved templates (`clockin`, `clockout`) or plain text to start conversations.
- **Ops:** FastAPI app with an async scheduler; JSON logs (`logs/app.jsonl`), a dead-letter log,
  `observability.py` (Prometheus metrics, optional); Dockerfile, docker-compose, `k8s.yaml`; CI
  workflow; tests (`test_business_logic.py` 9, `test_integration_flow.py` 5, health).
- **Webhook gotcha:** FastAPI redirects on a trailing slash broke Meta webhook POSTs, so router
  paths now have no trailing slash.

### Frappe app: `shift_webhook_scheduler`
A Frappe/ERPNext app (`hooks.py` scheduler event, `scheduled_tasks.py`, `utils.py`). Every 5
minutes (configurable) it finds shifts starting within `SHIFT_LOOKAHEAD_MINUTES` and POSTs, per
company and per shift, the assigned employees, timings and **all mapped geofences** to the
clock-in service, with an optional `WEBHOOK_SECRET`. Multi-company and multi-geofence. This
pushes data into the service so clock-ins don't need many synchronous ERP calls.

### Birthday worker
Runs daily (cron or Docker), pulls today's birthdays from Frappe HRMS and sends WhatsApp
greetings, messaging only employees whose birthday is today.

### Unified webhook (HR bot)
One `/whatsapp/webhook` for everything. `is_clockin_related_message()` (keywords "clock
in/out", "check in/out", location messages, clock-in button ids, conversation context) sends
messages to the clock-in handler in a background task; everything else goes to the ADK HR
agent (member and admin agents on `LiteLlm(gemini-2.0-flash)` with tools such as
`apply_leave`, `check_attendance`, `view_leave_balance`, `admin_mark_attendance_for_employees`).
A separate Task agent (`/task/webhook`) handles tasks and projects. Frappe batch endpoint
`/clockin/`. I also overhauled logging into short human-readable summaries and fixed the
Prometheus warnings.

---

## B. Frappe ↔ Supabase bidirectional sync

### Context
Client data lived in Frappe (the HR/ERP system of record) and Supabase (powering the WhatsApp
bots and apps). Both sides were edited, so both had to stay consistent in near real time.

### Architecture
```mermaid
flowchart LR
  F[Frappe doc events<br/>webhook, X-Frappe-Signature HMAC-SHA256] --> FH[frappe_webhook handler]
  S[Supabase DB webhooks] --> SH[supabase_webhook handler]
  FH & SH --> D{WebhookDeduplicator<br/>record identity + time window}
  D -->|new| Q[(Redis queue<br/>LPUSH → RPOPLPUSH processing<br/>→ failed queue, retry ≤3)]
  Q --> E[SyncEngine]
  E --> M[FieldMapper + ComplexMapper<br/>custom_mappings.json]
  E --> C{conflict?<br/>field diff vs target}
  C -->|last_modified_wins / frappe_wins / supabase_wins / manual| E
  E -->|loop guard: original_source| F2[Frappe REST]
  E --> S2[Supabase REST]
  E --> MON[health + Prometheus metrics]
  SD[Schema discovery API] --- E
```

### Mechanics
- **Mapped entities** (`custom_mappings.json`): `tasks ↔ Task`, `users ↔ Employee`,
  `projects ↔ Project`, `training_events ↔ Training Event`.
- **Field mapping:** direct maps plus complex transforms: name concatenate/split
  (first/last ↔ employee_name), date-format conversion, status enum mapping,
  company/organization mapping, phone normalization, and organization-id constraints.
- **Record identity across systems:** Employee/User by **phone number (last 10 digits)**, then
  email; Task by subject; everything else by `name`. Used both for upsert lookups and for
  deduplication.
- **Loop prevention:** every event carries `original_source`; the engine refuses to sync back
  toward the source that started the change. The deduplicator also ignores repeats of a
  just-synced record within `webhook_deduplication_timeout`.
- **Queue semantics:** reliable-queue pattern: `LPUSH` to pending, `RPOPLPUSH` into a
  processing list (crash-safe hand-off), completed ops removed, failures moved to a failed list
  and retried up to 3 times with `retry_count` / `retry_at`. Queue status endpoints.
- **Conflict resolution:** on update, fetch the target, diff mapped fields, then apply the
  mapping's strategy: `last_modified_wins` (default), `frappe_wins`, `supabase_wins`, or flag
  for manual review. Each conflict is logged with an id and its resolved data.
- **Security:** Frappe webhook HMAC-SHA256 checked with `hmac.compare_digest` (plus a
  test-mode token, which should be removed for production); a Supabase webhook secret.
- **Schema discovery:** reads Frappe doctype metadata (`frappe.desk.form.load.getdoctype`) and
  Supabase tables, cached for `schema_cache_ttl`, exposed as an API to help build mappings.
- **Ops:** Docker + docker-compose (Redis, Prometheus config), Makefile, pre-commit, CI
  workflow, structlog JSON logs, production deployment guide.
- **Tests:** **109** test functions (sync engine 552 lines, field mapping 588, webhook handlers
  437, API, custom and real-data mappings, Supabase schema). An issue-driven matrix (3
  operations × 2 doctypes × 2 trigger sources) covers phone normalization, dedup, mapping,
  dates, name split/concat, company mapping, status mapping and org-id constraints.

### Decisions and trade-offs
| Decision | Why | Trade-off |
|---|---|---|
| Webhook-triggered, not polling CDC | near real time, no DB-level access to Frappe Cloud | missed webhooks need reconciliation (a periodic full diff is the upgrade) |
| Redis reliable queue | survives bursts and crashes; ordered per process | not partitioned per record, so concurrent workers could reorder updates to the same record |
| Last-modified-wins by default | simple and predictable for HR data | clock skew between systems; per-field merges aren't supported |
| `original_source` + dedup window | stops ping-pong echo loops | a legitimate quick re-edit inside the window can be dropped |
| Phone as identity | the only key both sides reliably share | number changes create apparent new records |

---

## 2. Metrics

| Metric | Value | Grade |
|---|---|---|
| n8n flow replaced | ~10-part n8n export → Python services with tests | V |
| Geofencing | multi-site per shift, haversine, HR alert on miss | V |
| Sync test suite | 109 test functions | V |
| Entities synced | 4 (Task, Employee/User, Project, Training Event) | V |
| Sync retry policy | ≤3 retries, reliable queue | V |
| Clients / employees / clock-ins per day | **collect** (Supabase tables) | U |
| "5,000+ hr/week across 14 clients; 95% citation accuracy" (old résumé) | **no repo evidence** (no RAG repo) | U, drop or source it |

### ROI (P)
- **Attendance:** employees × working days × (minutes saved per manual attendance correction
  or HR follow-up). Example (P): 500 employees × 22 days × 1 min = ~183 HR hours/month.
- **Sync:** hours of double data entry removed = records changed per week × minutes per manual
  update.

## 3. Bullet bank (never name Teachafy repos)

- `[backend][2-line]` Replaced a brittle n8n attendance workflow with a tested Python service for WhatsApp clock-in/out: multi-site haversine geofencing, shift-day validation, duplicate protection and HR alerts, integrated with Frappe HRMS.
- `[integration][2-line]` Built a two-way Frappe ↔ Supabase sync (signed webhooks → Redis reliable queue → field and complex mappers) with last-modified-wins conflict resolution, origin-tagged loop prevention and 3-try retries, covered by 109 tests.
- `[ai-eng][1-line]` Unified a company's WhatsApp channel behind one webhook that routes attendance messages to deterministic handlers and everything else to a Gemini-based HR agent (Google ADK).
- `[erp][1-line]` Wrote a Frappe/ERPNext app that pushes upcoming shifts, assigned employees and geofences to the attendance service every 5 minutes, across multiple companies.
- `[forward-deployed][1-line]` Fixed recurring identity bugs across WhatsApp, Twilio and Frappe by standardizing phone handling (last-10 for ERP lookups, E.164 for messaging) and working within Meta's 24-hour template rules.

## 4. Keywords
WhatsApp Business / Cloud API, Meta templates, 24-hour session window, n8n migration, workflow
automation, FastAPI, async, Redis, reliable queue, RPOPLPUSH, webhooks, HMAC, idempotency,
deduplication, two-way sync, conflict resolution, data mapping, ETL, Frappe, ERPNext, Frappe
HRMS, Supabase, PostgreSQL, Google ADK, Gemini, LiteLLM, agent tools, geofencing, haversine,
Prometheus, structlog, Docker, EasyPanel, supervisord, pytest.

## 5. Interview drill
- *Why not keep n8n?* No tests, no diffs, opaque failures, and phone/format bugs kept coming
  back. Python made it testable and observable. Trade-off: non-engineers can't edit it any more.
- *How do you stop sync loops?* `original_source` on every event, plus a dedup window keyed by
  record identity.
- *Two updates to the same record arrive out of order?* Today, last-modified-wins on the
  timestamp. The robust fix is per-record ordering (partition the queue by identity) or a
  version vector.
- *GPS spoofing?* Out of scope; mitigations are mock-location detection on device, time and
  location plausibility checks, and photo selfies.
- *Why push shift data from Frappe instead of querying on every clock-in?* ERP latency and rate
  limits; a lookahead push keeps the hot path local.

## 6. Progression
Clock-in: an n8n export with no tests → a Python service with 14 tests. Sync service: 77 → 109 tests in two days (V).
