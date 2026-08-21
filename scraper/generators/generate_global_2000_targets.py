import json
import re
from pathlib import Path
from typing import Dict, List, Any

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

# MAJOR GLOBAL ECONOMIES CORPORATE DIRECTORY GENERATOR
MAJOR_MARKETS = {
    "us": [
        "Apple", "Microsoft", "NVIDIA", "Amazon", "Alphabet", "Meta", "Tesla", "Berkshire Hathaway", "Eli Lilly", "Broadcom",
        "JPMorgan Chase", "Walmart", "Visa", "ExxonMobil", "Mastercard", "Procter & Gamble", "Johnson & Johnson", "Home Depot",
        "Costco", "Merck", "AbbVie", "Chevron", "Salesforce", "AMD", "Netflix", "PepsiCo", "Coca-Cola", "Bank of America",
        "Thermo Fisher Scientific", "Cisco", "Adobe", "Qualcomm", "Oracle", "Wells Fargo", "McDonald's", "Morgan Stanley",
        "Intuit", "Abbott Laboratories", "General Electric", "Catpillar", "IBM", "Pfizer", "Union Pacific", "Texas Instruments",
        "Goldman Sachs", "Honeywell", "Comcast", "BlackRock", "Intuitive Surgical", "Boeing", "Lockheed Martin", "Raytheon",
        "Applied Materials", "Blackstone", "Citigroup", "American Express", "Amgen", "Mondelez", "Deere & Company", "Gilead",
        "Starbucks", "ConocoPhillips", "Marsh & McLennan", "Automatic Data Processing", "Prologis", "KLA", "Vertex", "General Dynamics",
        "Chubb", "Analog Devices", "Eaton", "Progressive", "Stryker", "Lam Research", "ServiceNow", "Boston Scientific", "Regeneron",
        "Target", "Palo Alto Networks", "Microchip", "Synopsys", "Cadence", "Fortinet", "CrowdStrike", "Snowflake", "Datadog"
    ],
    "india": [
        "Reliance Industries", "TCS", "HDFC Bank", "Bharti Airtel", "ICICI Bank", "Infosys", "State Bank of India", "ITC",
        "Larsen & Toubro", "Hindustan Unilever", "Tata Motors", "Sun Pharma", "HCLTech", "Maruti Suzuki", "ONGC", "Kotak Mahindra Bank",
        "NTPC", "Axis Bank", "Titan Company", "Adani Enterprises", "Tata Steel", "Power Grid", "Asian Paints", "Bajaj Finance",
        "Wipro", "UltraTech Cement", "Mahindra & Mahindra", "Coal India", "Bharat Electronics", "Siemens India", "DLF", "LTIMindtree",
        "Divi's Laboratories", "Zomato", "Jio Financial", "Varun Beverages", "Tata Power", "HAL", "Trent", "InterGlobe Aviation (Indigo)",
        "Grasim Industries", "Tech Mahindra", "Eicher Motors", "Doctor Reddy's", "Cipla", "Pidilite Industries", "Hero MotoCorp",
        "TVS Motor", "Hindalco", "Bajaj Auto", "Apollo Hospitals", "Shriram Finance", "Polycab", "Shree Cement", "Torrent Pharma",
        "TATA Consumer", "Godrej Consumer", "Jindal Steel", "Ambuja Cements", "Max Healthcare", "CG Power", "TATA Elxsi", "Mankind Pharma",
        "Persistent Systems", "PB Fintech (Policybazaar)", "Angel One", "Ather Energy", "Razorpay", "Swiggy", "PhonePe", "Zerodha"
    ],
    "uk": [
        "AstraZeneca", "Shell", "HSBC", "Unilever", "BP", "GSK", "Rio Tinto", "RELX", "Diageo", "British American Tobacco",
        "Glencore", "London Stock Exchange Group", "BAE Systems", "National Grid", "Barclays", "Compass Group", "Reckitt Benckiser",
        "CRH", "Rolls-Royce", "Standard Chartered", "Lloyds Banking Group", "Experian", "Ashtead Group", "FLutter Entertainment",
        "Tesco", "3i Group", "Associated British Foods", "Halma", "Sage Group", "Legal & General", "Melrose Industries", "Rentokil Initial"
    ],
    "sg": [
        "DBS Group", "OCBC Bank", "UOB", "Singtel", "Sea Limited", "Grab", "Wilmar International", "CapitaLand", "Singapore Airlines",
        "Keppel Corporation", "Sembcorp Industries", "Flex", "Razer", "Trafigura", "Agoda Singapore", "Shopee", "SATS", "Olam Group"
    ],
    "eu": [
        "ASML", "LVMH", "SAP", "Novo Nordisk", "Nestle", "Roche", "Novartis", "L'Oreal", "Hermes", "TotalEnergies", "Siemens",
        "Schneider Electric", "Airbus", "Allianz", "Sanofi", "Anheuser-Busch InBev", "Air Liquide", "Deutsche Telekom", "Mercedes-Benz",
        "BMW", "Volkswagen", "Safran", "Munich Re", "Zurich Insurance", "ABB", "ING Group", "Stellantis", "BASF", "Enel", "Ferrari",
        "Adyen", "Heineken", "Infineon", "Bayer", "Nokia", "Spotify", "Prosus", "Volvo Group", "Dassault Systemes", "Capgemini"
    ]
}

ATS_GUESS_PATTERNS = [
    (re.compile(r"greenhouse", re.I), "greenhouse"),
    (re.compile(r"lever", re.I), "lever"),
    (re.compile(r"ashby", re.I), "ashby"),
    (re.compile(r"workday", re.I), "workday"),
    (re.compile(r"smartrecruiters", re.I), "smartrecruiters"),
    (re.compile(r"eightfold", re.I), "eightfold"),
    (re.compile(r"phenom", re.I), "phenom"),
]

def slugify(name: str) -> str:
    slug = name.lower()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_-]+", "-", slug).strip("-")
    return slug

def generate_global_targets():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"].lower() for t in targets}

    added = 0
    for market, companies in MAJOR_MARKETS.items():
        for comp_name in companies:
            slug = slugify(comp_name)
            if slug in existing_ids:
                continue

            target_obj = {
                "id": slug,
                "name": comp_name,
                "tier": 1,
                "track": ["software"],
                "ats": "custom",
                "careers_url": f"https://www.{slug}.com/careers",
                "scrape_url": f"https://www.{slug}.com/careers",
                "scrape_method": "playwright_html",
                "market": market
            }

            targets.append(target_obj)
            existing_ids.add(slug)
            added += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"[SUCCESS] Expanded targets.json to total {len(targets)} targets (+{added} global market MNC targets added)!")

if __name__ == "__main__":
    generate_global_targets()
