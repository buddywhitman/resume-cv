---
type: note
title: "data room"
---

> Part of the GTM pack, issue #228. Index: [README](README.md).

# Data room checklist

One folder per section, read-only links, versioned, with an index file that says what changed
and when. "Source" says where the content comes from; items marked FOUNDER cannot be
generated from the repo.

| # | Section | Item | Source | State |
|---|---|---|---|---|
| 1 | Corporate | Certificate, cap table, SAFEs/notes, founder and IP assignment, option plan | FOUNDER | open |
| 2 | Corporate | Board and shareholder approvals, registered office | FOUNDER | open |
| 3 | Financial | Model and assumptions | [financial-model.md](financial-model.md) | structure done |
| 4 | Financial | Billing export, MRR, churn, refunds | billing provider | open |
| 5 | Financial | Bank statements, burn, cost ledger by vendor | FOUNDER | open |
| 6 | Traction | Metrics ledger (dated) and cohort tables | `scripts/audits/metrics_ledger.py` | ledger done, cohorts to build |
| 7 | Traction | Pipeline, pilots, letters of intent, references | FOUNDER | open |
| 8 | Product | Screens, demo script, roadmap (issue #78) | repo | draft |
| 9 | Tech | Architecture, ADR index, test suite and CI status, incident log | docs/ARCHITECTURE.md, docs/adr | exists |
| 10 | Tech | Security posture, access control, backups, DR | FOUNDER + repo | open |
| 11 | Data | Method paper, restatement log, coverage report | to write from the code and handoff | to build |
| 12 | Data | Provenance, source rights review, agreements | [ats-terms-review.md](ats-terms-review.md) | in progress |
| 13 | Data | DDQ answer bank | [ddq-answer-bank.md](ddq-answer-bank.md) | draft |
| 14 | Legal | Terms, privacy policy, DPA, subprocessors, trademarks, domains | repo + FOUNDER | partial |
| 15 | Legal | Data licences, SmartRecruiters agreement | `[STATUS: requested, pending]` | in progress |
| 16 | People | Bios, advisors, hiring plan, key-person mitigation | FOUNDER | open |
| 17 | Market | Sizing workings, competitor table with sources | [high-finance-research.md](high-finance-research.md) | partial |
| 18 | Risk | Risk register and mitigations | to write | open |

## Rules
- Nothing enters the room that is not dated and attributable.
- Numbers are regenerated, not edited; the room's index lists the ledger run it used.
- Redactions are noted; the same room serves every investor and every buyer's diligence team.
- Access log is kept; links expire.
