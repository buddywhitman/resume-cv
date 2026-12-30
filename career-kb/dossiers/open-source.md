---
type: note
title: "open source"
---

# Open-source contributions: every PR, honestly graded

```yaml
id: open-source
org: independent
github: buddywhitman (account since 2018-05; 106 public repos; Pull Shark x3, Pair Extraordinaire x3)
period: 2021-12 -> 2026-10   # substantive upstream work: 2026-06 -> 2026-07
inventory: 47 PRs authored (public search, 2026-10-26); 8 issues authored; 19 threads commented
tracks: [ml-infra, inference, llm-serving, gpu-kernels, systems, quant-dev, backend, sdk, devrel]
tier: A as a section (S-level targets, but nothing substantive is merged yet)
public: true            # upstream PRs are public; you won't link them, but anyone can search them
```

> **Wording rule (your decisions, 2026-10-26):** résumés say **"contributed"** (e.g. "Contributed
> FlowPrefill to vLLM"), and may add **"(PR open, in review)"** for PRs that are open and awaiting
> review: vLLM #44794, Vidur #80, QOKit #139, PyLegend #311, Anthropic SDK #1663. The SGLang PRs
> (#27498, #30982) were closed by the stale bot. Reopen them before calling them open; until then
> write "contributed" with no state. Add the link once a PR merges. Riskier to write "merged", "landed",
> "upstreamed" or "shipped in vLLM vX". Riskier to cite vLLM #44802 (closed-as-slop) or listmonk
> #3080. Interviewers at inference companies **will** search the PR, so each row below records
> its exact state and what reviewers said. Know it before the call.

## 0. Summary table (state as of 2026-10-26)

| # | Upstream | PR | What | Size (your lines) | State | What happened |
|---|---|---|---|---|---|---|
| 1 | **vllm-project/vllm** | #44794 | FlowPrefill: adaptive sub-chunk prefill preemption for the v1 scheduler | +937 / -13, 4 files, 7 commits, 21 tests | **Open** (labels `v1`, `scheduler`) | Rebased Jul 10; 16 code owners requested, no human review yet; a later draft (#63458, Oct 24) references it |
| 2 | **sgl-project/sglang** | #27498 | P-EAGLE: one-pass parallel K-draft speculative decoding + sync-free dynamic spec length (Triton) | +1,752 / -5, 7 files, 12 commits, 27 tests | Closed by stale bot (91 days, no maintainer review) | gemini-code-assist found real kernel bugs (LSE/confidence math, DSL non-functional); you fixed them in `601d08c` and `019d6a9` |
| 3 | **sgl-project/sglang** | #30852 → #30982 | DSpark: support speculators-convention checkpoints (gamma+1 draft block) | +413 / -14, 5 files, 8 tests | #30852 auto-closed when its base branch merged; #30982 closed by stale bot | A user confirmed the bug: accept length ~1.1 vs ~4.05 on vLLM for the same weights. Ports vLLM #47093's `dspark_bonus_anchor` design |
| 4 | **microsoft/vidur** | #80 | DeepSeek-V3 + Mixtral MoE configs, MoE execution-time predictor, disaggregated P/D scheduler | +946 / -12, 8 files, 12 tests | **Open** | Maintainer (jayashreemohan29) requested a Copilot review: "changes recommended". Real bugs flagged (below) and not yet fixed |
| 5 | **jpmorganchase/QOKit** | #139 | Lazy on-the-fly Ising energy inside the CUDA phase-separation kernel (Issue #35) | +526 / -44, 5 files, 7 tests | **Open**, no review | |
| 6 | **finos/pylegend** | #311 | Time / Variant / Binary primitive types through the full type chain (Issue #220) | +320 / -1, 8 files, 20 tests, mypy --strict clean | **Open**, blocked | **EasyCLA not signed**: the commit email maps to your second login `stinkypanda`. Sign the CLA and it becomes reviewable |
| 7 | **anthropics/anthropic-sdk-python** | #1663 | Streaming drain path: skip `build_events`, buffer text/JSON so `get_final_message()` is linear instead of quadratic (fixes #1649) | +114 / -8, 2 files, 4 new tests (17 pass) | **Open**, no review | |
| 8 | **ROCm/aiter** (via your fork) | fork PR #2 | Split-K FP8 batched GEMM for the small-B regime (aiter#3000) + fp8_max NaN fix | 6 new files, 13 shapes pass | Only on your fork; **not opened upstream** | You retracted the speed claim honestly: FP8 still loses to BF16 on NVIDIA. The `fp8_max=448` → `finfo(dtype).max` fix (13.9% NaNs → 0) is the upstreamable part |
| 9 | **vllm-project/vllm** | #44802 | SSD: async verify/draft overlap with a learned OutcomePredictor (closes #36037) | +1,244 / -2, 6 files, 19 tests | **Closed, labelled `closed-as-slop`** by a maintainer ("low effort and agent generated") | **Never put this on a résumé.** Know it exists; see §4 for how to answer if asked |
| 10 | **knadh/listmonk** | #3080 | Three fixes: TrackLink Unicode regex, POP bounce infinite loop, List-Unsubscribe | +16 / -8, 3 files | Closed by you | The issue reporter said the List-Unsubscribe change was wrong (Gmail/Microsoft need `List-Unsubscribe-Post`) and that #3077/#3075 already fixed the others. You agreed and closed it |
| 11 | **ABTSoftware/SciChart.JS.Examples** | #267 | ESP32 vital-signs monitor demo (ECG/GSR/respiration, HRV metrics) | ~22K lines incl. vendored refs | **Open**, no review | It commits `.env` files and a vendored Pan-Tompkins folder; clean it up before anyone looks. The research story lives in biomedical-research.md |
| 12 | arduino-libraries/LiquidCrystal | #70 | Docs: 5x10 character support in `api.md` | +4 / -2 | **Merged** (2023-05-11) | Your only merged upstream PR. A docs fix, but it went through code review |

**Distribution PRs for Employed (Oct 2026; see employed.md):** Cognition `devin-marketplace#86`,
NousResearch `hermes-agent#137846`, Warp `oz-skills#33`, `anomalyco/opencode#55151`,
`awesome-opencode#855`, OpenHands `extensions#768` (+ issue #769), Z.ai `zcode-plugins#92`,
`cline/mcp-marketplace` issue #2960, `dsh-plugin-hub` issue #189 (closed), `GrokBotDev#57-59`
(closed unmerged). These are listing submissions, not engineering contributions. Use them as
proof of distribution ("submitted to 10 agent marketplaces"), riskier to as OSS engineering.

**Issues you opened that drove PRs:** `microsoft/vidur#79` (P/D disaggregation), `sglang-jax#1345`
(SuffixDecoding for JAX, closed), plus older ones (yarn, vscode-java, 2021-22).

**Older (2021-23):** my-website (own repo, 13 self-merged PRs), `ooloo-io/github-flow` (training
course), `android/sunflower#847` and `website-2#1` (closed, trivial), `earth-reverse-engineering#1`
(closed). Skip all of these.

## 1. What each substantive PR does (interview depth)

### 1.1 vLLM #44794: FlowPrefill (your best OSS item)
- **Problem:** a long prefill chunk holds the GPU for 50-200 ms, so decode requests behind it
  spike TPOT (head-of-line blocking).
- **Design:** `FlowPrefillMixin` on the v1 `Scheduler`. CUDA-event checkpoints at sub-chunk
  granularity. A non-blocking `Event.query()` detects decode pressure (queue depth >=
  `preemption_decode_threshold`). The prefill is then suspended and resumed from the saved token
  position, with KV blocks kept allocated and **zero added `.synchronize()` calls**. A
  `CudaEventPool` pre-allocates 256 events. Off by default (`preemption_granularity=None`).
- **Bug you found by benchmarking:** the same threshold gated suspend and resume with no
  hysteresis, so under sustained decode load a suspended prefill could never resume. Fixed with
  `preemption_max_suspend_ms` (default 50 ms) as a starvation bound.
- **Benchmark** (Qwen3-1.7B, `vllm bench serve`, concurrency 4, random dataset; your GPU):

  | Config | Mean TTFT | Median | P99 |
  |---|---|---|---|
  | baseline | 449.8 ms | 417.7 | 990.7 |
  | FlowPrefill, unbounded | 969.4 | 655.2 | 2,256.1 |
  | FlowPrefill + bound | **411.7** | 427.0 | **778.8** |

  → **-8.5% mean, -21.4% P99 TTFT**; median +2.2% (noise). Grade R (your run, in the PR).
- **Honest scope note (you wrote it in the PR):** vLLM #37308 traces HoL blocking to CPU-side
  engine-loop stalls, a different layer; you asked whether this still fits the Q3 scheduler
  refactor (#48168). Good engineering judgement; say it in interviews.
- Tests: 21/21 new; scheduler suite 71/102 with the same 31 failures as upstream main.

### 1.2 SGLang #27498: P-EAGLE + sync-free DSL
- **P-EAGLE:** EAGLE-3 drafts K tokens in K sequential passes. P-EAGLE builds all K inputs at
  once (position 0 = `h_fused + embed[last_accepted]`, positions 1..K-1 = `h_shared +
  embed[MASK]`) with one fused Triton kernel (`fused_parallel_draft_input`), then runs **one**
  batched draft forward → `[batch, K, vocab]`. Existing tree selection is reused unchanged.
- **Sync-free dynamic speculation length:** a Triton kernel writes per-sequence
  `should_continue` flags into a persistent GPU buffer, so the next step reads them with **no
  `.item()` host sync** (the bottleneck vLLM RFC #36637 describes).
- **Kernel numbers** (RTX 3070 Ti Laptop, K=4, vocab 32K, fp16): input construction **1.6-3.2x**
  faster than the PyTorch reference (e.g. B=4/H=2048: 37.4 vs 117.6 µs). The end-to-end 1.69x is
  **the P-EAGLE paper's B200 number, not yours**; riskier to quote it as yours.
- **Review history:** gemini-code-assist flagged wrong confidence / log-sum-exp math, a
  non-functional DSL path, unexpanded metadata, hardcoded fp16 and non-contiguous inputs. You
  fixed them ("four correctness issues flagged by code review"). No maintainer reviewed, CI never
  ran (needs `run-ci` label), and the stale bot closed it after 91 days.
- Files: `p_eagle_worker.py` (`PEAGLEWorker`, `PEAGLEDSLWorker`), `triton_ops/fused_draft_input.py`,
  `spec_info.py`, `server_args.py` (`--speculative-algorithm PEAGLE`, `--peagle-dsl-threshold`).

### 1.3 SGLang #30982: DSpark speculators-convention fix
- **Bug:** speculators-trained DSpark checkpoints use a different block-slot convention (slot j
  predicts anchor+j, block is gamma+1 wide) from the DeepSpec convention `run_markov_block`
  assumes (slot k predicts anchor+k+1, gamma wide). Loading one reads every slot one position
  early, so **accept length collapses to ~1.1 vs ~4.05** on vLLM for the same weights (reported by
  a user on `RedHatAI/GLM-5.2-speculator.dspark`).
- **Fix:** first a detect-and-reject guard (#30852), then the real fix. It ports vLLM #47093's
  gated `bonus_anchor` design (`draft_width = gamma + 1` only for speculators checkpoints), so
  DeepSpec checkpoints keep the existing behaviour. It reads gamma from
  `speculators_config.proposal_methods[i].speculative_tokens` and fixes a non-contiguous slice.
  8 new tests (16/16 pass).
- **Caveat you stated:** not validated end-to-end on the real checkpoint. Say so.

### 1.4 Vidur #80: MoE + disaggregated P/D in a simulator
- `BaseMoEModelConfig` (experts, active experts, expert dim, MLA ranks, EP degree);
  `DeepSeekV3ModelConfig` (256 experts, top-8, kv_lora_rank 512, q_lora_rank 1536) and
  `MixtralModelConfig` (8, top-2).
- `MoELayerExecutionTimePredictor`: RF predictor plus load-imbalance features (λ^0.72 correction,
  multinomial approximation).
- `DisaggregatedScheduler`: discrete-event simulation of separate prefill and decode fleets
  (Dynamo-style). KV transfer = 2·layers·kv_heads·head_dim·seq_len·2 B over NVLink 600 / IB 400 /
  PCIe 64 GB/s. At seq 1,024: ~0.13 / 0.20 / 1.25 ms. Sweeps the P:D ratio.
- **Open review findings (fix these, then ping):**
  1. The MoE predictor checks a `batch_size` column, but Vidur trains on `num_tokens`, so **the
     MoE features are never added**.
  2. The variance term should be `(1 - 1/k)`, not `(1 - top_k/k)`.
  3. Scheduler and docs API names don't match.

### 1.5 QOKit #139: lazy Ising diagonal in the GPU kernel
- Removes the O(2^n) precomputed cost diagonal and its host→device copy. The kernel computes
  each term's parity with `popc(state & mask) & 1` and adds or subtracts the coefficient.
- Auto-enabled when terms are given and n >= 22 (override `lazy_diagonal=`).

  | n | precomputed | lazy | |
  |---|---|---|---|
  | 18 | 12.5 ms | 2.6 ms | **4.9x faster** |
  | 20 | 13.6 | 9.3 | 1.5x |
  | 22 | 18.8 | 28.5 | break-even region |
  | 24 | 64.7 | 114.8 | slower, **saves 64 MB VRAM** |
  | 26 | 250.6 | 456.7 | slower, saves 256 MB |

  max_err 0 vs precomputed. The trade-off is memory for compute; present it that way.
  *Interview:* the default threshold of 22 is exactly where lazy stops winning on time, so the
  case for it is memory-bound regimes.

### 1.6 anthropic-sdk-python #1663
- `get_final_message()` / `until_done()` still built event objects for every SSE delta. Text
  accumulation `+=` and re-parsing partial JSON on each `input_json_delta` made the drain path
  quadratic (100-300 ms at ~4K deltas, per issue #1649).
- Fix: an `_emit_events` flag, set False on the drain path. Text goes into a list and is joined
  at `content_block_stop`; JSON is parsed once at block stop. The iteration path is unchanged.
- The title says "O(1) buffers"; it's amortized O(1) appends and an O(n) join. Fix the wording if
  asked.

### 1.7 pylegend #311
Three primitive types (Time=24, Variant=25, Binary=26) wired through enum → TDS column →
expression ABC → column expressions → primitives → `type_factory` casts → JSON round-trip.
Variant and Binary deliberately map onto String. 20 tests; flake8 and mypy --strict clean.
**Blocked only by the CLA.**

## 2. Metrics
| Metric | Value | Grade |
|---|---|---|
| Substantive upstream PRs authored (2026) | 9 PRs across 7 orgs (vLLM, SGLang, Microsoft, JPMorgan, FINOS, Anthropic, listmonk) | V |
| Lines in those PRs (your files only) | ~5.0K added excluding the `closed-as-slop` SSD PR (6.3K including it) | V (git diff of `refs/pull/N/head`) |
| Tests added | ~99 excluding SSD (21 + 27 + 8 + 12 + 7 + 20 + 4) | R |
| Merged upstream | 1 (LiquidCrystal docs, 2023). **0 substantive** | V |
| Under review now | vLLM #44794, vidur #80, QOKit #139, pylegend #311, anthropic #1663, SciChart #267 | V |
| GitHub contributions | 317 (2023) · 77 (2024) · 332 (2025) · **2,456 (2026 to date)** | V |

## 3. Bullet bank (only true phrasings)
- `[inference][2-line]` Contributed FlowPrefill to vLLM's v1 scheduler: CUDA-event sub-chunk prefill preemption with a starvation bound found during benchmarking, cutting P99 TTFT 21% (991 → 779 ms) and mean TTFT 8.5% on Qwen3-1.7B at zero added host syncs.
- `[inference][1-line]` Contributed P-EAGLE parallel speculative drafting to SGLang: a fused Triton kernel that builds all K draft inputs in one launch (1.6-3.2x faster than the PyTorch reference) plus host-sync-free dynamic speculation length.
- `[inference][1-line]` Diagnosed and contributed a fix for an SGLang DSpark checkpoint-convention mismatch that collapsed speculative accept length from ~4 to ~1.1 and ported a gated fix with 8 regression tests.
- `[ml-systems][1-line]` Contributed to Microsoft's Vidur LLM-serving simulator: DeepSeek-V3/Mixtral MoE models and a disaggregated prefill/decode scheduler modelling KV-transfer cost over NVLink, InfiniBand and PCIe.
- `[gpu/quant][1-line]` Contributed on-the-fly Ising-energy evaluation inside JPMorgan QOKit's CUDA kernel (popcount parity), 4.9x faster at 18 qubits and up to 256 MB less VRAM at 26.
- `[sdk/perf][1-line]` Contributed a linear-time streaming drain path to the Anthropic Python SDK, skipping event construction and deferring text/JSON assembly to block end (fixes #1649).
- **Section line (no links):** "Open source: contributed to vLLM, SGLang, Microsoft Vidur, JPMorgan QOKit, FINOS PyLegend and the Anthropic Python SDK (speculative decoding, scheduler preemption, MoE serving simulation, GPU kernels)."

## 4. Interview drill
- *"Was it merged?"* (Expect this, since the résumé says "contributed".) "Not yet. vLLM #44794 is open and waiting on code owners; the SGLang
  ones were auto-closed as stale without a maintainer review, and I plan to reopen P-EAGLE with CI
  labels." Then go straight to the design. Don't defend merge status, defend the engineering.
- *"You used AI for these?"* Yes, and the PRs disclose it (Claude Code co-authored). Your part:
  choosing the problem, the design, benchmarking on your GPU, catching the
  starvation bug and the gamma+1 convention, and retracting the FP8 speed claim when the
  numbers didn't hold. Be ready to whiteboard the FlowPrefill state machine and the P-EAGLE
  input construction without notes.
- *"I saw a PR of yours labelled closed-as-slop."* Own it in one sentence: "That was an early
  SSD attempt; the maintainer judged it low-value and he was right that it had no end-to-end
  win. After that I changed how I contribute: issue first, measured benchmark, smaller scope.
  FlowPrefill and the DSpark fix are what that looks like." Then stop.
- *"Why is P99 better but median slightly worse?"* Preemption trades a little median prefill
  latency for removing the worst decode stalls; the bound keeps suspended prefills from starving.
- *"What's the risk in FlowPrefill?"* Event-pool exhaustion (pool of 256), interaction with
  chunked-prefill budgets and prefix caching, and the suspended request holding KV blocks under
  memory pressure.
- *"Why does lazy QOKit lose above 22 qubits?"* Each amplitude now pays a loop over terms with a
  popcount per term instead of one memory load; once the diagonal fits comfortably in VRAM,
  bandwidth beats recompute.

## 5. Next actions (highest ROI first; each turns a "proposed" into a "merged")
1. **Sign the FINOS EasyCLA** for the `stinkypanda` email. pylegend #311 becomes reviewable at once.
2. **Fix the three Copilot findings on vidur #80** and ask for re-review. A maintainer is
   already engaged there.
3. Ping the vLLM #44794 code owners with the bounded-suspend benchmark. Or split out the
   `CudaEventPool` + bound as a smaller first PR.
4. Reopen SGLang P-EAGLE (or open a slim version: Triton input kernel + DSL buffer only) and ask
   for `run-ci`. Same for the DSpark fix: it fixes a user-confirmed bug.
5. Open the aiter `fp8_max` NaN fix upstream on its own. Tiny, clearly correct, high merge odds.
6. Remove `.env` and the vendored folder from SciChart #267, or close it.
