# Next steps: from catalog to a complete career knowledge base

The catalog says *what* exists and how good it is. The remaining work is turning each S/A project
into a full dossier, closing evidence gaps, and keeping the existing résumés honest. In order:

## 1. Reconcile claims already on your résumés (do this first)

These lines are on `personal/master/*.tex` today. None of the repos here back them. A recruiter
will not check them; an interviewer will. Each needs a source (screenshot, dashboard, manager
quote, invoice) or a rewrite.

| Claim (where) | What the repos show | Action |
|---|---|---|
| "Solar Racing Digital Twin: Spark Streaming + Kafka + Zookeeper + Hadoop, >500 Hz telemetry" (swe) | `strategy` is asyncio on a Raspberry Pi 5 reading XBee at 1 Hz, Parquet + BigQuery sync | Rewrite to what was built, or find the other codebase |
| "served 20K+ users" at Fettle (swe) | No user counts anywhere | Pull real numbers: hospitals onboarded, calls/month, patients reached |
| "200K+ attendees, 99.99% uptime, -380 ms TTFB, JMeter 100K+ req/hr" (Student Council) | No repo in scope | Find the repo/infra or keep the line modest |
| "50TB+ multilingual documents, -80% turnaround, $600+/month" (DCPR AI) | OCR pipeline exists and is on PyPI; no volume data | Get GCS bucket size / job logs; confirm whether this pipeline is DCPR's or Teachafy's |
| "5,000+ hr/week across 14 clients; 95% citation accuracy" (Teachafy) | WhatsApp HR + sync services exist; no RAG/Pinecone repo, no client counts | Find the RAG repo or drop the number |
| "multi-TB processing on Kubernetes HPA, cut manual costs 80%" (Teachafy) | Same pipeline as above; the same achievement appears under two employers | Put it under one employer |
| OSS PRs to vLLM, SGLang, Vidur, Anthropic SDK | Out of scope for this pass | Next pass: link each PR and its state (merged / open / closed) |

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

## 3. Write one dossier per S and A project (11 dossiers)

Use [`dossiers/_template.md`](dossiers/_template.md). One is already drafted as a pilot:
[`dossiers/employed.md`](dossiers/employed.md). Each dossier holds:

1. **Context**: the problem, who had it, why it was hard.
2. **What I owned**, separate from what the team did. Interviews probe this.
3. **Architecture**: a diagram and the 3-5 decisions that mattered, with the alternatives you rejected.
4. **Hard problems**: each one written up as symptom → diagnosis → fix → result.
5. **Metrics**, each with its evidence grade and source.
6. **Bullet bank**: 8-15 bullets per project, each tagged by role track and length (one line / two lines).
7. **Keyword map**: ATS keywords for the project, by track.
8. **Interview prep**: likely questions, a 60-second pitch, a 5-minute deep dive, and weaknesses to own.
9. **Links**: repo, live URL, paper, demo video, screenshots.

Suggested order: Fettle voice agent → OR-DML → HFT → fashion retrieval → events → OCR pipeline →
VizBag → Market OS → sync service → unified backend → WhatsApp HR.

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

## 6. Things to decide

- Which employer gets the OCR pipeline (DCPR AI or Teachafy)?
- Can Fettle and Teachafy code be named and linked publicly (the private org repos)?
- Is VizBag client work or a personal project?
- Is `powerbi-sales-performance` yours? Its commit email belongs to someone else.
- Next pass: OSS contributions (vLLM, SGLang, Vidur, Anthropic SDK) as their own dossier.
