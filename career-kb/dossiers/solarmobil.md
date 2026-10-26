# SolarMobil Manipal (WORK EXPERIENCE): Race Strategy, Driver-Display Firmware, Telemetry → IEEE VTC 2026 + 3 patents

```yaml
org: solarmobil
role_held: Strategy / embedded engineer on the solar-racing team. Sole author of the strategy desk and the H750 driver-display firmware
repos:
  - buddywhitman/strategy        # Apex Solar Strategy Desk (4 commits, ~2.1K lines Python, 2025-12 -> 2026-07)
  - solarmobil/strategy          # route data only: ESVC route KMZ + elevation GPX
  - solarmobil/stm32h750b-dk     # driver-display firmware (8 commits, sole, 2025-02 -> 2025-03)
  - solarmobil/heliark-h7-v2     # teammate's v2 continuation (not yours)
  - solarmobil/stm32g491re       # rear G4 MCU (README only)
  - solarmobil/dashboard         # race telemetry dashboard (v0-generated, 2025-10)
publications:
  - "Kumar, P., Koreboina, V. Physics-Informed Stochastic Receding Horizon Control for Autonomous Energy Management in Solar Racing. IEEE VTC 2026 (accepted)"
patents (MAHE/DGIP, Indian provisional):
  - "Adaptive EV Interface (202541050036)"
  - "Long-Range EV Telemetry (202541064383)"
  - "Robotic Solar Panel Cleaning (202541079610)"
tracks: [controls, optimization, embedded, firmware, robotics, ev, research, data-eng]
entry_type: experience              # list under Experience, not Projects
title_and_dates: CONFIRM (current profile.md placeholder: 2025-2026, strategy / embedded engineer)
tier: A as an experience entry; the VTC paper and patents are S-level credentials on their own
```

## Experience entry: how to present it

**Strategy & Embedded Engineer, SolarMobil Manipal (solar electric vehicle team)**. Outputs:
**1 IEEE VTC 2026 paper (accepted) + 3 Indian provisional patents.**

Bullet bank for the experience section (pick 2-4):
- `[controls][2-line]` Built the team's real-time race strategy engine: a dynamic-programming energy envelope tracked by a 40-step CasADi/IPOPT receding-horizon MPC under race regulations (5% SoC floor, 17:00 cutoff), running on a Raspberry Pi 5 from live XBee telemetry. Published at IEEE VTC 2026.
- `[ml][1-line]` Estimated rolling and aero drag (Crr, CdA) online with a physics-informed LSTM digital twin, gated by EKF innovation residuals so bad telemetry can't corrupt the car model.
- `[embedded][1-line]` Wrote the driver-display firmware on an STM32H750 (FreeRTOS tasks and queues for GPS, rear-MCU telemetry and I2C sensors; TouchGFX UI; QSPI external-memory boot; Tracealyzer profiling).
- `[ip][1-line]` Co-invented 3 Indian provisional patents from the team's work: Adaptive EV Interface, Long-Range EV Telemetry, Robotic Solar Panel Cleaning.
- `[data-eng][1-line]` Built a cross-race telemetry warehouse (partitioned Parquet → BigQuery with an idempotent sync manifest) for post-race strategy analysis.

**Collect for this entry:** your exact title and dates; the race(s) and results the strategy
supported; energy or time saved vs a fixed-speed baseline (P: the DP/MPC sim can produce this);
the patents' co-inventors and filing dates; telemetry range achieved.

## A. Apex Solar Strategy Desk (`buddywhitman/strategy`): the code behind the VTC paper

### What it does
Real-time race strategy for the World Solar Challenge / Sasol Solar Challenge class: what speed
to drive on each 500 m segment so the car finishes fastest without draining the battery, given
terrain, weather, regulations and competitors. Runs on a **Raspberry Pi 5** in the chase car,
fed by **XBee 900HP** telemetry from the car.

