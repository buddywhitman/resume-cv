---
type: note
title: "onboarding friction"
---

# Onboarding friction - diagnosis and proposal

Written 2026-09-23 after reading the wizard's actual wiring (`steps()`, `obNext()`,
`renderOnboard()`, `saveOnboardingDraft()`, `resume_parser.parse_profile_fields`) rather
than from generic CRO advice. Every claim below cites the code that makes it true, because
the useful findings here are all things the codebase already believes but the UI does not
yet act on.

**Status (2026-09-29): all five stages shipped.** Stages 0/1/5 landed first; 2/3/4 were
built directly from this doc's own proposal below without waiting for Stage 0's telemetry
to accumulate real data (a deliberate call - see docs/sprint.txt's 2026-09-29 entry for
why, and for how Stage 2's step-key tension against `editProfileStep`/existing tests was
resolved). Read this doc for the reasoning; read the code for what actually shipped.

---

## The one-paragraph version

The wizard shows **9–11 screens**. Exactly **two** of them are mandatory. The code already
knows this and says so out loud - `obNext()` validates `stage` and `grad` and nothing
else, with the comment *"the two answers everything downstream branches on. Everything
else can be skipped - an absent preference widens the feed, never narrows it."* Meanwhile
the resume importer already fills **twelve** of the fields those screens ask for, and then
the wizard walks the user through every one of them anyway. We are asking people to
hand-confirm data we already extracted, to answer questions that do not gate anything, on
a path we label **"Step 1 of 11"** before they have seen a single job.

---

## What the code actually does

### Step list - `steps()`, line ~6901

```
resume → stage → education → [grad | exp (+leadership if exp≥3)]
       → categories → workauth → location → [routes] → employment → skills → [referral]
```

Typical student: **11 screens**. Typical professional: **9–10**.

The conditional gating that already exists is good and should be kept as the model for
everything below:

| Step | Gate | Why it is right |
|---|---|---|
| `college` | **removed entirely** | Nothing in the index gates on CGPA or college name - "two extra taps bought no better matching" |
| `leadership` | only if `exp[1] ≥ 3` | "Asking a new grad to choose between IC and manager is asking them to guess" |
| `routes` | only if `abroadIsAmbiguous()` | Only asked when work-auth and desired-location genuinely disagree |
| `referral` | only if no code already on profile | A code arriving via `?r=` is not re-typed |

That is four steps already conditioned on whether the question is *real for this person*.
The proposal below is the same instinct, applied to the six steps that escaped it.

### Only two answers are required - `obNext()`, line ~7663

```js
if (k === "stage" && !p.stage) { toast("Pick one to continue."); return; }
if (k === "grad") { … if (!p.grad_year) { toast("Pick your graduation year…"); return; } }
```

Nothing else blocks. **9 of 11 screens are optional and the UI never says so.**

### The resume importer already answers most of it - `parse_profile_fields`

It returns `stage`, `education`, `education_status`, `field_of_study`, `grad_month`,
`grad_year`, `exp`, `leadership_track`, `categories`, `skills`, `cities`,
`location_countries` - **twelve fields, which is every question in the wizard except
`workauth`, `employment` and `referral`.**

And then, at the import handler (line ~7461):

```js
// …this is a PRE-FILL, not a locked answer, so the wizard still walks through
// and shows each of the steps.
```

That single design decision is, I think, the largest single source of drop-off. Someone
who does the most generous thing available to them - hands us their whole CV - is
**rewarded with the full 11-screen gauntlet**, now pre-filled. The effort they just saved
us buys them nothing they can perceive.

### Four of the remaining steps duplicate the feed's own filters

The feed sidebar already renders filter groups for `routes, cities, kinds, mode, pay, org,
cats, fresh`. So `categories`, `location`, `employment` and (via skills-based ranking)
`skills` are being asked **before** the user sees the product, and then offered **again**
as filters after. The onboarding version is strictly worse: it is asked blind, with no
result count to react to.

### We cannot see where people drop

The only onboarding analytics events in the entire template are `resume_import` and
`onboarding_completed`. There is **no per-step event**. We know people leave; we cannot
say from which screen. Every number below is therefore a hypothesis until instrumented -
which is why that is step 0.

### What is already good and must not be regressed

- **Autosave per step** (`saveOnboardingDraft()` on every advance) - so "finish later" is
  nearly free to build; the data is already being persisted mid-wizard.
- **Per-step URLs + history** - Back works, deep links resume mid-wizard.
- **A skip control on every step after the first**, duplicated above the fold because the
  footer fell below it at 1280×800.
- **Typeform-style auto-advance** on single-select steps.
- **Work authorisation is deliberately a hard filter, not a preference** - a legal fact
  about which jobs a person can accept. A tester was shown roles in Israel he had no way
  to take. This one must stay, and stay accurate.

---

## Why the existing "Skip this" is not enough

It exists, it is visible, and it still does not work, for three reasons:

1. **It costs 8 decisions.** Skipping is per-step. Skipping "the rest" is not offered, so
   the cheap path is still eleven interactions long.
2. **"Skip" reads as "lose".** People skip a question they think matters and feel they
   have degraded their own results. There is no signal that absent = wider.
3. **"Step 1 of 11" sets the price up front.** The denominator is the first thing on
   screen (`'Step ' + (i+1) + ' of ' + S.length`). A visible 11 is a reason to leave
   before starting.

---

## Proposal

Staged so each stage ships independently and is measurable on its own. Effort is my
estimate; risk is about what breaks if the idea is wrong.

