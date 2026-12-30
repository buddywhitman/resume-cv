---
type: note
title: "outreach messages and send order"
---

# Tailscale, Networking (Dataplane): outreach (DRAFT, nothing sent)

No contact names yet: fill <first name> from people_todo in research.md. Apply on Greenhouse first, then one note.

## LinkedIn note (<=280 characters)
Hi <first name>, I wrote an AF_XDP/eBPF kernel-bypass UDP path and a zero-copy FIX parser (8.3M msg/s) in C++. Applying to Dataplane. Honest gaps: no Go, no NAT traversal yet. I'm in India: do you hire there, or via contractor? Grad July 2027.

## Email (subject <=7 words): Dataplane, kernel-bypass UDP
Hi <first name>,

I'm applying for Software Engineer, Networking (Dataplane). I wrote an AF_XDP/eBPF kernel-bypass ingress path and a zero-copy FIX parser (8.3M msg/s) benchmarked against a 1.37 µs recvfrom baseline, and led a post-mortem on a Docker proxy crash across 10K UDP ports.\n\nGaps: Go is a must and I have not shipped it, and I have no NAT traversal or WireGuard work. I live in India, so I would work as a contractor unless Tailscale hires there, and I graduate in July 2027. Résumé attached.

Pulkit

## Day-5 follow-up (<=50 words)
Hi <first name>, following up on my note about Networking (Dataplane). Happy to send a short write-up of my relevant work. Is hiring from India, or a contractor arrangement, possible?

## Notes to the named contacts (DRAFT, nothing sent; each <=280 characters)

**Jordan Whited** (243 characters)
Hi Jordan, I wrote an AF_XDP/eBPF UDP ingress path in C++, so your wireguard-go queue sizing work in wgcfg caught my eye. Applying to Dataplane. Honest gaps: no Go, no NAT traversal yet. Who is hiring on your team? India-based, grad July 2027.

**James Tucker** (252 characters)
Hi James, your magicsock UDP read-feedback and netstack queue-deadlock fixes are close to what I benchmarked with AF_XDP ingress against recvfrom. Applying to Dataplane. No Go yet, I would learn it on the job. Is a contractor route from India possible?

**Alex Valiushko** (234 characters)
Hi Alex, your multi-queue TUN and UDP socket work in magicsock relates to my kernel-bypass UDP path (AF_XDP, 8.3M msg/s parser). Applying to Dataplane; no Go or NAT traversal yet. Could I ask what the team values most in a first hire?
