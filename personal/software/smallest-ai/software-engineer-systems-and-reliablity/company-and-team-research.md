---
type: note
title: "company and team research"
---

# Smallest AI · Software Engineer - Systems and Reliability (Bengaluru) · `70fd055624`

## Company
- Series A, $13M led by Seligman Ventures (Sierra Ventures, 3one4 Capital); total about $21M. https://india.entrepreneur.com/business-news/smallest-ai-raises-usd-13-mn-in-series-a-funding-led-by-seligman-ventures
- Founders named in coverage: Sudarshan Kamath, Akshat Mandloi (co-founders). Bengaluru; the posting is in-office there. Small team, so the founder is the decision maker (outreach.md section 1).
- Ships: Lightning (TTS, about 100 ms streaming), Hydra speech-to-speech, voice agents; runs TTS inference on Tenstorrent as well as NVIDIA (their own paper, arXiv 2604.03279, and blog "Rewriting TTS Inference Economics"). Numbers are the company's own claims.
- Series A post: https://smallest.ai/blog/series-a-funding-13m-next-generation-voice-ai
- Pay: not stated in the posting. Estimate only: no source read.
- Red flags: none found; role age not checked.

## Stretch note
Posting is in-office Bengaluru. Say: "remote now, in the office from May 2027, graduating July 2027". No years of experience asked for in the text the gate read.

## Three matches in the KB (bullet ids)
1. Real-time voice in production: hospital voice agent on self-hosted LiveKit + SIP, first response ~4 s to under 800 ms (exp-fettle.20, .22).
2. Reliability and incidents: led the May 2026 outage post-mortem, CPU down 30% (exp-fettle.14); crash-safe per-call Redis TTL locks that ended stalled-campaign deadlocks (exp-fettle.13, .23).
3. Ship safely: CI/CD DAG with staging and rollback copies, 2,690 tests (exp-guaq.13, exp-guaq.01).

## Real gaps (not on the page)
GPU inference serving for TTS/ASR in production, Terraform, Temporal, ClickHouse, RabbitMQ, Go, formal SLO and on-call rotation experience. vLLM scheduler work (oss.01) is the nearest GPU-serving proof.

## people_todo (browser routine)
- LinkedIn people search: company "Smallest.ai", location Bengaluru, keywords "SRE" OR "infrastructure" OR "backend", school "Manipal": record name, title, profile URL only.
- Founders: Sudarshan Kamath (CEO) and Akshat Mandloi: confirm titles and profile URLs before sending.

## Named contacts (public sources, 2026-12-08; verify name, title and team on LinkedIn before sending)
- **Sudarshan Kamath**: co-founder and CEO of Smallest AI (Series A coverage, 2026). Source: smallest.ai/blog/series-a-funding-13m-next-generation-voice-ai
- **Akshat Mandloi**: co-founder of Smallest AI. Source: same Series A coverage
