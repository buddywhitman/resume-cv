# 0005 · 2026-11-16 · scheduled scout run, gate parser fix

Previous: [0004](0004-2026-11-16-gate-forms-names-merge.md)

- Scout ran (no Employed API key: direct board readers). 130 packets ready, 36 roles need a funding stage.
- Open-web search (5 queries) found little new; intake of DevRev and Lightning AI added nothing eligible (Lightning: Singapore on-site).
- Funding recorded: MeltPlan (Seed $10M), Kalepa (Series B $75M), Finpilot (Series A $10M), geniosAI (Series A $19.1M), Mercedes-Benz (established). Nothing public for Mactores, EduRun, Emergn.
- **Gate bug found and fixed (branch `jobhunt-gate-bonus-fix`, draft PR):** a list item starting "Bonus if ..." was read as a "Nice to have" heading, so every later requirement counted as optional. LangChain Deployed Engineer ("Minimum experience of 3+ years") had passed. Scan of all live packets: LangChain was the only one affected; it is now `skipped`. Until the PR merges, routines run the old parser on `main`.
- Deep prep NOT done this run: the top of "Deep tier still to prepare" is weak fit (Tailscale security infra, OpenAI US-remote infra security, Qualcomm ASIC validation, Anthropic Fellows needs US/UK/CA authorisation). Next agent: pick a role with a real KB match instead of working strictly by score.
