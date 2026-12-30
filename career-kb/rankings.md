---
type: note
title: "rankings"
---

# Rankings, by organization and by role track

Source of truth is [`catalog.yaml`](catalog.yaml); this page is the human view. Scores are 1-5;
composite = 0.25·depth + 0.20·rigor + 0.25·ownership + 0.15·engineering + 0.15·aura.
Tier is the composite plus judgment about how many role tracks a project serves, so a few rows
sit a tier above or below their raw number.

## Overall ranking (re-sorted 2026-10-26: tier first, then composite)

| # | Project | Org | Tier | Composite | One-line proof |
|---|---|---|---|---|---|
| 1 | **Employed by Guaq AI** (`resume-cv/scraper`) | Guaq AI (founder) | S | 5.00 | 616,381 live postings from 14,395 ATS boards, 92% re-verified weekly; 2,683 tests, 30 ADRs; MCP connector submitted to 10+ agent marketplaces |
| 2 | **OR-DML causal estimation** (`aqi-informatics-india`) | MIT research | S | 4.85 | AISTATS 2027 submission; closed form matches a 4,900-run experiment within 2% |
| 3 | **Fettle voice agent** (`fettle_hospital_backend`) | Fettle | S | 4.45 | Trilingual LiveKit SIP agent in production; 67% of commits |
| 4 | **Distributed OCR pipeline** (`dist-gcs-pdf-processing`) | DCPR AI | S | 4.40 | On PyPI; 50TB+ output; 6.5× vs n8n, 2.61× at 3 replicas (benchmarked); Redis locks, DLQ, K8s HPA |
| 5 | **HFT engine** (`hft-engine`) | Independent | S | 4.40 | 15 ns SPSC p99, 27 ns match p99, 8.3M FIX msg/s, perf-verified |
| 6 | **Compositional fashion retrieval** (`multimodal-fashion-retrieval`) | Guaq AI (client) | S | 4.30 | CLIP 0.60 → 1.00 on color-swap queries; R@5 0.913 at ~32 ms |
| 7 | **Open-source PRs** (vLLM, SGLang, Vidur, QOKit, PyLegend, Anthropic SDK) | Independent | A | 4.05 | FlowPrefill -21% P99 TTFT; P-EAGLE Triton kernel 1.6-3.2×; DSpark accept-length fix. **Unmerged: say "proposed"** |
| 8 | Guaq AI Events platform (`events`) | Guaq AI | A | 4.05 | NestJS/Next/Expo monorepo, 65 Prisma models, Stripe + Razorpay |
| 9 | VizBag.AI (`design-viz`) | Guaq AI (client) | A | 3.90 | LLM BoM costing → 3D normal maps → FLUX ControlNet renders |
| 10 | Market OS (`market-os`) | Independent | A | 3.85 | Label-shuffle null test that killed its own backtest |
| 11 | Frappe ↔ Supabase sync (`frappe_supabase_sync`) | Teachafy | A | 3.75 | Two-way sync, conflict resolution, Redis queue |
| 12 | Solar Strategy Desk (`buddywhitman/strategy`) | SolarMobil (experience) | A | 3.70 | DP + MPC + PINN, the code behind the IEEE VTC paper |
| 13 | Fettle unified backend (`fettle-backend`) | Fettle | A | 3.60 | You wrote sprints 1-5 (~15.5K lines) before handoff |
| 14 | WhatsApp HR suite (`hr_agent` + `robin`) | Teachafy | A | 3.40 | Google ADK agent, geofenced clock-in, Frappe HRMS |
| 15 | STM32H750 firmware (`stm32h750b-dk`) + GLV electronics (training report) | SolarMobil | A | 3.85 | FreeRTOS + TouchGFX, DMA2D, 40+ CAN drivers, custom BMS, FastBit upstream fix, 2 vehicle generations (re-scored 2026-10-26 with the SolarMobil documents; table order kept) |
| 16 | ESP32 ECG monitor + Sci. Reports data package | MIT research | B | 3.25 | Pan-Tompkins on ESP32 → Firebase → live charts; N=30 trial dataset released |
| 17 | Fettle hospital dashboard (`frontend_fettel`) | Fettle | B | 3.05 | Fold into #3 |
| 18 | Fettle teledermatology (`fettle_oss_*`, `*-1`) | Fettle | B | 2.80 | LangGraph consult state machine (early architecture only) |
| 19 | RV32I core (`risc-v-core`) | Independent | C | 3.15 | Single-cycle Verilog core + testbench |
| 20 | Counsellor booking (`CounsellorPage`) | Unmuted Care | C | 3.10 | Firebase rules + Playwright E2E |
| 21 | Power BI model-as-code (`powerbi-sales-performance`) | Independent | C | 3.10 | Semantic model generated from Python; analyst roles only |
| 22 | Guaq client sites (`guaqai/aqua`, `bnvca`, ...) | Guaq AI (clients) | C | 2.90 | Aqua Ventures D2C + Razorpay webhooks + WhatsApp AI concierge (B for full-stack) |
| 23 | guaqai.me marketing site | Guaq AI | C | 2.90 | Static blog compiler (JSON-LD/RSS/llms.txt), deferred PostHog, BIMI |
| 24 | Amor Diagnostics (Android) | Fettle | C | 2.75 | Compose + Room; backend mocked |
| 25 | Lead-intel API (`guaq-events-api`) | Guaq AI | C | 2.70 | Qdrant + Gemini, 3 commits |
| 26 | Hackathon organising (`m-hash-display`, org access) | Manipal Hackathon 2025 OC | C | 2.65 | Live event status board; leadership line, confirm role |
| 27 | Vertical demo suite (8 `*-demo` repos) | Guaq AI | C | 2.55 | Sales prototypes at *.guaqai.me; documented n8n/Dify/Ollama design |
| 28 | Team Thrive (`final_team_thrive_*`) | Fettle | C | 2.40 | Shared work; admin/CMS fixes |
| 29 | Solar telemetry dashboard (`solarmobil/dashboard`) | SolarMobil | C | 1.80 | v0-generated; mention only inside #12 |

