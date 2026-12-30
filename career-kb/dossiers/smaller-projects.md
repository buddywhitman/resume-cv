---
type: note
title: "smaller projects"
---

# Smaller Projects (B/C tier: use only when a role specifically asks for these skills)

---

## A. RV32I single-cycle RISC-V core (Verilog)

```yaml
id: risc-v-core
repo: buddywhitman/risc-v-core   # 7 commits, 2024-11-13, sole; public
tracks: [vlsi, rtl, hardware, fpga, computer-architecture]
tier: C
```
- **What:** a single-cycle RV32I datapath in Verilog (~740 lines): `pc_logic`, `instruction_mem`,
  `instr_decode` (opcode / funct3 / funct7, immediate generation), `control_logic` (type decode
  from `{instr[30], funct3, opcode}` = 11 decode bits → R/I/S/B/U/J/load; ALU op select;
  JALR PC select), `register_file` (32×32), `alu_module`, `branch_mod` (BEQ, BNE, BLT, BGE, BLTU,
  BGEU via equal / less-than / less-than-unsigned results), `load_mod` / `store_mod` (byte,
  half-word, word selection), `data_mem` (32 words), top `main.v`; testbench with a VCD waveform
  dump.
- **Honest scope:** single cycle, small memories, no pipeline / hazards / CSRs, no riscv-tests
  compliance run. One-day build.
- **To upgrade it into a real VLSI talking point:** 5-stage pipeline with forwarding and hazard
  detection, riscv-tests / riscv-arch-test compliance, FPGA synthesis numbers (LUTs, Fmax), and
  formal checks (SymbiYosys).
- **Bullet:** `[vlsi][1-line]` Designed a single-cycle RV32I core in Verilog (decode, control, ALU, branch unit, load/store alignment, register file) and verified it with a waveform-driven testbench.
- **Drill:** R/I/S/B/U/J immediate encodings; why B/J immediates are shuffled (to keep sign-bit
  and register-field positions fixed); single-cycle critical path (instruction memory → regfile →
  ALU → data memory → writeback); what pipelining changes.

---

## B. Sales Performance BI: Power BI semantic model generated as code

```yaml
id: powerbi-sales
repo: buddywhitman/powerbi-sales-performance   # Coursera capstone, 2026-10; yours
tracks: [data-analyst, bi, analytics-engineer]
tier: C
```
- **What's unusual:** the **Power BI semantic model is generated from Python**
  (`build/gen_model.py` writes PBIP / **TMDL**: database compatibility level 1702, tables,
  relationships, a parameterized source-path expression) instead of being clicked together. There
  are also generators for the report (`gen_report.py`), a **paginated report RDL**
  (`gen_rdl.py` + `paginated_queries.py`), docs (`gen_docs.py`) and PDFs, plus a **test harness**
  (`run_tests.py`) that recomputes each KPI in Python from the Excel source and checks the DAX
  values within tolerance → `test_results.json`, `Testing_Validation_Report.docx`.
- **Model:** a Sales fact with **38 DAX measures** (Total Sales / Target / Budget / COGS, Gross
  Profit and Margin %, Orders, Units, AOV, Customers, satisfaction, discount, target and budget
  attainment, variances, on-track %, closed sales, close rate, colour-coded status, **time
  intelligence: PY, YoY %, YTD, rolling 3M**); a Date table; **what-if parameters** (Volume
  Change, Price Change, Cost Inflation) driving a Scenario Planner page; field-parameter tables
  (Metric Selector, View By).
- **Pages:** Sales Overview, Product Analysis, Customer Analysis, Geographic Performance, Sales Rep
  Detail, Scenario Planner, plus a mobile layout and a monthly paginated report.
- **Bullet:** `[data-analyst][1-line]` Built a six-page Power BI sales performance model as code (TMDL semantic model with 38 DAX measures, time intelligence, what-if scenario parameters, paginated RDL report) with an automated test harness reconciling every KPI against the source data.
- **Drill:** `CALCULATE` / filter context, `SAMEPERIODLASTYEAR` vs `DATEADD`, `TOTALYTD`, why a
  dedicated Date table is needed, field parameters, what-if parameters, star schema.

---

## C. Unmuted Care: counsellor booking web app (freelance)

```yaml
id: counsellor-booking
repo: unmutedcare/CounsellorPage   # 36 of 38 commits, 2026-01 -> 2026-03
tracks: [full-stack, frontend, freelance]
tier: C
```
- **What:** a mental-health counselling marketplace for students. **Student flow:** sign up /
  log in → emotion selection → feeling input → problem description → counsellor calendar →
  payment → countdown to the session → dashboard. **Counsellor flow:** login → profile → set
  timings → upcoming and completed cases. A mentor portal and role selection.
