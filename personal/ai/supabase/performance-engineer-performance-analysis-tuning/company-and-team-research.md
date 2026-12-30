---
type: note
title: "company and team research"
---

# Supabase · Performance Engineer, Performance Analysis & Tuning (Remote, Global) · research (2026-12-11)
Stage and pay: Series F (publicly stated in the posting). Pay not stated. Remote, open to hires outside its region (eligibility ok). Sibling of the Benchmarking role (packet dc59975345): a new performance team of about six, one seasoned performance engineer so far.
Work: find bottlenecks in live production systems and characterise them; partner with database teams (Multigres, OrioleDB) and infra; tune kernel paging; reduce memory overhead; remove latency spikes from application to kernel; observability signals. Asks deep performance analysis of distributed systems and the ability to follow a tail-latency problem from optimiser to syscall to IO scheduler.
Fit from KB (sweep read): oss.01 vLLM FlowPrefill (P99 TTFT 21%); exp-guaq.19 batching and profiling for a 7x latency cut; proj-hft.02 AF_XDP/eBPF path measured against a recvfrom baseline; exp-guaq.13 bare-metal Linux server operation and a UDP-port outage post-mortem; exp-dcpr.05 a regression found by per-release benchmarking; exp-teachafy.02 a Frappe to Supabase sync (Supabase as a user).
Real gaps, stated honestly: no production Postgres tuning, no query-planner or IO-scheduler work, no tracing across pooler hops and availability zones, no kernel paging tuning; "deep experience" exceeds about 1.5 years. Low odds: this is the more senior of the two Supabase perf roles, so apply to Benchmarking first and mention both.

## Named contacts (public sources, 2026-12-11; verify name, title and team on LinkedIn before sending; same people as packet dc59975345)
- **Douglas J Hunley**: commits to supabase/postgres adding vm dirty/writeback and tcp tuning parameters to the tuned profile (2026), the closest public work to this role. Source: github.com/supabase/postgres commits.
- **Egor Romanov**: Supabase engineer; author of "Automating performance tests" (Feb 2024) and benchmarking posts. Source: supabase.com/blog/authors/egor_romanov
- **Márton Boros**: 88 commits to supabase/postgres (AMI builds, migrations; Dec 2026). Source: github.com/supabase/postgres commits.
Team match to the new performance team is unconfirmed.