**Coverage:** every one of the ~211 repositories the account can reach is now either a row above
or an `eliminated:` entry in `catalog.yaml` (40 entries, several grouped). Forks with no PR from
you are grouped in one entry. All 47 authored PRs are accounted for in
[`dossiers/open-source.md`](dossiers/open-source.md).

Private org repos (Fettle, Teachafy, and private Guaq repos) are riskier to named or linked on a
résumé; see `public: false` in the catalog. You've decided not to link any GitHub repo, so every
bullet must carry its own evidence.

## By organization: what each experience entry should lead with

| Org / entry | Lead project | Supporting | Not on the page |
|---|---|---|---|
| **Guaq AI**, Founder | Employed | Events platform; client work: fashion retrieval, VizBag; one clause for client sites (aquaculture D2C, CA firm, education) and the 8-vertical demo suite | lead-intel API, CRM scaffold, marketing site (except growth roles) |
| **Fettle**, SWE Intern (Platform) | Voice agent; 20K+ users across Fettle products | Unified FastAPI backend, hospital dashboard, teledermatology LangGraph | Thrive, Amor, PWA sync (fold into the 20K line) |
| **Teachafy Labs**, AI Eng Intern | WhatsApp HR agent (Google ADK), Frappe ↔ Supabase sync | geofenced clock-in (robin) | forks (supabase, easypanel). The OCR pipeline is shared: built at DCPR, productized and published here (ledger pipeline_attribution) |
| **DCPR AI**, Data Eng Intern | Distributed OCR pipeline: built here, 50TB+ output | | the PyPI/v2/benchmark facts (they sit under Teachafy) |
| **SolarMobil**, Electronics Head (experience; ~40-member team) | by track: embedded/automotive → GLV ECU + 40+ CAN drivers, BMS, DMA2D cluster, FastBit fix; controls/research → Strategy Desk + MPC → IEEE VTC 2026 | 4 km telemetry, 2 patents from this work, 8 awards, vendor deals (50% MPPT, NVIDIA, Solcast, NXP NDA), taskphase/mentoring | telemetry dashboard; any strategy time/energy-gain claim (not supported yet: dossier §0) |
| **Research** | OR-DML (AISTATS) | Sci. Reports biofeedback (ECG monitor + released dataset) | |
| **Open source** (its own section) | vLLM FlowPrefill | SGLang P-EAGLE + DSpark fix, Vidur MoE/P-D, QOKit kernel, Anthropic SDK | vLLM SSD (closed-as-slop), listmonk, marketplace listings |
| **Projects** section | HFT engine, Market OS | RV32I, Power BI (analyst roles only) | everything eliminated |
| **Leadership / activities** | Hackathon organising committee (confirm) | Student Council Dev Lead, Cryptonite CTF taskphase | |

