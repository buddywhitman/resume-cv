---
type: note
title: "company and team research"
---

# Mistral AI: Applied AI Engineer, ML Infrastructure / DevOps - EMEA (Paris)

Prepared 2026-12-06. Nothing sent. Apply on Mistral's Ashby listing for job c0e139b92e. Company facts: see `../e17728bd07/research.md` (Series D, €3B, above €21B).

## Role
Customer-facing: onboard customers onto Mistral's products, guide deployment and integration, ensure the production setup from the low-level GPU stack up to infrastructure, back end and front end; deploy AI applications from consumer products to industrial use cases; work with researchers on the most complex customer projects (deployment, scaling, open-source contributions for inference and fine-tuning); pre-sales calls. Requirements: 2+ years in a DevOps or SRE role; AI products in production; Python; Docker and Kubernetes; CI/CD; cloud (AWS, Azure, GCP) and on-premises; infrastructure as code (Terraform or Ansible); strong communication. Paris, on-site.

## Fit (career-kb only)
- Operating AI in production: voice agent on self-hosted LiveKit and SIP (4 GB host, Redis call caps, host networking, models baked into images; 4 s to under 800 ms; the May 2026 outage post-mortem); Docker Compose production for a 616K-posting index on a self-hosted bare-metal server.
- Kubernetes and scale: PDF OCR and translation pipeline with HPA autoscaling (1-10 workers), 50TB+ of output on GCS; AWS ECS/Fargate for MAHE fest platforms at 10x burst and 99.99% uptime.
- CI/CD: parallel DAG (1,957 unit tests in 25 s, Postgres integration, cached Playwright E2E, secret scan), self-hosted runner deploys.
- Open source: FlowPrefill in vLLM (the scheduler), Triton kernel in SGLang: the "inference and fine-tuning open-source codebases" line.
- Cloud credentials: AWS Cloud Solutions Architect Professional Certificate (Coursera).

## Gaps, state plainly
- **Years:** the posting asks 2+ years in a DevOps or SRE role. No job is titled DevOps or SRE; the operations work is as a founder, CTO and forward-deployed engineer (about 2.4 years in total). Say so.
- Terraform and Ansible: none on file (Terraform is "unverified" in the skills taxonomy). Azure: none.
- No on-premises or GPU-cluster operations; no customer-facing pre-sales calls on file.
- Paris on-site: needs relocation and a visa; graduation July 2027.

## people_todo
- LinkedIn: "Mistral AI Applied AI engineer Paris", "Mistral AI ML infrastructure customer". Engineer first (referral), then hiring manager. No name is public for this team in the sources searched. Do not guess.

## Named contacts (public sources, 2026-12-08; verify name, title and team on LinkedIn before sending)
- **Julien Denize**: Mistral engineer; GitHub juliendenize; maintains mistral-common and mistral-inference. Source: github.com/juliendenize
- **Nicolò Lucchesi**: led Mistral Large 4 support in vLLM with the Mistral Inference team (vLLM day-0 post, Oct 2026); employer to verify. Source: vllm.ai/blog/2026-10-29-mistral-large-4
- **Nicolas Faurie**: Mistral engineer, mistral.ai address published on commits to mistralai/client-python (SSE and streaming fixes, Jul 2026). Source: github.com/mistralai/client-python/commits
