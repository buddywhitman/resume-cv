"""The search box: the feed's one literal filter, applied inside the eligible set.

A query is split into terms (the longest known phrase first: "software engineer", "jp morgan",
"new grad", "united kingdom"), every term must match, and a term matches a role when ANY of
its spellings does, in ANY field: title, company, location, field (category), country,
level, hours/contract, work mode, tech stack. So "swe bangalore" finds "Software Engineer,
Bengaluru", and "jpmc", "jp morgan" and "JPMorgan" all find JPMorgan Chase.

Pure: the caller hands in the live company names (for acronyms and squashed names) and the
city spelling groups; this returns (SQL, params) to AND into the feed's WHERE.
"""
import bisect
import functools
import re
import unicodedata

import taxonomy
from sector_adapters import COUNTRY_ALIASES

# Words that carry no meaning in a job search.
STOP = {"job", "jobs", "role", "roles", "position", "positions", "opening", "openings",
        "vacancy", "vacancies", "hiring", "career", "careers", "opportunity", "opportunities",
        "the", "a", "an", "for", "at", "of", "near", "me", "and", "with", "in", "to", "on"}

# Spellings that mean the same thing. Each group is matched as a whole: any one finds all.
SYNONYMS = [
    ["swe", "software engineer", "software developer", "sde", "software development engineer",
     "software dev", "programmer"],
    ["sdet", "software development engineer in test", "test automation engineer"],
    ["sre", "site reliability engineer", "site reliability"],
    ["qa", "quality assurance", "test engineer", "tester"],
    ["devops", "dev ops", "platform engineer"],
    ["fullstack", "full stack", "full-stack"],
    ["frontend", "front end", "front-end"],
    ["backend", "back end", "back-end"],
    ["ml", "machine learning"], ["ai", "artificial intelligence"],
    ["mle", "machine learning engineer", "ml engineer"],
    ["nlp", "natural language processing"], ["cv", "computer vision"],
    ["ds", "data scientist", "data science"], ["da", "data analyst"],
    ["de", "data engineer"], ["bi", "business intelligence"],
    ["pm", "product manager", "product management"],
    ["apm", "associate product manager"],
    ["tpm", "technical program manager", "technical product manager"],
    ["pgm", "program manager"], ["po", "product owner"],
    ["ux", "user experience"], ["ui", "user interface"],
    ["ba", "business analyst"], ["hr", "human resources", "people operations"],
    ["hrbp", "hr business partner", "human resources business partner"],
    ["ta", "talent acquisition", "recruiter", "recruiting"],
    ["sdr", "sales development representative", "sales development"],
    ["bdr", "business development representative"],
    ["bd", "business development"], ["ae", "account executive"],
    ["am", "account manager"], ["csm", "customer success manager", "customer success"],
    ["cs", "customer support", "customer service"],
    ["gtm", "go to market", "go-to-market"], ["seo", "search engine optimization"],
    ["fp&a", "fpa", "financial planning and analysis", "financial planning & analysis"],
    ["ib", "investment banking", "investment banker"], ["pe", "private equity"],
    ["vc", "venture capital"], ["ca", "chartered accountant"],
    ["cpa", "certified public accountant"], ["cfa", "chartered financial analyst"],
    ["rn", "registered nurse"], ["lpn", "licensed practical nurse"],
    ["cna", "certified nursing assistant"], ["np", "nurse practitioner"],
    ["pa", "physician assistant"], ["md", "physician", "doctor"],
    ["vp", "vice president"], ["svp", "senior vice president"],
    ["evp", "executive vice president"], ["ceo", "chief executive officer"],
    ["cto", "chief technology officer"], ["cfo", "chief financial officer"],
    ["coo", "chief operating officer"], ["cmo", "chief marketing officer"],
    ["sr", "senior"], ["jr", "junior"], ["mgr", "manager"], ["eng", "engineer", "engineering"],
    ["dev", "developer"], ["admin", "administrator", "administrative"],
    ["exec", "executive"], ["assoc", "associate"], ["asst", "assistant"],
    ["ops", "operations"], ["mktg", "marketing"], ["acct", "accountant", "accounting"],
    ["hw", "hardware"], ["sw", "software"], ["fw", "firmware"],
    ["vlsi", "asic", "chip design"], ["ee", "electrical engineer", "electrical engineering"],
    ["mech", "mechanical engineer", "mechanical engineering"],
    ["civil", "civil engineer", "civil engineering"],
    ["infosec", "information security", "cybersecurity", "cyber security"],
    ["k8s", "kubernetes"], ["js", "javascript"], ["ts", "typescript"],
    ["golang", "go developer"], ["react", "reactjs", "react.js"], ["node", "nodejs", "node.js"],
    ["dotnet", ".net", "net developer"], ["c#", "csharp"], ["c++", "cpp"],
    ["llm", "large language model", "genai", "generative ai", "gen ai"],
    # Regional and colloquial usage, from how people actually type into the box (India first,
    # then the other big markets). Each group finds every spelling in it.
    ["bpo", "call center", "call centre", "customer support associate", "voice process"],
    ["kpo", "knowledge process outsourcing"],
    ["telecaller", "tele caller", "telesales", "tele sales", "telemarketing"],
    ["back office", "backoffice", "back-office"], ["data entry", "data-entry", "dataentry"],
    ["walk in", "walk-in", "walkin"], ["wfo", "work from office", "on site", "onsite"],
    ["delivery executive", "delivery boy", "delivery partner", "rider"],
    ["receptionist", "front desk", "front office"],
    ["content writer", "copywriter", "copy writer"],
    ["graphic designer", "graphics designer"], ["ui/ux", "ui ux", "uiux", "product designer"],
    ["web developer", "web dev", "website developer"],
    ["app developer", "mobile developer", "android developer", "ios developer"],
    ["ai/ml", "aiml", "ai ml"], ["prompt engineer", "prompt engineering"],
    ["cloud engineer", "aws engineer", "azure engineer", "gcp engineer"],
    ["network engineer", "ccna", "network administrator"],
    ["embedded", "embedded systems", "firmware engineer"], ["pcb", "pcb design", "pcb designer"],
    ["autocad", "auto cad", "cad"], ["site engineer", "site supervisor"],
    ["qs", "quantity surveyor"], ["hvac", "heating ventilation air conditioning"],
    ["cnc operator", "machine operator", "vmc operator"], ["supply chain", "scm"],
    ["procurement", "purchase", "purchasing", "sourcing"], ["warehouse", "godown", "storekeeper"],
    ["chef", "cook", "commis"], ["housekeeping", "housekeeper"], ["security guard", "security officer"],
    ["teacher", "tutor", "faculty", "educator"], ["lecturer", "assistant professor"],
    ["accountant", "accounts executive", "accounts assistant"], ["articleship", "ca articleship", "article assistant"],
    ["btech", "b.tech", "b tech", "be", "b.e"], ["mtech", "m.tech"], ["mba", "pgdm"],
    ["sales executive", "field sales", "sales officer"], ["mnc", "multinational"],
    ["blr", "bangalore", "bengaluru"], ["hyd", "hyderabad"], ["ggn", "gurgaon", "gurugram"],
    ["ncr", "delhi ncr"], ["bom", "mumbai", "bombay"], ["maa", "chennai", "madras"],
    ["pnq", "pune"], ["ccu", "kolkata", "calcutta"], ["nyc", "new york"],
    ["sf", "san francisco", "bay area"], ["ldn", "london"],
]

