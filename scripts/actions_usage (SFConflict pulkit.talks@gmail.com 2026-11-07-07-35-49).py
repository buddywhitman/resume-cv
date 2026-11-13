#!/usr/bin/env python3
"""Reconstruct GitHub Actions billed minutes from job timings.

The billing API needs the `user` token scope, which the edge node's gh token lacks; this needs
only repo read. Hosted jobs bill per job, each rounded UP to a whole minute; self-hosted jobs
are free (shown in brackets). Run where `gh` is authenticated (the edge node):

    python3 scripts/actions_usage.py 2026-10-01                    # resume-cv
    python3 scripts/actions_usage.py 2026-10-01 resume-cv,guaq-ai

One API call per run, 12 in parallel: ~500 runs take a few minutes. October 2026's measured
output is in docs/deployment/deploy-and-ci.md, "Actions minutes budget".
"""
import json, math, subprocess, sys, collections, datetime as dt
from concurrent.futures import ThreadPoolExecutor
SINCE = sys.argv[1]
REPOS = (sys.argv[2] if len(sys.argv) > 2 else "resume-cv").split(",")
OWNER = "buddywhitman"
def gh(path):
    o = subprocess.run(["gh","api","--paginate",path],capture_output=True,text=True)
    if o.returncode: return []
    try: return json.loads("[" + o.stdout.replace("}{","},{") + "]")
    except Exception: return []
def jobs_of(repo, r):
    return repo, r, [j for p in gh(f"repos/{OWNER}/{repo}/actions/runs/{r['id']}/jobs?per_page=100&filter=all") for j in p.get("jobs",[])]
tasks=[]
for repo in REPOS:
    runs=[r for p in gh(f"repos/{OWNER}/{repo}/actions/runs?per_page=100&created=>={SINCE}") for r in p.get("workflow_runs",[])]
    tasks += [(repo,r) for r in runs]
print(f"runs: {len(tasks)}", flush=True)
tot=collections.Counter(); by=collections.Counter(); wf=collections.Counter(); runs_n=collections.Counter(); sh=collections.Counter(); ev=collections.Counter()
with ThreadPoolExecutor(12) as ex:
    for repo,r,jobs in ex.map(lambda t: jobs_of(*t), tasks):
        month=r["created_at"][:7]; runs_n[(repo,month)]+=1
        for j in jobs:
            if not j.get("started_at") or not j.get("completed_at"): continue
            s=dt.datetime.fromisoformat(j["started_at"].replace("Z","+00:00")); e=dt.datetime.fromisoformat(j["completed_at"].replace("Z","+00:00"))
            secs=(e-s).total_seconds()
            if secs<=0: continue
            m=math.ceil(secs/60)
            if "self-hosted" in (j.get("labels") or []): sh[(repo,month)]+=m; continue
            tot[(repo,month)]+=m; wf[(repo,month,r["name"])]+=m; ev[(repo,month,r["name"],r["event"])]+=m
            by[(repo,month,r["name"],r["event"],j["name"])]+=m
print("== hosted billable min by repo/month (runs) [self-hosted min]")
for k in sorted(tot|sh): print(f"{k[0]:<16}{k[1]}  {tot[k]:>6}  ({runs_n[k]} runs)  [{sh[k]}]")
print("== by workflow"); [print(f"{v:>6}  "+" | ".join(k)) for k,v in wf.most_common(30)]
print("== by workflow+event"); [print(f"{v:>6}  "+" | ".join(k)) for k,v in ev.most_common(30)]
print("== top jobs"); [print(f"{v:>6}  "+" | ".join(k)) for k,v in by.most_common(40)]
