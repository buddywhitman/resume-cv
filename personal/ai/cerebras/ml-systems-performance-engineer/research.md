---
type: note
title: "research"
---

# Cerebras · ML Systems Performance Engineer (Bengaluru) · research
Checked 2026-11-14. Sources are linked; anything not sourced is marked as inference.

## Company
- **Stage:** public. Listed on Nasdaq in May 2026 (IPO raised about $5.5B); before that a $1.1B Series G (Sep 2025) and $1B at a $23B valuation (Feb 2026).
  Sources: https://dealroom.co/news/128936-cerebras-raises-5-55b-in-biggest-us-ipo-of-2026/ , https://thenextweb.com/news/cerebras-ipo-3-5-billion-updated-prospectus
- **Demand driver:** multi-year OpenAI agreement for 750 MW of wafer-scale systems (in the posting itself).
- **India:** Bengaluru engineering centre opened Aug 2022; CEO said at Davos (Jan 2026) the site would "increase substantially" this year.
  Sources: https://www.cerebras.ai/press-release/cerebras-systems-accelerates-global-growth-with-new-india-office , https://telecomtalk.info/?p=1003688
- **Pay:** the posting states none. An aggregator copy lists ₹45-75 L for this title (unverified, treat as an estimate): https://www.foundit.in/job/ml-systems-performance-engineer-cerebras-systems-bengaluru-bangalore-56382302
- **Eligibility:** stretch. The posting asks for 3+ years in computer architecture / CPU-GPU performance / kernel optimisation / HPC, and is in-office with no start date.
  The application and outreach must say plainly: remote now, in the Bengaluru office from May 2027, full-time from July 2027.

## What the team ships (and what it maps to in the KB)
| Their work | Evidence | Your matching proof | KB bullet |
|---|---|---|---|
| Disaggregated inference: prefill and decode separated across systems, 5x throughput in early results (Oct 2026) | https://runtimewire.com/article/cerebras-disaggregated-inference-throughput | A disaggregated prefill/decode scheduler in Microsoft's Vidur simulator, modelling KV-transfer cost over NVLink, InfiniBand and PCIe (PR #80, open) | oss.04 |
| Trillion-parameter MoE (Kimi K2.6) at ~981 tokens/s using custom kernels plus speculative decoding (May 2026) | https://www.cerebras.ai/blog/cerebras-kimi-k2-Enterprise | DeepSeek-V3 / Mixtral MoE performance models in Vidur; P-EAGLE parallel speculative drafting for SGLang as a fused Triton kernel, 1.6-3.2x faster than the PyTorch reference | oss.04, oss.02 |
| "Build performance models (kernel-level, end-to-end)"; "experience working on CPU/GPU simulators" (posting) | applications/1a2b8b178b/jd.md | Vidur is exactly a serving-performance simulator; the work found and fixed a predictor bug there | oss.04 |
| "Debug and understand runtime performance on the system and cluster" (posting) | jd.md | vLLM FlowPrefill: sub-chunk prefill preemption, P99 TTFT 991 → 779 ms, starvation bound found during benchmarking (PR #44794, open) | oss.01 |
| "Strong background in computer architecture"; "comfort with C++ and Python" (posting) | jd.md | C++20 matching engine at 27 ns p99 measured with RDTSC and perf counters; single-cycle RV32I core in Verilog; EEE degree | proj-hft.01, proj-risc-v.01 |

## Gaps to expect questions on
- Years of experience: the posting says 3+. Answer with the open PRs and measured numbers, not with titles.
- "Kernel micro code and compiler algorithms" on the WSE: no compiler work in the KB. Do not claim it; say the closest work is the Triton kernel and the scheduler.
- None of the three inference PRs is merged (vLLM #44794 and Vidur #80 open; the SGLang PR was closed by the stale bot). Write "contributed" / "PR open" and link.

## People (company size: 500+ and public → engineer on the exact team first, then the site lead, then the recruiter)
1. **Lakshmi Ramachandran**, India Head of Engineering and Country Lead (named in the 2022 press release; an org-chart site still lists the role, undated).
   Decision power: high for Bengaluru headcount. Reply odds: low to medium. Use for a short note that asks to be pointed to the inference performance lead.
   Sources: https://www.cerebras.ai/press-release/cerebras-systems-accelerates-global-growth-with-new-india-office , https://theorg.com/org/cerebras-systems/org-chart/lakshmi-ramachandran
2. **An engineer on the inference performance team in Bengaluru** (best first contact; a referral gives them a reason to reply). Not identifiable from public web search.
   → `people_todo`: in the signed-in browser, LinkedIn people search `Cerebras` + location Bengaluru + keywords `performance` / `kernel` / `inference`; keep name, title and profile URL only, at most 5 profiles.
3. **MIT Manipal alumni at Cerebras** → `people_todo`: LinkedIn people search `Cerebras` + school `Manipal Institute of Technology`.
Authors of Cerebras's inference posts and NeurIPS 2025 papers are the route to a named researcher: https://www.cerebras.ai/blog/cerebras-at-neurips-2025-nine-papers-from-pretraining-to-inference (not read yet).

## Red flags
- The same title has been posted for a long time on aggregators (one copy is about two years old): a standing requisition, so a referral matters more than the form.
