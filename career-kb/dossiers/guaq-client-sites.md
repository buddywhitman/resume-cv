---
type: note
title: "guaq client sites"
---

# Guaq AI: client sites, vertical demo suite, marketing site

```yaml
id: guaq-client-sites
org: guaq_ai
role_held: Founder / sole engineer (all commits yours unless noted)
period: 2025-12 -> 2026-10
repos:
  client_work: [guaqai/aqua (Aqua Ventures Coorg), Guaq-AI/bnvca (B.N. Vaidya & Associates, CA firm), buddywhitman/vidya-tution, devuser-pulkit/synovatech (4 of 8 commits)]
  demo_suite: [buddywhitman/hospitality-demo, real-estate-demo, events-demo, govt-demo, fnb-demo, retail-demo, finance-demo, education-demo]
  marketing: [buddywhitman/guaq-ai (guaqai.me)]
public: mixed     # aqua, bnvca, hospitality, real-estate are public; demos/guaq-ai/vidya are private
tracks: [full-stack, frontend, product, founding-engineer, ai-apps, payments, seo]
tier: B (aqua), C (the rest). Their value is breadth: they show Guaq has paying or real clients and a repeatable delivery motion
```

These sit beside the big Guaq client builds (fashion-retrieval.md, vizbag.md) and the Events
platform. Use them as **one clause** under the Guaq AI entry ("delivered sites and AI concierges
for clients in aquaculture/D2C, chartered accountancy and education"). Use them as a project
only for frontend or product roles.

## A. Aqua Ventures Coorg: D2C commerce + AI concierge (Sep 2026, B)
- **Client:** an integrated aqua-farm in Kodagu with 4 D2C brands (Just Meen seafood, Just
  Homemade preserves, Just Fresh hydroponics, Just Grow bio-fertilizer). FSSAI-licensed. Running
  ad campaigns in Bangalore, Mysore, Mangalore and Coorg, with leads arriving on WhatsApp.
- **Built:**
  - Next.js 15 storefront: catalog, cart drawer, delivery-zone logic with per-city free-delivery
    thresholds, farm-tour booking, B2B enquiry form.
  - **Razorpay checkout with webhook verification:** HMAC-SHA256 over the raw body against
    `x-razorpay-signature`, handling `payment.captured` / `order.paid`, plus order-notification
    fan-out and error recovery.
  - An `/admin` knowledge-base editor (auth-gated).
  - An **AI concierge** (`/api/chat`): an OpenRouter Llama-3.2-3B call grounded in a JSON
    knowledge base, with a deterministic keyword-rule fallback when the LLM is down.
  - SEO: sitemap, robots and `llms.txt`.
- **Architecture (ADR 0001):** a Vercel frontend, plus an on-prem Fastify engine on your edge
  node (port 4050, on the existing `guaq_net` Docker network next to events-api, redis, mariadb
  and litellm). It covers WhatsApp lead qualification (B2C → automated recommendations and a
  Razorpay link; B2B or bulk → instant human-in-the-loop alert to the founder), founder WhatsApp
  commands (`!kb`, `!price`, `!stock`) for live KB edits, and PDF ingestion.
- **Size:** ~2.6K lines in API routes, lib and components; 2 ADRs.
- **Weaknesses to own in an interview** (fix before showing anyone):
  - The webhook skips verification entirely when no secret is set, and compares signatures
    with `!==` instead of a constant-time compare.
  - `/api/checkout` takes the **amount from the query string**, so the client controls the
    price. Compute it server-side from the cart.
  - The ADR text contains a Razorpay **test** key and the founder's phone number. Fine for test
    mode, but scrub them from the public repo.
- **Bullet:** `[full-stack][1-line]` Built a D2C storefront and WhatsApp-first AI concierge for an aquaculture brand: Razorpay checkout with HMAC-verified webhooks, KB-grounded LLM answers with rule fallback, and human-in-the-loop routing of bulk B2B leads to the founder.

## B. BNVCA: chartered-accountancy firm site (Apr-May 2026, C)
Next.js 15 + shadcn/ui + Framer Motion + RHF/Zod forms (FormSubmit) + Vercel Analytics. Local-SEO
schema for Mumbai ranking, service pages, team bios turned from the firm's documents into
structured data, legal pages. 15 commits, ~1.6K lines. *Use:* "client sites" clause only.

## C. Vidya Tuition (Dec 2025) and Synovatech (May 2026) (C)
Vidya: v0 scaffold (3 bot commits) plus 20 of your commits: consultation form, sticky mobile
CTA, WhatsApp button. Synovatech: AI Studio scaffold, 4 of 8 commits are content edits. Count
them as clients, not engineering.

## D. Vertical demo suite: 8 AI-agent dashboards (Dec 2025 - Mar 2026, C)
Sales demos for each Guaq vertical, served at `hotels.` / `brokers.` / `fnb.` / `retail.` /
`finance.` / `education.guaqai.me` and linked from the marketing site.
- Vite + React SPA, Tailwind glassmorphism, Recharts, Gemini via `@google/genai`; ~4.6K lines
  in App and services across the suite (each demo 5-9K lines including UI kit).
- Hospitality: AI concierge simulator, ticketing, review auto-pilot, staff roster.
- Real-estate / broker: lead pipeline, WhatsApp log aggregation.
- Govt ("ReguTrack"): regulatory tracker terminal.
- Events: venue + promoter views.
- **The interesting part is the target architecture you documented in the READMEs**, which is
  what you'd build for a paying client:
  - n8n as the WhatsApp ingress/egress switchboard and CRM sync. *Not* for dashboard reads
    (latency).
  - Dify as the cognitive layer with pgvector RAG over brochures.
  - **Hybrid model routing:** local Llama 3.2 via Ollama for about 80% of simple queries at
    zero marginal cost, Gemini Pro for about 20% (negotiation, compliance, images).
  - A dedicated Next.js backend for the dashboard API and multi-tenancy, with MinIO and Redis.
- **Weakness:** the prototypes call Gemini from the browser, and one commit is literally
  "Hardcode Gemini API key". **Rotate that key.** In an interview, call them clickable
  prototypes, not products.
- **Bullet:** `[product][1-line]` Shipped 8 vertical AI-agent demo dashboards (hospitality, real estate, F&B, retail, finance, education, government, events) used in Guaq's sales motion, with a documented production design (n8n ingress, Dify RAG, ~80/20 local-Llama/Gemini routing).

## E. guaqai.me marketing site (Jan-Oct 2026, C)
- React 19 + Vite SPA; Cal.com booking with client-side slot caching; Gemini chatbot.
- Analytics: GA4 + Clarity replaced by **PostHog**, with `posthog.init()` deferred to idle,
  analytics in its own chunk, consent-gated (opted out by default), and web-vitals capture.
- **Static blog compiler** (`scripts/build-blog.mjs`), the same contract as Employed's ADR 029:
  - Markdown + YAML frontmatter in.
  - HTML with BlogPosting/BreadcrumbList/FAQPage JSON-LD, raw `.md` for LLM crawlers, RSS,
    `index.json`, and merged sitemap, `llms.txt` and `llms-full.txt` out.
  - **Scheduled publishing:** future `published_at` posts are skipped, so a nightly run releases
    them.
  - Lint gates in the build: no em dashes, SEO title of 60 characters or fewer.
- Also: an SVG Tiny PS logo for **BIMI** (brand logo in email clients), Microsoft publisher domain
  verification, and a 1200x630 OG image generator.
- **Bullet (SEO/growth roles only):** `[growth-eng][1-line]` Built a deterministic static blog pipeline (JSON-LD, RSS, llms.txt, scheduled publishing, copy-lint gates) and consent-gated PostHog analytics deferred off the critical path.

## Keywords
Next.js 15, App Router, React 19, Vite, Tailwind, shadcn/ui, Framer Motion, Razorpay, webhook
HMAC verification, OpenRouter, Llama 3.2, Gemini, n8n, Dify, Ollama, pgvector, RAG, WhatsApp
Cloud API, human-in-the-loop, PostHog, web vitals, JSON-LD, RSS, llms.txt, BIMI, local SEO,
Vercel, Fastify, Docker networks.