REMOTE = {"remote", "wfh", "work from home", "telecommute", "telework", "remotely", "anywhere"}
# Level and engagement words map to the stored columns as well as the title.
LEVEL = {
    "intern": ["internship"], "interns": ["internship"], "internship": ["internship"],
    "internships": ["internship"], "co-op": ["internship"], "coop": ["internship"],
    "new grad": ["new_grad"], "new graduate": ["new_grad"], "graduate": ["new_grad"],
    "grad": ["new_grad"], "fresher": ["new_grad", "internship"], "freshers": ["new_grad", "internship"],
    "entry level": ["new_grad", "junior"], "entry-level": ["new_grad", "junior"],
    "campus": ["new_grad", "internship"], "junior": ["junior"], "jr": ["junior"],
    "mid": ["mid"], "mid level": ["mid"], "senior": ["senior"], "sr": ["senior"],
    "lead": ["lead_exec"], "principal": ["lead_exec"], "staff": ["lead_exec"],
    "director": ["lead_exec"], "head": ["lead_exec"], "executive": ["lead_exec"],
    "founding": ["founding_engineer"],
}
EMPLOYMENT = {
    "part time": ["part_time", "part-time"], "part-time": ["part_time", "part-time"],
    "parttime": ["part_time", "part-time"], "full time": ["full_time", "full-time"],
    "full-time": ["full_time", "full-time"], "contract": ["contract"], "contractor": ["contract"],
    "freelance": ["freelance"], "freelancer": ["freelance"], "temporary": ["temporary", "contract"],
    "temp": ["temporary", "contract"], "volunteer": ["volunteer"], "volunteering": ["volunteer"],
    "apprentice": ["apprenticeship"], "apprenticeship": ["apprenticeship"],
    "trainee": ["trainee"], "fellowship": ["fellowship"], "permanent": ["permanent", "full_time"],
}
# Names people use for employers that the employer's own name does not contain.
COMPANY_ALIASES = {
    "bofa": ["bankofamerica"], "boa": ["bankofamerica"], "gs": ["goldmansachs"],
    "ms": ["morganstanley", "microsoft"], "msft": ["microsoft"], "fb": ["meta", "facebook"],
    "facebook": ["meta", "facebook"], "google": ["google", "alphabet"], "alphabet": ["google"],
    "aws": ["amazonwebservices", "amazon"], "jpm": ["jpmorgan"], "jpmc": ["jpmorgan"],
    "chase": ["jpmorgan", "chase"], "ey": ["ernstyoung", "ey"], "pwc": ["pricewaterhousecoopers", "pwc"],
    "hul": ["hindustanunilever"], "l&t": ["larsentoubro"], "lnt": ["larsentoubro"],
    "tcs": ["tataconsultancy"], "hp": ["hewlettpackard", "hp"], "hpe": ["hewlettpackardenterprise"],
    "ibm": ["ibm", "internationalbusinessmachines"], "ge": ["generalelectric", "gehealthcare", "gevernova", "geaerospace"],
    "bcg": ["bostonconsulting"], "bain": ["bain"], "mck": ["mckinsey"], "mckinsey": ["mckinsey"],
    "db": ["deutschebank"], "ubs": ["ubs"], "hsbc": ["hsbc"], "citi": ["citi"],
    "x": ["xcorp", "twitter"], "twitter": ["twitter", "xcorp"], "nvda": ["nvidia"],
    "tsmc": ["taiwansemiconductor", "tsmc"], "amd": ["advancedmicrodevices", "amd"],
    "sbi": ["statebankofindia"], "rbi": ["reservebankofindia"], "isro": ["isro", "indianspaceresearch"],
    "drdo": ["drdo", "defenceresearch"], "nhs": ["nhs", "nationalhealthservice"],
    "un": ["unitednations"], "who": ["worldhealthorganization"],
}
_LEGAL = {"inc", "incorporated", "llc", "ltd", "limited", "plc", "corp", "corporation", "co",
          "company", "gmbh", "ag", "sa", "nv", "bv", "pvt", "private", "pte", "llp", "lp", "group",
          "holdings", "the", "and", "of", "se", "spa", "srl", "kk", "oy", "ab", "as"}


