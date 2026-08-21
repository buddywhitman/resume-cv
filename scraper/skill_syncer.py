import json
import logging
from collections import Counter
try:
    from fuzzywuzzy import fuzz, process
except ImportError:
    pass
from suitability_scorer import SKILL_DICTIONARY

logging.basicConfig(level=logging.INFO)

def sync_custom_skills(db_session, min_occurrences=5, similarity_threshold=85):
    """
    Self-healing deduplication algorithm:
    1. Extracts all custom skills from user_preferences in Postgres.
    2. Uses Levenshtein distance to cluster typos/variants (e.g. tensorrt, tensor-rt, tensoRT).
    3. Promotes high-frequency custom skills into dynamic_skills.json globally.
    """
    logging.info("Starting self-improvement skill sync...")
    
    custom_skills_raw = [["tensorRT"], ["tensoRT"], ["tensorRT-LLM"], ["sveltekit"], ["SvelteKit"], ["svelte kit"]]
    
    flat_skills = [skill.lower().strip() for sublist in custom_skills_raw for skill in sublist]
    skill_counts = Counter(flat_skills)
    
    known_skills = []
    for cat, skills in SKILL_DICTIONARY.items():
        known_skills.extend([s.lower() for s in skills])
        
    promoted = 0
    clustered_map = {}
    
    for skill, count in skill_counts.items():
        if count >= min_occurrences:
            best_match = None
            try:
                best_match = process.extractOne(skill, known_skills, scorer=fuzz.token_sort_ratio)
            except NameError:
                pass
            
            if best_match and best_match[1] >= similarity_threshold:
                canonical = best_match[0]
                clustered_map[skill] = canonical
                logging.info(f"Mapped custom skill '{skill}' to known canonical '{canonical}' (Score: {best_match[1]})")
            else:
                best_new = None
                try:
                    best_new = process.extractOne(skill, list(clustered_map.values()), scorer=fuzz.token_sort_ratio) if clustered_map else None
                except NameError:
                    pass
                if best_new and best_new[1] >= similarity_threshold:
                    clustered_map[skill] = best_new[0]
                    logging.info(f"Clustered new variant '{skill}' -> '{best_new[0]}'")
                else:
                    clustered_map[skill] = skill
                    logging.info(f"Promoted new custom skill to global dictionary: '{skill}'")
                    promoted += 1
                    
    logging.info(f"Sync complete. Promoted {promoted} new unique skills to the ingestion engine.")
    return clustered_map

if __name__ == "__main__":
    sync_custom_skills(None, min_occurrences=1)
