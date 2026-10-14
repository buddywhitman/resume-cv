import os
import subprocess
import json
import time
import sys

def run_targeted_verification():
    targets = ["amazon", "apple", "google", "meta", "netflix", "nvidia", "tesla"]
    print(f"Targeting Big Tech: {targets}", file=sys.stderr)
    stats = {"success": 0, "failed": 0, "no_jobs": 0}
    for company_name in targets:
        print(f"Processing: {company_name}", file=sys.stderr)
        try:
            crawler_input = {"company": company_name}
            crawler_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "career_crawler.py")
            proc = subprocess.run([sys.executable, crawler_script], input=json.dumps(crawler_input), capture_output=True, text=True, timeout=60)
            try:
                jobs = json.loads(proc.stdout)
            except:
                print(f"  -> Discovery Error", file=sys.stderr)
                stats["failed"] += 1
                continue
            if not jobs:
                print("  -> No jobs found.", file=sys.stderr)
                stats["no_jobs"] += 1
                continue
            print(f"  -> Found {len(jobs)} potential roles.", file=sys.stderr)
            target_job = jobs[0]
            print(f"  -> Testing Application: {target_job['url']}", file=sys.stderr)
            resume_path = os.path.abspath("hr_os_deployment/templates/software-resume.tex")
            app_input = {"job_url": target_job['url'], "resume_path": resume_path, "user_data": {"email": "test@example.com"}}
            applicant_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stealth_applicant.py")
            app_proc = subprocess.run([sys.executable, applicant_script], input=json.dumps(app_input), capture_output=True, text=True, timeout=120)
            try:
                app_res = json.loads(app_proc.stdout)
                if app_res.get("status") == "success":
                    print("  -> SUCCESS", file=sys.stderr)
                    stats["success"] += 1
                else:
                    print(f"  -> FAILED: {app_res.get('message')}", file=sys.stderr)
                    stats["failed"] += 1
            except:
                 print(f"  -> App Error", file=sys.stderr)
                 stats["failed"] += 1
        except Exception as e:
            print(f"  -> System Error: {e}", file=sys.stderr)
            stats["failed"] += 1
    print("\n--- Big Tech Summary ---", file=sys.stderr)
    print(json.dumps(stats, indent=2), file=sys.stderr)

if __name__ == "__main__":
    run_targeted_verification()