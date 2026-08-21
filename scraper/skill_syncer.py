import json
import logging
import os
from collections import Counter
from pathlib import Path

from rapidfuzz import fuzz, process

from suitability_scorer import SKILL_DICTIONARY

logging.basicConfig(level=logging.INFO)

SCRAPER_DIR = Path(__file__).parent
DYNAMIC_SKILLS_FILE = SCRAPER_DIR / "dynamic_skills.json"


def _fetch_custom_skills(conn) -> list[str]:
    """Every skill a real user has typed into onboarding (user_preferences.skills)."""
    if not conn:
        return []
    with conn.cursor() as cur:
        cur.execute("SELECT skills FROM user_preferences WHERE skills IS NOT NULL;")
        rows = cur.fetchall()
    flat: list[str] = []
    for (skills,) in rows:
        flat.extend(skills or [])
    return flat


def sync_custom_skills(conn, min_occurrences: int = 5, similarity_threshold: int = 85) -> dict[str, str]:
    """
    Self-healing skill-dictionary deduplication:
    1. Pulls every custom skill real users have actually typed into onboarding.
    2. Fuzzy-clusters typos/variants (Levenshtein-based token-sort ratio) against the
       existing SKILL_DICTIONARY, and against each other (e.g. tensorrt / tensor-rt /
       tensoRT all collapse to one canonical form).
    3. Persists newly-promoted canonical skills to dynamic_skills.json, which
       suitability_scorer.py loads at import time to extend SKILL_DICTIONARY — so a
       skill promoted here actually improves matching for every user from then on,
       not just a print statement.

    Returns {input_skill: canonical_skill} for every custom skill seen.
    """
    logging.info("Starting self-improvement skill sync...")

    flat_skills = [s.lower().strip() for s in _fetch_custom_skills(conn) if s and s.strip()]
    skill_counts = Counter(flat_skills)
    known_skills = [s.lower() for skills in SKILL_DICTIONARY.values() for s in skills]

    promoted: list[str] = []
    clustered_map: dict[str, str] = {}

    for skill, count in skill_counts.items():
        if skill in known_skills:
            clustered_map[skill] = skill
            continue
        if count < min_occurrences:
            continue

        best_match = process.extractOne(skill, known_skills, scorer=fuzz.token_sort_ratio) if known_skills else None
        if best_match and best_match[1] >= similarity_threshold:
            clustered_map[skill] = best_match[0]
            logging.info(f"Mapped custom skill '{skill}' to known canonical '{best_match[0]}' (score: {best_match[1]:.0f})")
            continue

        already_promoted = list(clustered_map.values())
        best_new = process.extractOne(skill, already_promoted, scorer=fuzz.token_sort_ratio) if already_promoted else None
        if best_new and best_new[1] >= similarity_threshold:
            clustered_map[skill] = best_new[0]
            logging.info(f"Clustered new variant '{skill}' -> '{best_new[0]}'")
        else:
            clustered_map[skill] = skill
            promoted.append(skill)
            logging.info(f"Promoted new custom skill to global dictionary: '{skill}'")

    if promoted:
        existing = json.loads(DYNAMIC_SKILLS_FILE.read_text(encoding="utf-8")) if DYNAMIC_SKILLS_FILE.exists() else []
        merged = sorted(set(existing) | set(promoted))
        DYNAMIC_SKILLS_FILE.write_text(json.dumps(merged, indent=2), encoding="utf-8")
        logging.info(f"Persisted {len(promoted)} newly-promoted skill(s) to {DYNAMIC_SKILLS_FILE.name} ({len(merged)} total).")

    logging.info(f"Sync complete. Promoted {len(promoted)} new unique skill(s), clustered {len(clustered_map)} total.")
    return clustered_map


if __name__ == "__main__":
    import psycopg2
    from dotenv import load_dotenv

    load_dotenv(SCRAPER_DIR / ".env")
    dsn = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
    conn = psycopg2.connect(dsn)
    try:
        sync_custom_skills(conn)
    finally:
        conn.close()
