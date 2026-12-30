---
type: note
title: "README"
---

# The laptop

The edge node is always on and weak; this machine is strong and sometimes on. Work that is not
time-critical waits in queues in the database, and `drain.py` empties them whenever the laptop is here.

```bash
pip install -r scraper/requirements.txt
export DATABASE_URL=postgresql://USER:PASS@100.109.10.43/job_alerts   # Tailscale address of the edge node
python ops/laptop/drain.py --plan                  # what is due
python ops/laptop/drain.py --minutes 90            # run what is due, stop after ~90 minutes
python ops/laptop/drain.py --only bench            # one step
```

| step | cadence | what | cost |
|---|---|---|---|
| liveness | every 6h | `liveness.py sweep --apply` over rows nothing re-confirmed lately | free (no hosted minutes) |
| refresh | until the queue is empty | `refresh_postings.py --apply` chunks: re-read stored postings, keep descriptions | free |
| bench | weekly | PersonaBench over the whole index, appended to the research ledger | free |

It stops starting new work after the time budget, exits at once if the database is unreachable (edge node
offline, Tailscale down), refuses to run twice (lock file; a lock older than 6h is a crashed run), and keeps
logs and state in `~/.employed-laptop/`.

**Start it on login** with the OS scheduler: Windows Task Scheduler (trigger: at log on, action:
`python ops\laptop\drain.py --minutes 90`), macOS `launchd`, or a systemd user timer. It is safe to start
repeatedly; steps only run when due.

**Optional: use the laptop as a GitHub runner.** Registering it as a self-hosted runner (label `laptop`) would
let workflows target it, but jobs queue for up to 24 hours when it is off and GitHub's self-hosted pricing is
unsettled, so the script above is the primary path.

Never run `scraper.py` on the laptop against the production database without the lease work described in
`docs/deployment/actions-offload.md` ("Not moved").
