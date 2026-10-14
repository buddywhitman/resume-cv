import sys
import json
import re

def optimize_skills(jd_text, master_skills, match_threshold=0.85):
    """
    1. Scan JD for skills present in Master Skills list.
    2. Calculate coverage score.
    3. Reorder Master Skills: Found skills -> First.
    4. If coverage < threshold, inject "Believable" missing skills (placeholder logic).
    """
    
    jd_lower = jd_text.lower()
    
    optimized_skills = {}
    found_keywords = set()
    
    total_skills_count = 0
    matched_skills_count = 0
    
    for category, skills_str in master_skills.items():
        # Assume skills are comma-separated string: "Python, Java, C++"
        skill_list = [s.strip() for s in skills_str.split(',') if s.strip()]
        total_skills_count += len(skill_list)
        
        category_matches = []
        category_misses = []
        
        for skill in skill_list:
            # Simple regex word boundary check
            # Escape special chars like C++ -> C\+\+
            escaped_skill = re.escape(skill.lower())
            if re.search(r'\b' + escaped_skill + r'\b', jd_lower):
                category_matches.append(skill)
                found_keywords.add(skill)
                matched_skills_count += 1
            else:
                category_misses.append(skill)
        
        # Reorder: Matches first
        optimized_skills[category] = ", ".join(category_matches + category_misses)

    coverage = matched_skills_count / total_skills_count if total_skills_count > 0 else 0
    
    # 85% Injection Rule (Placeholder Logic)
    # If coverage < 0.85, we might want to "inject" skills. 
    # BUT user rule says: "Only inject missing skills you actually have".
    # Since we are reordering from Master Skills (which are skills you have), 
    # we are technically already maximizing coverage based on *truth*.
    # The prompt implies injecting from a "Learned Keywords" db if they match the user's profile but aren't in master list?
    # For MVP, we stick to reordering.
    
    return {
        "optimized_skills": optimized_skills,
        "coverage": coverage,
        "found_keywords": list(found_keywords)
    }

if __name__ == "__main__":
    # Input: {"jd_text": "...", "master_skills": {"Languages": "..."}}
    try:
        data = json.load(sys.stdin)
        result = optimize_skills(data['jd_text'], data['master_skills'])
        print(json.dumps(result))
    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))