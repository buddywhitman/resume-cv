---
type: note
title: "bl 22 campus pilot"
---

# BL-22: campus pilot kit, one-page spec (2026-12-16)

From master plan section 3.1 (Lane 1, campus licences) and BL-22. The assistant drafts, the founder
shows it to the institutions in LOI discussion, the developer builds. No institution is named in the
product; names appear only in a request someone submits.

## The promise

"Your students see only roles they are eligible for, from the employer's own hiring system and re-checked
when they apply. You see how the whole batch is doing."

Employed does not replace a placement-preparation platform or on-campus drives. It brings the roles from
employers who never visit campus, matched to each student, with nothing to migrate.

## The offer (founder's sheet; not on the public page)

| Offer | Terms [assumption until tested in the first meetings] |
| --- | --- |
| College pilot | 90 days, one batch of up to 300 students, flat ₹75,000 credited to the licence |
| College licence | ₹3 to 5 lakh a year for up to 1,000 final-year students, then about ₹300 a student a year, invoiced yearly (April to March) |
| Curriculum and demand report | ₹2 to 3 lakh add-on (NAAC and NIRF evidence) |
| Training firms | ₹35 a student a month for a 90-day pilot, then ₹50 |
| International university | Research tier, USD 6,000 to 12,000 a year |

The student price outside a licence is ₹199 and never lower. Nothing is promised to an institution on a
free plan. A licence counts in MRR as one twelfth of the invoiced amount, only once invoiced.

## The flow

| Moment | What the person sees | Status | Events |
| --- | --- | --- | --- |
| Placement officer, first 60 seconds | `/campus`: pick year, degree, branch and batch size, see a sample dashboard and the weekly email, labelled sample data. "Start a 90-day pilot" takes name, college, contact number. No payment | **Shipped (slice 1)** | `campus_demo_viewed`, `pilot_requested` |
| Officer, first session after approval | An invite link and a one-line message to forward. The dashboard shows "{x} of {y} students joined" | Slice 2 | `invite_link_created`, `students_joined` |
| Student, first 60 seconds | Opens the invite, picks year, degree, branch (no CGPA), sees eligible roles at once. Signs in at first Apply | Slice 2 | `seat_joined` with `institution_id` |
| Day 2 on | The daily list, like India Pro. No price or paywall while the pilot or licence runs | Slice 2 | `email_opened` |
| Day 7, weekly | Summary email to the officer; dashboard with students active, applications by role type, open roles per branch, top reasons a role was not open, outcomes once BL-26 has data | Slice 2 | `dashboard_viewed`, `weekly_report_opened` |
| Day 60 of 90 | "Your pilot ends on {date}. Continue with the annual licence at ₹{amount}?" to the institution only | Slice 3 | `pilot_extension_asked`, `contract_signed` |
| End | Students move to the free plan, keep saved roles and tracker, see "Your college licence has ended. Pro is ₹199 a month." once | Slice 3 | `seat_ended` |

## Slice 2 design (invite link, seats, dashboard, weekly email)

- **Institution** = an `organizations` row with audience `edu` and a new `campus` block: batch year,
  degrees, branches, seat limit (300 for a pilot), pilot start and end dates. Reuses the org model's rules:
  entitlement lives on the org, the seat limit is enforced where a seat is granted, seats are deactivated,
  never deleted.
- **Student seat** = a new `campus_seats` table (org, clerk_id, batch, degree, branch, joined_at,
  ended_at, consent_individual BOOLEAN DEFAULT FALSE), separate from analyst seats so a student never gets
  intel access. An active seat makes the student's effective plan Pro-equivalent for the feed and alerts
  (one check next to `plan_tier`), and hides every paywall.
- **Invite link** = `/campus/join/<token>`, a signed, revocable token per institution. Opening it sets the
  batch fields in onboarding and grants the seat at first sign-in.
- **Dashboard** for the org admin: only aggregates over seats, with a minimum cell size of 5 (a row
  with fewer students shows "fewer than 5"). Per-student rows only where `consent_individual` is true, and
  only after a lawyer approves the consent wording.
- **Weekly email** to the org's billing contact, same weekday each week, built from the same query as the
  dashboard so the numbers match exactly; subject and body as in section 3.1.
- **Outcomes** come from BL-26 (one weekly prompt per tracked application). Published only above 200
  logged applications in total.

## Slice 2, part A: invite link, seats, entitlement (2026-12-22)

Shipped in `scraper/campus_seats.py`. Part B (batch dashboard with the minimum cell of 5, weekly
email, syllabus and resume rollups, opt-in per-student view) is still to build.

- **Cohort** (`campus_cohorts`): one institution's pilot. Display name, batch year, degrees,
  branches, seat limit (300), start and end dates (90 days by default), a revocable, rotatable
  invite token, optional `org_id`. Created by `POST /api/admin/campus/cohorts`
  (`{"name", "batch_year", "degrees", "branches", "seat_limit", "ends_on", "org_id"}`), which
  returns the `join_url`; `{"id", "active": false}` revokes it, `{"id", "rotate": true}` issues a
  new link. `GET /api/admin/campus/cohorts` lists cohorts with seats taken. Event `invite_link_created`.