- **Stack:** React + TypeScript + Vite (AI-Studio-scaffolded), Firebase Auth + Firestore (15
  service modules: bookings, sessions, availability, status, profiles), Firebase Hosting,
  `ProtectedRoute`, a privacy-policy modal, **Playwright E2E** (student booking, full sync check,
  production logic check).
- **⚠ Security issue to fix before showing it:** `firestore.rules` is `allow read, write: if
  true` on every document, so the database is world-readable and world-writable (sensitive
  mental-health data). Tell the client; scope rules to `request.auth.uid` and roles.
- **Bullet:** `[full-stack][1-line]` Delivered a counselling booking app for a mental-health startup (student intake, emotion check-in, counsellor scheduling, payments, session countdown) on React and Firebase with Playwright end-to-end tests.

---

## D. GUAQ AI CRM ("Neural Acquisition Matrix"), C tier (prototype)
An AI-Studio React 19 prototype: lead discovery via Gemini Maps / Search grounding, a pipeline
board, a Leaflet map, bespoke outreach templates, campaign manager, relationship network, audit
log. Only 2 commits, and the README carries demo credentials. **Mention only as Guaq AI GTM
tooling, if at all.**

---

## E. Student Council / MTTN (no repo access)
- **Dev Team Lead, Student Council, MIT Manipal (Jan-Jun 2025):** distributed ticketing for
  MAHE's cultural fest on **AWS ECS/Fargate**, **200K+ attendees**, 10× burst traffic, **99.99%
  uptime**, **−380 ms TTFB**, load-tested with **JMeter at 100K+ req/hr**. All grade A
  (attested); the repos are archived or inaccessible. **Prepare from memory:** service layout, how
  the bursts were absorbed (ALB + autoscaling, caching, queueing for payments), where 380 ms came
  from (CDN/edge caching? DB indexes? connection pooling?), the JMeter test plan, and what failed
  on day one.
- **MTTN (Manipal The Talk Network) site** (`buddywhitman/mttnSite`): a single-commit Next.js
  landing site for the student media body (team, departments, blogs, forms, photo bento). It's a
  leadership / club line, not an engineering one.

---

## G. Hackathon organising: Manipal Hackathon 2025 / M# (TechTatva '25) (confirm your role)
- **Evidence:** push access to the `Manipal-Hackathon-2025` (≈20 per-team `*-Bugbounty` repos),
  `M-Hash-2025-OC` ("OC" = organising committee; bug-bounty portal, bug tracker, member task
  repos) and `TechTatva-25` orgs, and membership of `ManipalHackathon2024`. Your own commits are
  in `TechTatva-25/m-hash-display` (4 of 5, Oct 7-8 2025, ~1.1K lines): the projected live
  status board for the hackathon. It has round countdowns from a JSON config, a test mode, and
  "Big Boss"-style queued voice announcements that respect browser autoplay rules, served by a
  small Node server. The bug-bounty portal and tracker were built by other OC members.
