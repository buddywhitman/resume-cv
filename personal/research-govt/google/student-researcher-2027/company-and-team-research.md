---
type: note
title: "company and team research"
---

# Google · Student Researcher 2027 (India, remote) · research (2026-11-15)

**Deadline: apply before 4 Dec 2026; reviewed on a rolling basis, so apply now.** Posting: https://www.google.com/about/careers/applications/jobs/results/125423735539671750-student-researcher
Eligibility verdict: ok (India-based, remote, established employer). Our own rule: internships must be remote and finish before May 2027, so ask for a Dec 2026/Jan 2027 → April 2027 engagement.

## How this programme actually selects
- One application puts you in the pool for Google DeepMind, Google Research, Google Cloud and others; **a host researcher picks the student** for a project. A researcher who already knows your name and work can ask for you. That is why outreach to likely hosts matters more here than the résumé screen.
- Preferred: enrolled and returning to the programme afterwards (you graduate July 2027: an engagement ending April 2027 fits); research experience and publications (you have 2 published papers, 1 accepted, 1 submitted).
- Format is flexible in duration, time commitment and on-site/remote (Google programme page, via search; the 2027 listing says remote, India).

## Risks to manage (owner)
1. **Degree field.** The minimum list names CS, Statistics, Applied Maths, Natural Sciences and similar; EEE is not listed. The Data Science minor (MAHE × Johns Hopkins) and the CS-heavy research carry it: keep the minor on line 2 of the résumé (done) and say "EEE with a minor in Data Science" in every form field.
2. **Transcript / CGPA (6.95).** If the form requires a transcript, it shows. Nothing to hide: the research record is the case. Do not upload a transcript where it is optional.
3. **Hours.** The form or recruiter may ask for weekly hours during your final semester. Not in career-kb: owner to decide (suggest stating full-time remote Dec-Jan and part-time Feb-Apr only if that is true).

## Likely hosts (Google DeepMind India, Bengaluru)
Google DeepMind India has about 75 researchers under Senior Director Manish Gupta; its Bengaluru teams are credited with much of the work behind Gemini Flash, and LLM efficiency (architecture, training, data, inference) is a stated theme.
Sources: https://yourstory.com/ai-story/five-years-of-research-in-seconds-google-deepminds-manish-gupta-scientific-innovation-ai · https://blog.google/intl/en-in/company-news/technology/research-bangalore-charting-new-ai-frontiers-alongside-the-research-ecosystem-in-india/

1. **Praneeth Netrapalli**, Google DeepMind India. Corresponding author of *Tandem Transformers for Inference Efficient LLMs* (ICML 2024; Aishwarya P S, Pranav Ajit Nair, Yashas Samaga, Toby Boyd, Sanjiv Kumar, Prateek Jain, Praneeth Netrapalli): a small autoregressive model attends to a large model's representations; inside speculative decoding (SPEED) the tandem is ~1.14x faster than PaLM2-Gecko at identical accuracy. https://arxiv.org/abs/2402.08644 . Work email is printed on the paper as the corresponding author (check the PDF header before using it).
2. **Prateek Jain**, Principal Scientist, director of Machine Learning and Optimization (Google DeepMind India). Co-author of Tandem Transformers; the pre-doctoral researcher in this group (Pranav Ajit Nair) lists quantization, speculative decoding and sparsification as the group's inference agenda, plus CDQuant (LLM quantization). https://pranavajitnair.github.io
3. **Karthikeyan Shanmugam**, Research Scientist, Machine Learning Foundations and Optimization, Google DeepMind India (since April 2022). Causal representation learning: score-based CRL with identifiability guarantees (JMLR 2025, with Abhishek Kumar and Ali Tajer); interventional CRL (AISTATS 2024); ROPES robot pose estimation via CRL (2025). https://research.google/people/karthikeyan-shanmugam/

## KB items that map (ids)
- To Netrapalli / Jain: oss.02 (P-EAGLE parallel drafting kernel in SGLang, 1.6-3.2x; PR closed by the stale bot: say "contributed", no link), oss.01 (vLLM FlowPrefill, P99 TTFT 991 → 779 ms, PR open #44794), oss.04 (Vidur disaggregated prefill/decode + MoE modelling, PR open).
- To Shanmugam: res-or-dml.01-.03 (AISTATS 2027 submission: latent Markov confounding, "phantom causal resolution", Neyman-orthogonal OR-DML; 4,900-run factorial within 2%).
- General research hygiene: proj-market-os.01 (label-shuffle null test invalidating own result), exp-guaq.17 (2,010-query benchmark with ablations).

## Plan (in order)
1. Owner applies today with `resume.pdf` and the answers in `answers_custom.json`.
2. Same day: email Netrapalli (outreach.md, contact 1). Next day: Shanmugam. Day 3: LinkedIn note to Jain.
3. If anyone replies "send the note": `note_speculative_decoding.md` / `note_causal.md` are ready (one page each).

people_todo: LinkedIn people search: company "Google DeepMind", location Bengaluru, school "Manipal Institute of Technology" (alumni note, only if a host contact goes unanswered by day 7).

## More Google India hosts (2026-11-25)
Pradeep Shenoy (DeepMind India, efficient foundation models, routing), Dheeraj Nagaraj (MLO, theoretical ML), Varun Gulshan (Earth observation science; India location unconfirmed). Drafts: `outreach-more-hosts-2026-11-25.md`. Sources: research.google/teams/india-research-lab, sites.google.com/site/pshenoyuw, research.google/people.