### Stage 0 - Instrument (do this first, always)

Add four events: `onboarding_step_viewed` (step key, index, total, whether pre-filled),
`onboarding_step_advanced` (answered vs skipped, ms on step), `onboarding_step_skipped`,
`onboarding_abandoned` (last step seen). `track()` already exists and PostHog is already
wired; this is an afternoon.

Without it, every change below is a guess, and we will not be able to tell a win from a
seasonal wobble. **Effort: S. Risk: none.**

### Stage 1 - The resume becomes the onboarding

If the import filled ≥N fields, do **not** re-walk them. Go straight to a single
**confirmation screen**:

> **Here's what we read from your CV.** Fix anything wrong - or go straight to your jobs.
> Studying · B.Tech EEE · graduating Jul 2027 · Bengaluru, Hyderabad · 9 skills
> `[Looks right - show my jobs ↗]` `[Let me fix something]`

Then ask only what the CV cannot contain: **work authorisation** (a legal fact, never on a
CV) and, if ambiguous, `routes`. That is **3 screens instead of 11** for the highest-intent
users we have.

"Let me fix something" opens the existing per-field editors - `editProfileStep` already
does exactly this from the profile screen, so the editing path is built.

**Effort: M. Risk: low** - the data is already extracted and already written to
`state.profile`; this changes presentation, not parsing. **This is the highest-value
change in the document.**

### Stage 2 - Minimum viable profile: three questions

For people without a CV, the mandatory set is `stage`, `grad`/`exp`, `workauth`. Ask those
three, then **drop them into the feed**. Everything else becomes either a filter (it
already is one) or a progressive nudge (Stage 4).

Merge the three into **one screen** where possible - `stage` and `education` and `grad` are
three selects that fit together as a single sentence:

> I'm **[still studying ▾]** for a **[Bachelor's ▾]**, graduating **[Jul ▾] [2027 ▾]**

This is the "merge lightweight screens" idea, done as a sentence rather than a stack of
cards - it reads as one question, not three. **Effort: M. Risk: low.**

### Stage 3 - Show the feed working while they answer

Put a live count under the question, fed by the same `/api/jobs` call the feed uses:

> **2,341 roles match you so far** → *(answer categories)* → **1,204 roles, better ranked**

This converts every optional question from a tax into a visible lever, which is the
"do, don't show" principle applied literally. It also makes skipping honest: the count
goes **up**, demonstrating the thing the code comment already asserts - absent preference
widens the feed.

**Effort: M–L** (needs a debounced count endpoint; `/api/jobs` already returns
`total_count`). **Risk: medium** - a slow or wrong count is worse than no count.

### Stage 4 - Progressive profiling in the feed

Everything cut above returns as **one contextual nudge at a time**, earned by behaviour:

- Saved 3 roles in one category → *"Mostly design roles. Want to see only those?"* → sets
  `categories` in one tap.
- Scrolled past 40 roles in cities they never pick → *"Only showing Bengaluru?"*
- Clicked a visa-sponsored role → *"Want us to filter for sponsorship?"* → sets `routes`.

Each nudge is one tap, dismissible, and asked at the moment the answer is obvious to the
user - which is the opposite of asking it on screen 6 of 11 before they have seen a job.

**Effort: L. Risk: low** (purely additive; each nudge ships alone).

### Stage 5 - Replace "Skip" with "Later", and drop the denominator

- **"Skip this" → "Do this later"**, and queue it onto a profile checklist. Skipping feels
  like forfeiting; deferring feels like managing. Same click, different meaning, and the
  checklist gives Stage 4 a home.
- **Remove `of 11`.** Show a bar with no denominator, or better, the honest promise:
  *"About 40 seconds"* / *"2 questions left"* once the mandatory set is what remains.
- Add **"Show me jobs now"** on every optional step - the single-press escape that
  currently requires eight presses. It is exactly `finishOnboard()`, which already exists.

**Effort: S. Risk: low.** This is the cheapest stage and probably the second-best
ratio after Stage 1.

---

## Things I considered and would *not* do

- **Deleting `workauth`.** It is the one preference that is legitimately a hard filter. A
  tester was shown roles he could not legally take. Keep it, and keep it early.
- **Deleting the wizard entirely / pure progressive profiling.** The feed's ranking is
  genuinely better with `stage` and `grad_year`, and a first feed that is visibly
  mis-ranked is its own kind of churn. Three questions is the floor, not zero.
- **Social/Google-profile import as a replacement for the CV.** LinkedIn's export is
  already supported via the `.zip` path; a fresh OAuth integration is a lot of surface for
  data we largely already get.
- **A progress bar that lies** (showing 60% at step 3 of 11). It buys one session and
  costs trust the moment they count the screens.

---

## Suggested order, by value ÷ effort

1. **Stage 0** - instrument. Nothing else is measurable without it.
2. **Stage 1** - resume → confirm → feed. Biggest single cut (11 → 3) for our
   highest-intent users, and the parsing work is already done.
3. **Stage 5** - "Later" + no denominator + "Show me jobs now". Cheap, same day.
4. **Stage 2** - three-question minimum, merged into one sentence.
5. **Stage 3** - live match count.
6. **Stage 4** - progressive nudges.

## What to measure

Per-step drop-off (Stage 0 gives this), time-to-first-feed-view, and the one that actually
matters: **activation = user views the feed AND opens or saves ≥1 role in the first
session**. Onboarding completion is a vanity metric here - a user who answers three
questions and finds a job they apply to has activated; one who completes all eleven and
leaves has not.
