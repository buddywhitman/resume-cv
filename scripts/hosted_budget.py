#!/usr/bin/env python3
"""GitHub-hosted Actions minutes used this month, and whether scheduled work may spend more.

Scheduled jobs yield to CI: the month's quota is shared, a run that fails because the quota is
gone blocks every deploy (docs/deployment/deploy-and-ci.md), so scheduled hosted work only
starts while the month's total is under a ceiling that leaves CI the rest.

    python scripts/hosted_budget.py                    # this repo, this month, JSON on stdout
    python scripts/hosted_budget.py --need 8           # exit 1 when a run costing <= 8 min may not start
    HOSTED_QUOTA=2000 HOSTED_SCHEDULED_CEILING=1200 python scripts/hosted_budget.py

Needs only repo read (`actions: read`): the billing API wants a user-scope token, so this adds up
each hosted job's start and end instead, rounded UP to a whole minute per job, the way GitHub
bills. Self-hosted jobs are not counted (free on the plans as of 2026-11; GitHub announced a
$0.002/min platform fee for them in 2025 and postponed it, so keep them small anyway).
Same method as scripts/actions_usage.py, which reports history across months.

Fails open: if the API cannot be read the answer is "allow" with `known: false`, because a
broken budget check must not stop a liveness sweep. The workflows' own timeouts cap one run.
"""
import argparse
import datetime as dt
import json
import math
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

QUOTA = int(os.environ.get("HOSTED_QUOTA", "2000"))                    # GitHub Free, private repos
CEILING = int(os.environ.get("HOSTED_SCHEDULED_CEILING", "1200"))      # scheduled work stops above this


def job_minutes(job: dict) -> int:
    """Billed minutes of one job: hosted only, whole minutes, rounded up."""
    labels = job.get("labels") or []
    if "self-hosted" in labels or not job.get("started_at") or not job.get("completed_at"):
        return 0
    start = dt.datetime.fromisoformat(job["started_at"].replace("Z", "+00:00"))
    end = dt.datetime.fromisoformat(job["completed_at"].replace("Z", "+00:00"))
    secs = (end - start).total_seconds()
    return math.ceil(secs / 60) if secs > 0 else 0


def month_start(now: dt.datetime) -> str:
    return now.strftime("%Y-%m-01")


def decide(used: int, need: int, quota: int = QUOTA, ceiling: int = CEILING) -> dict:
    """May a scheduled hosted run that could cost up to `need` minutes start?"""
    ceiling = min(ceiling, quota)
    return {"used": used, "quota": quota, "ceiling": ceiling, "need": need,
            "remaining_for_scheduled": max(0, ceiling - used),
            "allow": used + need <= ceiling}


def _gh(path: str):
    out = subprocess.run(["gh", "api", "--paginate", path], capture_output=True, text=True, timeout=120)
    if out.returncode:
        raise RuntimeError(out.stderr.strip()[:200] or "gh api failed")
    return json.loads("[" + out.stdout.replace("}{", "},{") + "]")


def month_to_date(repo: str, now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now(dt.timezone.utc)
    since = month_start(now)
    runs = [r for page in _gh(f"repos/{repo}/actions/runs?per_page=100&created=>={since}")
            for r in page.get("workflow_runs", [])]

    def jobs_of(run):
        return [j for page in _gh(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100&filter=all")
                for j in page.get("jobs", [])]

    with ThreadPoolExecutor(8) as ex:
        return sum(job_minutes(j) for jobs in ex.map(jobs_of, runs) for j in jobs)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--need", type=int, default=0, help="worst-case minutes of the run about to start")
    args = ap.parse_args(argv)
    try:
        if not args.repo:
            raise RuntimeError("no --repo and no GITHUB_REPOSITORY")
        used, known = month_to_date(args.repo), True
    except Exception as e:  # fail open
        used, known = 0, False
        print(f"budget unreadable ({e}); allowing", file=sys.stderr)
    d = {**decide(used, args.need), "known": known}
    print(json.dumps(d))
    return 0 if d["allow"] else 1


if __name__ == "__main__":
    sys.exit(main())
