---
type: note
title: "research"
---

# Sarvam AI · Infrastructure Engineer (Bengaluru) · research (2026-11-16)

Eligibility: stretch (in-office in Bengaluru from May 2027; remote before that). Posting asks 2–5 years. Sibling packets: DevOps Engineer (`b7008a2e7a`, 3+ years, same contacts), Strategic Deployment Engineer (`2a0afc5cf3`, Delhi, 3–6 years; not prepared).

## Company
- Series B: $234M first close of a $300M round at a $1.5B post-money valuation (June 2026); reported complete in August 2026 with Nvidia among backers. Funds go to training and inference infrastructure, research and engineering hiring, enterprise and government deployments. https://www.sarvam.ai/announcing-series-b · https://pulse2.com/sarvam-raises-234-million-in-first-close-of-300-million-series-b-at-1-5-billion-valuation/amp/
  (Lead investor is reported inconsistently: HCLTech, or Nvidia/Accel, or Bessemer. Do not name one in messages.)
- Selected by MeitY (April 2025) to build India's sovereign foundation model; open-sourced Sarvam 30B and Sarvam 105B on 6 March 2026.
- Pay: not stated. Startup gate passes on Series B.

## What this team runs
Infrastructure behind voice agents, coding agents, coworker agents, dubbing, the API platform, and the real-time voice/WebRTC layer. The role: deployments, provisioning, access, incidents,
cost; automate it away (pipeline jobs, Terraform modules, bots, small Kubernetes operators, AI agents that triage alerts with a human approving risky actions); on-call.

## KB items that map (the posting's own tests)
1. "Built infrastructure outside a ticket … can show the code": proj-homelab.01 (two-node SLURM + OpenMPI with CUDA-aware MPI), proj-homelab.02 (35B MoE served locally), exp-guaq.41 (self-hosted production host, self-hosted CI runner).
2. "Spotted a repeated manual task and built something that removed it": exp-guaq.42 (10 cron-driven Bash watchdogs that email on change of state, nightly backups with boot-time catch-up), exp-guaq.43 (traced a days-long fresh-data drop to deploys restarting the scraper mid-run; split it into its own worker), exp-guaq.06 (drift detection feeding an audited auto-repair loop).
3. Real-time voice infrastructure: exp-fettle.12 (replaced Vapi + Twilio with self-hosted LiveKit SFU, SIP bridge and Asterisk on an Indian SIP trunk), exp-fettle.20 (~4 s → under 800 ms first response).

## Gaps
- Terraform appears in 15 packets' gap lists and is not in the KB: the cheapest proof is putting one existing deployment under Terraform. Kubernetes is evidenced but not at cluster-operator level.
- Years: 2–5 asked; the page leads with what was built, not tenure.

## People (company ~Series B: team lead first, then an engineer, founder only if the work maps to a public priority)
people_todo: LinkedIn people search: company "Sarvam AI", location Bengaluru, keywords "infrastructure" OR "SRE" OR "platform" OR "DevOps" (find the infra lead).
people_todo: LinkedIn people search: company "Sarvam AI", school "Manipal Institute of Technology".
Existing owner folder: `personal/ai/sarvam/` (older material from the owner).
