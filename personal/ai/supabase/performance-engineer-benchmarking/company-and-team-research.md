---
type: note
title: "company and team research"
---

# Supabase · Performance Engineer, Benchmarking (Remote, Global) · research (2026-12-11)
Stage and pay: Series F (publicly stated in the posting). Pay not stated. Remote and open to hires outside its region (eligibility ok). A new performance team, one seasoned engineer, growing to about six; the role owns benchmarking and profiling systems, regression detection and published numbers.
Work: continuous benchmarking infrastructure (run on PRs or locally), reference workloads, load-generator reliability, root-cause help for product teams. Asks deep distributed-systems performance experience and depth in Linux kernel or database internals.
Fit from KB (sweep read): oss.01 vLLM FlowPrefill (P99 TTFT 21%, starvation bound found while benchmarking); exp-guaq.17 and .19 eval suite with ablations and 7x latency cut; proj-hft.02 measurement against a 1.37 µs recvfrom baseline; exp-dcpr.05 per-release benchmarking that found a regression; res-or-dml.03 one-command reproducible pipeline; exp-teachafy.02 a Frappe to Supabase two-way sync (Supabase as a user).
Real gaps, stated honestly: no Postgres internals (planner, WAL, buffers) and no kernel internals beyond AF_XDP; no owned continuous-benchmarking platform or load generator; "experienced" and "deep" in the posting exceed about 1.5 years of professional work. Low odds: say so.

## Named contacts (public sources, 2026-12-11; verify name, title and team on LinkedIn before sending)
- **Egor Romanov**: Supabase engineer; author of the "Automating performance tests" post (Feb 2024) and pgvector and Supavisor benchmarking posts; on the launch team of the Supabase Benchmarks app. Source: supabase.com/blog/authors/egor_romanov
- **Douglas J Hunley**: commits to supabase/postgres including vm dirty/writeback and tcp tuning parameters in the tuned profile (2026); doug on public commits. Source: github.com/supabase/postgres commits.
- **Márton Boros**: 88 commits to supabase/postgres (AMI builds, ansible and migrations fixes, Dec 2026). Source: github.com/supabase/postgres commits.
Team match to the new performance team is unconfirmed; each note asks who is hiring for it.
