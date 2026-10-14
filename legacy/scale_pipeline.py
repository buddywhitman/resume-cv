import os
import sys
import json
import argparse
import subprocess
import time
from db_manager import DatabaseManager
from company_scanner import scan_repository

def get_company_list(repo_root):
    """
    Scans the repository categories to find all company names and their paths.
    """
    targets = scan_repository(repo_root)
    return targets.get("companies", [])

def run_step(script_name, input_data):
    """
    Helper to run a sub-script as a separate process, feeding JSON via stdin and capturing JSON stdout.
    """
    script_path = os.path.join(os.path.dirname(__file__), script_name)
    try:
        proc = subprocess.run(
            [sys.executable, script_path],
            input=json.dumps(input_data),
            capture_output=True, text=True,
            timeout=120
        )
        if proc.returncode != 0:
            print(f"Error running {script_name}: {proc.stderr}", file=sys.stderr)
            return {"status": "error", "message": proc.stderr}
        return json.loads(proc.stdout)
    except Exception as e:
        return {"status": "error", "message": str(e)}

def process_company(company, repo_root):
    db = DatabaseManager()
    company_name = company["name"]
    category = company["category"]
    
    print(f"\n==========================================")
    print(f"Processing Company: {company_name.upper()} ({category})")
    print(f"==========================================")
    
    # 1. Check or Insert Company Intelligence
    company_row = db.query_one("SELECT id, domain FROM company_intelligence WHERE name = ?", (company_name,))
    if not company_row:
        # Predict domain based on category
        domain = "hardware" if category in ["hardware", "embedded"] else "software"
        db.execute(
            "INSERT INTO company_intelligence (name, domain) VALUES (?, ?)",
            (company_name, domain)
        )
        company_row = db.query_one("SELECT id, domain FROM company_intelligence WHERE name = ?", (company_name,))
    
    company_id, domain = company_row
    
    # 2. Check for active application (idempotency check)
    active_app = db.query_one(
        "SELECT id, status, job_url FROM applications WHERE company_id = ? AND status NOT IN ('rejected', 'ghosted')",
        (company_id,)
    )
    if active_app:
        print(f"Active application already exists for {company_name}: ID {active_app[0]}, Status '{active_app[1]}'. Skipping.", file=sys.stderr)
        db.close()
        return True
        
    # 3. Job Discovery
    print(f"Discovering job openings for {company_name}...", file=sys.stderr)
    crawler_res = run_step("career_crawler.py", {"company": company_name})
    if not crawler_res or "error" in crawler_res or len(crawler_res) == 0:
        print(f"No careers page or roles verified for {company_name}.", file=sys.stderr)
        db.close()
        return False
        
    # Find the best target URL (usually the first one crawled)
    target_job = crawler_res[0]
    job_url = target_job["url"]
    print(f"Target Job URL found: {job_url}", file=sys.stderr)
    
    # Check if this URL is already in database (duplicate URL)
    url_app = db.query_one("SELECT id FROM applications WHERE job_url = ?", (job_url,))
    if url_app:
        print(f"Job URL {job_url} already exists in database. Skipping.", file=sys.stderr)
        db.close()
        return True
        
    # 4. Tailor Resume
    print("Tailoring resume...", file=sys.stderr)
    # Determine track
    track = "hardware_systems" if domain == "hardware" else "software_ai"
    master_tex_file = "master/hardware-resume.tex" if domain == "hardware" else "master/software-resume.tex"
    master_tex_path = os.path.join(repo_root, master_tex_file)
    
    if not os.path.exists(master_tex_path):
        print(f"Master resume template {master_tex_file} not found!", file=sys.stderr)
        db.close()
        return False
        
    with open(master_tex_path, "r", encoding="utf-8") as f:
        latex_content = f.read()
        
    # In a fully-tailored scenario, we would scan the JD, optimize keywords, and compile.
    # For now, let's compile the master resume for this company as a baseline.
    # In future runs, we can run skill_optimizer and search details.
    compile_input = {
        "latex_content": latex_content,
        "track": track,
        "company": company_name
    }
    compile_res = run_step("resume_compiler.py", compile_input)
    if not compile_res or compile_res.get("status") != "success":
        print(f"Failed to compile resume for {company_name}: {compile_res.get('message') if compile_res else 'Unknown error'}", file=sys.stderr)
        db.close()
        return False
        
    pdf_path = compile_res.get("pdf_path")
    print(f"Tailored resume compiled successfully: {pdf_path} ({compile_res.get('pages')} pages)", file=sys.stderr)
    
    # 5. Insert Application into Database (queued)
    db.execute(
        "INSERT INTO applications (company_id, job_url, job_title, track_used, status, resume_path) VALUES (?, ?, ?, ?, ?, ?)",
        (company_id, job_url, "Engineering Internship", track, "review_pending", pdf_path)
    )
    app_row = db.query_one("SELECT id FROM applications WHERE job_url = ?", (job_url,))
    app_id = app_row[0]
    
    # 6. Autofill Application Form (Stealth Mode)
    print("Launching stealth application form filler...", file=sys.stderr)
    # User data payload for filler
    user_data = {
        "first_name": "Pulkit",
        "last_name": "Kumar",
        "email": "pulkit.talks@gmail.com",
        "phone": "+91 9003037804",
        "links": {
            "linkedin": "https://linkedin.com/in/buddywhitman",
            "github": "https://github.com/buddywhitman",
            "portfolio": "https://buddywhitman.tech"
        },
        "address": {
            "line1": "Manipal Institute of Technology",
            "city": "Manipal",
            "zip": "576104"
        }
    }
    
    # We run the form filler which stops at review and takes a screenshot or leaves tab open
    # For scaled runs, stealth_applicant runs headless or connects to the existing debug browser.
    # To run stealth filler, we pass the job url, resume path, and user data.
    app_input = {
        "job_url": job_url,
        "resume_path": pdf_path,
        "user_data": user_data
    }
    app_res = run_step("stealth_applicant.py", app_input)
    print(f"Application Form Filler Result: {app_res}", file=sys.stderr)
    
    # 7. LinkedIn Warm Outreach (hiring managers/tech leads)
    print("Initiating LinkedIn outreach...", file=sys.stderr)
    # Run the outreach sender script as a subprocess
    sender_script = os.path.join(os.path.dirname(__file__), "linkedin_sender.py")
    try:
        proc = subprocess.run(
            [sys.executable, sender_script, company_name, str(app_id)],
            capture_output=True, text=True,
            timeout=120
        )
        print(f"Outreach Sender output:\n{proc.stderr}\n{proc.stdout}", file=sys.stderr)
    except Exception as e:
        print(f"Error running LinkedIn outreach: {e}", file=sys.stderr)
        
    db.close()
    return True

