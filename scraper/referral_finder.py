import urllib.parse
from typing import Dict, Any, List

def generate_google_dork(company: str, target_title: str, location: str = "") -> str:
    """Generates a non-LLM precision Google Dork search URL for LinkedIn profiles."""
    clean_company = company.replace("India", "").replace("Inc", "").replace("LLC", "").strip()
    location_term = f'"{location}"' if location and location != "unknown" else ""
    query = f'site:linkedin.com/in/ "{clean_company}" ({target_title}) {location_term}'.strip()
    return f"https://www.google.com/search?q={urllib.parse.quote(query)}"

def generate_linkedin_search(company: str, target_title: str) -> str:
    """Generates a direct LinkedIn People Search URL."""
    clean_company = company.replace("India", "").replace("Inc", "").replace("LLC", "").strip()
    query = f"{clean_company} {target_title}"
    return f"https://www.linkedin.com/search/results/people/?keywords={urllib.parse.quote(query)}"

DOMAIN_PERSONA_MATRIX: Dict[str, Dict[str, str]] = {
    "tech": {
        "peer_title": '"Software Engineer" OR "SDE" OR "Systems Engineer" OR "AI Engineer"',
        "lead_title": '"Engineering Manager" OR "Tech Lead" OR "Staff Engineer"',
        "recruiter_title": '"Technical Recruiter" OR "University Recruiter"',
        "domain_label": "Technology & Systems"
    },
    "finance": {
        "peer_title": '"Quantitative Researcher" OR "Quant Trader" OR "Investment Banking Analyst" OR "Quant Associate"',
        "lead_title": '"Portfolio Manager" OR "Head of Trading" OR "Vice President Quant" OR "Managing Director"',
        "recruiter_title": '"Quant Recruiter" OR "Finance Recruiter"',
        "domain_label": "Quant Finance, HFT & PE"
    },
    "life_sciences": {
        "peer_title": '"Bioinformatics Scientist" OR "Computational Biologist" OR "Clinical Research Associate" OR "Biotech Researcher"',
        "lead_title": '"Principal Scientist" OR "Director of Clinical Research" OR "Head of R&D"',
        "recruiter_title": '"Scientific Recruiter" OR "Pharma Recruiter"',
        "domain_label": "Medical, Life Sciences & Pharma"
    },
    "law_policy": {
        "peer_title": '"Paralegal" OR "Legal Associate" OR "Public Policy Analyst" OR "Compliance Analyst"',
        "lead_title": '"Senior Counsel" OR "Partner" OR "Head of Public Policy" OR "General Counsel"',
        "recruiter_title": '"Legal Recruiter" OR "Policy Talent Partner"',
        "domain_label": "Law, Public Policy & Compliance"
    },
    "design_media": {
        "peer_title": '"UI/UX Designer" OR "Product Designer" OR "Visual Designer" OR "Motion Designer"',
        "lead_title": '"Design Manager" OR "Head of Design" OR "Creative Director" OR "Lead Product Designer"',
        "recruiter_title": '"Design Recruiter" OR "Creative Talent Partner"',
        "domain_label": "UI/UX Design, Creative & Media"
    },
    "consulting": {
        "peer_title": '"Management Consultant" OR "Strategy Analyst" OR "Business Analyst" OR "Associate Consultant"',
        "lead_title": '"Engagement Manager" OR "Associate Partner" OR "Practice Lead" OR "Director Strategy"',
        "recruiter_title": '"Consulting Recruiter" OR "Campus Talent Partner"',
        "domain_label": "Management Consulting & Strategy"
    },
    "operations": {
        "peer_title": '"Supply Chain Analyst" OR "Logistics Coordinator" OR "Operations Associate" OR "Manufacturing Engineer"',
        "lead_title": '"Supply Chain Manager" OR "Head of Logistics" OR "Operations Director" OR "Plant Manager"',
        "recruiter_title": '"Operations Recruiter" OR "Supply Chain Talent Partner"',
        "domain_label": "Supply Chain, Logistics & Operations"
    },
    "business": {
        "peer_title": '"Growth Analyst" OR "Business Development Representative" OR "Sales Engineer" OR "Associate Product Manager"',
        "lead_title": '"Head of Growth" OR "Director of Product" OR "VP Sales" OR "VP Business Development"',
        "recruiter_title": '"Commercial Recruiter" OR "Product Recruiter"',
        "domain_label": "Business, Growth, Product & Sales"
    }
}


def get_referral_contacts_for_job(company: str, job_title: str, location: str = "", domain: str = "tech") -> Dict[str, Any]:
    """
    Generates precision domain-specific non-LLM referral contact search queries & cold DM templates.
    """
    clean_company = company.replace("India", "").replace("Inc", "").replace("LLC", "").strip()
    persona = DOMAIN_PERSONA_MATRIX.get(domain.lower(), DOMAIN_PERSONA_MATRIX["tech"])

    peer_raw = persona["peer_title"].replace('"', '')
    lead_raw = persona["lead_title"].replace('"', '')
    recruiter_raw = persona["recruiter_title"].replace('"', '')

    contacts = [
        {
            "category": f"Peer Referrers ({persona['domain_label']})",
            "description": "Direct team peers. Junior enough to read & reply to cold DMs.",
            "target_role": peer_raw,
            "google_dork_url": generate_google_dork(clean_company, persona["peer_title"], location),
            "linkedin_url": generate_linkedin_search(clean_company, peer_raw.split(" OR ")[0])
        },
        {
            "category": f"Decision Makers ({persona['domain_label']})",
            "description": "Leads & Directors. Senior enough to make an impactful internal referral.",
            "target_role": lead_raw,
            "google_dork_url": generate_google_dork(clean_company, persona["lead_title"], location),
            "linkedin_url": generate_linkedin_search(clean_company, lead_raw.split(" OR ")[0])
        },
        {
            "category": f"Domain Recruiters ({persona['domain_label']})",
            "description": "Recruiters managing active open requisitions.",
            "target_role": recruiter_raw,
            "google_dork_url": generate_google_dork(clean_company, persona["recruiter_title"], location),
            "linkedin_url": generate_linkedin_search(clean_company, recruiter_raw.split(" OR ")[0])
        }
    ]

    # Pre-crafted Cold DM Templates
    templates = {
        "peer_template": (
            f"Hi [Name],\n\n"
            f"I came across your profile while exploring {clean_company}'s work in {persona['domain_label']}. "
            f"I recently noticed the open {job_title} position and love the team's trajectory.\n\n"
            f"I've built several relevant projects [Insert Portfolio Link]. Would you be open to a quick 2-min chat "
            f"or sharing a referral if my background aligns with the team?\n\n"
            f"Thanks a lot!"
        ),
        "lead_template": (
            f"Hi [Name],\n\n"
            f"I saw the opening for {job_title} under your team at {clean_company} and wanted to reach out directly. "
            f"I have a strong background in {persona['domain_label']} and would love to contribute.\n\n"
            f"Happy to share my resume if helpful!\n\n"
            f"Best regards,"
        )
    }

    return {
        "company": clean_company,
        "job_title": job_title,
        "location": location,
        "domain": domain,
        "domain_label": persona["domain_label"],
        "contacts": contacts,
        "templates": templates
    }
