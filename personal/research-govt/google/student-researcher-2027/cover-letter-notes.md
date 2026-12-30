---
type: note
title: "cover letter notes"
---

# Cover letter notes: Google Student Researcher 2027 (`2adc290756`)

The packet had no cover letter before; `cover-letter.txt` is the one to paste or upload. It is about 400 words and every claim is in `career-kb` (ledger status in brackets).

## What I compared
The old letter (it passed the résumé screen, then a personal rejection with no interview) and the 2026 Student Researcher résumé (`personal/software/google/Pulkit_Kumar_student_researcher_2026.pdf`). I cannot know why the rejection came; these are the differences I think are most likely to matter, in order.

1. **The old résumé contradicts the profile Google shows its reviewers.** The Google Careers profile lists Teachafy Labs, ML Engineer, Jul-Dec 2025 (the screenshot) and the LinkedIn export matches. The 2026 résumé printed Fettle as "Jan 2025 - Present", Symbionic Apr-Jul 2025 (profile: Apr-Jun), CoreEL May-Jul 2024 (profile: Apr-Jun), SolarMobil "Jan 2024 - Present" (profile: Sep 2023 - Aug 2026), "8th of 13K+ teams" (profile: finalist, top 30 of 13K+), and gave Teachafy a RAG system on "250TB+" of PDFs (profile: the OCR pipeline is Teachafy's, 50TB+; the RAG is DCPR's). A reviewer who opens both sees six mismatches. The KB and all packets now use the profile's dates and attribution.
2. **Claims a reviewer can check and not find.** "vLLM (contributor), AITER (contributor)": the AITER work exists only as a PR on your own fork (not upstream), and no vLLM link or number was given. The new letter and résumé give the numbers (P99 TTFT 991 to 779 ms, 1.6-3.2x kernel) and the PR status ("pull request open").
3. **The pitch was far from the hosts' work.** The old letter spent most of its length on wearable signals (ESP32, ECG, EDA, emotion CNN at 71.2%) and proposed Matryoshka and tandem ideas for physiological time series, a leap from a team that works on LLM inference efficiency and causal representation learning. The new letter leads with the two threads those researchers publish on, and the project asked for is a one-step extension of work you have already done (a single-pass tandem drafter; identifying the latent regime).
4. **The strongest evidence was last or missing.** The vLLM scheduler result and the first-author AISTATS theory result are your most research-like proof; the old letter mentioned vLLM only in its last paragraph, without a number, and did not mention AISTATS at all.
5. **Length and tone.** The old letter was ~600 words of dense metrics. This one is ~400, one claim per sentence.

## Choices you may want to change
- Availability line: Dec 2026 - Apr 2027, remote (matches your rule: internships end before May 2027). Weekly hours are not stated: that is still your decision (`answers_custom.json` HOLD).
- Email: the form uses pulkit.talks@gmail.com (handoff rule). The old letter printed the university address.
- Not used on purpose: the 30-participant claim (the published biofeedback paper is a single-participant feasibility study), any PINN wording (the profile says "physics-informed LSTM digital twin"), "Q1" and the 71.2%/0.62 BPM figures (accurate but off-topic for these hosts).
- Honest limits: the SGLang pull request was closed by a stale bot ("contributed", no link, as in the outreach); the vLLM one is open; AISTATS is "under review".
