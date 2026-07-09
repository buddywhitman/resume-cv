import json
import time
from playwright.sync_api import sync_playwright

def find_nvidia_internship():
    url = "https://nvidia.eightfold.ai/careers"
    print(f"Opening {url}...")
    
    with sync_playwright() as p:
        # Eightfold can be heavy, using non-headless for better observability if needed,
        # but sticking to headless for automation.
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        try:
            page.goto(url, wait_until="networkidle", timeout=60000)
            time.sleep(5) # Wait for JS to render job list
            
            # Type 'intern' in search box if available, or just scroll/filter
            # For Eightfold, we can often see job cards.
            print("Searching for 'intern' roles...")
            search_box = page.locator("input[placeholder*='search'], input[type='text']").first
            if search_box.is_visible():
                search_box.fill("intern")
                search_box.press("Enter")
                time.sleep(5)
            
            # Find first job link
            # Selector for Eightfold usually includes card titles
            job_links = page.locator("a[href*='/careers/job']").all()
            
            for link in job_links:
                title = link.inner_text()
                href = link.get_attribute("href")
                if "intern" in title.lower():
                    # Full URL
                    if href.startswith("/"):
                        href = "https://nvidia.eightfold.ai" + href
                    return {"title": title, "url": href}
            
            return None
        except Exception as e:
            print(f"Crawl error: {e}")
            return None
        finally:
            browser.close()

if __name__ == "__main__":
    job = find_nvidia_internship()
    if job:
        print(json.dumps(job))
    else:
        print(json.dumps({"error": "No internship found"}))
