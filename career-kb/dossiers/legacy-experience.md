---
type: note
title: "legacy experience"
---

# Legacy experience: roles with no repo (from 48 past résumés, reconciled)

Every entry here is **grade A** (attested by you, no artifact visible to this KB). Wording was
reconciled across the old `.tex` files: where they disagreed, the conservative version is kept and
the conflict is logged in `claims/ledger.yaml`. **Prepare each from memory:** if you can't
whiteboard a line, cut it.

---

## CoreEL Technologies: Digital Design Engineering Intern (May-Jul 2024, Bengaluru)
**Context:** defence/aerospace electronics and FPGA house.
- RTL for **CAN** (confirm 2.0B vs FD) and **I2C** controllers in Verilog, from microarchitecture
  specs, integrating vendor IP blocks.
- Brought designs up on **Zynq-7000** (and Virtex-7 for simulation) in **Vivado/Vitis**:
  synthesis, XDC constraints, timing closure, waveform debug; sign-off with the **UVM
  verification** team.
- Exposure (not ownership) to the ASIC flow: STA, P&R, floorplanning, DFT, PPA.
- **Bullets:**
  - `[vlsi][1-line]` Designed Verilog RTL for CAN and I2C bus controllers from microarchitecture specs and brought them up on a Zynq-7000 FPGA (Vivado/Vitis), closing timing with the UVM verification team.
  - `[embedded][1-line]` Implemented CAN and I2C controller RTL and validated it on-FPGA, working through synthesis, constraints and timing closure.
- **Drill:**
  - I2C clock stretching and arbitration.
  - CAN bit timing (sync/prop/phase segments), arbitration by ID, error frames.
  - What timing closure meant in practice: which paths failed and what you changed (pipelining?
    constraints?).
  - What a UVM testbench checked for your block.