def fold(text: str) -> str:
    """Lower case, accents removed ("Zürich" -> "zurich", "São Paulo" -> "sao paulo")."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(text))


def _words(name: str) -> list:
    """"JPMorgan Chase & Co." -> ["JP", "Morgan", "Chase", "Co"]."""
    return re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", unicodedata.normalize("NFKD", name))


def acronym(name: str) -> str:
    words = [w for w in _words(name or "") if w.lower() not in _LEGAL]
    return "".join(w[0] for w in words).lower() if len(words) >= 2 else ""


class CompanyIndex:
    """Live employer names, looked up by acronym, squashed name or a known alias."""

    def __init__(self, companies):
        self.names = sorted({c for c in companies if c})
        self.squashed = [(squash(c), c) for c in self.names]
        self._sorted = sorted(sq for sq, _ in self.squashed)
        self.by_acronym, self.by_squash, self.group = {}, {}, {}
        try:
            import entities
            canon = lambda c: squash(entities.resolve(c).get("canonical") or c)  # noqa: E731
        except Exception:
            canon = squash
        for c in self.names:
            a = acronym(c)
            if len(a) >= 2:
                self.by_acronym.setdefault(a, []).append(c)
            self.by_squash.setdefault(squash(c), []).append(c)
            # One employer stored under several names ("Jpmc", "JPMorganChase"): searching
            # for any of them finds all of them.
            self.group.setdefault(canon(c), []).append(c)
        self.canon = {c: k for k, names in self.group.items() for c in names}

    def starts(self, squashed: str) -> bool:
        """Does any employer's squashed name start with this?"""
        i = bisect.bisect_left(self._sorted, squashed)
        return i < len(self._sorted) and self._sorted[i].startswith(squashed)

    def find(self, term: str, limit: int = 300) -> list:
        t = squash(term)
        if len(t) < 2:
            return []
        hits = set(self.by_acronym.get(t, []))
        keys = COMPANY_ALIASES.get(fold(term).strip(), []) + COMPANY_ALIASES.get(t, [])
        if len(t) >= 4:
            keys.append(t)
        for key in keys:
            hits.update(c for sq, c in self.squashed if key in sq)
        for h in list(hits):
            hits.update(self.group.get(self.canon.get(h), []))
            # A name that IS another's acronym ("Jpmc" for "JPMorganChase"), 3+ letters.
            a = acronym(h)
            if len(a) >= 3:
                hits.update(self.by_squash.get(a, []))
            if len(squash(h)) >= 3:
                hits.update(self.by_acronym.get(squash(h), []))
        return sorted(hits)[:limit]


