# Rankings, by organization and by role track

Source of truth is [`catalog.yaml`](catalog.yaml); this page is the human view. Scores are 1-5;
composite = 0.25·depth + 0.20·rigor + 0.25·ownership + 0.15·engineering + 0.15·aura.
Tier is the composite plus judgment about how many role tracks a project serves, so a few rows
sit a tier above or below their raw number.

## Overall ranking

| # | Project | Org | Tier | Composite | One-line proof |
|---|---|---|---|---|---|
| 1 | **Employed by Guaq AI** (`resume-cv/scraper`) | Guaq AI (founder) | S | 5.00 | 616,381 live postings from 14,395 ATS boards, 92% re-verified weekly; 2,683 tests, 30 ADRs |
| 2 | **OR-DML causal estimation** (`aqi-informatics-india`) | MIT research | S | 4.85 | AISTATS 2027 submission; closed form matches 4,900-run experiment within 2% |
| 3 | **Fettle voice agent** (`fettle_hospital_backend`) | Fettle | S | 4.45 | Trilingual LiveKit SIP agent in production; 67% of commits |
| 4 | **HFT engine** (`hft-engine`) | Independent | S | 4.40 | 15 ns SPSC p99, 27 ns match p99, 8.3M FIX msg/s, perf-verified |
| 5 | **Compositional fashion retrieval** (`multimodal-fashion-retrieval`) | Guaq AI (client) | S | 4.30 | CLIP 0.60 → 1.00 on color-swap queries; R@5 0.913 at ~32 ms |
| 6 | Guaq AI Events platform (`events`) | Guaq AI | A | 4.05 | NestJS/Next/Expo monorepo, 65 Prisma models, Stripe + Razorpay |
| 7 | Distributed OCR pipeline (`dist-gcs-pdf-processing`) | DCPR AI | **S** | 4.40 | On PyPI; 50TB+ output; 6.5× vs n8n, 2.61× at 3 replicas (benchmarked); Redis locks, DLQ, K8s HPA |
| 8 | VizBag.AI (`design-viz`) | Guaq AI (client) | A | 3.90 | LLM BoM costing → 3D normal maps → FLUX ControlNet renders |
| 9 | Market OS (`market-os`) | Independent | A | 3.85 | Label-shuffle null test that killed its own backtest |
| 10 | Frappe ↔ Supabase sync (`frappe_supabase_sync`) | Teachafy | A | 3.75 | Two-way sync, conflict resolution, Redis queue |
| 11 | Solar Strategy Desk (`buddywhitman/strategy`) | SolarMobil (experience) | A | 3.70 | DP + MPC + PINN, the code behind the IEEE VTC paper |
| 12 | Fettle unified backend (`fettle-backend`) | Fettle | A | 3.60 | You wrote sprints 1-5 (~15.5K lines) before handoff |
| 13 | WhatsApp HR suite (`hr_agent` + `robin`) | Teachafy | A | 3.40 | Google ADK agent, geofenced clock-in, Frappe HRMS |
| 14 | STM32H750 firmware (`stm32h750b-dk`) | SolarMobil | B | 3.30 | FreeRTOS + TouchGFX, GPS, I2C, QSPI boot |
| 15 | ESP32 ECG monitor (SciChart fork branch) | MIT research | B | 3.25 | Pan-Tompkins on ESP32 → Firebase → live charts |
| 16 | RV32I core (`risc-v-core`) | Independent | C | 3.15 | Single-cycle Verilog core + testbench |
| 17 | Counsellor booking (`CounsellorPage`) | Unmuted Care | C | 3.10 | Firebase rules + Playwright E2E |
| 18 | Fettle hospital dashboard (`frontend_fettel`) | Fettle | B | 3.05 | Fold into #3 |
| 19 | Fettle teledermatology (`fettle_oss_*`) | Fettle | B | 2.80 | LangGraph consult state machine (early architecture only) |
| 20 | Amor Diagnostics (Android) | Fettle | C | 2.75 | Compose + Room; backend mocked |
| 21 | Lead-intel API (`guaq-events-api`) | Guaq AI | C | 2.70 | Qdrant + Gemini, 3 commits |
| 22 | Team Thrive (`final_team_thrive_*`) | Fettle | C | 2.40 | Shared work; admin/CMS fixes |
| 23 | Solar telemetry dashboard (`solarmobil/dashboard`) | SolarMobil | C | 1.80 | v0-generated; mention only inside #11 |

