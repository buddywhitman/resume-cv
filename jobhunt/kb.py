"""Shared KB access for the job-hunt scripts: loading, JD keyword extraction, track picking.

Everything here is deterministic (no model calls) so mass tailoring costs nothing but CPU.
"""
import os
import re
import functools

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KB = os.path.join(ROOT, "career-kb")
HERE = os.path.dirname(os.path.abspath(__file__))


def _load(rel):
    with open(os.path.join(KB, rel), encoding="utf-8") as f:
        return yaml.safe_load(f)


@functools.lru_cache(maxsize=None)
def config():
    with open(os.path.join(HERE, "config.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


@functools.lru_cache(maxsize=None)
def bullets():
    return _load("bullets.yaml")["bullets"]


@functools.lru_cache(maxsize=None)
def entries():
    return {e["id"]: e for e in _load("entries.yaml")["entries"]}


@functools.lru_cache(maxsize=None)
def ledger():
    return _load("claims/ledger.yaml")


@functools.lru_cache(maxsize=None)
def titles():
    return _load("taxonomy/titles.yaml")


_SENIORITY = re.compile(r"\b(senior|sr\.?|staff|principal|lead|head|director|manager|vp|distinguished|associate director|junior|jr\.?|graduate|new[- ]grad(?:uate)?|entry[- ]level|university|early career|campus|fresher|trainee)\b|\b(?:i{1,3}|iv|[1-4])\b$", re.I)


def jd_function_phrase(jd_title):
    """The role words of a posting title, with company, team, location, level and seniority removed: 'Senior Machine Learning Engineer, Inference (Remote)' -> 'Machine Learning Engineer'."""
    t = re.sub(r"[\(\[].*?[\)\]]", " ", jd_title or "")
    t = re.split(r"\s[-\u2013\u2014|:@]\s|,|\sat\s|\sfor\s", t)[0]
    prev = None
    while prev != t:                                   # strip qualifiers from either end until stable
        prev = t
        t = _SENIORITY.sub(" ", t)
    t = re.sub(r"\s+\b(?:IC|L|E|P|SDE|SWE)[- ]?\d{1,2}\b$", "", t.strip(), flags=re.I)   # level codes ("Software Engineering IC2")
    t = re.sub(r"\b(software|hardware|machine learning|data|ml) engineering$", r"\1 Engineer", t.strip(), flags=re.I)
    t = re.sub(r"\s+", " ", t).strip(" -/&")
    return t


def jd_role_phrase(jd_title):
    """Like jd_function_phrase but keeps Lead / Manager / Head / Architect (only for entries whose leadership aliases match the posting)."""
    t = re.sub(r"[\(\[].*?[\)\]]", " ", jd_title or "")
    t = re.split(r"\s[-\u2013\u2014|:@]\s|,|\sat\s|\sfor\s", t)[0]
    t = re.sub(r"\b(senior|sr\.?|staff|principal|junior|jr\.?|associate|graduate|entry[- ]level)\b", " ", t, flags=re.I)
    t = re.sub(r"\s+\b(?:i{1,3}|iv|[1-4])\b$", "", t.strip(), flags=re.I)
    t = re.sub(r"\s+\b(?:IC|L|E|P|SDE|SWE)[- ]?\d{1,2}\b$", "", t.strip(), flags=re.I)   # level codes: "Software Engineering IC2", "SWE L4"
    t = re.sub(r"\b(software|hardware|machine learning|data|ml) engineering$", r"\1 Engineer", t.strip(), flags=re.I)  # a discipline used as a job title
    return re.sub(r"\s+", " ", t).strip(" -/&")


def jd_function(jd_title):
    low = (jd_title or "").lower()
    best, best_len = None, 0
    for fn, pats in (titles().get("jd_title_to_function") or {}).items():
        for p in pats:
            if p in low and len(p) > best_len:       # the most specific pattern wins ("embedded software" over "software engineer")
                best, best_len = fn, len(p)
    return best


def display_title(eid, jd_title, canonical):
    """The title shown on a tailored resume: the posting's own role words wherever the entry's allowed functions cover them
    (titles.yaml), inside the envelope: no seniority words, no change of employer, dates or team-lead level. Founder/lead roles keep
    their title and add the function in parentheses. The official title stays in the ledger and on application forms.
    -> (title shown, official title, reason)"""
    spec = (titles().get("entries") or {}).get(eid) or {}
    if not jd_title or re.search(r"\bintern(ship)?\b|apprentice|trainee", jd_title, re.I):
        return canonical, canonical, "unchanged"
    low = jd_title.lower()
    if any(a in low for a in (spec.get("leadership_matches") or [])):      # e.g. CTO <-> Founding Engineer / Engineering Lead / Technical Program Manager
        phrase = jd_role_phrase(jd_title)
        if 6 <= len(phrase) <= 60 and phrase.lower() != (canonical or "").lower():
            return phrase, canonical, "leadership alias: the posting's own title for a role the entry covers"
    fn = jd_function(jd_title)
    phrase = jd_function_phrase(jd_title)
    if not fn or fn not in (spec.get("allowed") or []) or len(phrase) < 6:
        return canonical, canonical, "function not covered by this entry"
    if re.search(r"\bfounding\b", phrase, re.I) and spec.get("level") != "founder":
        phrase = re.sub(r"\bfounding\b\s*", "", phrase, flags=re.I).strip()
    if phrase.lower() == (canonical or "").lower():
        return canonical, canonical, "already the posting's title"
    if spec.get("level") in ("student-lead", "lead", "founder-exec"):
        return "%s (%s)" % (canonical, phrase), canonical, "function added in parentheses (lead role keeps its title)"
    return phrase, canonical, "mirrors the posting's role words"


@functools.lru_cache(maxsize=None)
def derived():
    return _load("claims/derived.yaml")


@functools.lru_cache(maxsize=None)
def tracks():
    return {t["id"]: t for t in _load("taxonomy/tracks.yaml")["tracks"]}


@functools.lru_cache(maxsize=None)
def answers():
    return _load("answers.yaml")


@functools.lru_cache(maxsize=None)
def skills():
    """{skill_id: {forms:[surface forms], level, evidence, category}}"""
    raw = _load("taxonomy/skills.yaml")
    out = {}
    for cat, items in raw.items():
        if not isinstance(items, dict):
            continue
        for sid, meta in items.items():
            if not isinstance(meta, dict):
                continue
            forms = [f for f in (meta.get("ats") or []) if isinstance(f, str)]
            if not forms:
                forms = [sid.replace("_", " ")]
            out[sid] = {"forms": forms, "level": meta.get("level", "proficient"),
                        "evidence": meta.get("evidence") or [], "category": cat}
    return out


def claim_status(cid):
    m = ledger().get("metrics", {}).get(cid)
    if m is None:
        d = derived()
        m = d.get("metrics", {}).get(cid) or d.get("projections", {}).get(cid) or {}
    return m.get("status", "ship") if isinstance(m, dict) else "ship"


def entry_facts(eid):
    """Canonical title / dates / location / org for an entry, from the ledger."""
    e = entries()[eid]
    t = e.get("title")
    facts = {"org": e.get("org"), "location": e.get("location"), "title": None, "dates": None}
    if isinstance(t, dict) and "ledger" in t:
        key = t["ledger"].split(".", 1)[1]
        c = ledger()["entries"].get(key, {}).get("canonical", {})
        facts["title"] = re.sub(r"\s*\((?:titles|see)[^)]*\)", "", c.get("title", "")).strip()
        facts["dates"] = c.get("dates")
        facts["location"] = re.sub(r"\s*\(.*?\)", "", c.get("location") or e.get("location") or "")
        facts["org"] = e.get("org") or c.get("org")
    elif isinstance(t, str):
        facts["title"] = t
    return facts


_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def date_key(dates):
    """Sort key (end, start) as YYYYMM ints; 'Present' sorts last."""
    def one(s):
        s = (s or "").strip().lower()
        if "present" in s:
            return 999999
        m = re.search(r"([a-z]{3})[a-z]*\.?\s+(\d{4})", s)
        if m and m.group(1) in _MONTHS:
            return int(m.group(2)) * 100 + _MONTHS[m.group(1)]
        m = re.search(r"(\d{4})", s)
        return int(m.group(1)) * 100 if m else 0
    parts = re.split(r"\s+-\s+|\s+–\s+|-(?=\s)", dates or "")
    start = one(parts[0]) if parts else 0
    end = one(parts[-1]) if parts else 0
    return (end, start)


def _form_regex(form):
    esc = re.escape(form)
    flags = 0 if len(form) <= 3 and form.isupper() or form in ("Go", "R", "C") else re.I
    return re.compile(r"(?<![A-Za-z0-9+#])" + esc + r"(?![A-Za-z0-9+#])", flags)


@functools.lru_cache(maxsize=None)
def _skill_patterns():
    pats = []
    for sid, meta in skills().items():
        for form in meta["forms"]:
            if len(form) < 2:
                continue
            pats.append((sid, form, _form_regex(form)))
    return pats


def find_skills(text):
    """{skill_id: {'form': first surface form found in text, 'count': n}}. Also registers generic
    vocabulary terms (vocab.yaml) as pseudo-skills `v:<term>` whose evidence is a usable KB bullet."""
    found = {}
    for sid, form, rx in _skill_patterns():
        n = len(rx.findall(text))
        if n:
            cur = found.setdefault(sid, {"form": form, "count": 0})
            if n > cur["count"]:
                cur["form"] = rx.search(text).group(0)
            cur["count"] += n
    known = {f.lower() for sid in found for f in skills()[sid]["forms"]} | {f.lower() for m in _base_skills().values() for f in m["forms"]}
    for cat, term, rx in _vocab_patterns():
        if term.lower() in known:
            continue
        n = len(rx.findall(text))
        if n:
            sid = "v:" + term.lower()
            if sid not in skills():
                ev = _evidenced(term, rx)
                skills()[sid] = {"forms": [term], "level": "proficient" if ev else "unverified", "evidence": ["bullets"] if ev else [], "category": cat}
            found[sid] = {"form": rx.search(text).group(0), "count": n}
    return found


@functools.lru_cache(maxsize=None)
def _base_skills():
    return {k: v for k, v in skills().items() if not k.startswith("v:")}


@functools.lru_cache(maxsize=None)
def _vocab_patterns():
    with open(os.path.join(HERE, "vocab.yaml"), encoding="utf-8") as f:
        v = yaml.safe_load(f)
    return [(cat, str(t), _form_regex(str(t))) for cat, terms in v.items() if not cat.startswith("_") for t in terms if len(str(t)) > 1]


@functools.lru_cache(maxsize=None)
def _vocab_evidence():
    with open(os.path.join(HERE, "vocab.yaml"), encoding="utf-8") as f:
        ev = (yaml.safe_load(f) or {}).get("_evidence") or {}
    return {k.lower(): [str(x) for x in v] for k, v in ev.items()}


def _evidenced(term, rx):
    corpus = _bullet_corpus()
    if rx.search(corpus):
        return True
    low = corpus.lower()
    return any(a.lower() in low for a in _vocab_evidence().get(term.lower(), []))


@functools.lru_cache(maxsize=None)
def _bullet_corpus():
    ok = set(config()["resume"]["claims_allowed_unattended"])
    return "\n".join(b["text"] for b in bullets() if b.get("status", "ship") in ok)


def text_has(text, forms):
    return any(_form_regex(f).search(text) for f in forms)


def pick_tracks(title, jd_text=""):
    """Rank tracks for a posting: title match first, JD keyword overlap second."""
    title_l = (title or "").lower()
    jd_l = (jd_text or "").lower()
    scores = {}
    for tid, t in tracks().items():
        s = 0.0
        for jt in t.get("job_titles", []):
            jt_l = jt.lower()
            if jt_l in title_l:
                s += 10 + len(jt_l) / 10
            else:
                toks = [w for w in re.findall(r"[a-z+#]+", jt_l) if len(w) > 2]
                hit = sum(1 for w in toks if re.search(r"\b" + re.escape(w) + r"\b", title_l))
                if toks and hit == len(toks):
                    s += 6
                elif toks and hit / len(toks) >= 0.5:
                    s += 2 * hit / len(toks)
        kws = t.get("must_keywords", [])
        if kws:
            s += 4 * sum(1 for k in kws if k.lower() in jd_l) / len(kws)
        nice = t.get("nice_keywords", [])
        if nice:
            s += 2 * sum(1 for k in nice if k.lower() in jd_l) / len(nice)
        scores[tid] = s
    ranked = [t for t, sc in sorted(scores.items(), key=lambda kv: -kv[1]) if sc > 0]
    # The config's role families are in priority order: the first whose regex matches the title wins.
    first = []
    for fam in config()["targeting"]["role_families"]:
        if re.search(fam["title_regex"], title_l):
            first += [t for t in fam["tracks"] if t not in first]
    out = first + [t for t in ranked if t not in first]
    return out[:3] or ["backend"]


def role_family(title):
    for fam in config()["targeting"]["role_families"]:
        if re.search(fam["title_regex"], (title or "").lower()):
            return fam["name"]
    return None


# ───────────── JD ↔ KB term overlap (cheap TF-IDF-style signal, no vocabulary needed) ─────────────
STOP = set("""a an the and or but if then else for to of in on at by with from as is are was were be been being this that these those it its
our your their his her we you they i he she who whom which what when where why how not no nor so than too very can will would should could may
might must shall do does did done have has had having about above after again against all also am any because before below between both
during each few further here into more most other out over own same some such through under until up down off only once per via etc
across within without while well new using use used work works working worked team teams role roles ability able strong strongly experience
experienced years year including include includes plus make makes made build builds building built help helps join looking seeking candidate
candidates company customers customer product products great good best high highly world world's people opportunity opportunities
responsibilities requirements qualifications preferred required benefits equal employer apply application including understanding knowledge
skills skill excellent proven track record day days one two three four five get got like want need needs ideal ideally etc. e.g i.e
ensure drive driving develop develops developing developed development design designs designing designed deliver delivering support
supporting across multiple various related relevant familiarity familiar comfortable comfort exposure background degree bachelor
bachelors masters master phd engineering engineer engineers science computer software systems system""".split())
BOILER = set("""usa veteran marital status gender disability race religion accommodation accommodations employer opportunity applicants
privacy cookies cookie google alphabet inc llc ltd equal affirmative criminal orientation identity pregnancy national origin citizenship age
recruitment agencies agency resumes fees salary range bonus equity benefits location locations apply share email""".split())
_TOK = re.compile(r"[a-z][a-z0-9+#]*(?:[./-][a-z0-9+#]+)*")


def _tokens(text):
    return _TOK.findall(text.lower().replace("’", "'"))


@functools.lru_cache(maxsize=None)
def _bullet_index():
    ok = set(config()["resume"]["claims_allowed_reviewed"])
    docs = [set(_tokens(b["text"])) for b in bullets() if b.get("status", "ship") in ok]
    df = {}
    for d in docs:
        for t in d:
            df[t] = df.get(t, 0) + 1
    corpus = " " + " ".join(" ".join(_tokens(b["text"])) for b in bullets() if b.get("status", "ship") in ok) + " "
    return df, len(docs), corpus


def jd_terms(jd):
    """Distinctive words and phrases the posting shares with the KB's bullets, and repeated JD phrases the KB lacks.
    → ({term: weight}, [gap phrases]). Used to rank bullets and to tell the deep-tier agent what to mirror."""
    df, n, corpus = _bullet_index()
    toks = _tokens(jd)
    counts, grams = {}, {}
    for t in toks:
        counts[t] = counts.get(t, 0) + 1
    for k in (2, 3):
        for i in range(len(toks) - k + 1):
            g = toks[i:i + k]
            if g[0] in STOP or g[-1] in STOP or any(len(x) < 2 for x in g) or all(x in STOP for x in g):
                continue
            key = " ".join(g)
            grams[key] = grams.get(key, 0) + 1
    shared, gaps = {}, []
    for g, c in grams.items():
        if " " + g + " " in corpus:
            shared[g] = 1.5 + (0.5 if c >= 2 else 0)
        elif c >= 2 and len(g) > 9 and not (set(g.split()) & BOILER) and all(len(x) > 2 for x in g.split()):
            gaps.append((c, g))
    # Single words count only when the posting writes them as a name (capital or digit inside a sentence: "Triton", "CUDA", "RV32I"),
    # which keeps ordinary English ("faster", "order", "data") from steering bullet choice.
    named = {m.group(0).lower() for m in re.finditer(r"(?<=[a-z,;(/] )[A-Za-z0-9+#.-]*[A-Z0-9][A-Za-z0-9+#.-]*", jd)}
    for t, c in counts.items():
        if t in STOP or len(t) < 3 or t not in df or t not in named:
            continue
        if df[t] / max(1, n) <= 0.08:
            shared.setdefault(t, 1.0 + (0.5 if c >= 2 else 0))
    gaps = [g for c, g in sorted(gaps, reverse=True) if not any(g in o and g != o for _, o in gaps)][:15]
    return shared, gaps


def term_hits(text, terms):
    norm = " " + " ".join(_tokens(text)) + " "
    return [t for t in terms if " " + t + " " in norm]


def selftest():
    """python jobhunt/kb.py --selftest : the title-mirroring envelope."""
    cases = [
        ("exp-fettle", "Senior Machine Learning Engineer, Inference (Remote)", "Machine Learning Engineer"),
        ("exp-fettle", "Embedded Software Engineer", "Embedded Software Engineer"),
        ("exp-fettle", "Software Engineering IC2", "Software Engineer"),   # Microsoft level code and discipline-as-title (2026-11-25)
        ("exp-fettle", "Research Intern", "Founding Engineer"),            # internships: never mirrored
        ("exp-guaq", "Software Engineer - Backend", "Chief Technology Officer (Software Engineer)"),
        ("exp-solarmobil", "Forward Deployed Engineer", "Systems Head"),   # function not covered: unchanged
        ("exp-coreel", "Software Engineer", "Digital Design Engineer"),
        ("exp-dcpr", "Founding Full Stack Engineer", "Full Stack Engineer"),  # 'Founding' only on founder-level entries
        ("exp-fate", "Founding Full Stack Engineer", "Founding Full Stack Engineer"),
        ("exp-guaq", "Founding Engineer", "Founding Engineer"),
        ("exp-guaq", "Engineering Lead, Platform", "Engineering Lead"),
        ("exp-guaq", "Technical Program Manager - AI", "Technical Program Manager"),
        ("exp-guaq", "Senior Staff Technical Product Manager", "Technical Product Manager"),
        ("exp-solarmobil", "Electronics Lead", "Electronics Lead"),
        ("exp-solarmobil", "Systems Architect, Embedded", "Systems Architect"),
        ("exp-solarmobil", "Technical Program Manager", "Technical Program Manager"),
        ("exp-solarmobil", "Software Engineer", "Systems Head (Software Engineer)"),
    ]
    bad = 0
    for eid, jd, want in cases:
        got = display_title(eid, jd, entry_facts(eid)["title"])[0]
        ok = got == want
        bad += not ok
        print("%s %-14s %-52s -> %s%s" % ("PASS" if ok else "FAIL", eid, jd, got, "" if ok else "  (want %s)" % want))
    assert jd_function_phrase("Senior Staff Software Engineer II, Infra | Bengaluru") == "Software Engineer"
    print("kb selftest:", "all passed" if not bad else "%d failed" % bad)
    return bad


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        sys.exit(1 if selftest() else 0)
