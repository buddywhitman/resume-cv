> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md).

# Liveness: taking down what the employer took down

The promise: the employer's own careers site is the source of truth. When a posting leaves it,
it leaves Employed, before anyone spends a minute applying. Other sites wait for a recruiter to
remove a listing by hand; we look.

## Three layers, cheapest first

```mermaid
flowchart LR
  A["8-hourly scrape"] -->|board scraped cleanly| B["board diff: rows the board no longer lists retire (closed_reason=board_diff)"]
  A -->|"error, timeout, backoff, degraded, aggregator"| C["liveness sweep (Actions, every 12h)"]
  D["Apply click"] --> E["click check: fresh rows skip; stale rows checked, the person waits 0.9s at most"]
  C --> F["job_liveness + jobs.closed_at"]
  E --> F
```

1. **Board diff** (`scraper.py`, unchanged logic): `touch_seen` re-stamps rows a clean scrape
   listed; `purge_stale_target_listings` retires the rest and now records `closed_at` and
   `closed_reason = 'board_diff'`.
2. **Sweep** (`liveness.py`, `.github/workflows/liveness-sweep.yml`): candidates are active rows
   that someone clicked in the last 7 days, aggregator rows, and rows whose board has no recent
   clean scrape or that no scan re-confirmed in 26 hours. Each is checked against the ATS's own
   per-posting API (Greenhouse, Lever, SmartRecruiters, Workday CXS) or else the posting page.
3. **At the click**: `/go/<id>` and the feed's Apply button (`/api/job/<id>/live`) check a row
   that was not re-confirmed in the last 3 hours (or checked open in the last 6). A closed role
   shows "has taken this role down" instead of the employer's page, and the card disappears.
   A slow or failed check never blocks: after 0.9 seconds (`CLICK_WAIT_S`) the person goes through, and the
   answer is stored when it comes, so the next visitor has it. The check is for people: a signed
   link, or a request in which the browser says a link was followed (`Sec-Fetch-Mode: navigate`). Everything else on
   `/go/` (named crawlers, and about 2,000 requests a day from bots that give no name, 2 January 2027) is redirected on
   what we already know, asks no employer and is not counted as a click.
   `LIVE_CHECK_ON_APPLY=false` turns the network check off.

## What counts as closed

| evidence | result |
|---|---|
| ATS API 404/410 for this posting id (Greenhouse, Lever, SmartRecruiters) | closed at once |
| page 404/410 | closed at once |
| Workday CXS 404 (tenant is inferred from the host) | suspect |
| page 200 with closed wording ("no longer accepting applications", "position has been filled", ...) | suspect, unless the page also has an apply control |
| Google Form that takes no more answers (redirect to `/closedform`) | closed at once |
| posting URL with a job id redirected to a URL without one | suspect |
| JSON-LD `validThrough` in the past | suspect |
| 403, 429, 5xx, timeout, DNS, TLS, robots refusal | **unknown: never evidence** |

Suspect twice, at least 6 hours apart, is closed. At the click, wording alone is never enough.

Closing is reversible: a later scrape that lists the row runs `touch_seen` or the upsert, which
set `is_active = TRUE` and clear `closed_at`. Bookkeeping lives in `job_liveness` so a sweep
does not rewrite `jobs` rows that are still open.

## Operating it

```bash
python liveness.py sweep --limit 500            # dry run in-process
python liveness.py sweep --limit 500 --apply
SELECT closed_reason, COUNT(*) FROM jobs WHERE closed_at > NOW() - INTERVAL '1 day' GROUP BY 1;
SELECT state, reason, COUNT(*) FROM job_liveness GROUP BY 1, 2 ORDER BY 3 DESC;
```

Before trusting a new rule, probe a sample of the rows it would close by hand. The purge
history in ARCHITECTURE.md §7 is the reason: deduplicate by URL first, or the measurement reads
a live twin.
