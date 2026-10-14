import os
import subprocess
import json
import time
import sys

PROGRESS_FILE = "hr_os_deployment/verification_progress.json"

def load_progress():
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            return json.load(f)
    return {"processed_companies": [], "stats": {"success": 0, "failed": 0, "no_jobs": 0}}

def save_progress(progress):
    with open(PROGRESS_FILE, 'w') as f:
        json.dump(progress, f, indent=2)

def load_actual_companies():
    """Loads company names from the generated company_list.txt."""
    if not os.path.exists("company_list.txt"):
        return []
    with open("company_list.txt", "r") as f:
        return [line.strip() for line in f if line.strip()]

def run_mass_verification():
    companies = load_actual_companies()
    progress = load_progress()
    
    processed = set(progress["processed_companies"])
    remaining = [c for c in companies if c not in processed]
    
    print(f"Total: {len(companies)}, Processed: {len(processed)}, Remaining: {len(remaining)}", file=sys.stderr)
    
    # Process batch of 50
    batch = remaining[:50]
    
    count = 0
    for company_name in batch:
        count += 1
        print(f"\n--- [{count}/{len(batch)}] Processing: {company_name} ---", file=sys.stderr)
        try:
            # 1. Discovery
            crawler_input = {"company": company_name}
            crawler_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "career_crawler.py")
            
            proc = subprocess.run(
                [sys.executable, crawler_script],
                input=json.dumps(crawler_input),
                capture_output=True, text=True,
                timeout=30
            )
            
            try:
                jobs = json.loads(proc.stdout)
            except json.JSONDecodeError:
                print(f"  -> Discovery Error: Output was not JSON", file=sys.stderr)
                progress["stats"]["failed"] += 1
                progress["processed_companies"].append(company_name)
                continue
            
            if not jobs:
                print("  -> No jobs found.", file=sys.stderr)
                progress["stats"]["no_jobs"] += 1
                progress["processed_companies"].append(company_name)
                continue
                
            print(f"  -> Found {len(jobs)} potential roles.", file=sys.stderr)
            
            # 2. Dry-Run Application (First Job)
            target_job = jobs[0]
            print(f"  -> Testing Application: {target_job['url']}", file=sys.stderr)
            resume_path = os.path.abspath("hr_os_deployment/templates/software-resume.tex")
            
            # Using DRAFT_MODE logic: Archive to git instead of applying
            app_input = {
                "job_url": target_job['url'],
                "resume_path": resume_path,
                "user_data": {"email": "test@example.com"}
            }
            
            applicant_script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stealth_applicant.py")
            
            app_proc = subprocess.run(
                [sys.executable, applicant_script],
                input=json.dumps(app_input),
                capture_output=True, text=True,
                timeout=60
            )
            
            try:
                app_res = json.loads(app_proc.stdout)
                if app_res.get("status") == "success":
                    print("  -> SUCCESS", file=sys.stderr)
                    progress["stats"]["success"] += 1
                else:
                    print(f"  -> FAILED: {app_res.get('message')}", file=sys.stderr)
                    progress["stats"]["failed"] += 1
            except json.JSONDecodeError:
                 print(f"  -> App Error: Output was not JSON", file=sys.stderr)
                 progress["stats"]["failed"] += 1
                
        except Exception as e:
            print(f"  -> System Error: {e}", file=sys.stderr)
            progress["stats"]["failed"] += 1
            
        progress["processed_companies"].append(company_name)
        save_progress(progress)

    print("\n--- Batch Summary ---", file=sys.stderr)
    print(json.dumps(progress["stats"], indent=2), file=sys.stderr)

if __name__ == "__main__":
    run_mass_verification()
