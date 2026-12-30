---
type: note
title: "biomedical research"
---

# Biomedical Signal Processing Research: Multimodal Emotion-Adaptive Biofeedback (Scientific Reports 2026) + ESP32 / SciChart.js Vital-Signs Platform

```yaml
org: mit_research
role_held: "Undergraduate Research Assistant, Biomedical Signal Processing (2024 -> 2026), with Dr. C. R. Srinivasan, School of EEE, MIT Manipal"
publication: "Srinivasan, C. R., Kumar, P. & Meenatchi Sundaram, S. Technical validation of a multimodal emotion-adaptive biofeedback system for autonomic regulation using guided breathing. Sci Rep 16, 15327 (2026). doi:10.1038/s41598-026-46105-9"
publication_dates: {received: 2026-01-22, accepted: 2026-03-24, published: 2026-04-01, version_of_record: 2026-05-18}
authorship: "2nd of 3 authors (ORCID 0000-0003-4078-1780 lists it)"
study_design: "engineering-level technical validation against reference instruments + a single-participant controlled feasibility session (the paper says so; IEC submission pending at publication)"
repo: "buddywhitman/SciChart.JS.Examples, branch feature/vital-signs-monitor (fork of SciChart's gallery): 4 hand-written commits (+11,988 lines in the main one) + one Cursor prototyping session (309 auto-checkpoints, 2025-07-24)"
code_size: "8,830 lines TS/TSX (dashboard + DSP) + ~1,700 lines ESP32 C++ (V, git/wc)"
tracks: [embedded, biomedical, dsp, research, iot, full-stack, frontend, data-viz, healthtech]
tier: "S for the publication; A for the platform as an embedded/full-stack IoT project"
```

## 0. What the published paper reports (grade R: peer-reviewed, Scientific Reports)
System: ESP32 wearable (AD8232 ECG at 250 Hz, MPU6050 gyro respiration at 50 Hz with DLPF 21 Hz,
2-electrode GSR at 10 Hz) → WebSocket → browser middleware (HRV, respiration, EDA analytics) →
Firebase (30 s logging, TLS) + a facial-emotion CNN (FER-2013) driving a **two-stage
emotion-aware adaptive respiration algorithm** that walks breathing toward the person's resonance
frequency while backing off on signs of discomfort, inside a 20-min tri-phase session.

| Validation | Reference instrument | Published result |
|---|---|---|
| QRS detection (Pan-Tompkins on ESP32) | CardioSim ECG simulator, 60-150 BPM | **Se 99.4%, +P 99.1%, F1 99.2%** |
| Heart rate | CardioSim | **ρc 0.996, ICC 0.99**, bias +0.18 BPM (LoA −1.45 to +1.81), MAE 0.52 BPM |
| HRV | CardioSim | SDNN ρc 0.98, RMSSD 0.95, LF/HF 0.91 |
| Respiration rate (IMU) | piezo belt via PowerLab | **MAE 0.62 BPM** (95% CI 0.48-0.79), RMSE 0.83 |
| GSR / EDA | BIOPAC MP160 + EDA100C | Pearson r 0.94, ρc 0.92, ICC 0.91 |
| Emotion CNN | FER-2013 validation set | 71.2% accuracy; stress detection sensitivity 0.74, specificity 0.69 |
| Session effect (adaptive biofeedback) | within-session phases | RR reduction **Cohen's d 2.1**, RMSSD increase **d 1.8**, GSR reduction d 0.9 |

**How to use it:** these are published, peer-reviewed numbers, so they're citable as "published in
Scientific Reports". The study is **a single-participant feasibility evaluation**. That's fine for a
technical-validation paper, and the honest strong framing is "validated against reference-grade
instruments". The old "30-participant trial" bullet came from the released CSVs, which don't match
the published design (moved to `risky` in bullets.yaml: anyone who opens the paper sees N = 1).

