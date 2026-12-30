---
type: note
title: "README"
---

# job_scraper - Pulkit's career alert system

Scrapes 90+ target companies every morning. No LLMs. Playwright + regex + Postgres.

## One-time setup

```bash
# 1. Install dependencies
pip install playwright psycopg2-binary httpx python-dotenv
playwright install chromium

# 2. Database
createdb job_alerts
python -c "from scraper import DB; DB('postgresql://localhost/job_alerts')"

# 3. Environment
cp .env.example .env
# Edit .env: set DATABASE_URL, GITHUB_TOKEN

# 4. Test one target
python scraper.py --dry-run --target nvidia

# 5. Full dry run
python scraper.py --dry-run
```

## Daily workflow

```bash
# Morning (run by cron at 7:30am)
python scraper.py

# Review new roles
python review.py

# Mark decisions
python review.py --applied 42   # applied
python review.py --mark 37      # skip, mark reviewed

# Stats
python review.py --stats
```

## Cron setup (add to crontab -e)

```
# Run scraper 3x daily: 7:30 AM, 1:30 PM, 7:30 PM IST (which corresponds to 02:00, 08:00, 14:00 UTC)
30 2,8,14 * * * cd /path/to/job_scraper && /usr/bin/python3 scraper.py >> /tmp/scraper_cron.log 2>&1
```

Or use systemd timer (more reliable):

```ini
# /etc/systemd/system/job-scraper.service
[Unit]
Description=Job alert scraper

[Service]
Type=oneshot
WorkingDirectory=/path/to/job_scraper
ExecStart=/usr/bin/python3 /path/to/job_scraper/scraper.py
User=pulkit
```

```ini
# /etc/systemd/system/job-scraper.timer
[Unit]
Description=Run job scraper 3x daily (7:30 AM, 1:30 PM, 7:30 PM IST)

[Timer]
OnCalendar=*-*-* 07:30,13:30,19:30:00 Asia/Kolkata
Persistent=true

[Install]
WantedBy=timers.target
```

## Windows Task Scheduler Setup (Runs every 8 hours)

To register the task to run 3x daily starting at 7:30 AM on Windows:

```powershell
schtasks /create /tn "JobScraper" /tr "d:\OneDrive\Documents\repos\resume-cv\venv\Scripts\python.exe d:\OneDrive\Documents\repos\resume-cv\scraper\scraper.py" /sc HOURLY /mo 8 /st 07:30 /it
```

```bash
sudo systemctl enable job-scraper.timer
sudo systemctl start job-scraper.timer
```

## ATS methods used

| Method | Companies | Notes |
|---|---|---|
| `greenhouse_api` | Tenstorrent, Cloudflare, HuggingFace, etc | Public JSON API, no auth |
| `lever_api` | Ultraviolette, Pixxel, Razorpay, etc | Public JSON API, no auth |
| `ashby_api` | Sarvam, Supabase, Neon, Vercel, etc | Public JSON API, no auth |
| `workday_api` | NVIDIA, AMD, Qualcomm, NXP, Intel, etc | Hidden POST API, may 403 sometimes |
| `google_api` | Google/DeepMind | Careers search API |
| `microsoft_api` | Microsoft/MSR | GCS web API |
| `github_api` | vLLM, AITER | Track OSS contribution opportunities |
| `playwright_html` | Custom sites (Graviton, Zerodha, Tonbo, etc) | Headless Chromium, page hash change detection |

## Regex tuning

Edit `ROLE_INCLUDE`, `ROLE_EXCLUDE`, `LOCATION_INCLUDE` in `scraper.py`.

Current filters accept:
- intern, internship, new grad, entry-level, junior
- software/systems/embedded/firmware/ML/AI/data/compiler/kernel/infra engineer
- quant developer
- founding engineer
- remote, India, Bengaluru, Hyderabad, Pune, Mumbai, Chennai

## Known issues / manual fallbacks

- **Workday** sometimes 403s without a browser session. If a Workday company consistently fails,
  switch its `scrape_method` to `playwright_html` in targets.json.
- **Graviton, Quadeye, Alphagrep**: Sites are sparse. The Playwright scraper detects page *changes*
  and flags them. You still need to visit the page manually when flagged.
- **Samsung R&D**: Heavy JS. Playwright scraper may not extract jobs reliably - add explicit
  selectors for their job card CSS class if needed.
- **TI (Taleo)**: Taleo is notoriously hard to scrape. Consider checking manually weekly.

## Adding a new target

Add an entry to `targets.json`:

```json
{
  "id": "my_company",
  "name": "My Company",
  "tier": 1,
  "track": ["systems"],
  "ats": "greenhouse",
  "careers_url": "https://mycompany.com/careers",
  "scrape_url": "https://boards-api.greenhouse.io/v1/boards/mycompany/jobs?content=true",
  "scrape_method": "greenhouse_api",
  "greenhouse_id": "mycompany",
  "india_offices": ["Bengaluru"],
  "notes": "..."
}
```

For unknown ATSes, use `"scrape_method": "playwright_html"` as fallback.

## Database schema

```sql
CREATE TABLE jobs (
    id              SERIAL PRIMARY KEY,
    fingerprint     TEXT UNIQUE NOT NULL,   -- sha1 for dedup
    target_id       TEXT NOT NULL,
    company         TEXT NOT NULL,
    title           TEXT NOT NULL,
    url             TEXT NOT NULL,
    location        TEXT,
    job_id          TEXT,                   -- ATS-native ID
    posted_at       TEXT,
    scraped_at      TIMESTAMPTZ DEFAULT NOW(),
    reviewed        BOOLEAN DEFAULT FALSE,
    applied         BOOLEAN DEFAULT FALSE,
    notes           TEXT
);
```
