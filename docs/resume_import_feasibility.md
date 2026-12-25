# Resume-driven onboarding pre-fill - feasibility & scope

**Question asked:** can we import data from LinkedIn, PDF/DOCX/Google Docs/LaTeX resumes
(links or native uploads) to skip onboarding steps - using plain regex and local NLP
(TF-IDF, cosine) only, no AI/LLM?

**Short answer: yes, for most of the wizard, with tooling this codebase already has half
of.** The parts that don't fit a regex/dictionary approach are exactly the parts resumes
don't reliably state anyway (work authorisation, target city, pay), so the "skip this
step" list and the "keep asking" list turn out to line up with the fields resumes
actually carry.

## What onboarding currently asks (`steps()` in `dashboard_template.html`)

`stage` → `education` → (`grad` if in college, else `exp` [+ `leadership` if YOE≥3]) →
`categories` → `workauth` → `location` → (`routes`, conditional) → `employment` →
`skills` → `referral`. College name/CGPA were already dropped from the wizard in a prior
pass - nothing in the index gates on either, so they weren't worth the taps.

## Per-field extractability (no AI, regex + dictionary matching only)

| Field | Extractable? | How |
|---|---|---|
| `skills` | **Yes - already built.** | `suitability_scorer.extract_resume_skills()` + `SKILL_DICTIONARY` (6 categories, ~140 terms, self-improving via `skill_syncer.py`) already do exactly this against arbitrary resume text. Zero new code. |
| `categories` (domain) | **Yes.** | Reuse `sector_adapters.DOMAIN_MATCHERS` / `hierarchical_tagger`'s keyword-pattern approach - the same deterministic matching already classifying every scraped job title+description. Running it against resume text instead of a job posting is the same function, different input. |
| `education` (level) | **Yes.** | Regex over degree abbreviations: `B\.?Tech\|B\.?E\.?\|Bachelor` → bachelors, `M\.?Tech\|M\.?S\.?\|Master` → masters, `Ph\.?D` → doctorate. High-confidence, low-ambiguity vocabulary. |
| `grad_year` / `grad` (in-college) | **Yes, mostly.** | A degree line's trailing year, or `Expected 20XX` / `20XX (Expected)`. Ambiguous only when a resume lists multiple degrees with no clear "current" marker - falls back to "ask". |
| `exp` (YOE) | **Yes, mostly.** | Sum date ranges (`Jan 2021 – Present`, `2019-2023`) in an experience section; `Present`/`Current` as an end date is what also answers `stage` (already working vs in college). |
| `leadership` | **Partial.** | Title-based regex (`Engineering Manager`, `Lead`, `Head of`, `Director`) - same rank/leadership disambiguation `taxonomy.py` already does for job titles (`strip_non_rank_senses`, IC-vs-manager split), reused rather than rebuilt. Confidently right on explicit titles; silent (falls back to asking) otherwise, same as the platform's inference rule elsewhere: "an inference must never exclude." |
| College name | **Yes, if listed.** | Substring/fuzzy match against the existing `COLLEGES` suggestion list in the template - it's decoration text on an `<input>` today, but the same list is a ready-made lookup table. |
| `work_auth` | **No.** | Resumes almost never state visa/citizenship status explicitly (a handful say "US Citizen" or "Authorized to work in X" - cheap to catch as a bonus, but not something to rely on). Keep as an explicit question - this is also the platform's one onboarding answer that gates a hard filter, so a wrong guess here is the worst place to guess. |
| `location` (target city/country) | **No.** | A resume's address is where someone *lives*, not where they want to *work* - conflating the two was already identified elsewhere in this codebase as a mistake class. Keep asking. |
| Pay range | **No.** | Never stated in a resume. Keep asking. |
| `employment` (type wanted) | **Weak signal only.** | Past employment type isn't the same question as "what are you looking for now" - keep asking, maybe pre-select based on `stage`/`exp` the way `employmentOptions()` already narrows the choice list. |
| `routes` / `referral` | **No.** | Forward-looking preference questions with no resume signal at all. |

