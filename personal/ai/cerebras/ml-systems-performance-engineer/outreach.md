---
type: note
title: "outreach"
---

# Cerebras · ML Systems Performance Engineer · outreach
Send order: contact 2 (team engineer, once found) → contact 3 (alumni) → contact 1 (site lead). One person per day, apply through the referral if one is offered, otherwise apply the day after the first note.
Nothing here is sent automatically. Links: vLLM PR https://github.com/vllm-project/vllm/pull/44794 · engine https://github.com/buddywhitman/hft-engine

## Contact 2: engineer on the inference performance team (name from `people_todo`)
**LinkedIn note (276 characters)**
Hi <first name>, your team split prefill and decode across systems for 5x throughput. I modelled the same split (KV-transfer cost over NVLink/IB/PCIe) in Microsoft's Vidur simulator, and cut vLLM P99 TTFT 21%. Applying for ML Systems Performance Engineer in BLR. Could I ask you 2 questions?

**Email / InMail** · Subject: Prefill/decode disaggregation, modelled in Vidur
Hi <first name>,

Cerebras's disaggregated inference result (5x throughput with prefill and decode on separate systems) is the problem I have been modelling. In Microsoft's Vidur simulator I added a disaggregated prefill/decode scheduler that prices KV transfer over NVLink, InfiniBand and PCIe, plus DeepSeek-V3 and Mixtral MoE models (PR open).

On real hardware, my vLLM scheduler change preempts prefill at sub-chunk boundaries and cut P99 time-to-first-token from 991 to 779 ms: https://github.com/vllm-project/vllm/pull/44794

I am applying for ML Systems Performance Engineer in Bengaluru. I graduate in July 2027, can work remotely now and from the office from May. Would you be open to a 15-minute call, or to referring me if the work looks relevant?

Pulkit Kumar

**Follow-up, day 5 (41 words)**
Hi <first name>, one more data point in case it helps: the Vidur work also surfaced a predictor bug in its MoE path, which I fixed in the same PR. Happy to walk through the model in 15 minutes whenever suits you.

## Contact 3: MIT Manipal alumnus at Cerebras (name from `people_todo`)
**LinkedIn note (268 characters)**
Hi <first name>, fellow MIT Manipal (EEE, 2027). I work on LLM inference performance: a vLLM scheduler change that cut P99 TTFT 21%, and prefill/decode modelling in Microsoft's Vidur. I'm applying to Cerebras's performance team in BLR. Could I ask how the team hires?

## Contact 1: Lakshmi Ramachandran, India Head of Engineering and Country Lead
**Email** · Subject: Inference performance engineer for the Bengaluru team
Dear Ms Ramachandran,

You are growing the Bengaluru site while Cerebras scales inference for OpenAI. I work on exactly that layer: I modelled disaggregated prefill/decode and MoE serving in Microsoft's Vidur simulator, and my vLLM scheduler change cut P99 time-to-first-token 21% (991 → 779 ms): https://github.com/vllm-project/vllm/pull/44794

I have applied for ML Systems Performance Engineer. I am a final-year EEE student at MIT Manipal (graduating July 2027), available remotely now and in the office from May.

Could you point me to the person who leads inference performance in Bengaluru?

Pulkit Kumar · +91 90030 37804

**Follow-up, day 5 (33 words)**
Dear Ms Ramachandran, a short follow-up on my note about the inference performance role. If someone else on the Bengaluru team is the right person, I would be grateful for a name.

## Why these messages are built this way
- First sentence is about their work, with a number they will recognise; the second is the one proof that maps to it, with a link they can open in ten seconds.
- The timing constraint (remote now, office from May, graduating July 2027) is stated once, plainly, so nobody discovers it at the offer stage.
- "PR open" is said because none of these PRs is merged; an interviewer will check.