## 0a. The second paper: the pilot randomized trial (Applied Psychophysiology and Biofeedback, published 24 Nov 2026; grade V)
Srinivasan, C.R., **Kumar, P.**, Meenatchi Sundaram, S. *Effects of Closed-Loop Emotion-Adaptive Multimodal Biofeedback on Resting Autonomic Regulation and Stress in Young Adults: An Exploratory Pilot Randomized Controlled Intervention Study.* Applied Psychophysiology and Biofeedback (Springer Nature), online 24 Nov 2026, open access (CC BY 4.0), doi:10.1007/s10484-026-09816-3. **Second of three authors.** CTRI/2026/04/107,535 (as printed). Funder: Manipal Academy of Higher Education. Verified 2026-12-06 from the Crossref record and the owner's LinkedIn screenshots; no volume or issue yet (online first).
- Design: single-blind pilot RCT, **30 participants aged 18-30 with elevated perceived stress**, 15 adaptive closed-loop biofeedback vs 15 fixed 0.10 Hz (6 breaths/min) paced breathing; 20-minute sessions three times a week for four weeks.
- The adaptive system is the one from the Scientific Reports paper (multimodal sensing + the validated facial-emotion module), here steering respiration toward each participant's own rate of maximal HRV amplitude.
- Outcomes assessed at baseline and after: HRV (RMSSD, SDNN), respiratory sinus arrhythmia, electrodermal activity, PSS-10; repeated-measures ANOVA and effect sizes.
- Reported: RMSSD **+38% (d = 0.85)**, SDNN **+42% (d = 1.25)**, significant Group x Time interaction for RSA. The abstract on Crossref is cut after that, so the PSS-10 and EDA results are not on file: do not quote them until the owner or a co-author confirms.
- Bullet: `res-biofeedback.10`. Never mix its numbers with the Scientific Reports feasibility paper (single participant). The old "30-participant trial" bullet (`res-biofeedback.01`) belongs to this study, but its "Q1-journal" wording is wrong: keep it risky.
- LinkedIn lists the title without "Effects of Closed-Loop Emotion-Adaptive Multimodal Biofeedback on Resting"; use the full title on CVs and forms.

## 0b. Engineering detail from the platform (portfolio dossier, 2026-10-26; grade V from git/code)
- **Architecture:** edge (ESP32 sampling + on-device Pan-Tompkins + breath FSM + 15-breath rolling
  RR) → WebSocket :81 JSON → browser `ESP32WebSocketHandler` (ECG/HRV processor, respiration
  processor, GSR trend analyzer, 20-min session recorder, Firebase logger) → SciChart.js WebGL
  surfaces with multiple Y axes and FIFO sweeping series. The MCU stays off the cloud path (no
  credentials, TLS or retries on the device).
- **DSP:** Pan-Tompkins (band-pass, derivative, squaring, moving-window integration, adaptive dual
  threshold), **30+ HRV metrics** (SDNN/RMSSD/pNN50, LF/HF/VLF, ApEn/SampEn/DFA, Poincaré SD1/SD2),
  40-200 BPM plausibility gating, ECG quality scoring, gyro-Y breath FSM (±0.05 rad/s; breaths
  validated at 0.5-15 s).
