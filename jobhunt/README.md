---
type: note
title: "README"
---

# Job-hunt machine

Finds roles, checks you can actually take them, builds a tailored one-page résumé and answer sheet per role,
prepares referral outreach for the best ones, submits through your signed-in browser and watches the inbox.
Scripts do the repetitive work with no model calls; Claude is used only where judgment pays (company and people
research, outreach, unusual form questions).

```
 employer boards (Greenhouse, Ashby, Lever, SmartRecruiters, Workable, Zoho Recruit, Workday)   cloud, scheduled
 Employed · Hacker News · your pasted links (.jobhunt-state/inbox.md)             ─────►  jobhunt-scout
 LinkedIn · Wellfound · YC Work at a Startup · career portals (signed-in browser) ─────►  jobhunt-scout-browser (your computer)
                                   │
                    tracker.py: fit score 0-100 → tier (deep | mass | skip)
                    eligibility.py: ok | stretch | watch | unknown | no          ← no model calls
                                   │ only ok / stretch go on
        mass tier ─ tailor.py ─► résumé PDF + answers.json + quality gate
        deep tier ─ jobhunt-deep ─► research.md, ≤3 contacts, overrides.yaml, outreach.md, Gmail drafts
                                   │
                    jobhunt-apply (your computer, signed-in browser) ─► submitted, or held with the reason
                    jobhunt-inbox (Gmail) ─► tracker updates, reply drafts, alerts
                    jobhunt-review (weekly) ─► funnel, blockers, what to change
```

State (one JSON per role, packets, company stages) lives on the `jobhunt-state` branch, checked out at
`.jobhunt-state/`. Code and config live here. The career facts come only from `career-kb/`.

## Who is eligible for what (`eligibility.py`, rules in `config.yaml → eligibility`)

Every role in both tiers passes this gate before any tailoring or research. It reads the posting's description
(fetched over plain HTTP, or already included in the board feed) and applies regex rules and lookups.

