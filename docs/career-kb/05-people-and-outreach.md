---
type: note
title: "05 people and outreach"
---

# 05: Named contacts and outreach

Reference: `jobhunt/people.py`, `jobhunt/outreach.md`, `.claude/skills/jobhunt-deep`.

## Finding people without scraping social networks
Allowed sources: the company's own team/about/engineering pages and posting (hiring manager or recruiter names), the company blog bylines, papers and preprints (author lists), conference talks and programme pages, public GitHub (maintainers and reviewers near the user's own contributions), press interviews, ORCID. Not allowed: logged-in scraping of LinkedIn, guessed emails, anything behind a login or a paywall bypass.
Each contact record: `name, role, public_source_url, why_relevant (their exact public work), confidence (named-on-posting | team-page | byline | maintainer-adjacent), verify_note`. Names are never invented; an email is recorded only if the person publishes it. When a team-level name cannot be found, say so and give a search recipe (e.g. alumni of the user's college at the company) rather than a placeholder.

## Rules that survived contact with reality
- At least two named people per deep application, or an explicit "none public" with the search recipe.
- A VP or founder from a blog byline is a valid but weaker contact than a team member; label which.
- Prefer someone near the user's own work (a maintainer who reviewed adjacent code) over the CEO.

## Message shape and hard limits (asserted in code before writing)
- LinkedIn connection note <= 280 characters; first line is the person's specific work, then one matching proof with its number, then one small ask.
- Email body <= 120 words, subject <= 7 words; day-5 follow-up <= 50 words.
- First person, plain words, no flattery, no claims outside the KB; status stated truthfully ("PR open", "under review", never "accepted").
- Send order recorded; the system drafts, a human sends.
