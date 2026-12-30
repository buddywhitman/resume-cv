---
type: note
title: "fettle voice agent"
---

# Fettle: Hospital Voice AI + Outreach Platform

```yaml
id: fettle-voice-agent
org: fettle                       # Fettle (FettleConnect), Hyderabad
role_held: Software Engineering Intern (Platform). Primary author of the hospital backend (401 of 599 commits) and the hospital dashboard frontend (38 of 63 commits)
period: 2026-02-23 -> 2026-06-24 in this repo (Fettle internship Jan 2026 -> present)
public: false                     # private org repo: riskier to name or link it on a résumé
repos: [FettleConnect/fettle_hospital_backend, FettleConnect/frontend_fettel]
customer: Amor Hospitals (first tenant), plus the hospital tenants that followed
tracks: [ai-eng, voice-ai, backend, platform, forward-deployed, devops, full-stack]
tier: S
```

---

## 0. The 30-second version

Fettle sells hospitals an AI phone agent. Outbound, it calls discharged or OPD patients for
feedback, revisit nudges and reminders. Inbound, it answers the hospital's number, works out
what the caller needs, routes them to a department and doctor, and books the appointment. A
dashboard shows the hospital what happened and what it was worth. I took the stack from a
Vapi + Twilio prototype to a **self-hosted LiveKit + SIP voice stack** in production on a single
4 GB DigitalOcean droplet. That meant a single worker handling inbound and outbound calls in
**English, Hindi and Telugu**, Celery-based campaign orchestration with crash-safe Redis
concurrency locks, an LLM post-call analysis pipeline, and the KPI/ROI dashboard. Fettle's
products together serve **20K+ users** (grade A).

---

## 1. Context: the problem

- Indian hospitals lose revenue to patients who never come back for follow-ups and to calls
  that go unanswered at the front desk. Staff can't call every discharged patient.
- Callers speak Telugu, Hindi or English, often mid-sentence switches, over noisy 8 kHz
  phone lines.
- The hospital needs proof it worked: answer rate, appointments booked, escalations, revenue
  influenced, staff hours saved.
- Budget reality: one small VM (4 GB RAM, 1-2 vCPU, DigitalOcean), so every model and every
  concurrent call has to fit.

## 2. What I owned vs the team

| Area | Mine | Team |
|---|---|---|
| Initial backend (Sprint 1, 2026-02-23): Django apps, models, KPI/engagement/escalation APIs, campaign CRUD, Excel patient ingestion | ✅ wrote it (11.3K lines first commit, a sanitized port of the earlier prototype) | |
| Vapi → LiveKit, Twilio → CloudConnect SIP migration (Feb 25-28) | ✅ | |
| LiveKit server/SIP in Docker compose; host networking | Partly (systemd units and Asterisk templates are mine) | Sushant: compose-managed LiveKit services, host networking, first trunk mgmt (Mar-May) |
| Unified inbound + outbound agent worker (`unified_agent.py`, 2,428 lines) | ✅ architecture, prewarm, shared inference pool, "Infrastructure Guard", trilingual STT hints, recorder, artifact pipeline | Sushant: escalation tool, filler words, patient-lookup auth. Atulya (2026-06-28, after my last commit): deterministic handoff ladder, symptom-repair turns, department inference, office ambience |
| Campaign orchestration and concurrency (`phone_calling/tasks.py`) | ✅ drip-feed, key-based TTL locks, retries, dedupe | |
| Latency and OOM hardening (May 2026 incident) | ✅ (post-mortem, fixes) | Advita: min/max endpointing delay tuning |
| Post-call analysis (LLM JSON), escalations, WhatsApp follow-ups | ✅ | |
| KPI/ROI/department analytics, the June 2026 metrics audit | ✅ | |
| Hospital dashboard (React) | ✅ 38/63 commits: Sprint-1 UI, ROI analytics, campaigns, transcripts, escalations, caching | Sushant/prajval: early scaffolding |
| CI/CD (black + ruff + pytest + SSH deploy; frontend build + SCP) | ✅ frontend pipeline; backend pipeline co-owned | |
| MediVoice/Transcribe PWA → hospital backend sync (`/api/medivoice/sync/`) | ✅ | Atulya owns the PWA itself |
| Migration notes porting Django fixes into the unified FastAPI backend | ✅ | team executed the port |

**In interviews, say:** "I built and ran the hospital voice platform end to end. Two teammates
later added the deterministic handoff ladder and ambience on top of my agent architecture."

