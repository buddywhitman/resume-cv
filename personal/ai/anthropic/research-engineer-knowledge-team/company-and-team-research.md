---
type: note
title: "company and team research"
---

# Anthropic: Research Engineer, Knowledge Team

Prepared 2026-12-06. Nothing sent. Apply: https://job-boards.greenhouse.io/anthropic/jobs/4017331008

## Role
Redesign how Claude interacts with external data sources: new information-architecture strategies, fine-tuning and reinforcement learning to teach models to use them, hard knowledge-base eval sets, and agentic search. Wants a very experienced Python programmer, ML research experience, and experience building software on LLMs; strong candidates also have retrieval systems (search, RAG, indexing, ranking) and agentic systems. Location: remote-friendly with travel, offices in San Francisco, Seattle and New York. Anthropic sponsors visas "for most roles and candidates, not all". Years of experience tie to the internal job level (not stated). Listed pay $350,000 to $850,000.

## Fit (career-kb only)
- Retrieval, ranking and indexing at scale: Employed's in-process feed engine over ~540K rows (feed 2.2 s to 0.1 s, search 9 s to 0.04 s), eligibility-filtered ranking, and a 616K-posting verified index.
- Agent surface: MCP server with OAuth 2.1 plus npm CLI used from Claude and ChatGPT and 10+ agent marketplaces; a streaming-drain contribution to the Anthropic Python SDK (#1649).
- Evaluation: query evaluation suite sped 1,364x with PRD precision 0.60 to 1.00; reproducible research pipelines with generated numbers checked in CI; RAG over legal and zoning documents with LangChain citing exact document and page (92% page-level; see ledger `dcpr_rag_accuracy_conflict`).
- Research: first-authored a causal-inference paper that is under review (say only "under review"; name no venue, no reviewer feedback, no repo link).

## Gaps, state plainly
- Post-training: the owner confirmed on 2026-12-06 that the VeRL/miles GRPO rollout work is real (async rollouts on synthetic and semi-synthetic data, Guaq AI consulting; ledger `linkedin_post_training_claim`, now stretch). No model, task, reward, scale or repo is on file: the line is safe only in the ledger's wording, and an interview will ask for those details. This is now a strength for the role's RL line, not a gap; supervised fine-tuning is still not on file.
- "Very experienced Python programmer" at a research-lab level; this is a student profile with one summer-length gap to a typical hire; the role level is unknown.
- US relocation and a visa are needed; graduation July 2027. Owner decision.

## people_todo
- LinkedIn: "Anthropic Knowledge team research engineer", "Anthropic retrieval engineer". Engineer first (referral), then hiring manager. Do not guess names.

## Named contacts searched 2026-12-06
No name found for Anthropic Knowledge team (no engineer or manager named in any public source; the postings and team pages carry no names). Use the LinkedIn search strings above; do not guess names.

## Named contacts (public sources, 2026-12-08; verify name, title and team on LinkedIn before sending)
- **Daniel Ford**: researched and wrote Anthropic's Contextual Retrieval post (Sep 2024); co-credited on the multi-agent research system post. Source: anthropic.com/engineering/contextual-retrieval
- **Jeremy Hadfield**: credited on Anthropic's multi-agent research system engineering post (2025); team match unconfirmed. Source: anthropic.com/engineering/multi-agent-research-system
- **Barry Zhang**: credited on the multi-agent research system post and Anthropic's agent-building writing; team match unconfirmed. Source: anthropic.com/engineering/multi-agent-research-system
