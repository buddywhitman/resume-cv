---
type: note
title: "outreach messages and send order"
---

# Harvey · Research Engineer, Infrastructure · outreach
Send order across both Harvey roles: day 0 Niko Grupen (Data & Evals email, `applications/31f993889b/outreach.md`), day 1 Spencer Poff (this email), day 10 Gabe Pereyra only if neither replied.
Spencer's LinkedIn note in the Data & Evals file is replaced by this email (same person, one message a week). Nothing is sent automatically; no Gmail draft tool in this session.

## Contact 1: Spencer Poff (post-training, Harvey); LinkedIn or an address he publishes
**Subject: Long rollouts and prefill scheduling** (5 words)

**Email (107 words)**
Hi Spencer,

The Applied Compute write-up notes that about 10% of base GLM-5.1 rollouts hit the context limit because agents pull in large files. Long prefills like those are the problem I have worked on in serving.

I contributed a vLLM v1 scheduler change that preempts prefill at sub-chunk boundaries, cutting P99 time-to-first-token 21% (991 → 779 ms, PR open): https://github.com/vllm-project/vllm/pull/44794 I also modelled disaggregated prefill/decode and KV-transfer cost in Microsoft's Vidur, and ran a crash-resumable distributed pipeline to 50TB+.

I am applying for Research Engineer, Infrastructure. I am in India and can start remotely right away. Would you be open to a 15-minute call?

Pulkit Kumar

**Follow-up, day 5 (42 words)**
Hi Spencer, one more data point: in a shared model-call pipeline I traced a distributed-lock bug that duplicated about 20% of paid calls and fixed it with regression tests. That is the kind of rollout reliability work I would take on first.

## Contact 2 (only if no reply by day 10): Gabe Pereyra, co-founder
**LinkedIn note (261 characters)**
Hi Gabe, your LAB and post-training posts show rollouts hitting context limits. I cut vLLM P99 TTFT 21% with prefill preemption and ran a 50TB+ crash-resumable pipeline. Applying for Research Engineer, Infrastructure, remote from India. Could I ask 2 questions?
