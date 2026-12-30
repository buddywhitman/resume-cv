---
type: note
title: "company and team research"
---

# Cerebras: Full Stack Machine Learning Engineer (Bengaluru)

Prepared 2026-12-04. Nothing sent. Apply: https://jobs.ashbyhq.com/cerebras/c2198d42-ccad-4bee-aa43-83027aa5e46e

## Role
Model bring-up on Cerebras hardware: load and convert weights, establish correctness against reference implementations, develop MLIR dialects and lowering passes, support attention, matmul and normalisation through compiler and kernel changes, tune prefill and decode, KV cache, batching and quantization, diagnose bottlenecks with profiling. In-office, Bengaluru. No years of experience are stated.
Company: builds the wafer-scale AI chip; the Bengaluru office hires for this team. (Funding rule: not checked, Cerebras is a large late-stage company; confirm the stage in the tracker before sending.)

## Fit (career-kb only)
- Inference work in the open: FlowPrefill in vLLM's v1 scheduler (P99 TTFT 21%, 991 to 779 ms); a fused Triton kernel for P-EAGLE speculative drafting in SGLang (1.6-3.2x over the PyTorch reference); an SGLang speculative-decoding checkpoint-convention fix. These map to the preferred lines: speculative decoding, KV cache and scheduling, kernels.
- C++20 low-latency engine (15 ns SPSC p99, 27 ns match p99, perf-verified): C++ and profiling.
- Graduating July 2027; in-office from May 2027 is fine.

## Gaps, state plainly
- No MLIR, LLVM or compiler-backend experience on file: the posting lists practical MLIR as required. This is the main gap and the likely screen-out.
- No work on accelerator hardware other than GPUs; no low-bit quantization work on file.
- Not yet a graduate: ask whether a July 2027 start is acceptable.

## people_todo
- LinkedIn: "Cerebras Bengaluru compiler", "Cerebras Bengaluru inference engineer"; engineer first (referral), then hiring manager. Do not guess names.

## Named contacts (public sources, found 2026-12-06; verify the name and title on LinkedIn before sending)
- Lakshmi Ramachandran: named Head of Engineering and India Site Lead when Cerebras opened its Bangalore engineering office (Business Wire, 2022-08-29: https://www.businesswire.com/news/home/20220829005746/en). That is four years old: confirm she still holds the role on LinkedIn before writing.

## Named contacts added 2026-12-14 (public sources; verify name, title and team on LinkedIn before sending)
- **Sean Lie**: co-founder and CTO of Cerebras (Simply Wall St and S-1 coverage); title varies by source, verify. Source: investors.cerebras.ai S-1 and management coverage