- **Risky:** "RTL2GDSII" (an FPGA internship doesn't tape out).

## Krop AI: Embedded Software Engineering Intern (Sep-Nov 2024, Manipal)
- Register-level **DMA** drivers on **ESP32** for **Atlas Scientific** I2C probes (pH/EC/DO:
  confirm); automated probe init and calibration routines.
- **Jetson Nano** OpenCV crop-health pipeline: **93.47%** test accuracy on images from local
  plantations (not a curated benchmark).
- **Bullet:** `[embedded][1-line]` Wrote ESP32 DMA drivers for Atlas Scientific I2C sensing probes and a Jetson Nano crop-health vision model (93.47% test accuracy on field-collected plantation imagery).
- **Drill:** what the model was (classical features vs a CNN?), class balance, why the test set was
  representative, and how DMA interacts with I2C transactions on ESP32.

## Symbionic: Embedded Systems Engineering Intern (2025; dates to confirm)
- **Interrupt-driven I2C/SPI** drivers and a **DMA-backed multi-channel EMG/EEG** acquisition
  pipeline on ESP32, with **STFT** spatiotemporal features.
- **LSTM + transformer-encoder** classifier on **Jetson Orin Nano** (TensorRT-optimized): **~95%**
  classification at **sub-second** control latency within **30 W**.
- Low-noise analog front-end co-design (KiCad/LTspice).
- **Bullet:** `[embedded/ml][2-line]` Built a DMA-backed multi-channel EMG/EEG acquisition pipeline on ESP32 with STFT features, feeding a TensorRT-optimized LSTM + transformer classifier on Jetson Orin (~95% accuracy, sub-second control latency, 30 W budget).
- **Drill:** the number of channels and sampling rate; how ~95% was measured (subject-independent?
  how many classes?); why both LSTM and transformer; and the latency budget breakdown.

## MTTN: Software Engineer (Sep 2024 - Feb 2025; dates to confirm)
**Context:** Manipal's largest student media organization.
- Next.js frontend behind **AWS ELB** consuming a **Spring Boot** REST API on **Kubernetes**, with
  **ELK** monitoring.
- **Flutter + Firebase** Android app: haptics, cache, state preservation, WebView injection.
- Mentored junior developers.
- **Numbers (confirm, ledger `mttn_scale`):** 260K+ vs 160K+ MAU; FCP -510 ms.
  **Risky** "almost doubling uptime".
- **Bullet:** `[full-stack][1-line]` Built the student media org's web and Android apps (Next.js on AWS ELB over a Spring Boot API on Kubernetes with ELK monitoring; Flutter/Firebase app), cutting FCP by 510 ms; mentored junior developers.

## Kraftr Global Lifestyle: Founder's Office (Jul-Dec 2023)
> Notion lists this as "Freelance Design & Startup Strategy" with 10+ VCs, 3+ clients and "USD 5M+ MCap"; the GS file says 30+ VCs, 4+ clients and $1M+. Pick one set (ledger `entries.kraftr`).
- Investor decks and outreach to 30+ VCs and angels; strategy with the CEO for sustainably sourced
  fashion; enterprise client expansion.
- "$100K+ term sheet" and "4+ enterprise clients worth $1M+ cumulative market cap" need a
  source. "Market cap" is the wrong term for private clients; say "clients" only.
- **Use only for:** product, founder's office, IB/consulting, business roles.

## Freelance web (May 2021 - Oct 2023)
GramHealth, Manipal Updates, Vestarch Studios, **MyCaptain** (EdTech: React, Apollo GraphQL,
Next.js, AWS S3, Sentry, Intercom, GA, Cloudflare). Landing pages, apps, social content
pipelines, SEO and ads. Use one line for frontend or early-career-story résumés only.

## Project fAte: Volunteer CTO (Feb-Aug 2022)
Led **teen developers across 8+ countries and 5+ time zones**. Flutter/Dart app (web, Android,
iOS) on Firebase (Auth, Functions, Firestore, FCM) with the Maps API, connecting food-surplus
venues to volunteers who feed stray animals in Bengaluru. **500+ users, 1,000+ kg of food saved
in a year** (A). Good for culture-heavy employers (impact, leadership) and "tell me about
leading" questions.

## Holographic computing interface (2025; confirm status)
Jetson AGX Orin, TI LightCrafter **DLP2000** display, **Ultraleap/Leap 2** gestures, Sony
**IMX678** CSI camera, **I2S MEMS** mic array, custom **Yocto** image (JetPack), Wayland/**SwayWM**,
gesture-to-IPC app control, **Whisper/Riva** STT, a small LLM shell, **TensorRT/VPI**
acceleration. Target: **sub-250 ms** multimodal latency.
- Older files say both "Built" and "Building". Use the true one. "Writing Linux drivers for
  DLP2000/Leap/IMX678" is a big claim: say "integrated" unless you wrote kernel drivers.
- **Bullet:** `[edge-ai][1-line]` Building a gesture- and voice-controlled holographic interface on Jetson AGX Orin (custom Yocto, Wayland IPC control, TensorRT/VPI inference on CSI-camera and I2S-mic streams) targeting sub-250 ms end-to-end latency.

## Regulatory intelligence platform (Guaq AI, Dec 2025; confirm the repo)
Event-driven microservices over the **Federal Register, eCFR and 50+ US state agencies**;
Celery + Redis scraping, classification and indexing; **LegalBERT** topic classification
(**95%+**), RAG summarization, **semantic diffing** of rule changes, heuristic impact scoring,
**HITL** review; **<15 min time-to-insight**. "6+ clients, ~$8K MRR" vs Guaq-wide "15+ clients,
~$10K MRR": pick one (ledger `guaq_mrr`).
- **Bullet:** `[ai-eng/data-eng][2-line]` Built event-driven ingestion over the Federal Register, eCFR and 50+ US state agencies with LegalBERT topic classification (95%+), semantic diffing of rule changes and human-in-the-loop review, delivering updates to compliance teams in under 15 minutes.

## Manipal Hackathon 2024 (M#): portal developer (2024)
You built and maintained the **registration and project-management portals** (100+ teams):
Next.js/React, Three.js (3D globe), bento and timeline UI, Node/Express, JWT, Mocha, Webpack.
FCP cut via **code splitting + CDN edge caching**. Peak load: **35K+ DAU** (confirm vs "10K+
combined").
- **Bullet:** `[full-stack][1-line]` Built and ran the registration and project-management portals for Manipal Hackathon 2024 (100+ teams) through 35K+ peak DAU, cutting FCP 68% with code splitting and CDN edge caching.

## Manipal Hackathon 2025 (M#, TechTatva '25): mentor and reviewer (2025)
Leadership year: **mentored junior developers and code-reviewed their sprint work** across the
organising committee's repos (bug-bounty portal, bug tracker, per-member task repos; the juniors
wrote the code). Built the live event status display yourself (`m-hash-display`: countdowns,
queued announcements, test mode).
- **Bullet:** `[leadership][1-line]` Mentored the organising committee's junior developers through Manipal Hackathon 2025's build sprints (code review, sprint planning) across the bug-bounty portal, bug tracker and event display, which I built.
- **Interview:** a code review you pushed back on, and how you sized tasks for first-year devs.

## Open Horizon Robotics: Corporate Liaison (dates to confirm; from Notion)
$35K+ in cash/in-kind sponsorships, 18+ partnerships, "52% YoY growth" and "218% collaborator increase". Define what grew before using those two. BD/product/founder's-office résumés only.

## GigsWall: Freelance UX / Web (active; dates to confirm)
Web design and UX research for European and US clients (Figma, Next.js, Webflow). Frontend/design roles only. An active gig during an internship needs the overlap answer.

## MOSS (MIT Manipal): Hardware Lead (2023-24)
Ran 4+ OpenLANE / SkyWater SKY130 open-silicon workshops (300+ participants). Your merged Arduino
LiquidCrystal docs PR (#70, 5x10 character support) came out of this. VLSI/embedded résumés, as
leadership.

## Manipal Updates: social-media design (freelance)
For Guzzler's Inn: 78% footfall increase and 55% revenue rise during the engagement, plus a
student-market brand kit. Attribution is hard to prove; design/marketing roles only.

## SP Robotics Works: Student Trainee (Jul-Dec 2019)
Biped, rover and octapod robots (Raspberry Pi / Arduino / ESP32; HC-05, RF, LoRa, Zigbee); a custom
bootloader for the Cortex-A53 on a Raspberry Pi 3B+; national robotics awards (names to confirm).
Robotics résumés only, as the "building since 2019" line.
