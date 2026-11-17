"""Stepped load test for the dashboard: throughput, latency percentiles and errors per
endpoint mix, at increasing concurrency. Stdlib only, so it runs anywhere Python does.

Point it at staging, not production - staging runs the same build against its own
database, so a test that finds the ceiling doesn't find it for real users:

    python scripts/audits/load_test.py http://127.0.0.1:8051 --steps 5,10,25,50 --seconds 20

Mixes:
  shell    GET /                                   the app shell
  anon     GET /api/jobs?limit=20                  the shared signed-out feed (cached)
  varied   GET /api/jobs with a different filter set per request (mostly uncached)
"""
import argparse
import random
import statistics
import threading
import time
import urllib.error
import urllib.request

FILTERS = ["domain=finance", "domain=tech", "location_scope=india", "location_scope=us",
           "work_mode=remote", "role_type=internship", "role_type=senior", "domain=healthcare",
           "location_scope=uk", "domain=business", "work_mode=hybrid", "domain=operations"]


def url_for(mix, base):
    if mix == "shell":
        return base + "/"
    if mix == "anon":
        return base + "/api/jobs?limit=20"
    picks = random.sample(FILTERS, 2)
    return f"{base}/api/jobs?limit=20&page={random.randint(0, 3)}&" + "&".join(picks)


def run(base, mix, concurrency, seconds):
    lat, errors, codes = [], 0, {}
    lock = threading.Lock()
    stop = time.time() + seconds

    def worker(n):
        nonlocal errors
        # Every request is a different visitor: the server keys a feed build on address +
        # User-Agent (latest wins per owner) and rate-limits per address, so a worker that
        # reuses one identity measures its own supersession and the limiter, not capacity.
        # X-Forwarded-For is only honoured from loopback/LAN, which is where this runs.
        while time.time() < stop:
            ident = {"Accept-Encoding": "gzip", "User-Agent": f"loadtest/{n}/{random.getrandbits(32)}",
                     "X-Forwarded-For": f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"}
            req = urllib.request.Request(url_for(mix, base), headers=ident)
            t = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    r.read()
                    code = r.status
            except urllib.error.HTTPError as e:
                code = e.code
            except Exception:
                code = "conn"
            ms = (time.perf_counter() - t) * 1000
            with lock:
                codes[code] = codes.get(code, 0) + 1
                if code == 200:
                    lat.append(ms)
                else:
                    errors += 1

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(concurrency)]
    t0 = time.time()
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    wall = time.time() - t0
    q = statistics.quantiles(lat, n=100) if len(lat) >= 2 else [0] * 99
    return {"mix": mix, "c": concurrency, "rps": round(len(lat) / wall, 1),
            "p50": round(q[49]), "p95": round(q[94]), "p99": round(q[98]),
            "errors": errors, "codes": codes}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--mixes", default="shell,anon,varied")
    ap.add_argument("--steps", default="5,10,25,50")
    ap.add_argument("--seconds", type=int, default=20)
    a = ap.parse_args()
    print(f"{'mix':7} {'conc':>4} {'rps':>7} {'p50':>6} {'p95':>6} {'p99':>6} {'err':>5}  codes")
    for mix in a.mixes.split(","):
        for c in (int(x) for x in a.steps.split(",")):
            r = run(a.base.rstrip("/"), mix, c, a.seconds)
            print(f"{r['mix']:7} {r['c']:>4} {r['rps']:>7} {r['p50']:>6} {r['p95']:>6} {r['p99']:>6} "
                  f"{r['errors']:>5}  {r['codes']}", flush=True)
            time.sleep(3)


if __name__ == "__main__":
    main()
