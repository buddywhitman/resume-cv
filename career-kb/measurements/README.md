---
type: note
title: "README"
---

# Measurement harnesses

The scripts behind the V-grade benchmarks in `claims/derived.yaml`, so every number can be
re-run. Run each one from a checkout of the repo it measures.

| Script | Measures | derived.yaml key | Run |
|---|---|---|---|
| `mpc_bench.py` | TacticalMPC solve time (300 randomized race states, BWSC + Sasol) | `mpc_solve_time` | from the dir holding a `buddywhitman_strategy` checkout; needs `casadi numpy` |
| `oversell.py` | the events repo's Redis Lua reservation script vs naive check-then-decrement under 5,000 concurrent buyers | `ticket_oversell` | edit the events checkout path at the top; Redis 7 on port 6390; `redis` (asyncio) |
| `strategy_gain.py` | GlobalDPSolver plan vs the best constant speed, replayed at 100 m (`DP_MODE=floor` for the round-down variant) | `strategy_gain_sim` | `python strategy_gain.py <strategy checkout> 300000 <seed> <n>`; needs `casadi numpy pandas` |

Lighthouse: `npx lighthouse@12.6.1 <url> --preset=desktop|--form-factor=mobile --output=json`,
using the Playwright Chromium binary. PostHog RUM: `$web_vitals` p75 over the last 30 days.