- **Use:** a leadership line ("Organising committee, Manipal Hackathon 2025: built the live event
  display; ran per-team bug-bounty repos for ~20 teams"). **Confirm** your title, team count,
  participant count and what you ran (judging? infra? bug bounty?) before using it.

## H. Take-home assessments (keep private, skip by default)
- `nextflow` (Mar 2026): a Krea.ai-style LLM workflow builder (Turborepo, Next.js 16, React
  Flow, Zustand, Prisma/Neon, Clerk, Trigger.dev, Transloadit, Gemini). 17 of 22 commits are v0;
  your 5 wire in Neon, Trigger.dev and Transloadit and fix Vercel CI.
- `task-manager` / `nexttask-manager` (Jun 2026): an Express + Prisma + Postgres Kanban app with
  JWT auth, optimistic updates with rollback, skeletons, and DB verification at startup ("API docs
  landing page for assignment submission").
- Useful only as interview stories about shipping fast under a spec.

## I. Earlier work, 2020-2024 (timeline and "how long have you been building" answers)
| Year | Repo | What | Keep? |
|---|---|---|---|
| 2020 | WakeWord_Recognition | CNN wake-word detector: record → dataset → train → listen (~350 lines) | story only ("first ML project, age ~16") |
| 2021-23 | flatcalc | Java CLI real-estate budget calculator (taxes, bank fees, EMI) | no |
| 2021-26 | my-website | Next.js/Chakra portfolio, 325 commits over 5 years, GitHub-GraphQL-driven open-source page | portfolio link only |
| 2021-23 | VaxBot | Co-WIN API vaccine-slot finder (README + page; the bot code isn't in the repo) | no |
| 2023 | cryptonite-tp | Cryptonite (MIT's security team) taskphase write-ups: OverTheWire Bandit 0-21, picoCTF, TryHackMe Advent of Cyber | **yes for security roles**: one line under activities |
| 2023 | isa-achievements | ISA taskphase site, built with a teammate (42 of 57 commits) | no |
| 2023 | schedul.io | an LLM message → calendar scheduler skeleton (Slack/Teams/Telegram parsers; Google/Outlook/Apple calendar clients) | no (skeleton) |
| 2023 | crud-app-backend/frontend | Spring Boot MVC REST + Maven publish workflow; React frontend | no |
| 2023 | grocery-ecommerce | Bootstrap template customization | no |
| 2023 | electronica | an EEE notes repository | no |
| 2023-24 | ACM-AIML-23-24/BATCH2 | ACM AI/ML batch assignments (3 commits) | no |
| 2023 | aghogwarts/JTP23-WriteUps | 1 commit to a security club's write-ups | no |

## J. Personal content sites (2026)
`desihippe` (an essays/podcast site with Markdown content, auto-tagging and a "constellation"
UI, plus a cross-posting script) and `2wenzy` (a musician site). Not engineering evidence.

---

## F. Eliminated (riskier to put on a résumé)
Empty repos (agentic-ai, buddywhitman/fettle_oss_frontend), README-only stm32g491re, forks with
no commits from you (Teachafy/supabase, Teachafy/easypanel-compose), other people's repos
(personal-assistant-100x-public, final_team_thrive_desktop, heliark-h7-v2), scaffolds (client,
foodswipe, nest-ai, manipal-nexus), a vendor example (vitals-monitoring), coursework
(pml-barbell-lift-prediction: list under certifications only), ltf-inference (LiteLLM gateway
scripts, ~250 lines).

**Added 2026-10-26:**
- `s-election`: a copy of someone else's IIITA ASP.NET voting project (the README credits
  srajat). **Not yours; skip by default it.**
- `nest-ai-gemini` / `-replit` / `-bolt`: AI-builder variants of nest-ai; bolt is empty.
- `soil.io`: CRA boilerplate.
- `dotfiles`: empty.
- Coursera R repos (`courseproject1`, `courseprojectshiny`, `gettingcleaningdata`,
  `datasciencecoursera`, `r-markdown-plotly-presentation`, `leaflet-map-wonders`, the
  `ProgrammingAssignment2` / `RepData` / `ExData` forks): certification evidence only.
- `Guaq-AI/employed-dsh`: a 2-commit DeepSeek Harness bundle, folded into Employed distribution.
- `FettleConnect/fettle-pwa2`: other people's work (0 of 12 commits).
- `Teachafy/teachafy-fastapi-assignments`: someone else's (1 commit).
- The M-Hash and Manipal-Hackathon team repos: participants' code (0 commits from you).
- 2016-2023 forks with no commits from you (EQGRP-Free-Files, CloudAttack, sparrow-wifi,
  github-dorks, smartphone-bci-hardware, text-to-handwriting, raspberry-pi-os and others).

## Self-hosted AI infrastructure (personal; from your Sep 2026 reference, grade A)
- **Local multi-agent engineering stack**: Orca (meta-orchestrator) → Hermes (orchestration) → OpenCode (SWE
  execution subagent), all on a local **Qwen3-35B-A3B** served by llama.cpp `llama-server` on an RTX 3070 Ti /
  32 GB box. Tracks: ai-infra, ml-infra, platform. Bullet: "Ran a self-hosted multi-agent coding stack on a local
  35B MoE model (llama.cpp) on a single 8 GB consumer GPU."
- **Two-node SLURM + OpenMPI 5.0.7 + CUDA-aware MPI cluster** (WSL2 node with an RTX 3070 Ti sm_86, plus a bare-metal
  edge node), verified end to end. Tracks: hpc, platform.
- **Autonomous multi-agent "business OS"**: architecture-stage only (NanoClaw, LightRAG, Crawl4AI, Playwright
  sessions, Redis rate limiter). The first manifest attempt failed (simulated API calls, no session
  persistence). Frame it as design work, riskier to as a shipped system.
- Interview prep: llama-server flags (ctx, n-gpu-layers, MoE offload), tokens/s you measured, why A3B fits 8 GB,
  how SLURM GRES and CUDA-aware MPI were verified (osu_bw / a device-buffer allreduce).

