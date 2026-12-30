---
type: note
title: "one page note speculative decoding"
---

# Parallel tandem drafters for speculative decoding

*One-page research note · Pulkit Kumar · pulkit.talks@gmail.com · buddywhitman.vercel.app*

**Problem.** In Tandem Transformers (P S et al., ICML 2024) the small model drafts autoregressively while attending to the large model's representations; inside SPEED this gives ~1.14x over the small model alone. The drafter still emits one token per forward pass, so draft latency grows with the speculation length K.

**What I have built that bears on it.** In SGLang I implemented P-EAGLE parallel drafting: a fused Triton kernel that builds all K draft inputs in a single launch (1.6-3.2x faster than the PyTorch reference), with host-sync-free dynamic speculation length. In vLLM I changed the v1 scheduler to preempt prefill at sub-chunk boundaries (P99 TTFT 991 → 779 ms). In Microsoft's Vidur simulator I modelled disaggregated prefill/decode and MoE serving.

**Idea.** A tandem drafter that predicts K tokens in one pass: the drafter attends to the target model's last-layer states (as in Tandem) but uses P-EAGLE-style parallel draft inputs, so drafting cost is one forward pass regardless of K. Pair it with an acceptance-aware dynamic K that needs no host synchronisation.

**Questions to answer.** (1) How much acceptance rate does a single-pass tandem drafter lose against an autoregressive one, as a function of K? (2) Where is the break-even between acceptance loss and saved draft passes at batch sizes typical of serving? (3) Does attending to target states recover most of that loss?

**Plan (12-16 weeks, remote).** Weeks 1-3: reproduce a tandem baseline on an open model pair (e.g. Gemma sizes) in an open serving stack. Weeks 4-8: implement the single-pass drafter and the fused draft-input kernel; measure acceptance vs K. Weeks 9-12: end-to-end latency/throughput under realistic batching; ablations. Remaining time: write-up.

**Deliverables.** Code, a benchmark table (acceptance, tokens/s, P50/P99 latency vs K and batch size), and a short report.

**Where else this could be useful.** The same measurement harness (acceptance vs K vs batch size, with tail latency) applies to any drafter design, to quantised or sparsified drafters, and to routing or elastic-compute setups where the serving stack decides which model answers. I would be glad to adapt the plan to whichever of these is closest to a colleague's current project; it can run remotely from December to April.
