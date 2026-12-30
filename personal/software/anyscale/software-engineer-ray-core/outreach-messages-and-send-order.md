---
type: note
title: "outreach messages and send order"
---

# Anyscale · Software Engineer, Ray Core · outreach
Send order: a Ray Core engineer in Bengaluru (people_todo) → a recent committer to raylet/gcs → alumnus. One per day. Nothing is sent automatically.

## Contact 1: Ray Core engineer (name from people_todo or the committer list in research.md)
**LinkedIn note (243 characters)**
Hi <first name>, I work on schedulers: a vLLM v1 change cut P99 TTFT 21%, and I built a crash-resumable pipeline to 50TB+. Applying for Ray Core in Bengaluru; I'd like to start with a small Ray Core fix. Could I ask 2 questions about the team?

**Email · Subject: Scheduler fault tolerance, from LLM serving** (6 words)
(113 words)
Hi <first name>,

Ray Core's posting lists the distributed scheduler, fault tolerance and stress testing. Those are the pieces I have worked on in LLM serving.

I contributed a vLLM v1 scheduler change that preempts prefill at sub-chunk boundaries, with a starvation bound I found while benchmarking; it cut P99 time-to-first-token 21% (PR open): https://github.com/vllm-project/vllm/pull/44794 I also built a crash-resumable distributed pipeline that produced 50TB+ with exactly-once delivery, and I run a two-node SLURM + OpenMPI GPU cluster.

I am applying for Software Engineer, Ray Core in Bengaluru. I graduate in July 2027, can work remotely now and from the office from May. Would you be open to a 15-minute call?

Pulkit Kumar

**Follow-up, day 5 (41 words)**
Hi <first name>, one more data point: I wrote a C++20 matching engine measured with RDTSC and perf counters on a pinned core (27 ns match p99, 57M ops/s). Is there a Ray Core issue you would point me to first?

## Notes to the named contacts, 2026-12-08 (DRAFT, nothing sent; each <=280 characters)

**Kai-Hsun Chen** (245 characters)
Hi Kai-Hsun, your Ray Core graceful-shutdown cleanup PR is the kind of reliability detail I like; I contribute to vLLM and SGLang inference. Applying to Ray Core (Bengaluru). Honest gap: no Ray internals yet. Remote now, in office from May 2027.

**Elliot Barnwell** (222 characters)
Hi Elliot, your Bazel and protobuf bump PRs show the build side of Ray Core. I built a parallel-DAG CI (1,957 tests in 25 s). Applying to Ray Core in Bengaluru. Honest gap: no Ray internals yet. Who should I send my CV to?

**Martin Lee** (235 characters)
Hi Martin, your worker lifecycle events and dead-worker eviction PRs in Ray Core caught my eye; I run production observability on my own stack. Applying to Ray Core (Bengaluru). No Ray internals yet. Is the role still open? Remote now.
