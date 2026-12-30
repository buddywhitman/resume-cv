---
type: note
title: "progression"
---

# Progression: how each system improved from first commit to last

Measured 2026-10-26 from the repos' own git history (`git show <rev>:<file>` at sampled
commits), the repos' recorded before/after measurements, and one fresh benchmark (the DCPR
pipeline, section 1). Grades: **V** = measured today from git or a rerun; **R** = before/after
recorded in the repo's own docs at the time.

Use these as "improved X from A to B" bullets. They answer the interview question *"what did
you actually change, and by how much?"*

---

## 1. DCPR AI: distributed OCR pipeline (dist-gcs-pdf-processing)

**Lineage:** an n8n workflow (`DEPRECATED_N8N_FLOW.json`: sequential `splitInBatches` loops,
page split/merge/convert through a Stirling-PDF HTTP service, CloudConvert with a fixed **30 s
Wait** node, merge batching of 1,000 items per 3,600,000 ms) → **v0.1.0 / 1.0.0** Python worker
(Jul 2025, PyPI) → **v2.0.0** unified worker (Sep 2025, PyPI: resume, distributed locks, Drive
backend, Kubernetes HPA).

**Benchmark (V, rerun today):** each version's own processing code on the real test circulars
(5 MahaRERA/government PDFs, replicated to 60 files / 204 pages), with only the network edges
stubbed (Gemini OCR = fixed latency ±20% jitter; storage = local copy). Real page splitting,
Markdown → HTML → PDF rendering (WeasyPrint) and merging. 4-vCPU Xeon @ 2.8 GHz.

**Run A: version lineage, one worker, OCR latency 2 s/page**

| Version | Pages/min | Wall time | Files delivered | OCR calls | vs n8n |
|---|---|---|---|---|---|
| n8n-equivalent (sequential, Wait node excluded) | 27.4 | 446.8 s | 60/60 | 204 | 1× |
| n8n-equivalent incl. the fixed 30 s CloudConvert Wait per file (P, +1,800 s) | ≈5.4 | ≈2,247 s | | | |
| **v1.0.1** (page-parallel worker) | **177.7** | 68.9 s | 60/60 | 204 | **6.5×** (≈33× with the Wait) |
| v2.0.13 master (as shipped) | 180.3 | 67.9 s | **59/60** (1 file silently skipped) | 197 | |

**Run B: horizontal scaling, OCR latency 4 s/page, replicas sharing one input/output**

