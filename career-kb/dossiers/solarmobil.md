---
type: note
title: "solarmobil"
---

# Team SolarMobil, MIT Manipal (WORK EXPERIENCE): Electronics Head → GLV electronics, BMS, telemetry, race strategy · IEEE VTC 2026 · 2 patents from this work · 8 awards

```yaml
org: solarmobil
role_held: "Electronics Head (Aug 2025-present). Junior Member Jan 2024 → Senior Member Oct 2024 → Electronics Head Aug 2025; also took over the Strategy subsystem's data engineering, visualization and optimization in Jul 2024"
dates: "Jan 2024 - Present (training report covers 14 Jan 2024 - Mar 2026; 114 weekly log entries)"
team: "~40-member, multi-year student team (5 subsystems: Electronics, Electrical, Mechanical, Strategy, Management)"
vehicles: [Zenith (2024-25), Heliark (2025-26)]
sources:
  - "Industrial Training Report, Reg. 230906192, MIT Manipal School of EE, Aug 2026 (institutional document; grade A, strong)"
  - "Weekly Activity Report: 114 weekly entries, 14 Jan 2024 - 18 Mar 2026, compiled from Notion, Faculty Advisor reports, procurement trackers, chat history"
  - "Industrial Training Presentation (13 slides)"
  - "AI Agent Resume Reference (Sep 2026): role inventory + reconciliation notes"
  - repos (below)
repos:
  - buddywhitman/strategy        # Apex Solar Strategy Desk (4 commits, ~2.1K lines Python, 2025-12 -> 2026-07)
  - solarmobil/strategy          # route data only: ESVC route KMZ + elevation GPX
  - solarmobil/stm32h750b-dk     # driver-display firmware (8 commits, sole, 2025-02 -> 2025-03)
  - solarmobil/heliark-h7-v2     # teammate's v2 continuation (not yours)
  - solarmobil/stm32g491re       # rear G4 MCU (README only)
  - solarmobil/dashboard         # race telemetry dashboard (v0-generated, 2025-10)
publications:
  - "Kumar, P., Koreboina, V. Physics-Informed Stochastic Receding Horizon Control for Autonomous Energy Management in Solar Racing. IEEE VTC 2026 (accepted). NOTE: the training report cites it as 'Race-Strategy Energy Management for Solar Electric Vehicles: A Stochastic Optimization Approach' and dates acceptance 18 Mar 2026 (ledger: 23 Apr 2026). Confirm title and date from the acceptance email."
patents_from_this_work: "2 provisional filings, internal refs AR222 and AR228: display/instrument-cluster and telemetry/driver-interface architectures (map to 202541050036 Adaptive EV Interface and 202541064383 Long-Range EV Telemetry: confirm). The third patent (202541079610, PV-panel cleaning robot) is not described in the SolarMobil documents: confirm which work it came from."
tracks: [embedded, firmware, controls-ev, automotive, power-electronics, data-eng, research, leadership, hardware]
entry_type: experience
tier: S as an experience entry for embedded/EV/automotive; the VTC paper and patents are S-level credentials on their own
```

## 0. What the role actually covered (from the training report and the 114-week log)

