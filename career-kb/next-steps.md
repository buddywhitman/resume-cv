---
type: note
title: "next steps"
---

# Next steps: from catalog to a complete career knowledge base

The catalog says *what* exists and how good it is. The remaining work is turning each S/A project
into a full dossier, closing evidence gaps, and keeping the existing résumés honest. In order:

## 1. Reconcile claims already on your résumés (do this first)

These lines are on `personal/master/*.tex` today. None of the repos here back them. A recruiter
will not check them; an interviewer will. Each needs a source (screenshot, dashboard, manager
quote, invoice) or a rewrite.

| Claim (where) | Status (2026-10-26) | Action |
|---|---|---|
| "Solar Racing Digital Twin: Spark Streaming + Kafka + Zookeeper + Hadoop, >500 Hz telemetry" (swe) | **Open.** `strategy` is asyncio on a Raspberry Pi 5 reading XBee at 1 Hz | Rewrite to the DP + MPC + PINN system the repo and the VTC paper show, or find the other codebase |
| "served 20K+ users" at Fettle | **Resolved, grade A.** 20K+ users across Fettle's products (hospital platform, Team Thrive, Amor, Transcribe PWA) | Attribute it to the platform you built on, not to one service |
| "200K+ attendees, 99.99% uptime, -380 ms TTFB, JMeter 100K+ req/hr" (Student Council) | **Grade A.** Repos archived / no access | Keep. Have the story ready: architecture, the load test, what broke |
| "50TB+ multilingual documents" (DCPR AI) | **Resolved, grade A.** Output of dist-gcs-pdf-processing during your tenure | Keep under DCPR AI only. "-80% turnaround, $600+/month" still needs a source |
| "multi-TB processing on Kubernetes HPA, cut manual costs 80%" (Teachafy) | **Wrong employer.** The pipeline is DCPR's | Remove from Teachafy. Rebuild Teachafy bullets from the HR agent, clock-in and ERP sync |
| "5,000+ hr/week across 14 clients; 95% citation accuracy" (Teachafy) | **Open.** No RAG/Pinecone repo in scope | Source it or drop it |
| market-os README backtests (Sharpe 0.68/0.74) | **Partly resolved.** Artifacts live uncommitted on the edge node | Commit configs + results + commit hash, then reconcile with the research log |
| hft-engine README headline numbers | **Fixing.** README updated to the measured table | See the hft-engine PR |
| OSS PRs to vLLM, SGLang, Vidur, Anthropic SDK | Next pass | Link each PR and its state |

Rule for every résumé from here on: a number ships only if it has `grade: V` or `R` in
`catalog.yaml`, or a source you can point to.

## 2. Collect the missing impact numbers (≈1-2 hours, biggest return)

| Project | Number to pull | Where |
|---|---|---|
| Employed | signups, weekly active users, paid subscribers, MRR, API keys issued, MCP calls/week, referral payouts | Clerk dashboard, Dodo, PostHog (`query-trends` on signup / MCP events), Axiom |
| Employed | median scrape cycle time, rows ingested/day, junk-rejection rate at the quality gate | `/api/admin/observability`, `target_health` |
| Fettle voice agent | calls handled/month, answer rate, appointments booked, hospitals live, languages split, p50 turn latency | production Postgres (`CallFeedbackModel`), hospital dashboard KPIs |
| Fettle unified backend | tenants, products migrated, rows ported | `scripts/port_legacy_data.py` logs |
| Events | events hosted, tickets sold, GMV, peak RPS | Prisma DB, Stripe/Razorpay |
| OCR pipeline | pages processed, total GB, cost/page, failure rate | GCS bucket, Supabase error log |
| Teachafy HR suite | employees onboarded, clock-ins/day, sites geofenced | Supabase tables |
| Research | citation count, review scores when they arrive | Google Scholar / OpenReview |

Ask each manager for one quotable sentence while you're at it. They're worth more than a number.

## 3. Dossiers: done (2026-10-26)

Every kept project now has an exhaustive dossier (see `dossiers/README.md`). What's left is
**filling the `U`/collect rows** in them with real numbers from section 2. Each dossier's metrics
table says exactly which query or dashboard to pull from.

## 4. Build the tailoring layer

With dossiers done, the pipeline needs:

- `bullets.yaml`: every bullet from every dossier with `{project, tracks, length, metrics_used, evidence_grade, keywords}`. Select bullets by track, then by keyword overlap with the job description.
- `tracks/*.yaml`: one file per track (14 of them, listed in `rankings.md`) with section order, project order, a skills block, and the summary line.
- A JD matcher: extract keywords from the posting, score bullets by overlap times composite, fill the page. The Employed `/v1` API already returns structured job data (tech stack, seniority, domain), so feed it real postings.
- A guard that refuses to render any bullet with `evidence_grade: U`.

