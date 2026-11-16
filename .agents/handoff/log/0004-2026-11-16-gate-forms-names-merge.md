# 0004 · 2026-11-16 · gate by top of range, standalone bullets, form answers, readable names, merge to main

Previous: [0003](0003-2026-11-16-scout-and-deep-batch-2.md)
Where: cloud operator session `session_01HrSrR4w19v4x7kUJBZ5URU`. Owner then cleared the session; everything needed is in this folder.

## Owner's requests and what was done
1. **Experience gate.** "Reject 2+ yoe (3 and above; 2-5 is not ok; 1-2, 0-2, 0-1 pass)". Cause of the Sarvam roles passing: the parser used the *lower* number of a range ("2-5" read as 2) and deep-tier roles were allowed up to 3.
   Now `eligibility.years_required` judges a range by its top number; one limit (2) for every tier; Employed's `yoe_min` estimate counts only when there is no readable posting text (it is often a default of 2: it wrongly dropped OpenAI Founding Full Stack before this was fixed). Selftest covers 2-5, 3+, 1-2, 0-2, 0-1, plain 2.
   Result: Sarvam ×2, Cerebras ML Systems (3+), Ema, Sia, Puma, Ditto and about 10 more are `no`; 6 more fell out on rebuild (Stripe "2-12+", Celonis "2-4", Mercury "1-4", Graviton "2-5"). Anyscale Ray Core ("at least 2 years") passes as a stretch and is back in the queue.
2. **Google bullets out of context.** Cause: follow-on bullets in `bullets.yaml` ("Benchmarked on…", "Published as…", "Shipped it on…") are stored as fragments and the tailor chose them on keyword score alone. Fix: `standalone` wording for 10 bullets (used automatically), `report.json → context_warnings` flags any left, deep skill step 5 requires it empty. All 127 packets were rebuilt (0 warnings). Google override rewritten (CTO lead bullet first; duplicate paper bullet dropped).
3. **Phone.** `+919003037804` is the form value (`answers.yaml identity.phone_e164`, `config.yaml profile.phone_e164`, `writing.md` rule 6, handoff README, deep and apply skills). The résumé header still prints `+91 90030 37804`.
4. **Canonical form answers useless / kernel question.** New `jobhunt/forms.py` maps every question a posting asks to `answers.yaml` and writes `form-answers.json` (ready / review / hold). Drafted `short_answers.os_kernel_low_level` (honest: no Linux-kernel contributions yet; STM32H7/FreeRTOS and CAN drivers, Zynq FPGA RTL, Cortex-A53 bootloader, AF_XDP/eBPF path, production Linux, SLURM/MPI, Triton/CUDA kernels). First test on Canonical's Junior Linux Kernel Engineer (`2c483fdf20`): 12 ready, 2 review, 8 hold.
   **Owner input still wanted** for recurring holds: high-school marks (ISC 93.8%, ICSE 96.8% are in `answers.yaml yc_application.test_scores` but not wired to `forms.py`), "own computer running Ubuntu", "meet in person 2-4 times a year", "how many companies in ten years".
5. **Readable names.** `personal/<category>/<company>/<role-title>/` with `Pulkit_Kumar_Resume_<Company>_<Role>.pdf`, `form-answers.json`, `company-and-team-research.md`, `outreach-messages-and-send-order.md`, `one-page-note-*.md`, etc. The tracker id is in each folder's README. The state branch keeps the tools' own file names.
6. **Merge.** PR #263 merged into `main`. The vault mirror now goes to branch `jobhunt-vault` (never main); open a PR from it when the owner wants the mirror on `main`. `jobhunt-state` is runtime state and stays its own branch by design.

## Next
1. Agents: continue STATE.md "Deep tier still to prepare". Roles rejected by the new gate drop out of that list automatically.
2. Wire the ISC/ICSE scores into `forms.py`; draft the remaining recurring holds once the owner answers them.
3. Owner: apply to Google Student Researcher (4 Dec) and send the first email. Gmail read/draft tools are still missing from cloud sessions.
