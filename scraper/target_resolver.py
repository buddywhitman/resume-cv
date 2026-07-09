import os
import json
import asyncio
import logging
import urllib.parse
import re
from pathlib import Path
import httpx
from bs4 import BeautifulSoup

log = logging.getLogger("job_scraper.resolver")

SCRAPER_DIR = Path(__file__).parent
REPO_ROOT = SCRAPER_DIR.parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

CATEGORIES = ["ai", "software", "hardware", "embedded", "research-govt", "finance"]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

def format_company_name(folder_name: str) -> str:
    """Converts a folder name like 'butterfly-network' or 'builder' to a nice name."""
    # Special cases
    special = {
        "sarvam": "Sarvam AI",
        "openai": "OpenAI",
        "anthropic": "Anthropic",
        "deepmind": "Google DeepMind",
        "google": "Google",
        "meta": "Meta",
        "nvidia": "NVIDIA",
        "amd": "AMD",
        "qualcomm": "Qualcomm",
    }
    if folder_name in special:
        return special[folder_name]
    
    # General capitalization
    words = folder_name.replace("-", " ").replace("_", " ").split()
    capitalized = []
    for w in words:
        if w.lower() in ["ai", "ml", "sde", "rd", "ii", "iii", "iv"]:
            capitalized.append(w.upper())
        else:
            capitalized.append(w.capitalize())
    return " ".join(capitalized)

async def check_ats_api(client: httpx.AsyncClient, sem: asyncio.Semaphore, ats: str, slug: str):
    """Checks if a slug exists on a known ATS JSON API."""
    if ats == "greenhouse":
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    elif ats == "lever":
        url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    elif ats == "ashby":
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    elif ats == "smartrecruiters":
        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
    else:
        return None

    async with sem:
        try:
            r = await client.get(url, timeout=5)
            if r.status_code == 200:
                text = r.text.lower()
                # Exclude error response strings
                if "page not found" in text or "document not found" in text:
                    return None
                return ats, slug, url
        except Exception:
            pass
    return None

async def check_url_active(client: httpx.AsyncClient, sem: asyncio.Semaphore, url: str) -> bool:
    """Checks if a URL returns 200 OK with a short timeout."""
    async with sem:
        try:
            # Try HEAD first to be polite and fast
            r = await client.head(url, timeout=2)
            if r.status_code == 200:
                return True
            # Fallback to GET if HEAD failed/blocked
            r = await client.get(url, timeout=2)
            return r.status_code == 200
        except Exception:
            return False

_search_blocked = False
_consecutive_search_failures = 0

async def fetch_yahoo_links(client: httpx.AsyncClient, company: str) -> list[str]:
    """Queries Yahoo Search to find candidate careers pages with a circuit breaker."""
    global _search_blocked, _consecutive_search_failures
    
    if _search_blocked:
        return []
        
    query = f"{company} careers"
    url = f"https://search.yahoo.com/search?p={urllib.parse.quote(query)}"
    try:
        r = await client.get(url, timeout=8)
        if r.status_code != 200:
            _consecutive_search_failures += 1
            if _consecutive_search_failures >= 3:
                _search_blocked = True
                log.warning("Search engine blocked requests (status %s). Circuit breaker activated. Skipping search fallback.", r.status_code)
            return []
            
        # Reset failures on success
        _consecutive_search_failures = 0
        
        soup = BeautifulSoup(r.text, "html.parser")
        a_tags = soup.find_all("a", href=True)
        links = []
        for a in a_tags:
            href = a["href"]
            if "r.search.yahoo.com" in href:
                match = re.search(r"/RU=([^/]+)", href)
                if match:
                    dest = urllib.parse.unquote(match.group(1))
                    links.append(dest)
            elif href.startswith("https://") and not any(x in href for x in ["yahoo.com", "yimg.com"]):
                links.append(href)
        seen = set()
        unique = []
        for l in links:
            if l not in seen:
                seen.add(l)
                unique.append(l)
        return unique
    except Exception as e:
        log.warning(f"Yahoo search error for {company}: {e}")
        _consecutive_search_failures += 1
        if _consecutive_search_failures >= 3:
            _search_blocked = True
            log.warning("Search engine connection failures. Circuit breaker activated. Skipping search fallback.")
        return []


