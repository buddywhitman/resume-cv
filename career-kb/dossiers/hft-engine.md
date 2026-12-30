---
type: note
title: "hft engine"
---

# HFT Engine: Lock-Free Matching, Kernel-Bypass FIX Ingress, FPGA FIX Parser

```yaml
id: hft-engine
org: independent
repo: buddywhitman/hft-engine   # 17 commits 2026-07-03 -> 07-08; 12 co-authored with Claude Code. README rewrite PR #1 pending
public: true
tracks: [quant-dev, hft, systems, c++, low-latency, performance-engineering, fpga, networking]
tier: S
```

## 0. The 30-second version
A component-level, latency-first trading stack in **C++20**:
- a **wait-free SPSC ring** (ingress → matcher);
- an **allocation-free price-time order book** on a cache-friendly flat price ladder;
- a **zero-copy FIX 4.2 parser** (`string_view` into the receive buffer, checksum-validated);
- an **AF_XDP + eBPF** ingress path that redirects the FIX UDP port to user space;
- a **Verilog FIX parser** for Artix-7 (Verilator-simulated).

Benchmarked with Google Benchmark, RDTSC timing and `perf` counters on real Linux hardware.
**SPSC p99 15 ns, hot match p99 27 ns, 57M ops/s, FIX 8.3M msg/s.**

## 1. Components and how they work

| Component | Design | Key detail |
|---|---|---|
| `SpscQueue<T, Capacity>` | power-of-two ring (`requires (Capacity & (Capacity-1)) == 0`), mask indexing | `head_`/`tail_` on **separate 64-byte cache lines** (`alignas(64)`) to remove a ~60-100 ns false-sharing penalty; producer: relaxed load of own index, **acquire** of the other, **release** store; no CAS needed for a single producer and single consumer |
| `MpscQueue<T>` | Vyukov intrusive MPSC with a stub node | producers `tail_.exchange(node, acq_rel)` then `prev->next.store(release)`; consumer acquires `next` |
| `HazardPointerDomain` | per-thread hazard slots, retire list, scan | safe reclamation for the MPSC path (the retire list isn't thread-safe; noted in the code) |
| `OrderBook` | price-time priority, pre-allocated `order_pool_` + `order_id_to_slot_` | **no heap allocation in the hot path**; integer **price ticks** (150.5000 → 1,505,000) so there are no floats; no exceptions in the hot path |
| `FlatPriceLadder` | sorted `std::vector<PriceLevel>` with `std::lower_bound`, reserved 256 | at n ≈ 200, ~8 comparisons inside L1 beat `std::map`'s pointer chasing; O(log n) search, O(n) insert, fine below ~500 levels |
| `TscClock` | `__rdtsc` / `__rdtscp`, calibrated ticks per ns | sub-ns timestamping for percentiles |
| FIX parser | single pass over `tag=value<SOH>`, `string_view` fields, checksum (tag 10) | a fix for malformed messages missing SOH (the value scan used to run to the end of the buffer) |
| AF_XDP | `XskSocket` + `Umem` (libbpf), FILL/RX rings | XDP program (`xdp_fix_redirect.c`) parses Ethernet/IP/UDP, redirects port 9876 into an `XSKMAP` (64 entries); copy mode on commodity NICs; falls back when built without libbpf |
| FPGA | `fix_parser.v` FSM: byte-stream in, outputs BeginString (8), MsgType (35), SenderCompID (49), TargetCompID (56), MsgSeqNum (34), valid | targets Artix-7 (Nexys A7-35T) at 200 MHz, 60-80 cycles/msg (~300-400 ns, deterministic), ~200-300 LUTs; Vivado TCL build; testbench |

## 2. Verified measurements (use only these)

Native Linux, Intel i5-6300U @ 2.4 GHz (2C/4T), Linux 6.8, governor=performance, perf
counters on (`results/20260708_172505/`):

| Benchmark | p99 |
|---|---|
| SPSC push/pop ping-pong | **15 ns** (IPC 1.28, cache-miss 0.74%) |
| SPSC sustained throughput | **57M ops/s** |
| Match, hot cache | **27 ns** |
| 500-level ladder insert | 31 ns |
| 15-level multi-match | 25 ns |
| Add + cancel churn | 137 ns |
| Worst case: market order crossing 100 levels | **11.6 µs** (say it before they ask) |
| FIX parse only | **120 ns/msg (8.3M msg/s)** |
| FIX parse + book | 155 ns/msg (6.5M msg/s) |
| Kernel `recvfrom` baseline | 1,373 ns |
| Insert scaling 10 → 500 levels | flat (~200-240 cycles p50) |
| Unit tests | 540 assertions in 25 test cases (SPSC 387, MPSC 112, book 20, FIX 21) |

**History worth knowing:** the 2026-07-03 numbers came from an undocumented machine (worst case
3.0 µs). The native rerun showed 11.6 µs, about 4× worse, and the verification doc says so. A
throughput-counter bug in the FIX benchmark was fixed (commit `bb978f5`). The original README
claimed "100-300× vs literature" and Relacy-proven linearizability; both are removed in PR #1.

## 3. Design decisions (from `docs/design_decisions.md`)
- Cache-line alignment in SPSC; acquire/release instead of seq_cst (a full fence is unnecessary
  for one producer and one consumer); a flat array instead of `std::map`; no exceptions in the hot
  path; integer ticks; an order pool instead of the heap; AF_XDP copy mode on commodity hardware;
  FPGA clock vs software latency; Verilator simulation instead of hardware.
- Targets and how they're met: add_order p99 < 200 ns (flat ladder); SPSC p99 < 100 ns (cache
  lines + acq/rel); FIX > 1M msg/s (single pass, zero allocation); AF_XDP > 2× sockets (fewer
  syscalls, batching).