Net: **skills, categories, education level, grad year/experience, and (softly)
leadership and college name** can be pre-filled with real confidence - roughly half the
wizard's steps, and the ones people find most tedious to fill (skills especially, since
it's currently a large tree-cascade tap-fest). **work_auth, location, pay, and the
forward-looking preference steps must stay as explicit questions** - no source of resume
text answers them honestly, and guessing wrong on `work_auth` specifically would
recreate a bug this codebase has already paid for once (showing people roles in
countries they can't work in).

## Where the "TF-IDF / cosine" half fits

Note what TF-IDF/cosine is *for* here versus what it isn't. `suitability_scorer.py`
already has `calculate_tf_idf_similarity()` - cosine similarity between two texts. That's
the right tool for *matching* a parsed resume against a job description (which the
platform already does, live, for every feed request). It is **not** the right tool for
*extracting* structured fields like "years of experience" or "degree level" out of a
resume - that's a parsing problem, and this codebase's own precedent (`hierarchical_tagger.py`,
explicitly regex/dictionary-based, "not an LLM... deterministic pattern matching") is the
correct model to follow for extraction, not TF-IDF. So the real shape of this feature is:
**regex + dictionary matching for extraction, TF-IDF/cosine only for the
already-existing resume-vs-job scoring** - which is exactly the "no AI" ask.

## Source-by-source feasibility

| Source | Feasible without AI? | Notes |
|---|---|---|
| **Native PDF upload** | **Yes.** | Needs a text-extraction library - not in stdlib. `pdfplumber` or `pypdf` (pure-Python, no native deps, MIT-licensed) is the standard choice; one new pinned dependency, no AI involved. |
| **Native DOCX upload** | **Yes, zero new dependencies.** | A `.docx` is a zip of XML - stdlib `zipfile` + `xml.etree.ElementTree` extracts the body text directly. No library needed at all. |
| **Native TXT/paste** | **Yes, trivially.** | Already plain text. |
| **LaTeX source (`.tex` upload)** | **Medium confidence.** | Strip `\commands{}` and comments with regex, keep literal text, then run the same text pipeline. Works reasonably for section headers and skill/keyword text; date-range extraction is less reliable since resume LaTeX classes (`moderncv`, `altacv`, `deedy-resume`, hand-rolled) format entries very differently. Recommend: if a compiled PDF of the same resume is available, prefer that over parsing the `.tex` - same underlying pipeline, far more consistent input shape. |
| **Google Docs link** | **Yes, but only for link-shared docs.** | A doc shared as "Anyone with the link can view" is fetchable with a plain unauthenticated `GET` on `https://docs.google.com/document/d/<ID>/export?format=txt` - no API key, no OAuth, stdlib `urllib` is enough. A **private** doc needs real Google OAuth (consent screen, Drive API scope, token storage) - a materially bigger, separate integration. Recommend shipping the public-link case first and clearly labeling the requirement ("share as viewable first"), not silently failing on a private doc. |
| **LinkedIn** | **Not via scraping - don't build that.** | LinkedIn has no public unauthenticated export of a profile, and scraping a profile page programmatically violates LinkedIn's ToS, is fragile (login walls, rate limiting), and is exactly the kind of thing this project's own scraper deliberately avoids doing to *other* sites' member data. The real, sanctioned path: LinkedIn's own **"Get a copy of your data"** self-export, which the member downloads themselves as a ZIP of CSVs (`Profile.csv`, `Positions.csv`, `Education.csv`, `Skills.csv`, ...). Parsing that ZIP is stdlib `zipfile` + `csv` - trivial, reliable, and zero ToS risk, since it's data the member already has and is choosing to hand over. Recommend this as "LinkedIn import," not scraping. |

## Suggested architecture (if this gets built)

One new module, `resume_parser.py`, in two clearly separated stages - mirroring the
extract-then-classify split `scraper.py`/`hierarchical_tagger.py` already use for jobs:

1. `extract_text(file_bytes, mime_or_ext) -> str` - dispatches by file type
   (PDF/DOCX/TXT/TEX/LinkedIn-ZIP), returns flat text (or a small dict of sections for
   the LinkedIn CSVs, which are already structured).
2. `parse_profile_fields(text) -> dict` - the regex/dictionary layer: calls
   `suitability_scorer.extract_resume_skills()` and the domain matchers directly rather
   than reimplementing them, plus a handful of new small regexes (date ranges, degree+year,
   "Present"/"Current", college-name lookup against the existing `COLLEGES` list).

In the wizard: an optional first step, "Upload your resume" (skippable - this must never
become a second mandatory hurdle in a flow already flagged as high-dropoff). A successful
parse **pre-fills** `state.profile` fields and **visually shows** each pre-filled step
already answered with an "edit" affordance, rather than silently skipping it outright -
matching this codebase's own standing rule that an inference must never quietly exclude
or lock out correction (the same principle `inference.py`'s visa-sponsorship signals
follow: shown as a distinguishable estimate, never presented as equivalent to a stated
fact). A field extraction can't confidently produce still asks the question exactly as
today.

## Rough scope (first shippable version)

| Piece | Estimate |
|---|---|
| DOCX text extraction (stdlib only) | ~0.5 day |
| PDF text extraction (`pypdf`, new pinned dependency) + tests | ~1 day |
| Field-extraction regexes (YOE, grad year, education level, college name) + tests | ~1.5 days |
| Wiring in the already-built skill/category matchers | ~0.5 day (mostly reuse) |
| Wizard integration: upload step, pre-fill, "edit this" affordance, skip logic | ~2 days |
| LinkedIn data-export ZIP import (stdlib) | ~1 day |
| Public Google Doc link import (stdlib `urllib`) | ~0.5 day |
| LaTeX `.tex` source stripping (medium-confidence path) | ~1 day |
| **Total** | **~1.5–2 weeks** for one person, covering PDF/DOCX/TXT/TEX upload, a public Google Doc link, and LinkedIn's official data-export ZIP - pre-filling skills, categories, education level, YOE/grad-year, and (softly) leadership and college name. |

**Explicitly out of scope, don't build:** live LinkedIn profile scraping (ToS/legal
risk, brittle); private Google Docs via OAuth (a real, separate auth integration -
revisit only if the public-link path proves too limiting in practice); extracting
work authorisation, target location, or pay from resume text (not reliably present,
and wrong on the one field - work auth - that gates a hard filter is the platform's
single worst place to guess).

## Hidden-text check on the uploaded file (`resume_scan.py`)

An import also says whether the file holds text people cannot see, and tells only the person who uploaded it. For a PDF
it compares each word of the text layer (`pypdfium2`) with the pixels drawn in its box: no contrast, off the page, under
1.5 pt, or invisible text under other words. For a DOCX: hidden runs, text in its background colour, under 2 pt, and
instructions in comments, headers or properties. No OCR, no model.

- A finding needs three hidden words **and** an instruction inside them. Hidden words alone are a layout note ("line 31
  runs off the page"). Over 405 different real PDFs: 6 had three or more hidden words, no finding.
- Rotated, encrypted and unmapped-font files answer `unknown`, and the page then says nothing.
- It never says "clean". Instructions in pictures, odd fonts and other languages are missed.
- The scan runs in a child process, one at a time, with a 3 s and 1 GB limit, so a crafted file cannot stop the server.
  The file stays in memory. Nothing is stored; the log line has the state, the word count and the check version.
- `pypdfium2` is imported only in the child. Until it is in `requirements.txt` a PDF answers `unknown`; DOCX works.
