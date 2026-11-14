> [!note] TXT · 57 KB · modified 2026-10-15 · shared/sync/targets-sync/docs/sprint.txt

[Open in Seafile](https://drive.guaqai.me/lib/6a4e2c79-3510-4dfa-9f5b-da6efdff4693/file//sync/targets-sync/docs/sprint.txt)

```
# SPRINT STATUS - updated 2026-09-29

Handoff doc. A new session (or a different model) should be able to read only this and
know what is done, what is not, and which traps have already cost time.
[x] done AND verified against prod/a real browser · [~] partial, gap named · [ ] not started.
The raw requirements this sprint came from are preserved verbatim at the bottom.

================================================================================
2026-09-29 - onboarding friction Stages 2-4, hero video take 2
================================================================================
[x] Onboarding friction Stages 2/3/4 (docs/onboarding-friction.md) - implemented directly
    from the doc's own proposal rather than waiting on Stage 0's telemetry, which had only
    just started collecting data and would take too long to accumulate a real sample.
    Stage 2 (merged stage/education/grad sentence screen): resolved the tension the
    2026-09-27(5) entry flagged against this exact idea - steps() still lists stage/
    education/grad/exp as separate step keys (editProfileStep's per-field jump and
    test_onboarding_ux_fixes.py's if (k === "stage") boundary both still work
    unmodified); the merge is a RENDER decision only, gated by mergedStageActive() to a
    fresh forward pass (not an edit, not a Back-revisit).
    Stage 3 (live match count): obMatchQuery() reuses the feed's own filterQuery() params
    (the ones build_scored_jobs actually applies in SQL) rather than user_prefs (ranking
    only, never row count) - debounced 400ms with an AbortController plus a response
    sequence number, so a slower older reply can never overwrite a newer count.
    Stage 4 (progressive nudges): one dismissible banner at a time (never a modal),
    dismissals persisted so a declined nudge never reappears; three real triggers
    (saved>=3 in one category, scrolled past >=40 impressions of unpicked cities, opened
    a visa-sponsored role) each writing a real preference through the same
    /api/user/onboarding endpoint finishOnboard() uses.
    32 new tests (tests/test_onboarding_stages_2_3_4.py); full CI list green (1566 tests).
[x] Hero video, take 2 - the first pass (previous entry, same day) fixed the cropping bug
    but reused e2e_bypass/dev_admin with uniform pacing, which read as flat/boring. This
    pass: a genuinely fresh account created via the Clerk CLI (clerk users create),
    signed in through Clerk's real hosted UI (the dev-only +clerk_test fixed-OTP
    convention, not a backdoor), the real resume-upload shortcut with
    master/pulkit-kumar-swe.pdf, non-uniform pacing (a work-authorisation screen that
    turned out to hold for ~97s of real dead network/render time got trimmed to a beat;
    the feed and payoff detail pane got the real screen time), a brand title card, two
    captions, and crossfades between cuts - all via ffmpeg (drawtext with an explicit
    fontfile= to route around fontconfig not being set up here; xfade for the
    transitions), no new tool installs needed. Net ~53s, still exactly 1280x720. Both
    demo Clerk users deleted afterward (clerk api /users/{id} -X DELETE - needs
    MSYS_NO_PATHCONV=1 in Git Bash, which mangles a leading / into a Windows path).
    FOUND IN PASSING, NOT FIXED (out of scope for a video task): job card titles/
    locations render raw HTML entities in some real listings (&amp;, &#x2F; shown
    literally instead of & / /) - worth a follow-up on the feed card templating.
[x] Renamed the npm package guaq-mcp -> employed-mcp (bins: employed-mcp, employed)
    to match the actual product name; plain employed was already taken on npm by an
    unrelated package. Confirmed byte-identical --help output vs. the raw Python script
    before renaming.
[x] Packaged the CLI as an installable Claude/Codex Agent Skill
    (scraper/skills/employed-jobs/) - installable today via npx skills add
    buddywhitman/resume-cv --skill employed-jobs, no separate publish step. Every
    worked-example command in its SKILL.md verified against the live API.

================================================================================
2026-09-28 (2) - hero video re-recorded, npm/npx MCP+CLI packaging
================================================================================
[x] Hero video re-recorded. Real Playwright capture (1280x720, exactly the hero
    container's 16:9 aspect-ratio, so object-fit:cover never has to crop anything -
    that was the whole "too zoomed in / cropped borders" complaint) of the actual
    product against a local dashboard.py: onboarding (stage -> work-auth -> location ->
    grad-year screens, real pauses between steps) then the feed's filters pane
    (visa-sponsorship route, city chips) landing on a 98%-match role's detail pane.
    ~50s, encoded with ffmpeg (h264, ~980KB) - deliberately longer/slower than the old
    7.7s clip per the brief ("too fast for human understanding"). New poster frame
    pulled from the capture itself (shows the filters pane + visa-sponsorship option),
    replacing the old static hero-product.jpg-derived one. tests/test_landing_hero_media
    still passes unchanged (it doesn't assert content, only that the video/poster
    elements and preload wiring exist).
[x] npm/npx packaging for the MCP server + CLI (guaq_mcp.py/guaq_cli.py) - see
    scraper/npm/employed-mcp/. npx employed-mcp / npx employed now work with no manual
    curl-the-files step; the Python client itself is untouched (still stdlib-only,
    still fetchable directly from /docs for anyone who'd rather not use Node). Publish
    pipeline is a GitHub Release (tag employed-mcp-v*), not push-to-main - see that
    directory's PUBLISHING.md for the one-time npm token setup and the per-release
    steps. Renamed from the working title guaq-mcp to employed-mcp/employed to
    match the actual product name (plain employed was already taken on npm by an
    unrelated package); confir
```
