# ACTIVE STATE

## Current goal (2026-11-06) - random-roles bug + degraded/failing targets
Users (e.g. "nikhil samtani") who picked Bengaluru get unpersonalised roles and no "similar roles"
card. Code fix written, UNTESTED and UNCOMMITTED (shell classifier was unavailable all turn).
Then fix degraded/failing targets (target_health). Handoff: .agent/HANDOFF_EDGE_OUTAGE.md (Nov 5 context).

## Root cause (from code; not yet confirmed on Nikhil's data)
/api/jobs ranks with the CLIENT-sent `user_prefs` (dashboard.py ~6688), not the saved profile. A profile
with no answers => no exact sections => no card, random roles. Client sent the blank default when the
profile fetch failed (only a clean 503 was retried; 5xx / network error fell through).

## Key files (uncommitted edits)
- scraper/dashboard.py: PROFILE_ANSWER_KEYS, profile_has_answers, feed_prefs_for_request (before
  digest_feed_for); /api/jobs select now returns users.id and calls the fallback
- scraper/dashboard_template.html: loadProfile retries on r.status >= 500 and in .catch (3 tries)
- scraper/tests/test_feed_saved_profile_fallback.py (new), tests/test_db_outage_handling.py (5xx wording)

## Next steps
- [ ] Run: python -m unittest tests.test_feed_saved_profile_fallback tests.test_db_outage_handling, then
      python tests/run_fast_tests.py (from scraper/; timing test test_tagging_a_long_posting flakes under load)
- [ ] Confirm on prod: Nikhil's saved profile (users/user_preferences) + feed events (PostHog/Axiom)
- [ ] Branch + PR (CI restored, path-filtered); merge; CI deploys; verify /healthz and a real feed
- [ ] Pull degraded/error/timeout rows from target_health, fix each class, re-run, record findings
- [ ] Comment on the relevant GitHub issue (search first); update this file

## Invariants
- Edge: ssh buddywhitman@192.168.1.200; dashboard :8050 (/healthz); never delete ~/guaq-ai/scripts/
- Browser default profile pre-ticks employment_types ["full_time"]: never count it as an answer
- Onboarding match counter sends user_prefs={} on purpose: fallback must leave it alone
- Actions quota 3,000/month: 2 min/PR run, ~10 min/deploying push; deploy_manual.sh is the fallback
- Never construct DB() on prod for tests; stage explicit files (another tool may auto-commit here)

Handoff files still live: .agent/HANDOFF_EDGE_OUTAGE.md
