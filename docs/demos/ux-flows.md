---
type: note
title: "ux flows"
---

# B2B workspaces: visual QA, user stories, screen flows

Source: frames of the four demo videos (13 Dec 2026), the product knowledge base (B2B personas) and the Employed design brief (3 Dec, intel findings I1 to I4).

## 1. What is wrong (seen on screen)

Shared by every page:
- No answer first. A page opens with a title, a paragraph, a form and a "Saved views" box; the data starts below the fold.
- Every card has equal weight: same border, same shadow, same heading size. Nothing says where to look.
- "Saved views", "Collapse all / Expand all" and filter chips repeat on every tab, in different places (brief I4).
- 14 to 16 sidebar items; "Tools" items (role explorer, geography, visa, news, data, settings) compete with the persona's own job.
- Tables run full width with a large gap between label and number.

Looks broken (fix before any demo):
- Peer benchmark: input reads "DatabricksDatabricks", then "No live roles found" and Retry. Recorder bug plus no forgiving match.
- Portfolio board: "90-day same-store -83.7%" reads as collapse; it is thin history. Hide the tile until the window is covered.
- Stated-sponsorship chart: cliff from 3% to 0.6% in the last two days, with no note. Check the data; annotate or cut the days.
- Thesis map: scatter with one dot. Show a ranked list below 5 companies.
- Curriculum check for an ECE syllabus: top missing skills are "customer service", "advanced excel". Default the function filter to the programme's field.
- News, Compare programmes: empty until the user types. Preselect from the portfolio, watchlist or saved programmes.
- Raw codes: "us", "uk", "BH", "AO" instead of country names.
- Phone segment: grey frame around the page (recorder bug, fixed in common.py).

## 2. User stories

| Persona (buyer) | Story | Success on screen |
| --- | --- | --- |
| Placement director | "Season starts. Which employers hire my graduates, and what are we not teaching?" | Named employers to call; three skills to add |
| Government analyst | "Which sectors grow in my region, and which employer do I approach?" | A ranked shortlist with evidence, exported |
| VC or PE associate | "What changed at my portfolio and its rivals this week?" | A change list, one click to the postings |
| Public-markets analyst | "Which names on my list moved, and can I trust it?" | Movers on my watchlist, with coverage stated |

## 3. Page anatomy (all tabs)

1. Title, then one sentence of finding in numbers ("196.8k entry-level roles; business leads at 19%").
2. One filter bar, sticky. Saved views is a menu in it. Collapse all goes into the same overflow menu.
3. Primary card: the answer (chart or ranked table), open, no border competition.
4. Supporting cards: collapsed by default, summary value visible in the header.
5. One primary action per page (lime): Add to outreach, Export shortlist, Watch.
6. "How this is measured" stays a footnote link.

Sidebar: persona items (max 6), then "Explore" collapsed (role explorer, geography, visa, news), then Data & API and Settings pinned at the bottom.

## 4. Screen-by-screen flows

Universities: Snapshot (finding + employers) → My programmes (upload syllabus, review) → Curriculum check (field-filtered gaps, "Add to plan") → Outreach (employers for those skills, Add) → Report (export).

Government: Region scorecard (default: chosen region) → Compare regions (peers preselected) → Foreign employers (prospects first, present second) → Cluster planner → Export shortlist.

Private markets: Portfolio board (changes this week first, totals second) → company row → Peer benchmark (peers prefilled) → Threat radar → Deal screener → Watch.

Public markets: Overview (my watchlist movers first, market index second) → Company → Compare → Movers → Data & API.

## 5. Defaults and demo data

Each demo seat needs, saved before recording: a region (gov), a programme with its field (edu), a five-company portfolio with peers and a thesis (vc), a watchlist of one sector (quant). No page may open on an empty picker.

## 6. Build order

1. Broken-looking states (section 1, second list).
2. Shared shell: filter bar, saved-views menu, sidebar grouping, card defaults, finding line.
3. Persona pages in flow order.
4. Re-record: scenes follow section 4, one story per video, no settings or montage padding.