- **Invite link** `/campus/join/<token>` (noindex): the institution's name, end date and three
  choices (graduating year, degree, branch; only the ones the cohort restricts). Submitting keeps
  them in the browser (`guaq.campusJoin`) and opens the app; after sign-in the app claims the seat
  (`POST /api/campus/join`, signed-in only). An ended, revoked or rotated link shows "This invite
  link has ended" (404).
- **Seat** (`campus_seats`): one student in one cohort; ended, never deleted. The cohort row is
  locked while a seat is granted, so two students cannot both take the last seat; rejoining keeps
  the seat and updates the batch. Event `seat_joined` with `institution_id`.
- **Entitlement**: while the cohort is active and today is inside its dates, the student's plan is
  Pro for the feed, the map's role list, alerts and the app's paywalls
  (`campus_seats.effective_tier`, read in `plan_tier_for`, `_map_tier`, `/api/user/profile` and the
  feed). It never lowers a paid plan, never grants Ultimate (referrals) or any intel access, and
  writes nothing to `plan_tier` (that stays webhook-only, docs/billing.md). When the pilot ends the
  student is simply on their own plan again, saved roles and tracker untouched (acceptance test 5).
  The lookup runs in a savepoint: a failed read means no seat, never a broken request.
- Tested on Postgres: create, join, wrong branch refused, limit enforced, rejoin, revoke, rotate
  (old link dead, seats kept), expiry. Unit tests: `tests/test_campus_seats.py`.

## Slice 2, part B: batch report and weekly email (2026-12-23)

Shipped in `scraper/campus_report.py`.

- **Report page** `/campus/report/<token>` (noindex): students joined, active and applying in the last
  7 days, applications by role type, open entry-level roles in India per branch, and a skill table
  (share of live postings asking, share of resumes showing, whether the syllabus has it, next step).
  Student counts under 5 are not shown; resume shares need 5 resumes and 5 students with the skill.
  There is no per-student row.
- **Access** is a capability link, not an org sign-in: pilot institutions have no Clerk organisation
  yet, and the page holds only aggregates. It is returned as `report_url` by the admin cohort API and
  rotated with the invite link. Move it behind the org role when institutions have accounts.
- **Syllabus**: pasted as text on the report page; only recognised skill names are stored.
- **Weekly email**: Monday 09:40 IST to `report_email` (set on the cohort through the admin API),
  from the same query as the page.
- Not built: "top reasons a role was not open" (needs a per-role eligibility reason), outcomes
  (published only above 200 logged applications), per-student view and the white-label placements page
  (both wait on reviewed consent wording).

## Page v2 (2026-12-20)

The /campus page now sells cohort skill-gap telemetry, not a placement dashboard alone
(positioning from the 2026-12-16 GTM review: never "resume tool" or "job board").

- **View as**: a Placement head / HoD or dean / Provost or VC switch shows each audience its own
  panels (client side only; no roles exist yet).
- **Three-way skill gap**: per skill, the share of entry-level postings asking for it, whether the
  syllabus teaches it, and the share of the batch's resumes listing it, with the action it
  implies: add to the syllabus (HoD), students learn it but do not show it (placement cell), or
  point students to a free course. Real pilots compute it from live postings, the syllabus the
  college uploads and the resumes students import.
- **Before they apply**: for a sample role, the skills the posting asks for, the ones the student
  shows, and one finishable step for each missing skill. In the product this sits on each Apply.
- **Readiness by school** (leadership): open roles, 30-day change and the top gap per school.
- **Your placements page** (white label): off-campus offers students opt to share, counted as the
  college's placements under its own logo. Initials, role type and city only in the demo; no
  employer is invented for a sample student.

Every number is still sample data (rule 1 in `campus.py`). Slice 2 has to add: syllabus upload and
parsing (`syllabus_parser.py` exists), the resume-skill rollup per batch, the opt-in flag and the
branded placements page.

## Acceptance tests (section 3.1)

1. The demo shows only labelled sample data, never real student data. *(slice 1: `tests/test_campus.py`)*
2. A student never sees a price or paywall while the pilot or licence is active.
3. The dashboard shows batch-level numbers only; a single student only with their consent.
4. Eligibility counts use batch year, degree and branch only. *(slice 1: no CGPA or backlog anywhere)*
5. Ending a licence moves each student to the free plan with no loss of saved roles or tracker data.
6. The weekly email arrives the same weekday each week and its numbers match the dashboard exactly.
7. PostHog records `seat_joined` with `institution_id`, so the Sunday scorecard can count pilots and paid licences.

## Owner steps

- Show `/campus` and this sheet to the institutions in LOI discussion; confirm what placement platform
  each already uses before positioning against it.
- Read new requests at `GET /api/admin/campus-pilots` (or the `pilot_requested` event) and call within one
  working day.
- Get the consent wording for per-student views reviewed before slice 2's individual view ships.
