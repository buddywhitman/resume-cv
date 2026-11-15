# 0001 · 2026-11-15 · deep prep standing order, vault mirror, handoff chain

Previous: none (chain starts here; earlier history is in `jobhunt/HANDOFF.md` and the state branch's commit log)
Where: cloud operator session `session_01HrSrR4w19v4x7kUJBZ5URU` (runs the scheduled scout, inbox and weekly review)

## Owner's instruction (2026-11-15)
"Deep-prepare the Google Student Researcher packet now and always deep prepare everything possible in advance … you have my approval for everything;
keep saving all files and packs across the personal and kb folders in relevant company folders; maintain a separate handoff chain so cloud work can be picked up by local agents."

## Done
- Google Student Researcher 2027 (`2adc290756`, deadline 4 Dec, rolling): deep-prepared. Hosts: Praneeth Netrapalli and Prateek Jain (Tandem Transformers, speculative decoding),
  Karthikeyan Shanmugam (causal representation learning). Résumé override leads with inference + causal research; `answers_custom.json` (one HOLD: weekly hours);
  outreach (2 emails, 1 LinkedIn note); one-page notes `note_speculative_decoding.md`, `note_causal.md`. Folder: `personal/research-govt/google/student-researcher-2027-2adc290756/`.
- Earlier today in the same session: ElevenLabs Studio (`9f7ae8eda3`), ElevenLabs Payments (`1c8c341511`), Harvey Data & Evals (`31f993889b`) deep-prepared. Cerebras (`1a2b8b178b`, worked example) marked deep_ready.
- New `jobhunt/vault_export.py`: mirrors live packets to `personal/`, company dossiers to `career-kb/companies/`, regenerates `STATE.md`; `--push` commits to `vault.branch`.
- New `.agents/handoff/` (this chain). Pointers added to `CLAUDE.md`, `AGENTS.md`, `jobhunt/HANDOFF.md`, `jobhunt/VAULT_CLAUDE.md`.
- Scout skill gains a final step: deep-prep the top roles and export the vault on every scheduled run.

## Decisions
- Vault mirror goes to the job-hunt PR branch (`ccr-bbdaea4d-ppxkry`, PR #263), which routines already check out; never `main`. After the merge, set `vault.branch` to a new branch with its own PR.
- One folder per company: the company's top-ranked role picks the category; an existing owner folder is reused when it is the only one for that company.
- Harvey RL (`49c270f8ea`) stays held: the posting requires hands-on LLM post-training the KB cannot evidence.

## Next
1. Owner: apply to Google Student Researcher now; send the Netrapalli email the same day (see the folder's `outreach.md`). State weekly hours for the form.
2. Agents: work down "Deep tier still to prepare" in `STATE.md` (Anthropic Fellows, Harvey Infrastructure, OpenAI Founding Full Stack, SambaNova, …).
3. Still blocked: Gmail search/read/draft tools in the cloud session; local apply and browser routines never run.
