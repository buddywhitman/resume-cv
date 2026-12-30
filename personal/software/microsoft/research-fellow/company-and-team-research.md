---
type: note
title: "company and team research"
---

# Microsoft CoreAI · FoSSE · Research Fellow (Bangalore)
Job 200049575 (Eightfold 1970393556972317). Posted 18 Aug 2026, updated 10 Nov 2026, "applications considered on an ongoing basis".
Apply: https://apply.careers.microsoft.com/careers/job/1970393556972317?domain=microsoft.com

## How this application works (different from a normal job)
- CV through the portal **plus at least one letter of recommendation, emailed by the letter writer** to fosse-hiring@microsoft.com. The letter decides this application more than any cold email: line it up first.
- RF is a fixed-term 1-2 year role, Bangalore, co-located with Microsoft Research India. Qualification: a **completed** bachelor's or master's in CS or a related discipline. You finish your B.Tech (EEE, data-science minor) in July 2027, so apply now for a start after graduation and say so in the cover note. The gate reads it as a stretch only because it took "spend 1-2 years with us" as an experience requirement (misread; harmless).
- Two tracks (from the posting): **PL** (programming languages, compilers) and **RL** (LLM post-training: RLHF, instruction tuning, alignment, evaluation) applied to software engineering.

## The team
- FoSSE (Future of Scalable Software Engineering): began in Microsoft Research, moved to CoreAI in 2025, still works closely with MSR India. Goal: AI-enabled modernisation of very large codebases (code migration, translation, static analysis) with AI and formal methods. Engineering postings for the same team: build agents for codebases such as Windows and Azure, combine static analysis with LLMs, verify agent changes with analysis and tests.
- Researchers publicly tied to it: **Aseem Rastogi** (Senior Principal Researcher; described himself at ICSE 2025 as working in FoSSE; language design, verification, F*) and **Akash Lal** (Partner Researcher, MSR India; PL, verification, AI-assisted SE). Their joint paper: "LLM Assistance for Memory Safety" (ICSE 2025, with Nausheen Mohammed, Rahul Sharma, Subhajit Roy): LLMs plus lightweight static analysis to port C to Checked C, whole-program transformation broken into analysis-guided steps.
- Adjacent at MSR India (not confirmed as FoSSE): **Aditya Kanade, Nagarajan Natarajan** and colleagues, "Code Researcher: deep research agent for large systems code and commit history" (arXiv 2506.11060, 2025), patches for Linux-kernel crashes.

## Which track (recommendation: RL track, unless you can back the PL track better)
- **RL track fits on evaluation and LLM systems**: your strongest research evidence is measuring when a confident estimate is wrong (4,900-run validation; label-shuffle null test), plus inference engines (vLLM scheduler, SGLang speculative decoding, Vidur) that rollouts and evaluation run on. Gap: career-kb holds no post-training (RLHF/GRPO) work. Your LinkedIn says you "delivered multiple successful async VeRL/miles GRPO rollouts" for clients; career-kb has no record of it. If that is real, send me the model, task, reward and scale and it goes into the CV: it would make the RL track the clear choice.
- **PL track evidence is thinner**: parsers (zero-copy FIX parser, Verilog FIX parser FSM), a type-chain change in PyLegend (mypy --strict), AST-derived deploy manifest and AST regression tests, RTL from microarchitecture specs, a RISC-V core. No compilers course or PL research on file.
- Either way, the CV leads with contributions to large real codebases (vLLM, SGLang), which is the setting FoSSE works in.

## Letter of recommendation (decide this week)
Candidates on file in career-kb (your call; ask the one who knows your research best first):
1. **Dr C. R. Srinivasan** (School of EEE, MIT Manipal): your Scientific Reports co-author and biomedical research supervisor since 2024.
2. The faculty member who supervises the causal-inference paper (career-kb does not name them; the submission is anonymised). A letter on that work speaks to research ability most directly.
3. Dr Amrita Jash (geospatial work, 2024-25) or Dr Kanthi M (holographic interface, ECE), as a second letter.
Give each writer: the posting link, the FoSSE CV, two lines on which track you are applying for and why, and the address fosse-hiring@microsoft.com with the subject "Letter of recommendation for Pulkit Kumar, Research Fellow (job 200049575)".

## Fit (career-kb ids)
oss.01, oss.02, oss.03 (DSpark fix), PyLegend PR (dossiers/open-source.md #6), res-or-dml.01-.03, proj-market-os.01, exp-guaq (AST deploy manifest, CI DAG), exp-dcpr.05 (AST regression tests), proj-hft.02/.03, proj-risc-v.01, exp-coreel.01.

## Gaps (do not claim)
No compilers, static-analysis research, formal verification (F*, Lean, Verus) or post-training on file. A CS degree is not on file either (EEE with data-science minor: "related discipline").
