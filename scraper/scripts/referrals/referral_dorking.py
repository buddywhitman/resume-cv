import urllib.parse
from typing import Dict, Any, List

def generate_referral_dorking(company: str, domain: str = "tech", location: str = "India") -> Dict[str, Any]:
    """
    Generates targeted LinkedIn search URLs and dorking queries to locate ideal referral partners at a target company.
    Target persona: 1-5 YOE professionals (Senior/Mid ICs, SDE-2, Senior Analysts, Consultants)
    who are junior enough to reply to cold DMs, yet senior enough to issue internal HR referral links.
    """
    clean_company = company.strip()
    
    # Title keywords tailored by primary domain
    title_keywords = {
        "tech": "Software Engineer OR SDE OR Developer OR Data Scientist",
        "finance": "Analyst OR Associate OR Trader OR Quantitative",
        "consulting": "Consultant OR Senior Associate OR Strategy",
        "operations": "Operations Manager OR Supply Chain Analyst OR Specialist",
        "life_sciences": "Research Scientist OR Clinical Analyst OR Associate",
        "law_policy": "Associate OR Counsel OR Legal Specialist",
        "design_media": "Product Designer OR UX Designer OR Designer",
        "business": "Product Manager OR Business Analyst OR Account Executive"
    }

    sub_title = title_keywords.get(domain, title_keywords["tech"])
    
    # LinkedIn Search Query
    linkedin_query = f'"{clean_company}" ({sub_title}) "{location}"'
    encoded_query = urllib.parse.quote(linkedin_query)
    linkedin_url = f"https://www.linkedin.com/search/results/people/?keywords={encoded_query}"

    # Google Dork Query
    google_dork = f'site:linkedin.com/in/ "{clean_company}" ({sub_title}) "{location}"'
    encoded_dork = urllib.parse.quote(google_dork)
    google_url = f"https://www.google.com/search?q={encoded_dork}"

    # Cold Outreach Message Template
    cold_dm_template = (
        f"Hi [Name], I noticed your work at {clean_company} in {domain.capitalize()}! "
        f"I'm applying for open roles at {clean_company} and would love to ask a quick 2-minute question "
        f"about your experience. If open, would you be open to submitting an internal referral? "
        f"Happy to share my resume. Thanks!"
    )

    return {
        "linkedin_search_url": linkedin_url,
        "google_dork_url": google_url,
        "search_query": linkedin_query,
        "cold_dm_template": cold_dm_template
    }

if __name__ == "__main__":
    res = generate_referral_dorking("Google", "tech", "India")
    print("Referral Dorking Test Output:")
    print(f"  • LinkedIn Search URL: {res['linkedin_search_url']}")
    print(f"  • Cold DM Template   : {res['cold_dm_template']}")
