# Ethics and conduct

Not legal advice. Items marked **[COUNSEL]** need a lawyer before publication.

Audit files cited as `business/compliance/...` are in the private `Guaq-AI/guaq` repository, under `ventures/employed/`.

## What the code does today (checked, not assumed)

* Outbound probes and board reads go through `scraper/crawl_policy.py`: one identifying User-Agent
  (`EmployedBot/1.0 (+https://jobs.guaqai.me/bot; ...)`), robots.txt fetched and obeyed (cached 24h),
  Crawl-delay honoured, per-host concurrency capped. `liveness.py` uses it; a robots refusal reads as
  `unknown`, never as evidence of closure.
* **History matters.** The 2026-11-16 audit (`business/compliance/crawling-conduct-audit-2026-11-16.md`)
  found that before `crawl_policy.py` the scraper did not read robots.txt and sent a browser User-Agent,
  and that browser-driven sources use `playwright-stealth`. Consequences for research:
  * Only data collected **after** the conduct fix is in scope for any study that describes crawling.
  * Do not describe the whole index as collected under the current conduct. State the cut-off date
    and which sources still use browser automation. **[COUNSEL]** whether any pre-fix data may be used.
* Liveness probes never use Playwright or stealth.

## Personal data

* PersonaBench personas are synthetic or hand-written. No real user profile enters a benchmark without
  explicit consent and anonymisation (the PII inventory is `business/compliance/pii-inventory-2026-11-16.md`).
* `apply_events` and the application tracker contain personal behaviour. They are used only as
  aggregates (never row-level) and only under the privacy policy's stated purposes **[COUNSEL]**; position-bias
  correction in Study 1 needs per-click rank, which stays inside the database and is never released.

## Job-posting text

Postings are third-party content. Releasing them, even for research, may breach employer or ATS terms
and copyright. Default: release identifiers, URL fingerprints, our derived labels and code, not text
**[COUNSEL]**. Never release text of postings from sources whose terms forbid it (LinkedIn and similar
aggregators are excluded outright).

## Employers and applicants

* Closure measurements about named employers are reported in aggregate by ATS vendor and sector; naming
  an individual employer as a "ghost-job poster" needs a stricter evidence standard than a rate and is
  not planned.
* Findings that could change applicant behaviour (e.g. "roles at X are usually already filled") are
  reviewed for the harm of being wrong before release.

## Disclosure

Any LLM used for annotation is disclosed with model, date and rubric version; the system under test never
calls a model at inference. Limitations sections state catalogue bias and the conduct cut-off.
