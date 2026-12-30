---
type: note
title: "HANDOFF"
---

# Job-hunt machine: handoff

For the next agent or person picking this up. `README.md` in this folder is the operator manual (how it works, commands);
this file is the working state: what is running, what is proven, what is not, and what to do next. Update it when any of that changes.

Last updated: 2026-11-14 (second round: contractor route, funding inference, open-web discovery, token-cheap scout).

**Newer than this file:** the live state and the session-by-session chain are in `.agents/handoff/` (`STATE.md`, `log/`). Read those first.

## START HERE (written 2026-11-14 for the next session; the previous long session is closed)

**How the owner uses it.** One page: `QUEUE.md` on the `jobhunt-state` branch (also `queue.html`, published as the "Apply Queue" artifact).
It lists every role with a tailored résumé, sorted, with links to the posting, the résumé PDF, the form answers and any outreach.
`python jobhunt/run.py queue` rebuilds it; `run.py scout` rebuilds it on every run. The owner could not find anything before this page existed,
so keep it current and always give the link after a run.

**Done in the last session (2026-11-14, third round)**
- Employed feed works: `employed.py` had the wrong client class name and had never run with a key. First pull: 1,340 new rows, about 200 eligible.
  The key is read from `GUAQ_API_KEY` or `~/.config/jobhunt/env` (never commit it). The owner pasted a key in chat; it is not stored in the repository.
- `run.py paste FILE`: tailors pasted job descriptions in one command (no model reading). `run.py queue`: the queue page.
- KB from the LinkedIn export: second Springer paper title (`apb_paper`), certifications (`linkedin_certifications`), two honours parked as `risky` until the owner gives event and year.
- `scripts/make_career_vault.sh`: moves `career-kb/`, `jobhunt/`, the job-hunt skills, `legacy/`, `personal/` and the state branch into a new private repository. Code already
  falls back to `vendor/guaq_client.py` and `vendor/targets.json` there.

