---
type: note
title: "07 build plan"
---

# 07: Build plan

## Slices (each shippable, each behind the existing test style: pure-function unit tests, 0 DB dependency)
1. **KB format + `kb lint`** (02): schema, invariants, grades. Extract from `jobhunt/kb.py`.
2. **Import readers** (01): GitHub, résumé file (extend `resume_parser`), LinkedIn export ZIP, ORCID/Crossref; Observation store; reconciler; `import-report.md`. Golden tests: fixtures per reader, a conflict case (25TB/50TB), idempotent re-import.
3. **Tailor** (03): lift `tailor.py` with the profile in place of `config.yaml`; PDF render via the existing LaTeX/HTML path; report.json contract.
4. **Eligibility + gates** (04): `profile.yaml` -> verdicts; wire to the Employed feed so a user's saved profile ranks and gates real postings.
5. **People + outreach** (05): source adapters (posting, blog bylines, arXiv/Crossref authors, GitHub reviewers), length asserts.
6. **Surface**: CLI (`employed kb import|lint|tailor`), API (`/v1/kb`, `/v1/tailor`), MCP tool, onboarding flow reuse (resume import already pre-fills the wizard), dashboard "My résumé" tab.

## Determinism contract
No network call during `tailor`; only importers fetch, and they cache raw responses by hash so an import can be replayed offline. Tests assert byte-identical output for identical input.

## Privacy and compliance
- Data minimisation: fetch only identifiers the user supplies; store tokens never.
- Per-user storage, export and one-call delete (DPDP/GDPR style); see `docs/compliance/README.md`.
- No scraping of LinkedIn or any login-walled site; LinkedIn only via the user's own data export. Respect each API's terms and rate limits (GitHub, ORCID public API, Crossref polite pool).
- The system never submits applications or sends messages.

## Risks
- Résumé parsing quality varies by layout: mitigated by the import report listing what was not placed and by letting the user edit YAML or a form.
- Users with thin evidence: the gap report becomes a "what to build next" list, not padding.
- Over-trust: every page prints its own coverage and gap list so the user sees what was left out.

## Open decisions for the owner
Name and tier (free import + lint, paid unlimited tailor?); hosted storage vs local-only first; whether outreach (05) ships in v1 or later.
