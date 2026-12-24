---
name: jobhunt-publish
description: Rebuild and republish the owner's Apply Queue artifact from saved state, keeping its "I applied" data and never overwriting a newer page. Use for the "Apply Queue refresh" scheduled task, and as the last step of every job-hunt routine, including one that stopped early.
---
The Apply Queue is `https://claude.ai/artifact/T6ZuuDN6r3wkJ54NEtyvrU` (slug `d3549b56-efae-4216-b104-d3c20917ec79`, private to the owner). Nothing here needs the owner's computer or devices. Run from the `resume-cv` checkout on branch `beta` or newer (`git fetch origin && git checkout -B work origin/beta`); `main` still has the old page layout.

1. **Clicks.** List the artifact's `applied` collection with `db_list` (or ArtifactData) and write the documents' bodies as a JSON list to `/tmp/applied.json`. If the call fails, skip it and say so; the clicks stay in the store and the next run picks them up.
2. `pip install -q pyyaml && python jobhunt/publish_queue.py prepare --events /tmp/applied.json` (leave `--events` out when step 1 gave nothing). It pulls `jobhunt-state`, applies the clicks, pushes the state change, rebuilds the page into `/tmp/apply-queue.html` and prints the state stamp. `"ok": false` means state could not be pulled: stop and report; never publish a page built from a failed pull.
3. **Guard.** `get_artifact` for the live `version`, then `read_artifact` with `limit: 4`; save what it returns to `/tmp/live-head.txt` and run `python jobhunt/publish_queue.py guard /tmp/live-head.txt`. Exit 3 means the live page is already as new or newer: stop, and say "already current". Exit 0 means publish.
4. **Publish.** `publish_files` with `slug`, `base_version` set to the live version you just read, `files: [{as: "index.html", path: "/tmp/apply-queue.html"}]`. Do not pass `shared_live` while the artifact reads `owner`, and never change who can see it. A 409 means someone published in between: run steps 3 and 4 again once.
5. Report one line: the link, the number of roles ready, clicks applied, or why nothing was published.

The page is built by `jobhunt/queue_page.py` with no model calls. A page built by older code has no stamp and is always replaced.