def _phrase_index():
    idx = {}
    for group in SYNONYMS:
        for p in group:
            idx.setdefault(fold(p), set()).update(fold(x) for x in group)
    return idx


_PHRASES = _phrase_index()


@functools.lru_cache(maxsize=1)
def _category_names() -> dict:
    out = {}
    for path, node in taxonomy.CATEGORY_INDEX.items():
        for name in {fold(node.get("name", ""))} | {fold(k) for k in node.get("kw", [])}:
            out.setdefault(name, []).append(path)
    return out


def _category_paths(term: str) -> list:
    """Categories whose name or keywords are this term."""
    return list(_category_names().get(term, ()))


def _known_phrase(phrase: str, companies: CompanyIndex) -> bool:
    return (phrase in _PHRASES or phrase in REMOTE or phrase in LEVEL or phrase in EMPLOYMENT
            or phrase in COUNTRY_ALIASES or bool(_category_paths(phrase))
            or (" " in phrase and bool(companies.by_acronym.get(squash(phrase)) or companies.starts(squash(phrase)))))


def terms(query: str, companies: CompanyIndex) -> list:
    """The query as terms, longest known phrase first; stop words dropped."""
    words = re.findall(r"[a-z0-9][a-z0-9+#&.\-]*", fold(query))
    words = [w.strip(".-") for w in words if w.strip(".-")]
    out, i = [], 0
    while i < len(words):
        for n in range(min(4, len(words) - i), 0, -1):
            phrase = " ".join(words[i:i + n])
            if n == 1 or _known_phrase(phrase, companies):
                break
        if n == 1 and phrase in STOP:
            i += 1
            continue
        out.append(phrase)
        i += n
    return out