**Next, in priority order**
1. **Vault split.** The session could not create a repository (GitHub integration refused). Owner creates an empty private `career-vault`; then run the script,
   start all future job-hunt sessions on that repository alone (small context, and the owner's computer can be attached: this session had too many repositories attached for that),
   repoint the three scheduled tasks to a new operator session there, and remove the moved paths from `resume-cv` with `--remove-here` in a PR.
2. **Funding checks.** About 170 roles sit in `needs_check`, nearly all waiting on a funding stage. One web search per company, then `tracker.py stage`. Highest-yield cheap work.
3. **Deep prep + people.** Only 4 roles have outreach. Fill `github:` and `email_domain` in `targets.yaml`, run `people.py company`, and do deep prep for the top 10 deep-tier roles
   (well-funded startups first: the owner wants outreach that creates openings, not only replies to postings).
4. **KB from the owner's drive.** Asked for and NOT done: `D:/active/research`, `D:/archive/work`, `D:/active/finance`, `D:/active/ai`, `D:/active/career`, `D:/active/business/guaq`
   (each folder has an `index.md`; "ssot recall/graph" is the owner's own index). Needs a session with the owner's computer attached; only possible from the single-repository vault session.
5. **Local apply.** `jobhunt-apply` and `jobhunt-scout-browser` have never run. First run on the owner's computer with `apply.mode: dry_run`.
6. **Dead links report.** Résumé PDFs carry working link annotations (checked with pypdf). GitHub's and the Claude app's PDF previews do not make links clickable, which is the likely cause;
   the queue page links the raw PDF so it opens in the browser's own viewer. Confirm with the owner.
7. Rebuild older packets (`tracker.py rescore && check --recheck`, then `packet <id>`) so they pick up visible URLs, the second paper and the Linux evidence.

## 0a. Rules changed on 2026-11-16 (owner; supersedes anything below)
- Experience gate: reject postings asking for **3+ years**; a range counts by its top number (2-5 is out; 0-1, 0-2, 1-2, a plain 2 pass). One limit for every tier (no deep-tier exception). Config: `targeting.seniority.max_yoe_required: 2`.
- Résumé bullets must stand alone (`standalone` in `bullets.yaml`, `context_warnings` in `report.json`). Forms get `+919003037804`. `forms.py` writes `form-answers.json` per packet.
- Full list of standing rules: `.agents/handoff/README.md`.

## 0. Rules changed on 2026-11-14 (read first; supersedes older text below)
- **Remote contractor route**: remote roles abroad need no visa; the owner engages through their Indian private limited (or the employer's EOR).
  Only residency, citizenship/clearance, "no contractors" and "does not hire outside region" close a remote role. A posting demanding local
  work authorisation is `stretch` (deep tier, outreach first) or `no` (mass). Packets get mode `contractor`.
- **Dates**: no internships from May 2027 (remote and finishing before May only; summer 2027 out; in-office internships out). Permanent
  in-office from May 2027. US in-office excluded.
- **Funding implies pay**: verified raise >= $3M (India) or >= $5M (other) satisfies the 12 LPA floor; so does stated pay >= 12 LPA, or Series A+.
  The old $20M rule is gone. Record with `tracker.py stage "Co" --raised N [--india]`.
- **Discovery is open, not target-bound**: `run.py scout` (zero model tokens) = state, inbox links, Employed pull (`employed.py`) or direct
  readers only for gaps, one catalogue slice, eligibility, mass packets, sync. The model adds <= 6 searches from `queries.py` (224 rotating
  queries, `allowed_domains` not `site:`) and feeds URLs to `tracker.py intake`. Closed postings become company leads.
- **Employed first**: needs `GUAQ_API_KEY` in the session env (currently unset, every call 401, so direct readers are the fallback). Gaps logged to `employed_gaps.md`. No redundant readers (Workday reader removed).
- **People**: `people.py` (public commit history, no API). Needs `github: [owner/repo:path]` and `email_domain` on `targets.yaml` entries; not yet filled in. Use it in deep step 3a.
- **KB**: added Guaq infra Linux evidence (`exp-guaq.41-43`), homelab (`proj-homelab`, SLURM/OpenMPI, 35B MoE, self-hosted services), ledger `apb_paper`
  (second Springer paper; title, author position and date still needed from the owner).
- **PDF**: tagged, ligatures disabled, visible link text; verified with pdftotext, pdfminer, pypdf, pymupdf and Employed's resume_parser. LaTeX gives no ATS gain.
- **Open items**: owner to set `GUAQ_API_KEY`; supply `apb_paper` details; say which viewer shows dead links; scout trigger prompt can only be edited from the operator session (cron already 07:43 and 19:43 IST).

## 1. What the owner asked for (their words, condensed)
- A job-finding machine that runs with little manual work: scheduled scouting, cheap tailoring for mass applications, deep
  company/team/person research with heavily personalised outreach for the best targets, applications through the signed-in browser,
  Gmail monitoring. Highest possible interview callback rate.
- Targets: Series A+ AI startups (remote abroad; Bengaluru in-office), in systems, inference, HPC, kernels, forward-deployed and
  full-stack AI roles; Indian research labs and GCCs (MSR, Google DeepMind pre-doc fellowships, IBM Research, NVIDIA, Qualcomm, AMD);
  embedded/EV roles also fit (the owner flagged Ultraviolette as "spot on" for the embedded track).
- Do not rely only on Employed: read employer boards directly and use the signed-in browser for the rest.
- **Eligibility is strict** (2026-11-12): Indian citizen, no other work authorisation; graduating B.Tech July 2027; remote only from
  Dec 2026; in-office from May 2027 (internship) and July 2027 (permanent); startups only with a publicly stated Series A or later, or
  12 LPA+ base pay stated in the posting; a little stretch is fine. The check must be cheap and apply to both tiers.
- Latest steer (2026-11-14): focus on tailoring, scouting and outreach quality; keep handoff docs current.
- Standing rules from earlier work: the knowledge base stays in this private repository only; private org repositories are never named
  or linked in anything outward-facing; the owner's email is not sent to unrelated services; claims posture is flexible
  (`ship`, `ship-labelled`, `stretch` unattended; `risky` only when a person reviews the page).

## 2. Where everything lives
| Thing | Where |
|---|---|
| Code, config, skills | `jobhunt/`, `.claude/skills/jobhunt-*` on branch `ccr-bbdaea4d-ppxkry` → draft PR #263 into `main` |
| Career facts | `career-kb/` (ledger, bullets, answers). The only source for anything written about the candidate |
| State: roles, packets, learned funding stages, board cache, inbox | branch `jobhunt-state`, checked out at `.jobhunt-state/` by `tracker.py init`; written only through `tracker.py sync` |
| Worked deep-tier example | `.jobhunt-state/applications/1a2b8b178b/` (Cerebras): `research.md`, `overrides.yaml`, `outreach.md`, `resume.pdf`, `report.json` |
| Operator session (cloud) | "Job hunt - operator (scout, inbox, weekly review)", id `session_01HrSrR4w19v4x7kUJBZ5URU`, Sonnet 5.5, has the repository and the Employed tools |
| Scheduled tasks (all fire into the operator session, IST) | scout 07:43 and 19:43 daily (`trig_01R32yktGfr8ERio8skzWrFR`); inbox 13:12 daily (`trig_017pwu9ufdvHTRKLvUu4WRSA`); weekly review Sunday 10:21 (`trig_01PyBqa1f5nN922Ty6p8v3dw`) |

Until PR #263 merges, routines check out the PR branch (their setup step does this). After the merge they use `main` with no change needed.

## 3. Proven, with how it was checked
- **Eligibility gate** (`eligibility.py`): `--selftest` passes (verdict cases plus parser assertions). Run over the live queue and audited by hand twice;
  bugs found and fixed: optional-qualifier detection, form-style experience fields ("Required Experience / 3-6Y"), US in-office roles passing on
  sponsorship boilerplate, "Fortune 500 customers" read as "public company".
- **Discovery**: Greenhouse, Ashby, Lever, Zoho Recruit read live. `--targets` reads 37 boards in about 30 s. Descriptions arrive with the board read,
  so roles are checked at ingest for free. Funding stage is read from the posting's own text when it states one, and saved.
- **Tailoring**: one-page PDF in about 7 s, no model calls. Bullets are ranked by track, skills, and the words and phrases the posting shares with
  the KB (`kb.jd_terms`). Section order follows the role family. The Cerebras page was inspected as an image.
- **State sync**: `tracker.py sync` survives two routines writing at once (union for shared dictionaries, the further-along copy of a role wins).
  This was a real failure on 2026-11-14 (a stuck rebase reported as success) and is fixed.
- **Operator session**: ran the scout end to end on 2026-11-12 and pushed state. Cost of that run: about $0.75.

- **Catalogue sweep** (`discover.py --sweep greenhouse,ashby,lever --rotate`): the first full sweep on 2026-11-14 produced the mass tier
  (about 80 eligible mass roles; 35 packets built in two batches at roughly 5 s each, all passing the gate).
- **Keyword match**: `report.json → keywords.jd_match` is the share of every keyword recognised in a posting that the page carries.
  Over the first 18 mass packets it rose from 0.66 to 0.82 once `vocab.yaml → _evidence` let true-but-differently-worded skills count
  ("testing" ↔ "2,690 tests"). What remains unmatched are tools the KB never used. Packets under `gate.min_jd_match` (0.5) are held.
- **Funding stage without searching**: the posting's own text ("our Series B", "raised $60M", "NASDAQ: X", "founded in 2004", "3,500 employees")
  settles most companies; `company_stage.yaml` covers well-known ones; only 4 companies of the first sweep needed a web search.

## 3a. Queue on 2026-11-14
42 packets ready (`tracker.py list --status tailored`): 35 mass, 7 deep. 23 more eligible and waiting, 79 held back by the per-company cap
(`overflow`), 10 on `watch` (timing), 6 waiting on a funding stage. Time-critical: Google Student Researcher 2027 (`2adc290756`, closes 4 Dec 2026);
fixed-date programmes are tracked in `calendar.md`.

## 4. Not proven or not working yet
| Item | State | What to do |
|---|---|---|
| Workday boards | Reader removed (HTTP 521 on every tenant); Employed covers Workday | Rely on Employed once the key is set |
| Qualcomm, Microsoft (Eightfold), AMD (iCIMS), Google, IBM, Intel, Arm boards | No reader | Either add readers (the scraper has `eightfold_api` and `icims_api` implementations to copy from) or leave to the browser scout and Employed |
| Gmail | The connector exposes only `delete_draft` in cloud sessions | Owner enables search, read and create-draft for the Gmail connector. Until then the inbox task replies with one line and stops |
| Local routines (`jobhunt-scout-browser`, `jobhunt-apply`) | Skills written, **never run**: they need the owner's computer and signed-in browser | Owner creates a local scheduled task in the Claude desktop app (see README "Your part"); first run should use `apply.mode: dry_run` |
| Deep routine schedule | Not scheduled. One worked example exists | Create a second session for it (stronger model is worth it for research and outreach) and a daily task, or run it on demand: "prepare the top deep-tier roles" |
| Scheduled tasks created as fresh sessions | Do not work from here: the new session gets no repository and no connectors | Keep firing into the operator session, or have the owner create routines in the claude.ai UI with the repository and connectors attached |
| `company_stage.yaml` | Seed list written from memory; unknowns are left out on purpose | The scout records sourced stages in `.jobhunt-state/companies.json`, which overrides the seed |
| Employed | Returned HTTP 530 on 2026-11-12, fine on 2026-11-14 | Nothing; the scout skips it on error |
| Postings with no real description (CynLr, HighRadius pages) | Packets are built from the title alone, so the page is generic for its track | Acceptable for "general application" postings; `jd_match` is `null` for these, which the weekly review can count |
| First catalogue sweep crashed part-way | Cause fixed (a job file read while another command was writing it; writes are now atomic and reads tolerant) | The rotating sweep in the scout covers the rest over its next runs |
| Named contacts at large companies | Web search rarely identifies team members | `people_todo` lines in `research.md`, filled by the browser routine from LinkedIn |

## 5. How to pick up
1. `python jobhunt/tracker.py init && python jobhunt/tracker.py stats` to see the queue. `list --status scored --tier deep` are the roles worth deep work.
2. For a deep role, follow `.claude/skills/jobhunt-deep/SKILL.md` and `jobhunt/outreach.md`; copy the shape of the Cerebras example.
3. After changing rules in `eligibility.py` or `config.yaml → eligibility`: `python jobhunt/eligibility.py --selftest`, then
   `python jobhunt/tracker.py rescore && python jobhunt/tracker.py check --recheck`, then read ten verdicts by eye before trusting them.
4. After changing `tailor.py`: rebuild one packet (`tracker.py packet <id>`), render it (`pdftoppm -r 100 -png resume.pdf out`) and look at the page.
5. Always finish with `python jobhunt/tracker.py sync -m "…"`. Code changes go on a branch and a PR; state never does.

## 6. Next steps, in order of expected effect on callbacks
1. Get named team contacts for the top 10 deep roles (browser routine people lookups), then send outreach before applying.
2. Run the browser scout once on the owner's computer to cover LinkedIn, Wellfound, YC and the GCC career portals; MSR Research Fellow,
   Google pre-doctoral and IBM Research calls open on fixed dates and are the owner's stated priority.
3. Verify Workday and add Eightfold/iCIMS readers so NVIDIA, Qualcomm and AMD India roles arrive without the browser.
4. Merge the three open-source PRs' status into outreach once any is reviewed (`career-kb/dossiers/open-source.md` lists next actions);
   a merged vLLM PR is the single strongest change to the reply rate for inference roles.
5. After two weeks of applications, use the weekly review's numbers to tune: section order by family, which proof leads, the experience limit.

## 7. Decisions made and why
- **Eligibility in code, not in prompts**: deterministic, free, auditable; routines are told never to override a `no` or `watch`.
- **In-office full-time roles in India with no start date are `stretch`, not `no`**: the owner said in-office from July counts; the résumé header and every message state the dates.
- **In-office internships with no start date are `watch`**: they usually start within weeks (the Ultraviolette case).
- **US in-office is excluded even when the posting sponsors**: with no US degree there is no OPT, so it depends on the H-1B lottery. Change `eligibility.abroad_onsite.exclude` to allow it.
- **Top of a stated pay range counts toward the 12 LPA floor**, and a posting that states $20M+ raised counts as Series A or later (`startup_gate.min_raise_musd_as_series_a`).
- **One operator session instead of fresh sessions per run**: fresh sessions created by a scheduled task had no repository or connectors.
- **Outreach is drafted, never sent** (`config.yaml → outreach`); applications are submitted by the local routine (`apply.mode: live`).
