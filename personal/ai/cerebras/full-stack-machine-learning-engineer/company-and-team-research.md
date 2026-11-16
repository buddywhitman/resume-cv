# Cerebras · Full Stack Machine Learning Engineer · research (2026-11-15)

Company research, India site and people: `applications/1a2b8b178b/research.md` (ML Systems Performance Engineer, the worked example). Eligibility: stretch (in-office in Bengaluru from May 2027; remote before that).

## The role
Model bring-up on Cerebras hardware: load and convert weights, MLIR lowering (dialects, passes, hardware mappings), attention/matmul/normalisation operators,
fusion, tiling and data movement, prefill/decode and KV-cache tuning, numerical validation, profiling with hardware counters.

## KB items that map
1. oss.02 (fused Triton kernel for P-EAGLE drafting in SGLang, 1.6-3.2x) and oss.05 (on-the-fly Ising-energy evaluation inside QOKit's CUDA kernel, 4.9x at 18 qubits, up to 256 MB less VRAM): kernel-level optimisation with measured results.
2. oss.01 / oss.04: prefill/decode scheduling and serving simulation (the role's "tune prefill and decode performance, KV cache management, batching").
3. proj-risc-v.01 / proj-hft.01: hardware-aware design (a single-cycle RV32I core in Verilog; an L1-resident order book measured with perf counters).

## Gaps (real)
- No MLIR or compiler-pass work in the KB; no weight conversion or bring-up on a non-GPU accelerator. The page does not claim either.

## People
Shared Cerebras budget (at most 3 people across both Cerebras packets): use the contacts in `1a2b8b178b/outreach.md`; mention this role as the second option in the same thread rather than sending a new message.