async def resolve_target(client: httpx.AsyncClient, sem: asyncio.Semaphore, company: str, search_limiter: asyncio.Semaphore) -> dict:
    """Resolves a single company to its ATS/URL configuration."""
    n = company.replace(" ", "").replace("-", "").replace("_", "")
    nh = company.replace(" ", "-").replace("_", "-")
    slugs = list(set([n, nh]))

    # Phase 1: Fast ATS API Guesses
    ats_tasks = []
    for slug in slugs:
        for ats in ["greenhouse", "lever", "ashby", "smartrecruiters"]:
            ats_tasks.append(check_ats_api(client, sem, ats, slug))
    
    ats_results = await asyncio.gather(*ats_tasks)
    ats_matches = [r for r in ats_results if r is not None]
    if ats_matches:
        # Sort or select the best match
        ats, slug, api_url = ats_matches[0]
        if ats == "greenhouse":
            return {
                "id": company,
                "name": format_company_name(company),
                "tier": 2,
                "track": [],
                "ats": "greenhouse",
                "careers_url": f"https://boards.greenhouse.io/{slug}",
                "scrape_url": api_url,
                "scrape_method": "greenhouse_api",
                "greenhouse_id": slug
            }
        elif ats == "lever":
            return {
                "id": company,
                "name": format_company_name(company),
                "tier": 2,
                "track": [],
                "ats": "lever",
                "careers_url": f"https://jobs.lever.co/{slug}",
                "scrape_url": api_url,
                "scrape_method": "lever_api",
                "lever_slug": slug
            }
        elif ats == "ashby":
            return {
                "id": company,
                "name": format_company_name(company),
                "tier": 2,
                "track": [],
                "ats": "ashby",
                "careers_url": f"https://jobs.ashbyhq.com/{slug}",
                "scrape_url": api_url,
                "scrape_method": "ashby_api",
                "ashby_slug": slug
            }
        elif ats == "smartrecruiters":
            return {
                "id": company,
                "name": format_company_name(company),
                "tier": 2,
                "track": [],
                "ats": "smartrecruiters",
                "careers_url": f"https://careers.smartrecruiters.com/{slug}",
                "scrape_url": api_url,
                "scrape_method": "smartrecruiters_api",
                "smartrecruiters_id": slug
            }

    # Phase 2: Probing Common Careers Domain variants (highly optimized and targeted)
    candidate_urls = []
    for name_var in [nh, n]:
        candidate_urls.extend([
            f"https://{name_var}.com/careers",
            f"https://{name_var}.com/jobs",
            f"https://{name_var}.ai/careers",
            f"https://{name_var}.ai/jobs",
            f"https://{name_var}.io/careers",
            f"https://{name_var}.io/jobs",
            f"https://{name_var}.com",
            f"https://{name_var}.ai",
        ])
    # Remove duplicates preserving order
    seen_urls = set()
    candidate_urls = [x for x in candidate_urls if not (x in seen_urls or seen_urls.add(x))]
                
    probe_tasks = [check_url_active(client, sem, url) for url in candidate_urls]
    probe_results = await asyncio.gather(*probe_tasks)
    
    for url, active in zip(candidate_urls, probe_results):
        if active:
            # We found a valid careers page!
            return {
                "id": company,
                "name": format_company_name(company),
                "tier": 2,
                "track": [],
                "ats": "custom",
                "careers_url": url,
                "scrape_url": url,
                "scrape_method": "playwright_html"
            }

    # Phase 3: Search Engine Discovery Fallback (Capped to save time/rate-limits)
    async with search_limiter:
        links = await fetch_yahoo_links(client, company)
        if links:
            # Look for known ATS patterns first in search results
            for link in links:
                gh_match = re.search(r"boards\.greenhouse\.io/([^/?#]+)", link) or re.search(r"job-boards\.greenhouse\.io/([^/?#]+)", link)
                if gh_match:
                    slug = gh_match.group(1)
                    res = await check_ats_api(client, sem, "greenhouse", slug)
                    if res:
                        return {
                            "id": company,
                            "name": format_company_name(company),
                            "tier": 2,
                            "track": [],
                            "ats": "greenhouse",
                            "careers_url": f"https://boards.greenhouse.io/{slug}",
                            "scrape_url": res[2],
                            "scrape_method": "greenhouse_api",
                            "greenhouse_id": slug
                        }
                lever_match = re.search(r"jobs\.lever\.co/([^/?#]+)", link)
                if lever_match:
                    slug = lever_match.group(1)
                    res = await check_ats_api(client, sem, "lever", slug)
                    if res:
                        return {
                            "id": company,
                            "name": format_company_name(company),
                            "tier": 2,
                            "track": [],
                            "ats": "lever",
                            "careers_url": f"https://jobs.lever.co/{slug}",
                            "scrape_url": res[2],
                            "scrape_method": "lever_api",
                            "lever_slug": slug
                        }
                ashby_match = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)", link)
                if ashby_match:
                    slug = ashby_match.group(1)
                    res = await check_ats_api(client, sem, "ashby", slug)
                    if res:
                        return {
                            "id": company,
                            "name": format_company_name(company),
                            "tier": 2,
                            "track": [],
                            "ats": "ashby",
                            "careers_url": f"https://jobs.ashbyhq.com/{slug}",
                            "scrape_url": res[2],
                            "scrape_method": "ashby_api",
                            "ashby_slug": slug
                        }
                sr_match = re.search(r"careers\.smartrecruiters\.com/([^/?#]+)", link) or re.search(r"jobs\.smartrecruiters\.com/([^/?#]+)", link)
                if sr_match:
                    slug = sr_match.group(1)
                    res = await check_ats_api(client, sem, "smartrecruiters", slug)
                    if res:
                        return {
                            "id": company,
                            "name": format_company_name(company),
                            "tier": 2,
                            "track": [],
                            "ats": "smartrecruiters",
                            "careers_url": f"https://careers.smartrecruiters.com/{slug}",
                            "scrape_url": res[2],
                            "scrape_method": "smartrecruiters_api",
                            "smartrecruiters_id": slug
                        }
                        
            # If no ATS found in search, pick first non-generic organic domain
            ignore_domains = ["linkedin.com", "indeed.com", "glassdoor.com", "wellfound.com", "youtube.com", "twitter.com", "github.com", "facebook.com", "crunchbase.com", "wikipedia.org"]
            fallback_url = None
            for link in links:
                parsed = urllib.parse.urlparse(link)
                domain = parsed.netloc.lower()
                if not any(d in domain for d in ignore_domains):
                    fallback_url = link
                    break
            if fallback_url:
                return {
                    "id": company,
                    "name": format_company_name(company),
                    "tier": 2,
                    "track": [],
                    "ats": "custom",
                    "careers_url": fallback_url,
                    "scrape_url": fallback_url,
                    "scrape_method": "playwright_html"
                }

    # Phase 4: Hard Fallback
    fallback_url = f"https://{company}.com"
    return {
        "id": company,
        "name": format_company_name(company),
        "tier": 2,
        "track": [],
        "ats": "custom",
        "careers_url": fallback_url,
        "scrape_url": fallback_url,
        "scrape_method": "playwright_html"
    }

