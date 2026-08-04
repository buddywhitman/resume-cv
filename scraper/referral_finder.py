import urllib.parse
from typing import Dict, Any, List

def generate_google_dork(company: str, target_title: str, location: str = "") -> str:
    """Generates a non-LLM precision Google Dork search URL for LinkedIn profiles."""
    location_term = f'"{location}"' if location and location != "unknown" else ""
    query = f'site:linkedin.com/in/ "{company}" "{target_title}" {location_term}'.strip()
    return f"https://www.google.com/search?q={urllib.parse.quote(query)}"

def generate_linkedin_search(company: str, target_title: str) -> str:
    """Generates a direct LinkedIn People Search URL."""
    query = f"{company} {target_title}"
    return f"https://www.linkedin.com/search/results/people/?keywords={urllib.parse.quote(query)}"

def get_referral_contacts_for_job(company: str, job_title: str, location: str = "", domain: str = "tech") -> Dict[str, Any]:
    """
    Generates precision non-LLM referral contact search queries & cold DM templates.
    Identifies:
    1. Peers (Junior enough to read & reply to cold DMs).
    2. Decision Makers / Leads (Senior enough to make impactful internal referrals).
    3. Technical & Campus Recruiters.
    """
    clean_company = company.replace("India", "").replace("Inc", "").replace("LLC", "").strip()

    # Determine peer & lead titles based on domain
    if domain == "finance":
        peer_title = "Quant Analyst OR Quant Trader OR Associate"
        lead_title = "Portfolio Manager OR Head of Trading OR VP Quant"
        recruiter_title = "Quant Recruiter OR Finance Recruiter"
    elif domain == "life_sciences":
        peer_title = "Bioinformatics Scientist OR Clinical Associate"
        lead_title = "Principal Scientist OR Director of R&D"
        recruiter_title = "Scientific Recruiter OR Pharma Recruiter"
    elif domain == "law_policy":
        peer_title = "Paralegal OR Policy Associate"
        lead_title = "Senior Counsel OR Partner"
        recruiter_title = "Legal Recruiter"
    else: # Default Tech
        peer_title = "Software Engineer OR SDE 1 OR SDE 2 OR Developer"
        lead_title = "Engineering Manager OR Tech Lead OR Staff Engineer"
        recruiter_title = "Technical Recruiter OR University Recruiter"

    contacts = [
        {
            "category": "Peer Referrers (High Reply Rate)",
            "description": "Engineers & Analysts on the team. Junior enough to read & reply to DMs.",
            "target_role": peer_title,
            "google_dork_url": generate_google_dork(clean_company, "Software Engineer", location),
            "linkedin_url": generate_linkedin_search(clean_company, "Software Engineer")
        },
        {
            "category": "Decision Makers (Impactful Referral)",
            "description": "Tech Leads & Engineering Managers. Senior enough to refer directly to hiring team.",
            "target_role": lead_title,
            "google_dork_url": generate_google_dork(clean_company, "Engineering Manager", location),
            "linkedin_url": generate_linkedin_search(clean_company, "Engineering Manager")
        },
        {
            "category": "Recruiters (Fast Tracking)",
            "description": "Technical & Campus Recruiters managing active open reqs.",
            "target_role": recruiter_title,
            "google_dork_url": generate_google_dork(clean_company, "Technical Recruiter", location),
            "linkedin_url": generate_linkedin_search(clean_company, "Recruiter")
        }
    ]

    # Pre-crafted Cold DM Templates
    templates = {
        "peer_template": (
            f"Hi [Name],\n\n"
            f"I came across your profile while exploring {clean_company}'s work in {domain.upper()}. "
            f"I recently noticed the open {job_title} role and love the team's direction.\n\n"
            f"I've built several relevant projects [Insert Project Link]. Would you be open to a quick 2-min chat "
            f"or sharing a referral if my background aligns with the team?\n\n"
            f"Thanks a lot!"
        ),
        "lead_template": (
            f"Hi [Name],\n\n"
            f"I'm an early-career engineer passionate about {clean_company}'s tech stack. "
            f"I saw the opening for {job_title} under your org and wanted to reach out directly.\n\n"
            f"I've worked extensively with [Key Skill] and would welcome the chance to be considered for the team. "
            f"Happy to share my resume if helpful!\n\n"
            f"Best regards,"
        )
    }

    return {
        "company": clean_company,
        "job_title": job_title,
        "location": location,
        "contacts": contacts,
        "templates": templates
    }
