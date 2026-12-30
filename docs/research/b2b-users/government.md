---
type: note
title: "government"
---

# Government, economic development and skills bodies: users, stories, flows

Sources: knowledge base (government row: policy and investment analysts use it; Managing Director or Secretary decides; buying through tender or GeM; judged on investment committed and jobs created; 12 to 24 months to buy), WIOA local-plan rules, UK LSIP guidance (compliance.md). Story ids G1 onward.

Rule: Employed reports what employers post. It is not official employment statistics and says so next to every figure. Inferred headquarters ("foreign, inferred") are always labelled apart from sourced ones.

## The roles

### 1. Investment promotion agency: MD or CEO, sector desk, investor facilitation

State or national agencies (state investment boards, Invest India-type bodies, US state economic development offices, embassies' trade and investment teams).

- **Judged on:** investment committed, jobs announced and created, number of investor leads.
- **Pain:** prospect lists come from news and consultants; cannot tell which foreign firms already hire in the region or in peer regions; talent evidence for pitches is generic.
- **Priorities:** prospects that are already hiring next door, a talent pitch with numbers, early signs that an investor is expanding.

| Id | Story | Done when |
| --- | --- | --- |
| G1 | As a sector desk analyst, I want foreign employers hiring in peer regions but not ours, in our target sectors, so that our outreach list is firms already expanding nearby. | Foreign employers: prospects tab, filtered by sector, peer regions chosen, inferred vs sourced HQ labelled. |
| G2 | As investor facilitation, I want to know when an investor that committed to our state starts (or stops) hiring here, so that aftercare calls happen at the right time. | Watch employers: weekly new roles in our region, alert on start or stop. |
| G3 | As the MD, I want a talent pitch for one sector: open roles, experienced share, entry pipeline, top employers, compared with competing regions, so that pitch decks carry numbers. | Region scorecard and Compare regions, exported as one page. |
| G4 | As an embassy trade team, I want home-country firms hiring in the host country, so that we support those already investing. | Foreign employers filtered by headquarters country. |

### 2. Skills mission, labour department, workforce board

State skill missions, national skill councils, US WIOA local workforce boards (their local plan must analyse existing and emerging in-demand sectors and occupations and the skills employers need, and name data sources), UK Employer Representative Bodies writing Local Skills Improvement Plans.

- **Judged on:** people trained and placed, plan approval, employer engagement.
- **Pain:** official statistics lag by a year or more; in-demand occupation lists are reviewed annually by hand; employer surveys have low response.
- **Priorities:** current in-demand occupations and skills by locality, cited sources, a plan appendix.

| Id | Story | Done when |
| --- | --- | --- |
| G5 | As a workforce board analyst, I want in-demand occupations and their skills for our local area, with trend and a source line, so that the local plan's analysis section is current. | Region scorecard (function mix, top skills), Demand forecast, exported with "source: employers' own postings, as of date". |
| G6 | As a skills mission director, I want districts or cities ranked for a skill cluster, so that training centres go where hiring is. | Cluster planner with weights; within-country cities. |
| G7 | As an LSIP lead, I want employers hiring each skill locally, so that employer engagement starts with active hirers. | Employers by skill in region, export. |
| G8 | As a labour department, I want stated visa sponsorship by occupation and region, so that shortage claims have evidence. | Visa and labour, stated only, by country and function. |

### 3. Industrial parks, SEZ authorities, city and regional planners

| Id | Story | Done when |
| --- | --- | --- |
| G9 | As an SEZ authority, I want which sectors grow in comparable zones and which employers drive it, so that we target tenants. | Compare regions with sector mix and growth. |
| G10 | As a city planner, I want where hiring concentrates within the metro (city-level geography), so that transport and housing plans follow jobs. | Geography by city, appeared and disappeared locations. |

### 4. Policy researchers, central banks, think tanks

| Id | Story | Done when |
| --- | --- | --- |
| G11 | As a policy researcher, I want an entry-level hiring index and its method, so that I can cite a timely indicator. | Same-store index with method page and Parquet panel. |
| G12 | As a researcher, I want bulk panels by day, country and function, so that I can run my own models. | Data and API: company_daily, market_breakdown panels. |

## How government buys

Through tender or GeM in India; through procurement frameworks elsewhere. 12 to 24 months. Finance and audit can block. A free report or pilot builds the track record. What signers check: a named method, data provenance, no personal data, local hosting questions, ability to cite.

## Flows

| Flow | Role | Screens | Stories |
| --- | --- | --- | --- |
| Prospect list | Investment desk | Foreign employers (prospects first) → Compare regions → Export | G1, G4, G9 |
| Talent pitch | MD | Region scorecard → Compare regions → Print | G3 |
| Aftercare watch | Facilitation | Watchlist of committed investors → alerts | G2 |
| Local plan appendix | Workforce board | Region scorecard → Demand forecast → Skills → Export with sources | G5, G7 |
| Training centre siting | Skills mission | Cluster planner (cities) → Geography | G6, G10 |
| Shortage evidence | Labour department | Visa and labour | G8 |
| Research | Think tank | Data and API | G11, G12 |

## Gaps

| Need | Today | Build |
| --- | --- | --- |
| Aftercare alerts (G2) | Watchlists and event alerts exist for markets | Region-scoped watch for gov seats |
| Source line on every export (G5) | Methods notes | Footer on CSV and print: source, as-of, coverage |
| District level (G6) | Country and city | District mapping where postings name it (India first) |
| Region default | Scorecard opens on United States for an Indian state seat | Seat's home region saved and opened |