## Best five per role track (2026 targets)

| Track | Projects, in order | Keywords to make sure the page carries |
|---|---|---|
| **ML infra / inference / LLM serving** *(new)* | vLLM FlowPrefill + SGLang P-EAGLE/DSpark (OSS), voice agent (real-time inference ops), HFT engine (latency discipline), DCPR pipeline (throughput + rate limits), Vidur MoE/P-D | speculative decoding, EAGLE, scheduler preemption, TTFT/TPOT, KV cache, Triton, CUDA events, disaggregated P/D, MoE, p99 latency |
| **SWE / backend** | Employed, voice agent, DCPR pipeline, unified backend, events | distributed systems, PostgreSQL, Redis locks, queues, REST, OAuth, CI/CD, Docker, testing |
| **AI engineer / LLM apps / agents** | Employed (MCP server + agent plugins), voice agent, WhatsApp ADK agent, VizBag, teledermatology LangGraph | MCP, tool calling, agents, LangGraph, Google ADK, voice AI, structured outputs, evals, RAG |
| **ML engineer / applied scientist** | Fashion retrieval, OR-DML, Market OS, Employed ranking, P-EAGLE (OSS) | CLIP, retrieval, re-ranking, P@k/R@k, ablations, causal inference, walk-forward validation |
| **Research (MS/PhD, research intern)** | OR-DML, VTC strategy, Sci. Reports biofeedback, fashion retrieval write-up, Vidur P/D model | Double ML, HMMs, MPC, PINNs, reproducibility, publications |
| **Quant dev / HFT** | HFT engine, Market OS, QOKit GPU kernel (OSS, JPMorgan), OR-DML, Employed (data pipelines at scale) | C++20, lock-free, memory ordering, p99 latency, kernel bypass, FPGA, CUDA, backtesting |
| **Quant research** | Market OS, OR-DML, HFT engine | walk-forward, purged CV, null tests, regime models, SHAP |
| **Data engineering** | DCPR pipeline (50TB+), Employed ingestion, sync service, Market OS fetchers | ETL, dedup, data quality, idempotency, exactly-once, backfills, Parquet, BigQuery |
| **Platform / DevOps / SRE** | Employed CI/CD + edge node, DCPR pipeline (K8s HPA, measured scaling), voice agent ops, unified backend deploys | GitHub Actions, Docker, Kubernetes, Cloudflare, observability (Sentry/Axiom/PostHog), runbooks |
| **Full-stack / product engineer** | Employed, events, VizBag, Aqua Ventures storefront, hospital dashboard | Next.js, React, TypeScript, NestJS, Prisma, payments (Razorpay/Stripe webhooks), auth |
| **Founding engineer / startup** | Employed, events, voice agent, VizBag, Guaq client delivery (sites + demo suite) | 0→1, shipped to prod, payments, GTM, clients, owned everything |
| **Forward-deployed / solutions** | Voice agent (hospital deployments), sync service, WhatsApp HR, Aqua WhatsApp concierge, unified backend migration | customer integrations, ERP (Frappe), telephony, WhatsApp, migrations |
| **SDK / DevRel / developer tools** *(new)* | Employed MCP + npm CLI + 10 marketplace submissions, Anthropic SDK streaming PR, DCPR PyPI package | SDKs, CLIs, MCP, packaging, docs, developer experience |
| **Data analyst / BI** | Power BI model-as-code, Market OS, Employed observability | DAX, Power BI, SQL, dashboards, KPIs |
| **Embedded / firmware** | STM32H750 firmware, ECG monitor, Strategy Desk (XBee/Pi), HFT FPGA parser | FreeRTOS, STM32 HAL, I2C/UART, ESP32, DSP |
| **VLSI / FPGA / hardware** | RV32I core, HFT Verilog FIX parser, STM32 firmware | Verilog, testbench, Vivado, RTL |
| **Controls / robotics / EV** | Strategy Desk (VTC), firmware, ECG sensor fusion | MPC, DP, EKF, CasADi, PINNs |
| **Security** *(new, thin)* | Cryptonite CTF taskphase, Employed abuse-risk engine + OAuth/PKCE, DCPR lock-correctness fix | CTF, OWASP, auth, webhook verification, secrets hygiene |
