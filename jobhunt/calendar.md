---
type: note
title: "calendar"
---

# Fixed-date programmes (research fellowships, pre-doc, student researcher)

These open once a year on set dates and are the owner's first priority among research roles. The scout reads this file on every run:
anything with a deadline inside 21 days goes at the top of its report; on the 1st and 15th of a month it re-checks each official page
(one web fetch each) and updates the dates here through a pull request.

| Programme | Status on 2026-11-14 | Dates | Eligibility notes | Official page |
|---|---|---|---|---|
| Google Student Researcher 2027 (India, remote eligible; one application covers Google Research, DeepMind, Cloud) | **Open. In the queue as `2adc290756`** | Apply before **4 Dec 2026**; reviewed on a rolling basis, so earlier is better | Minimum: enrolled in a Bachelor's/Master's/PhD programme; experience in one area of CS. Returning to the programme afterwards is preferred, not required | https://www.google.com/about/careers/applications/jobs/results/125423735539671750-student-researcher/ |
| Microsoft Research India, Research Fellow | Not open yet | 2026 cycle: opened 7 Jan, closed 15 Feb, interviews March to May. Expect the 2027 cycle on similar dates (an inference from past cycles, not an announcement) | 2026 cycle required a degree finishing by that summer, which fits a July 2027 graduation | https://www.microsoft.com/en-us/research/academic-program/research-fellows-program-at-microsoft-research-india/ |
| Google Pre-Doctoral Researcher (Bengaluru, 24-month role) | No 2027 posting found; the last Bengaluru listing closed Aug 2025 | Unknown. Check Google Careers for "Pre-Doctoral Researcher" | Graduate role, so a July 2027 start fits | https://www.google.com/about/careers/applications/jobs/results/?q=pre-doctoral%20researcher |
| IBM Research India (research software engineer, interns) | Not checked: the careers site needs the browser | — | — | https://research.ibm.com/careers |
| Adobe Research India (research interns, associates) | Not checked | — | — | https://research.adobe.com/careers/ |

When one opens: `python jobhunt/tracker.py add --url <official url> --title … --company … --company_kind established`, then
`tracker.py set <id> tier=deep deadline=<date>` and run the deep routine for it the same day.

## Decisions pending that change application wording
- **AISTATS 2027** (first author): author-rebuttal round, borderline accept (owner, 2026-11-25). Find the notification date on the conference site and add it here. On accept or reject follow `career-kb/claims/ledger.yaml → aistats_venue.on_accept / on_reject` and re-tailor.
