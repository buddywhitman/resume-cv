import os
import sys
import json
import asyncio
import re
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent
log_path = SCRAPER_DIR / "scraper.log"
targets_path = SCRAPER_DIR / "targets.json"

# Read target definitions
targets_by_id = {}
if targets_path.exists():
    try:
        targets = json.loads(targets_path.read_text(encoding="utf-8"))
        for t in targets:
            targets_by_id[t["id"].lower()] = t
    except Exception as e:
        print("Error reading targets:", e)
        sys.exit(1)

# Find unique failures from today
failures = []
if log_path.exists():
    import datetime
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "error scraping" in line or "fetch error:" in line:
                if "error scraping" in line:
                    parts = line.split("error scraping")
                    name_reason = parts[1].split(":", 1)
                    name = name_reason[0].strip()
                    reason = name_reason[1].strip() if len(name_reason) > 1 else ""
                    target = next((t for t in targets_by_id.values() if t["name"].lower() == name.lower()), None)
                    if target:
                        failures.append(target["id"])
                elif "fetch error:" in line:
                    match = re.search(r"\[(\w+):([^\]]+)\]\s+fetch error:\s*(.*)", line)
                    if match:
                        slug = match.group(2).lower()
                        target = targets_by_id.get(slug)
                        if target:
                            failures.append(target["id"])

failed_ids = list(set(failures))
print(f"Found {len(failed_ids)} failed company IDs in today's logs.")
if not failed_ids:
    print("No failed companies found to retry.")
    sys.exit(0)

# Run the scraper for each failed company
async def run_retry():
    # We can import main from scraper and run targets individually
    from scraper import main as scraper_main
    
    print("\nStarting retry of failed targets...")
    for idx, tid in enumerate(failed_ids, 1):
        print(f"\n[{idx}/{len(failed_ids)}] Retrying target ID: {tid}")
        try:
            # Run scraper main for only this target
            await scraper_main(dry_run=False, only_target=tid)
        except Exception as e:
            print(f"Exception during run of target {tid}: {e}")

if __name__ == "__main__":
    asyncio.run(run_retry())