## 3. Architecture

```mermaid
flowchart LR
  subgraph Telephony
    P((Patient phone)) <-->|PSTN| V[Vobiz SIP trunk<br/>UDP, DID +91-80…]
  end
  V <-->|SIP 5061 / RTP 50051-50100| SIP[LiveKit SIP bridge<br/>host network]
  SIP <--> LK[LiveKit SFU :7880<br/>RTC 7881, UDP 50000-50500<br/>host network]
  LK <-->|job dispatch 'my-agent'| AG[Unified Agent worker<br/>systemd fettle-agent<br/>Silero VAD · Soniox STT en/hi/te<br/>GPT-4o · Cartesia sonic-3 TTS]
  AG -->|S3 put: transcripts/, calls/, wav| S3[(AWS S3 ap-south-1<br/>livekit-fettle)]
  AG -->|X-Internal-API-Secret| API
  LK -->|room webhooks| API[Django 6 + DRF<br/>gunicorn · web-prod]
  API <--> PG[(PostgreSQL 16)]
  API --> Q[(Redis 7: Celery broker,<br/>call locks, SIP state)]
  Q --> W[Celery workers<br/>gevent, -c 3 + Beat]
  W -->|dispatch_call| LK
  W -->|LLM JSON analysis| OR[OpenRouter gpt-4o<br/>→ OpenAI fallback]
  W -->|templates| WA[Vobiz WhatsApp BSP<br/>Meta WABA]
  FE[React dashboard<br/>Vite · TanStack Query · Recharts] -->|JWT| API
  PWA[MediVoice / Transcribe PWA] -->|/api/medivoice/sync/| API
```

**Runtime topology (prod):** one DigitalOcean droplet (4 GB RAM + 4 GB swap, `ap`-region IP).
Docker compose profiles `dev`/`prod`. Services: `redis:7-alpine` (`--save 60 1`),
`postgres:16-alpine`, `web-prod` (gunicorn), `celery-prod` (`celery -A project worker -P gevent -c 3`),
`livekit-server`, `livekit-sip`, `livekit-egress`, `fettle-agent`. The voice containers run with
`network_mode: host`; bridged containers reach them through the gateway IP `172.20.0.1`. The
agent also runs as the systemd unit `fettle-agent.service`. Separate systemd units exist for the
backend, Celery and LiveKit.

### Key components and numbers

| Component | Detail |
|---|---|
| Agent framework | `livekit-agents` 1.5.13 (`AgentSession`, `JobContext`, `function_tool`, `BackgroundAudioPlayer`) |
| VAD | Silero (`silero.VAD.load()` at prewarm) |
| STT | Soniox with `language_hints=["en","hi","te"]` (Deepgram, Google, Sarvam, Gladia, ElevenLabs plugins installed and evaluated) |
| LLM | OpenAI `gpt-4o` in-call; OpenRouter `openai/gpt-4o` for post-call analysis with direct-OpenAI fallback, `temperature=0.2`, `response_format=json_object`, `max_tokens=1000` |
| TTS | Cartesia `sonic-3` (fixed voice id); Cartesia was restored as primary after stability issues with alternatives during the May hardening |
| Turn handling | `preemptive_generation` on, interruptions allowed; greeting spoken with `allow_interruptions=False` |
| Worker capacity | `num_idle_processes=2`; THREAD executor instead of process-per-job to save RAM |
| Media warmup | 1.5 s SIP/RTP stabilization delay before the greeting (raised from 1.0 s), 0.5 s AEC warmup |
| Recording | custom `AudioRecorder`: 48 kHz mono 16-bit WAV, one `AudioStream` queue per track (`frame_size_ms=10`), mixed manually because the SDK mixer dropped tracks during VAD/DTX silence; `stream_timeout_ms=3600000` |
| Call direction | from the room name (`inbound_*` vs `outreach_*`) first, metadata second, with mismatch logging |
| SIP routing | LiveKit dispatch rule `dispatch_rule_individual` with prefix `inbound_` → one room per inbound call; outbound trunk resolved **by name** (`Vobiz_Outbound_V5`) and auto-recreated if missing |
| Tools the LLM can call | `get_doctor_schedule`, `book_appointment`, `get_patient_info_by_phone`, `raise_escalation`, `end_call`, `request_inbound_handoff`, `confirm_inbound_handoff` |
| Doctor directory | `docs/doctors.json`, 38 doctors across ~20 departments (Internal Medicine, Ortho, Cardio, Urology, Neuro, Paeds, Nephro, …), loaded at prewarm |
| Timezone | `Asia/Kolkata` for call logic and booking dates (relative dates like "tomorrow" normalized; past dates rejected) |
| Languages | detection patterns for en/hi/te/kn ("switch to Telugu"), confirmations include `haan`, `avunu`, `vaddu`, `ledu` |

