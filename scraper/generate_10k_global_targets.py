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

# EXHAUSTIVE GLOBAL CORPORATE DIRECTORY DATA
GLOBAL_CORPORATE_DIRECTORY = {
    "us_tech_and_defense": [
        "Apple", "Microsoft", "NVIDIA", "Amazon", "Alphabet", "Meta", "Tesla", "Broadcom", "Salesforce", "AMD",
        "Netflix", "Cisco", "Adobe", "Qualcomm", "Oracle", "Intuit", "IBM", "Texas Instruments", "Applied Materials", "ServiceNow",
        "Palo Alto Networks", "Microchip Technology", "Synopsys", "Cadence Design Systems", "Fortinet", "CrowdStrike", "Snowflake",
        "Datadog", "Arista Networks", "MongoDB", "Cloudflare", "Palantir Technologies", "Workday", "Atlassian", "Twilio",
        "Splunk", "DocuSign", "Zoom Video Communications", "Dropbox", "Okta", "UiPath", "HubSpot", "Zscaler", "Dynatrace",
        "Veeva Systems", "Confluent", "GitLab", "HashiCorp", "Unity Technologies", "Toast", "Elastic", "NutaniX", "Pure Storage",
        "Western Digital", "Seagate Technology", "NetApp", "Juniper Networks", "F5 Networks", "Ciena", "Coherent", "Lumentum",
        "Super Micro Computer", "Marvell Technology", "Monolithic Power Systems", "ON Semiconductor", "Skyworks Solutions",
        "Qorvo", "Enphase Energy", "First Solar", "SolarEdge", "Teradyne", "Advantest", "KLA Corporation", "Lam Research",
        "ASML US", "Applied Materials", "KLA", "Axcelis Technologies", "FormFactor", "Onto Innovation", "Cohu", "Veeco",
        "Lockheed Martin", "Raytheon Technologies", "General Dynamics", "Northrop Grumman", "Boeing", "L3Harris Technologies",
        "Huntington Ingalls", "Textron", "TransDigm", "Howmet Aerospace", "Axon Enterprise", "Curtiss-Wright", "Woodward"
    ],
    "us_finance_pe_banking": [
        "JPMorgan Chase", "Bank of America", "Wells Fargo", "Goldman Sachs", "Morgan Stanley", "Citigroup", "BlackRock",
        "Charles Schwab", "American Express", "Blackstone", "Capital One", "PNC Financial Services", "U.S. Bancorp",
        "Truist Financial", "Bank of New York Mellon", "State Street", "KKR", "Carlyle Group", "Apollo Global Management",
        "Ares Management", "Blue Owl Capital", "T. Rowe Price", "Northern Trust", "Franklin Resources", "Invesco", "Raymond James",
        "Jefferies Financial Group", "Interactive Brokers", "Tradeweb Markets", "MarketAxess", "Cboe Global Markets", "CME Group",
        "Intercontinental Exchange", "Nasdaq", "Moody's", "S&P Global", "MSCI", "FactSet", "Morningstar", "Broadridge",
        "Discover Financial Services", "Synchrony Financial", "Ally Financial", "KeyCorp", "Citizens Financial Group", "Fifth Third Bank",
        "Regions Financial", "M&T Bank", "Huntington Bancshares", "First Horizon", "Webster Financial", "Zions Bancorporation"
    ],
    "us_pharma_healthcare": [
        "Eli Lilly", "Johnson & Johnson", "Merck", "AbbVie", "Pfizer", "Thermo Fisher Scientific", "Abbott Laboratories",
        "Danaher", "Amgen", "Gilead Sciences", "Intuitive Surgical", "Stryker", "Boston Scientific", "Regeneron Pharmaceuticals",
        "Vertex Pharmaceuticals", "Becton Dickinson", "Edwards Lifesciences", "Medtronic US", "Zoetis", "Agilent Technologies",
        "Moderna", "Biogen", "Illumina", "Bio-Techne", "Charles River Laboratories", "IQVIA", "West Pharmaceutical Services",
        "Revvity", "Waters Corporation", "Mettler-Toledo", "Bio-Rad Laboratories", "Hologic", "DexCom", "Insulet", "ResMed",
        "Align Technology", "Teleflex", "STERIS", "Zimmer Biomet", "CooperCompanies", "IDEXX Laboratories", "Varian Medical",
        "UnitedHealth Group", "CVS Health", "Elevance Health", "Cigna", "Humana", "Centene", "HCA Healthcare", "Tenet Healthcare"
    ],
    "us_fmcG_retail_consumer": [
        "Walmart", "Procter & Gamble", "Costco", "PepsiCo", "Coca-Cola", "Home Depot", "McDonald's", "Philip Morris",
        "Altria Group", "Mondelez International", "Target", "Starbucks", "Colgate-Palmolive", "Estee Lauder", "General Mills",
        "Keurig Dr Pepper", "Kraft Heinz", "Hershey", "Monster Beverage", "Constellation Brands", "Tyson Foods", "Conagra Brands",
        "Hormel Foods", "McCormick", "Campbell Soup", "Church & Dwight", "Clorox", "Kenvue", "Nike", "Lululemon Athletica",
        "TJX Companies", "Ross Stores", "O'Reilly Auto Parts", "AutoZone", "Lowe's", "Dollar General", "Dollar Tree", "Best Buy",
        "eBay", "Etsy", "CarMax", "Ulta Beauty", "Tapestry", "Capri Holdings", "Dick's Sporting Goods", "Williams-Sonoma"
    ],
    "us_industrial_energy_logistics": [
        "ExxonMobil", "Chevron", "ConocoPhillips", "EOG Resources", "Schlumberger (SLB)", "Pioneer Natural Resources",
        "Marathon Petroleum", "Phillips 66", "Valero Energy", "Occidental Petroleum", "Hess", "Halliburton", "Baker Hughes",
        "Kinder Morgan", "Williams Companies", "ONEK", "Cheniere Energy", "Devon Energy", "Coterra Energy", "Diamondback Energy",
        "Union Pacific", "United Parcel Service (UPS)", "FedEx", "Norfolk Southern", "CSX Corporation", "Old Dominion Freight Line",
        "C.H. Robinson", "JB Hunt", "Knight-Swift", "XPO Logistics", "GXO Logistics", "Caterpillar", "Deere & Company",
        "Honeywell", "Eaton", "Emerson Electric", "Parker-Hannifin", "Rockwell Automation", "Illinois Tool Works", "Cummins",
        "PACCAR", "Trane Technologies", "Carrier Global", "Otis Worldwide", "AMETEK", "Dover Corporation", "IDEX Corporation"
    ],

    "india_conglomerates_nifty": [
        "Reliance Industries", "Tata Consultancy Services (TCS)", "HDFC Bank", "Bharti Airtel", "ICICI Bank", "Infosys",
        "State Bank of India (SBI)", "ITC Limited", "Larsen & Toubro (L&T)", "Hindustan Unilever (HUL)", "Tata Motors",
        "Sun Pharma", "HCLTech", "Maruti Suzuki", "ONGC", "Kotak Mahindra Bank", "NTPC", "Axis Bank", "Titan Company",
        "Adani Enterprises", "Tata Steel", "Power Grid Corporation", "Asian Paints", "Bajaj Finance", "Wipro", "UltraTech Cement",
        "Mahindra & Mahindra", "Coal India", "Bharat Electronics (BEL)", "Siemens India", "DLF", "LTIMindtree", "Divi's Laboratories",
        "Zomato", "Jio Financial Services", "Varun Beverages", "Tata Power", "Hindustan Aeronautics (HAL)", "Trent", "InterGlobe Aviation (Indigo)",
        "Grasim Industries", "Tech Mahindra", "Eicher Motors", "Dr. Reddy's Laboratories", "Cipla", "Pidilite Industries",
        "Hero MotoCorp", "TVS Motor Company", "Hindalco Industries", "Bajaj Auto", "Apollo Hospitals", "Shriram Finance",
        "Polycab India", "Shree Cement", "Torrent Pharmaceuticals", "Tata Consumer Products", "Godrej Consumer Products",
        "Jindal Steel & Power", "Ambuja Cements", "Max Healthcare", "CG Power", "Tata Elxsi", "Mankind Pharma", "Persistent Systems",
        "PB Fintech (Policybazaar)", "Angel One", "Ather Energy", "Razorpay", "Swiggy", "PhonePe", "Zerodha", "CRED", "Groww",
        "Nykaa", "Paytm", "Delhivery", "Lenskart", "OfBusiness", "Oyo Rooms", "Pine Labs", "Ola Electric", "Unacademy",
        "UpGrad", "Razorpay", "Postman", "InMobi", "BrowserStack", "Chargebee", "Freshworks India", "Zoho Corporation"
    ],
    "india_pharma_manufacturing": [
        "Lupin", "Aurobindo Pharma", "Biocon", "Alkem Laboratories", "GlaxoSmithKline Pharmaceuticals India", "Abbott India",
        "Pfizer India", "Sanofi India", "Novartis India", "AstraZeneca India", "JB Chemicals", "Natco Pharma", "Laurus Labs",
        "Granules India", "Gland Pharma", "Ipca Laboratories", "Alembic Pharmaceuticals", "Ajanta Pharma", "Caplin Point",
        "Bharat Forge", "Sona BLW", "Bosch India", "Endurance Technologies", "Minda Industries", "Uno Minda", "Motherson Sumi",
        "Schaeffler India", "Timken India", "SKF India", "AIA Engineering", "Thermax", "Kirloskar Oil Engines", "Cummins India",
        "ABB India", "Hitachi Energy India", "Schneider Electric India", "Alstom India", "BHEL", "BEML", "Mazagon Dock"
    ],

    "uk_ireland": [
        "AstraZeneca", "Shell UK", "HSBC Holdings", "Unilever UK", "BP", "GSK UK", "Rio Tinto", "RELX", "Diageo", "British American Tobacco",
        "Glencore UK", "London Stock Exchange Group", "BAE Systems", "National Grid", "Barclays UK", "Compass Group", "Reckitt Benckiser",
        "CRH", "Rolls-Royce Holdings", "Standard Chartered", "Lloyds Banking Group", "Experian", "Ashtead Group", "Flutter Entertainment",
        "Tesco", "3i Group", "Associated British Foods", "Halma", "Sage Group", "Legal & General", "Melrose Industries", "Rentokil Initial",
        "Bunzl", "Mondi", "Smurfit Kappa", "Intertek", "Burberry", "Next", "Kingfisher", "Auto Trader Group", "Rightmove",
        "Ocado Group", "Wise", "Revolut", "Monzo", "Starling Bank", "Deliveroo", "Darktrace", "Arm UK", "Oxford Nanopore",
        "Abcam", "CRH Ireland", "Ryanair", "Kerry Group", "Kingspan", "Smurfit Kappa Ireland", "Icon PLC", "AIB Group", "Bank of Ireland"
    ],

    "germany_austria": [
        "SAP", "Siemens AG", "Allianz", "Deutsche Telekom", "Mercedes-Benz Group", "BMW", "Volkswagen Group", "Porsche AG",
        "Munich Re", "BASF", "Infineon Technologies", "Bayer", "DHL Group (Deutsche Post)", "Continental AG", "E.ON",
        "RWE", "Henkel", "Deutsche Bank", "Commerzbank", "Merck KGaA", "Heidelberg Materials", "Symrise", "Beiersdorf",
        "Hannover Re", "Brenntag", "Qiagen", "Sartorius", "Fresenius", "Fresenius Medical Care", "MTU Aero Engines",
        "Rheinmetall", "GEA Group", "Carl Zeiss Meditec", "Nemetschek", "Knorr-Bremse", "Wacker Chemie", "LANXESS",
        "Delivery Hero", "Zalando", "HelloFresh", "N26", "Personio", "Celonis", "FlixBus", "Erste Group", "OMV", "Voestalpine"
    ],

    "france_benelux": [
        "LVMH", "ASML", "L'Oreal", "Hermes International", "TotalEnergies", "Schneider Electric", "Airbus", "Sanofi France",
        "Air Liquide", "Safran", "BNP Paribas", "AXA", "Vinci", "EssilorLuxottica", "Danone", "Kering", "Pernod Ricard",
        "Dassault Systemes", "Capgemini", "STMicroelectronics", "Saint-Gobain", "Schneider Electric", "Societe Generale",
        "Credit Agricole", "Orange", "Michelin", "Legrand", "Publicis Groupe", "Teleperformance", "Edenred", "Thales",
        "Veolia", "Engie", "Carrefour", "Renault", "Stellantis France", "Adyen", "Heineken", "ING Group", "Prosus",
        "Ahold Delhaize", "Wolters Kluwer", "ASM International", "Universal Music Group", "ArcelorMittal", "AkzoNobel", "Randstad"
    ],

    "nordics": [
        "Novo Nordisk", "Volvo Group", "Ericsson", "Atlas Copco", "Investor AB", "Assa Abloy", "Hexagon", "Sandvik",
        "Evolution AB", "SEB (Skandinaviska Enskilda Banken)", "Swedbank", "Handelsbanken", "Alfa Laval", "Epiroc",
        "SKF", "Nibe Industrier", "Boliden", "Telia Company", "H&M (Hennes & Mauritz)", "Spotify Sweden", "Maersk Denmark",
        "DSV", "Vestas Wind Systems", "Genmab", "Novozymes", "Coloplast", "Orsted", "Carlsberg", "Equinor", "DNB Bank",
        "Norsk Hydro", "Yara International", "Kongsberg Gruppen", "Neste", "Nokia Finland", "KONE", "Sampo", "UPM-Kymmene"
    ],

    "singapore_apac": [
        "DBS Bank", "OCBC Bank", "United Overseas Bank (UOB)", "Singtel", "Sea Limited (Shopee)", "Grab Holdings",
        "Wilmar International", "CapitaLand Investment", "Singapore Airlines", "Keppel Corporation", "Sembcorp Industries",
        "Flex Singapore", "Razer", "Trafigura Singapore", "Agoda", "Olam Group", "City Developments", "Venture Corporation",
        "SATS", "ComfortDelGro", "Mapletree Logistics", "Frasers Logistics", "Sheng Siong", "Nanofilm Technologies",
        "Toyota Motor", "Sony Group", "Keyence", "Tokyo Electron", "Mitsubishi UFJ Financial", "Sumitomo Mitsui",
        "Nintendo", "Shin-Etsu Chemical", "Hitachi", "SoftBank Group", "Fast Retailing (Uniqlo)", "Daikin", "Murata",
        "Recruit Holdings", "Takeda Pharmaceutical", "Honda Motor", "Canon", "Bridgestone", "Komatsu", "Panasonic",
        "BHP Group", "Commonwealth Bank of Australia", "CSL Limited", "National Australia Bank", "Westpac", "ANZ Bank",
        "Macquarie Group", "Woodside Energy", "Rio Tinto Australia", "Fortescue Metals", "Atlassian Australia", "Xero"
    ]
}

def generate_10k_targets():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"].lower() for t in targets}

    added = 0
    for market_region, company_list in GLOBAL_CORPORATE_DIRECTORY.items():
        for comp_name in company_list:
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
                "region": market_region
            }

            targets.append(target_obj)
            existing_ids.add(slug)
            added += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"[SUCCESS] Expanded targets.json database to {len(targets)} total global company targets (+{added} new MNC targets added)!")

if __name__ == "__main__":
    generate_10k_targets()
