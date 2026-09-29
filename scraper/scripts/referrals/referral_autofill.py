import json
from typing import Dict, Any

def generate_candidate_autofill_payload(user_profile: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generates standardized JSON candidate payload for 1-click ATS application autofill
    across Greenhouse, Lever, Workday, Ashby, SmartRecruiters, Eightfold, and Phenom forms.
    """
    first_name = user_profile.get("first_name", "Buddy")
    last_name = user_profile.get("last_name", "Whitman")
    email = user_profile.get("email", "candidate@example.com")
    phone = user_profile.get("phone", "+1 (555) 019-2834")
    linkedin = user_profile.get("linkedin_url", "https://www.linkedin.com/in/buddywhitman")
    github = user_profile.get("github_url", "https://github.com/buddywhitman")
    website = user_profile.get("portfolio_url", "https://buddywhitman.dev")
    location = user_profile.get("preferred_location", "Bangalore, India / Remote")
    
    return {
        "personal_info": {
            "first_name": first_name,
            "last_name": last_name,
            "full_name": f"{first_name} {last_name}",
            "email": email,
            "phone": phone,
            "location": location,
        },
        "social_links": {
            "linkedin": linkedin,
            "github": github,
            "portfolio": website,
        },
        "work_authorization": {
            "us_authorized": user_profile.get("us_authorized", True),
            "requires_visa_sponsorship": user_profile.get("requires_visa", False),
            "india_authorized": user_profile.get("india_authorized", True),
        },
        "education": {
            "degree": user_profile.get("degree", "Bachelor of Technology (B.Tech)"),
            "major": user_profile.get("major", "Computer Science & Systems"),
            "graduation_year": user_profile.get("batch_year", 2025),
        },
        "skills": user_profile.get("skills", ["Python", "C++", "PyTorch", "Systems", "Distributed Systems"])
    }

if __name__ == "__main__":
    sample = generate_candidate_autofill_payload({})
    print("1-Click Candidate Autofill Payload Generated Successfully:")
    print(json.dumps(sample, indent=2))