async def sync_targets():
    """Scans repository directories, resolves new subfolders, and updates targets.json."""
    log.info("Starting target auto-expansion...")
    
    # 1. Scan directory categories
    subfolders = set()
    folder_categories = {}
    
    for cat in CATEGORIES:
        cat_path = REPO_ROOT / cat
        if cat_path.is_dir():
            for item in cat_path.iterdir():
                if item.is_dir() and not item.name.startswith("."):
                    name = item.name.lower()
                    subfolders.add(name)
                    if name not in folder_categories:
                        folder_categories[name] = set()
                    folder_categories[name].add(cat)
                    
    log.info(f"Scanned repo: Found {len(subfolders)} unique company subfolders.")

    # 2. Load existing targets
    targets = []
    if TARGETS_FILE.exists():
        try:
            targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
        except Exception as e:
            log.error(f"Failed to read targets.json: {e}")
            return
            
    # Build maps
    targets_map = {t["id"].lower(): t for t in targets}
    
    # 3. Update existing targets' tracks (idempotent track synchronization)
    updated_count = 0
    for name in subfolders:
        if name in targets_map:
            target = targets_map[name]
            current_tracks = set(target.get("track", []))
            repo_tracks = folder_categories[name]
            # Merge
            if not repo_tracks.issubset(current_tracks):
                merged = list(current_tracks.union(repo_tracks))
                target["track"] = merged
                updated_count += 1
                
    if updated_count > 0:
        log.info(f"Updated tracks for {updated_count} existing targets.")

    # 4. Find new companies to resolve
    missing = sorted(list(subfolders - set(targets_map.keys())))
    if not missing:
        log.info("No new subfolders found. targets.json is up-to-date.")
        # Save track updates if any
        if updated_count > 0:
            TARGETS_FILE.write_text(json.dumps(targets, indent=2, ensure_ascii=False), encoding="utf-8")
        return

    log.info(f"Found {len(missing)} new companies to resolve. Resolving...")
    
    # We resolve new targets concurrently
    sem = asyncio.Semaphore(120)
    # limit Yahoo search engine requests to 15 per run with a delay to avoid blocking
    search_limiter = asyncio.Semaphore(1) 
    
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        tasks = []
        for company in missing:
            async def resolve_and_sleep(co):
                res = await resolve_target(client, sem, co, search_limiter)
                # Wait 2 seconds between search queries (controlled by search_limiter block)
                await asyncio.sleep(2)
                return res
            tasks.append(resolve_and_sleep(company))
            
        results = await asyncio.gather(*tasks)
        
    # Add track metadata to newly resolved targets
    new_targets = []
    for r in results:
        if r:
            co_id = r["id"]
            r["track"] = sorted(list(folder_categories[co_id]))
            new_targets.append(r)
            
    # Append to target list and save
    targets.extend(new_targets)
    # Sort targets alphabetically by id
    targets.sort(key=lambda x: x["id"])
    
    TARGETS_FILE.write_text(json.dumps(targets, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info(f"Successfully resolved and added {len(new_targets)} new targets to targets.json.")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(sync_targets())
