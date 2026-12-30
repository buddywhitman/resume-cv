---
type: note
title: "README"
---

> Part of the go-to-market pack (issue #228). Parent index: [../README.md](../README.md).

# Accelerator application pack

Built 2026-11-13 from the Dodo Payments live record, the production database, public sources and
the seed deck in `active/business/guaq/funding/decks/`. **Start with
[00-claims-reconciliation.md](00-claims-reconciliation.md): the seed deck's traction figures do not
reconcile with the processor, and the corrected figures are what every application should use.**

| File | Use it for |
|---|---|
| [00-claims-reconciliation.md](00-claims-reconciliation.md) | deck claim vs record, edits to make before submitting |
| [01-traction-evidence.md](01-traction-evidence.md) | billing and account facts, how to re-read them |
| [02-market-sizing.md](02-market-sizing.md) | TAM, SAM, SOM with method, sources and grades |
| [03-business-model-and-unit-economics.md](03-business-model-and-unit-economics.md) | revenue lines, observed unit economics, levers, moat |
| [04-financial-projections.md](04-financial-projections.md) | 36-month, three-scenario projection, sensitivities, use of funds |
| [05-application-answers.md](05-application-answers.md) | programme map and copy-ready answers |
| [06-hostile-questions.md](06-hostile-questions.md) | 20 diligence questions with answers and evidence |
| [model/model.py](model/model.py) | the model; `python model.py` prints the tables, `--check` asserts them |
| [model_output.md](model_output.md) | last generated output (regenerate, do not edit) |

## Rules
- No figure is typed by hand: tables come from `model/model.py` or from a command in doc 01.
- Customer names, e-mail addresses and phone numbers never go in these files.
- Re-run the commands in doc 01 and `python model/model.py > model_output.md` on the day of any submission.

## Open inputs only the founders can supply
Metric definition behind "840 sign-ups"; which payers are friends or family; current cluster and
service invoices; founder pay; DPIIT status and number; cap table and vesting; B2B conversation
count and stage; commission or referral arrangements; Lighthouse Ventures programme terms.