### Architecture (three timescales)
```mermaid
flowchart LR
  XB[XBee 900HP S3B · /dev/ttyAMA0 · 115200 baud<br/>binary frames ~1 Hz] --> EKF[TelemetryFusion<br/>Hampel filter + EKF<br/>Q=diag(1e-7,1e-6,1e-3), R=diag(1e-4,1e-2)]
  EKF -->|innovation residual| PINN[VehiclePINN · 2-layer LSTM 64 → Crr, CdA<br/>physics-informed loss, grad clip 1.0<br/>gated: residual ≤ 0.05, vibration ≤ 2.0]
  SOL[Solcast API · 15 min] --> DP
  ROUTE[ALOS PALSAR 12.5 m DEM + KML<br/>100/500 m segments, speed limits, loop zones] --> DP[GlobalDPSolver<br/>multi-day SoC envelope<br/>late penalty, loop-zone adaptive DP]
  DP -->|SoC target| MPC[TacticalMPC · CasADi Opti + IPOPT<br/>N=40 × 500 m horizon]
  PINN -->|Crr, CdA| MPC
  GNN[CompetitorGNN (DGL GraphConv) +<br/>actor-critic RaceStrategyAgent] -->|tactical risk multiplier| MPC
  MPC --> REC[speed recommendation to driver/strategist]
  EKF --> PQ[(local Parquet partitions)] -->|WarehouseSync every 60 s<br/>manifest, BigQuery load jobs| BQ[(BigQuery cross-race warehouse)]
```

### Key details for drilling
- **Car model** (`config/car_params.json`): mass 260 kg, battery 4,760 Wh, CdA 0.176 m², Crr
  0.015, aux 50 W, array 4.0 m² at 22% efficiency, MPPT efficiency 0.98, temperature coefficient
  −0.4%/°C.
- **Tactical MPC (CasADi `Opti`, IPOPT):** decision variables are speed and SoC over N = 40 steps
  of 500 m (a 20 km horizon). Dynamics: `soc[k+1] = soc[k] + p_net·dt / (battery_Wh·3600)` with
  `dt = ds / v[k]`. Constraints: start SoC, a **SoC floor of 5% (regulation 3.21.4: stay
  "Competing" at the night stop)**, speed limits. Objective: minimize horizon time (or maximize
  Σv) + **10,000·(SoC_end − SoC_target)²** + overtime penalty past the 17:00 cutoff + a smoothness
  term. IPOPT `max_iter=150`, `tol=1e-3`, `acceptable_tol=1e-1`, silent; last valid solution kept
  as a fallback.
- **Global DP:** discretized speed options per segment, solar at absolute time, late-arrival
  penalty, parent pointers for path reconstruction, special handling for Sasol loop zones. Produces
  the multi-day **SoC envelope** the MPC tracks.
- **PINN digital twin:** estimates rolling resistance and aero drag live from the power balance
  (physics loss on measured net power), **gated by the EKF innovation residual and IMU vibration**
  so bad data (potholes, sensor dropouts) doesn't corrupt the parameters. Recalibrate if PINN power
  error exceeds 3%.
- **EKF + Hampel:** outlier rejection (window 5, 3σ), handling of missing data during radio gaps.
- **Async orchestration:** non-blocking 1 Hz ingestion with `asyncio`; heavy solvers offloaded via
  `asyncio.to_thread`; weather refresh every 900 s; warehouse sync every 60 s; solves triggered by
  an `asyncio.Event`.
- **Solcast time-distance mapping:** irradiance interpolated at the *predicted arrival time* at
  each 500 m segment.
- **Data sources:** ALOS PALSAR 12.5 m DEM, Solcast 15-min forecasts, OpenFOAM CFD aero maps (1°
  yaw), pvlib ray-traced shading (bivariate splines).
- **Safety:** a 5% SoC hard buffer the optimizer can't touch.
- **Warehouse:** local Parquet partitions → BigQuery load jobs (PARQUET source), with a manifest
  for idempotent sync.

### Reconcile with the old résumé line
The SWE résumé says *"Lambda Architecture with Spark Streaming + Kafka (Zookeeper) ingesting
>500 Hz telemetry … HDFS"*. **The repo shows 1 Hz XBee into asyncio on a Pi 5 with Parquet +
BigQuery.** Unless another codebase exists, use the repo's version: it's both true and more
interesting, combining MPC, DP and a PINN under real constraints.

### Bullets
- `[controls][2-line]` Built a real-time solar race strategy engine on a Raspberry Pi 5: a dynamic-programming SoC envelope over the route, tracked by a 40-step (20 km) CasADi/IPOPT receding-horizon MPC with regulation constraints (5% SoC floor, 17:00 cutoff) and terminal SoC tracking.
- `[ml][1-line]` Estimated rolling and aero drag (Crr, CdA) online with a physics-informed LSTM digital twin, gated by EKF innovation residuals and vibration, from XBee telemetry fused with a Hampel filter and EKF.
- `[research][1-line]` Published as "Physics-Informed Stochastic Receding Horizon Control for Autonomous Energy Management in Solar Racing" (IEEE VTC 2026, accepted).
- `[data-eng][1-line]` Added a cross-race telemetry warehouse (partitioned Parquet → BigQuery with an idempotent manifest).

