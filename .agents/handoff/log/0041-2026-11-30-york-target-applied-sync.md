# 0041 - 2026-11-30 York/Target packet, Google marked applied, Apply Queue sync fixes

Owner asked for: a tailored résumé for a York Solutions (client Target) backend role from a LinkedIn message, why "I applied" never reached the tracker, and why the newest Google outreach notes were missing from the Apply Queue.

## York Solutions / Target (job 5663640b1b)
- Source is a recruiter message (Vishwa Pranay), not a posting page. JD pasted from the message into `jd.md`; added with `tracker.py add`, then `packet --force` (gate says no: the message asks 3-5 years; forced at the owner's request).
- Résumé: one page, backend track, Fettle (FastAPI/Postgres), Guaq (CI/CD, OAuth, Docker, Redis), MTTN (Spring Boot on Kubernetes), DCPR (Kubernetes/HPA). Facts from career-kb only. Gaps stated in `research.md`: no Jenkins, no GCP or Kafka claim, one Spring Boot bullet, about 1.5 years of production work against 3-5 asked, and the role wants a start in 2-3 weeks while the owner graduates July 2027.
- `outreach.md` is a reply draft to Vishwa (not sent) with the CTC lines left for the owner.
- Note: `read_jd` treats a cached `jd.md` as fresh only if `questions.json` exists, so a hand-written JD needs `questions.json` (`[]`) beside it.

## Google Student Researcher marked applied (2adc290756)
Owner said they applied. Recorded as applied via `applied_sync` (note says owner-reported; the click never reached the repository). Gmail tracking on, referral outreach "pending". The owner said "many others": no list given, so none recorded.

## Why the Apply Queue was stale (two causes, both fixed in code)
1. "I applied" clicks were written to `applied-inbox/` through the artifact's GitHub connector. That connector is gone, so no click ever arrived (the inbox on `jobhunt-state` has never held a file). The page now saves each click in its own `db` store (`applied` collection) and the scout reads it with ArtifactData and runs `applied_sync.py --events`. Added to the scout skill as step 0. Artifact capabilities changed from `mcp: github` to `db`.
2. `queue_page.py` read only `outreach.md`, so later files (`outreach-more-hosts-2026-11-25.md`, `outreach-messages-and-send-order.md`) never showed. It now shows every `outreach*.md`, newest first, headed by file name.
Not tested end to end: a real click in a browser.

## Third bug found while doing this: forced roles were undone by rechecks
`tracker.py check` rechecks `tailored` and `held` rows whose eligibility still lists a missing "needs" (a funding stage). A role the owner forced past a gate "no" was flipped back to `skipped`, so it left the queue and the mirror. This hit the York role within minutes and had already hit the SimForge ML inquiry (8743fc0eb4, restored to held). `packet --force` now sets `forced: true` and `check_pending` skips forced rows. The three forced roles (York 5663640b1b, SimForge ML 8743fc0eb4, Infineon 619918298c) are marked.
