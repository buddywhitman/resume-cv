---
type: note
title: "company and team research"
---

# Anyscale · Software Engineer, Ray Core (Bengaluru) · research (2026-11-16)

Eligibility: stretch (in-office in Bengaluru from May 2027). Asks "at least 2 years". Anyscale: $250M+ raised (a16z, NEA, Addition), per the posting.
**Red flag:** an aggregator dates this Bengaluru posting to October 2025, reposted since: it may be evergreen. Outreach matters more than the form here.
Other Bengaluru Anyscale roles seen in 2026: Ray Serve (May 2026), model-serving infrastructure (April 2026; works on Ray Core's actor system, gRPC). https://builtinbengaluru.in/job/software-engineer-ray-core/7310254

## The team
Ray Core: the C++ backend (distributed scheduler, language-runtime integration, I/O and memory subsystems); performance of large workloads, stress-testing infrastructure, fault tolerance (HA).
Preferred: distributed training/inference (tensor/pipeline parallel), GPU programming.

## KB items that map
1. oss.01 (vLLM v1 scheduler: prefill preemption with a starvation bound found while benchmarking) and oss.04 (Vidur: disaggregated prefill/decode scheduling, KV-transfer cost): scheduler work with measured results.
2. exp-dcpr.01 / exp-dcpr.05 / exp-teachafy.07: fault tolerance in practice (crash-resume, Redis locks, dead-letter queues; a lock bug duplicating ~20% of calls, fixed with regression tests).
3. proj-hft.01-.02 and proj-homelab.01: C++ performance with perf counters (27 ns p99); SLURM + OpenMPI with CUDA-aware MPI.

## Gaps
- No Ray contribution yet. Cheapest strong proof: one small Ray Core PR (a test or a scheduler fix) before or alongside the application.

## People
Recent committers in `src/ray/raylet` and `src/ray/gcs` since May 2026 (from `people.py`; employer not confirmed, check before writing): Elliot Barnwell, Kai-Hsun Chen, Martin Lee.
people_todo: LinkedIn people search: company "Anyscale", location Bengaluru, keywords "Ray Core" OR "Ray" engineer.

## Named contacts (public sources, 2026-12-08; verify name, title and team on LinkedIn before sending)
- **Kai-Hsun Chen**: Anyscale; Ray Core commits (graceful-shutdown cleanup, Jun 2026). Source: github.com/ray-project/ray/commits
- **Elliot Barnwell**: Anyscale; Ray build and CI commits (Bazel, protobuf, Nov 2026). Source: github.com/ray-project/ray/commits
- **Martin Lee**: Anyscale; Ray Core observability and worker-eviction commits (Aug 2026). Source: github.com/ray-project/ray/commits
