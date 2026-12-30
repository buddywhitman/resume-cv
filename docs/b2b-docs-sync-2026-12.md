---
type: note
title: "b2b docs sync 2026 12"
---

# B2B docs, MCP and skills sync, 2026-12-09

Pass 1 (main at `5589703d`). Pass 2 is due after #422 (NSE mapping), #441 (hiring signals), #484 (investor gaps) and the perf PR merge; the checklist is at the end. Live numbers come from `docs/gtm/metrics-ledger-2026-12-09.md` (read-only prod, 12:44 UTC) and `llms.txt`.

## How the audit was done

The 50 names in `dashboard.INTEL_API_DOCS` were checked against every surface that lists them: `openapi.json`, `/docs`, `llms-full.txt`, `llms.txt`, `guaq_mcp.py`, `audience_access.py`, `help_content.py`, the docs, the skills and the plugin bundle.

## What was stale, what changed

| Area | Was stale | Now |
|---|---|---|
| MCP `hiring_intel` (`guaq_mcp.py`) | `news` missing from the enum; `lm_concept_check` and `lm_skill_tree` had no params or text; `lm_skill_groups` params (`area`, `per_group`, sort values) missing; no word on audience gating or on the endpoints other tools serve | `news` added with `topic`; params and descriptions for the concept, skill tree and skill groups calls; 403 `audience_forbidden` / `workspace_pending` stated; the seven endpoints served by `search_jobs`, `count_jobs`, `company_profile` and `market_signal` named |
| `openapi.json` | 403 said only "Not an organisation seat"; `/v1/meta` had no `freshness` | 403 lists the three bodies; `MetaResponse.freshness` and its description |
| `/docs` (`DOCS_HTML`) and `llms-full.txt` | No audience paragraph, no `workspace_pending`, no `freshness` in the `/v1/meta` example, web-only POST routes unlisted | Audience paragraph (error bodies, `GET /v1/intel` visibility, `POST /api/intel/syllabus/parse`, `/coverage-request`, POST forms of four endpoints); `freshness` example and paragraph |
| `llms.txt` (`b2b_pages.llms_section`) | Hand-written list of `lm_*` endpoints from before the universities and picker work | Built from `audience_access`, so it cannot drift: per-audience lists plus the shared set |
| Public numbers (`b2b_pages.FACTS`) | Ledger date 2026-12-02: 652 tickers, 53.1%, 20,946 export rows, 328 symbols | 699, 54.3%, 22,791, 330, dated 2026-12-09 |
| Help guides (`help_content.py`) | API tables lacked 11 endpoints (`lm_unit`, `lm_match`, `lm_skill_groups`, `lm_programme_compare`, `lm_resolve`, `lm_search`, `lm_portfolio_skills`, `lm_concept_check`, `visa_series`, `visa_breaks`, `lifecycle`); `RECHECK` waited for branches that had merged | API tables extended; `RECHECK` rewritten for the merged state |
| `docs/b2b-personas.md` | No per-audience endpoint index; six endpoints undocumented anywhere in `docs/` | "Endpoint index by audience" table, generated from `audience_access` and `INTEL_API_DOCS` |
| `docs/dashboard.md`, `docs/mcp-connector.md` | No statement of what keeps the surfaces aligned or of the MCP split | Drift-guard paragraph; "hiring_intel and the audience gate" section |
| Skills and plugins | No skill for the B2B API; `employed-jobs` mirrors had drifted | New `hiring-intelligence` skill (SKILL.md, `references/endpoints.md`, `references/workflows.md`) in `skills/`, `scraper/skills/`, `.codex/skills/`, `.agents/plugins/employed/skills/`; `employed-jobs` mirrors resynced; plugin 1.4.1 -> 1.5.0; npm `employed-mcp` 1.3.0 -> 1.4.0 (prepared, not published) |
| GTM pitch numbers (`docs/gtm/**`) | 676,980 / 687,596 postings, 13,725 / 13,869 boards, 698 tickers, 175 scopes, 62-80 panel days, 16,691-row export | 753,788; 14,129; 699; 176; 86 days; 22,791 rows. Detail: the side-session notes `docs-gtm-changes.md` |
| `docs/ingestion.md`, `docs/mission.md`, `CLAUDE.md` | "~5,000 known employer boards"; no cadence per reader; no custom_site budget, retire-unconfirmed or reader inventory | Catalogue figures with what each counts (15,078 catalogue, 14,129 with a live posting, 22,169 employer strings); cadence; custom_site 200 s budget; retire-unconfirmed; reader inventory |

