---
type: note
title: "ROUTINE"
---

# Weekly labelling routine (600 packets)

What the scheduled Claude session does each week. The session is an **offline annotator**: it writes a
labels file for humans to adjudicate. The product never calls a model.

## Pipeline

1. **Packets arrive.** The laptop (`ops/laptop/drain.py`, step `packets`) writes
   `research/packets/YYYY-Www.jsonl` (15 dev personas × 40 = 600 packets) and someone commits and pushes it.
   Packets contain posting text, so they live only in this private repository.
2. **The session runs** (weekly, after the packets file exists). Prompt:

   > Read `research/labeling/ROUTINE.md`, `scraper/personabench/RUBRIC.md` and this week's
   > `research/packets/<week>.jsonl` (the newest file without a matching labels file). Label every packet in
   > batches of 20 using one subagent per batch (model: haiku), each told only the rubric and its 20 packets.
   > Write `scraper/personabench/labels/<date>-llm-r1.jsonl`, one JSON object per line:
   > `{"persona","job_id","eligible","grade","by":"llm:<model>@r1","note"}`. Validate every line with
   > `personabench.labels.validate`; re-run any batch with invalid lines once, then list what is left.
   > Open a draft PR with the labels file. Do not edit packets, rubric or code.

3. **Humans adjudicate** (required before any label is used for a result): every packet where the LLM
   disagrees with the rule-based oracle (`oracle` field in the packet), plus 10% drawn uniformly at random
   from the week. Corrections go in `<date>-human-<who>.jsonl` (human labels override LLM labels).
4. **Record** agreement (LLM vs human, LLM vs oracle) in `research/EXPERIMENT-LOG.md`.

## Rules for the annotator

* Eligibility first, from what the posting states; a guess is never a reason to say ineligible (rubric).
* Use only the persona text and the posting text in the packet; do not look anything up.
* Say so in `note` when the title is ambiguous or the description is empty or truncated; do not infer.
* `eligible: false` implies `grade: 0`.

## Budget

600 packets ≈ 0.7M input and 22k output tokens, ≈ 30 subagent batches. If a week is skipped, do not double up:
the rotation moves on (`personabench.grid.week_slice`).

## Dev only

The weekly slice draws from the **dev** side of the frozen split. Test-split personas are labelled once, in a
separate, deliberate pass before the final evaluation, never in this routine.
