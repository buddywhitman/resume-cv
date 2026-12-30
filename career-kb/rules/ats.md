---
type: note
title: "ats"
---

# ATS parsing rules (what the file must survive)

Common systems by employer type:
- **Big tech** and many US companies: Workday, Greenhouse, Lever, iCIMS, SuccessFactors, Taleo.
- **Startups:** Ashby, Greenhouse, Lever, Workable, SmartRecruiters.
- **Indian services, PSUs and banks:** Darwinbox, Oracle Taleo, in-house portals.
- **Quant firms:** Greenhouse, Workday, in-house.

Employed's own index records which ATS each employer uses (`company_profile`), so check it
per target.

| Rule | Why |
|---|---|
| Single column, no tables, text boxes, headers or footers for content | parsers read the reading order. Columns interleave and header/footer text is often dropped |
| Standard headings: Experience, Education, Projects, Skills, Publications, Open Source, Leadership | section classifiers key on these words |
| Dates `Mon YYYY - Mon YYYY` or `Present`, on the same line as the title | date extraction powers "years of experience" and recency filters |
| Title, company and location as plain text, in the same order for every entry | entity extraction |
| Real text PDF (LaTeX → pdflatex is fine) with embedded fonts; no ligature tricks that break copy-paste ("ﬁ") | keyword matching works on extracted text: test by copy-pasting from the PDF |
| No icons-as-text, no emoji, no unusual Unicode bullets; plain "•" or "-" | some parsers drop or garble them |
| Hyperlinks as visible text (`linkedin.com/in/buddywhitman`), not only anchor words | the URL survives text extraction |
| The file name `Pulkit_Kumar_<Track>_<Company>.pdf` | recruiters search their downloads |
| 1 page for new grad (US/India) | reviewers' rule of thumb, and some ATS previews show page 1 only |
| Match the application form exactly (titles, dates, GPA) | auto-reject rules compare form fields, and mismatches look like fabrication |
| Knockout questions (work authorization, relocation, grad date, GPA cutoffs) answered truthfully and consistently | most auto-rejects happen here, not on the résumé: see blockers.md and answers.yaml |

**LaTeX specifics** (your sources are .tex):
- Use `\usepackage[T1]{fontenc}`, `\usepackage{lmodern}` and `\pdfgentounicode=1` with
  `\input{glyphtounicode}` so text extracts cleanly.
- Avoid `\textsuperscript` in the middle of words ("I²C"). Write "I2C".
- Escape `%`, `$`, `&`, `#`.
- Check extraction with `pdftotext -layout file.pdf -` before sending.
