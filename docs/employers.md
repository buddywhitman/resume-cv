# Employer workspace (`/employers`)

Applicant review beside an employer's ATS (Ashby or Frappe HR). Public page signed out, queue signed in.

| File | What it holds |
| --- | --- |
| `scraper/employer_pilot.py` | ATS reads, sync, role policy, all employer tables, retention, referral settlement |
| `scraper/employer_queue.py` | the queue, one applicant, decisions, access log, export; `read()` and `write()` are the whole API |
| `scraper/review_practice.py` | Recorded Python exercise, answer validation and practice key |
| `scraper/evidence_share.py` | evidence an applicant chooses to share: asking, the draft, the frozen copy, withdrawal |
| `scraper/evidence_page.html` / `.js` | the applicant's page, `/evidence#<token>` |
| `scraper/evidence_view.js` | `renderEvidence()`, the one component both sides see |
| `scraper/employer_workspace.html` / `.js` | the page |
| `scraper/tests/test_employer_pilot.py`, `test_evidence_share.py`, `test_employer_workspace_e2e.py` | need Postgres: `EMPLOYER_PILOT_TEST_DSN` |

## Rules the code keeps

1. **Nothing fetched without consent.** A sync reads the ATS only. Links an applicant typed are stored as typed and
   never opened. `fingerprint()` exists for a consent flow and is not called by a sync.
2. **The order is the wait.** `employer_queue._rows` sorts by days waiting. Evidence and requirement results are
   filters a person applies and can see. A test shuffles them and expects the same order.
3. **A person decides, one applicant at a time.** No call takes a list, none writes to the ATS. "Do not advance" has
   no shortcut key and needs a job-related reason from the role's own list.
4. **Unknown is not absent.** A form that did not load is `unreadable`, never "unanswered" or "none".
5. **Names and answers are not stored.** Read live, held in process memory for 15 minutes (`hold_live`).
   Answers are served only after the applicant was opened, so reading them is always on record.
6. **State about a person never uses red or green.** The address holds ids and filter values only.

## Records

`employer_decisions` and `employer_access_log` are insert only. A trigger refuses UPDATE, DELETE and TRUNCATE outside
`employer_purge()`. An undo is a new row pointing at the one it undoes. Rows carry the actor's email as a label and no
foreign key to the seat, so deleting an account leaves the record readable. The median decision time is per role, needs
ten decisions made after opening the applicant, and is never per person.

Removal: `retention.py` (daily) removes applicants, with the notes, decisions and log about them, once their role has
been closed longer than the role keeps them (90 days unless set). A complete sync that no longer lists someone counts
once; the second removes them. A failed or capped sync removes nobody. `employer_removals` keeps counts only.
Commissions are billing records and stay.

## Candidate onboarding and hiring partners

On the final onboarding step, signed-in candidates can save normally or choose **Save and review GitHub evidence**.
The latter opens the profile evidence controls. Opening them neither reads GitHub nor shares a report.
The candidate still chooses to collect evidence, preview it and share it with a specific employer.

The jobs feed marks **Hiring partner** and explains the possible referral fee on cards, rows, swipe and details.
One query checks the returned job IDs after ranking, without modifying the shared feed cache.
Only an active job with a verified individual route and an active employer workspace qualifies.
Target-wide tracking parameters alone never qualify. A label or click cannot confirm an application or a start.

## Evidence an applicant shares

Asking creates one link per applicant, which the employer sends from its own ATS, so we never hold a contact detail.
Asking covers everyone waiting at a stage. Asking one person needs a reason, and both are on record (`ask` rows).

- The link is `/evidence#<token>`: after the `#` it reaches no server log and no other site. Only its hash is stored.
  It lasts 14 days. The first browser that saves something holds it (a cookie); another device needs the same account.
- `evidence_requests.draft` is the applicant's. `snapshot` is what the employer may read, and a CHECK allows it only
  while the status is `shared`. Withdrawing empties it. A decision keeps the snapshot's hash, not its content.
- The employer API gives four words: not asked, asked, shared, chose not to share. Opening the page is not among them.
- `view()` makes the exact shape that is previewed, frozen and shared, and `evidence_view.js` draws it on both sides.
- State and facts are computed here, never taken from the browser. "Backed" needs an item from the person's own
  `work_evidence`. A pull request link whose author is another account reads "Needs an explanation". A GitHub failure
  reads "Could not be read". Everything else is self-attested or private work, with the same look.
- Account deletion, the retention purge and "Delete everything here" remove it from the employer's screen.

## Setup and sync

An admin picks a role and form questions from lists read from the ATS (`ats_roles`, `ats_questions`), ticks accepted
answers, and can preview the last 20 applications before saving (`preview_role` reads them the way a sync does). A choice
matches on option values, and a multi-select matches when any chosen option is accepted. Free text is stored with
`show` and is always "to read", never failing. A `FieldError` names the field, so the page puts the message beside it.