## New guards (tests)

- `tests/test_b2b_docs_sync.py`: every endpoint is in the MCP enum or has a named alternative tool; `openapi.json` enum equals `INTEL_API_DOCS` and carries the 403 bodies and `freshness`; `/docs`, `llms-full.txt` and `llms.txt` name every endpoint; `docs/b2b-personas.md` lists every endpoint; every endpoint is classified for audiences.
- `tests/test_help_pages.py`: every endpoint is in a guide's API list or on a stated skip list; `RECHECK` entries are well formed (replaces the test that required three branch names).

## Deliberately left

- `POST /api/intel/syllabus/parse` and `/coverage-request` have no MCP tool: a file upload and a write on the organisation's behalf. Stated in `docs/mcp-connector.md`.
- No `hiring_signals`, NSE mapping or investor-gaps text yet: those PRs are open.
- Older ledgers (2026-10-16, 11-15, 12-03) and outreach batches stay as dated records. Skills, size-band, dataset-size and entitlement figures have no newer measurement and keep their 2026-11-15 date.
- `docs/ingestion.md` city before/after table is as of 2026-12-08; it needs `city_coverage.py` after two full read cycles.
- `NPM_PIN` stays at 1.3.0 until npm 1.4.0 exists.
- `help_content.RECHECK`: the Help button at 360 px and the picker steps were not re-driven in a browser.

## Owner-only publishing (not run by any agent)

1. Merge this PR (the npm package packs `guaq_mcp.py` from `main`).
2. GitHub Release `employed-mcp-v1.4.0` (CI runs `npm publish`).
3. Set `NPM_PIN` to 1.4.0 in `plugins/scripts/build.py`, run `python plugins/scripts/build.py write`.
4. `plugins/scripts/sync_public_repo.py --push`, tag the public repo v1.5.0.
5. `mcp-publisher publish` with `REGISTRY_VERSION` 1.5.0.
6. Rebuild the OpenAI and Claude directory zips and resubmit if the sixth skill should show; bump `MS_VERSION` first for Microsoft.

## Pass 2 checklist (after the open PRs merge)

- [x] #441 (endpoint is named `signals`; done 2026-12-09, caught by the drift tests): add `signals` to `INTEL_API_DOCS` consumers: MCP enum and params, `audience_access` (public markets), openapi enum, `/docs`, `docs/b2b-personas.md` table, `hiring-intelligence` skill and `help_content` (public markets guide). The drift tests fail until each is done.
- [ ] #422 (merged; ledger rerun deferred, see below): refresh ticker counts (`b2b_pages.FACTS`, GTM) from a new ledger run (`scripts/audits/metrics_ledger.py`); check `docs/ingestion.md` and `docs/b2b-personas.md` mention NSE mapping.
- [x] #484 (merged 2026-12-09): web-only `coverage-status` and domain input added to `/docs`, `docs/b2b-personas.md`, `docs/mcp-connector.md`; `lm_peers` size-normalisation is described in `docs/b2b-personas.md` by that PR. Skill text checked below.
- [ ] Perf PR: `docs/dashboard.md` cache and warm-loop notes.
- [ ] Re-run the ledger and refresh the numbers table in `docs/gtm/` if more than a few days have passed.
