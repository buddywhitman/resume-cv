import subprocess
import json
import os

def test_mega_crawl():
    targets = [
        "https://www.metacareers.com/jobsearch?teams[0]=University%20Grad%20-%20Business&teams[1]=University%20Grad%20-%20Engineering%2C%20Tech%20%26%20Design&teams[2]=University%20Grad%20-%20PhD%20%26%20Postdoc",
        "https://www.amazon.jobs/en/search?base_query=intern&loc_query=",
        "https://jobs.apple.com/en-in/search?location=india-INDC&sort=relevance&search=intern",
        "https://explore.jobs.netflix.net/careers?query=intern",
        "https://www.google.com/about/careers/applications/jobs/results?q=intern",
        "https://openai.com/careers/search/"
    ]
    
    script_path = os.path.abspath("hr_os_deployment/career_crawler.py")
    
    for url in targets:
        print(f"\n--- Testing: {url} ---")
        try:
            process = subprocess.run(
                ["python", script_path],
                input=json.dumps({"url": url}),
                capture_output=True, text=True,
                timeout=90
            )
            # Safe print
            out = process.stdout
            if len(out) > 500:
                print(f"Output: {out[:500]}...")
            else:
                print(f"Output: {out}")
                
            if process.stderr:
                print(f"Stderr: {process.stderr}")
        except Exception as e:
            print(f"Failed: {e}")

if __name__ == "__main__":
    test_mega_crawl()