---
type: note
title: "private markets"
---

# Private markets: VC, PE, family offices, corporate development

Sources: knowledge base (VC and PE: associates and analysts use it, partner decides, COO or platform head signs, judged on portfolio monitoring and deal sourcing; private investors do not need long history for alerts and sourcing; check coverage of a fund's portfolio before selling), vendor landscape (Standard Metrics benchmarks headcount from opt-in data; Hunt Club and Synaptic sell talent signals). Story ids P1 onward.

Rule: coverage is the employers Employed reads. Every portfolio view states how many names matched and how each was matched. Thin history is said in words, never shown as a collapse.

## The roles

### 1. VC associate or analyst (sourcing)

- **Judged on:** qualified deals brought to partners.
- **Pain:** sourcing tools show funding rounds after the fact; hiring is the earliest public sign of momentum.

| Id | Story | Done when |
| --- | --- | --- |
| P1 | As an associate, I want private companies ranked by same-store hiring momentum in my thesis, so that I meet them before the round. | Deal screener filtered by thesis keywords, stage, region. |
| P2 | As an associate, I want companies betting hardest on a theme (scale and focus), so that the thesis memo names the leaders. | Thesis map, ranked list below five points. |

### 2. Partner

| Id | Story | Done when |
| --- | --- | --- |
| P3 | As a partner, I want what changed at my portfolio this week (surges, freezes, new teams, new cities), so that board prep starts from facts. | Portfolio board opens on "changes this week". |
| P4 | As a partner, I want a target compared with its peers on hiring size, momentum, seniority and focus, so that diligence questions are sharp. | Peer benchmark with suggested peers. |

### 3. Platform or talent head

| Id | Story | Done when |
| --- | --- | --- |
| P5 | As platform head, I want which portfolio companies are hiring which functions, so that talent support goes where it is needed. | Portfolio board: functions and cities per company. |
| P6 | As platform head, I want competitors hiring the same skills as each portfolio company, so that founders know who they compete with for talent. | Threat radar: overlap. |

### 4. PE deal team and operating partner

| Id | Story | Done when |
| --- | --- | --- |
| P7 | As a PE deal team, I want a target's hiring mix (functions, seniority, locations, offshoring) over the window, so that commercial diligence tests the management plan. | Company view: mix, lifecycle, geography. |
| P8 | As an operating partner, I want portfolio companies' hiring benchmarked against peers, so that value-creation plans set hiring targets. | Peer benchmark per portfolio company. |

### 5. Family office, LP, corporate development, venture debt

| Id | Story | Done when |
| --- | --- | --- |
| P9 | As corporate development, I want companies newly hiring for our core technology, so that build, buy or partner decisions see entrants early. | Threat radar new entrants. |
| P10 | As a venture-debt credit analyst, I want hiring freezes and cuts at borrowers, so that covenant reviews start early. | Watch with decline alerts. |
| P11 | As an LP, I want a fund's portfolio hiring trend, so that monitoring is not only quarterly letters. | Portfolio board for a pasted list. |
| P12 | As an HR-tech investor, I want which applicant-tracking systems employers use and switch, so that market share claims have evidence. | Vendor share (caveat: our coverage, not the market). |

## How they buy

Analyst trial, partner decision, COO or platform head signs; compliance rarely blocks but asks about provenance. Coverage check first: paste the portfolio and show how many matched.

## Flows

| Flow | Role | Screens | Stories |
| --- | --- | --- | --- |
| Monday portfolio review | Partner | Portfolio board (changes first) → company → Peer benchmark | P3, P4 |
| Thesis sourcing | Associate | Thesis map → Deal screener → Watch | P1, P2 |
| Talent support | Platform head | Portfolio functions → Threat radar overlap | P5, P6 |
| Diligence | PE deal team | Company view → Peer benchmark → Export | P7, P8 |
| Market entrants | Corp dev | Threat radar → News | P9 |
| Credit watch | Venture debt | Watchlist → alerts | P10 |

## Gaps

| Need | Today | Build |
| --- | --- | --- |
| Changes first (P3) | Totals first; "90-day same-store -83.7%" read as a collapse | Change list on top; growth tiles hidden until the window is covered |
| Peer input (P4) | Duplicate text in the field broke the run | Forgiving match; suggestions shown first |
| Thesis map (P2) | Scatter with one dot | List under five points (done in PR #691) |
| News default | Empty until typed | Opens on first portfolio name (done in PR #691) |
