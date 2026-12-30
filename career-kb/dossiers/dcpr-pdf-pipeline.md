---
type: note
title: "dcpr pdf pipeline"
---

# DCPR AI: Distributed OCR + Translation Pipeline (dist-gcs-pdf-processing)

```yaml
id: pdf-pipeline
org: dcpr_ai                    # Data Engineering Intern
role_held: Sole author and operator (55 commits). Published to PyPI
repos: [buddywhitman/dist-gcs-pdf-processing (public), Teachafy/pdf-cleaner (identical history mirror)]
period_in_git: 2025-07-03 -> 2025-09-17
public: true                    # the package is on PyPI under your name, so it can be linked
tracks: [data-eng, backend, platform, devops, document-ai, ai-eng]
tier: S   # 50TB+ output; measured throughput progression in ../progression.md §1
```

> **✅ Resolved 2026-10-26:** DCPR AI and Teachafy Labs are sister companies, and Teachafy was an internal transfer. You **built** the pipeline at DCPR (Jul-Dec 2024; 50TB+ output) and **used, maintained, improved and published** it at Teachafy (Jul-Dec 2025). The public 2025 git history (v1 → v2, PyPI, K8s HPA) is the Teachafy-era work. Split the facts per `claims/ledger.yaml` → `pipeline_attribution`.
>
> *(Previous note, kept for context:)* the git history runs **Jul-Sep 2025**, but résumés list DCPR AI
> as **Jul-Dec 2024**. Also, the `Teachafy/pdf-cleaner` mirror and the "EasyPanel deployment"
> commits point to Teachafy infrastructure. Pick one story: either the DCPR dates on the résumé
> are wrong, or this public repo is a 2025 re-implementation of the 2024 DCPR system. Interviewers
> look at commit dates.

## 0. The 30-second version

Real-estate regulatory documents (Maharashtra DCPR / MahaRERA circulars, government
resolutions, fee notices) arrive as scanned bilingual Hindi/Marathi-English PDFs. I built a
fault-tolerant, horizontally scalable worker that watches a GCS bucket or a Google Drive folder.
For each PDF it splits pages, runs **Gemini OCR + literal Hindi→English translation into
Markdown** per page with global rate limiting, renders each page back to PDF, merges them, and
uploads the result. It resumes after crashes, never double-processes a file across replicas,
dead-letters failures, and autoscales on Kubernetes. It is published to PyPI
(`dist-gcs-pdf-processing`). **50TB+ of output during my tenure** (grade A).

## 1. Architecture

```mermaid
flowchart LR
  SRC[(GCS bucket source/ prefix<br/>or Drive folder)] -->|poll every POLL_INTERVAL s,<br/>or POST /gcs-event| W
  subgraph W[Worker replica · K8s HPA 1-10]
    L{distributed_lock<br/>Redis SET NX EX 300<br/>or fcntl/msvcrt file lock} --> V[validate PDF<br/>pypdf]
    V --> S[split into pages]
    S --> P[[ThreadPoolExecutor<br/>MAX_CONCURRENT_WORKERS=8 pages]]
    P --> G[Gemini 1.5 Pro OCR→Markdown<br/>+ Hindi→English<br/>global Semaphore=10, 3 retries]
    G --> R[Markdown → HTML → PDF<br/>WeasyPrint]
    R --> M[merge PdfWriter]
    PR[(progress JSON per file:<br/>pages done, merged path,<br/>worker id, last_update)] <--> P
  end
  M --> DST[(processed/ prefix<br/>or Drive dest folder)]
  W -->|failures| DLQ[(dead_letter.log)]
  W -->|errors| SB[(Supabase error table)]
  W --> LOG[(structured JSON logs)]
  API[FastAPI: / /health /status /logs /metrics /config<br/>POST /gcs-event · POST /process-file] --- W
```

## 2. Components and parameters

