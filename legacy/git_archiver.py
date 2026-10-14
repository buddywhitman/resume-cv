import os
import sys
import json
import shutil
import subprocess
import datetime

def archive_application(company_name, job_role, files, root_dir):
    """
    Moves generated files to category/company/job_role folder and git commits.
    """
    # Normalize names
    safe_company = "".join(c for c in company_name if c.isalnum() or c in (' ', '-', '_')).strip().replace(' ', '-').lower()
    safe_role = "".join(c for c in job_role if c.isalnum() or c in (' ', '-', '_')).strip().replace(' ', '-').lower()
    
    # Heuristic for category (placeholder logic - could use LLM or map)
    # For now, default to 'applications' or try to find existing
    category = "applications"
    
    # Try to find existing company folder in common categories
    common_cats = ['ai', 'software', 'hardware', 'embedded', 'finance', 'research-govt']
    for cat in common_cats:
        if os.path.exists(os.path.join(root_dir, cat, safe_company)):
            category = cat
            break
            
    target_dir = os.path.join(root_dir, category, safe_company, safe_role)
    if not os.path.exists(target_dir):
        os.makedirs(target_dir)
        
    moved_files = []
    for fpath in files:
        if os.path.exists(fpath):
            fname = os.path.basename(fpath)
            dest = os.path.join(target_dir, fname)
            shutil.copy2(fpath, dest) # Copy to keep original for other workflows if needed
            moved_files.append(dest)
            
    # Git operations
    try:
        subprocess.run(['git', 'add', '.'], cwd=target_dir, check=True)
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        msg = f"Draft application for {company_name} - {job_role} ({timestamp})"
        subprocess.run(['git', 'commit', '-m', msg], cwd=target_dir, check=True)
        return {"status": "success", "path": target_dir, "message": f"Archived and committed to {target_dir}"}
    except subprocess.CalledProcessError as e:
        return {"status": "warning", "path": target_dir, "message": f"Archived but git failed: {str(e)}"}

if __name__ == "__main__":
    # Input: {"company": "...", "role": "...", "files": ["/path/to/pdf", "/path/to/tex"], "root_dir": "..."}
    try:
        data = json.load(sys.stdin)
        # Default root to parent of current script if not provided
        root = data.get('root_dir', os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        
        result = archive_application(
            data['company'],
            data['role'],
            data.get('files', []),
            root
        )
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
