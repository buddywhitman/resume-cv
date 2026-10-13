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


def note_description(text: str, title: str = "", company: str = "") -> None:
    """Count this posting once against every watched term it mentions. Counting postings
    rather than mentions: a job ad that says "Kubernetes" nine times is one employer.

    The same pass also mines the posting for skill-shaped phrases the dictionary has never
    heard of (see mine_candidates), so the catalogue can grow from what employers write
    rather than only from what a user happens to type."""
    if not text:
        return
    if _WATCH_RX:
        for term in set(_WATCH_RX.findall(text.lower())):
            JD_HITS[term] += 1
    mine_candidates(text, title, company)


# ---------------------------------------------------------------------------
# Mining job descriptions for skills nobody has named yet
# ---------------------------------------------------------------------------
# Postings introduce the skills they want with a small set of stock phrases ("experience
# with X, Y and Z", "proficiency in", "knowledge of", "familiarity with"). The list that
# follows is split into candidate phrases, normalised, and counted once per posting and
# once per employer. Nothing here changes what users see: counts go to the
# `skill_candidates` table at the end of a run, and scripts/maintenance/build_skill_catalogue.py
# turns the frequent, multi-employer ones into skill_catalogue.json (reviewed, committed),
# which taxonomy.SKILL_AREAS reads at import. No per-request cost, no model.
_CONTEXT_RE = re.compile(
    r"(?:experience\s+(?:with|in|using|of)|proficien(?:t|cy)\s+(?:in|with|at)|"
    r"knowledge\s+of|familiar(?:ity)?\s+with|expertise\s+(?:in|with)|skilled\s+(?:in|at|with)|"
    r"hands[\s-]on\s+(?:experience\s+)?(?:with|in)|working\s+knowledge\s+of|"
    r"understanding\s+of|certified\s+in|certification\s+in|competen(?:t|cy)\s+(?:in|with))"
    r"\s+([^.;:\n()]{3,160})")
_ITEM_SPLIT_RE = re.compile(r"\s*(?:,|/|&|\band\b|\bor\b|\bas well as\b|\bplus\b)\s*")
_LEAD_NOISE = frozenset("""
the a an any all some of in on with using use strong solid good great deep proven demonstrated
relevant related similar other various modern current latest common standard basic advanced
working practical prior previous our your their such as e.g. i.e. including like especially
particularly preferably ideally plus bonus at least minimum minimal significant extensive
excellent exceptional proficient familiar comfortable
""".split())
_TRAIL_NOISE = frozenset("""
skills skill experience knowledge abilities ability tools tool etc preferred required
desirable background expertise exposure understanding capabilities concepts principles
fundamentals techniques practices environment environments
""".split())
# Words that make a phrase a sentence fragment or a requirement, not a skill name.
_NEVER_IN_SKILL = frozenset("""
years year months degree bachelor master phd diploma equivalent candidate candidates team
teams you we us who which that this these those will would should must can could may
is are be been being have has had not no yes more less most least than then also well
ability able willing eligible role roles job jobs position company companies business
customers customer clients client stakeholders people person environment culture
""".split())
_WORD_OK_RE = re.compile(r"^[a-z0-9][a-z0-9+#.\-&]{0,23}$")
# Where the skill list ends and the rest of the sentence begins.
_TAIL_CUT_RE = re.compile(
    r"\s+(?:is|are|will|would|should|must|can|could|may|who|which|that|to|a plus|an advantage|"
    r"preferred|required|desirable|desired|essential|beneficial|helpful|highly|from|within|"
    r"across|for|when|while|so)\b.*$")
CANDIDATE_MIN_LEN = 3
CANDIDATE_MAX_WORDS = 4

# term -> [postings this run, {employer keys}, Counter(area)]
CANDIDATES: dict = {}
_KNOWN_CACHE: set | None = None
_AREA_CACHE: dict = {}


def _known_terms() -> set:
    """Everything the product already names: scorer dictionary, onboarding skills and the
    aliases the reader knows. A candidate that normalises onto any of these is not new."""
    global _KNOWN_CACHE
    if _KNOWN_CACHE is None:
        import taxonomy
        known = {re.sub(r"[^a-z0-9+#]", "", s.lower())
                 for skills in SKILL_DICTIONARY.values() for s in skills}
        for _aid, _label, items in taxonomy.SKILL_AREAS:
            for s in items:
                known.add(taxonomy._skill_norm(s))
                known.add(taxonomy._skill_norm(re.sub(r"\s*\([^)]*\)", "", s)))
        known.update(taxonomy.SKILL_ALIASES)
        _KNOWN_CACHE = known
    return _KNOWN_CACHE


