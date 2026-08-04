import json
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

# GLOBAL NON-TECH MNC DIRECTORY (Finance, Consulting, Life Sciences, Law, Creative, FMCG, Ops)
GLOBAL_MNCS = [
    # --- FINANCE, BANKING & PE ---
    {"id": "jpmorgan", "name": "JPMorgan Chase", "tier": 1, "track": ["finance"], "ats": "jibe", "scrape_method": "jibe_api"},
    {"id": "bofa", "name": "Bank of America", "tier": 1, "track": ["finance"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "hsbc", "name": "HSBC", "tier": 1, "track": ["finance"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "ubs", "name": "UBS", "tier": 1, "track": ["finance"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "kkr", "name": "KKR", "tier": 1, "track": ["finance"], "ats": "greenhouse", "scrape_method": "greenhouse_api", "greenhouse_id": "kkr"},
    {"id": "carlyle", "name": "Carlyle Group", "tier": 1, "track": ["finance"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "apollo", "name": "Apollo Global Management", "tier": 1, "track": ["finance"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "lazard", "name": "Lazard", "tier": 1, "track": ["finance"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "evercore", "name": "Evercore", "tier": 1, "track": ["finance"], "ats": "custom", "scrape_method": "playwright_html"},

    # --- CONSULTING & STRATEGY ---
    {"id": "accenture", "name": "Accenture", "tier": 1, "track": ["consulting"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "lek", "name": "L.E.K. Consulting", "tier": 2, "track": ["consulting"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "rolandberger", "name": "Roland Berger", "tier": 2, "track": ["consulting"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "kearney", "name": "Kearney", "tier": 2, "track": ["consulting"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "alvarezmarsal", "name": "Alvarez & Marsal", "tier": 2, "track": ["consulting"], "ats": "custom", "scrape_method": "playwright_html"},

    # --- MEDICAL, PHARMA & LIFE SCIENCES ---
    {"id": "sanofi", "name": "Sanofi", "tier": 1, "track": ["life_sciences"], "ats": "workday", "scrape_method": "workday_api"},
    {"id": "gsk", "name": "GlaxoSmithKline (GSK)", "tier": 1, "track": ["life_sciences"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "merck", "name": "Merck & Co.", "tier": 1, "track": ["life_sciences"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "elililly", "name": "Eli Lilly", "tier": 1, "track": ["life_sciences"], "ats": "workday", "scrape_method": "workday_api"},
    {"id": "abbvie", "name": "AbbVie", "tier": 1, "track": ["life_sciences"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "thermofisher", "name": "Thermo Fisher Scientific", "tier": 1, "track": ["life_sciences"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "illumina", "name": "Illumina", "tier": 1, "track": ["life_sciences"], "ats": "workday", "scrape_method": "workday_api"},

    # --- LAW, PUBLIC POLICY & COMPLIANCE ---
    {"id": "kirkland", "name": "Kirkland & Ellis", "tier": 1, "track": ["law_policy"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "latham", "name": "Latham & Watkins", "tier": 1, "track": ["law_policy"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "skadden", "name": "Skadden, Arps", "tier": 1, "track": ["law_policy"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "bakermckenzie", "name": "Baker McKenzie", "tier": 1, "track": ["law_policy"], "ats": "custom", "scrape_method": "playwright_html"},

    # --- DESIGN, CREATIVE & MEDIA ---
    {"id": "wpp", "name": "WPP", "tier": 1, "track": ["design_media"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "publicis", "name": "Publicis Groupe", "tier": 1, "track": ["design_media"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "omnicom", "name": "Omnicom Group", "tier": 1, "track": ["design_media"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "ogilvy", "name": "Ogilvy", "tier": 1, "track": ["design_media"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "disney", "name": "The Walt Disney Company", "tier": 1, "track": ["design_media"], "ats": "custom", "scrape_method": "playwright_html"},

    # --- CONSUMER GOODS (FMCG) & RETAIL ---
    {"id": "pg", "name": "Procter & Gamble (P&G)", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "unilever", "name": "Unilever", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "nestle", "name": "Nestlé", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "loreal", "name": "L'Oréal", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "pepsico", "name": "PepsiCo", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "cocacola", "name": "The Coca-Cola Company", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "nike", "name": "Nike", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "lvmh", "name": "LVMH", "tier": 1, "track": ["business"], "ats": "custom", "scrape_method": "playwright_html"},

    # --- SUPPLY CHAIN, INDUSTRIAL & ENERGY ---
    {"id": "fedex", "name": "FedEx", "tier": 1, "track": ["operations"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "ups", "name": "UPS", "tier": 1, "track": ["operations"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "siemens", "name": "Siemens", "tier": 1, "track": ["operations"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "honeywell", "name": "Honeywell", "tier": 1, "track": ["operations"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "shell", "name": "Shell", "tier": 1, "track": ["operations"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "bp", "name": "BP", "tier": 1, "track": ["operations"], "ats": "custom", "scrape_method": "playwright_html"},
    {"id": "exxonmobil", "name": "ExxonMobil", "tier": 1, "track": ["operations"], "ats": "custom", "scrape_method": "playwright_html"}
]

def ingest_global_mncs():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"].lower() for t in targets}

    added = 0
    for new_t in GLOBAL_MNCS:
        if new_t["id"].lower() not in existing_ids:
            new_t["careers_url"] = f"https://www.{new_t['id']}.com/careers"
            new_t["scrape_url"] = new_t["careers_url"]
            targets.append(new_t)
            existing_ids.add(new_t["id"].lower())
            added += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"[SUCCESS] Ingested {added} new global non-tech MNC targets across all 8 sectors!")

if __name__ == "__main__":
    ingest_global_mncs()
