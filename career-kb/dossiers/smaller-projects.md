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

## F. Eliminated (never put on a résumé)
Empty repos (agentic-ai, buddywhitman/fettle_oss_frontend), README-only stm32g491re, forks with
no commits from you (Teachafy/supabase, Teachafy/easypanel-compose), other people's repos
(personal-assistant-100x-public, final_team_thrive_desktop, heliark-h7-v2), scaffolds (client,
foodswipe, nest-ai, manipal-nexus), a vendor example (vitals-monitoring), coursework
(pml-barbell-lift-prediction: list under certifications only), ltf-inference (LiteLLM gateway
scripts, ~250 lines).
