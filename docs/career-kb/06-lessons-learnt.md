---
type: note
title: "06 lessons learnt"
---

# 06: Lessons learnt (each is a rule in the system now)

| Failure in the owner's machine | Rule it produced |
|---|---|
| The same project quoted as 25TB / 50TB / 250TB across résumés | One ledger; numbers only via claim ids; conflicts surfaced at import, not at an interview |
| Drafts claimed a skill the KB did not evidence ("Go-style backends") | Terms without evidence go to the gap report; headline and extra_keywords are checked against evidence |
| A follow-on bullet printed without its subject ("it", "the same server") | `standalone` wording and a `context_warnings` gate that must be empty |
| Two bullets carried the same headline number | `variant_group`; report flags duplicates; pin one |
| A paper "under review" described as accepted with a venue | Closed status vocabulary; under-review never prints a venue |
| A certificate described more grandly than it was ("AWS Certified") | Credentials carry their exact issuer wording in the ledger |
| Tailoring from `bullets.yaml` alone missed better evidence in dossiers and derived metrics | `kb_sweep` over every KB area, automatic on deep packets |
| Cached posting text was a whole careers page full of navigation | Posting text must be cleaned to the posting; cache valid only if fresh and questions captured; failed refetch holds the row |
| Aggregator `yoe_min` disagreed with the posting's words | The posting's own words decide |
| Roles reported live that the employer had closed | Re-check the employer's board API before telling the user to apply |
| "Contact: <first name>" placeholders shipped | Named-contacts gate with public sources; honest "none public" |
| Outreach over length, discovered after writing | Run the length assert before writing |
| An agent re-ran packet on a role the owner had forced | Forced rows are not regenerated |
| Mirror branch per run (80+ stale branches) | One persistent branch, PR'd to the integration branch |
| Fields guessed from a résumé (location, pay, work auth) | Only fields a résumé reliably states are pre-filled; the rest are asked (see `docs/resume_import_feasibility.md`) |
