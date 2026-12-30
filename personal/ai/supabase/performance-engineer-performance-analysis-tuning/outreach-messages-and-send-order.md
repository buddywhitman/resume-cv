---
type: note
title: "outreach messages and send order"
---

# Supabase, Performance Analysis & Tuning: outreach (DRAFT, nothing sent)

Apply on Ashby first (also the Benchmarking role), then one note.

## Notes to the named contacts (each <=280 characters)

**Douglas J Hunley** (270 characters)
Hi Douglas, your tuned-profile commits (vm dirty/writeback, tcp tuning) show the kernel-to-workload tuning I want to do. I cut P99 TTFT 21% in vLLM's scheduler and run bare-metal Linux. Applying to Performance Analysis & Tuning; no Postgres internals yet. Who is hiring?

**Egor Romanov** (272 characters)
Hi Egor, your performance-testing and benchmarking posts show how Supabase measures. I trace tail latency (vLLM scheduler, AF_XDP path). Applying to Performance Analysis & Tuning, no production Postgres tuning yet. Is the new perf team hiring? India-based, grad July 2027.

**Márton Boros** (269 characters)
Hi Márton, I read the supabase/postgres AMI and migration work. I chase latency spikes across layers (vLLM scheduler, UDP-port outage post-mortem). Applying to Performance Analysis & Tuning; no Postgres internals yet. Who should I write to? India-based, grad July 2027.

## Email (subject <=7 words): Performance analysis, vLLM and Linux latency
Hi <first name>,

I'm applying for Performance Engineer, Performance Analysis & Tuning, and also for the Benchmarking role. I cut P99 time to first token 21% in vLLM's scheduler, cut query latency about 7x with batching and profiling, and measured an AF_XDP/eBPF path against a recvfrom baseline. I run a bare-metal Linux server and led a post-mortem on a UDP-port outage. I have not tuned production Postgres or worked on the query planner or kernel paging, so I would be junior on that stack. I am in India and graduate in July 2027. Résumé attached.

Pulkit

## Day-5 follow-up (<=50 words)
Hi <first name>, following up on my note about the Performance Analysis & Tuning role. I can share the FlowPrefill latency write-up. Is the role still open?
