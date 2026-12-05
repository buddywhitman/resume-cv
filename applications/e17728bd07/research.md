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
- No RL/post-training serving work.
- Not yet graduated (July 2027); Munich is on-site/hybrid, so it needs relocation and a visa: the posting says relocation support exists but nothing about sponsorship for this role, so ask. Owner decision: whether to relocate to Germany.

## people_todo
- LinkedIn: "Mistral inference engineer Munich", "Mistral Inference Foundation". Engineer on the team first (referral), then hiring manager. Do not guess names.
