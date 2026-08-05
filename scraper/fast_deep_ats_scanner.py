import asyncio
import json
import re
import os
import httpx
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

WORKDAY_SIG = re.compile(r"myworkdayjobs\.com|/wday/cxs/|workday-app|wday-canvas|__WORKDAY_CONFIG__", re.I)
EIGHTFOLD_SIG = re.compile(r"eightfold\.ai|ef-job-card|eightfold-app|api/apply/v2/jobs|EightfoldConfig", re.I)
PHENOM_SIG = re.compile(r"phenompeople\.com|ph-app|phenom-widget", re.I)
JIBE_SIG = re.compile(r"jibeapply\.com|jibe-job-card", re.I)
ORACLE_SIG = re.compile(r"oraclecloud\.com|taleo\.net|ora-job-tile", re.I)
SUCCESSFACTORS_SIG = re.compile(r"successfactors\.com|jobs2web", re.I)

async def probe(client: httpx.AsyncClient, target: dict, sem: asyncio.Semaphore) -> tuple[dict, str]:
    async with sem:
        url = target.get("careers_url") or target.get("scrape_url")
        if not url:
            return target, "custom"

        try:
            res = await client.get(url, timeout=3.0, follow_redirects=True)
            html = res.text[:25000]  # Only inspect first 25KB

            if WORKDAY_SIG.search(html):
                return target, "workday"
            if EIGHTFOLD_SIG.search(html):
                return target, "eightfold"
            if PHENOM_SIG.search(html):
                return target, "phenom"
            if JIBE_SIG.search(html):
                return target, "jibe"
            if ORACLE_SIG.search(html):
                return target, "oracle"
            if SUCCESSFACTORS_SIG.search(html):
                return target, "successfactors"
        except Exception:
            pass

        return target, target.get("ats", "custom")


async def main():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    print("=" * 75)
    print(f"FAST DEEP ATS HTML SCANNER (Probing {len(targets)} Targets with 100 Parallel Workers)")
    print("=" * 75)

    sem = asyncio.Semaphore(100)
    upgraded_counts = {"workday": 0, "eightfold": 0, "phenom": 0, "jibe": 0, "oracle": 0, "successfactors": 0}
    
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    async with httpx.AsyncClient(headers=headers, verify=False) as client:
        tasks = [probe(client, t, sem) for t in targets]
        results = await asyncio.gather(*tasks)

        for target, detected_ats in results:
            curr = target.get("ats", "custom")
            if detected_ats != "custom" and curr != detected_ats:
                target["ats"] = detected_ats
                target["scrape_method"] = f"{detected_ats}_api"
                if detected_ats in upgraded_counts:
                    upgraded_counts[detected_ats] += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")

    print("\n" + "=" * 75)
    print("[OK] FAST DEEP ATS HTML SIGNATURE SCAN COMPLETED!")
    print("=" * 75)
    for ats, count in upgraded_counts.items():
        print(f"  • Upgraded to {ats.upper()} API: +{count} targets")

if __name__ == "__main__":
    asyncio.run(main())