| Piece | Detail |
|---|---|
| Package | `dist-gcs-pdf-processing`, src layout, pyproject + setup.py. PyPI releases **0.1.0, 1.0.0, 2.0.0** (2.0.7 in source). CLI entry points: `dist-gcs-worker`, `dist-drive-worker`, `dist-gcs-api`, `dist-drive-api` |
| Storage abstraction | `storage_interface.py`: one interface, two backends (GCS via service account in `gcs_utils.py`; Drive via OAuth2 in `drive_utils_oauth2.py`, ~310 lines) |
| Concurrency | file level `MAX_CONCURRENT_FILES=3`; page level `MAX_CONCURRENT_WORKERS=8` (ThreadPoolExecutor + semaphore); **global Gemini cap `GEMINI_GLOBAL_CONCURRENCY=10`** (threading.Semaphore) so a fleet can't exceed the API quota |
| Retries | `MAX_RETRIES=3` per page with a 2 s backoff; a file fails only if zero pages succeed; partial pages are recorded |
| Distributed lock | Redis `SET lock_key value NX EX 300`, value = `WORKER_INSTANCE_ID_timestamp`; release only if still owner (`GET == value`, then DEL); falls back to file locks (`fcntl.flock` on Unix, `msvcrt.locking` on Windows) when Redis is unavailable |
| Resume | `logs/progress/<file>_progress.json` holds completed pages, merged-PDF path, status (`upload_failed`, …), worker instance and last update. A restarted worker skips finished pages; cached Markdown is reused and then deleted after upload |
| OCR prompt | "Extract text … Markdown, preserve formatting, tables as Markdown tables, translate Hindi to English literally, no notes or comments." `generationConfig`: temperature 0.4, topK 40, topP 0.95, maxOutputTokens 2048; inline base64 PDF page |
| Rendering | Markdown → HTML → PDF with **WeasyPrint** (GTK/Pango deps in Docker and CI), merged with `pypdf.PdfWriter` |
| Shutdown | SIGINT/SIGTERM handlers clean temp dirs; `atexit`-registered temp-dir cleanup; old-file cleanup task |
| Polling | `list_new_files` runs under a timeout via an executor, so a hung storage call skips one poll instead of freezing the worker; `in_progress` set with done-callbacks |
| Observability | JSON event logs with a `trace_id` per file, dead-letter log, Supabase error table (with its own fallback to dead-letter), `/status`, `/logs`, `/metrics` (files/pages processed, errors), `/config` |
| Containers | Dockerfile (Debian Trixie package names fixed for WeasyPrint), docker-compose with a Redis service and scalable worker service |
| Kubernetes | `namespace`, `configmap`, `secrets`, `redis-deployment`, `worker-deployment`, `api-deployment` (2 replicas, requests 250m/512Mi, limits 500m/1Gi), `monitoring.yaml`, **HPA**: min 1 / max 10 (CPU 70%, memory 80%) for workers, a second HPA 1-5, and 2-10 for the API |
| CI/CD | GitHub Actions `ci.yml`: install GTK/WeasyPrint deps, pytest, uvicorn smoke test, Docker build + container smoke test. `pypi-release.yml`: build and publish on release (a GitHub Packages publish was attempted and dropped after persistent 404s) |
| Tests | 6 modules / ~580 lines (gcs utils, integration, logging, OCR, utils, worker), test PDFs are real circulars (`2022-03-17 Maharera Circular 39A.pdf`, `Survey Dept. fees 2022-23`, `Premium GR`, `EP Sanction`) |

## 3. Decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| **Page-level parallelism + a global API semaphore** | pages are independent; throughput scales with pages while the Gemini quota stays the hard ceiling | per-process semaphore: across N replicas the true cap is N × 10. A Redis token bucket would be the fleet-wide fix |
| **Redis lock with owner check, plus file-lock fallback** | stops two replicas processing the same file; still runs on a laptop without Redis | the 300 s TTL must exceed the longest per-file step, or two workers can overlap; renewal (heartbeat) is the upgrade |
| **Progress files instead of a DB** | zero extra infrastructure; survives restarts on the same volume | not shared across pods unless on a shared volume; the upgrade is progress in Redis or Postgres |
| **LLM OCR (Gemini) over Tesseract** | mixed Devanagari/English, tables and stamps; translation and Markdown structure in one pass | cost per page and non-determinism (temperature 0.4); hallucination risk. Mitigation: a "literal translation, no comments" prompt |
| **Re-render to PDF** | downstream users wanted a readable English PDF that mirrors the original | WeasyPrint system deps made Docker/CI fiddly (a series of Debian Trixie fixes) |
| **Polling + optional push (`/gcs-event`)** | works with Drive (no native push) and GCS | polling latency = `POLL_INTERVAL` (default 30 s) |
| **Dead letter + Supabase** | failures are visible to non-engineers and replayable | two error sinks to reconcile |

## 4. Problems I hit

- **Hung storage list calls** froze the loop → run `list_new_files` in an executor with a timeout and skip that poll.
- **Duplicate processing** when scaling replicas → distributed lock plus owner-checked release.
- **Crashes mid-file** wasted every page done so far → per-file progress and resume.
- **Gemini 429s** at high concurrency → global semaphore and per-page retries.
- **Packaging:** missing dependencies in pyproject, GitHub Release permissions for the PyPI workflow, GitHub Packages 404s (dropped), `.env` path detection on EasyPanel deploys.

## 4b. Bugs I found later by benchmarking every version (fixed in PR #2)
- A flake8 cleanup commit (`b46cc59`, 2025-09-14) removed the `f` from 21 f-strings. On v2.0.1-v2.0.13:
  - every page of a PDF was written to `page_{i+1:04d}.pd`, so an N-page file was OCR'd as its last page N times;
  - the lock key became the literal `pdf_processing:{file_name}`, so all files shared one lock and some were skipped;
  - the Supabase header was the literal `Bearer {SUPABASE_API_KEY}`.
- Since v2.0.0, two lock bugs:
  - the file lock was released before the protected work ran;
  - Redis contention fell through to a local file lock, so replicas double-processed.