def _text_match(variant: str) -> tuple[str, list]:
    """A spelling anywhere in the title, company or location. Short ones match whole words
    only ("swe" must not match "Sweden"); longer ones match inside words ("engineer" in
    "Engineering"). Each column is searched with the expression its trigram index covers."""
    cols = ("LOWER(title)", "LOWER(company)", "LOWER(COALESCE(location, ''))")
    if len(variant) <= 3 or not re.fullmatch(r"[a-z0-9 ]+", variant):
        pat = r"(^|[^a-z0-9])" + re.escape(variant) + r"($|[^a-z0-9])"
        return "(" + " OR ".join(f"{c} ~ %s" for c in cols) + ")", [pat] * 3
    return "(" + " OR ".join(f"{c} LIKE %s" for c in cols) + ")", [f"%{variant}%"] * 3


def search_sql(query: str, companies: CompanyIndex, city_variants: dict = None) -> tuple[str, list]:
    """(SQL, params) true for roles matching every term of `query`; ("", []) for none."""
    city_variants = city_variants or {}
    parts, params = [], []
    for term in terms(query, companies):
        variants = {term} | _PHRASES.get(term, set()) | set(city_variants.get(term, []))
        preds, ps = [], []
        for v in sorted(variants):
            sql, p = _text_match(v)
            preds.append(sql)
            ps.extend(p)
        paths = sorted({p for v in variants for p in _category_paths(v)})
        if paths:
            preds.append("(category_path = ANY(%s) OR category_path LIKE ANY(%s))")
            ps.extend([paths, [x + "/%" for x in paths]])
        if term in COUNTRY_ALIASES and term not in STOP:
            code = COUNTRY_ALIASES[term]
            preds.append("(LOWER(COALESCE(location_scope,'')) = %s OR location_scopes && %s::text[])")
            ps.extend([code, [code]])
        if term in REMOTE:
            preds.append("(LOWER(COALESCE(location_scope,'')) = 'remote'"
                         " OR LOWER(COALESCE(work_arrangement,'')) = 'remote')")
        if term in LEVEL:
            preds.append("LOWER(COALESCE(role_type,'')) = ANY(%s)")
            ps.append(LEVEL[term])
        if term in EMPLOYMENT:
            preds.append("LOWER(COALESCE(employment_type,'')) = ANY(%s)")
            ps.append(EMPLOYMENT[term])
        hits = companies.find(term)
        if hits:
            preds.append("company = ANY(%s)")
            ps.append(hits)
        preds.append("EXISTS (SELECT 1 FROM unnest(tech_stack) t WHERE LOWER(t) = ANY(%s))")
        ps.append(sorted(variants))
        parts.append("(" + " OR ".join(preds) + ")")
        params.extend(ps)
    if not parts:
        return "", []
    return "(" + " AND ".join(parts) + ")", params


if __name__ == "__main__":
    idx = CompanyIndex(["JPMorgan Chase & Co.", "Tata Consultancy Services", "Google", "Meta",
                        "Bank of America", "Infosys"])
    assert idx.find("jpmc") == ["JPMorgan Chase & Co."]
    assert idx.find("jp morgan") == ["JPMorgan Chase & Co."]
    assert idx.find("JPMorgan") == ["JPMorgan Chase & Co."]
    assert idx.find("tcs") == ["Tata Consultancy Services"]
    assert idx.find("bofa") == ["Bank of America"]
    assert terms("swe jobs in bangalore", idx) == ["swe", "bangalore"]
    assert terms("jp morgan software engineer", idx) == ["jp morgan", "software engineer"]
    sql, ps = search_sql("swe bangalore", idx, {"bangalore": ["bangalore", "bengaluru"]})
    assert sql.count("%s") == len(ps) and "%bengaluru%" in ps and "%software engineer%" in ps
    print("feed_search ok")
