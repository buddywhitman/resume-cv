---
type: note
title: "company and team research"
---

# Tailscale · Software Engineer, Networking (Dataplane) (research)
Stage and pay: stage not re-verified this run (eligibility passes on the stated pay); posting pay $163k-$226k (about 143-199 LPA). Remote (United States), open to hires outside its region per eligibility check; stretch is the contractor route if Tailscale will not hire in India.
Team: Dataplane Engineering (client connectivity, subnet routers, exit nodes). Public code: github.com/tailscale/tailscale (Go).
Fit from KB (sweep read, all areas): proj-hft.02 AF_XDP/eBPF ingress and zero-copy FIX parser; proj-hft.01 C++20 lock-free engine; exp-guaq.13 host-networking outage post-mortem (UDP ports); bare-metal Linux ops.
Real gaps, stated honestly: Go (a must), NAT traversal, WireGuard/VPN, routing; no evidence in any KB area (ledger, dossiers, legacy inventory searched). Seniority: "significant experience" is a stretch at graduate level.
people_todo: LinkedIn people search: company Tailscale, keywords "dataplane" OR "magicsock" OR "netstack"; read recent commits in tailscale/tailscale (wgengine, net/) via `python jobhunt/people.py repo tailscale/tailscale --path wgengine --domain tailscale.com`. Names from public commits only, verify on LinkedIn.

## Named contacts (public sources; verify on LinkedIn before sending)
- **Jordan Whited**: wgengine/wgcfg and magicsock commits (wireguard-go bumps, UDP/crypto queue sizing); jordan@tailscale.com is on his public commits. Source: github.com/tailscale/tailscale/commits (wgengine/wgcfg)
- **James Tucker**: magicsock UDP read feedback, netstack deadlock fixes; 9 commits in wgengine, 35 in ssh. Source: github.com/tailscale/tailscale/commits (wgengine/magicsock)
- **Alex Valiushko**: multi-queue TUN and UDP sockets in magicsock/tstun (Nov 2026). Source: github.com/tailscale/tailscale/commits (wgengine/magicsock)