- Docs: `ARCHITECTURE.md`, `latency_model.md`, `literature_comparison.md`,
  `realistic_vs_synthetic.md`, `benchmarks.md`, `BENCHMARK_VERIFICATION.md`.

## 4. Bullets
- `[c++][2-line]` Built a C++20 matching engine with a wait-free SPSC ingress ring and an allocation-free price-time order book (integer ticks, flat L1-resident price ladder): 15 ns SPSC p99, 27 ns match p99 and 57M ops/s, measured with RDTSC and perf counters on a pinned core.
- `[networking][1-line]` Wrote a zero-copy FIX 4.2 parser (8.3M msg/s) and an AF_XDP/eBPF ingress path that steers the FIX UDP port into user space, benchmarked against a 1.37 µs recvfrom baseline.
- `[fpga][1-line]` Designed a byte-streaming Verilog FIX parser FSM for Artix-7 (200 MHz target, ~300-400 ns deterministic) with a Verilator testbench and Vivado build script.
- `[perf][1-line]` Reported tail behaviour honestly (11.6 µs worst-case 100-level sweep; superseded earlier numbers from an undocumented machine) with 540 test assertions.

## 5. Keywords
C++20, concepts, lock-free, wait-free, SPSC, MPSC, Vyukov queue, hazard pointers, memory
ordering, acquire/release, false sharing, cache-line alignment, RDTSC, perf, Google Benchmark,
tail latency, order book, price-time priority, matching engine, FIX protocol, zero-copy,
string_view, kernel bypass, AF_XDP, eBPF, XDP, libbpf, UMEM, Verilog, FPGA, Artix-7, Vivado,
Verilator, CMake, Ninja, Linux.

## 6. Interview drill (be ready to whiteboard: this was heavily AI-assisted)
- *Why acquire/release is enough for SPSC:* the producer's release store of `head` publishes the
  element write; the consumer's acquire load of `head` sees it. Symmetric for `tail`. No
  read-modify-write is needed because each index has one writer.
- *Why power-of-two capacity?* `& mask` instead of `%`, and wraparound is free.
- *Why a flat vector beats a tree here:* contiguous memory, prefetching, ~8 comparisons in L1 vs
  pointer chasing through cache misses. It loses on wide books (O(n) insert shifting), hence the
  ~500-level guidance.
- *Why is the 100-level cross 11.6 µs?* Each level walk touches many orders and cache lines and
  pops empty levels (vector erase shifting). Fixes: an intrusive per-level FIFO, lazy level
  deletion, bitmap price indexing.
- *Is the MPSC lock-free or blocking?* Producers are wait-free (one exchange); the consumer can
  briefly see a "not yet linked" node, so it's lock-free but not linearizable at that instant.
- *Where is the AF_XDP win?* Removing per-packet syscalls and copies, batched rings, an XDP
  redirect before the stack. Zero-copy needs driver support; copy mode is still faster than
  sockets.
- *What's missing for production?* Risk checks, position tracking, a sequencer/journal, market
  data feed handling, sharding by symbol, NUMA pinning, hugepages, isolated cores.

## 7. Progression (be precise about this)
The order-book and SPSC hot-path code is **unchanged** from first to last commit. What changed: native-Linux build fixes, a FIX validation fix, a benchmark-counter fix (`SetItemsProcessed` iteration multiplier), hazard pointers, a real AF_XDP path, the FPGA parser. The **numbers changed because measurement got honest**: worst case 3.0 µs (undocumented machine) → 11.6 µs native. Don't present that as an optimization story.
