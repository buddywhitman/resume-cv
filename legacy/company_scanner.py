import os
import json

def scan_repository(root_dir):
    """
    Scans the repository to build a master list of:
    1. Known Companies (from ai/, software/, etc.)
    2. Target Platforms (from platforms/)
    """
    ignore_dirs = {'.git', 'hr_os_deployment', 'master', 'node_modules', '.gemini', 'platforms'}
    
    targets = {
        "companies": [],
        "platforms": []
    }
    
    if not os.path.exists(root_dir):
        return targets

    # 1. Scan Company Categories
    for category in os.listdir(root_dir):
        cat_path = os.path.join(root_dir, category)
        if os.path.isdir(cat_path) and category not in ignore_dirs:
            for company in os.listdir(cat_path):
                comp_path = os.path.join(cat_path, company)
                if os.path.isdir(comp_path):
                    targets["companies"].append({
                        "name": company,
                        "category": category,
                        "path": comp_path,
                        "type": "company"
                    })

    # 2. Scan Platforms
    platforms_dir = os.path.join(root_dir, 'platforms')
    if os.path.exists(platforms_dir):
        for platform in os.listdir(platforms_dir):
            plat_path = os.path.join(platforms_dir, platform)
            if os.path.isdir(plat_path):
                targets["platforms"].append({
                    "name": platform,
                    "path": plat_path,
                    "type": "platform"
                })
                
    return targets

if __name__ == "__main__":
    # Scan parent directory relative to this script
    current_dir = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.dirname(current_dir) # Go up one level to repo root
    
    targets = scan_repository(repo_root)
    
    # Output to stdout for n8n to capture
    print(json.dumps(targets))
    
    # Also save to file for cache
    with open(os.path.join(current_dir, "search_targets.json"), "w") as f:
        json.dump(targets, f, indent=2)
