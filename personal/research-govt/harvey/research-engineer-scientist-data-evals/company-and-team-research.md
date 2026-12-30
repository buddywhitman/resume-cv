---
type: note
title: "company and team research"
---

# Harvey · Research Engineer / Scientist, Data & Evals · research (2026-11-14)

## Company
- Stage: late stage. $550M at a $15.5B valuation (co-led by Diffusion and Lightspeed), announced 9 Sep 2026: https://www.harvey.ai/blog/harvey-raises-dollar550m-at-a-dollar155b-valuation-to-help-legal-teams-own-their-intelligence · earlier $200M at $11B (GIC, Sequoia), Mar 2026.
- India: Bengaluru office (engineering, sales, operations) announced Jul 2025: https://www.barandbench.com/law-firms/corporate/harvey-ai-announces-opening-of-bengaluru-office . Bengaluru listings found are in-office and one says no visa sponsorship.
- Pay: the posting states $230,000 - $450,000 USD.

## What the team ships
- Legal Agent Benchmark (LAB), open-sourced 6 May 2026: 1,200+ agent tasks across 24 practice areas, graded by 75,000+ expert-written rubric criteria: https://www.harvey.ai/blog/introducing-harveys-legal-agent-benchmark
- Post-training: an open-weight fine-tune with Baseten that matched frontier models on LAB; GLM-5.1 post-trained with Applied Compute (grader, harness, full-parameter RL); Harvey Tenet, its first post-trained open-weight model: https://harvey.ai/blog/post-training-update-harvey-tenet
- Verifier design write-up with LangChain: https://www.langchain.com/blog/designing-efficient-verifiers-for-legal-agents
- This role: synthetic data pipelines, evals and verifiers calibrated against expert judgment, LAB maintenance, data provenance and contamination safeguards.

## KB items that map
1. proj-market-os.01 / .03: invalidated my own 1.59-Sharpe result with a label-shuffle null test (67% retained under random labels), then encoded research hygiene as 84 executable assertions ("understanding when a metric can mislead").
2. exp-guaq.17 / .19: an evaluation benchmark of 2,010 auto-generated corpus-grounded queries with ablations; evaluation suite made 1,364x faster ("synthetic data, LLM evaluations").
3. res-or-dml.02 / .03: 4,900-run factorial experiment within 2% of the closed-form law; numbers in the paper checked against result files in CI ("statistical reasoning, experimental design").
Also: exp-dcpr.05 (release benchmarks that caught a regression), exp-guaq.08 (auditable labels across 600K rows), exp-guaq.28 (vision-model YES/NO verifier).

## Gaps and red flags
- The pay band and "multiple levels" point at experienced hires; the page has no LLM post-training, no rubric work with domain experts and no legal data. This is a reach on seniority even though the eligibility rules pass it.
- "Remote" on the posting may mean remote within the US/UK. Ask in the first message rather than discover it at offer stage.
- Sibling role 49c270f8ea (Reinforcement Learning) asks for hands-on SFT and RL post-training of LLMs. The KB has no evidence for that ("Reinforcement Learning" is listed without evidence). Not prepared in depth; owner's call.

## People
1. Niko Grupen, Head of Applied Research (title from Harvey's blog metadata). Author of LAB and both post-training write-ups. Cite: LAB's 75,000+ rubric criteria. No self-published work email found.
2. Spencer Poff, Harvey, co-author of "Post-Training Open Legal Agents With Baseten" (role not confirmed publicly). Cite: the open-weight fine-tune matching frontier on LAB.
people_todo: LinkedIn people search: company "Harvey", keywords "evals" OR "research engineer" OR "applied research"; confirm Spencer Poff's team.
people_todo: LinkedIn people search: company "Harvey", school "Manipal Institute of Technology".