def main():
    parser = argparse.ArgumentParser(description="HR-OS Scaled Application and Outreach Pipeline")
    parser.add_argument("--limit", type=int, default=3, help="Max number of companies to process in this run")
    parser.add_argument("--company", type=str, help="Process a single specific company folder name")
    
    args = parser.parse_args()
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(script_dir)
    
    companies = get_company_list(repo_root)
    print(f"Found {len(companies)} company directories in the workspace.")
    
    if args.company:
        target = next((c for c in companies if c["name"].lower() == args.company.lower()), None)
        if not target:
            print(f"Error: Company '{args.company}' not found in scanned directories.", file=sys.stderr)
            sys.exit(1)
        process_company(target, repo_root)
    else:
        # Load db and check who we've already applied to or skipped
        db = DatabaseManager()
        processed_names = {row[0].lower() for row in db.query_all("SELECT name FROM company_intelligence WHERE id IN (SELECT company_id FROM applications)")}
        db.close()
        
        remaining = [c for c in companies if c["name"].lower() not in processed_names]
        print(f"Already applied/processing: {len(processed_names)}, Remaining: {len(remaining)}")
        
        batch = remaining[:args.limit]
        print(f"Running pipeline for a batch of {len(batch)} companies...")
        
        success_count = 0
        for comp in batch:
            success = process_company(comp, repo_root)
            if success:
                success_count += 1
            # Add a break/sleep between companies to prevent heavy rates
            time.sleep(10)
            
        print(f"\nBatch Run Completed. Successfully processed {success_count}/{len(batch)} companies.")

if __name__ == "__main__":
    main()