def normalise_candidate(raw: str) -> str:
    """One list item -> a lowercase skill-shaped phrase, or "" when it is not one."""
    raw = _TAIL_CUT_RE.sub("", raw.lower().strip(" \t\"'`*-:"))
    words = [w for w in re.split(r"\s+", raw) if w]
    while words and words[0] in _LEAD_NOISE:
        words.pop(0)
    while words and words[-1] in _TRAIL_NOISE:
        words.pop()
    words = [w.strip(".,'") for w in words]
    if not words or len(words) > CANDIDATE_MAX_WORDS:
        return ""
    if any(not _WORD_OK_RE.match(w) or w in _NEVER_IN_SKILL for w in words):
        return ""
    term = " ".join(words)
    if not promotable(term) or not re.search(r"[a-z]{3}", term):
        return ""
    if re.sub(r"[^a-z0-9+#]", "", term) in _known_terms():
        return ""
    return term


def _area_for_title(title: str) -> str:
    """The onboarding skill area a posting's title points at, or "" (cached per title)."""
    if not title:
        return ""
    if title in _AREA_CACHE:
        return _AREA_CACHE[title]
    import taxonomy
    area = ""
    try:
        cat = taxonomy.classify_category(title, "")
        for key in sorted(taxonomy.SKILL_AREA_FOR_CATEGORY, key=len, reverse=True):
            if cat and (cat == key or cat.startswith(key + "/")):
                area = taxonomy.SKILL_AREA_FOR_CATEGORY[key]
                break
    except Exception:
        area = ""
    if len(_AREA_CACHE) < 20000:
        _AREA_CACHE[title] = area
    return area


def mine_candidates(text: str, title: str = "", company: str = "") -> None:
    """Record the skill-shaped phrases in one posting. A phrase counts once per posting
    however often it is repeated, and once per employer: one company's boilerplate pasted
    into 400 postings is one voice, not 400."""
    if len(text) > 60000:
        text = text[:60000]
    low = text.lower()
    seen: set = set()
    for m in _CONTEXT_RE.finditer(low):
        for item in _ITEM_SPLIT_RE.split(m.group(1)):
            term = normalise_candidate(item)
            if term and len(term) >= CANDIDATE_MIN_LEN:
                seen.add(term)
    if not seen:
        return
    area = _area_for_title(title)
    emp = (company or "").strip().lower()
    for term in seen:
        slot = CANDIDATES.get(term)
        if slot is None:
            if len(CANDIDATES) >= 50000:       # bound memory on a pathological run
                continue
            slot = CANDIDATES[term] = [0, set(), Counter()]
        slot[0] += 1
        if emp and len(slot[1]) < 200:
            slot[1].add(emp)
        if area:
            slot[2][area] += 1


def flush_candidates(conn, min_postings: int = 2) -> int:
    """Persist this run's tally. `postings` and `employers` keep the best single run
    rather than a running sum: every run re-reads the same open postings, so adding them
    up would count one advert once per scrape. `runs` says how many runs saw the phrase,
    which is the stability signal."""
    rows = [(t, s[0], len(s[1]), (s[2].most_common(1)[0][0] if s[2] else ""))
            for t, s in CANDIDATES.items() if s[0] >= min_postings]
    CANDIDATES.clear()
    if not conn or not rows:
        return 0
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS skill_candidates (
                term TEXT PRIMARY KEY,
                postings INT NOT NULL DEFAULT 0,
                employers INT NOT NULL DEFAULT 0,
                area TEXT NOT NULL DEFAULT '',
                runs INT NOT NULL DEFAULT 1,
                first_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );""")
        cur.executemany("""
            INSERT INTO skill_candidates (term, postings, employers, area)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (term) DO UPDATE SET
                postings = GREATEST(skill_candidates.postings, EXCLUDED.postings),
                employers = GREATEST(skill_candidates.employers, EXCLUDED.employers),
                area = CASE WHEN EXCLUDED.area <> '' THEN EXCLUDED.area ELSE skill_candidates.area END,
                runs = skill_candidates.runs + 1,
                last_seen = NOW();""", rows)
    conn.commit()
    return len(rows)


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

    try:
        n = flush_candidates(conn)
        if n:
            logging.info(f"Recorded {n} skill candidate phrase(s) mined from job descriptions.")
    except Exception as e:                      # never fatal: a mining failure is not a sync failure
        logging.warning(f"Skill candidate flush skipped: {e}")
        try:
            conn.rollback()
        except Exception:
            pass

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