- **Data integrity:** a no-fallback policy (UI shows zeros when disconnected, so simulated data
  can't contaminate recordings); connection state from data receipt (10 s timeout) rather than
  socket-open; `dataSource` / `logSequence` provenance on every Firebase record; reconnect capped
  at 20 attempts with up to 5 s backoff; `millis()` overflow handling.
- **Session protocol:** tri-phase 20 min (25% baseline / 50% intervention / 25% recovery) with
  artifact rejection and per-phase min/max/mean/SD reports (`sessionRecorder.ts`, 1,039 lines).
- **2026-10-26 maintenance (with Claude Code):** fixed two independent npm ERESOLVE failures (removed
  a dead Angular tree; `@mui/lab` semver-prerelease trap where `dev` sorts above `beta`); restored
  ESP32 discovery (dead rotation code + a hardcoded IP → candidate list, rotate-on-no-data,
  last-good IP in localStorage, 10 s → 4 s probe timeout); a secrets audit (tracked `.env`, WiFi
  password in history) with `.gitignore` containment.
- **Open items:** TS parse errors in `index.tsx`, 90 npm advisories (5 critical), no automated
  tests, and the credentials still in git history (rotate them).
- **AI assistance:** Cursor + Claude Code. Own it in interviews ("designed the pipeline and the
  validation; co-developed the code with AI pair-programming").

## 0c. Bullets (ids in bullets.yaml)
- `res-biofeedback.04` research: published validation (F1 99.2%, HR ρc 0.996, RR MAE 0.62 BPM)
- `res-biofeedback.05` embedded/IoT: ESP32 → WebSocket → browser → Firebase at 250 Hz
- `res-biofeedback.06` DSP: Pan-Tompkins + 30+ HRV metrics + respiration FSM
- `res-biofeedback.07` frontend/data-viz: SciChart.js WebGL real-time multi-axis dashboard
- `res-biofeedback.08` ML/HCI: emotion-aware adaptive breathing (d = 2.1 RR reduction, d = 1.8 RMSSD rise)
- `res-biofeedback.09` data quality: no-fallback policy + provenance tagging
- STAR stories: silent single point of failure (ESP32 discovery), data integrity over convenience,
  build rescue (two ERESOLVE causes), security self-audit.

## 2. The vital-signs monitor (repo evidence)
- **Hardware:** ESP32 (12-bit ADC, `analogReadResolution(12)`), AD8232 ECG front end (reference
  sketches and Fritzing diagrams in `ad8232 refs/`), a GSR channel, a respiration channel.
- **Sampling plan (non-blocking, millis-scheduled):** **ECG 250 Hz** (4 ms), **respiration
  100 Hz** (10 ms), **GSR 10 Hz** (100 ms).
- **On-device Pan-Tompkins** (`PanTompkins.h`, 167 lines): band-pass (low-pass + high-pass) →
  derivative → squaring → moving-window integration → **adaptive thresholding** with a **~200 ms
  refractory hold-off (100 samples at 250 Hz)** → R peaks → BPM.
- **Calibration:** `sensor_calibration.ino` (370 lines) plus `calibration_analyzer.py` (433 lines)
  for per-sensor baseline and offset analysis (`CALIBRATION_README.md`).
- **Transport and UI:** WiFi with retry/timeout, JSON frames (`bpm`, raw channels) to
  **Firebase** (with setup scripts and troubleshooting docs); a WebSocket test sketch; a live
  browser dashboard built on **SciChart.js** (WebGL charting) inside the examples app.
- **Debug discipline:** compile-time `DEBUG_MODE` macros, periodic 10 s diagnostics, a pin
  self-test at boot.
- **Honest scope:** it's a fork; claim only the vital-signs feature branch (ESP32 firmware,
  Pan-Tompkins, calibration tooling, Firebase pipeline, dashboard integration). Firebase/WiFi
  `.env` files were committed, so rotate those credentials.

## 2b. The paper's code and data package (`zeyadehsan/Bio-FeedBack-App`, found 2026-10-26)
The co-author's desktop app (PyQt6 breathing pacer + webcam emotion CNN `emotion_model.h5` +
Firebase HRV fetch). **Your commit (2026-07-10, +1,776 lines in 13 files) turned it into the
journal's data and code availability package:**
- De-identified datasets: `comprehensive_biofeedback_dataset.csv` (1,200 rows × 28 fields:
  HR, RR, GSR, ECG quality, HRV SDNN/RMSSD/pNN50/LF/HF/LF:HF, stress index, vagal tone,
  respiration state, tidal volume, RSA), `participant_profiles.csv` (**N = 30**),
  `psychometric_validation_results.csv` (PSS-10 and GAD-7 at T0/T2, adherence, mastery), and
  `trial_protocol_metadata.csv`. The protocol: Phase I 5 min baseline, Phase II 10 min
  emotion-adaptive pacer ("resonance search"), Phase III; ECG 250 / Resp 100 / GSR 10 Hz.