## 5. Fix the repos a reviewer will open

Recruiters click the top 2-3 links. Make those land:

- **market-os README**: remove the "Benchmarks 2015-2024" and "Case Studies" sections, which no experiment in the repo produced. Lead with the label-shuffle finding instead. A README that debunks its own backtest is a stronger signal than a Sharpe of 0.74.
- **hft-engine README**: replace the headline numbers with the native-Linux verified table and delete the "100-300x vs literature" row.
- **design-viz README**: still the create-next-app default. Copy in the VizBag description from `CLAUDE.md`.
- **multimodal-fashion-retrieval**: pin it on your profile. It's the cleanest demo of ML rigor you have.
- **Pinned repos** (suggested): resume-cv (Employed), aqi-informatics-india (after review, if allowed), hft-engine, multimodal-fashion-retrieval, events, dist-gcs-pdf-processing.
- Archive or make private: client, foodswipe, nest-ai, manipal-nexus, guaqai-crm, vitals-monitoring, agentic-ai, ltf-inference.

## 6. Decided (2026-10-26)

- OCR pipeline → DCPR AI. Teachafy → HR agent, clock-in (robin), Frappe ↔ Supabase sync.
- Private org repos (`public: false` in the catalog) are riskier to named or linked. Their bullets must stand on their own, so their dossiers need the most detail.
- VizBag and fashion retrieval are client work delivered under Guaq AI.
- `powerbi-sales-performance` is yours (now catalogued, tier C).
- OSS contributions are now their own dossier (open-source.md), with every PR's real status.
- You won't link GitHub repos on résumés, so bullets carry all the evidence. Public PRs are still
  searchable: wording must match their state.

## 6b. Pass-2 actions (2026-10-26)
1. **Convert proposed to merged** (open-source.md §5):
   - sign the FINOS CLA (pylegend #311);
   - fix the three Copilot findings on vidur #80;
   - ping vLLM #44794 code owners or split out a slim first PR;
   - reopen the SGLang P-EAGLE and DSpark fixes with `run-ci`;
   - open the aiter `fp8_max` NaN fix upstream.
2. **Rotate or scrub more secrets found in pass 2:**
   - the Gemini key hardcoded in `hospitality-demo` (commit "Hardcode Gemini API key");
   - `.env` files committed in `fettle_oss_backend-1` / `fettle_oss_frontend-1` and in
     SciChart PR #267;
   - the Razorpay test key and the founder's phone number in `guaqai/aqua` ADR 0001.
3. **Fix before showing Aqua:** the checkout amount comes from the query string (the client
   sets the price), and webhook verification is skipped when the secret is unset and isn't a
   constant-time compare.
4. **Biofeedback dataset provenance:** the released CSVs show extreme effect sizes and constant
   fields. Know exactly which columns are raw, derived or imputed before quoting numbers from them.
5. **Confirm:** your hackathon OC title and numbers; your SolarMobil title and dates; DCPR dates;
   which version produced the 50TB.
6. Link the `stinkypanda` commit email to the buddywhitman account.

## 7. Where to aim

See [`market-strategy.md`](market-strategy.md) for the 2026-27 new-grad market analysis and the
recommended target mix.

## 8. From the SolarMobil documents + projections pass (2026-10-26)
1. **Answer blocker 17** (5 calls: Guaq MRR currency, Fettle end date, VTC date/title, patent mapping, CV/ROS2).
2. **Fix the strategy desk's DP, then measure the real gain** (buddywhitman/strategy, `src/solvers/global_dp.py`):
   - round SoC **down** to the grid (or use a finer grid with interpolation): nearest-rounding lets the plan
     overspend 16-19% of the battery when replayed at 100 m (`measurements/strategy_gain.py`)
   - pass the route's slope into `compute_net_power` (today it's hard-coded `0.0`, so the DP can't use hills)
   - make timestamps unit-safe: `period_end.astype("datetime64[ns, UTC]").astype("int64") // 10**9`
     (under pandas ≥ 3 the DP silently finds no path)
   - re-run `strategy_gain.py` on the ESVC route with elevation and real Solcast history; a
     positive result becomes the `strategy_gain_sim` bullet ("X% faster than the best constant speed in simulation").
     Doubles as an interview story about finding a discretization bias.
3. **Fill the needs-input projections** (derived.yaml `projections`): MPPT unit price × units, Orion BMS
   model/price, Solcast + NVIDIA sponsorship value, Events average ticket price, Dodo paid conversions.
4. **Get counts for leadership**: juniors through the taskphase each year, juniors you mentored, builds/PRs reviewed.
5. **Keep for BGV**: the FastBit acknowledgement email, the SOTA Elmar agreement, the NVIDIA sponsorship
   letter, the training certificate.

