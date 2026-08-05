import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

WORKDAY_SIG = re.compile(r"myworkdayjobs\.com|/wday/cxs/|workday-app|wday-canvas|__WORKDAY_CONFIG__", re.I)
EIGHTFOLD_SIG = re.compile(r"eightfold\.ai|ef-job-card|eightfold-app|api/apply/v2/jobs|EightfoldConfig", re.I)
PHENOM_SIG = re.compile(r"phenompeople\.com|ph-app|phenom-widget", re.I)
JIBE_SIG = re.compile(r"jibeapply\.com|jibe-job-card", re.I)
ORACLE_SIG = re.compile(r"oraclecloud\.com|taleo\.net|ora-job-tile", re.I)
SUCCESSFACTORS_SIG = re.compile(r"successfactors\.com|jobs2web", re.I)

def probe(t: dict) -> tuple[dict, str]:
    url = t.get("careers_url") or t.get("scrape_url")
    if not url:
        return t, "custom"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=2.0) as res:
            html = res.read(25000).decode("utf-8", errors="ignore")

            if WORKDAY_SIG.search(html):
                return t, "workday"
            if EIGHTFOLD_SIG.search(html):
                return t, "eightfold"
            if PHENOM_SIG.search(html):
                return t, "phenom"
            if JIBE_SIG.search(html):
                return t, "jibe"
            if ORACLE_SIG.search(html):
                return t, "oracle"
            if SUCCESSFACTORS_SIG.search(html):
                return t, "successfactors"
    except Exception:
        pass

    return t, t.get("ats", "custom")

def main():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    print("=" * 75)
    print(f"DEEP ATS HTML SIGNATURE PROBE ({len(targets)} Targets)")
    print("=" * 75)

    upgraded_counts = {"workday": 0, "eightfold": 0, "phenom": 0, "jibe": 0, "oracle": 0, "successfactors": 0}

    with ThreadPoolExecutor(max_workers=50) as executor:
        results = list(executor.map(probe, targets))

    for target, detected_ats in results:
        curr = target.get("ats", "custom")
        if detected_ats != "custom" and curr != detected_ats:
            target["ats"] = detected_ats
            target["scrape_method"] = f"{detected_ats}_api"
            if detected_ats in upgraded_counts:
                upgraded_counts[detected_ats] += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")

    print("\n" + "=" * 75)
    print("[OK] DEEP ATS HTML SIGNATURE PROBE COMPLETED!")
    print("=" * 75)
    for ats, count in upgraded_counts.items():
        print(f"  • Upgraded to {ats.upper()} API: +{count} targets")

if __name__ == "__main__":
    main()
