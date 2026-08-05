import asyncio
import json
import re
import os
import httpx
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

WORKDAY_SIGNATURES = [
    re.compile(r"myworkdayjobs\.com", re.I),
    re.compile(r"/wday/cxs/", re.I),
    re.compile(r"workday-app|wday-canvas", re.I),
    re.compile(r"__WORKDAY_CONFIG__", re.I),
]

EIGHTFOLD_SIGNATURES = [
    re.compile(r"eightfold\.ai", re.I),
    re.compile(r"ef-job-card|eightfold-app", re.I),
    re.compile(r"api/apply/v2/jobs", re.I),
    re.compile(r"EightfoldConfig", re.I),
]

PHENOM_SIGNATURES = [
    re.compile(r"phenompeople\.com|phenom", re.I),
    re.compile(r"ph-app|phenom-widget", re.I),
]

JIBE_SIGNATURES = [
    re.compile(r"jibeapply\.com|jibe", re.I),
    re.compile(r"jibe-job-card", re.I),
]

ORACLE_SIGNATURES = [
    re.compile(r"oraclecloud\.com|taleo\.net", re.I),
    re.compile(r"ora-job-tile", re.I),
]

SUCCESSFACTORS_SIGNATURES = [
    re.compile(r"successfactors\.com|jobs2web", re.I),
]

async def probe_target_signature(client: httpx.AsyncClient, target: dict) -> tuple[dict, str]:
    url = target.get("careers_url") or target.get("scrape_url")
    if not url:
        return target, "custom"

    try:
        res = await client.get(url, timeout=6.0, follow_redirects=True)
        html = res.text

        for sig in WORKDAY_SIGNATURES:
            if sig.search(html):
                return target, "workday"

        for sig in EIGHTFOLD_SIGNATURES:
            if sig.search(html):
                return target, "eightfold"

        for sig in PHENOM_SIGNATURES:
            if sig.search(html):
                return target, "phenom"

        for sig in JIBE_SIGNATURES:
            if sig.search(html):
                return target, "jibe"

        for sig in ORACLE_SIGNATURES:
            if sig.search(html):
                return target, "oracle"

        for sig in SUCCESSFACTORS_SIGNATURES:
            if sig.search(html):
                return target, "successfactors"

    except Exception:
        pass

    return target, target.get("ats", "custom")


async def deep_scan_all_targets():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    print("=" * 75)
    print(f"DEEP ATS HTML SIGNATURE SCANNER (Probing {len(targets)} Targets)")
    print("=" * 75)

    upgraded_counts = {"workday": 0, "eightfold": 0, "phenom": 0, "jibe": 0, "oracle": 0, "successfactors": 0}
    
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    async with httpx.AsyncClient(headers=headers, verify=False) as client:
        # Batch process 50 targets concurrently
        batch_size = 50
        for i in range(0, len(targets), batch_size):
            batch = targets[i:i+batch_size]
            tasks = [probe_target_signature(client, t) for t in batch]
            results = await asyncio.gather(*tasks)

            for target, detected_ats in results:
                curr = target.get("ats", "custom")
                if detected_ats != "custom" and curr != detected_ats:
                    target["ats"] = detected_ats
                    target["scrape_method"] = f"{detected_ats}_api"
                    if detected_ats in upgraded_counts:
                        upgraded_counts[detected_ats] += 1

            if (i + batch_size) % 500 == 0 or (i + batch_size) >= len(targets):
                print(f"  • Probed {min(i+batch_size, len(targets))} / {len(targets)} targets...")

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")

    print("\n" + "=" * 75)
    print("✅ DEEP ATS HTML SIGNATURE SCAN COMPLETED!")
    print("=" * 75)
    for ats, count in upgraded_counts.items():
        print(f"  • Upgraded to {ats.upper()} API: +{count} targets")

if __name__ == "__main__":
    asyncio.run(deep_scan_all_targets())
