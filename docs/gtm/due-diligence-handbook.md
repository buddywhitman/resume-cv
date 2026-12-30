---
type: note
title: "due diligence handbook"
---

> Part of the GTM pack, issues #227 and #228. Index: [README](README.md). Written 2026-12-11. Follows the pack's rule: no number is typed by hand. Every figure is from the [metrics ledger](metrics-ledger-2026-12-09.md), a cited public source with the date it was read, or marked `[FOUNDER]` / `[TO VERIFY]`. Anything marked **judgment** is my estimate, not a sourced fact.

# Founder due-diligence handbook

One place to become expert in the market, the buyers and the investor conversation. It does not replace the existing files; it sits on top of them and says which one to open for what.

## 0. The honest position (read first, say it before an investor does)

| Strength (verifiable) | Weakness (an investor will find it) |
|---|---|
| 753,788 live postings from 14,129 employer boards, read from the employers' own career pages `[LEDGER 2026-12-09]` | 86 days of history; buyers of job-postings data expect 3 to 10 years (pricing-strategy.md) |
| Same-store series, first-seen not posted-on, sourced vs inferred never mixed (b2b-personas.md "Data principles") | No B2B reference customer and no paid B2B logo yet `[FOUNDER: confirm today]` |
| Four B2B workspaces live (education, government, investors, markets), an API, an MCP connector, datasets | Data rights open on about 15% of live postings (SmartRecruiters, 115,112 of 753,788) and a pending counsel view on Workday (ats-terms-review.md) |
| Evidence-graded, documented, tested: about 3,400 fast tests, ADRs, a compliance pack | Single self-hosted edge node; the 2026-11-05 outage; measured availability about 99.2%, below the 99.95% offered in drafts (pricing-strategy.md) |

Fix or disclose the right-hand column before the first serious meeting. Investors discount a weakness they discover far more than one you state.

## 1. The market, with sources