- **PyPI 2.0.0 crashes on every file** (`UnboundLocalError` from assigning `redis_client` inside the lock function). It was fixed on master and never re-published.
- The fix:
  - restored the f-prefixes, preserving CRLF;
  - Redis is authoritative when reachable;
  - the file lock is held for the whole critical section (`flock`/`msvcrt`, released in `finally`);
  - 5 regression tests, including an AST guard that fails CI on any `{name}` placeholder in a non-f string. All 5 fail on the old code and pass on the fix.
- *Interview angle:* "a lint pass silently corrupted multi-page output, and only an end-to-end benchmark against real documents caught it. Now an AST test does."

## 5. Metrics

| Metric | Value | Grade |
|---|---|---|
| Output processed during tenure | **50TB+** | A |
| Published releases | 3 on PyPI (0.1.0, 1.0.0, 2.0.0) | V |
| Throughput vs the n8n flow it replaced | **6.5×** (27.4 → 177.7 pages/min, same corpus, one worker), ≈33× counting n8n's fixed 30 s wait | V (benchmark, progression.md §1) |
| Horizontal scaling (fixed build) | 1 → 3 replicas: 101 → **264 pages/min (2.61×, 87% efficiency)**, exactly-once delivery with file or Redis locks | V |
| Waste removed by the lock + f-string fix | v2.0.13 at 3 replicas: 76 uploads / 245 OCR calls for 60 files / 204 pages → fixed: 60 / 204 (**-16% uploads, -17% Gemini calls**), 19% faster | V |
| PyPI downloads | 22 last month / 6 last week (Oct 2026) | V |
| Autoscaling envelope | workers 1-10 pods (CPU 70% / mem 80%), API 2-10 | V |
| Concurrency per worker | 3 files × 8 pages, global 10 Gemini calls | V |
| Code / tests | ~1.7K lines source, ~580 lines tests, 6 test modules | V |
| Turnaround / cost | résumé says "-80% turnaround, $600+/month saved" | U, needs a source. The benchmark supports a V alternative: "6.5× throughput vs the n8n flow" |

### ROI (P, projected: show the formula, then fill in)
- **Manual baseline:** pages × (minutes per page for manual transcription and translation ÷ 60) × hourly cost. Example (P): 100K pages × 6 min = 10,000 person-hours.
- **Pipeline:** pages × Gemini cost per page + compute. With 8 pages in parallel × N pods, wall-clock ≈ pages × avg_latency / (8 × N × files).
- To claim "-80% turnaround", pull pages per day before vs after from the JSON logs (`files processed`, `pages processed`).

## 6. Bullet bank

- `[data-eng][2-line]` Built a distributed OCR and translation pipeline for bilingual government PDFs (GCS/Drive → page-parallel Gemini OCR → Markdown → re-rendered PDF) that produced 50TB+ of output, with crash-resume, Redis distributed locks and dead-letter queues.
- `[platform][1-line]` Deployed it on Kubernetes with HPA autoscaling (1-10 workers at 70% CPU), a global API rate limiter shared across 8-way page concurrency, health and metrics endpoints, and graceful SIGTERM shutdown.
- `[backend][1-line]` Packaged and published it to PyPI with a pluggable storage interface (GCS service account / Drive OAuth2), CLI entry points and a CI pipeline with Docker smoke tests.
- `[data-eng][1-line]` Replaced a sequential n8n workflow with a page-parallel Python worker (6.5× throughput on the same corpus) that scales near-linearly across replicas (2.61× at 3) with exactly-once delivery under Redis or file locks.
- `[reliability][1-line]` Benchmarked every release against real government circulars, found a lint-induced regression that OCR'd every multi-page PDF as its last page and a lock bug that duplicated ~20% of Gemini calls, and fixed both with AST-level regression tests.
- `[ai-eng][1-line]` Wrote LLM OCR that turns Hindi-English scanned regulatory circulars and their tables into structured English Markdown, with retries and per-page fault isolation.

## 7. Keywords
Python, distributed systems, Redis distributed lock, idempotency, checkpoint/resume,
backpressure, rate limiting, semaphores, ThreadPoolExecutor, dead-letter queue, Kubernetes,
HPA, Docker, GCS, Google Drive API, OAuth2, service accounts, Gemini, LLM OCR, document AI,
translation, WeasyPrint, pypdf, FastAPI, Supabase, structured logging, PyPI, GitHub Actions.

## 8. Interview drill
- *Two workers grab the same file?* `SET NX EX`; only the owner releases. Weakness: if
  processing outlasts the TTL, another worker can take it, so add lock renewal or a fencing
  token.
- *How is the global rate limit enforced across pods?* It isn't, strictly: it's a
  per-process semaphore. Fix: a Redis token bucket or a central queue, or set
  `GEMINI_GLOBAL_CONCURRENCY = quota / max_replicas`.
- *Why threads, not asyncio?* Blocking SDK and HTTP calls plus WeasyPrint; threads were the
  quickest correct choice. Calls are I/O-bound, so the GIL isn't the bottleneck.
- *Exactly-once?* At-least-once per page with idempotent outputs (deterministic page paths,
  progress file). Upload is the commit point.
- *What breaks at 10× scale?* Progress files on local disk (move to a DB), polling (move to
  GCS Pub/Sub notifications), the per-pod rate limit, and WeasyPrint CPU cost.
