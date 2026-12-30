---
type: note
title: "employed deck numbers"
---

# Employed by Guaq AI: numbers for the fundraising deck

Pulled 2026-10-26 from the live Employed API, PostHog, the repo and public market sources.
Every number has a source and a grade: **V** (measured today), **D** (arithmetic on V), **A** (founder-reported),
**Ext** (external source; cite it on the slide). Numbers marked "fill" are ones only you can pull (Dodo, Clerk).

## 1. One-liner
Every live job you're eligible for, read straight from employers' own applicant-tracking systems and
re-verified daily, ranked against your profile: no ghost jobs, no aggregator spam. Available as a web
app, an API and an MCP connector for AI agents.

## 2. Problem (cite the sources)
| Point | Number | Source |
|---|---|---|
| Ghost / dead listings on job boards | 18-22% of postings (Greenhouse-attributed); 27.4% of US LinkedIn listings (>30 days old); 20-40% (Columbia Law Review analysis) | Ext: [Interview Guys roundup](https://blog.theinterviewguys.com/ghost-jobs-exposed/), [CPA Practice Advisor](https://www.cpapracticeadvisor.com/2025/11/12/ghost-jobs-up-to-1-in-3-job-listings-dont-result-in-hires/173044/) |
| Employers admitting it | 45% of 918 HR pros "regularly" post ghost jobs (LiveCareer, Mar 2025); ~1 in 3 of 1,000 employers (Clarify Capital, Jan 2025) | Ext (same roundups; cite the primary surveys on the slide) |
| India's new-entrant flood | ~1.09 crore (10.9M) graduates per year (AISHE 2022-23, provisional) | Ext: [Lok Sabha answer AU1260](https://eparlib.sansad.in/bitstream/123456789/3016956/1/AU1260_jB8RSD.pdf) |

Pick one ghost-job number for the slide and cite its primary study. The estimates use different
definitions, so don't put a range from three sources in one headline.

## 3. Product proof (the data moat)
| Metric | Value | Grade |
|---|---|---|
| Live postings | **616,470** | V (API count, 2026-10-26) |
| Employer ATS boards | **14,395** (Greenhouse, Lever, Workday, Ashby, SmartRecruiters, SuccessFactors, iCIMS, ...) | V (ledger employed_scale) |
| Freshness | **89%** of the index re-confirmed live in the last 48 h (551,410 / 616,470); ~81K re-verifications/day | V / D |
| New roles indexed in the last 7 days | **94,906** | V |
| Index growth | **14.4x in 9 weeks** (42.9K → 616K; ~34% compounded week-over-week); boards 6.7x | D (repo history) |
| Coverage examples | US 275,646 · India 50,293 · UK 38,215 · remote 56,694 · internships 23,473 · new-grad 10,306 · visa sponsorship stated 18,839 (likely 140,945) · life sciences 68,278 | V (API counts) |
| Data quality | 6,429 duplicates removed; 10,077 false deletions avoided; deterministic tagging over a 226-node taxonomy (no LLM guessing) | R |
| Labour equivalent | ~85 FTE of manual link-checking automated (30 s per check) | P (state the assumption) |

## 4. Traction (public launch 7 Oct 2026, after a waitlisted beta from 13 Jun)
| Metric | Beta (13 Jun - 6 Oct, ~16 weeks) | First 19 days after launch | Grade |
|---|---|---|---|
| Unique visitors | 327 | **806** (~2.5x the whole beta) | V (PostHog) |
| Sign-ups (identified users) | n/a | **188** (23% of visitors) | V / D |
| Completed onboarding | 45 | **127** (68% of sign-ups) | V / D |
| Résumé imports | 9 | **112** | V |
| Apply clicks (to the employer's own ATS) | 115 by 27 users | **350 by 76 users** | V |
| Paid checkout started | 23 by 7 users | **61 by 29 users** (15% of sign-ups) | V / D |
| Paywall views | n/a | 49 by 39 users | V |

Weekly (visitors / sign-ups / onboarded / appliers): wk of 5 Oct **388 / 111 / 65 / 37** (launch week),
12 Oct 187 / 35 / 28 / 24, 19 Oct 237 / 40 / 30 / 21. After launch week the base holds at roughly
**190-240 visitors and 35-40 sign-ups a week**, with no paid acquisition.

Geography: 72% India (582), 14% US (113), then UK, Canada, UAE, Singapore. Channels: direct 609,
Instagram 106, Google 29, LinkedIn 14.

**Fill before the deck (only you can pull these):** paid subscribers and MRR (Dodo), total registered
accounts (Clerk), API keys issued and MCP calls/week (server logs/Axiom), referral payouts.

## 5. Distribution beyond the web app
- Remote **MCP server** (OAuth 2.1 + PKCE + DCR) listed or submitted in 10+ agent marketplaces
  (Claude, ChatGPT, Copilot, Cursor, Gemini, MCP Registry; submitted to Devin, Hermes, Warp,
  OpenHands, Z.ai, Cline, opencode, DeepSeek Harness). V
- **npm** `employed-mcp`: 620 downloads/month. V
- Public `/v1` API with a stdlib Python client/CLI; free API trial (50 calls) running to 12 Nov 2026. R

## 6. Business model
- Consumer: Pro at ₹199 / $19 a month, Ultimate at ₹799 / $79 a month; annual and 5-year plans; PPP-banded
  pricing in 6 currencies (resolved from the card's billing country). Pro includes 500 API calls/day. R (repo)
- B2B: org tiers (unmetered API) and the hiring-intelligence portal (employer hiring velocity, sector
  signals, the market-os export of per-ticker hiring features). R
- **Funnel math to show (fill c from Dodo):** 29 checkout starters in 19 days × completion c × ₹199-$19 a month.

## 7. Engineering quality (credibility slide)
| Metric | Value | Grade |
|---|---|---|
| Real-user Core Web Vitals (p75, 30 days, 2,134 samples) | LCP 1.97 s, INP 120 ms, CLS 0.057: all "good" | V |
| Feed / search latency | feed 2.2 s → 0.1 s (22x); search 9 s → 0.04 s (225x) | R |
| Automated tests | 2,690 | V |
| Architecture decision records | 30 | V |
| Build velocity | 615 commits, ~179K lines, by the founding engineer | V |

## 8. Team and runway story
- Guaq AI's B2B side is at **$25K MRR (~$300K run-rate)** within 11 months of founding, about 3x in 5 months
  (founder-reported, A). Say it this way: "the company is already revenue-generating; Employed is the
  product bet."
- Founders: the three on guaqai.me (Satvik, Pulkit, Rahul). Add roles and one credential each.
- Founder credentials: IEEE VTC 2026 first author, Scientific Reports 2026, 3 provisional patents, OSS
  contributions to vLLM/SGLang/Microsoft/JPMorgan.

## 9. Market and competition (cite on the slide)
| Point | Number | Source |
|---|---|---|
| Global online recruitment market, 2025 | ~$25-38B depending on definition (SIA: $34.2B online job advertising) | Ext: [SIA](https://www.staffingindustry.com/news/global-daily-news/global-online-job-advertising-revenue-to-reach-342b), [Mordor](https://www.mordorintelligence.com/industry-reports/online-recruitment-market) |
| Concentration | LinkedIn + Indeed ≈ 50% of global online job advertising (2024) | Ext: SIA |
| Job-seeker willingness to pay | LinkedIn Premium ≈ $2B in subscription revenue (reported, not disclosed by Microsoft) | Ext: [tech.az](https://tech.az/en/posts/linkedin-premium-revenue-surpasses-2-billion-4553) |
| Closest venture-backed comp | Jobright.ai: $3.2M round (2025, Translink + Indeed's HR Tech Investments), ~$7.7M total; claims 500K+ users | Ext: [The Register](https://www.theregister.com/2025/06/24/ai_may_take_jobs_but/), [CB Insights](https://www.cbinsights.com/company/jobright/financials) |

Differentiation to state: (1) source-of-truth ATS ingestion with daily liveness, not scraped
aggregators; (2) eligibility-exact feeds (visa, seniority, grad year, location scope), with inferred
fields labelled as inferences; (3) agent-native distribution (MCP + API) while competitors are
browser-only; (4) India-first PPP pricing alongside US coverage.

## 10. Weak spots to fix or pre-empt before investor meetings
| Issue | Number | Fix |
|---|---|---|
| Retention is unproven | 50 of 188 post-launch sign-ups (27%) came back on 2+ days; 11 on 4+; 1.57 active days on average | ship email/Telegram new-role alerts (`seen_after` feeds) and show week-2 retention |
| Reliability noise | 370 `api_fetch_error` (63 users) and 722 `api_latency_anomaly` (99 users) events since launch; 161 rage clicks (68 users) | triage the top error paths in PostHog/Sentry; show the fixed rate |
| Mobile performance | Lighthouse mobile 65, 5.9 s total blocking time | split the feed bundle (career-kb ux_fix_list) |
| Paid conversion unknown | 61 checkout starts, paid count not pulled | pull from Dodo; if low, show the checkout funnel and the fix |
| Small absolute base | 806 visitors in 19 days | lead with data-moat scale + growth rate + revenue-generating company; traction as early signal |
