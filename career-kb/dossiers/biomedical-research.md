# Biomedical Signal Processing Research: Multimodal Emotion-Adaptive Biofeedback (Scientific Reports 2026) + ESP32 Vital-Signs Monitor

```yaml
org: mit_research
role_held: Undergraduate Research Assistant, Biomedical Signal Processing (2024 -> 2026), mentor Dr. C. R. Srinivasan, School of EEE, MIT Manipal
publication: "Srinivasan, C.R., Kumar, P., Meenatchi Sundaram, S. Technical Validation of a Multimodal Emotion-Adaptive Biofeedback System for Autonomic Regulation. Scientific Reports (Springer Nature, Q1), 2026. doi:10.1038/s41598-026-46105-9"
repo: buddywhitman/SciChart.JS.Examples, branch feature/vital-signs-monitor (fork of SciChart's examples; your 4 commits ≈ +12K lines, 2025-08-23..29)
tracks: [embedded, biomedical, dsp, research, iot, full-stack]
tier: B for the repo; the publication is S-level
```

## 1. What the research did (from the paper/CV)
Built and technically validated a **multimodal, emotion-adaptive biofeedback system for
autonomic regulation**:
- DSP for **ECG and EMG**;
- an **optimized Pan-Tompkins R-R detector for constrained MCUs**;
- a **novel IMU-based respiration metric with sensor fusion**.

Published in Scientific Reports (Q1), 2026.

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
