---
type: note
title: "fashion retrieval"
---

# glance: Compositional Multimodal Fashion Retrieval (client work, Guaq AI)

```yaml
id: fashion-retrieval
org: guaq_ai             # client engagement delivered under Guaq AI; client = Glance (docs/Glance_ML_Submission.pdf, PRD.pdf)
repo: buddywhitman/multimodal-fashion-retrieval   # sole, 10 commits, 2026-07-18
public: true (check the client's confidentiality before linking the PRD)
tracks: [ml-eng, applied-scientist, cv, search-ranking, ai-eng, research]
tier: S
```

## 0. The 30-second version

Natural-language image search over Fashionpedia that understands **what someone is wearing,
where they are, and the vibe**. Vanilla CLIP pools an image into one vector, so it can't tell "red
tie, white shirt" from "white tie, red shirt". I built a hybrid:
- whole-image **fashion-CLIP** recall for scene and vibe;
- **per-garment crop embeddings**;
- **exact `(category, color)` attributes from segmentation masks**, with colors named in **CIE
  Lab** against the ~800-name XKCD palette;
- **depth-verified layering** ("jacket *over* shirt").

Results are re-ranked by an ablation-chosen weighted score. Compositional discrimination went
**0.60 → 1.00**; **R@5 0.913** over 2,010 auto-generated queries; **~32 ms** per query.

## 1. Data
Fashionpedia val2020 + a reproducible train2020 sample (every image with the rare target
categories `coat`/`tie` + 7,500 random, seed 0) = **15,189 images, 110,907 garment instances**
(99,300 crops indexed after filtering slivers below 24 px), 46-category taxonomy, instance
polygons.

## 2. Architecture

**Indexer (Part A)**
1. `dataset.py`: merge annotations into per-image records.
2. `embed.py`: `patrickjohncyh/fashion-clip` (CLIP fine-tuned on ~800K fashion pairs); embeds the
   whole image **and** each garment crop (bbox with 15% padding; `EMBED_BATCH=32`); GPU;
   HuggingFace or OpenCLIP backends behind one interface.
3. `color_extract.py` + `common/colors.py`: mask **eroded inward** (no background bleed), median
   RGB, nearest neighbour in **CIE Lab** (perceptually uniform) against XKCD colors;
   **chromatic families derived programmatically** (blue ⊃ navy, denim, cornflower); a second
   color for patterned or colour-blocked garments.
4. `relations.py` + `depth_relations.py`: layered pairs from bbox overlap within a body region,
   then a **monocular depth model run only on candidate pairs** (cost control) to get z-order.
5. `scene_tag.py`: zero-shot tags by cosine against prompt banks: **9 scenes** (office, street,
   park, home, studio, runway, beach, cafe, gym), **4 styles** (formal, casual, outerwear, sporty),
   **4 weather** (rainy, sunny, cold, indoor).
6. `build_index.py`: two **Chroma** collections (`fashionpedia_images` with metadata,
   `fashionpedia_garments`), HNSW.

**Retriever (Part B)**
1. `query_parser.py`: free text → `(category, color)` pairs, scene/style/weather terms, layering
   relations with direction; multi-word colors ("marine blue") parsed as one token.
2. `vocab_resolver.py`: **zero-shot garment vocabulary** via a two-prototype fashion-CLIP
   classifier (accept a word as a garment only if it's more garment-like than place, action,
   person or time). "windbreaker", "parka", "loafers" resolved; **8/8 recall, 3/3 precision**.
3. `search.py`: three recall sources (image ANN pool `CANDIDATE_POOL=60`, garment ANN
   `GARMENT_POOL=40` per sub-query, deterministic exact recall from `attribute_index.py`), then:
   `score = 0.20·image_sim + 0.70·attribute_overlap + 0.10·scene/style/weather`, renormalized over
   the signals the query actually produced. Overlap = **1.0 exact color, 0.8 same family, 0.6
   category only**, plus a bonus for a confirmed layering direction. No structured signal → pure
   CLIP, so the hybrid only ever sharpens a query and never blocks one.
4. `image_store.py`: in-memory metadata and embeddings (~6 s build, tens of MB), so scoring is
   dict/numpy work.

## 3. Evaluation (everything measured, scripts in `eval/`)