**Top-down context (use as colour, never as the sizing).** Market-research vendors put online recruitment at roughly USD 34 to 38 billion in 2025, with growth between about 5% and 12% a year depending on how each defines the market. Examples read 2026-12-11: [Mordor Intelligence](https://www.mordorintelligence.com/industry-reports/online-recruitment-market) (USD 33.6 bn in 2025, 11.6% CAGR 2026-2031), [Global Industry Analysts](https://marketresearch.com/Global-Industry-Analysts-v1039/Online-Recruitment-33869348) (USD 36.8 bn in 2024, 5.0% CAGR), a [GlobeNewswire / ResearchAndMarkets release](https://www.globenewswire.com/news-release/2025/05/29/3090080/28124/en/57-7-Bn-Online-Recruitment-Platform-Market-by-Functionality-Seniority-Level-Deployment-Model-Enterprises-Size-Industry-Global-Forecast-to-2030.html) (USD 57.7 bn for the broader "platform" definition). **Lesson: the spread is the definition, not the market.** Quote a range and name the definition. Employers, not job seekers, pay almost all of this money, which is why your B2C product is a distribution channel and the paid businesses are B2B.

**Closest listed comparable you can read in full.** Info Edge (Naukri) reported FY25 revenue from operations of about INR 2,849.5 crore, up 12.3% (see [StockAnalysis](https://stockanalysis.com/quote/nse/NAUKRI/revenue/), [YourStory](https://yourstory.com/2025/05/info-edge-q4-fy25-profit-revenue-income-99acres-naukri-jeevansathi)); the sources disagree on the recruitment-only split, so take it from Info Edge's FY25 annual report and exchange filings `[TO VERIFY]`. The "Naukri has 80% of India" claim circulates but is self-reported and unverified; do not repeat it.

**Closest private comparables (labour-market intelligence).** Revelio Labs raised a USD 15 m Series A in October 2022 led by Elephant Partners ([PR Newswire](https://prnewswire.com/news-releases/revelio-labs-secures-15-million-in-series-a-funding-301642388.html)); its customers include investors and hedge funds buying workforce signals as alternative data. Lightcast is the education and government incumbent (KKR-backed per [CB Insights](https://www.cbinsights.com/company/lightcast/financials)); public procurement records in pricing-evidence.md show real seat prices. Neither discloses revenue. **Use their prices and positioning, not their revenue, as your anchors.**

**Seed-valuation context.** [Carta, State of Seed 2025](https://carta.com/data/resources/state-of-seed-2025/) and its [Q3 2025 SaaS spotlight](https://carta.com/data/saas-industry-spotlight-Q3-2025) give US numbers only (median SaaS seed valuation USD 19.8 m in Q3 2025, USD 12.7 m outside the Bay Area and New York in Q1 2026). I found no sourced Indian SaaS pre-seed median; round-recommendation.md already says so. Do not quote Carta as an Indian benchmark.

### Bottom-up sizing (the only sizing that survives diligence)
Serviceable revenue = (number of reachable buyers per segment) x (price tier) x (realistic win rate). The prices are approved (pricing-strategy.md); the buyer counts are the gap.

| Segment | Price tier | Buyer count source (fill before the meeting) | Revenue at 1% / 5% / 10% penetration |
|---|---|---|---|
| Universities, research institutes | Research, USD 6-12k | AICTE, UGC and NIRF lists for India; one national list per expansion market `[TO VERIFY: counts]` | count x tier x 1/5/10% |
| Government workforce and economic development | Research | state IT and industry departments, IPAs, SEZ authorities `[TO VERIFY]` | same |
| Funds, family offices, VC/PE, banks | Team, USD 18-30k | SEBI-registered AIF/PMS lists, public fund directories (fund-contacts.md) `[TO VERIFY]` | same |
| Quant and multi-desk firms | Enterprise from USD 48k | alt-data buyer lists (Eagle Alpha / Neudata-type directories) `[TO VERIFY]` | same |
| B2C | INR 199 / 799 a month | users x conversion; 14 paid of 216 in October (6.5%, immature `[LEDGER 2026-10-15]`) | see section 5 |

Rule: the first page of a sizing slide is the table above with real counts; TAM numbers go on page two.

## 2. Know each buyer (one sheet per audience)

For each: who signs, what they fear, what proof closes, how long it takes, and what to read. Detail: [segment-pitches.md](segment-pitches.md), [outreach.md](outreach.md), [ddq-answer-bank.md](ddq-answer-bank.md).

| Audience | Who actually signs | What they are really buying | What kills the deal | Proof that closes | Typical cycle (**judgment**) |
|---|---|---|---|---|---|
| **Universities** (`edu`) | Placement head, dean, IQAC / accreditation coordinator | Evidence for NAAC / NIRF placement and curriculum files; "which skills to teach" | No history; "is this scraped data legal?"; no named programme fit | The Report tab (printable, evidence CSV); a curriculum-gap run on their own syllabus | 2-6 months; academic-year driven |
| **Government** (`gov`) | Secretary, IPA director, SEZ authority | Where employers are expanding; skills gaps for policy | Procurement rules, data-residency questions, no local reference | Region scorecard for their own state; a forwardable brief | 6-18 months; tenders |
| **Investors** (`vc`) | Partner or platform lead | Portfolio hiring vs competitors; deal sourcing | "Not a financial signal yet"; short history | Portfolio board on their own companies in the first meeting | 1-3 months for a pilot |
| **Markets** (`quant`) | Quant researcher, data buyer | Same-store hiring series as alt-data | History depth, point-in-time integrity, vendor due diligence | Datasets with as-of dates and a backtest (scripts/audits/hiring_backtest.py) | 3-9 months; long trials |
| **Employers** | Talent acquisition lead | Reach to eligible candidates; visibility of rivals' hiring | Unclear value vs LinkedIn / Naukri | A page of eligible-candidate demand for their roles | `[FOUNDER]` |
| **Job seekers** | Themselves | Only roles they can apply to, live | Stale rows, wrong eligibility | The feed on their own profile | minutes |

**Study plan, 30 days (about 1 hour a day).** Week 1, the product: use all four B2B workspaces as each persona and read [b2b-personas.md](b2b-personas.md). Week 2, the buyer: read the annual reports or public documents of three accounts per segment; for universities the NIRF and NAAC criteria; for funds their public portfolio pages (fund-contacts.md). Week 3, the money: [pricing-evidence.md](pricing-evidence.md), [financial-model.md](financial-model.md), [india-fundraising-and-structure.md](india-fundraising-and-structure.md). Week 4, rehearsal: answer section 4 aloud, then run 30 outreach conversations (round-recommendation.md says this is the single most valuable step).

**Books worth the time:** *Venture Deals* (Feld and Mendelson) for terms; *The Mom Test* (Fitzpatrick) for customer conversations; *Obviously Awesome* (Dunford) for positioning; *Crossing the Chasm* (Moore) for sequencing segments; *Predictable Revenue* (Ross) for outbound.

## 3. Expansion plan (sequence by evidence, not ambition)

Principle from docs/mission.md: completeness with accuracy, not volume. Expand where coverage is already proven and a buyer exists.

| Stage | Where | Gate to enter | Proof of readiness |
|---|---|---|---|
| 1. Now to +6 months | India first, then US and UK where ATS coverage is already deepest (workday_api 266,194, smartrecruiters_api 115,112 live postings `[LEDGER]`) | Three paid or committed B2B pilots; SmartRecruiters agreement and Workday opinion | Cohort table with 12+ weeks of history |
| 2. +6 to +18 months | GCC, Singapore, Australia, EU hubs (Dublin, Amsterdam, Berlin) | Coverage tier A/B for the country (coverage-and-cases-2026-10-16.md) and one anchor buyer in the country | A country coverage report buyers can audit |
| 3. +18 months on | Per-country government and university programmes; employer product | Data-licence terms for any restricted vendor; DPDP/GDPR posture closed (compliance/README.md) | Signed research-tier customers as references |

Expansion levers already in the product: the 176 location scopes with live postings, office-level geocoding (decision D12, #454), the public `/map` hubs (decision D11, #453). Each new country is a coverage-and-compliance project first, a sales project second.

## 4. Questions investors ask early, with answers to give

Honest answers; replace `[FOUNDER]` with the real figure on the day.

1. **What is it, in one sentence?** Live roles read from employers' own career pages, filtered to what each person is eligible for, with the same data sold as hiring intelligence to institutions.
2. **Why now?** Applicant-tracking systems expose structured boards; "ghost jobs" and stale listings are a visible job-seeker pain; alternative-data buyers want hiring signals. (Cite one current source for each on the day.)
3. **Why you?** 14,129 boards across 176 location scopes, deterministic tagging with documented evidence rules, liveness checks at the Apply click. Not an LLM crawling the web (mission.md).
4. **Who pays and how much?** B2B ladder approved 2026-11-16: Research USD 6-12k, Team USD 18-30k, Enterprise from USD 48k a year; B2C INR 199 / 799 a month. No B2B revenue yet `[FOUNDER: confirm]`.
5. **Traction?** 675 registered rows in the users table including staff and test accounts `[LEDGER 2026-12-09]`; paid count `[FOUNDER: from Dodo, not the users table]`. Never quote the October 6.5% as a rate.
6. **Retention and churn?** Not measurable yet; first cohort tables due. Say that.
7. **Is scraping legal / ToS-safe?** Public career pages, ATS terms under review, SmartRecruiters agreement pending, Workday counsel pending (ats-terms-review.md). robots and User-Agent claims are not fully backed by code yet (compliance/README.md); do not claim otherwise.
8. **Moat?** Coverage plus deterministic evidence rules plus history that compounds daily. History is a real moat only after 12+ months; today it is a weakness.
9. **Competition?** Naukri/LinkedIn/Indeed for seekers; Lightcast, Revelio, LinkUp for intelligence. Differentiate on eligibility accuracy and same-store method, not on size.
10. **Unit economics?** Infrastructure is small; margin per plan after provider fees `[FOUNDER: from billing export]`; B2B margin depends on data-licence cost.
11. **Reliability?** Say 99.2% measured over 30 days, a single node, an external probe and a managed host funded by this round (round-recommendation.md milestone 1).
12. **Team?** Two founders, no payroll, relative provides CA and legal. Plan independent counsel for the round.
13. **Use of funds and runway?** INR 1-1.5 crore funds 18 months for two founders plus two hires (round-recommendation.md table).
14. **Valuation?** Illustration only: INR 1.2 crore for 15% implies about INR 8 crore post-money; no sourced Indian benchmark exists, so let term sheets set it.
15. **Exit?** Strategic sale to a recruitment, HR-tech or data company (section 5 gives the numbers); independence only if B2B scales.
16. **Biggest risks?** B2B untested, data rights, single host, key-person load. State all four.

## 5. Returns across horizons (illustrative, **judgment**, not a forecast)

Assumes an investor puts in INR 1.2 crore for 15% (about INR 8 crore post-money, the round-recommendation illustration), and later rounds dilute them as shown. Probabilities are my estimate of a typical early-stage distribution; replace with your own and your investor's.

| Outcome | Year | Exit value | Dilution before exit | Investor ownership | Proceeds | Multiple | IRR | Probability (**judgment**) |
|---|---|---|---|---|---|---|---|---|
| Wind-down | 3 | 0 | none | 15% | 0 | 0x | -100% | 35% |
| Small sale or acqui-hire | 4 | INR 15 crore | one 20% round | 12.0% | INR 1.8 crore | 1.5x | 11% | 30% |
| Solid niche business | 6 | INR 60 crore | two 20% rounds | 9.6% | INR 5.8 crore | 4.8x | 30% | 22% |
| Strong independent company | 8 | INR 280 crore | 20%, 20%, 15% | 8.2% | INR 22.8 crore | 19.0x | 45% | 10% |
| Breakout | 10 | INR 1,350 crore | 20%, 20%, 15%, 10% | 7.3% | INR 99.1 crore | 82.6x | 55% | 3% |

Probability-weighted multiple on these inputs: about 5.9x, and about 65% chance of getting at least the money back. **The point of the table is the right-hand reading: a good outcome needs the revenue below, not enthusiasm.**

| Exit value | Revenue it implies at a multiple (**judgment**) | What that looks like |
|---|---|---|
| INR 60 crore | INR 12 crore ARR at 5x | about 67 B2B logos at the INR 18 lakh base price |
| INR 280 crore | INR 40 crore ARR at 7x | about 222 logos, or 100 logos plus a large B2C base |
| INR 1,350 crore | INR 150 crore ARR at 9x | about 830 logos at base price, so Enterprise pricing and data products have to carry it |

B2C reference points (INR 199 Pro, INR 799 Ultimate, 80/20 mix): 1,000 paying users is about INR 0.38 crore ARR, 5,000 is about INR 1.9 crore, 20,000 is about INR 7.7 crore. **B2C alone does not reach the exits above; B2B and data do.** Milestones for your own plan: 12 months (three pilots, one paid), 36 months (the first outcome that is more than a wind-down), 6 years (the solid niche business row).

## 6. What to close before the diligence meeting
1. Move off the single node to a managed host with backups and a restore test; start an external uptime probe.
2. Get the SmartRecruiters agreement signed or exclude it from every coverage claim; get the Workday opinion.
3. Decide the User-Agent / robots posture and make the code match what the site says.
4. Produce the first monthly revenue, burn and cohort table from the billing provider.
5. Run 30 B2B conversations; get one letter of intent.
6. Independent counsel for the round and the DDQ; DPIIT recognition; GST decision with the CA.
7. Regenerate the ledger (`scraper/scripts/audits/metrics_ledger.py`) the day before; no deck number older than that.

## 7. Where each document fits
decks: [seed-deck.md](decks/seed-deck.md), [buyer-deck.md](decks/buyer-deck.md); round and terms: [round-recommendation.md](round-recommendation.md), [india-fundraising-and-structure.md](india-fundraising-and-structure.md); investors: [investor-targets.md](investor-targets.md), [fund-contacts.md](fund-contacts.md), [comparables-and-deck-lessons.md](comparables-and-deck-lessons.md); data room: [data-room.md](data-room.md); numbers: [financial-model.md](financial-model.md), the ledgers; selling: [segment-pitches.md](segment-pitches.md), [pricing-strategy.md](pricing-strategy.md), [outreach.md](outreach.md).
