---
type: note
title: "company and team research"
---

# Harvey · Research Engineer, Infrastructure · research (2026-11-15)

Company facts (stage, India office, pay band $230K-$450K, "hiring across multiple levels") are in the Data & Evals packet: `applications/31f993889b/research.md`
(mirror: `personal/research-govt/harvey/`). Eligibility: ok (remote, no country restriction; Series D+).

## What this team ships (the infrastructure side of post-training)
- GLM-5.1 post-trained with Applied Compute: full-parameter, fully asynchronous RL; evals, training jobs and consistency checks on Applied Compute's agent cloud; a cheaper grader (GPT-5 Mini) to afford repeated grading. LAB rubric pass rate 0.853 → 0.913. About 10% of base-model rollouts hit the maximum context length because agents pull in large files; trained runs used 16 turns against 40. https://harvey.ai/blog/training-a-legal-agent-with-applied-compute · https://www.appliedcompute.com/case-studies/harvey
- Harvey Tenet: first post-trained open-weight model (Kimi K3 base, with Fireworks). https://harvey.ai/blog/post-training-update-harvey-tenet
- This role: distributed training and RL rollout systems, reproducible agent environments, GPU utilisation / checkpointing / failure recovery, internal tools (data versioning, eval browsing, job tracking), serving and latency.

## KB items that map
1. oss.01 + oss.04: serving-side scheduling (vLLM prefill preemption, P99 TTFT 991 → 779 ms) and serving simulation (Vidur: disaggregated prefill/decode, KV-transfer cost, MoE). Long-context prefill is exactly what makes long-horizon rollouts slow.
2. exp-dcpr.01 / exp-dcpr.05 / exp-teachafy.07: a crash-resumable distributed pipeline (50TB+, Redis locks, dead-letter queues), release benchmarks that caught a regression, and a lock bug that duplicated ~20% of paid model calls. That is the reliability and observability side of rollout infrastructure.
3. exp-guaq.41-43 + proj-homelab.01-02: runs a production Linux host (watchdogs, backups, isolated workers); a two-node SLURM + OpenMPI cluster with CUDA-aware MPI; a 35B MoE served locally.

## Gaps (real)
- No distributed training run of a large model, no RL rollout system, no JAX. The page leads with serving and pipeline reliability and does not claim training at scale.
- "Multiple levels" with a senior pay band: a reach on seniority.

## People (shared Harvey budget: at most 3 people across both Harvey roles, one per day)
- Spencer Poff, co-author of "Post-Training Open Legal Agents With Baseten". Infrastructure contact for this role (moved here from the Data & Evals plan).
- Niko Grupen (Head of Applied Research) is the Data & Evals contact; do not message him twice in a week. If he replies, mention this role in the same thread.
- Third slot: Gabe Pereyra (co-founder; co-author of LAB and both post-training posts), only if neither replies by day 10.
people_todo: LinkedIn people search: company "Harvey", keywords "research engineer" infrastructure OR "ML infra", to find the infra lead.