| Experiment | Result |
|---|---|
| 5 PRD queries | mean **P@5 = 1.00** |
| Compositional color-swap (`compositional.py`) | CLIP-only **0.60** (margin ≈ 0) → hybrid **1.00** (margin +0.38) |
| Corpus-grounded benchmark (every combo with ≥3 occurrences) | GARMENT 2,010 queries **P@5 0.817 / R@5 0.913** (ceiling 0.888); PART 1,630 0.793/0.870; ALL 3,640 0.806/0.894 |
| Weight ablation | CLIP-heavy 0.70/0.20/0.10 → P@5 0.433; **0.20/0.70/0.10 → 0.805/0.916** (plateau knee; 0.10/0.80 equal; chosen for pure-scene robustness) |
| Context (`multi_attribute.py`) | color + type 0.29-0.38 → + location **0.59-0.69** (**+0.30**, ~2×) |
| Backbone (`compare_backbones.py`) | fashion-clip 0.650 vs larger Marqo fashionCLIP 0.633, so keep the smaller, faster one |
| Latency (`profile_latency.py`) | median ~30-34 ms; dominated by the text encode (~15-20 ms) |
| Regression suites | color classifier, parser, layering-direction parsing |
| Coverage / composition | ground-truth coverage of PRD queries; corpus spans environment × type × color |

**Why P@5 has a ceiling:** 34% of combinations have fewer than 5 true positives (3 TPs caps P@5
at 0.60), so the achievable mean is 0.888. 0.817 sits close to it.

## 4. Scaling and future work
Query cost is flat in corpus size (a fixed ANN pool plus dict lookups). At ~1M images the
embedding store (~2 GB) would move to Chroma's server or sharded mode behind the same API.
Future: EXIF/GPS plus a weather-API join instead of pixel inference for place and weather;
Places365 for scenes; a learned color namer; a **learned re-ranker** replacing the fixed weights;
true "tucked in" reasoning via occlusion; corpus growth for the long tail.

## 5. Decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Hybrid over a trained detector or captioner | reuses existing segmentation; zero-shot preserved | depends on mask quality; new categories need masks |
| Exact attributes weighted 0.70 | ground truth beats fuzzy similarity once the garment is known | fixed weights miss interactions, hence a learned re-ranker next |
| Depth only on candidate pairs | monocular depth is expensive | pairwise over/under only, no full z-order |
| Chroma | one pip install, persistent, metadata filters | not the scale-out choice (Milvus/Qdrant/pgvector) |
| Lab + XKCD palette | perceptual distance plus human color names | palette NN is crude vs a learned namer |

## 6. Bullet bank
- `[ml][2-line]` Built compositional fashion image search (per-garment CLIP crops + mask-derived (category, color) attributes in CIE Lab + depth-verified layering) that took color-swap discrimination from 0.60 (vanilla CLIP) to 1.00 at ~32 ms per query.
- `[search][1-line]` Benchmarked on 2,010 auto-generated corpus-grounded queries (P@5 0.817 against a 0.888 ceiling, R@5 0.913) with weight ablations, a backbone comparison and latency profiling.
- `[applied-ml][1-line]` Made query parsing zero-shot for unseen garment words with a two-prototype fashion-CLIP classifier (8/8 recall, 3/3 precision) and showed location terms double precision (+0.30 P@5).

## 7. Keywords
CLIP, fashion-CLIP, multimodal retrieval, vector search, Chroma, HNSW, ANN, hybrid search,
re-ranking, zero-shot, compositionality, instance segmentation, Fashionpedia, CIE Lab, color
science, monocular depth estimation, precision@k, recall@k, ablation study, latency profiling,
PyTorch, HuggingFace Transformers, OpenCLIP.

## 8. Interview drill
- *Why does CLIP fail compositionally?* Contrastive training on global pooled embeddings acts
  like bag-of-concepts; binding attributes to objects isn't enforced.
- *Why not BLIP/ITM re-ranking?* That's viable (cross-attention can bind attributes), but it's
  slower per candidate. The structured approach is exact, cheap and explainable.
- *How did you choose the weights?* An ablation sweep on the GARMENT slice; picked the knee and
  checked pure-scene ranking was unchanged.
- *What's your evaluation's weakness?* Auto-generated queries come from the same annotations
  used for attributes (optimistic). Mitigations: the PRD queries plus visual contact sheets; a
  human-labelled set is next.

## 9. Progression (across its 10 commits), see `../progression.md` §4
PRD P@5 **0.60 → 1.00**; benchmark grown **189 → 2,010 queries** (and P@5 held at 0.817 on the harder set); latency regressed to 75-190 ms when zero-shot features landed, then **batched back to ~30 ms (~7×)**; eval suite **385.8 s → 0.283 s (1,364×)**.
- Bullet: `[1-line]` Cut query latency ~7× (75-190 ms → ~30 ms) by batching embeddings into at most two model calls, and the evaluation suite 1,364× by removing redundant ground-truth recomputation, while raising PRD precision from 0.60 to 1.00.