---

## B. STM32H750 driver-display firmware (`solarmobil/stm32h750b-dk`)

- **Board:** STM32H750B-DK (Cortex-M7, 128 KB internal flash, so the app runs from **external
  QSPI flash with an `ExtMem_Boot` bootloader**; MT25TL01G QSPI NOR, MT48LC4M32B2 SDRAM, FT5336
  touch).
- **RTOS:** FreeRTOS (CMSIS-RTOS v2): `defaultTask`, `GUITask` (TouchGFX), **`gpsTask`**,
  **`g4Task`** (data from the rear STM32G491RE MCU). Message queues `gpsQueue` (depth 10) and
  `g4Queue` (depth 15) decouple sensor parsing from rendering.
- **Peripherals:** UART7 at 9,600 baud (GPS NMEA), UART3 (inter-MCU link to the G4), I2C1
  (`Timing=0x10C0F1FF`, 7-bit) for sensors. Commits: "gps integration", "full i2c support".
- **GUI:** TouchGFX screens: `loading_screen`, `tachometer_screen` (speed / telemetry gauge),
  `model` / `common` (MVP pattern), JPEG utilities.
- **Tooling:** **Percepio Tracealyzer** (`xTraceEnable(TRC_START)`) for RTOS trace analysis;
  SEGGER debug files (added then reverted); builds for IAR EWARM, Keil MDK-ARM, STM32CubeIDE and gcc.
- **Lineage:** teammate Aravind's `heliark-h7-v2` continues this firmware.
- **Bullet:** `[embedded][2-line]` Wrote driver-display firmware for a solar race car on an STM32H750 (Cortex-M7, external QSPI boot): FreeRTOS tasks and queues for GPS (UART/NMEA), inter-MCU telemetry from the rear STM32G4, and I2C sensors, rendered with TouchGFX and profiled with Tracealyzer.

---

## C. Race telemetry dashboard (`solarmobil/dashboard`), C tier
A Next.js dashboard (v0-generated scaffold) reading InfluxDB: live metrics (speed, SoC, distance,
temperatures, solar energy, motor current, location), energy/thermal/electrical/performance
panels, KML/KMZ route upload with a Google Maps satellite view and a 5 km elevation cross-section
that follows the car, and a "Python strategy terminal" to run MCMC/strategy models against live
telemetry. **The scaffold is bot-generated; claim the integration and the strategy terminal
concept, not the UI code.**

---

## D. Patents (Indian provisional, MAHE/DGIP)
| Title | No. | Likely link to the work |
|---|---|---|
| Adaptive EV Interface | 202541050036 | the driver display / HMI |
| Long-Range EV Telemetry | 202541064383 | the XBee 900HP telemetry chain |
| Robotic Solar Panel Cleaning | 202541079610 | solar array maintenance |
*Get each patent's claims summary and co-inventors written down before interviews.*

## Keywords
Model predictive control, receding horizon, dynamic programming, CasADi, IPOPT, nonlinear
optimization, EKF, sensor fusion, Hampel filter, PINN, LSTM, PyTorch, GNN (DGL), actor-critic,
digital twin, Solcast, pvlib, DEM, asyncio, Raspberry Pi 5, XBee 900HP, BigQuery, Parquet;
STM32H7, Cortex-M7, FreeRTOS, CMSIS-RTOS2, TouchGFX, QSPI, external memory boot, UART, I2C,
NMEA GPS, Tracealyzer, IAR, STM32CubeIDE; InfluxDB, Next.js.

## Interview drill
- *Why DP + MPC instead of one solver?* DP gives the globally sensible multi-day energy plan on a
  coarse grid; MPC re-optimizes locally at high resolution with fresh weather and parameters.
  It's the classic hierarchical split of horizon vs fidelity.
- *Why does the terminal SoC weight matter?* Without it the MPC is greedy and spends battery the
  global plan needs later. 10,000 × squared error makes tracking dominate.
- *What if IPOPT doesn't converge?* An acceptable-tolerance fallback; keep the last valid plan.
- *Why gate the PINN?* Parameter learning from corrupted data would be worse than freezing it.
- *Firmware: why queues?* Producer-consumer between ISR/UART parsing and the GUI task; bounded
  depth gives back-pressure and avoids priority inversion on shared buffers.
