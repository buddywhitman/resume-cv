---
type: note
title: "outreach"
---

# Outreach playbook (referrals and direct notes)

Read by the `jobhunt-deep` routine before it writes `applications/<id>/outreach.md`. A worked example sits on the state
branch at `applications/1a2b8b178b/` (Cerebras, ML Systems Performance Engineer): `research.md`, `overrides.yaml`, `outreach.md`.

The goal of a first message is one reply, not a job. It earns that reply by showing, in under 15 seconds of reading,
that the sender already does the recipient's kind of work and has a number and a link to prove it.

## 1. Who to contact (decision power × odds of a reply)

| Company | First contact | Second | Third | Why |
|---|---|---|---|---|
| Under ~50 people (seed to Series A) | Founder or CTO | The engineer who owns the area | none | Founders hire directly and read cold notes that show real work. A referral adds little; the founder is the decision. |
| ~50 to 500 (Series B to D) | Engineering manager or tech lead of the exact team | One engineer on that team | Founder, only if the work maps to a public company priority | The team lead owns the requisition. Recruiters screen on years of experience, where this profile is weakest. |
| 500+ and public, GCCs | Engineer on the exact team (referral bonus is their reason to answer) | MIT Manipal alumnus at the company | Site lead or recruiter on the requisition | A referral moves the application past the résumé screen. Senior leaders rarely answer but will forward. |
| Research labs, pre-doc and fellowship calls | The researcher whose recent paper is closest | Their current pre-doc or PhD student | Programme manager | Fit to one researcher's agenda decides these. |

Rules of thumb:
- Prefer the person whose public work you can cite exactly: a paper, a merged PR, a talk, an engineering post. No citable work → weaker contact.
- Someone who posted about hiring for this role in the last 30 days beats anyone else.
- At most 3 people per company, one per day, never the same person on two channels in one week (`config.yaml → outreach`).
- Finding names: public sources first (papers, GitHub, company blog bylines, conference pages). When the team is not publicly
  identifiable, write `people_todo` lines in `research.md`; the browser routine runs those LinkedIn searches in the signed-in
  browser and records name, title and profile URL only.

## 2. Message shape

Every first message has exactly three parts, in this order:

1. **Their work** (one sentence): the specific thing they shipped or wrote, with a detail that shows it was read. Not a compliment.
2. **Your matching proof** (one or two sentences): the single closest item from section 4, with its number and a link.
3. **One small ask**: two questions, a 15-minute call, or a referral for the named role. Give the availability constraint here, once.

Limits: LinkedIn connection note ≤ 280 characters. Email subject ≤ 7 words and about their work, not about you.
Email body ≤ 120 words. Follow-up ≤ 50 words, sent once on day 5, adding one new fact. A second follow-up on day 12 only if the first note was opened or the role is still open; then stop.

Do not: open with "I hope this finds you well" or praise; summarise the whole résumé; attach a résumé to a first note;
ask "are you hiring?"; ask for a job; use the word "passionate"; claim a PR is merged when it is open or closed.

## 3. Availability and eligibility lines (use the one that applies, verbatim facts from `career-kb/answers.yaml`)
- Remote role: "I can start remotely right away."
- In-office role in India: "I graduate in July 2027, can work remotely now and from the office from May."
- In-office abroad with sponsorship stated: "I graduate in July 2027 and would need visa sponsorship; I can work remotely until then."
- Experience asked for is above 2 years: do not mention years. Lead with the measured result.

## 4. Proof library (pick one per message; numbers and status must match `career-kb/claims/ledger.yaml`)

