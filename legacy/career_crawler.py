import sys
import json
import random
import time
import urllib.parse
import requests
import os
import google.generativeai as genai
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

# --- Configuration ---
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36"
]

PROXY_URL = os.environ.get("PROXY_URL", None) # e.g. "http://user:pass@host:port"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", None)

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

class CareerCrawler:
    def __init__(self):
        self.jobs = []
        self.custom_map = {
            "google": "https://www.google.com/about/careers/applications/jobs/results",
            "meta": "https://www.metacareers.com/jobsearch",
            "amazon": "https://www.amazon.jobs/en/search",
            "apple": "https://jobs.apple.com/en-in/search",
            "netflix": "https://explore.jobs.netflix.net/careers",
            "nvidia": "https://nvidia.eightfold.ai/careers",
            "tesla": "https://www.tesla.com/careers/search",
            "microsoft": "https://careers.microsoft.com/us/en/search-results",
            "openai": "https://openai.com/careers/search",
            "anthropic": "https://jobs.lever.co/anthropic",
            "uber": "https://www.uber.com/global/en/careers/list",
            "airbnb": "https://careers.airbnb.com/positions",
            "stripe": "https://www.stripe.com/jobs/search",
            "palantir": "https://www.palantir.com/careers/jobs"
        }

    def ask_gemini_for_url(self, company_name):
        """
        Uses Gemini to predict the most likely careers URL.
        """
        if not GEMINI_API_KEY:
            return None
            
        try:
            model = genai.GenerativeModel('gemini-2.0-flash')
            prompt = f"Return ONLY the direct official careers page URL for '{company_name}'. If they use a known ATS like Lever, Greenhouse, Ashby, Workday, prefer that URL. Do not output markdown or explanation."
            response = model.generate_content(prompt)
            url = response.text.strip()
            if url.startswith("http"):
                return url
        except:
            pass
        return None

    def verify_board_authenticity(self, url, company_name):
        try:
            headers = {"User-Agent": random.choice(USER_AGENTS)}
            # Use Playwright for verification if Proxy is on (tougher sites)
            # But requests is faster. Let's try requests with proxy first.
            proxies = {"http": PROXY_URL, "https": PROXY_URL} if PROXY_URL else None
            
            r = requests.get(url, headers=headers, timeout=20, proxies=proxies, allow_redirects=True)
            
            if r.status_code != 200: return False
            
            text = r.text.lower()
            
            # Strict False Positive Check
            # Ashby/Lever specific "Not Found" markers
            if "ashbyhq.com" in url and ("no job postings" in text or "company not found" in text): return False
            if "lever.co" in url and ("no postings" in text or "career page not found" in text): return False
            if "greenhouse.io" in url and "no jobs found" in text: return False
            
            if any(m in text for m in ["page not found", "404", "doesn't exist"]): return False
            
            clean_name = "".join(c for c in company_name if c.isalnum()).lower()
            
            # Must have company name OR be a known valid ATS URL
            name_match = clean_name in text or company_name.lower() in text
            
            # If it's a known custom domain or we got it from Gemini, trust it more
            if url in self.custom_map.values(): return True
            
            # Keyword check
            if any(k in text for k in ["intern", "university", "trainee", "student", "co-op", "early career", "grad"]):
                return True
            
            # If we see "Current Openings" but no "Intern", it's a valid board, just no matches.
            # We return True so we can log it (but mass_verification might see 0 jobs later).
            if "current openings" in text or "open positions" in text:
                return True
                
            return name_match
        except:
            return False

    def get_ats_candidates(self, company_name):
        n = company_name.lower().replace(" ", "").replace("-", "")
        nh = company_name.lower().replace(" ", "-")
        
        candidates = [
            f"https://jobs.lever.co/{n}", f"https://jobs.lever.co/{nh}",
            f"https://boards.greenhouse.io/{n}", f"https://boards.greenhouse.io/{nh}",
            f"https://jobs.ashbyhq.com/{n}", f"https://jobs.ashbyhq.com/{nh}",
            f"https://{n}.myworkdayjobs.com/Careers",
            f"https://{n}.eightfold.ai/careers",
            f"https://{n}.bamboohr.com/jobs",
            f"https://jobs.smartrecruiters.com/{n}",
            f"https://{n}.workable.com"
        ]
        
        if n in self.custom_map:
            candidates.insert(0, self.custom_map[n])
            
        return candidates

    def extract_specific_jobs(self, board_url, company_name):
        """
        Parses the job board URL and extracts specific engineering internship/trainee listings.
        """
        try:
            headers = {"User-Agent": random.choice(USER_AGENTS)}
            proxies = {"http": PROXY_URL, "https": PROXY_URL} if PROXY_URL else None
            r = requests.get(board_url, headers=headers, timeout=20, proxies=proxies, allow_redirects=True)
            if r.status_code != 200:
                return []
                
            soup = BeautifulSoup(r.text, "html.parser")
            matching_jobs = []
            
            # Keywords indicating an engineering internship/entry-level role
            role_keywords = ["intern", "trainee", "student", "co-op", "early career", "grad", "university", "engineer", "developer", "systems", "software", "hardware", "soc", "asic", "firmware", "embedded"]
            exclude_keywords = ["video editor", "marketing", "sales", "hr", "recruiter", "design", "writer", "support", "finance", "accounting"]
            
            a_tags = soup.find_all("a", href=True)
            for a in a_tags:
                href = a["href"]
                text = a.get_text(separator=" ").strip().lower()
                
                is_valid_link = False
                comp_clean = company_name.lower().replace(" ", "").replace("-", "")
                
                if "lever.co" in board_url and f"/{comp_clean}/" in href.lower():
                    is_valid_link = True
                elif "greenhouse.io" in board_url and "/jobs/" in href:
                    is_valid_link = True
                elif "ashbyhq.com" in board_url and f"/{comp_clean}/" in href.lower():
                    is_valid_link = True
                elif "workday" in board_url or "myworkdayjobs" in board_url:
                    if "/job/" in href or "WD" in href:
                        is_valid_link = True
                else:
                    if "/job" in href or "/career" in href or "/position" in href:
                        is_valid_link = True
                        
                if is_valid_link:
                    full_url = urllib.parse.urljoin(board_url, href)
                    
                    if any(kw in text for kw in role_keywords) and not any(ex in text for ex in exclude_keywords):
                        if not any(j["url"] == full_url for j in matching_jobs):
                            matching_jobs.append({
                                "company": company_name,
                                "url": full_url,
                                "title": a.get_text().strip(),
                                "source": "board_parsed"
                            })
                            
            print(f"Parsed board {board_url} and found {len(matching_jobs)} matching engineering/internship roles.", file=sys.stderr)
            return matching_jobs
        except Exception as e:
            print(f"Error parsing board {board_url}: {e}", file=sys.stderr)
            
        return []

    def crawl_company_jobs(self, company_name):
        print(f"Crawling for {company_name}...", file=sys.stderr)
        
        # 1. Custom Map & ATS Guessing
        candidates = self.get_ats_candidates(company_name)
        for url in candidates:
            if self.verify_board_authenticity(url, company_name):
                print(f"  [Direct Hit] Verified: {url}", file=sys.stderr)
                jobs = self.extract_specific_jobs(url, company_name)
                if jobs:
                    return jobs
        
        # 2. Gemini Discovery (New)
        if GEMINI_API_KEY:
            llm_url = self.ask_gemini_for_url(company_name)
            if llm_url:
                print(f"  [Gemini] Suggested: {llm_url}", file=sys.stderr)
                if self.verify_board_authenticity(llm_url, company_name):
                    jobs = self.extract_specific_jobs(llm_url, company_name)
                    if jobs:
                        return jobs

        return []

    def crawl(self, input_data):
        company = input_data.get('company')
        if company: return self.crawl_company_jobs(company)
        return []

if __name__ == "__main__":
    try:
        input_data = json.load(sys.stdin)
        crawler = CareerCrawler()
        results = crawler.crawl(input_data)
        print(json.dumps(results))
    except Exception as e:
        print(json.dumps({"error": str(e)}))
