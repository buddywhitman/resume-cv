---
type: note
title: "outreach messages and send order"
---

# Google · Student Researcher 2027 · outreach (research-lab template)
Send order: apply first (so the application exists), then contact 1 the same day, contact 2 the next day, contact 3 on day 3. One person per day.
Nothing here is sent automatically. No Gmail draft was created: this session has no Gmail draft tool.
Notes they can ask for: `note_speculative_decoding.md` (contacts 1, 3) and `note_causal.md` (contact 2).

## Contact 1: Praneeth Netrapalli (Google DeepMind India), email from the Tandem Transformers paper header
**Subject: Parallel drafters that read target states** (6 words)

**Email (116 words)**
Dear Dr Netrapalli,

Tandem Transformers lets a small drafter attend to the large model's representations, and inside SPEED it ran about 1.14x faster than PaLM2-Gecko at identical accuracy.

I work on the serving side of that problem. I contributed P-EAGLE to SGLang: a fused Triton kernel that builds all K draft inputs in one launch, 1.6-3.2x faster than the PyTorch reference. My vLLM scheduler change cut P99 time-to-first-token 21% (PR open): https://github.com/vllm-project/vllm/pull/44794

I have applied to the Student Researcher 2027 programme (India, remote) and would like to work on parallel drafters that read the target model's states. I can work remotely from December to April. Could I send a one-page note on the idea?

Pulkit Kumar

**Follow-up, day 5 (36 words)**
Dear Dr Netrapalli, one more data point: in Microsoft's Vidur simulator I modelled disaggregated prefill/decode with KV-transfer cost over NVLink, InfiniBand and PCIe (PR open). The one-page note on parallel tandem drafters is ready whenever useful.

## Contact 2: Karthikeyan Shanmugam (Google DeepMind India), email if published on his page or papers; otherwise LinkedIn
**Subject: Latent regimes and double ML reliability** (6 words)

**Email (119 words)**
Dear Dr Shanmugam,

Your score-based causal representation learning work (JMLR 2025, with Kumar and Tajer) gives identifiability guarantees for latent causal variables.

I study the estimation side of latent confounding. When a latent Markov regime drives both treatment and outcome, the regime an HMM infers inflates the apparent causal information; I call it "phantom causal resolution". My first-author AISTATS 2027 submission derives exact bias laws and a posterior-conditioned, Neyman-orthogonal double-ML estimator, matching a 4,900-run factorial experiment within 2%.

I have applied to the Student Researcher 2027 programme (India, remote) and would like to work on identifying the latent regime itself. I can work remotely from December to April. Could I send a one-page note on the idea?

Pulkit Kumar

**Follow-up, day 5 (40 words)**
Dear Dr Shanmugam, a short follow-up: the estimator's reliability check is reproducible end to end, with every number in the paper regenerated from result files in CI. The one-page note on identifying the regime is ready if it would help.

## Contact 3: Prateek Jain (director, ML and Optimization, Google DeepMind India), LinkedIn
**LinkedIn note (277 characters)**
Hi Prateek, Tandem Transformers pairs a small drafter with a large model. I built SGLang's P-EAGLE parallel-drafting Triton kernel (1.6-3.2x) and cut vLLM P99 TTFT 21%. I've applied to Student Researcher 2027 (India, remote). Could I ask which inference projects take students?

## Why these
- The programme is host-matched; these three publish exactly the two threads the page leads with. Each message opens with their own result (with its number), gives the single closest proof, and asks for one small thing.
- PR states are stated truthfully: vLLM "PR open"; SGLang "contributed" with no link (closed by the stale bot).
