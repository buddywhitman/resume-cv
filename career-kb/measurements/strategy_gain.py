# Strategy gain: repo's GlobalDPSolver speed plan vs the best constant speed (hindsight-tuned),
# same physics model (src/models/physics.py), many randomized one-day weather scenarios.
import os, sys, json, time
os.environ["TZ"] = "UTC"; time.tzset()
import numpy as np, pandas as pd
from datetime import datetime, timezone
sys.path.insert(0, sys.argv[1])
from src.solvers.global_dp import GlobalDPSolver
from src.models.physics import SolarVehiclePhysics
from config.regulations import BWSCRegulations

cfg = json.load(open(os.path.join(sys.argv[1], "config/car_params.json")))
cfg["dp_dist_step"] = 5000
regs = BWSCRegulations(cfg)
phys = SolarVehiclePhysics(cfg)
D = float(sys.argv[2]) if len(sys.argv) > 2 else 400_000.0
route = pd.DataFrame({"dist": np.arange(0, D + 100, 100.0)})
route["is_loop_zone"] = False; route["is_control_stop"] = False
day = datetime(2026, 3, 1, tzinfo=timezone.utc)
start = day.replace(hour=8)
FLOOR = 0.05

def weather(rng):
    t = pd.date_range(day.replace(hour=6), day.replace(hour=19), freq="5min", tz="UTC", unit="ns")
    h = t.hour + t.minute / 60
    clear = np.clip(1000 * np.sin(np.pi * (h - 6.5) / 12.0), 0, None)
    f = np.ones(len(t))
    for _ in range(rng.integers(0, 3)):              # 0-2 cloud events
        c, w, depth = rng.uniform(9, 16), rng.uniform(0.5, 2.5), rng.uniform(0.3, 0.85)
        f *= 1 - depth * np.exp(-0.5 * ((h - c) / (w / 2)) ** 2)
    return pd.DataFrame({"period_end": t, "ghi": clear * f})

def ghi_at(wdf, ts):
    return float(np.interp(ts, wdf["period_end"].astype(np.int64) // 10**9, wdf["ghi"]))

def simulate(speed_of_dist, wdf, dt_m=100.0):
    """Fine 100 m integration. Returns (finish time s, min SoC)."""
    t, soc, mn = start.timestamp(), 1.0, 1.0
    for x in np.arange(0, D, dt_m):
        v = speed_of_dist(x); dt = dt_m / v
        p = phys.compute_net_power(v, 0.0, ghi_at(wdf, t + dt / 2), 35.0)
        soc = min(1.0, soc + p * dt / (cfg["battery_wh"] * 3600)); mn = min(mn, soc); t += dt
    return t - start.timestamp(), mn

def best_constant(wdf):
    lo, hi = 60 / 3.6, 110 / 3.6        # bisection on the fastest feasible constant speed
    for _ in range(25):
        mid = (lo + hi) / 2
        _, mn = simulate(lambda x: mid, wdf, 500.0)
        lo, hi = (mid, hi) if mn >= FLOOR else (lo, mid)
    tt, mn = simulate(lambda x: lo, wdf)
    return lo, tt, mn

MODE = os.environ.get("DP_MODE", "repo")
class FloorDP(GlobalDPSolver):
    """Same DP (stages, speed set, energy model), but SoC is rounded DOWN to the grid
    (conservative) instead of to the nearest point, so rounding can't create energy."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.soc_grids = np.linspace(0.05, 1.0, 951)   # 0.1% grid
    def solve(self, start_time, initial_soc):
        n = int(self.route["dist"].max() // self.ds) + 1; m = len(self.soc_grids)
        T = np.full((n, m), np.inf); par = np.zeros((n, m), dtype=int); lp = np.zeros((n, m), dtype=int)
        T[0, np.abs(self.soc_grids - initial_soc).argmin()] = start_time.timestamp()
        for i in range(n - 1):
            vs = self.get_v_options(int((i * self.ds) // 100))
            for s, ts in enumerate(T[i]):
                if ts == np.inf: continue
                for v in vs:
                    dtm = self.ds / v
                    sol = self.get_solar_at(ts + dtm / 2)
                    e = self.physics.compute_net_power(v, 0.0, sol, 35.0) * dtm
                    ns = self.soc_grids[s] + e / (self.config["battery_wh"] * 3600)
                    if 0.05 <= ns <= 1.0:
                        j = int(np.searchsorted(self.soc_grids, ns, side="right") - 1)
                        if ts + dtm < T[i + 1, j]: T[i + 1, j] = ts + dtm; par[i + 1, j] = s
        return self._reconstruct_path(T, par, lp)

rng = np.random.default_rng(int(sys.argv[3]) if len(sys.argv) > 3 else 7)
rows = []
for k in range(int(sys.argv[4]) if len(sys.argv) > 4 else 30):
    wdf = weather(rng)
    vc, t_c, mn_c = best_constant(wdf)
    dp = (FloorDP if MODE == "floor" else GlobalDPSolver)(cfg, regs, route, wdf)
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        path = dp.solve(start, 1.0)
    if path is None: rows.append({"k": k, "dp": "infeasible"}); continue
    at = path["arrival_time"].map(lambda d: d.replace(tzinfo=timezone.utc).timestamp()).to_numpy()
    seg_v = np.diff(path["dist_cumulative"].to_numpy()) / np.diff(at)
    sv = lambda x: seg_v[min(int(x // 5000), len(seg_v) - 1)]
    t_dp, mn_dp = simulate(sv, wdf)
    rows.append({"k": k, "v_const_kph": round(vc * 3.6, 1), "t_const_h": round(t_c / 3600, 3), "t_dp_h": round(t_dp / 3600, 3),
                 "min_soc_dp": round(mn_dp, 3), "gain_pct": round(100 * (t_c - t_dp) / t_c, 2), "feasible": mn_dp >= FLOOR - 0.005})
df = pd.DataFrame(rows); print(df.to_string())
print(df.columns.tolist()); ok = df[df["feasible"] == True] if "feasible" in df else df.iloc[0:0]
print(json.dumps({"scenarios": len(df), "feasible": int(len(ok)), "gain_pct_median": float(ok.gain_pct.median()),
                  "gain_pct_p10": float(ok.gain_pct.quantile(.1)), "gain_pct_p90": float(ok.gain_pct.quantile(.9)),
                  "minutes_saved_median": float(((ok.t_const_h - ok.t_dp_h) * 60).median())}, indent=1))
