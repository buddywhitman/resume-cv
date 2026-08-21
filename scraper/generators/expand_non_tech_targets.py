import json
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

NEW_NON_TECH_TARGETS = [
    # 1. Quantitative Finance, Investment Banking & PE
    {"id": "goldmansachs", "name": "Goldman Sachs", "tier": 1, "track": ["finance"], "ats": "custom", "careers_url": "https://www.goldmansachs.com/careers", "scrape_url": "https://www.goldmansachs.com/careers", "scrape_method": "playwright_html"},
    {"id": "morganstanley", "name": "Morgan Stanley", "tier": 1, "track": ["finance"], "ats": "custom", "careers_url": "https://www.morganstanley.com/people-opportunities/careers", "scrape_url": "https://www.morganstanley.com/people-opportunities/careers", "scrape_method": "playwright_html"},
    {"id": "blackstone", "name": "Blackstone", "tier": 1, "track": ["finance"], "ats": "greenhouse", "careers_url": "https://boards.greenhouse.io/blackstone", "scrape_url": "https://boards-api.greenhouse.io/v1/boards/blackstone/jobs?content=true", "scrape_method": "greenhouse_api", "greenhouse_id": "blackstone"},
    {"id": "point72", "name": "Point72", "tier": 1, "track": ["finance"], "ats": "ashby", "careers_url": "https://jobs.ashbyhq.com/point72", "scrape_url": "https://api.ashbyhq.com/posting-api/job-board/point72", "scrape_method": "ashby_api", "ashby_id": "point72"},
    {"id": "millennium", "name": "Millennium Management", "tier": 1, "track": ["finance"], "ats": "custom", "careers_url": "https://www.mlp.com/careers", "scrape_url": "https://www.mlp.com/careers", "scrape_method": "playwright_html"},
    {"id": "balyasny", "name": "Balyasny Asset Management", "tier": 1, "track": ["finance"], "ats": "ashby", "careers_url": "https://jobs.ashbyhq.com/balyasny", "scrape_url": "https://api.ashbyhq.com/posting-api/job-board/balyasny", "scrape_method": "ashby_api", "ashby_id": "balyasny"},
    {"id": "barclays", "name": "Barclays", "tier": 1, "track": ["finance"], "ats": "custom", "careers_url": "https://search.jobs.barclays", "scrape_url": "https://search.jobs.barclays", "scrape_method": "playwright_html"},
    {"id": "citi", "name": "Citigroup", "tier": 1, "track": ["finance"], "ats": "custom", "careers_url": "https://jobs.citi.com", "scrape_url": "https://jobs.citi.com", "scrape_method": "playwright_html"},

    # 2. Management Consulting & Strategy
    {"id": "mckinsey", "name": "McKinsey & Company", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.mckinsey.com/careers", "scrape_url": "https://www.mckinsey.com/careers", "scrape_method": "playwright_html"},
    {"id": "bcg", "name": "Boston Consulting Group (BCG)", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://careers.bcg.com", "scrape_url": "https://careers.bcg.com", "scrape_method": "playwright_html"},
    {"id": "bain", "name": "Bain & Company", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.bain.com/careers", "scrape_url": "https://www.bain.com/careers", "scrape_method": "playwright_html"},
    {"id": "oliverwyman", "name": "Oliver Wyman", "tier": 2, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.oliverwyman.com/careers", "scrape_url": "https://www.oliverwyman.com/careers", "scrape_method": "playwright_html"},
    {"id": "deloitte", "name": "Deloitte", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www2.deloitte.com/global/en/careers", "scrape_url": "https://www2.deloitte.com/global/en/careers", "scrape_method": "playwright_html"},
    {"id": "pwc", "name": "PwC", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.pwc.com/careers", "scrape_url": "https://www.pwc.com/careers", "scrape_method": "playwright_html"},
    {"id": "ey", "name": "Ernst & Young (EY)", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.ey.com/en_gl/careers", "scrape_url": "https://www.ey.com/en_gl/careers", "scrape_method": "playwright_html"},
    {"id": "kpmg", "name": "KPMG", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://home.kpmg/xx/en/home/careers.html", "scrape_url": "https://home.kpmg/xx/en/home/careers.html", "scrape_method": "playwright_html"},

    # 3. Medical, Life Sciences & Pharma
    {"id": "pfizer", "name": "Pfizer", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://pfizer.wd1.myworkdayjobs.com/PfizerCareers", "scrape_url": "https://pfizer.wd1.myworkdayjobs.com/wday/cxs/pfizer/PfizerCareers/jobs", "scrape_method": "workday_api", "workday_id": "pfizer/PfizerCareers"},
    {"id": "novartis", "name": "Novartis", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://www.novartis.com/careers", "scrape_url": "https://www.novartis.com/careers", "scrape_method": "playwright_html"},
    {"id": "roche", "name": "Roche", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://roche.wd3.myworkdayjobs.com/roche-careers", "scrape_url": "https://roche.wd3.myworkdayjobs.com/wday/cxs/roche/roche-careers/jobs", "scrape_method": "workday_api", "workday_id": "roche/roche-careers"},
    {"id": "astrazeneca", "name": "AstraZeneca", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://astrazeneca.wd3.myworkdayjobs.com/Careers", "scrape_url": "https://astrazeneca.wd3.myworkdayjobs.com/wday/cxs/astrazeneca/Careers/jobs", "scrape_method": "workday_api", "workday_id": "astrazeneca/Careers"},
    {"id": "jnj", "name": "Johnson & Johnson", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://www.jnj.com/careers", "scrape_url": "https://www.jnj.com/careers", "scrape_method": "playwright_html"},

    # 4. Creative, Design & Media
    {"id": "figma", "name": "Figma", "tier": 1, "track": ["design_media"], "ats": "greenhouse", "careers_url": "https://boards.greenhouse.io/figma", "scrape_url": "https://boards-api.greenhouse.io/v1/boards/figma/jobs?content=true", "scrape_method": "greenhouse_api", "greenhouse_id": "figma"},
    {"id": "canva", "name": "Canva", "tier": 1, "track": ["design_media"], "ats": "lever", "careers_url": "https://jobs.lever.co/canva", "scrape_url": "https://api.lever.co/v0/postings/canva?mode=json", "scrape_method": "lever_api", "lever_id": "canva"},
    {"id": "adobe", "name": "Adobe", "tier": 1, "track": ["design_media"], "ats": "workday", "careers_url": "https://adobe.wd5.myworkdayjobs.com/external_experience", "scrape_url": "https://adobe.wd5.myworkdayjobs.com/wday/cxs/adobe/external_experience/jobs", "scrape_method": "workday_api", "workday_id": "adobe/external_experience"},

    # 5. Law & Public Policy
    {"id": "cliffordchance", "name": "Clifford Chance", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.cliffordchance.com/careers", "scrape_url": "https://www.cliffordchance.com/careers", "scrape_method": "playwright_html"},
    {"id": "linklaters", "name": "Linklaters", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://careers.linklaters.com", "scrape_url": "https://careers.linklaters.com", "scrape_method": "playwright_html"},

    # 6. Supply Chain & Operations
    {"id": "maersk", "name": "Maersk", "tier": 1, "track": ["operations"], "ats": "custom", "careers_url": "https://www.maersk.com/careers", "scrape_url": "https://www.maersk.com/careers", "scrape_method": "playwright_html"},
    {"id": "dhl", "name": "DHL Group", "tier": 1, "track": ["operations"], "ats": "custom", "careers_url": "https://careers.dhl.com", "scrape_url": "https://careers.dhl.com", "scrape_method": "playwright_html"}
]

def expand_targets():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"].lower() for t in targets}

    added = 0
    for new_t in NEW_NON_TECH_TARGETS:
        if new_t["id"].lower() not in existing_ids:
            targets.append(new_t)
            existing_ids.add(new_t["id"].lower())
            added += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"[SUCCESS] Expanded targets.json with {added} new major non-tech MNC targets!")

if __name__ == "__main__":
    expand_targets()