`sync_forever` runs in the dashboard process, which holds the ATS connections. Open roles are read every 30 minutes,
one after another. Ashby's `syncToken` limits a scheduled read to what changed. Everyone is read again once a day, after
the rules change, when a referral source is verified, while a form is unreadable, and whenever a person presses "Sync now".
Only such a full read counts someone as gone. Provider calls happen with no database transaction open. At start,
`reset_syncs` releases a sync the last process did not finish.

Ashby needs `candidatesRead` and `jobsRead`. Frappe HR needs read on Job Applicant, Job Opening and Custom Field.

## Team access and interview guide

Ops registers the seat as before. In Employers, an organisation admin opens Team access. Original access preserves
all roles for existing analysts and viewers. Selected roles only hides every unassigned role, including names and
direct applicant links. An empty selection grants no roles. Changing duties leaves other workspaces alone.

| Access | Read | Decide | Request evidence | Independent notes | Export |
| --- | --- | --- | --- | --- | --- |
| Original viewer | All | No | No | No | No |
| Original analyst or talent lead | All | Yes | Yes | No | No |
| Compliance | All | No | No | No | Yes |
| Recruiter | Assigned | Yes | Yes | No | No |
| Hiring manager | Assigned | Yes | No | No | No |
| Interviewer | Assigned | No | No | Yes | No |
| Organisation admin | All | Yes | Yes | No | Yes |

Open a person to compare the form answers, up to five shared claims and three fixed prompts. Interviewers get
two prompts each in seat order, cycling after the available prompts run out. Each interviewer saves once. The
server withholds the debrief and decision history from that interviewer until then. Observations belong to the
application and are removed with it. The applicant file includes them. No numeric rating is calculated.

## API

`GET /api/employers?org_key=&view=` supports `queue` (default, filters `role, page, active, decision, stage, req,
evidence, waiting, source`), `names`, `applicant`, `answers`, `ats` and `export` with the permissions above. Only admins
can request `team`, `start`, `setup` and `form`. Start details are fetched separately for a verified referral.
`POST /api/employers` accepts `decide`, `ask-evidence`, `interview` or, for admins, `set-access`, `preview-role`,
`save-role`, `sync` and `confirm-start`. The applicant uses `POST /api/evidence-request` with a token and action
(`open, save, share, decline, withdraw, download, delete`). Provider failures answer 424 because 5xx bodies are replaced.

## Optional agent review practice

From a private evidence link, choose what to share, then expand **Optional practice**. The warm-up is untimed.
The Python patch is a fixed example with a scripted session. No code executes. All model prices are fictional.
The 25-minute clock (50 minutes on request) begins on Start and continues across reloads. The browser saves
on change and displays save failures. After expiry, submission uses only the last saved selections.
A second tab cannot overwrite newer answers. Reopen the link in the original browser to resume.

The applicant endpoint accepts `practice-start`, `practice-save` and `practice-submit`. The key is private until
submission. The exercise is public source code, so this is unsuitable for secure assessment. Only checking
the report box, previewing and pressing Share includes the five counts. The server derives the report from
stored answers and ignores client scores. Answers, extra time, explanations and unshared work stay out of
employer views and exports. Withdrawal removes the shared copy. Deletion or retention expiry removes the draft.

The dispatch-1 task and draft-1 key are for practice only. Before using an assessment in hiring, commission
two independent keys, drop disagreements and calibrate with at least eight engineers. Publish the sample
size and cutoffs for each part that separates participants. There are currently no such data or bands.
No paid dependency, live inference, sandbox, task scheduler or camera access is involved.

## Frappe referral verification

Before enabling a tracked opening, add a hidden Data field named `custom_employed_click` to Job Applicant and its public web form. Enable No Copy. Set it from the matching query parameter on load, accept exactly one 32-character lowercase hex value, then remove it from the address bar. Allow the integration to read this field. Never hard-code a value in a tracking URL or treat the field as evidence of skill.

The verified /go route creates a fresh random receipt for each navigation. The employer database stores its digest and links it to the job and, when recorded by /go, the apply event. Feed and swipe count their original in-app event separately. The first qualifying submission within seven days binds the receipt to one ATS application. Sync checks organization, opening, source and dates. Confirmation checks the live receipt, acceptance, linked employee and joining date. A copied URL may be redeemed by its first recipient. This proves the referral path, not the applicant's personal identity. Old source-only applications lose the referral label on sync. Unbound receipts expire and are pruned on role sync after eight days.

For the Windows beta pilot run `scraper/scripts/frappe-beta.ps1 -Install` from PowerShell 7 with the existing Ubuntu HRMS containers and configured SSH alias. It creates the Employed-Frappe-Beta scheduled task for the signed-in user. Keep the workstation online. Check Task Scheduler, then verify the loopback ping from the beta host and the public form. Use the task's Stop and Disable controls to suspend forwarding. Heavy services stay on the workstation.
