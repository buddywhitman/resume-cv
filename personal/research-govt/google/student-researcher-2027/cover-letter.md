---
type: note
title: "cover letter"
---

Dear Googler,

I would like to join the Student Researcher programme from December 2026 to April 2027, remotely from Bengaluru, ahead of finishing my B.Tech in Electrical and Electronics Engineering (with a Data Science minor, MAHE x Johns Hopkins) in July 2027. I want to work on one of two problems where I already have measured results: faster LLM inference, or reliable causal estimation when a regime is hidden.

Inference. Tandem Transformers shows that a small drafter attending to a large model's states can speed up speculative decoding, but its drafter still emits one token per forward pass. In SGLang I contributed P-EAGLE parallel drafting, a fused Triton kernel that builds all K draft inputs in one launch (1.6-3.2x faster than the PyTorch reference). In vLLM's v1 scheduler I implemented sub-chunk prefill preemption that cut P99 time-to-first-token by 21% (991 to 779 ms; pull request open), and in Microsoft's Vidur simulator I modelled disaggregated prefill/decode scheduling with KV-transfer cost. I would like to test a tandem drafter that predicts K tokens in a single pass, and measure how much acceptance it gives up against the draft passes it saves, as a function of K and batch size. A 12-16 week plan is written down.

Causal inference. My first-author manuscript, now under review, studies treatment effects when a latent Markov regime confounds both treatment and outcome. I found that a regime inferred by an HMM can make the usual reliability check pass when it should not ("phantom causal resolution"), derived exact bias laws, and built a regime-aware double-ML estimator whose predicted bias matched a 4,900-run experiment within 2%. What the manuscript leaves open is identifying the regime itself. Interventional causal representation learning looks like the right tool, and I would like to test it.

I have been an undergraduate research assistant at MIT Manipal since June 2025, and in 2024-25 at MAHE's Directorate General of International Relations, where I analysed satellite imagery for a policy white paper. I also check my own work: I invalidated one of my own results, a 1.59 Sharpe ratio, with a label-shuffle test. Beyond that manuscript, I co-authored a Scientific Reports paper (2026) on an emotion-adaptive biofeedback system and have a first-author paper accepted at IEEE VTC 2026. I also build and run production systems: Employed, a live index of job postings, and a hospital voice agent whose first response I cut from about 4 seconds to under 800 ms. So I can build the infrastructure an experiment needs.

I would be glad to send either one-page plan. Thank you for considering my application.

Sincerely,
Pulkit Kumar
+91 90030 37804
pulkit.talks@gmail.com
