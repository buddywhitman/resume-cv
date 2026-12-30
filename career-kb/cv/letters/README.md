---
type: note
title: "README"
---

# Reusable letters of recommendation

Three finished letters for the writers to sign, with no application-specific wording: use them for corporate roles, pre-doctoral fellowships and MS-by-research applications.

| File | Writer | What it covers |
|---|---|---|
| `Pulkit_Kumar_LoR_Minor-Thesis-Guide.docx` | the faculty guide of the data-science minor thesis, who is also a co-author of the paper | the causal-inference thesis and paper: first authorship, the 4,900-run experiment, four Indian cities, honest reporting |
| `Pulkit_Kumar_LoR_Faculty-Mentor.docx` | the faculty mentor since 2023 | four-year record: solar race team, IEEE VTC 2026, Scientific Reports 2026, patents, student council, hackathon, CTO |
| `Pulkit_Kumar_LoR_SolarMobil-Faculty-Advisor.docx` | the Team SolarMobil faculty advisor, co-author of the IEEE VTC 2026 paper | Junior Member to Electronics Head in 19 months, ECU and BMS engineering, 4 km telemetry, the strategy MPC and the paper, 2 provisional patents, 8 ESVC awards, sponsorships |

Rebuild after editing the text: `python3 career-kb/cv/letters/make_letters.py` (needs `python-docx`). A4, one page each, 4 cm top margin for a letterhead, signature space. No writer name, title or date: the letterhead and signature supply them.

## Rules (same as the rest of career-kb)
- Facts only from career-kb. The paper is "under peer review at a machine-learning conference": no venue name (double-blind; owner decision 2026-11-25), no reviewer information, no repository link, never "accepted" while the review is open.
- No personal observation of the writer was invented. The writer cuts anything they cannot stand behind and may add what only they know.
- Two lines go stale and need an edit when they change: the paper's status (the thesis-guide letter, paragraph 1, and the mentor letter, paragraph 2; the advisor letter has no paper-status line but names the IEEE VTC paper as accepted, which is true) and "graduates in July 2027" (last paragraph of both).
- Per application the writer only needs the recipient's submission route; the letter itself stays the same. For Microsoft FoSSE (job 200049575) the writer emails it to fosse-hiring@microsoft.com with the subject "Letter of recommendation for Pulkit Kumar, Research Fellow (job 200049575)".
