---
name: jobhunt-review
description: Weekly review of the job-hunt funnel. Measures applications, responses and interviews by role family, tier, source and résumé track, finds what is blocking applications, and proposes specific changes to config, targets and the knowledge base. Use for the "Job hunt - weekly review" routine or when asked how the job hunt is going.
---

# Job hunt: weekly review

The point is a higher callback rate next week, not a status report.

1. `python jobhunt/tracker.py init`, then `python jobhunt/tracker.py stats`. Load every job file under `.jobhunt-state/jobs/` with a short script for the numbers below.
2. **Funnel**, this week and all time: discovered → scored → packets passed gate → applied → acknowledged → assessment/interview → offer.
   Break applied → interview down by: tier (deep vs mass), role family, résumé track, source (board / employed / browser / manual), ATS, India vs remote vs abroad, and whether outreach was sent.
   With fewer than 30 applications in a bucket, say the sample is too small instead of drawing a conclusion.
3. **Blockers.** Group `held` roles by `hold_reason`. For each group give the fix:
   - "needs answer: …" → the exact entry to add to `career-kb/answers.yaml`;
   - "needs sign-in: …" → the site to sign in to in the browser;
   - JD blockers → whether the targeting rules should exclude those roles earlier;
   - gate failures (coverage, fill) → which KB bullets or skills are missing for that role family.
4. **Keyword gaps.** Across this week's `report.json` files, count terms under `jd_keywords_without_evidence`. The top 10 are either skills the candidate has
   but the KB does not record (propose the bullet or skill entry, to be confirmed by the user) or real gaps (name the cheapest proof to build, e.g. a small PR or project).
5. **Eligibility gate.** Count this week's roles by verdict and by the first `no`/`watch` reason. A reason that removes more than a third of an
   otherwise well-fitting family is worth a look: quote 3 postings it rejected and say whether the rule or the targeting should change
   (config `eligibility`). List `watch` roles whose start date has now come into range, and `needs_check` companies still without a funding stage.
6. **Targets.** Promote companies from `proposed_targets.md` that produced strong roles; demote targets with no eligible roles in 4 weeks. Propose edits to `jobhunt/targets.yaml` as a diff in the report; do not apply them.
7. **Overflow.** Roles capped by `per_company_open_cap` that are still open: note the count.
8. Write `.jobhunt-state/reviews/<YYYY-MM-DD>.md` with the tables and at most 5 recommended changes, each with the expected effect. `python jobhunt/tracker.py sync -m "weekly review"`.

Report to the user in ≤ 12 lines: the funnel in one line, what is working, the 3 changes worth making, and the decisions only they can make.

**Last step, always (also when you stop early, for example with no Gmail tools):** follow `.claude/skills/jobhunt-publish/SKILL.md` to refresh the Apply Queue artifact.
