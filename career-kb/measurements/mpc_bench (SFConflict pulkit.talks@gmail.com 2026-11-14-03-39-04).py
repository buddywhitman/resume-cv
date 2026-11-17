import sys,json,time,statistics as st,numpy as np
sys.path.insert(0,'buddywhitman_strategy')
from src.solvers.tactical_mpc import TacticalMPC
from config.regulations import BWSCRegulations, SasolRegulations
cfg=json.load(open('buddywhitman_strategy/config/car_params.json'))
rng=np.random.default_rng(0)
res={}
for name,R in [('BWSC',BWSCRegulations),('Sasol',SasolRegulations)]:
    try: regs=R(cfg)
    except TypeError: regs=R()
    t0=time.perf_counter(); mpc=TacticalMPC(cfg,regs); build=time.perf_counter()-t0
    times=[];fallback=0
    for i in range(300):
        hd={'slope':rng.normal(0,0.01,mpc.N),'solar_irr':np.clip(rng.normal(800,150,mpc.N),100,1100)}
        st0={'soc':float(rng.uniform(0.3,0.9)),'temp_cell':float(rng.uniform(25,50))}
        t=time.perf_counter(); out=mpc.solve(st0,hd,0.3,float(rng.uniform(8000,30000)),60000.0); times.append((time.perf_counter()-t)*1000)
        if not mpc.is_solved: fallback+=1
    times.sort()
    res[name]={'build_s':round(build,2),'n':len(times),'cold_ms':round(times[0],1) if False else None,'p50_ms':round(st.median(times),1),'p95_ms':round(times[int(.95*len(times))],1),'p99_ms':round(times[int(.99*len(times))-1],1),'max_ms':round(times[-1],1),'mean_ms':round(st.mean(times),1)}
print(json.dumps(res,indent=1))
import platform,os; print(platform.processor(), os.cpu_count())
