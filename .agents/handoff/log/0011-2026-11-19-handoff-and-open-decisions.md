# 0011 · 2026-11-19 · handoff snapshot and open decisions

Previous: [0010](0010-2026-11-19-scout-canonical-grad.md)
Where: cloud operator session `session_01HrSrR4w19v4x7kUJBZ5URU` (long-running; the owner is clearing it).

## State of the machine
- On `main`: the job-hunt machine (#263) and the gate fixes (#277: "Bonus if" list items, level-tagged years). Selftest passes. Gate rule: reject 3+ years, range judged by its top number.
- State branch `jobhunt-state` at the latest scout sync: 155 packets ready, 9 with outreach, 47 roles waiting on a funding stage. Apply Queue artifact republished 2026-11-19 (version 9).
- Scheduled routines: scout (every ~12 h, runs from `main`), inbox (needs Gmail search/read, see README gotchas), weekly review.

## Open decisions for the owner
1. **Google Student Researcher (`2adc290756`) is due 2026-12-04.** Apply; send the first outreach email (Netrapalli, then Shanmugam, then Jain). Weekly hours is a HOLD in `answers_custom.json`.
2. **Rox, Backend Platform Engineer BLR (`121f3427c2`)**: deep-prepared; find a Bengaluru engineer (people_todo), send the note, apply.
3. **Canonical Graduate Software Engineer, Open Source and Linux (`3442bef92d`)** is in overflow behind two ready Canonical packets. Better fit than `59489850b8`; swap if agreed (`tracker.py set 59489850b8 status=overflow`, `packet 3442bef92d`).
4. **Certifications (new):** the owner says they hold AWS and Anthropic architect certifications. `career-kb/` has no record of either. Before any résumé or form uses them, the owner supplies the exact credential names, levels, dates and verification links; add them to `claims/ledger.yaml` and `entries.yaml`, then re-tailor. Never write a certification from memory of a chat line.
5. **Applied AI Architect roles in India** (checked 2026-11-19, posting text read): Anthropic ×4 (Bangalore ×3, Mumbai; each asks 10+ years of customer-facing technical experience), OpenAI Delhi (no number, but "CTO of your book of business": senior, significant customer-facing experience), OpenAI Partner-AWS (8+), OpenAI Manager (10+). These fail the experience gate and are senior by design; certifications do not stand in for the years. Only route: a referral, or wait for a graduate-level customer-engineering role. Not queued.
6. Anthropic India also lists a Regional Research Economist (Bangalore) and an Enterprise AE (Mumbai): not technical-entry-level. Mistral has no India postings (Ashby board `mistral.ai`: Paris, Palo Alto, London, New York, Munich, Seoul, Singapore, ...). Neither OpenAI nor Anthropic shows entry-level technical roles for India work authorisation today.

## Next for an agent
- Read the owner's answer on 3 and 4 first; otherwise run the scout and look for roles with a real KB match.
- Fix the parser gaps listed in README gotchas (master's-only, residency sentences, Gem employer resolution) on a branch with a selftest case each, as a draft PR.
- Wire ISC/ICSE scores into `forms.py`; draft the recurring form holds once the owner answers.
- Unmerged handoff branches `scout-log-0006`..`0010` are superseded by this PR (it carries every log).