| Their work is about | Lead with | Number | Link / status |
|---|---|---|---|
| LLM serving latency, schedulers, TTFT, preemption | vLLM FlowPrefill: sub-chunk prefill preemption in the v1 scheduler (oss.01) | P99 TTFT 991 → 779 ms (21%) | https://github.com/vllm-project/vllm/pull/44794 · PR open |
| Speculative decoding, draft models, GPU kernels | SGLang P-EAGLE: all K draft inputs in one fused Triton kernel (oss.02) | 1.6-3.2x faster than the PyTorch reference | PR closed by the stale bot: say "contributed", send no link unless it is reopened |
| Capacity planning, serving simulation, MoE, prefill/decode disaggregation | Microsoft Vidur: MoE models and a disaggregated prefill/decode scheduler (oss.04) | KV-transfer cost modelled over NVLink, InfiniBand, PCIe | microsoft/vidur PR #80 · open |
| Low-latency systems, C++, kernel bypass, trading infra | C++20 matching engine (proj-hft.01, .02) | 27 ns match p99, 57M ops/s; 8.3M FIX msg/s | https://github.com/buddywhitman/hft-engine |
| Voice agents, real-time audio, LiveKit, telephony | Hospital voice agent taken from managed prototype to self-hosted production (exp-fettle.20) | first response ~4 s → under 800 ms on a 4 GB host | describe; private repository, no link |
| Agents, MCP, tool use, developer platforms | Employed's remote MCP server and job index (exp-guaq) | 616K+ live postings, listed in 10+ agent marketplaces | https://jobs.guaqai.me |
| Data pipelines, OCR, document AI | Distributed OCR pipeline (exp-dcpr.01) | 50TB+ output, 6.5x throughput of the workflow it replaced | https://pypi.org/project/dist-gcs-pdf-processing/ |
| Forward-deployed work, customer deployments | WhatsApp agents over ERPs (exp-teachafy) and the hospital deployment | ~5,000 hours/week automated for 17+ institutions | describe; no link |
| Embedded, EV, CAN, BMS, vehicle integration | Solar race car ECU and electronics (exp-solarmobil.13) | STM32H7/FreeRTOS, 40+ CAN sensor drivers, 2 vehicle generations | IEEE VTC 2026 paper (first author); 2 patents |
| Control, optimisation, energy management research | IEEE VTC 2026: stochastic receding-horizon control for solar racing | first author | ORCID: https://orcid.org/0000-0003-4078-1780 |
| Causal inference, ML research | AISTATS 2027 submission on causal inference (res-or-dml) | under review: say "submitted" | no link until public |
| Founders (any) | Guaq AI as co-founder and CTO | $25K MRR on the B2B side in 11 months | https://jobs.guaqai.me |

If nothing in this table maps to the recipient's work, do not write to them.

## 5. Templates (fill from `research.md`; rewrite freely, keep the shape)

**Team engineer, LinkedIn note**
Hi <name>, <their specific work, one clause>. I <matching proof with number>. I'm applying for <role> at <company>. Could I ask you 2 questions about the team?

**Team lead or manager, email** · Subject: <their problem, 4-6 words>
Hi <name>,
<Their work or the team's public result, one sentence with a detail.>
<Proof 1 with number and link.> <Optional proof 2, one sentence.>
I am applying for <role>. <Availability line.> Would you be open to a 15-minute call, or to referring me if the work looks relevant?
<Name>

**Founder, email** · Subject: <what you would build for them, 4-6 words>
Hi <name>,
<What they said publicly they are building or struggling with, one sentence.>
I have shipped that kind of thing: <proof with number and link>. <One sentence on what you would do in the first month.>
<Availability line.> Worth 15 minutes?
<Name>

**Researcher, email** · Subject: <their paper's topic> + <your angle>
Dear Dr <name>,
<One sentence naming the paper and the specific result or limitation you want to build on.>
<Your closest work with its result.> <What you would extend, one sentence.>
I am applying to <programme>. Could I send a one-page note on the idea?
<Name>

**Alumnus, LinkedIn note**
Hi <name>, fellow MIT Manipal (EEE, 2027). <Proof with number.> I'm applying to <team> at <company>. Could I ask how the team hires?

## 6. Recording and follow-up
- The deep routine writes messages to `applications/<id>/outreach.md` and, when Gmail draft tools exist, creates drafts. Nothing is sent by a routine unless `config.yaml → outreach` says `send`.
- When you send one, tell the tracker: `python jobhunt/tracker.py set <id> outreach_sent=<date> outreach_to="<name>"`. The inbox routine drafts the day-5 follow-up and records replies (`outreach_reply`).
- The weekly review compares reply and interview rates for roles with and without outreach, by contact type. Change this playbook from that evidence.
