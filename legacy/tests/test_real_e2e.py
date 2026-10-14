import json
import subprocess
import os
import time
from playwright.sync_api import sync_playwright

def get_first_job_url():
    targets = [
        ("https://jobs.lever.co/linear", "a.posting-title"),
        ("https://boards.greenhouse.io/openai", "div.opening a"),
        ("https://jobs.ashbyhq.com/linear", "a") 
    ]
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        
        for url, selector in targets:
            print(f"Trying {url}...")
            try:
                page = browser.new_page()
                page.goto(url, timeout=30000)
                time.sleep(2)
                link = page.locator(selector).first
                if link.count() > 0:
                    href = link.get_attribute("href")
                    if href:
                        # Fix relative URLs
                        if href.startswith("/"):
                            # Parse base url
                            from urllib.parse import urlparse
                            parsed = urlparse(url)
                            base = f"{parsed.scheme}://{parsed.netloc}"
                            href = base + href
                        return href
            except Exception as e:
                print(f"Failed {url}: {e}")
                
        return None

def test_e2e_real_site():
    job_url = get_first_job_url()
    if not job_url:
        print("No jobs found on any board.")
        return

    print(f"Found Job URL: {job_url}")
    
    resume_path = os.path.abspath("dummy_resume.pdf")
    input_data = {
        "job_url": job_url,
        "resume_path": resume_path,
        "user_data": {
            "why_us_answer": "Testing automation."
        }
    }
    
    script_path = os.path.abspath("hr_os_deployment/stealth_applicant.py")
    
    print("Running Stealth Applicant...")
    process = subprocess.run(
        ["python", script_path],
        input=json.dumps(input_data),
        capture_output=True, text=True
    )
    
    print("Applicant Output:")
    print(process.stdout)
    print("Applicant Stderr:")
    print(process.stderr)

if __name__ == "__main__":
    test_e2e_real_site()