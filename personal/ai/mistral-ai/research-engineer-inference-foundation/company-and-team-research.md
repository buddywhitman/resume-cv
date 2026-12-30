---
type: note
title: "company and team research"
---

# Mistral AI: Research Engineer, Inference Foundation (Munich)

Prepared 2026-12-05. Nothing sent. Apply: https://jobs.ashbyhq.com/mistral.ai/162e8d27-8a88-403e-9f35-2bf541b387d7

## Company
- €3B Series D in September 2026 at a post-money valuation above €21B, led by Samsung Electronics and the Scaleup Europe Fund (Euronews, The Next Web); previous round led by ASML. Funding rule passes.
- Sibling listing in Paris: Applied AI Engineer, ML Infrastructure / DevOps, EMEA (`c0e139b92e`): asks 2+ years in DevOps or SRE; the Inference Foundation role is the better fit.

## Role
Core of Mistral's inference stack: engine and orchestrator feature work and tuning, release process with performance gates, elastic capacity (pod start-up, cold-cache regressions, offloading), serving topology (overlap communication with compute), and serving infrastructure for RL and post-training. Upstream fixes to open-source engines are explicitly welcome. No years of experience stated. Munich, hybrid.

## Fit (career-kb only)
- "Demonstrated vLLM/SGLang know-how, upstream contributions": FlowPrefill in vLLM's v1 scheduler (P99 TTFT 991 to 779 ms, with a starvation bound found in benchmarking); P-EAGLE fused Triton kernel for SGLang (1.6-3.2x); an SGLang speculative-decoding checkpoint fix.
- "Prefill vs decode, KV-cache, scheduling, MoE, disaggregated serving": Microsoft Vidur contribution (DeepSeek-V3/Mixtral MoE, disaggregated prefill/decode with KV-transfer cost over NVLink, InfiniBand, PCIe).
- Kernels: CUDA change in JPMorgan QOKit (4.9x at 18 qubits).

## Gaps, state plainly
- No production serving at fleet scale or Kubernetes operations at scale on file; no NCCL or InfiniBand/RDMA hands-on beyond simulation (Vidur).
- RL and post-training: the owner confirmed on 2026-12-06 that the VeRL/miles GRPO rollout work is real (async rollouts on synthetic data; ledger `linkedin_post_training_claim`). It matches the role's "serving for frontier training" line. Which inference engine ran the rollouts (vLLM or SGLang) is not on file: ask the owner before saying it.
- Not yet graduated (July 2027); Munich is on-site/hybrid, so it needs relocation and a visa: the posting says relocation support exists but nothing about sponsorship for this role, so ask. Owner decision: whether to relocate to Germany.

## people_todo
- LinkedIn: "Mistral inference engineer Munich", "Mistral Inference Foundation". Engineer on the team first (referral), then hiring manager. Do not guess names.

## Named contacts (public sources, found 2026-12-06; verify the name and title on LinkedIn before sending)
- Nicolò Lucchesi: led Mistral Large 4 support in vLLM together with the Mistral Inference team, per the vLLM day-0 post (https://vllm.ai/blog/2026-10-29-mistral-large-4, Acknowledgement section). The best public name for this team; the post does not give his title or city, so confirm both on LinkedIn or GitHub.

## Named contacts added 2026-12-14 (public sources; verify name, title and team on LinkedIn before sending)
- **Julien Denize**: Mistral engineer; GitHub juliendenize; maintains mistral-common and mistral-inference. Source: github.com/mistralai/mistral-inference commits
- **Nicolas Faurie**: Mistral engineer; mistral.ai address published on commits to mistralai/client-python (SSE streaming fixes, Jul 2026). Source: github.com/mistralai/client-python commits
