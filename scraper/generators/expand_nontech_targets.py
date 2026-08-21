import json
from pathlib import Path

TARGETS_FILE = Path(__file__).parent / "targets.json"

NEW_NONTECH_TARGETS = [
    # LIFE SCIENCES, PHARMA & BIOTECH
    {"id": "pfizer", "name": "Pfizer", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://pfizer.wd1.myworkdayjobs.com/PfizerCareers", "scrape_url": "https://pfizer.wd1.myworkdayjobs.com/PfizerCareers", "scrape_method": "workday_api"},
    {"id": "novartis", "name": "Novartis", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://www.novartis.com/careers", "scrape_url": "https://www.novartis.com/careers", "scrape_method": "playwright_html"},
    {"id": "roche", "name": "Roche", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://roche.wd3.myworkdayjobs.com/roche-careers", "scrape_url": "https://roche.wd3.myworkdayjobs.com/roche-careers", "scrape_method": "workday_api"},
    {"id": "astrazeneca", "name": "AstraZeneca", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://astrazeneca.wd3.myworkdayjobs.com/careers", "scrape_url": "https://astrazeneca.wd3.myworkdayjobs.com/careers", "scrape_method": "workday_api"},
    {"id": "eli-lilly", "name": "Eli Lilly", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://elililly.wd5.myworkdayjobs.com/Lilly_Careers", "scrape_url": "https://elililly.wd5.myworkdayjobs.com/Lilly_Careers", "scrape_method": "workday_api"},
    {"id": "johnson-johnson", "name": "Johnson & Johnson", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://www.jnj.com/careers", "scrape_url": "https://www.jnj.com/careers", "scrape_method": "playwright_html"},
    {"id": "merck", "name": "Merck", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://msd.wd5.myworkdayjobs.com/SearchJobs", "scrape_url": "https://msd.wd5.myworkdayjobs.com/SearchJobs", "scrape_method": "workday_api"},
    {"id": "sanofi", "name": "Sanofi", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers", "scrape_url": "https://sanofi.wd3.myworkdayjobs.com/SanofiCareers", "scrape_method": "workday_api"},
    {"id": "gsk", "name": "GSK", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://gsk.wd5.myworkdayjobs.com/GSKCareers", "scrape_url": "https://gsk.wd5.myworkdayjobs.com/GSKCareers", "scrape_method": "workday_api"},
    {"id": "abbvie", "name": "AbbVie", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://abbvie.wd1.myworkdayjobs.com/abbvie", "scrape_url": "https://abbvie.wd1.myworkdayjobs.com/abbvie", "scrape_method": "workday_api"},
    {"id": "bms", "name": "Bristol Myers Squibb", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://bms.wd5.myworkdayjobs.com/BMS", "scrape_url": "https://bms.wd5.myworkdayjobs.com/BMS", "scrape_method": "workday_api"},
    {"id": "amgen", "name": "Amgen", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://amgen.wd1.myworkdayjobs.com/Careers", "scrape_url": "https://amgen.wd1.myworkdayjobs.com/Careers", "scrape_method": "workday_api"},
    {"id": "gilead", "name": "Gilead Sciences", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://gilead.wd1.myworkdayjobs.com/gileadcareers", "scrape_url": "https://gilead.wd1.myworkdayjobs.com/gileadcareers", "scrape_method": "workday_api"},
    {"id": "bayer", "name": "Bayer", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://www.bayer.com/en/careers", "scrape_url": "https://www.bayer.com/en/careers", "scrape_method": "playwright_html"},
    {"id": "novo-nordisk", "name": "Novo Nordisk", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://www.novonordisk.com/careers.html", "scrape_url": "https://www.novonordisk.com/careers.html", "scrape_method": "playwright_html"},
    {"id": "moderna", "name": "Moderna", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://modernatx.wd1.myworkdayjobs.com/moderna", "scrape_url": "https://modernatx.wd1.myworkdayjobs.com/moderna", "scrape_method": "workday_api"},
    {"id": "thermo-fisher", "name": "Thermo Fisher Scientific", "tier": 1, "track": ["life_sciences"], "ats": "workday", "careers_url": "https://jobs.thermofisher.com", "scrape_url": "https://jobs.thermofisher.com", "scrape_method": "playwright_html"},
    {"id": "dr-reddys", "name": "Dr Reddy's Laboratories", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://careers.drreddys.com", "scrape_url": "https://careers.drreddys.com", "scrape_method": "playwright_html"},
    {"id": "sun-pharma", "name": "Sun Pharma", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://sunpharma.com/careers", "scrape_url": "https://sunpharma.com/careers", "scrape_method": "playwright_html"},
    {"id": "cipla", "name": "Cipla", "tier": 1, "track": ["life_sciences"], "ats": "custom", "careers_url": "https://www.cipla.com/careers", "scrape_url": "https://www.cipla.com/careers", "scrape_method": "playwright_html"},

    # LAW, LEGAL & PUBLIC POLICY
    {"id": "kirkland-ellis", "name": "Kirkland & Ellis", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.kirkland.com/careers", "scrape_url": "https://www.kirkland.com/careers", "scrape_method": "playwright_html"},
    {"id": "latham-watkins", "name": "Latham & Watkins", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.lw.com/careers", "scrape_url": "https://www.lw.com/careers", "scrape_method": "playwright_html"},
    {"id": "skadden", "name": "Skadden, Arps, Slate, Meagher & Flom", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.skadden.com/careers", "scrape_url": "https://www.skadden.com/careers", "scrape_method": "playwright_html"},
    {"id": "baker-mckenzie", "name": "Baker McKenzie", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.bakermckenzie.com/en/careers", "scrape_url": "https://www.bakermckenzie.com/en/careers", "scrape_method": "playwright_html"},
    {"id": "dla-piper", "name": "DLA Piper", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.dlapiper.com/en/careers", "scrape_url": "https://www.dlapiper.com/en/careers", "scrape_method": "playwright_html"},
    {"id": "hogan-lovells", "name": "Hogan Lovells", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.hoganlovells.com/en/careers", "scrape_url": "https://www.hoganlovells.com/en/careers", "scrape_method": "playwright_html"},
    {"id": "clifford-chance", "name": "Clifford Chance", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://careers.cliffordchance.com", "scrape_url": "https://careers.cliffordchance.com", "scrape_method": "playwright_html"},
    {"id": "linklaters", "name": "Linklaters", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://careers.linklaters.com", "scrape_url": "https://careers.linklaters.com", "scrape_method": "playwright_html"},
    {"id": "allen-overy", "name": "A&O Shearman", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.aoshearman.com/careers", "scrape_url": "https://www.aoshearman.com/careers", "scrape_method": "playwright_html"},
    {"id": "shardul-amarchand", "name": "Shardul Amarchand Mangaldas", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.amsshardul.com/careers/", "scrape_url": "https://www.amsshardul.com/careers/", "scrape_method": "playwright_html"},
    {"id": "cyril-amarchand", "name": "Cyril Amarchand Mangaldas", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.cyrilshroff.com/careers/", "scrape_url": "https://www.cyrilshroff.com/careers/", "scrape_method": "playwright_html"},
    {"id": "khaitan-co", "name": "Khaitan & Co", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://www.khaitanco.com/careers", "scrape_url": "https://www.khaitanco.com/careers", "scrape_method": "playwright_html"},
    {"id": "trilegal", "name": "Trilegal", "tier": 1, "track": ["law_policy"], "ats": "custom", "careers_url": "https://trilegal.com/careers/", "scrape_url": "https://trilegal.com/careers/", "scrape_method": "playwright_html"},

    # DESIGN, CREATIVE & MEDIA
    {"id": "wpp", "name": "WPP", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://www.wpp.com/careers", "scrape_url": "https://www.wpp.com/careers", "scrape_method": "playwright_html"},
    {"id": "omnicom", "name": "Omnicom Group", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://www.omnicomgroup.com/careers/", "scrape_url": "https://www.omnicomgroup.com/careers/", "scrape_method": "playwright_html"},
    {"id": "publicis-groupe", "name": "Publicis Groupe", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://www.publicisgroupe.com/en/careers", "scrape_url": "https://www.publicisgroupe.com/en/careers", "scrape_method": "playwright_html"},
    {"id": "interpublic-group", "name": "Interpublic Group (IPG)", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://www.interpublic.com/careers/", "scrape_url": "https://www.interpublic.com/careers/", "scrape_method": "playwright_html"},
    {"id": "dentsu", "name": "Dentsu", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://www.dentsu.com/careers", "scrape_url": "https://www.dentsu.com/careers", "scrape_method": "playwright_html"},
    {"id": "sony-pictures", "name": "Sony Pictures", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://www.sonypicturesjobs.com", "scrape_url": "https://www.sonypicturesjobs.com", "scrape_method": "playwright_html"},
    {"id": "warner-bros-discovery", "name": "Warner Bros. Discovery", "tier": 1, "track": ["design_media"], "ats": "workday", "careers_url": "https://wbd.wd5.myworkdayjobs.com/WBD", "scrape_url": "https://wbd.wd5.myworkdayjobs.com/WBD", "scrape_method": "workday_api"},
    {"id": "disney", "name": "The Walt Disney Company", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://jobs.disneycareers.com", "scrape_url": "https://jobs.disneycareers.com", "scrape_method": "playwright_html"},
    {"id": "netflix", "name": "Netflix", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://jobs.netflix.com", "scrape_url": "https://jobs.netflix.com", "scrape_method": "playwright_html"},
    {"id": "paramount", "name": "Paramount", "tier": 1, "track": ["design_media"], "ats": "custom", "careers_url": "https://careers.paramount.com", "scrape_url": "https://careers.paramount.com", "scrape_method": "playwright_html"},
    {"id": "adobe-creative", "name": "Adobe Creative", "tier": 1, "track": ["design_media"], "ats": "workday", "careers_url": "https://adobe.wd5.myworkdayjobs.com/external_experience", "scrape_url": "https://adobe.wd5.myworkdayjobs.com/external_experience", "scrape_method": "workday_api"},
    {"id": "canva", "name": "Canva", "tier": 1, "track": ["design_media"], "ats": "greenhouse", "careers_url": "https://boards-api.greenhouse.io/v1/boards/canva/jobs?content=true", "scrape_url": "https://boards-api.greenhouse.io/v1/boards/canva/jobs?content=true", "scrape_method": "greenhouse_api"},
    {"id": "figma", "name": "Figma", "tier": 1, "track": ["design_media"], "ats": "greenhouse", "careers_url": "https://boards-api.greenhouse.io/v1/boards/figma/jobs?content=true", "scrape_url": "https://boards-api.greenhouse.io/v1/boards/figma/jobs?content=true", "scrape_method": "greenhouse_api"},

    # MANAGEMENT CONSULTING & STRATEGY
    {"id": "mckinsey", "name": "McKinsey & Company", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.mckinsey.com/careers", "scrape_url": "https://www.mckinsey.com/careers", "scrape_method": "playwright_html"},
    {"id": "boston-consulting-group", "name": "Boston Consulting Group (BCG)", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://careers.bcg.com", "scrape_url": "https://careers.bcg.com", "scrape_method": "playwright_html"},
    {"id": "bain", "name": "Bain & Company", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.bain.com/careers/", "scrape_url": "https://www.bain.com/careers/", "scrape_method": "playwright_html"},
    {"id": "oliver-wyman", "name": "Oliver Wyman", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.oliverwyman.com/careers.html", "scrape_url": "https://www.oliverwyman.com/careers.html", "scrape_method": "playwright_html"},
    {"id": "kearney", "name": "Kearney", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.kearney.com/careers", "scrape_url": "https://www.kearney.com/careers", "scrape_method": "playwright_html"},
    {"id": "strategyand", "name": "Strategy& (PwC)", "tier": 1, "track": ["consulting"], "ats": "custom", "careers_url": "https://www.strategyand.pwc.com/global/en/careers.html", "scrape_url": "https://www.strategyand.pwc.com/global/en/careers.html", "scrape_method": "playwright_html"},

    # SUPPLY CHAIN, LOGISTICS & MANUFACTURING
    {"id": "dhl", "name": "DHL Group", "tier": 1, "track": ["operations"], "ats": "custom", "careers_url": "https://careers.dhl.com", "scrape_url": "https://careers.dhl.com", "scrape_method": "playwright_html"},
    {"id": "fedex", "name": "FedEx", "tier": 1, "track": ["operations"], "ats": "workday", "careers_url": "https://fedex.wd1.myworkdayjobs.com/fedex_careers", "scrape_url": "https://fedex.wd1.myworkdayjobs.com/fedex_careers", "scrape_method": "workday_api"},
    {"id": "ups", "name": "UPS", "tier": 1, "track": ["operations"], "ats": "custom", "careers_url": "https://www.jobs-ups.com", "scrape_url": "https://www.jobs-ups.com", "scrape_method": "playwright_html"},
    {"id": "maersk", "name": "A.P. Moller - Maersk", "tier": 1, "track": ["operations"], "ats": "custom", "careers_url": "https://www.maersk.com/careers", "scrape_url": "https://www.maersk.com/careers", "scrape_method": "playwright_html"},
    {"id": "schneider-electric", "name": "Schneider Electric", "tier": 1, "track": ["operations"], "ats": "custom", "careers_url": "https://www.se.com/ww/en/about-us/careers/", "scrape_url": "https://www.se.com/ww/en/about-us/careers/", "scrape_method": "playwright_html"},
    {"id": "siemens", "name": "Siemens", "tier": 1, "track": ["operations"], "ats": "custom", "careers_url": "https://jobs.siemens.com", "scrape_url": "https://jobs.siemens.com", "scrape_method": "playwright_html"},
    {"id": "caterpillar", "name": "Caterpillar", "tier": 1, "track": ["operations"], "ats": "workday", "careers_url": "https://caterpillar.wd5.myworkdayjobs.com/CaterpillarCareers", "scrape_url": "https://caterpillar.wd5.myworkdayjobs.com/CaterpillarCareers", "scrape_method": "workday_api"},
]

def main():
    if not TARGETS_FILE.exists():
        print("targets.json not found.")
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"] for t in targets}

    added = 0
    for nt in NEW_NONTECH_TARGETS:
        if nt["id"] not in existing_ids:
            targets.append(nt)
            existing_ids.add(nt["id"])
            added += 1

    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"Added {added} new global non-tech MNC targets to targets.json! Total targets: {len(targets)}")

if __name__ == "__main__":
    main()
