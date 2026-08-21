import json
import re
from pathlib import Path

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"

def slugify(name: str) -> str:
    slug = name.lower()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_-]+", "-", slug).strip("-")
    return slug

# MULTI-THOUSAND GLOBAL SERIES B+ & MNC DIRECTORY LISTS
VENTURE_AND_GLOBAL_MNCS = [
    # --- YC & TOP VENTURE PORTFOLIO (SERIES B/C/D+) ---
    "Ramp", "Brex", "Deel", "Gusto", "Rippling", "Retool", "Vanta", "Linear", "Vercel", "Supabase", "Resend",
    "Pinecone", "Chroma", "Weaviate", "Qdrant", "LangChain", "LlamaIndex", "Anyscale", "Modal", "Runway",
    "Midjourney", "Perplexity AI", "Together AI", "Groq", "Cerebras", "Sambanova", "Tenstorrent", "Etched",
    "Harvey AI", "CoCounsel", "Cresta", "Sierra AI", "Cognition AI (Devin)", "Magic AI", "Poolside", "Mistral AI",
    "Aleph Alpha", "Writer", "Glean", "Perplexity", "Character AI", "ElevenLabs", "Descript", "Pika Labs",
    "Synthesia", "HeyGen", "Captions", "Luma AI", "Meshy", "Spline", "Framer", "Webflow", "Plasmic", "Builder.io",

    # --- US MID-CAP & SERBIES B/C TECH & BIOTECH ---
    "Applied Intuition", "Skydio", "Anduril", "Shield AI", "Epirus", "Hadrian", "Machina Labs", "Varda Space",
    "Relativity Space", "Rocket Lab", "Planet Labs", "Capella Space", "Astrobotic", "Intuitive Machines",
    "Joby Aviation", "Archer Aviation", "Beta Technologies", "Overair", "Eve Air Mobility", "Zipline",
    "Nuro", "Gatik", "Aurora Innovation", "Kodiak Robotics", "Waabi", "May Mobility", "Zoox", "Cruise",

    # --- FINTECH & QUANT SERIES B+ ---
    "Plaid", "Stripe", "Adyen", "Checkout.com", "Revolut", "Monzo", "Starling", "N26", "Qonto", "Almanac",
    "Mercury Bank", "Brex", "Ramp", "Navan", "Airbase", "Bill.com", "Coupa", "Tipalti", "Zip", "Carta",
    "Pulley", "AngelList", "Republic", "Forge Global", "EquityZen", "Addepar", "Orion", "Envestnet",
    "Aladdin (BlackRock)", "Two Sigma Securities", "AQR Capital", "Bridgewater", "DE Shaw", "Capital Group",

    # --- GLOBAL HEALTHCARE & PHARMA MNCs ---
    "Illumina", "10x Genomics", "PacBio", "Oxford Nanopore", "Ginkgo Bioworks", "Twist Bioscience", "Recurse Genomics",
    "Insitro", "Schrodinger", "Relay Therapeutics", "Exscientia", "Isomorphic Labs", "Generate Biomedicines",
    "LanzaTech", "Amyris", "Modern Meadow", "Pivot Bio", "Inari Agriculture", "Indigo Agriculture",

    # --- EUROPEAN & UK SERIES B+ UNICORNS ---
    "Klarna", "Bolt", "Northvolt", "Spotify", "UiPath Europe", "Grafana Labs", "Hopin", "Synthesia", "Personio",
    "Forto", "Sennder", "Trade Republic", "Scalable Capital", "Bitpanda", "Mambu", "Thought Machine", "OakNorth",
    "Checkout.com UK", "SumUp", "Zepz (WorldRemit)", "GoCardless", "Paddy Power", "King.com", "Supercell", "Rovio",

    # --- INDIA SERIES B+ & UNICORN ENTERPRISES ---
    "Swiggy", "Zomato", "Zepto", "Blinkit", "Dunzo", "BigBasket", "Country Delight", "Licious", "Shadowfax",
    "Shiprocket", "Porter", "BlackBuck", "Rivigo", "Ecom Express", "Delhivery", "NinjaCart", "DeHaat", "CropIn",
    "Urban Company", "NoBroker", "Spinny", "Cars24", "Cardekho", "Acko", "Digit Insurance", "Navi Technologies",
    "Cred", "Jupiter Money", "Fi Money", "OneCard", "Slice", "Uni Cards", "BharatPe", "Pine Labs", "Razorpay",
    "Cashfree", "Instamojo", "Mswipe", "PhonePe", "Google Pay India", "Paytm", "Mobikwik", "Freecharge",
    "Physics Wallah", "Unacademy", "BYJU'S", "Vedantu", "Eruditus", "LEAD School", "UpGrad", "Simplilearn",
    "Darwinbox", "Keka HR", "Zoho", "Freshworks", "Icertis", "Druva", "Postman", "BrowserStack", "Chargebee",
    "CleverTap", "MoEngage", "WebEngage", "Whatfix", "HighRadius", "SirionLabs", "Leadsquared", "Sprinklr India"
]

def generate_massive_directory():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"].lower() for t in targets}

    added = 0
    for name in VENTURE_AND_GLOBAL_MNCS:
        slug = slugify(name)
        if slug in existing_ids:
            continue

        target_obj = {
            "id": slug,
            "name": name,
            "tier": 1,
            "track": ["software"],
            "ats": "custom",
            "careers_url": f"https://www.{slug}.com/careers",
            "scrape_url": f"https://www.{slug}.com/careers",
            "scrape_method": "playwright_html",
            "category": "series_b_plus_and_global_mnc"
        }

        targets.append(target_obj)
        existing_ids.add(slug)
        added += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"[SUCCESS] Expanded targets.json to total {len(targets)} company targets (+{added} new Series B+ & MNC targets added)!")

if __name__ == "__main__":
    generate_massive_directory()
