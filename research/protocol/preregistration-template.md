---
type: note
title: "preregistration template"
---

# Pre-registration: <short title>

Copy this file to `research/protocol/prereg-YYYY-MM-DD-<slug>.md`, fill it in and **commit it before
running the experiment**. Do not edit it afterwards; supersede it with a new dated file that links back.

* **Study / hypothesis id:** (e.g. Study 1, H1)
* **Date registered:** YYYY-MM-DD · **Author(s):**
* **Question, in one sentence:**
* **Prediction (falsifiable, with a number):**
* **Primary metric and how it is computed:** (name the function in the code)
* **Comparison:** system under test vs baseline(s) (ids from the study plan)
* **Data:** snapshot date, split (dev/test), n personas, n postings, how sampled, seed
* **Code under test:** git SHA (the ledger records `git_sha` and `code_hash`)
* **Procedure:** exact command(s) to run
* **Decision rule:** what result confirms, what refutes, what is inconclusive
* **Analysis plan:** tests, intervals (bootstrap over personas, not over rows), multiple-comparison handling
* **Exclusions decided in advance:**
* **What would make us stop or change the design:**

## After the run (append, do not rewrite above)

* **Ledger ids:** from–to
* **Result:**
* **Deviations from the plan, and why:**
* **Entry in EXPERIMENT-LOG.md:**
