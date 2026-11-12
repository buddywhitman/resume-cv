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
                ev = bool(rx.search(_bullet_corpus()))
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
    return [(cat, str(t), _form_regex(str(t))) for cat, terms in v.items() for t in terms if len(str(t)) > 1]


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