### Data model (Django, 20 models, ~180 fields)

`Hospital_model`, `Hospital_user_model` (tab access per user), `Admin_model`, `Patient_model`
(hospital, mobile, department, `uploaded_at`), `HospitalUploadLog`, `Campaign` (audience_type
`all`/`past_data`, date range, `patient_ids`, `unconnected_only`, purpose/prompt, status),
`Outbound_Hospital` / `Inbound_Hospital` (call_id = room name, `calling_process`, `endedReason`,
department, timings), `CallFeedbackModel` (+ `_inbound`), `EscalationModel` (+ `_inbound`),
`CommunityEngagementModel` (+ `_inbound`), `AppointmentModel`, `Doctor_model`,
`MediVoiceSession`, `MediVoiceTranscription`, `Outbound_assistant`, `TextModel`,
`Patient_date_model`.

**ADR 0001, immutable `uploaded_at`:** re-uploading a patient (same hospital + mobile +
department) updates name/age/serial but never `uploaded_at`. Campaign audiences are defined by
upload batch (patients sharing an `uploaded_at` within 30 s), so refreshing it would silently
re-target old patients.

### API surface (68 routes)

Auth (`login`, `validate_token`, `doctor/login`, Google OAuth), patient ingest (`files_insert`,
`files_log`, `download_excel`), dashboards (`kpisummary`, `admindashboard`, `patientengagement`,
`communityengagement`, `escalationengagement`, `revisitengagement`, `roi_metrics`,
`department_analytics`, plus every one again with an `_inbound` twin), operations (`campaigns`,
`outbound_call`, `appointments`, `doctor_management`, `staff/availability`, `escalation_management`,
`update_escalation`, `internal/escalation`), call history (`patient_call_history`,
`patient_lookup_by_phone`), transcripts (`hospital/doctor_transcripts`, `pdf_view`, `text`),
MediVoice (`medivoice/sessions`, `medivoice/sync`), webhooks (`livekit/webhook`,
`webhooks/vobiz/{inbound,outbound,whatsapp}`), internal callbacks (`process_outbound_call`,
`process_inbound_call`), ops (`system_logs`, `tab_access`). JWT auth (`project/jwt_auth.py`,
simplejwt); internal agent → API calls use a shared-secret header.

## 4. How a call flows

**Outbound campaign:**
1. A hospital uploads an Excel patient list (openpyxl/pandas) → `Patient_model` rows with
   dedupe on hospital + mobile + department. Uploads are logged in `HospitalUploadLog`.
2. A campaign is created in the dashboard: audience = all / a past upload range / chosen ids,
   optionally `unconnected_only` (skip anyone ever connected), plus a purpose prompt.
3. `run_campaign_task` (Celery, `autoretry_for=Exception`, backoff, `max_retries=3`) pre-creates
   `queued` `Outbound_Hospital` rows, then **drip-feeds** batches of 20 `call_outbound_task`
   jobs (`expires=3600`). It pauses while the Celery queue depth is over 50.
4. `call_outbound_task`:
   - **Idempotency:** skips if this patient + campaign already has a non-queued record (Celery
     retries and races).
   - **Lock:** `SET active_call_lock:outreach_<id> active EX 600 NX`.
   - **Concurrency:** counts `active_call_lock:*` keys against `OUTBOUND_CONCURRENCY_LIMIT`
     (default 2). If over, it releases the lock, sets the row back to `queued` and retries in 15 s.
   - Normalizes to `+91`, builds room metadata (hospital, prompt, type, phone, handoff flag),
     calls `dispatch_call` → `create_dispatch(agent_name="my-agent")` + `create_sip_participant`
     with header `X-VH-CorrelationId`.
   - A `finally` block releases the lock if dispatch never happened.
5. The agent joins, waits for the participant, sleeps 1.5 s, starts the recorder and optional
   ambience, says the greeting, and runs the conversation with tools.
