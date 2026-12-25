# Handoff — default
_Last updated: 2026-12-25T02:55:00Z · Tool: claude-code · Session: default_

## Active Task
v1.8.9 is live. Work the open issues into `beta`; do not release until the owner says so, and do not hand-patch the edge node.

## Current State
**Done:**
- #817 (maps, campus, organisation pages, Back fixes, SEO thresholds and hub prewarm, GA/GTM removed, new Clarity project, Gmail tracker behind `GMAIL_TRACKER=1`) merged to `beta`; beta deployed.
- Release PR #821 (v1.8.8, notes written) merged to `main` as `d69fb26f`.
- Before that, deployed to production by hand at the owner's request (`scripts/deploy_manual.sh` from a throwaway clone on the owner's laptop): campus default view is HoD/dean (`scraper/campus.py` `page_body`), universities hero is View live demo / Walkthrough / Start with a free trial (`scraper/b2b_pages.py` `audience_page`, `scraper/demo_videos.py` `decorate_landing`), `/campus` removed from the section nav.
- Repo variable `CI_HOSTED=true` set (owner approved): integration and browser tests run on GitHub's hosted runners. Undo: `gh variable delete CI_HOSTED -R buddywhitman/resume-cv`. The laptop runner missed the phone TBT budget three runs running.
- `Guaq-AI/guaq#1` and `buddywhitman/career#10` merged. Dodo India Pro yearly set to ₹1,499.
- Edge node: image rebuilt, datasets timeout 90 min (also in `ops/edge-node/bin/maintenance.sh`); owner ran `ops/edge-node/install.sh`.
- Alumni group-chat message drafted and delivered in chat (latest version has section hooks and links).

**Verified live (15:47–15:52 UTC):** deploy run `51615495889` green; GitHub Release v1.8.8; `/campus` opens on HoD; universities hero has its three buttons; no Google Analytics, Clarity `zy20d3rnq1` present; `/employers` has a meta description; India yearly Pro ₹1,499, Ultimate ₹7,670.40. Cloudflare held the old `robots.txt` (24 h max-age), so that one URL was purged; purge it again after any robots change.

**In flight:**
- This file, on `ccr-5089bde5-kd2jed` at the owner's request (draft PR #822 to `beta`).

**Tried and rejected:**
- Scheduling a check-in (`send_later`) — refused for this session since the computer was connected; rely on PR events and waiting commands.
- Perf budget change — not done; the failures were runner speed (68/66/0 ms locally against 300).

## Next Steps
1. #826: make a release deploy with no hand steps (image rebuild, `ops/` install, root-owned `scripts/`, cache purge).
2. Confirm the daily maintenance run passes `datasets`.
3. Then #829, #830, #827 and the older backlog. The list of 2026-12-25 covers issues #826 to #834.

## Key Decisions
- **Decision:** ship the owner's urgent page changes by hand, then release normally · **Why:** owner needed a shareable link before CI finished · **Alternative considered:** waiting for CI (about an hour).
- **Decision:** `CI_HOSTED=true` rather than editing the workflow · **Why:** reversible, deploys stay on the edge node · **Alternative considered:** removing `CI_RUNNER`.
- **Decision:** patch releases only · **Why:** owner standing order.

## Open Questions
- [ ] Alumni message says a 30-day pilot; `/campus` says 90-day. Change the page?
- [ ] Brevo key is not in the edge `.env`. Owner was given a one-line `ssh` command to add it at a hidden prompt, then should rotate the key pasted in chat.
- [ ] Search Console: owner to send screenshots of the shared drilldown page and of Security & Manual Actions (clicks fell on 20 Dec; no deploy that day).
- [ ] Gmail tracker: owner to enable the Gmail API, add `gmail.readonly` (restricted scope) on the consent screen, then `GMAIL_TRACKER=1`.
- [ ] Co-founder's note says 3,000+ users; the database had 1,402 accounts (PostHog 5,292 visitors since 1 Oct).
- [ ] Earlier: campus report opens by capability link, not org sign-in; Pune park list is from a 2023 directory.

## Working Environment
- Branch: `ccr-5089bde5-kd2jed` in `/home/user/work` · Base: `beta` (releases go `beta` → `main` via `promote-beta.yml`)
- Commands to run: `cd scraper && python tests/run_fast_tests.py`; `python tests/run_browser_e2e.py <name>` with `ENABLE_DEV_BYPASS=true` and `DATABASE_URL=postgresql://postgres@127.0.0.1:55432/job_alerts_ci`; start Postgres with `su postgres -c "/usr/lib/postgresql/16/bin/pg_ctl -D /tmp/pgqa/data -l /tmp/pgqa/log -o '-p 55432 -k /tmp -c listen_addresses=127.0.0.1' start -w"`.
- Known broken / skipped: none known in code. A leftover clone at `/tmp/employed-deploy` on the owner's laptop can be deleted.
- Changed files (`git diff --stat HEAD`):
  ```
  (clean)
  ```

## Context for the next tool (3-5 sentences)
Written by Claude Code for a fresh Claude session. The code is in `scraper/`; `resume-cv` is public, and business and career material otherwise lives in the private `Guaq-AI/guaq` and `buddywhitman/career`. PRs go to `beta` (draft, `ccr/ready_for_review`, label `full-ci`, squash auto-merge) using `gh api` REST only; never rebase or force-push shared branches, never skip tests, no model ids in commits, never read transcripts for credentials, and do not touch Workday 429 or staleness handling. The owner follows in the Claude app: send screenshots of UI changes, keep files under the working directory or scratchpad, and use they/them for people whose pronouns are unstated. The edge node is reached from the attached laptop with `ssh edge-node`; its app directory is not a git checkout.
