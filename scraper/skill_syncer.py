import json
import logging
import os
import re
from collections import Counter
from pathlib import Path

from rapidfuzz import fuzz, process

from suitability_scorer import SKILL_DICTIONARY

logging.basicConfig(level=logging.INFO)

SCRAPER_DIR = Path(__file__).parent
DYNAMIC_SKILLS_FILE = SCRAPER_DIR / "dynamic_skills.json"

# A term needs either enough people asking for it or enough employers using it. Five
# users is a slow route for a term that is real but niche - one person in a field we
# cover badly can be the only one who types it - and the onboarding copy promises the
# other route in so many words: "we look for it on the next run and add it to the list
# if it keeps coming up".
MIN_USERS = 5
MIN_JD_POSTINGS = 3
# The posting route still needs more than one person. A single user's typing is not a
# signal about the market, and "IT", "HR" or "team player" appear in plenty of postings -
# promoted on one person's say-so they became dictionary skills worth 3x in TF-IDF.
MIN_JD_USERS = 2
MIN_TERM_LEN = 3

# Words that appear in job ads constantly and name no skill. Promotion is permanent
# (dynamic_skills.json is never pruned), so the bar is "never a skill", not "rarely".
_STOPWORDS = frozenset("""
a an and or the of for to in on at with by from as is are be it its this that
i me my we our you your he she they them
it hr pr qa na n/a none nil yes no ok etc other others misc various general all any
team teamwork player leader leadership communication communications hardworking
hard working motivated passionate fast learner quick self driven detail oriented
experience experienced skills skill work working job jobs role roles good great
excellent strong basic advanced beginner intermediate expert knowledge
english hindi office computer computers internet email mail phone
""".split()) | {"team player", "hard working", "fast learner", "quick learner",
                "self motivated", "detail oriented", "problem solving",
                "communication skills", "ms office", "microsoft office"}

# Anything that is someone's contact detail or a link, not a skill: typed into the wrong
# box, it must never be written into a file that ships with every deploy.
_PII_RE = re.compile(
    r"@|https?://|www\.|\.(com|in|org|net|io|co)\b|"   # email, URL, domain
    r"\+?\d[\d\s().-]{6,}\d")                           # phone number


def promotable(term: str) -> bool:
    """Could this user-typed term ever be a skill? Length, stopwords, and no PII."""
    t = (term or "").strip().lower()
    return (MIN_TERM_LEN <= len(t) <= 40 and t not in _STOPWORDS
            and not _PII_RE.search(t) and not t.isdigit())

# The watchlist and this run's per-term posting counts. Module state because the thing
# that has the description text (JobPosting.enrich) and the thing that decides promotion
# (sync_custom_skills, at the end of the run) are at opposite ends of the scrape, and
# threading a counter through every ATS scraper's constructor to connect them is a much
# larger diff than one module holding one Counter. A scrape run is one process and the
# concurrency is asyncio, so there is no cross-thread increment to worry about.
_WATCH_RX: re.Pattern | None = None
JD_HITS: Counter = Counter()

# ponytail: the watchlist is capped at the most-typed terms so the per-posting cost stays
# flat no matter how much junk gets typed. Measured at 200 terms on a 42KB posting: 3.2ms,
# against ~43ms already spent tagging it. Raise the cap if that ratio stops mattering.
WATCH_LIMIT = 200


def _users_per_term(conn) -> Counter:
    """How many DISTINCT users typed each term. One row of user_preferences is one user,
    so a term is counted once per row however many times that user entered it -
    counting entries let one person clear the bar alone."""
    if not conn:
        return Counter()
    with conn.cursor() as cur:
        cur.execute("SELECT skills FROM user_preferences WHERE skills IS NOT NULL;")
        rows = cur.fetchall()
    users: Counter = Counter()
    for (skills,) in rows:
        users.update({s.lower().strip() for s in (skills or []) if s and s.strip()})
    return users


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


def watch_custom_skills(conn) -> list[str]:
    """Arm the watchlist for a scrape run: every user-typed term the dictionary does not
    already know, most-typed first. Call once at the start of a run; `note_description`
    then counts postings against it and `sync_custom_skills` reads the tally."""
    global _WATCH_RX
    _WATCH_RX = None
    JD_HITS.clear()

    known = {s.lower() for skills in SKILL_DICTIONARY.values() for s in skills}
    counts = Counter(s.lower().strip() for s in _fetch_custom_skills(conn) if s and s.strip())
    terms = [t for t, _ in counts.most_common()
             if t not in known and 2 <= len(t) <= 40][:WATCH_LIMIT]
    if not terms:
        return []
    # Longest first so "machine learning" wins over a bare "learning" in the alternation.
    # The lookarounds are \b generalised to terms whose own edges are punctuation: \b after
    # "c++" sits between "+" and the next space and therefore never matches.
    body = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    _WATCH_RX = re.compile(r"(?<![a-z0-9])(" + body + r")(?![a-z0-9])")
    logging.info(f"Watching {len(terms)} user-typed term(s) for mentions in job descriptions.")
    return terms


def note_description(text: str) -> None:
    """Count this posting once against every watched term it mentions. Counting postings
    rather than mentions: a job ad that says "Kubernetes" nine times is one employer."""
    if not _WATCH_RX or not text:
        return
    for term in set(_WATCH_RX.findall(text.lower())):
        JD_HITS[term] += 1


def sync_custom_skills(conn, min_occurrences: int = MIN_USERS, similarity_threshold: int = 85,
                       min_jd_postings: int = MIN_JD_POSTINGS) -> dict[str, str]:
    """
    Self-healing skill-dictionary deduplication:
    1. Pulls every custom skill real users have actually typed into onboarding.
    2. Fuzzy-clusters typos/variants (Levenshtein-based token-sort ratio) against the
       existing SKILL_DICTIONARY, and against each other (e.g. tensorrt / tensor-rt /
       tensoRT all collapse to one canonical form).
    3. Persists newly-promoted canonical skills to dynamic_skills.json, which
       suitability_scorer.py loads at import time to extend SKILL_DICTIONARY - so a
       skill promoted here actually improves matching for every user from then on,
       not just a print statement.

    A term qualifies on either route: `min_occurrences` distinct users typed it, OR at
    least MIN_JD_USERS did and the run just saw it in `min_jd_postings` real job
    descriptions (see watch_custom_skills). Either way it must be `promotable` - no
    stopwords, no two-letter fragments, no emails/phones/URLs.

    Returns {input_skill: canonical_skill} for every custom skill seen.
    """
    logging.info("Starting self-improvement skill sync...")

    skill_counts = _users_per_term(conn)
    known_skills = [s.lower() for skills in SKILL_DICTIONARY.values() for s in skills]

    promoted: list[str] = []
    clustered_map: dict[str, str] = {}

    for skill, count in skill_counts.items():
        if skill in known_skills:
            clustered_map[skill] = skill
            continue
        if not promotable(skill):
            continue
        jd = JD_HITS.get(skill, 0)
        if count < min_occurrences and (jd < min_jd_postings or count < MIN_JD_USERS):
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
            logging.info(f"Promoted new custom skill to global dictionary: '{skill}' "
                         f"({count} user(s), {jd} posting(s) this run)")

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
