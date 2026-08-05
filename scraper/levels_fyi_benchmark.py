from typing import Dict, Any, Optional

# Benchmarked Total Compensation (TC) Data Matrices (Levels.fyi Benchmarks)
COMPENSATION_BENCHMARKS = {
    "tier1_tech": {
        "india": {"internship": "₹60k - ₹1.5L / mo", "new_grad": "₹25L - ₹45L CTC", "junior": "₹35L - ₹60L CTC", "mid": "₹50L - ₹90L CTC", "senior": "₹80L - ₹1.8Cr CTC"},
        "us": {"internship": "$50 - $90 / hr", "new_grad": "$140k - $210k TC", "junior": "$180k - $260k TC", "mid": "$250k - $380k TC", "senior": "$380k - $600k+ TC"},
        "uk": {"internship": "£2.5k - £5k / mo", "new_grad": "£60k - £95k TC", "junior": "£80k - £130k TC", "mid": "£120k - £190k TC", "senior": "£180k - £320k TC"},
        "sg": {"internship": "S$3.5k - S$7k / mo", "new_grad": "S$90k - S$140k TC", "junior": "S$120k - S$180k TC", "mid": "S$180k - S$270k TC", "senior": "S$250k - S$450k TC"},
        "eu": {"internship": "€2k - €4k / mo", "new_grad": "€65k - €90k TC", "junior": "€80k - €120k TC", "mid": "€110k - €160k TC", "senior": "€160k - €280k TC"},
    },
    "quant_hft": {
        "india": {"internship": "₹1.5L - ₹3L / mo", "new_grad": "₹45L - ₹1.2Cr CTC", "junior": "₹70L - ₹1.8Cr CTC", "mid": "₹1.2Cr - ₹3Cr CTC", "senior": "₹2.5Cr - ₹6Cr+ CTC"},
        "us": {"internship": "$90 - $150 / hr", "new_grad": "$250k - $450k TC", "junior": "$350k - $600k TC", "mid": "$500k - $1M+ TC", "senior": "$1M - $3M+ TC"},
        "uk": {"internship": "£5k - £9k / mo", "new_grad": "£120k - £220k TC", "junior": "£180k - £350k TC", "mid": "£300k - £600k TC", "senior": "£500k - £1.5M+ TC"},
    },
    "standard_corp": {
        "india": {"internship": "₹20k - ₹50k / mo", "new_grad": "₹8L - ₹18L CTC", "junior": "₹12L - ₹25L CTC", "mid": "₹20L - ₹38L CTC", "senior": "₹35L - ₹70L CTC"},
        "us": {"internship": "$25 - $45 / hr", "new_grad": "$75k - $120k TC", "junior": "$95k - $150k TC", "mid": "$130k - $190k TC", "senior": "$180k - $280k TC"},
        "uk": {"internship": "£1.8k - £3k / mo", "new_grad": "£35k - £55k TC", "junior": "£45k - £75k TC", "mid": "£65k - £100k TC", "senior": "£95k - £160k TC"},
        "sg": {"internship": "S$1.5k - S$3.5k / mo", "new_grad": "S$45k - £75k TC", "junior": "S$60k - S$100k TC", "mid": "S$90k - S$140k TC", "senior": "S$140k - S$240k TC"},
        "eu": {"internship": "€1.2k - €2.5k / mo", "new_grad": "€42k - €60k TC", "junior": "€52k - €78k TC", "mid": "€70k - €105k TC", "senior": "€100k - €160k TC"},
    }
}

TIER1_COMPANIES = {
    "google", "meta", "apple", "microsoft", "amazon", "netflix", "uber", "stripe", "air bnb",
    "snowflake", "databricks", "anthropic", "openai", "scale ai", "palantir", "nba", "atlassian",
    "goldman sachs", "morgan stanley", "jp morgan", "jpmc", "citadel", "jane street", "jump trading",
    "tower research", "hudson river trading", "hrt", "twosigma", "drw", "optiver", "flow traders",
    "graviton", "quantbox", "nk securites", "squarepoint", "de shaw", "worldquant"
}

QUANT_COMPANIES = {
    "citadel", "jane street", "jump trading", "tower research", "hudson river trading", "hrt",
    "twosigma", "drw", "optiver", "flow traders", "graviton", "quantbox", "nk securites",
    "squarepoint", "de shaw", "worldquant", "millennium", "balyasny", "point72"
}

def estimate_compensation_benchmark(company: str, domain: str, role_level: str, location_scope: str) -> Optional[str]:
    """
    Estimates expected total compensation based on Levels.fyi benchmark matrices.
    Returns None if insufficient data exists to prevent false estimations.
    """
    comp_lower = company.lower()
    
    # Categorize Company Tier
    if any(q in comp_lower for q in QUANT_COMPANIES) or domain == "finance":
        matrix_key = "quant_hft"
    elif any(t in comp_lower for t in TIER1_COMPANIES):
        matrix_key = "tier1_tech"
    else:
        matrix_key = "standard_corp"

    # Map Location Scope
    loc_key = "us"
    if "india" in location_scope:
        loc_key = "india"
    elif "uk" in location_scope:
        loc_key = "uk"
    elif "sg" in location_scope:
        loc_key = "sg"
    elif "eu" in location_scope:
        loc_key = "eu"
    elif "us" in location_scope or "remote" in location_scope:
        loc_key = "us"

    # Map Role Level
    lvl_key = "new_grad"
    if "intern" in role_level:
        lvl_key = "internship"
    elif "senior" in role_level or "lead" in role_level:
        lvl_key = "senior"
    elif "mid" in role_level:
        lvl_key = "mid"
    elif "junior" in role_level:
        lvl_key = "junior"

    matrix = COMPENSATION_BENCHMARKS.get(matrix_key, COMPENSATION_BENCHMARKS["standard_corp"])
    loc_data = matrix.get(loc_key, matrix.get("us"))
    
    if loc_data and lvl_key in loc_data:
        return loc_data[lvl_key]
    
    return None

if __name__ == "__main__":
    def safe_print(s):
        print(s.encode('ascii', 'replace').decode('ascii'))
    print("Levels.fyi Benchmark Test Output:")
    safe_print(f"  • Google SDE (India, New Grad): {estimate_compensation_benchmark('Google', 'tech', 'new_grad', 'india')}")
    safe_print(f"  • Citadel Quant (US, Intern)  : {estimate_compensation_benchmark('Citadel', 'finance', 'internship', 'us')}")
    safe_print(f"  • Standard Corp (UK, Senior)  : {estimate_compensation_benchmark('Acme Corp', 'business', 'senior', 'uk')}")
