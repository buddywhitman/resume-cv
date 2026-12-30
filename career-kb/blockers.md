---
type: note
title: "blockers"
---

# Screening blockers: what gets a strong profile auto-rejected or quietly passed over

Ordered by how often each one kills an application without a referral. Each has a fix you
control. Status as of 2026-10-26.

| # | Blocker | Where it bites | Fix | Status |
|---|---|---|---|---|
| 1 | **Inconsistent numbers and dates across versions** (25/50/250TB; 35K DAU vs 10K; Fettle Jan 2025 vs 2026) | recruiters compare your file, LinkedIn and a referrer's forward; background checks | take every number and date from `claims/ledger.yaml`; update LinkedIn to match; delete old PDFs you've shared | **open: 20 ledger items need your call** |
| 2 | **False or unprovable claims in old files** ("merged" Vidur/Anthropic PRs, "14 review comments", "Minors in Data Science (Johns Hopkins University)" without naming MAHE, "Stanford DL", "VTC A*", "80K+ lines", "HIPAA", "survivability +35%", Kafka/Spark/HDFS) | one search by an engineer, then trust is gone | they're marked `risky` in the ledger; don't reuse those files | fixed in KB; old .tex files still contain them |
| 3 | **Graduation date vs start date vs work mode** | new-grad roles want a 2027 grad; on-site roles need you present | header: "B.Tech EEE, expected Jul 2027"; remote internship or full-time from Jan 2027; on-site/hybrid/relocation from Jun 2027 (answers.yaml `availability`); skip on-site postings that start before Jun 2027 | ready |
| 4 | **Work authorization knockouts** (US/UK/EU/SG/AU) | the first form question; "requires sponsorship: yes" auto-filters at many companies | answer truthfully; target companies with sponsorship history and India offices of global firms (market-strategy.md); for US-remote, say "contractor via EOR possible" | strategy in market-strategy.md |
| 5 | **Too many concurrent roles** (5-6 overlapping in late 2024 and late 2025) | reads as padding, or as not committing anywhere | max 3 concurrent entries per page; keep the ledger `overlaps` answer ready | rule in writing.md |
| 6 | **Title inflation** ("Founding Engineer", "CTO" at 17, "Co-Founder & CTO") | big-tech and quant reviewers discount it | plain intern titles at companies; founder titles only for startup applications; confirm Fettle's "founding" wording | ledger entries.* |
| 7 | **CGPA cutoffs** (services, PSUs, banks, quant firms, campus drives) | hard filter on mandatory form fields | your rule: CGPA is omitted by default on the résumé. Answer only where a form makes it mandatory, truthfully. Deprioritize employers with published hard cutoffs that are likely to filter you | decided |
| 8 | **EEE degree for SWE/ML roles** | some filters ask for "CS or related" | "Electrical & Electronics Engineering" is "related" almost everywhere; lead with production + OSS proof; list CS coursework (Computer Architecture, DSP, Problem Solving using Computers) | ok |
| 9 | **Unverifiable startup metrics** (MRR, client counts, "5,000 hr/week") | founders and startup interviewers ask for the math | confirm or drop (ledger `guaq_mrr`, `teachafy_hours`) | **open** |
| 10 | **AI-generated feel** (em dashes, buzzwords, perfect parallel bullets, a `closed-as-slop` label on GitHub) | 2026 reviewers screen for it explicitly | rules/writing.md bans; vary sentence shape; riskier to cite vLLM #44802; your profile PR list shows it, so be ready with the one-line answer (open-source.md §4) | rules in place |
| 11 | **Public repos a reviewer may open that have problems:**<br>• secrets: hardcoded Gemini key in `hospitality-demo`; `.env` files in `fettle_oss_*-1` and SciChart PR #267; earlier list in next-steps.md<br>• security flaws: Aqua checkout takes the price from the client; CounsellorPage `firestore.rules` allow all<br>• dead claims: market-os README benchmarks, hft-engine headline (fixed in its PR #1) | even unlinked, recruiters find your GitHub from your name | rotate the keys, make repos private or fix them; merge hft-engine #1 and dist-gcs #2 | **open** |
| 12 | **Profile mismatch:** GitHub bio, LinkedIn and portfolio vs the résumé | recruiters cross-check | GitHub profile README already lists VTC, Sci. Reports, 3 patents. Align LinkedIn titles and dates with the ledger; portfolio "open source" page lists repos, not PR status | **open: LinkedIn** |
| 13 | **Applying late** | without a referral, early applicants get reviewed first; many postings stop reviewing after the first 100-300 applicants | Employed alerts (follow companies, `seen_after` feeds) and apply within 24-48 h of posting; campus/new-grad calendars below | your workflow |
| 14 | **Location** | onsite-only roles filter non-local candidates | header "Bengaluru, IN · open to relocation"; for remote roles add the time-zone overlap | answers.yaml |
| 15 | **Background verification** | internship offer letters, certificates and dates get checked | collect offer/completion letters for CoreEL, Krop AI, Symbionic, DCPR, Teachafy, Fettle; keep the MTTN/Council appointment letters | **your action** |
| 15a | **Pipeline attribution across DCPR and Teachafy** | a reader sees the same system under two employers | resolved: built at DCPR, productized and published at Teachafy (sister company, internal transfer); each fact appears under one employer (ledger `pipeline_attribution`) | resolved |
| 15b | **Your public Notion 'Experience' database** is out of sync (250TB, 2 patents, RTL2GDSII, +35% survivability) | anyone with the link or a search engine | make it private or sync it to the ledger | **open** |
| 16 | **Second commit identity** (`stinkypanda`) | OSS credit splits across two logins; the FINOS CLA is blocked | add that email to the buddywhitman account; set `git config user.email` | **open** |
| 17 | **Conflicts from the Sep 2026 reference + SolarMobil docs** | | resolved 2026-10-26: Guaq B2B $25K MRR; Fettle Jan-Jul 2026; VTC accepted 18 Mar 2026 (title per ORCID); patents AR222/AR228 = 202541050036/202541064383, third from ORCID; YOLO/ROS2 on Bitbucket | resolved |
| 18 | **Old SolarMobil claims that the training report contradicts** ("EKF-based BMS SoC", "~40-member subsystem", "Red Bull sponsorship", "improved from 3rd to 2nd", "MISRA-compliant", arm-gnu CI) | an embedded interviewer asks one follow-up | ledger `risky` / `confirm` entries; dossier reconciliation table | fixed in KB |

## Application-timing calendar (applying early is what makes up for having no referral)
| Market | When roles open | Your action |
|---|---|---|
| US big tech / quant new-grad (2027 grads) | Jul-Oct 2026 (quant earliest, Jul-Aug) | most quant openings were already past for this cycle by Oct 26; still apply to the rolling ones (Optiver, IMC, HRT run till they fill) |
| US / EU internships (summer 2027) | Aug-Nov 2026 | now |
| India off-campus SDE new-grad | rolling, peaks Jul-Dec | daily Employed feed: `role_type=new_grad`, India |
| India 6-11-month internships | rolling; startups 4-8 weeks before start | for a Jul 2026 start the window has passed; next: Jan 2027 starts → apply Oct-Dec 2026 |
| AI labs / inference startups | rolling | follow them in Employed and apply within 48 h of a new posting |
| PSU / govt | exam calendars (GATE Feb) | only if you're targeting them |
| 19 | **Sci. Reports "30-participant" claim** | the paper is open access; it says single-participant feasibility | use the published validation numbers instead (res-biofeedback.04); the old bullet is marked risky | fixed in KB |
