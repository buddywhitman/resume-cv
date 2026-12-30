---
type: note
title: "outreach more hosts 2026 11 25"
---

# Google Student Researcher 2027: more hosts (2026-11-25)
Nothing here has been sent. Netrapalli said his group has no slots, so these are different groups. Sources: Google Research India team page (research.google/teams/india-research-lab), each person's own homepage or Google Research profile, and Shanmugam's CV (owner upload). The team page can be out of date: Shenoy's own site now says Google DeepMind India; Nagaraj's profile still says Google AI.

## Read before sending anything that names the AISTATS paper
Shanmugam's CV lists him as AISTATS meta-reviewer (area chair) 2020-21 and a NeurIPS senior area chair. The paper is under double-blind review. If he sits on the AISTATS 2027 committee, a first-author mail that describes the submission could break the anonymity rule and hurt the paper. I therefore removed the venue name and the title from every draft and from the CV ("first-author manuscript under review"). Check the AISTATS 2027 author instructions on contacting committee members before you send the Shanmugam mail; if in doubt, send it after the notification date.

## Send order (one person per day)
0. Netrapalli, reply below (attach both PDFs).
1. Shanmugam (a different group; he co-mentors pre-doctoral researchers: Shreyas Havaldar 2022-24 is on his CV).
2. Shenoy (best fit for the inference work).
3. Nagaraj (theory, closest to the causal paper).
4. Gulshan, only after you confirm the Earth observation team sits in India (the programme needs India location).

## 0. Reply to Praneeth Netrapalli (same thread)
Attach: `Pulkit_Kumar_CV_Research.pdf` and `Pulkit_Kumar_One-Page-Note_Parallel-Tandem-Drafters.pdf`.
Subject: Re: (same thread)
Hi Dr Netrapalli,

Thank you for the quick reply. My CV and a one-page note on parallel tandem drafters are attached. Understood about slots. If a colleague in Machine Learning and Optimization, or elsewhere in Google India research, has a project in efficient inference or causal estimation that could use a remote student from December to April, I would be grateful for a pointer. Either way, thank you for reading.

Best,
Pulkit Kumar
(about 75 words)

## 1. Karthikeyan Shanmugam, karthikeyanvs@google.com (address printed on his own CV)
Subject: Identifying the latent regime
Dear Dr Shanmugam,

Your AISTATS 2024 oral with Varici, Acarturk and Tajer on identifiability and achievability for causal representation learning treats latent causal variables as something to identify. I study the estimation side when the latent is a Markov regime that confounds treatment and outcome: an HMM-inferred regime can pass the usual reliability check when it should not. In a first-author manuscript I derive exact bias laws and a regime-aware double-ML estimator; the closed form matched a 4,900-run experiment within 2%.

What it leaves open is identifying the regime itself, which looks like a place for interventional CRL. I have applied to the Student Researcher 2027 programme (India, remote, December to April). Could I send a one-page note on that?

Pulkit Kumar
(about 125 words)
Keep the "leaves open" sentence only if you agree it is a real gap; I proposed that framing.
Follow-up, day 5 (40 words): Dear Dr Shanmugam, a short follow-up: every number in the estimator's evaluation is regenerated from result files in CI, so the reliability check is reproducible end to end. The one-page note on identifying the regime is ready if it would help.

## 2. Pradeep Shenoy (Google DeepMind India; efficient and elastic foundation models). Address: LinkedIn, or the one on his paper headers (none on his site)
Subject: Routing and serving tail latency
Dear Dr Shenoy,

Your ICLR 2026 paper on universal model routing for efficient LLM inference decides which model answers each query. In a serving stack the tail also depends on what the scheduler does with the routed mix, which is the layer I work on: my vLLM v1 scheduler change cut P99 time-to-first-token 21% (991 to 779 ms; pull request open), and I modelled disaggregated prefill/decode in Microsoft's Vidur.

I have applied to the Student Researcher 2027 programme (India, remote, December to April). Could I send a one-page note on making routing latency-aware under queueing, and could you tell me whether your group takes students this cycle?

Pulkit Kumar
(about 115 words)
Follow-up, day 5 (38 words): Dear Dr Shenoy, one more data point: a SGLang kernel I wrote builds all K speculative draft inputs in one launch (1.6-3.2x over the PyTorch reference). The routing note is ready whenever useful.

## 3. Dheeraj Nagaraj (Machine Learning and Optimization; theoretical ML, applied probability). Address: LinkedIn
Subject: Markov regimes and estimation error
Dear Dr Nagaraj,

Your work on sampling and regression under non-standard dependence (low-temperature exponential random graph models, covariate-dependent noise) is close to a question I have studied empirically: when a persistent latent Markov state confounds treatment and outcome, how does error in the inferred state turn into causal-estimation error? I am first author on a manuscript with exact bias laws and an estimator that stays Neyman-orthogonal for any posterior; the closed form matched a 4,900-run experiment within 2%.

I cannot yet give finite-sample rates when the chain mixes slowly. I have applied to the Student Researcher 2027 programme (India, remote, December to April). Could I send a one-page note on that question?
Pulkit Kumar
(about 125 words)
Confirm "cannot yet give finite-sample rates for slow mixing" is true of your paper before sending; I proposed it as the honest open end.

## 4. Varun Gulshan (leads Earth observation science; methane point sources from EMIT, Satellite Sunroof). Only if his team is in India. Address: LinkedIn
Subject: Satellite imagery, student researcher
Dear Dr Gulshan,

Your team's work on detecting methane point sources from EMIT hyperspectral radiance is geoscience where validation against ground truth decides whether a model is trusted. As a research assistant I analysed Sentinel and PlanetScope imagery with TorchGeo, PostGIS and YOLOv8 for a think tank's coastal-infrastructure white paper. That was applied work, not research-grade, and I would rather say so now. I also co-authored a Scientific Reports paper validating physiological sensing against reference instruments.

I have applied to the Student Researcher 2027 programme (India, remote, December to April). Does your team take students, and may I send a one-page CV?
Pulkit Kumar
(about 110 words)

## Names only (no draft)
- Aditya Kusupati: elastic inference (MatFormer, Matryoshka); sits in Jain's organisation, so wait for Netrapalli's reply to land.
- Narayan Hegde (Health team lead): the biofeedback paper fits, but I found no verifiable recent work of his, so no draft.
- Aravindan Raghuveer (advertising sciences) and Milind Tambe (multi-agent systems for social impact): weak fit.
