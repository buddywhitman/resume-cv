---
type: note
title: "vizbag"
---

# VizBag.AI: AI Bag Design, Bill-of-Materials Costing and Depth-Guided Rendering (client work, Guaq AI)

```yaml
id: vizbag
org: guaq_ai                    # client engagement delivered under Guaq AI (Indian bag manufacturer, Chennai sourcing)
repo: buddywhitman/design-viz    # sole author, 146 commits, 2026-06-08 -> 2026-07-07
public: true (check the client NDA before linking)
tracks: [ai-eng, generative-ai, full-stack, product, applied-ml]
tier: A
```

## 0. The 30-second version

A manufacturer's designers type a brief ("school bags for boys like Skybags, under ₹500"). VizBag:
1. Has an **LLM pick a 3D bag template and produce several design variations**, each with a
   costed **bill of materials from the factory's real inventory** (Supabase), within budget-tier
   rules.
2. **Renders the template in a hidden Three.js canvas** to capture normal/depth maps from up to 6
   camera angles.
3. Sends each map to **fal.ai FLUX ControlNet** (`flux-control-lora-canny`; `flux/schnell` when
   there's no map) so photoreal shots keep the template's real geometry.
4. **Verifies the bag type with a vision model** (Groq Llama-4-Scout).
5. Saves the campaign, exports a PDF spec sheet, and can lift a render into a **3D model**
   (Tripo3D image-to-model).

## 1. Pipeline

```mermaid
flowchart LR
  B[Brief + budget + style] --> D[/api/design<br/>Groq llama-3.3-70b or OpenRouter Gemini 2.5 Flash<br/>inventory + template catalogue in context/]
  D -->|JSON: selected_template, config_overrides.num_shots,<br/>variations[]: bag_name, selected_materials[], total_cost,<br/>master_visual_description| UI
  UI --> DC[DepthCapture.tsx<br/>R3F hidden canvas · GLB template<br/>MeshNormalMaterial · bbox-fitted camera<br/>angles: 3/4, front, back, side, top, angle2]
  DC -->|toDataURL PNG| G[/api/generate POST<br/>shape-mandate prompt + angle prefix<br/>submit to fal queue/]
  G --> FAL[fal.ai flux-control-lora-canny<br/>control_lora_image_url, square_hd, seed]
  UI -->|poll every ~8-10 s| ST[/api/generate/status/:id/]
  ST --> V{Groq llama-4-scout vision<br/>"Is this a BACKPACK…? YES/NO"}
  V -->|ok| SH[shots[] in state]
  SH --> SAVE[(Supabase saved_designs<br/>full_campaign_data JSONB)]
  SH --> PDF[PdfExport spec sheet]
  SH --> T3D[/api/generate-3d → Tripo3D image_to_model<br/>pbr_model URL · model_generations log/]
```

## 2. Key engineering details

- **Structured LLM contract:** the design model must return the exact schema; the
  `master_visual_description` is **physical only** (no camera, lighting or background words), so
  angle-specific prefixes can be added without contradictions.
- **Budget tiers in the prompt:** ₹0-499 budget (210D poly, PP, coil zips); ₹500-1,499 mid (420D/600D,
  canvas, PU, YKK-equivalent); ₹1,500-4,999 premium (840D ballistic, waxed canvas, genuine
  leather); ₹5,000-14,999 luxury (full-grain, Saffiano, Riri); ₹15,000+ ultra (Italian leather,
  Lampo, silk lining). **Style overrides** on top (e.g. eco "material lock": jute ₹75/m, kora
  canvas ₹85/m). A natural-language budget in the brief overrides the UI fields. The model
  upgrades materials when under the floor (e.g. 210D poly ₹45/m → 420D PU ₹110/m). Prices come
  from a Chennai-sourced inventory: Coimbatore canvas, Ambur ripstop, Chennai tannery leather,
  YKK Chennai, Tirupur webbing.
- **Context-window management:** Groq overflowed with the full inventory, so materials are
  pre-filtered by the detected bag type and budget tier before prompting.
- **Geometry fidelity:** the bag type drifted (backpacks rendered with tote handles). Fixes:
  (a) a ControlNet image from the template's normal pass with the camera fitted to the GLB
  bounding box; (b) per-type **SHAPE MANDATE** strings (rucksack before backpack, since first match
  wins; briefcase 40×30×8 cm with two ~15 cm handles; backpack "one 5 cm top loop, straps only at
  the back"; duffel elongated; tote two long handles; sling); (c) **post-generation vision
  verification** with a YES/NO question per type (temperature 0, max_tokens 10) that **fails
  open** if the verifier errors.
- **Async generation:** fal queue submit returns a `request_id`; the client polls the status
  route. `maxDuration=30` on Next.js routes (Vercel limits), so long work stays in fal's queue.
- **Costing correctness (Jest):** `total_cost` must equal Σ materials + labour exactly, stay under
  the target price, keep labour unmodified, handle zero-cost materials, and keep decimal
  precision (6 unit tests) + API-logic tests; **Playwright** E2E for the flow and admin.
- **Admin:** `/admin/materials` (inventory CRUD, **Excel/CSV import parsed by Groq**, Chennai
  seed data) and `/admin/templates` (GLB templates in Supabase Storage).
- **Evaluation scripts:** `compare_prompts.py`, `backtest_reasoning.py` (scenario sweeps:
  "school bags like Skybags", "minimalist budget tote", "premium leather handbag with gold
  hardware"), `stress_test.py`, `verify_full_pipeline.py`, `fetch_fal_history.py` /
  `recover_history.py` (recover renders from fal's history), `final_audit/` proof images.
- **Stack:** Next.js (the project's newer-than-usual version; AGENTS.md warns of breaking
  changes), TypeScript, React Three Fiber / Three.js, Supabase (Postgres + Storage), Groq SDK,
  OpenRouter, fal.ai, Tripo3D, Jest, Playwright, Vercel, GitHub Actions.

## 3. Decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| LLM for design + BoM, deterministic validation in tests | creative variation plus real costing | the LLM can mis-add, so cost checks are enforced in code |
| ControlNet from a rendered template | keeps silhouette and proportions consistent across angles | needs a GLB per bag type; canny/normal control limits novelty |
| Vision verification that fails open | catches wrong bag types without blocking the user | extra latency and cost; false negatives allowed through |
| fal queue + polling | serverless time limits | polling cost; webhooks would be better |
| Groq (fast) default, Gemini via OpenRouter as provider 2 | latency vs quality and web grounding | two prompt dialects to maintain |

## 4. Metrics

| Metric | Value | Grade |
|---|---|---|
| Commits / period | 146 sole, ~1 month | V |
| Camera angles per design | up to 6 | V |
| Budget tiers | 5 + style overrides | V |
| Tests | 8 Jest + 5 Playwright cases | V |
| Code | ~4.2K lines TS/TSX + ~18 Python verification scripts | V |
| Designs generated, client adoption, time-to-concept saved | **collect** | U |

### ROI (P)
Concept-to-render time per design: manual sampling (sketch → tech pack → physical sample is
typically days to weeks and a sample cost) versus minutes per AI variation set. Formula:
designs/month × (manual hours + sample ₹) − (API ₹ per design). Get the client's real numbers.

## 5. Bullet bank
- `[ai-eng][2-line]` Built a generative design tool for a bag manufacturer: an LLM picks a 3D template and proposes variations with a bill of materials costed from the factory's real inventory and budget tiers, rendered photoreal through depth/normal-guided FLUX ControlNet across six camera angles.
- `[applied-ml][1-line]` Fixed geometry drift in diffusion renders with template-derived control images, per-type shape constraints and a vision-model YES/NO verifier that fails open.
- `[full-stack][1-line]` Shipped it on Next.js + Supabase with an inventory admin (LLM-parsed Excel import), async queue polling, PDF spec export, image-to-3D (Tripo3D), and Jest + Playwright tests on costing invariants.

## 6. Keywords
Generative AI, diffusion, FLUX, ControlNet, LoRA, fal.ai, image-to-3D, Tripo3D, Three.js, React
Three Fiber, GLB, normal/depth maps, LLM structured output, Groq, Llama 3.3 70B, Llama 4 Scout
vision, Gemini 2.5 Flash, OpenRouter, prompt engineering, Next.js, Supabase, Vercel, Jest,
Playwright, product costing, BoM, manufacturing.

## 7. Interview drill
- *Why not just prompt the image model?* Text-only diffusion loses silhouette and proportions
  between angles; conditioning on the template's geometry keeps the product consistent across a
  campaign.
- *How do you know the costs are right?* The LLM proposes, code verifies (sum, budget, labour);
  prices come only from the inventory table.
- *Next step?* Webhooks instead of polling, a seed and prompt cache, LoRA fine-tuning on the
  client's catalogue, multi-view consistency (one 3D asset → many renders).
- **Weakness to own:** an API key was committed in an evaluation script (rotate it).
