---
type: note
title: "012 new grad tier and classification accuracy"
---

# 012 - A Real New-Grad Tier, and Classification Accuracy

Date: 2026-08-22

## Context

ADR 011 put classification on the ingest path and gave `role_type` a seniority ladder.
Running the scraper against live sources exposed that the ladder had no `new_grad` tier
at all, plus several accuracy bugs that only show up on real data.

**The new-grad gap was the worst of them.** This platform's core audience is graduating
students, and:

| title | classified as |
|---|---|
| `New Grad Software Engineer` | **mid, 2 YOE** |
| `New College Grad - Photolithography Process Engineer` (152 live rows) | **mid** |
| `Fresher Software Developer` | **mid** |
| `Software Engineer, Early Career` | **mid** |
| `Campus Hire - SDE 1` | **mid** |
| `Graduate Engineer Trainee` | **internship** |

A `new_grad` value existed in the code but was only reachable when an explicit "0 years
of experience" phrase appeared in the text - 0 rows in production had it. Filtering for
new-grad roles returned senior openings or nothing. The UI made this worse: `kind` was
only `Internship` / `Full time`, so there was no new-grad filter to use even if the data
had been right.

## Decisions

### A distinct `new_grad` tier, keyword + YOE

`new_grad` sits between `internship` and `junior` - junior wants 1-2 years of
professional experience, new-grad wants none and targets people finishing study.
Detected from: new/recent/university/college grad, campus hire/programme, early career,
entry level, graduate programme/scheme/rotation, **fresher**, graduate/management/
engineering **trainee**, `graduate <engineer|analyst|developer|…>`, class of 20XX, and
an explicit 0-YOE phrase.

`fresher` and bare `trainee` are deliberate: in India "Graduate Engineer Trainee" and
"Management Trainee" are full-time new-grad programmes, and filing them as internships
(which is what happened) is wrong in the direction that costs a graduate the job.

**`EXP_LEVELS` dict order is the precedence order** - first match wins:

1. `internship` first, so "Spring 2027 Graduate Engineer Internship/Co-op" stays an
   internship rather than being caught by the graduate-engineer rule.
2. `senior` before `new_grad`, so "Sr. Data Engineer I" and "Senior Graduate Program
   Manager" don't fall into the entry-level bucket.

`_HIRING_FUNCTION_RE` guards the obvious false-positive class: "Campus Recruiter" and
"Early Career Talent Development Programs Specialist" are jobs *about* graduate hiring,
not graduate openings, and would otherwise pollute exactly the feed students rely on.

### Title level beats a YOE phrase

YOE used to override the title unconditionally, which demoted "Senior Engineer … 2+ years
experience" to junior. A years-of-experience phrase is usually lifted from a description
and often describes a nice-to-have; the title is the stronger signal. YOE now only fills
in when the title says nothing. `internship`/`new_grad` always report `yoe_min = 0`, so a
stray "3 years" elsewhere in the text can't make an entry-level role look unreachable.

### Domain ties break on earliest title position

A job title names the role first and its subject matter afterwards. "Sr. Counsel,
Datacenter Development & Infrastructure" is a lawyer; "Nurse Practitioner, Software
Systems" is a clinician. Ties (both domains scoring one title hit) used to be broken by
dict iteration order, which always handed them to `tech` - real legal, finance and
clinical roles were being reclassified as engineering whenever their subject matter was
technical. Ties now go to the domain that matched earliest in the title.

### Two dead filters removed, one real domain added

`marketing` had **no matcher at all** despite "Marketing" being a UI chip: ~1,100 live
marketing roles scattered into business/tech and the chip could never match anything.
Added as a real domain (837 rows).

`UI_FIELD_LABELS` now derives from the domains the classifier can actually emit rather
than from every value in `DOMAIN_FIELD_MAP`, which included legacy aliases (`data`,
`product`) no matcher produces. A filter that can never match is worse than no filter -
the user reads the empty result as "there are no data jobs".

### The ladder is exposed to users

Classification is worthless if nobody can filter on it. `kind` gained **"New grad"** as a
first-class value alongside Internship/Full time, and the payload gained a `level` field
carrying the full ladder with a matching "Experience level" filter in the sidebar. Both
vocabularies are served from `/api/domains` and refreshed on load so they cannot drift
from the server's ladder.

### Broken sources are no longer reported as empty

Most scrapers catch their own HTTP failures, log a warning and return `[]`, so
`target_health` filed dead sources as `empty`. `ScrapeWarningCapture` watches what the
scraper logger emits during a target's scrape; a zero-row run that produced a warning is
recorded as `error` with the message. This avoids threading an error channel through ~25
independent scraper classes and covers future ones for free.

### The pagination budget had to grow with "all" mode

Workday caps page size at 20 (50 and 100 return nothing - measured), so a deep fetch is
dozens of sequential pages. At the old 2s courtesy delay a 1200-role tenant spent 120s
asleep against a 45s per-target timeout, so **every large Workday target timed out with
zero rows** the moment "all" mode started paginating properly. `WORKDAY_PAGE_DELAY` is
now 0.4s and `TARGET_TIMEOUT_SECONDS` 90 (both env-tunable).

## Verification

Run against live sources, not fixtures - this is the round where running the scraper was
the point:

- **Workday fully restored and expanded.** It was in a maintenance window during ADR 011
  and unverifiable. Now: boeing 705 roles, cadence_india 572, broadcom 360, alliancebernstein
  115 - all previously 0. `target_health` reports workday_api **4/4 ok, 1,622 roles**, no
  failing targets.
- **`SCRAPE_ROLE_TYPE=all` proven against a live Workday tenant**: the returned levels are
  mid 54 / senior 24 / junior 23 / lead_exec 14. Under the old keyword-limited behaviour
  none of the senior/mid/lead_exec roles could have been fetched at all.
- **The Workday URL fix confirmed end-to-end**: sampled apply links now return HTTP 200
  (they were the 404s from ADR 010).
- **441 new-grad roles** identified in production (was 0), spot-checked as genuine.
- Full production retag applied over 42,524 rows. Every level and all 11 domains reachable
  with correct labels; UI kinds partition the feed exactly (45 + 16 + 1439 = 1500).
- 99 local tests + 20 feed-integrity tests green, the latter also against jobs.guaqai.me.

## Consequences

- `industry_domain` gained `marketing`; anything enumerating domains needs it (the
  feed-integrity suite's `DOMAINS` list was updated).
- Existing rows needed a full `retag_jobs.py --apply` (not `--only-untagged`) because the
  classifier changed, not just the coverage.
- ~1.4% of unambiguously-tech titles move to another domain under the position tie-break;
  spot-checked as genuinely ambiguous ML-in-finance/ops roles.
- Still open: the `senior` tier absorbed +1,676 rows purely from recognising "Sr." - correct,
  but it means the pre-existing corpus was under-counting seniority, and any historical
  analytics built on `role_type` before today are not comparable.
