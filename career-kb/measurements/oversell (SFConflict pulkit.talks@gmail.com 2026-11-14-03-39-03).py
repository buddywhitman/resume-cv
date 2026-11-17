import asyncio,random,time,statistics as st,redis.asyncio as R
RES=open('/home/user/events/apps/api/src/ticketing/ticket-reservation.service.ts').read().split('const RESERVE_SCRIPT = `')[1].split('`;')[0]
CAP=1000; BUYERS=5000
async def run(atomic, conc=200):
    r=R.Redis(port=6390,db=9,max_connections=conc)
    await r.set('tickets:avail:t',CAP)
    sha=await r.script_load(RES)
    sold=0; lat=[]; sem=asyncio.Semaphore(conc)
    async def buy():
        nonlocal sold
        q=random.choice([1,1,1,2,2,4])
        async with sem:
            t=time.perf_counter()
            if atomic:
                ok=(await r.evalsha(sha,1,'tickets:avail:t',q))==1
            else:  # naive read-check-write across round trips (what the Lua script replaces)
                cur=int(await r.get('tickets:avail:t'))
                await asyncio.sleep(0)  # yield, as an app server would between calls
                ok=cur>=q
                if ok: await r.decrby('tickets:avail:t',q)
            lat.append((time.perf_counter()-t)*1000)
            if ok: sold+=q
    t0=time.perf_counter(); await asyncio.gather(*[buy() for _ in range(BUYERS)]); dt=time.perf_counter()-t0
    left=int(await r.get('tickets:avail:t')); lat.sort()
    await r.aclose()
    return {'atomic':atomic,'tickets_sold':sold,'capacity':CAP,'oversold':max(0,sold-CAP),'final_counter':left,'reservations_per_s':round(BUYERS/dt),'p50_ms':round(lat[len(lat)//2],2),'p99_ms':round(lat[int(.99*len(lat))],2)}
async def main():
    random.seed(1)
    for a in (False,True):
        for trial in range(3):
            print(await run(a))
asyncio.run(main())
