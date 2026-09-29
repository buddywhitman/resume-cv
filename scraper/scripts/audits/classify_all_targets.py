import json
import re
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent.parent.parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

ATS_PATTERNS = [
    (re.compile(r"greenhouse\.io|boards\.greenhouse", re.I), "greenhouse", "greenhouse_api"),
    (re.compile(r"lever\.co|jobs\.lever", re.I), "lever", "lever_api"),
    (re.compile(r"ashbyhq\.com|jobs\.ashby", re.I), "ashby", "ashby_api"),
    (re.compile(r"myworkdayjobs\.com|workday", re.I), "workday", "workday_api"),
    (re.compile(r"smartrecruiters\.com", re.I), "smartrecruiters", "smartrecruiters_api"),
    (re.compile(r"eightfold\.ai", re.I), "eightfold", "eightfold_api"),
    (re.compile(r"phenompeople\.com|phenom", re.I), "phenom", "phenom_api"),
    (re.compile(r"jibeapply\.com|jibe", re.I), "jibe", "jibe_api"),
    (re.compile(r"oraclecloud\.com|taleo", re.I), "oracle", "oracle_api"),
    (re.compile(r"workable\.com", re.I), "workable", "workable_api"),
]

def auto_classify_targets():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    classified_counts = {}
    reclassified = 0

    for t in targets:
        curr_ats = t.get("ats", "custom")
        url = f"{t.get('careers_url', '')} {t.get('scrape_url', '')}"

        if curr_ats in ["custom", "unknown"]:
            for pattern, ats_name, scrape_method in ATS_PATTERNS:
                if pattern.search(url):
                    t["ats"] = ats_name
                    t["scrape_method"] = scrape_method
                    reclassified += 1
                    break

        ats_label = t.get("ats", "custom")
        classified_counts[ats_label] = classified_counts.get(ats_label, 0) + 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")

    print("=" * 70)
    print(f"AUTOMATED ATS TARGET CLASSIFICATION ({len(targets)} Total Targets)")
    print("=" * 70)
    print(f"  • Reclassified Targets: {reclassified}")
    for ats, count in sorted(classified_counts.items(), key=lambda x: x[1], reverse=True):
        print(f"  • {ats}: {count} targets")

if __name__ == "__main__":
    auto_classify_targets()