20 repos eliminated (empty, forks with no commits from you, teammates' repos, scaffolds,
duplicates): see `eliminated:` in `catalog.yaml`.

Private org repos (Fettle, Teachafy) are never named or linked on a résumé; see `public: false` in the catalog.

## By organization: what each experience entry should lead with

| Org / entry | Lead project | Supporting | Not on the page |
|---|---|---|---|
| **Guaq AI**, Founder | Employed | Events platform; client work: fashion retrieval, VizBag | lead-intel API, CRM scaffold |
| **Fettle**, SWE Intern (Platform) | Voice agent; 20K+ users across Fettle products | Unified FastAPI backend, hospital dashboard, teledermatology LangGraph | Thrive, Amor, PWA sync (fold into the 20K line) |
| **Teachafy Labs**, AI Eng Intern | WhatsApp HR agent (Google ADK), Frappe ↔ Supabase sync | geofenced clock-in (robin) | forks (supabase, easypanel); the OCR pipeline (it's DCPR's) |
| **DCPR AI**, Data Eng Intern | Distributed OCR pipeline (50TB+ output, on PyPI) | | |
| **Research** | OR-DML (AISTATS) | Strategy Desk (VTC), ECG monitor (Sci. Reports) | |
| **SolarMobil**, Strategy & Embedded Engineer (experience) | Strategy Desk → IEEE VTC 2026 | STM32H750 firmware, 3 patents, telemetry warehouse | telemetry dashboard |
| **Projects** section | HFT engine, Market OS | RV32I, Power BI (analyst roles only) | everything eliminated |

## Best five per role track (2026 targets)

| Track | Projects, in order | Keywords to make sure the page carries |
|---|---|---|
| **SWE / backend** | Employed, voice agent, unified backend, events, sync service | distributed systems, PostgreSQL, Redis, Celery/queues, REST, OAuth, CI/CD, Docker, testing |
| **AI engineer / LLM apps / agents** | Employed (MCP server + agent plugins), voice agent, WhatsApp ADK agent, VizBag, teledermatology LangGraph | MCP, tool calling, agents, LangGraph, Google ADK, voice AI, structured outputs, evals, RAG |
| **ML engineer / applied scientist** | Fashion retrieval, OR-DML, Market OS, Employed ranking, ECG DSP | CLIP, retrieval, re-ranking, P@k/R@k, ablations, causal inference, walk-forward validation |
| **Research (MS/PhD, research intern)** | OR-DML, VTC strategy, Sci. Reports ECG, fashion retrieval write-up, Market OS log | Double ML, HMMs, MPC, PINNs, reproducibility, publications |
| **Quant dev / HFT** | HFT engine, Market OS, OR-DML, Employed (data pipelines at scale) | C++20, lock-free, memory ordering, p99 latency, kernel bypass, FPGA, backtesting |
| **Quant research** | Market OS, OR-DML, HFT engine | walk-forward, purged CV, null tests, regime models, SHAP |
| **Data engineering** | Employed ingestion, OCR pipeline, sync service, Market OS fetchers | ETL, dedup, data quality, idempotency, backfills, Parquet, BigQuery |
| **Platform / DevOps / SRE** | Employed CI/CD + edge node, OCR pipeline (K8s HPA), voice agent ops, unified backend deploys | GitHub Actions, Docker, Kubernetes, Cloudflare, observability (Sentry/Axiom/PostHog), runbooks |
| **Full-stack / product engineer** | Employed, events, VizBag, hospital dashboard, counsellor app | Next.js, React, TypeScript, NestJS, Prisma, payments, auth |
| **Founding engineer / startup** | Employed, events, voice agent, VizBag | 0→1, shipped to prod, payments, GTM, owned everything |
| **Forward-deployed / solutions** | Voice agent (hospital deployments), sync service, WhatsApp HR, unified backend migration | customer integrations, ERP (Frappe), telephony, migrations |
| **Data analyst / BI** | Power BI model-as-code, Market OS, Employed observability | DAX, Power BI, SQL, dashboards, KPIs |
| **Embedded / firmware** | STM32H750 firmware, ECG monitor, Strategy Desk (XBee/Pi), HFT FPGA parser | FreeRTOS, STM32 HAL, I2C/UART, ESP32, DSP |
| **VLSI / FPGA / hardware** | RV32I core, HFT Verilog FIX parser, STM32 firmware | Verilog, testbench, Vivado, RTL |
| **Controls / robotics / EV** | Strategy Desk (VTC), firmware, ECG sensor fusion | MPC, DP, EKF, CasADi, PINNs |