| Workstream | What you did | Numbers (ledger/derived key) |
|---|---|---|
| GLV electronics architecture | central STM32H750B-DK ECU on FreeRTOS; HV/LV layout, pinouts, connectors, gauge, harness routing; confirmed at an all-hands review 22 Jun 2024; dashboard harness in RapidHarness; analog edge sensing moved to I2C/SPI ADC front ends | **40+ CAN-based sensor drivers** (throttle, brake, thermistor, Hall, IMU, GPS, ultrasonic, crash) `firmware_sensors` |
| Instrument cluster | Zenith: CAN cluster (speed, SoC, fault codes) validated on track at ESVC; Heliark: Figma-first UI (F1/FE/Le Mans/Ford GT/Pagani refs) → TouchGFX; GPS ported in via FreeRTOS message buffers (MVC flow) | **DMA2D frame transfer cut display idle time by 100+ ms** vs blocking writes `firmware_latency`; shipped on **2 vehicle generations** |
| VCU / PDM | improvised VCU and PDM (MoTeC M1/PDM-style references) when commercial units were out of budget; wheel-speed sensor + calibrated sprocket CAD with Mechanical; scoped a Linux-capable future VCU (STM32MP257F, STM32H7B3I) | |
| BMS | custom BMS architecture, PMIC selection; NXP S32K144 master over CAN with drivers into the H7 VCU; ST AEK-BMS/AEKPOW slave liaison; SoC by **Enhanced Coulomb Counting with OCV-SoC correction**, SoH/SoP, per-cell V/T monitoring | legacy **Orion BMS idle ~5 years** (cell-tap fault) diagnosed and repaired Oct 2024, again Oct 2025 `orion_bms_restore` |
| Telemetry | XBee 900HP sub-1 GHz link, H7 → Raspberry Pi in the escort car; framing with bit stuffing + CRC; InfluxDB + Grafana live dashboards, ArcGIS route, Solcast nowcasts | **reliable 1 Hz over 4 km unobstructed** `telemetry_link` |
| Strategy subsystem | founding data-engineering architecture: rotating target speed/SoC with dynamic target duration (finish on just enough battery, maximum surplus to hold position); first optimizer (MCMC + IPOPT); Solcast + Google-Earth KML of the Yamuna Expressway route cross-checked against ISRO and MoRTH/NHAI elevation | IEEE VTC paper `vtc_venue`; 17 ms p50 / 42 ms p99 MPC solve `mpc_solve_time` |
| Vendor + sponsorship | NXP × MAHE ICT NDA for restricted FRDM3771 BMS docs; Solcast sponsorship (historic, live and 5-min forecast data); Red Bull talks opened; SOTA Elmar long-term MPPT supply deal; NVIDIA academic research sponsorship (energy-constrained autonomy proposal); annual electronics budget presented 15 Oct 2024 | **flat 50% discount** on racing MPPTs `mppt_partnership` |
| Upstream fix | found a FreeRTOS–TouchGFX initialization race causing display crashes on STM32H750B-DK; fix merged by FastBit Embedded Systems (Brahmavar), acknowledged by email (27 Feb 2025) | `fastbit_fix` |
| Leadership | designed the annual 'taskphase' probation task (Electronics + Strategy); wrote STM32 driver and TouchGFX onboarding curricula; SWD/JTAG/CANalyzer debugging coaching; reviewed juniors' revised display build and GPS/IMU integration; handed off inter-MCU CAN as a knowledge-transfer exercise; led the GLV harness design review; created the SolarMobil GitHub org and tagged legacy repos by subsystem and vehicle generation; team website Jun 2024 → redeploy Oct 2025 | ~40-member team; counts of juniors/PRs still CONFIRM `leadership_counts` |
| Results | ESVC 2025 New Delhi: Best Engineering Design, Vehicle Ergonomics, Innovation, Fastest Acceleration; 3rd overall (mechanical failure in the final rally). 2026 Coimbatore: 2nd in category; Acceleration, Engineering Design, Maneuverability, Optimum Cost | **8 awards in 2 seasons** `competition_results` |

### Reconciliation (two sources disagreed; resolved here)
| Topic | Old roster says | Training report + repos say | Use |
|---|---|---|---|
| SoC estimation | "EKF-based SoC" | BMS: Enhanced Coulomb Counting + OCV correction. The **ground-station** strategy code fuses SoC/current-bias/velocity with an EKF (`src/telemetry/sensor_fusion.py`) | BMS = Coulomb counting + OCV; EKF only for the strategy desk's telemetry fusion. Never "EKF-based BMS" |
| Patents | 3 | 2 from SolarMobil (AR222, AR228) | "3 provisional patents" in Publications/IP; under SolarMobil, name the 2 (driver interface, long-range telemetry) |
| Tracealyzer | yes | vendored Percepio TraceRecorder in `stm32h750b-dk` (V) | ship |
| HIL + CI/CD | arm-gnu-toolchain CI | report: HIL regression testing; tooling unspecified; no CI workflow in the public repos | "HIL bench for firmware regression testing" (A); don't name the toolchain until you show it |
| YOLOv2 / ROS2 / Jetson Orin CV | listed | not in the report, the log or any repo | `confirm`; off résumés until you confirm |
| Kafka / Spark / HDFS | old SWE résumé | neither repos nor report | `risky` |
| Team size | "~40-member subsystem" | "roughly 40-member, multi-year student team" | "~40-member team" |
| Competition framing | (not covered) | 3rd overall (2025) vs 2nd in category (2026) | risky: "improved from 3rd to 2nd": different rankings |
| FastBit fix | "merged upstream" | merged by the vendor, acknowledged by email | "fix adopted upstream by FastBit Embedded Systems"; keep the email for BGV; it's not a public GitHub PR |
| MISRA | "MISRA C" | "automotive coding practices"; MISRA C:2012 used as a reference | "MISRA-informed"; risky: "MISRA-compliant" without a checker report |

### Strategy-gain simulation (2026-10-26): not claimable yet
Harness: `measurements/strategy_gain.py`. It replays the repo's `GlobalDPSolver` plan at 100 m
resolution against the best constant speed (tuned with hindsight), using the repo's own physics.
The test was a 300 km one-day stage with randomized cloud events.
- The repo's DP rounds SoC to the **nearest** 1% grid point at each 5 km stage, so the planner can
  "create" energy. When replayed, its plans ran **16-19% of capacity below the 5% floor**: they
  aren't feasible.
