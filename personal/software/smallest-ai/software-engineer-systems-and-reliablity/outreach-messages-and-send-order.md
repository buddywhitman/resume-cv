---
type: note
title: "outreach messages and send order"
---

# Outreach · Smallest AI · Software Engineer - Systems and Reliability (`70fd055624`)
Nothing here has been sent. Availability line: "I graduate in July 2027, can work remotely now and from the office from May."
Send order: 1) co-founder (Sudarshan Kamath), 2) the SRE/infra engineer from people_todo (day 2+), 3) Akshat Mandloi only if no reply by day 5.

## 1. Sudarshan Kamath (co-founder) · LinkedIn note (<= 280)
Your post on Lightning's memory-bound latency matches what I fought on hospital voice calls: I took a self-hosted LiveKit agent from ~4 s to under 800 ms first response and led its outage post-mortem. Applying for Systems & Reliability. Can I send 3 lines on it?
(count: about 270)

## 1. Sudarshan Kamath · email
Subject: Voice reliability at Smallest.ai
Body: Your note on why GPUs struggle with single-stream speech inference described the same bottleneck I hit running voice for hospitals: latency lives in the call path, not the model. I took a self-hosted LiveKit + SIP agent from ~4 s to under 800 ms first response on a 4 GB host, and led the May outage post-mortem (UDP port proxy crash, DNS override, models downloaded at runtime; CPU down 30%). I also wrote per-call Redis TTL locks that ended stalled-campaign deadlocks. I am applying for Software Engineer - Systems and Reliability. I graduate in July 2027, can work remotely now and from the office from May. Could I send a short write-up of the post-mortem?
(about 112 words)

## 1. Follow-up (day 5, <= 50 words)
Adding one fact: the post-mortem's fix was baking models into images and host networking, which cut CPU 30% and stabilized a 4 GB host. Happy to share the one-page write-up if useful for the reliability work.

## 2. SRE / infra engineer (name from people_todo) · LinkedIn note
Hi <first name>, I run voice agents on self-hosted LiveKit (first response ~4 s to under 800 ms) and wrote crash-safe Redis call-concurrency locks. Applying for Systems & Reliability; could I ask what on-call looks like for the GPU inference services?

## 2. Follow-up (day 5)
One new fact: I led a production outage post-mortem (CPU down 30%). Would a 15-minute chat work, or a pointer to who owns reliability?

## 3. Akshat Mandloi · short note
Hi Akshat, I build real-time voice backends (LiveKit, SIP, Redis concurrency) and applied for Systems & Reliability. One question: which failure hurts customers most today, call drops or latency tails?

## Notes to the named contacts, 2026-12-08 (DRAFT, nothing sent; each <=280 characters)

**Sudarshan Kamath** (268 characters)
Hi Sudarshan, I run production on bare-metal Linux and led a May 2026 outage post-mortem (host networking, baked models, CPU down 30%). Applying to Systems and Reliability at Smallest. Bengaluru in-office from May 2027, remote before. Where does reliability hurt most?

**Akshat Mandloi** (260 characters)
Hi Akshat, Smallest's low-latency TTS on Tenstorrent and NVIDIA is the kind of system I want to keep up. I run a voice agent and a bare-metal stack with rollbacks. Applying to Systems and Reliability. Bengaluru from May 2027, remote before. Who owns that hire?