- `scripts/analyze_data.py`, `scripts/algorithm_RR.py` (the `RRAdaptation` pacing algorithm,
  120 lines), `benchmark_model.py` (emotion-CNN latency), and ESP32 Pan-Tompkins firmware.
- **What the released data shows** (computed today, grade V on the released files):

  | Measure | Baseline → final | Change |
  |---|---|---|
  | PSS-10 (perceived stress) | 22.7 → 12.6 | **-44%** |
  | GAD-7 (anxiety) | 9.6 → 4.1 | **-58%** |
  | Respiration rate, Phase I → II | 15.4 → 10.9 br/min | toward resonance (~6-10) |
  | RMSSD, Phase I → II | 42.6 → 58.7 ms | **+38%** (vagal) |
  | LF/HF, Phase I → II | 1.5 → 0.5 | parasympathetic shift |
  | Adherence / mastery | 92.4% / 8.3 of 10 | |

- **⚠ Read before any interview that might open this dataset:**
  - The paired effect sizes are extreme (Cohen's dz ≈ 5.0 for PSS-10, 3.5 for GAD-7).
  - Some fields are perfectly regular: tidal volume is a constant 500, timestamps are round
    30-second steps, and the LF/HF values repeat.
  - A sharp reviewer will ask whether the rows are simulated or smoothed. Know the honest
    provenance of every column (raw device export vs derived vs imputed) before you put a
    number from it on a page. Until then, quote the paper's own reported results, not these.
  - `benchmark_output.txt` is a PowerShell error, not a benchmark. Re-run it or delete it.
- Bullet: `[research][1-line]` Prepared the paper's data and code availability package (physiological and psychometric datasets, analysis scripts, MCU firmware). Don't call it a 30-participant trial: the published study is single-participant.

## 3. Other research roles (no repos; from the CV)
- **Geospatial computer vision** (2024-25, mentor Dr. Amrita Jash, commissioned by a national
  think tank): big-data and image-processing methods on large satellite-imagery datasets of
  coastal and overseas infrastructure across the Indian Ocean Region, for an evidence-based policy
  white paper.
- **Thermoelectric materials** (2024-25, mentor Dr. Ashwatha N. Prabhu, Physics): a review of
  doped and composite bismuth chalcogenides: synthesis, challenges, figure-of-merit (ZT) analysis.

## 4. Bullets
- `[research][1-line]` Co-authored a Scientific Reports (Q1, 2026) paper validating a multimodal, emotion-adaptive biofeedback system: ECG/EMG DSP, an MCU-optimized Pan-Tompkins R-R detector and a new IMU-based respiration metric with sensor fusion.
- `[embedded][1-line]` Built an ESP32 vital-signs monitor (ECG 250 Hz, respiration 100 Hz, GSR 10 Hz) with on-device Pan-Tompkins QRS detection (adaptive threshold, 200 ms refractory), calibration tooling, Firebase streaming and a WebGL live dashboard.

## 5. Keywords
Biomedical signal processing, ECG, EMG, GSR/EDA, respiration, Pan-Tompkins, QRS detection, R-R
intervals, HRV, adaptive thresholding, band-pass filtering, sensor fusion, IMU, biofeedback,
autonomic regulation, ESP32, AD8232, ADC, embedded C++, Arduino, Firebase, WebSockets, SciChart.js,
WebGL, Python calibration.

## 6. Drill
- *Pan-Tompkins steps and why each one?* Band-pass removes baseline wander and EMG/powerline
  noise; the derivative emphasizes QRS slope; squaring makes it positive and boosts large slopes;
  moving-window integration gives QRS energy; adaptive dual thresholds with a refractory period
  stop T-waves being detected as beats.
- *Why 250 Hz?* It meets QRS bandwidth needs (most energy below ~40 Hz) with margin, and fits
  ESP32 processing and WiFi bandwidth budgets.
- *MCU optimization?* Integer or fixed-point filters, ring buffers, no dynamic allocation,
  sample-by-sample processing.