- With round-down on a 0.1% grid, plans become feasible but are **~1% slower** than the best constant
  speed. That's expected: on a flat route, time-optimal driving is near-constant speed, and the DP
  passes `slope=0` (it ignores elevation).
- Also: under pandas ≥ 3, `astype(np.int64) // 10**9` on datetimes returns microseconds/1e9. The
  DP then silently finds no path.

**Fix first (next-steps.md §8):** round SoC conservatively, feed elevation into the DP, and make
the timestamps unit-safe. Then re-run the harness on the real ESVC route with elevation, for a
genuine "X% faster than constant speed in simulation" line. Until then, claim the method, the
real-time solve (17 ms p50) and the paper, **riskier to a time or energy gain**.

## Experience entry: how to present it

**Electronics Head, Team SolarMobil (MIT Manipal's solar electric-vehicle racing team).** Jan 2024 - Present.
Optional subtitle: "Junior → Senior Member → Electronics Head; ~40-member team; 2 vehicle generations".
Outputs line: **IEEE VTC 2026 paper · 2 provisional patents · 8 competition awards.**

Pick 3-4 by track (ids in bullets.yaml):
- embedded/automotive: `.13` GLV ECU + 40+ CAN drivers · `.14` DMA2D cluster on 2 cars · `.15` FastBit race fix · `.16` BMS · `.17` telemetry 4 km @ 1 Hz
- controls/research: `.12` MPC 17 ms p50 · `.06` DP + MPC engine · `.08` VTC paper
- data-eng: `.18` Solcast → InfluxDB → Grafana + elevation reconciliation · `.09` Parquet → BigQuery
- leadership/BD/founder's office: `.19` vendor deals (50% MPPT, NVIDIA, NXP NDA) · `.20` taskphase + curricula + reviews · `.21` 8 awards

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

## D. Patents (Indian provisional). Two come from SolarMobil work; confirm the AR222/AR228 mapping and where the third came from
| Title | No. | Likely link to the work |
|---|---|---|
| Adaptive EV Interface | 202541050036 | the driver display / HMI |
| Long-Range EV Telemetry | 202541064383 | the XBee 900HP telemetry chain |
| Robotic Solar Panel Cleaning | 202541079610 | not in the SolarMobil documents: confirm the org/context |
*Get each patent's claims summary and co-inventors written down before interviews.*

## Keywords
Model predictive control, receding horizon, dynamic programming, CasADi, IPOPT, nonlinear
optimization, EKF, sensor fusion, Hampel filter, PINN, LSTM, PyTorch, GNN (DGL), actor-critic,
digital twin, Solcast, pvlib, DEM, asyncio, Raspberry Pi 5, XBee 900HP, BigQuery, Parquet;
STM32H7, Cortex-M7, FreeRTOS, CMSIS-RTOS2, TouchGFX, QSPI, external memory boot, UART, I2C,
NMEA GPS, Tracealyzer, IAR, STM32CubeIDE; InfluxDB, Next.js.

## Interview drill (add these from the training docs)
- *Walk me through your CAN architecture.* Central H7 ECU; sensors on CAN; S32K144 BMS master on CAN; inter-MCU link to the rear G4. Know the message IDs, rates, bus load and termination.
- *Why Coulomb counting + OCV and not an EKF in the BMS?* Simplicity and determinism on the BMS MCU; OCV correction at rest bounds drift. An EKF lives on the ground station, where compute is cheap.
- *How did you find the TouchGFX race?* Display crashes at init. You traced the order of FreeRTOS task start against TouchGFX/HAL initialization; FastBit confirmed and merged the fix. Be ready to draw the timeline.
- *DMA2D: what did 100 ms buy?* The CPU is free during frame transfer instead of blocking on writes. That leaves headroom for the GPS and CAN tasks.
- *What did the 50% MPPT deal cost the vendor, and what did they get?* Reach among Indian solar-car teams. Know the unit price and how many units.
- *Tell me about a failure.* ESVC 2025: a mechanical breakdown in the final rally cost the overall result, though electronics passed its end-to-end test the week before. What you changed afterwards (the Heliark revamp, budget, POs).

- *Why DP + MPC instead of one solver?* DP gives the globally sensible multi-day energy plan on a
  coarse grid; MPC re-optimizes locally at high resolution with fresh weather and parameters.
  It's the classic hierarchical split of horizon vs fidelity.
- *Why does the terminal SoC weight matter?* Without it the MPC is greedy and spends battery the
  global plan needs later. 10,000 × squared error makes tracking dominate.
- *What if IPOPT doesn't converge?* An acceptable-tolerance fallback; keep the last valid plan.
- *Why gate the PINN?* Parameter learning from corrupted data would be worse than freezing it.
- *Firmware: why queues?* Producer-consumer between ISR/UART parsing and the GUI task; bounded
  depth gives back-pressure and avoids priority inversion on shared buffers.