| Replicas | Fixed (PR #2) pages/min | Fixed uploads | v2.0.13 pages/min | v2.0.13 uploads / OCR calls |
|---|---|---|---|---|
| 1 | 101.1 | 60 | 106.7* | 57 (3 skipped) / 191 |
| 2 | 190.4 (1.88×) | 60 | 173.4 | 64 / 207 |
| 3 | **264.0 (2.61×)** | **60** | 221.4 | **76 / 245** |
| 3, Redis lock | 259.8 | 60 | 213.9 | 77 / 251 |

\*counts 204 pages over the run although only 191 were OCR'd.

**What the numbers say (V):**
- n8n → v1: **6.5× throughput** on processing alone, ≈33× once the fixed 30 s wait is counted.
- The fixed v2 scales **near-linearly (2.61× at 3 replicas, 87% efficiency)** with exactly-once
  delivery, with or without Redis.
- v2.0.13 at 3 replicas wastes **16 duplicate uploads and 41-47 extra Gemini calls per 204 pages
  (≈20-23% of OCR spend)**, and is 16-19% slower than the fix. On one replica it drops files.
- At 3 replicas × 8 pages × (Gemini at 4 s), the fix sustains ≈15.8K pages/hour; on the K8s
  HPA ceiling of 10 workers, linear projection (P) ≈ 50K pages/hour, bounded in practice by
  the Gemini quota (`GEMINI_GLOBAL_CONCURRENCY` per pod).

**Defects found by this benchmark (V) and fixed** in buddywhitman/dist-gcs-pdf-processing PR #2:
- A lint pass on 2025-09-14 (`b46cc59`) dropped the `f` from 21 strings. On master (v2.0.1-v2.0.13) that meant:
  - an N-page PDF was OCR'd as **its last page N times** (proved: 7 paths returned, 1 unique);
  - **all files shared one lock**, so files were silently skipped (1-3 of 60 in the runs above);
  - the Supabase auth header was a literal string.
- Older defects, there since v2.0.0: the file lock was released before work began, and Redis contention fell through to a local file lock, so two replicas could process the same file.
- **PyPI 2.0.0 (the published package) crashes on every file**: `distributed_lock` assigns
  `redis_client = None` inside the function, which makes the name local, so the first
  `if redis_client:` raises `UnboundLocalError` with or without Redis. Fixed on master on
  2025-09-17 (`b1c6e5e`) but never re-published. It has none of the f-string bugs. Action:
  publish **2.0.14** from PR #2 so `pip install` gets a working build.

**Interview line:** "I took a sequential n8n flow to a page-parallel, horizontally scalable
worker, then benchmarked every version against the same corpus. That benchmark caught a
lint-induced regression that would have corrupted every multi-page document, and I fixed it
with regression tests."

---

## 2. Employed by Guaq AI

| Metric | First measured | Last | Change | Grade |
|---|---|---|---|---|
| Employer boards (`targets.json`) | 1,119 (2026-07-09) → **4,962 inflated** by generators (08-05) → **2,143 verified** after the fabrication purge (08-23) | **14,395** (10-25) | **6.7×** verified growth in 9 weeks | V |
| Source scrapers (classes) | 19 (07-09) | 49 (10-25) | 2.6× | V |
| Live index (active postings) | ~42.9K (08-23, ADR 020) | **616,381** (10-26, API) | **~14×** in 9 weeks (46.8K → ~335K → 386K → 604K along the way) | R → V |
| Re-confirmed live within 7 days | 68% of the catalogue was 15-18 days stale under sequential scraping (ADR 014) | 92% re-seen in the last 7 days | stale share 68% → 8% | R → V |
| `scraper/` code / test cases | 25.4K lines / 480 tests (08-30) | 98.9K / **2,683** (10-26) | tests 5.6× in 8 weeks (1,516 on 09-27, 2,181 on 10-09) | V |
| Architecture decision records | 4 (07-09) | 30 | | V |
| Scrape throughput | sequential, ~7 h per pass (missed the 8 h cron) | concurrency 12: 60 targets 4m08s → 53s | **4.7×** | R |
| DNS pre-check | 44.9 s on 80 targets | 24.6 s | 1.8× | R |
| Feed response | 2.2 s (SQL per request) | ~0.1 s (in-memory index) | **~22×** | R |
| Search | 9 s | 0.04 s | **~225×** | R |
| Large Workday tenants | 0 rows (timeout) | Boeing 705, Cadence India 572, Broadcom 360 | ∞ | R |
| Cisco catalogue | lost on 1-in-6 cold TLS failures | ~1,175 roles recovered via transport retries | | R |
| Duplicates | 6,429 duplicate rows | 0 (URL identity) | | R |
| Location "remote" misfiles | 32.8% of rows | 5.4% (only 1.8% unparsed) | | R |
| CI feedback | 6.5-7.5 min monolithic | ~35 s unit-tier feedback (1,957 tests in ~25 s) | ~11× faster feedback | R |

---

## 3. Fettle: hospital voice platform

| Date | Change (git) | Effect |
|---|---|---|
| 2026-02-23 | Imported the Vapi + Twilio prototype (10.7K lines, **0 tests**) | baseline |
| 02-25 → 02-28 | Twilio → CloudConnect SIP, Vapi → self-hosted LiveKit; Asterisk templates; systemd units | owned telephony and media path |
| 04-09 | STT Deepgram nova-3 → **Soniox with en/hi/te hints**; LLM gpt-4.1 → gpt-4o | trilingual code-switching |
| 04-10 | 3-call concurrency limit | first RAM guard |
| 05-17 | Celery drip-feed campaign orchestration | bulk outreach |
| 05-23 | Latency sprint (~20 commits): removed a 3 s AEC delay, named worker, single-agent lock | commit message: "sub-600 ms latency lock" |
| 05-26 | Prewarmed STT handshake; unified worker, shared inference pool; THREAD executor | **first greeting ~4 s → <800 ms**; OOM-safe on 4 GB (R) |
| 05-27 → 06-02 | Host networking for RTP, models baked into the image, narrower port range | **CPU -30%** (R) |
| 06-15 | Per-call Redis TTL key locks (replacing a counter) | no more stalled campaigns |
| 06-21 | Metrics audit | answer-rate denominator fixed (it was always 100%); cache TTL 5 min → 5 s (60× fresher) |
| totals | 10.7K → 16.8K lines; tests 0 → 29 cases (V) | |

**Unified FastAPI backend:** 0 → **184 tests** across my sprint commits (V); 233 today.

---

## 4. Guaq AI client work

**Fashion retrieval** (V, from README history across its 10 commits):
| Metric | First | Last |
|---|---|---|
| 5 PRD queries, P@5 | 0.600 (coverage-capped) | **1.000** (after merging train2020) |
| Benchmark size | 189 → 223 → 258 queries | **2,010** queries (8× harder test) |
| GARMENT P@5 / R@5 | 0.850 / 0.926 (258 easy queries) → 0.798 / 0.889 (2,010) | **0.817 / 0.913** after the profiling retune |
| Query latency | 15-55 ms → 75-190 ms (regression from zero-shot features) → 20-61 ms (batched into ≤2 model calls) | **~30-34 ms** (~7× vs the regressed state) |
| Eval suite runtime | 385.8 s | **0.283 s (1,364×)**, by removing redundant ground-truth recomputation |
| Compositional discrimination | CLIP 0.65 → hybrid 1.00 | CLIP 0.60 → hybrid 1.00 (larger corpus) |

**VizBag:** 105 → 6.1K lines and 0 → 16 tests within a month (V).

**Guaq Events:** Prisma models 19 → 65, API modules 13 → 22, test cases 9 → 477, code 8.6K → 42.7K lines (Feb → Sep 2026, V).

---

## 5. Teachafy
- **Frappe ↔ Supabase sync:** 77 → 109 tests in two days (V).
- **WhatsApp clock-in:** an n8n flow (~10 exported parts, no tests) → a Python service with 14 tests (V).

---

## 6. Research and independent work
- **AISTATS paper repo (V):** result files 0 → 136, generated LaTeX numbers 0 → 247, Python modules 24 → 188 (Mar → Oct 2026). The headline reliability finding (ε/λ rank correlation 0.995 → 0.52 once posteriors are learned) came from that expansion. Appendix Q logs every claim that changed.
- **hft-engine (V):** the order-book and SPSC code is **unchanged** from first to last commit. The progression is correctness and evidence: native-Linux build fixes, a FIX validation bug, a throughput-counter bug (`SetItemsProcessed` missing the iteration multiplier), hazard pointers, a real AF_XDP path (+189 lines), the FPGA parser. The numbers moved because measurement got better, not because the code got faster. The worst case went from "3.0 µs" (undocumented machine) to **11.6 µs** measured natively. Say this honestly.
- **Market OS (R):** the research log downgraded the previous round's "modest edge over buy-and-hold" once the label-shuffle null test showed 67% of the Sharpe survived random labels.