| Rule | Passes | Fails / waits |
|---|---|---|
| Work authorisation (Indian citizen, no other) | India-based; remote with no country limit; remote listed for a region when the description is open beyond it (stretch); in-office abroad outside the US with sponsorship or relocation stated (stretch) | must already be authorised elsewhere; no sponsorship; citizenship or clearance; must live in another region; in-office in the US |
| Timing | remote from Dec 2026; in-office internship starting May 2027 or later; in-office full-time (stretch when no start date is given: "remote now, in the office from July 2027") | in-office start before your date, immediate joiners, in-office internships with no stated start → `watch` |
| Cohort and degree | names the 2027 cohort, or names none | other graduating years only; internships for students returning to study; PhD-only; master's required |
| Experience | up to 2 years asked (3 at deep-tier companies, as a stretch) | more than that; postings levelled Senior or above |
| Startup funding | Series A or later on public record (`company_stage.yaml`, what the routines record in `.jobhunt-state/companies.json`, or the posting's own funding line, e.g. "our Series B", "raised $60M"); or the posting states base pay of 12 LPA or more (top of a range counts, monthly figures annualised, USD/EUR/GBP converted); established employers skip this rule | below Series A with no qualifying pay stated; unknown stage → `needs_check` until one web search settles it |

Verdicts map to statuses: `ok`/`stretch` → `scored`; `watch` → `watch`; `unknown` → `needs_check`; `no` → `skipped`.
Only `scored` roles get packets. `python jobhunt/tracker.py elig <id>` explains any verdict.
`python jobhunt/eligibility.py --selftest` runs the rule tests. Besides authorisation, timing, cohort, experience and funding, the gate rejects postings that require a spoken language other than English or Hindi, and remote postings that must be filled from inside a time-zone band that excludes India (`eligibility.languages`, `utc_offset`); working hours alone never reject.

## Scripted scout (no model tokens)
`python jobhunt/run.py scout [--packets N]` does feed, eligibility, packets and sync; `run.py status` summarises. `queries.py next --n 6` gives the
open-web searches for the model; results go through `tracker.py intake URL...`. `people.py repo|company|proof` finds named contacts from public commits.
Remote contractor roles are eligible (see HANDOFF section 0 for the current date and funding rules).

## Commands

```bash
python jobhunt/tracker.py init                       # check out the state branch
python jobhunt/discover.py --targets                 # read every target company's board (about 30 s, 37 boards)
python jobhunt/discover.py --company "Name" | --board ashby:slug | --board zoho_recruit:host | --catalogue "regex" | --hn
python jobhunt/discover.py --sweep greenhouse,ashby,lever --offset 0 --limit 300   # every verified catalogue board on those ATSs, in slices
python jobhunt/tracker.py add --url U --title T --company C [--location L] [--stage "Series B"]   # one posting; checked at once
python jobhunt/tracker.py check                      # eligibility for everything undecided
python jobhunt/tracker.py stage "Company" --stage "Series A" --kind startup --source URL
python jobhunt/tracker.py list [--status scored] [--tier deep]
python jobhunt/tracker.py packet <id> [--overrides o.yaml] [--reviewed]   # résumé PDF + answers + gate → .jobhunt-state/applications/<id>/
python jobhunt/tracker.py run-mass                   # packets for every eligible mass-tier role
python jobhunt/tracker.py stats | rescore | sync -m "message"
```

A packet holds `jd.md`, `questions.json`, `resume.pdf` / `.html` / `.txt`, `report.json` (keyword coverage, gaps, gate)
and `answers.json`; deep-tier packets add `research.md`, `overrides.yaml`, `answers_custom.json`, `outreach.md`.

## Routines (skills in `.claude/skills/jobhunt-*`)

| Routine | Where it runs | When (IST) | What it does |
|---|---|---|---|
| `jobhunt-scout` | cloud operator session | 07:43 and 19:43 daily | boards, Employed, HN, pasted links → score → eligibility → mass packets |
| `jobhunt-inbox` | cloud operator session (needs Gmail search/read/draft) | 13:12 daily | replies → tracker, reply drafts, deadlines |
| `jobhunt-review` | cloud operator session | Sunday 10:21 | funnel, blockers, keyword gaps, eligibility-rule audit |
| `jobhunt-deep` | cloud, on demand ("prepare the top deep-tier roles") | not scheduled yet | research, contacts, tuned résumé, outreach drafts for up to 4 deep-tier roles |
| `jobhunt-scout-browser` | your computer | daily, once you create the local task | LinkedIn, Wellfound, YC, career portals and people lookups through your signed-in browser |
| `jobhunt-apply` | your computer | daily, after the browser scout | fills and submits forms; holds anything it cannot answer from `career-kb/answers.yaml` |

The cloud schedules fire into one standing session ("Job hunt - operator"), which has this repository and the Employed tools.
Session and task ids, what is proven and what is not, and the next steps are in `HANDOFF.md`.

Nothing is sent to a person without you: emails are Gmail drafts, LinkedIn notes are prepared for you to click
(`config.yaml → outreach`). Applications are submitted (`apply.mode: live`); set `dry_run` to stop before submit.

## Tailoring (how a page is built)
1. Track and section order come from the posting's title (`config.yaml → targeting.role_families`, `resume.section_order_by_family`).
2. Bullets are scored by track fit, skills named in the posting, the words and phrases the posting shares with the KB (`kb.jd_terms`),
   evidence grade and whether they carry a number. Two bullets that tell the same result are never both used.
3. The page is fitted to exactly one page, then gated: keyword coverage, fill, name and email extractable, no banned characters.
4. `report.json → jd_terms` tells a deep-tier agent what to pin or rewrite: `in_kb_not_on_page` and `repeated_in_jd_not_in_kb`.
5. Deep tier adds `overrides.yaml` (headline, summary, section order, pinned bullets in order, up to four rewrites). Facts never change.

## Outreach
`outreach.md` is the playbook: who to contact by company size, the three-part message shape, limits, a proof library tied to KB bullets
and public links, templates. `.jobhunt-state/applications/1a2b8b178b/` is a complete worked example.

## Your part

1. Paste any posting you find into `.jobhunt-state/inbox.md` (one URL per line) or tell Claude "add this role: <url>".
2. Sign in once, in the Claude desktop app's browser, to LinkedIn, Wellfound, YC Work at a Startup and the ATS accounts you use
   (Workday tenants, iCIMS, etc.). The apply routine never creates accounts or types passwords.
3. Turn on search, read and create-draft for the Gmail connector (claude.ai → Customize → Connectors).
4. Change targeting in `config.yaml`, companies in `targets.yaml`, facts and form answers in `career-kb/`. When your
   dates change, edit `config.yaml → eligibility` and `career-kb/answers.yaml → availability` together.