6. On hangup, `save_artifacts` writes `transcripts/<room>.json`, `calls/<room>.json` and the WAV
   to S3, then POSTs `/api/process_outbound_call/`.
7. `process_outbound_calls` (Celery) reads the transcript from S3 and runs the LLM analysis
   (`json_audio`). Output fields: `call_status`, `call_outcome` (positive/negative/escalated/
   no_feedback), `remarks`, `issue_description`, `community_added`, `revisit_encouraged`,
   `escalation_required`. Writes feedback, escalation and community rows and can trigger WhatsApp
   templates (`appointment_info`, `fettle_update`).

**Inbound:** the Vobiz DID rings the LiveKit SIP bridge. The dispatch rule creates a unique
`inbound_<…>` room. The agent looks the caller up by phone (`/api/patient_lookup_by_phone/`,
masked in logs) and greets returning patients by name. It finds the department from the
symptom and offers doctors from the directory (`rank_doctor_matches`, schedule + fees). It books
via `book_appointment`, which blocks duplicates and past dates, and escalates when needed.
Outbound feedback calls can **hand off** into inbound assistance mid-call ("can I also book a
doctor?") after a single explicit confirmation.

**Scheduled jobs (Celery Beat):** `daily_appointment_reminders` at 08:00, monthly
`deduplicate_patients_task`, 24 h / 1 h reminder calls from MediVoice sessions, and
`send_prescription_notifications`.

## 5. Hard problems and fixes (interview stories)

### 5.1 Moving off Vapi/Twilio to a self-hosted stack (Feb 2026)
- **Why:** per-minute platform fees and no control over latency, recording, language handling
  or Indian telephony. Twilio India numbers and DLT made outbound hard.
- **What:** replaced the Vapi webhooks and Twilio with LiveKit (SFU + SIP bridge + Agents), first
  on CloudConnect SIP and then the Vobiz SIP trunk. Wrote Asterisk `pjsip.conf` /
  `extensions.conf` / `rtp.conf` templates with From/Contact header injection, systemd units for
  each service, and the LiveKit webhook → "process call" automation.
- **Trade-off:** we now operate telephony infrastructure (NAT, RTP ports, trunks) ourselves. That
  produced the incidents below. In return: provider choice per component (STT/LLM/TTS), owned
  recordings, and a much lower marginal cost per minute.

### 5.2 Production outage: Docker networking plus OOM (May 2026 post-mortem, mine)
| Root cause | Symptom | Fix |
|---|---|---|
| LiveKit server and SIP ran on a bridge network exposing 10,000+ UDP RTP ports | `userland-proxy` crashed, the Docker daemon hung, OOM kills | `network_mode: host` for voice containers; bridged services reach them via `172.20.0.1`; RTP range narrowed (50000-50500 server, 50051-50100 SIP) |
| `dns: 8.8.8.8` in compose | containers couldn't resolve `redis` / `livekit-server` | removed it; standardized `LIVEKIT_URL_INTERNAL`, `REDIS_HOST` |
| Windows CRLF in YAML/.sh | LiveKit read `redis:6379\r` and crashed silently on startup | `sed -i 's/\r//'` step in the deploy pipeline; `cat -v` in the runbook |
| VAD/turn-detector models downloaded from Hugging Face on the first call | ~10 s first-call latency, "file not found" crashes | baked in with `python -m livekit.agents download-files` at image build |
| Hairpin NAT | hardcoding the public IP as `rtc.node_ip` broke container-to-container RTP | never hardcode `node_ip`; `use_external_ip: false` |
| 4 GB RAM, more than 3 concurrent agents | OOM | 4 GB swap, THREAD executor, `num_idle_processes=2`, concurrency 1-2 via Redis locks |

**Results (R, from the post-mortem):** first-greeting latency **~4 s → <800 ms**, CPU overhead
**-30%** after removing userland-proxy port mapping, memory stable at 4 GB + 4 GB swap.

### 5.3 Latency (May 23 hardening sprint, ~20 commits in one day)
Removed a 3 s AEC delay. Prewarmed VAD/STT/LLM/TTS per process and opened the Soniox/Cartesia
handshakes as soon as a job was assigned ("isolated pre-warming"). Enabled preemptive
generation. Unified the worker name to `my-agent` to stop double dispatch and echo. Single-agent
lock per room. Teammate Advita tuned min/max endpointing delays. **The commit message records
"sub-600 ms latency lock"; the post-mortem records <800 ms to first greeting. Quote <800 ms.**

### 5.4 Cross-talk, double dispatch and "ghost" agents
- **Symptom:** two agents joined one call, or a caller heard another call's agent.
- **Diagnosis:** a global dispatch rule plus a nameless worker meant any worker could take any
  room.
- **Fix:** individual SIP dispatch (`dispatch_rule_individual`, prefix `inbound_`) gives each
  call its own room; one named worker `my-agent`; a single-agent lock.

### 5.5 Concurrency deadlocks, "Campaign Stalled" (self-healing locks)
- **Before:** a plain Redis counter, incremented on dial and decremented by the LiveKit webhook.
  If a call failed at the SIP trunk before a room existed, the decrement never fired, slots
  leaked, and the campaign stalled forever.
- **After (mine, 2026-06-15):** **one key per call** (`active_call_lock:<room>`, `EX 600`, `NX`).
  Concurrency is the number of live keys. A crashed worker's slot expires by itself. Retry with
  `countdown=15` instead of sleeping in the worker. A `finally` block releases on failed dispatch.
- **Why keys, not a counter:** a counter needs every increment matched by a decrement. Keys with
  TTLs make the counting idempotent and crash-safe. Trade-off: `KEYS` is O(N). Fine at N ≤ 3;
  `SCAN` or a sorted set would be the scaled version.

### 5.6 Silent recordings and empty transcripts
The SDK `AudioMixer` dropped tracks during silence (VAD/DTX), so recordings were cut short.
Fix: a custom recorder that subscribes to every remote and local audio track (including the
agent's published track) with its own queue and mixes into a 48 kHz WAV, plus a very high
`stream_timeout_ms`. Transcript capture moved to `conversation_item_added` events after
"aggressive transcript collection" attempts failed.

### 5.7 KPI correctness (June 2026 metrics audit, mine)
- **"100% answer rate" bug:** answer rate was computed as connected / feedback records, but
  feedback rows only exist for connected calls. Fixed by dividing by `Outbound_Hospital` (all
  attempts).
- **Postgres cast crash:** `Avg`/`Sum` of `Cast(call_duration, Float)` over empty strings
  raised errors. Fixed with `.exclude(call_duration="")`.
- **Stale cards:** metrics cache TTL went from 5 min to 5 s on both backend and frontend.
- **Tenant leak risk:** the hospital tenant filter is now enforced on every metric query; empty
  durations are excluded.
- **Unified source of truth:** `CallFeedbackModel` is the single source for all outbound KPI
  cards.
- Wrote `unified_migration_notes.md` so the same four bugs (answer rate, cast crash, Celery
  sleep starvation, SIP slot leaks) weren't carried into the new FastAPI backend.

### 5.8 WhatsApp delivery
Vobiz's BSP API needs a `channel_id` (UUID) or a numeric `waba_id`. Using the WABA id plus
pre-approved templates gets around Meta's 24-hour session window for campaign follow-ups.
Media goes directly to S3 via presigned URLs instead of through Django (videos are large).

### 5.9 Other production details worth knowing
- Gunicorn tuned for memory; Celery uses the gevent pool. LiveKit API calls go through
  `async_to_sync` to avoid `SynchronousOnlyOperation` errors under gevent.
- Patient search runs a full-DB `Q` query to get past the default "latest 50" limit.
- S3 artifacts are private and served through 1-hour presigned HTTPS links, not `s3://`
  strings.
- Duplicate-appointment guard; CSRF fix on booking (403); inbound call pairing by
  `from_phone_number`; `endedReason` populated.
- PWA consultation records are kept separate from outreach call history.

## 6. Metrics

| Metric | Value | Grade | Source |
|---|---|---|---|
| Users across Fettle products (this platform, Team Thrive, Amor Diagnostics, Transcribe PWA) | 20K+ | A | you |
| Languages handled in one agent | 3 (en, hi, te; kn detection) | V | `voice_agent_utils.py`, prewarm |
| First-greeting latency | ~4 s → <800 ms | R | post-mortem |
| CPU overhead after the networking fix | -30% | R | post-mortem |
| Concurrency on 4 GB RAM | 1-3 simultaneous calls (default 2) | V | `OUTBOUND_CONCURRENCY_LIMIT` |
| Lock TTL / retry | 600 s per call; 15 s retry; campaign batches of 20, pause above 50 queued | V | `tasks.py` |
| Commit share | 401/599 backend (67%), 38/63 frontend | V | git |
| Backend size | ~11K lines in core modules (agent 2,428; views 3,718; tasks 823; inbound views 1,100) | V | wc |
| API routes / models | 68 / 20 | V | `urls.py`, `models.py` |
| Doctor directory | 38 doctors, ~20 departments | V | `doctors.json` |
| Tests | ~25 test functions (app 16, phone_calling 5, tests/ 3) | V | weak spot, own it |
| Calls/month, answer rate, bookings, hospitals live | **collect** | U | prod DB (`Outbound_Hospital`, `CallFeedbackModel`, `AppointmentModel`) |

## 7. ROI (projected, grade P: show the formula, plug in real counts)

The product's own ROI model (`ROIMetrics`, which I wrote) is the defensible framing, because the
hospital saw these numbers:

| Card | Formula in code | Assumption |
|---|---|---|
| Revenue influenced | `booked × ₹650` | ₹650 average OPD consult value |
| Leakage prevented | `missed × 0.42 × ₹650` | 42% of unanswered calls would have been lost visits |
| Staff hours saved | `Σ call_duration / 60` | minutes of agent talk time that staff would have spent |
| Equivalent FTE freed | `Σ duration / 6000` | 100 calling hours per FTE-month |
| Cost efficiency value | `FTE × ₹40,000` | ₹40K per calling-staff month |

**Illustrative only (P):** at 10,000 connected minutes/month that's ~167 staff hours → 1.67 FTE
→ ~₹67K/month in staff cost. If 5% of 6,000 calls book a visit, that's 300 × ₹650 = ₹1.95L
revenue influenced per month. Replace these with the real `Outbound_Hospital` /
`CallFeedbackModel` counts before quoting anything.

**Platform cost (P):** moving off a managed voice platform removed its per-minute platform fee.
What remains is STT + LLM + TTS + SIP minutes + one ~$24-48/month droplet. Pull the actual
Vapi invoice vs the Soniox + OpenAI + Cartesia + Vobiz invoices to state "-X% cost per minute".

## 8. Bullet bank (never name the repo)

**AI / voice engineer**
- `[1-line]` Built a production voice agent for hospitals in English, Hindi and Telugu on self-hosted LiveKit + SIP, with Soniox STT, GPT-4o and Cartesia TTS, taking first-response latency from ~4 s to under 800 ms.
- `[2-line]` Designed a single worker that handles inbound and outbound calls: room-name call routing, tool calls for doctor lookup, booking and escalation, IST date grounding, and an outbound-feedback-to-booking handoff, on a shared inference pool that fits a 4 GB VM.
- `[2-line]` Replaced a managed voice platform (Vapi + Twilio) with self-hosted LiveKit SFU, SIP bridge and Asterisk config on an Indian SIP trunk, which gave Fettle control over latency, recordings, languages and per-minute cost.

**Backend / platform / SRE**
- `[2-line]` Wrote crash-safe call concurrency: per-call Redis TTL locks (SET NX EX 600) counted as live keys, replacing a counter that leaked slots whenever a SIP call failed before its room existed. This ended "stalled campaign" deadlocks.
- `[2-line]` Led the May 2026 outage post-mortem (Docker userland-proxy crash on 10K UDP ports, DNS override, CRLF configs, models downloaded at runtime). Moved voice to host networking, baked models into images and added swap, cutting CPU 30% and stabilizing a 4 GB host.
- `[1-line]` Built Celery campaign orchestration that drip-feeds batches of 20 with back-pressure on queue depth, idempotent per-patient dispatch, retries with backoff and Beat-scheduled reminders.

**Data / analytics / full-stack**
- `[2-line]` Built the hospital KPI and ROI layer (answer rate, bookings, escalations, revenue influenced, leakage prevented, FTE freed) and fixed a bug that reported 100% answer rate by switching the denominator from feedback rows to call attempts.
- `[1-line]` Built an LLM post-call analysis pipeline (transcript in S3 → structured JSON outcome, escalation and revisit flags → WhatsApp follow-ups via the Meta WABA templates).
- `[1-line]` Shipped the React/TanStack Query dashboard (campaigns, transcripts with inline audio, escalations, department analytics) with GitHub Actions build-and-deploy.

**Forward-deployed / customer**
- `[2-line]` Deployed and ran the agent for a multi-specialty hospital: onboarded a 38-doctor, ~20-department directory, Excel patient ingestion with immutable upload batches for campaign targeting, and on-site debugging of live calls via journald and Redis.

## 9. Keyword map

| Track | Keywords |
|---|---|
| Voice AI | LiveKit Agents, SIP, RTP, WebRTC, SFU, VAD (Silero), STT (Soniox), TTS (Cartesia), turn detection, endpointing, barge-in, preemptive generation, AEC, multilingual ASR, code-switching |
| LLM apps | GPT-4o, function calling, tools, prompt design, structured JSON output, OpenRouter fallback, state machine + LLM hybrid |
| Backend | Django 6, DRF, JWT, Celery, Celery Beat, Redis, PostgreSQL, webhooks, idempotency, retries/backoff |
| Infra | Docker Compose, host networking, systemd, DigitalOcean, AWS S3 presigned URLs, GitHub Actions, SSH deploy, black/ruff |
| Domain | healthtech, hospital operations, patient outreach, appointment booking, OPD, escalations, WhatsApp Business API |

## 10. Interview drill

**60-second pitch:** "At Fettle I built the voice agent hospitals use to call patients and
answer their phones, in Telugu, Hindi and English. I moved it off Vapi and Twilio to
self-hosted LiveKit with a SIP trunk, so we controlled latency and cost. Then I made it survive
production on a 4 GB box: host networking for RTP, models baked into the image, per-call Redis
locks so a crashed call can't jam a campaign. First response went from about 4 seconds to under
800 milliseconds, and the dashboard turned calls into answer rate, bookings and rupees for the
hospital."

**Likely questions, with answers:**
- *Why LiveKit over Vapi/Retell?* Control of the media path and recordings, choosing each of
  STT/LLM/TTS ourselves (Soniox handles Telugu/Hindi code-switching), Indian SIP, cost per minute
  at volume. The cost is ops burden, which I paid for in May.
- *How do you keep latency down?* Prewarmed models per process, handshakes opened at job
  assignment, preemptive generation, streaming TTS, endpointing tuned, no runtime model
  downloads, host networking for RTP. Budget per hop: VAD/endpoint ~200-300 ms, STT final, LLM
  first token, TTS first chunk.
- *Why 1.5 s before the greeting?* The SIP RTP path isn't stable right after answer, so early
  audio gets clipped. It's a trade between clipped greetings and dead air.
- *How does concurrency work and why not a semaphore?* Per-call keys with TTL; the count is the
  live keys. Self-healing on crash. `KEYS` is fine at N ≤ 3; at scale use a ZSET with expiry
  scores or a Lua script for atomic check-and-set.
- *Is the count check racy?* Yes, slightly: two workers can both see `limit-1`. Acceptable at
  limit 2 (worst case one extra call). The fix is a Lua script doing SCAN-count + SET atomically.
- *How do you handle the LLM getting flows wrong?* Tools for every side effect, IST date
  grounding and past-date rejection, duplicate-booking guard. The team later moved handoff and
  confirmation turns into a deterministic state machine.
- *Multi-tenancy?* Tenant = hospital; every query filtered by the hospital taken from the JWT
  user. I wrote the spec for column-based tenancy (`hospital_id` on a base model, HospitalConfig
  with DID / WABA / prompt prefix / branding) for the FastAPI migration.
- *What would you do differently?* Tests first (coverage was thin); secrets out of the repo from
  day one; a metrics pipeline (Prometheus/OTel is installed, not wired); `SCAN` instead of
  `KEYS`; a separate media node.

**Weaknesses to own:** thin automated tests; secrets were committed to the repo (deploy key,
LiveKit keys), so rotate them; the very commit-heavy fix sprints show iteration in production
rather than staging; single host, no HA.

## 11. Progression (first → last commit), see `../progression.md` §3
Vapi + Twilio prototype (10.7K lines, 0 tests, Feb 23) → self-hosted LiveKit + SIP (Feb 28) → Soniox en/hi/te + gpt-4o (Apr 9) → latency sprint (May 23-26: first greeting **~4 s → <800 ms**) → host networking + baked models (**CPU -30%**) → crash-safe key locks (Jun 15) → metrics audit (answer rate fixed from an always-100% bug; data freshness 5 min → 5 s). 16.8K lines and 29 tests at handoff.
- Bullet: `[1-line]` Took a hospital voice agent from a managed-platform prototype to a self-hosted trilingual production stack in four months, cutting first-response latency from ~4 s to under 800 ms and CPU by 30% on a 4 GB host.
