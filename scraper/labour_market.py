"""Persona analytics (/api/intel/lm_*): labour-market views for universities, government,
investors and markets, answered from the in-memory FeedIndex with numpy.

Spec: docs/b2b-personas.md. Response contract: docs/b2b-personas-api.md.

RULES (same as intel.py / docs/mission.md)
  * Live-state views read the FeedIndex, never `jobs` per request. The only SQL is bounded and
    cached: company_daily reads for same-store growth (intel._new_board_companies decides which
    employers are left out), one weekly first-seen aggregate over `jobs` (12 h), salary medians
    (6 h) and company_entities (1 h).
  * `scraped_at` is when WE first saw a posting, never when it was posted. Roles that arrive
    within 7 days of an employer's earliest role in our index are a board new to us, and never
    count as new hiring.
  * Sourced and inferred stay apart: `hq` is company_entities.country, `home` is the country
    holding most of an employer's live postings and is always labelled inferred.
  * Aggregator rows never appear in an employer-level view.
"""
from __future__ import annotations

import array
import datetime as _dt
import math
import re
import statistics
import threading
import time
from typing import Optional

import numpy as np

import city_resolver
import geo
import lm_jd
import sector_adapters
import feed_index
import state_regions

NEW_DAYS = 30
GRACE_DAYS = 7                  # a board's first week in our index is coverage, not hiring
FLOW_WEEKS = 26
FLOW_TTL = 12 * 3600
SALARY_TTL = 6 * 3600
ENT_TTL = 3600
GROWTH_TTL = 1800
MIN_SKILL_MENTIONS = 30         # skills in the weekly table
LEVELS = ("entry", "mid", "experienced")
FLOW_DIMS = ("country", "function", "seniority", "education", "level", "city", "category", "state")
SKILL_FLOW_DIMS = ("country", "level", "category")  # category to two segments; split no further
# listed: a ticker or market cap on record; private: a funding record (Crunchbase) and no
# listing; unknown: neither (most private employers, and listings we have not mapped).
MAX_GROWTH_RATIO = 5      # growth_4w above x5 is reported as not measurable (tagging/coverage)
FIXED_VALUES = {"level": LEVELS, "listed": ("listed", "private", "unknown")}
UNKNOWN_DIMS = ("sector", "industry", "funding_stage")   # company facts we often lack: `unknown` picks those rows
YOE_KEYS = ("unknown", "0-1", "2-4", "5-9", "10+")
ENTRY_RT = ("internship", "new_grad", "junior")
EXPERIENCED_RT = ("senior", "lead_exec")
NON_COUNTRY = {"~null~", "unspecified", "remote", "multiple", ""}
ISO_TO_SCOPE = {"GB": "uk", "IN": "india"}
COUNTRY_ALIASES = {"usa": "us", "united states": "us", "america": "us", "gb": "uk",
                   "united kingdom": "uk", "britain": "uk", "uae": "ae", "in": "india",
                   "deutschland": "de", "germany": "de", "singapore": "sg", "japan": "jp",
                   "australia": "au", "canada": "ca", "ireland": "ie", "france": "fr"}
COUNTRY_NAMES = {
    "us": "United States", "india": "India", "uk": "United Kingdom", "de": "Germany",
    "sg": "Singapore", "jp": "Japan", "au": "Australia", "ca": "Canada", "ie": "Ireland",
    "fr": "France", "nl": "Netherlands", "ch": "Switzerland", "hk": "Hong Kong", "kr": "South Korea",
    "cn": "China", "tw": "Taiwan", "vn": "Vietnam", "mx": "Mexico", "my": "Malaysia", "fi": "Finland",
    "be": "Belgium", "il": "Israel", "sk": "Slovakia", "at": "Austria", "ae": "United Arab Emirates",
    "ua": "Ukraine", "pl": "Poland", "es": "Spain", "qa": "Qatar", "br": "Brazil", "th": "Thailand",
    "kw": "Kuwait", "se": "Sweden", "tr": "Turkey", "gr": "Greece", "it": "Italy", "ro": "Romania",
    "hu": "Hungary", "nz": "New Zealand", "id": "Indonesia", "cr": "Costa Rica", "ar": "Argentina",
    "ph": "Philippines", "lu": "Luxembourg", "no": "Norway", "ee": "Estonia", "sa": "Saudi Arabia",
    "za": "South Africa", "pe": "Peru", "pt": "Portugal", "cy": "Cyprus", "dk": "Denmark",
    "remote": "Remote", "multiple": "Multiple locations",
}


class NotReady(RuntimeError):
    """The live index has not finished its first build."""


# ---------------------------------------------------------------------------------------
# Presets. Keywords are tagger skill names (lowercase, taxonomy.SKILL_AREAS spelling) or title
# phrases. A keyword matches a role when it is one of its skills OR a whole word/phrase in its
# title, so vendor names that the skill dictionary lacks (vllm, deepspeed) still count when a
# title names them; lm_concepts reports per keyword which route found it (`via`).
# ---------------------------------------------------------------------------------------
CONCEPTS = [
    ("llm_serving", "LLM serving & inference", "AI & data",
     ["vllm", "sglang", "tensorrt", "triton inference server", "inference optimization", "onnx", "model serving",
      "llm inference", "tgi"]),
    ("distributed_training", "Distributed training", "AI & data",
     ["deepspeed", "fsdp", "megatron", "horovod", "distributed training", "nccl", "model parallelism"]),
    ("rag_retrieval", "RAG & retrieval", "AI & data",
     ["rag", "retrieval-augmented generation", "vector databases", "pinecone", "semantic search",
      "langgraph", "embeddings", "elasticsearch"]),
    ("mlops", "MLOps", "AI & data",
     ["mlops", "mlflow", "kubeflow", "sagemaker", "vertex ai", "azure machine learning",
      "feature engineering", "model evaluation"]),
    ("genai_agents", "Generative AI & agents", "AI & data",
     ["generative ai", "llm", "ai agents", "agent orchestration", "agentic workflows",
      "prompt engineering", "fine-tuning", "model context protocol (mcp)", "openai api"]),
    ("data_engineering", "Data engineering", "AI & data",
     ["spark", "apache spark", "kafka", "airflow", "dbt", "snowflake", "data warehousing",
      "etl pipelines", "apache flink", "delta lake", "data pipelines", "databricks"]),
    ("cloud_native", "Cloud native", "Software",
     ["kubernetes", "docker", "helm", "argocd", "gitops", "terraform", "service mesh", "istio",
      "microservices", "infrastructure as code", "openshift"]),
    ("cybersecurity", "Cybersecurity", "Software",
     ["siem", "penetration testing", "threat hunting", "incident response", "application security",
      "soc operations", "zero trust architecture", "devsecops", "cloud security", "vulnerability management"]),
    ("embedded_firmware", "Embedded & firmware", "Hardware",
     ["embedded c", "rtos", "freertos", "zephyr", "embedded linux", "yocto", "firmware", "stm32",
      "arm cortex-m", "can bus"]),
    ("vlsi_chip", "VLSI & chip design", "Hardware",
     ["vlsi", "verilog", "systemverilog", "vhdl", "uvm", "rtl design", "physical design / place & route",
      "static timing analysis (sta)", "dft (design for test)", "fpga", "soc design & integration"]),
    ("ev_batteries", "EV & batteries", "Hardware",
     ["battery management systems", "battery", "powertrain design", "power electronics",
      "ev charger installation", "electric vehicle", "charging"]),
    ("robotics", "Robotics", "Hardware",
     ["robotics & mechatronics", "robotics", "ros", "slam", "opencv", "reinforcement learning"]),
    ("quant_trading", "Quant & trading", "Finance",
     ["algorithmic trading", "quantitative analysis", "quantitative research", "options pricing",
      "derivatives pricing", "monte carlo simulation", "value at risk (var)", "market risk", "low latency"]),
    ("accounting_audit", "Accounting & audit", "Finance",
     ["audit", "internal audit", "statutory audit", "accounting (gaap/ifrs)", "accounting", "month-end close",
      "general ledger", "accounts payable", "accounts receivable", "ifrs", "sox compliance", "tax compliance"]),
    ("legal_compliance", "Legal & compliance", "Professional",
     ["regulatory compliance", "contract drafting & review", "due diligence", "privacy law (gdpr)", "kyc",
      "aml", "sanctions compliance", "company secretarial practice", "corporate governance"]),
    ("nursing_clinical", "Nursing & clinical", "Health",
     ["nursing care", "patient care", "patient assessment", "wound care", "iv cannulation", "bls", "acls",
      "infection control", "critical/icu care", "nurse"]),
    ("hospitality_ops", "Hospitality operations", "Hospitality",
     ["front desk & guest services", "housekeeping operations", "food & beverage service",
      "front office operations", "banquet operations", "property management systems (opera, pms)",
      "revenue management", "guest relations"]),
    ("mechanical_cad_cae", "Mechanical design (CAD/CAE)", "Engineering",
     ["solidworks", "catia", "creo", "ansys", "gd&t", "fea", "cfd", "autocad", "siemens nx", "abaqus"]),
    ("civil_construction", "Civil & construction", "Engineering",
     ["revit", "bim", "primavera", "staad pro", "etabs", "structural analysis", "site supervision",
      "quantity surveying", "autocad civil 3d", "construction planning"]),
    ("sales_bd", "Sales & business development", "Commercial",
     ["business development", "enterprise sales", "account management", "lead generation",
      "pipeline management", "salesforce crm", "cold outreach", "solution selling", "inside sales"]),
    ("supply_chain", "Supply chain", "Commercial",
     ["demand planning", "s&op", "inventory optimisation", "warehouse management systems (wms)",
      "freight forwarding", "strategic sourcing", "sap mm", "transportation management systems (tms)",
      "last-mile delivery"]),
]
CONCEPT_BY_ID = {c[0]: c for c in CONCEPTS}

PROGRAMMES = [
    ("cse_it", "Computer Science & IT", ["engineering", "data_ai"],
     ["python", "java", "c++", "javascript", "sql", "data structures and algorithms", "design patterns",
      "rest api design", "linux administration", "docker", "aws", "react", "node.js", "unit testing"]),
    ("ece", "Electronics & Communication (ECE)", ["engineering"],
     ["embedded c", "verilog", "vhdl", "vlsi", "fpga", "signal processing", "circuit design", "pcb design",
      "matlab", "rtos", "rf design", "arduino", "python"]),
    ("eee", "Electrical & Electronics (EEE)", ["engineering", "trades"],
     ["power systems", "plc / scada", "motor control", "power electronics", "autocad electrical",
      "circuit design", "protection relays", "etap", "solar pv design", "matlab"]),
    ("mechanical", "Mechanical Engineering", ["engineering"],
     ["solidworks", "autocad", "catia", "ansys", "gd&t", "cfd", "fea", "thermodynamics", "cnc machining",
      "six sigma", "lean manufacturing", "matlab", "3d printing", "hvac design"]),
    ("civil", "Civil Engineering", ["engineering"],
     ["autocad civil 3d", "staad pro", "etabs", "revit", "bim", "primavera", "surveying",
      "structural analysis", "quantity estimation", "concrete design", "construction scheduling"]),
    ("chemical", "Chemical Engineering", ["engineering", "operations"],
     ["thermodynamics", "heat transfer", "fluid mechanics", "pumps and compressors", "gmp", "hplc",
      "six sigma", "root cause analysis (8d/5-why)", "matlab", "pressure vessel design", "lean manufacturing"]),
    ("data_ai", "Data Science & AI", ["data_ai", "engineering"],
     ["python", "sql", "pandas", "numpy", "scikit-learn", "pytorch", "tensorflow", "statistics", "spark",
      "tableau", "power bi", "nlp", "computer vision", "mlops", "llm"]),
    ("mba", "MBA", ["business", "finance", "product", "operations"],
     ["financial modelling", "market research", "strategic planning", "stakeholder management",
      "product roadmapping", "go-to-market strategy", "crm (salesforce, hubspot)", "advanced excel",
      "business case development", "change management", "project management"]),
    ("bba_commerce", "BBA / Commerce", ["finance", "business"],
     ["advanced excel", "accounting (gaap/ifrs)", "tally prime", "gst", "taxation", "financial reporting",
      "budgeting and forecasting", "audit", "sap fico", "quickbooks", "business development"]),
    ("law", "Law", ["legal"],
     ["legal research", "contract drafting & review", "due diligence", "corporate law", "intellectual property",
      "privacy law (gdpr)", "litigation support", "regulatory compliance", "legal writing", "westlaw",
      "lexisnexis"]),
    ("nursing", "Nursing", ["healthcare"],
     ["nursing care", "patient care", "patient assessment", "bls", "acls", "infection control", "wound care",
      "iv cannulation", "medication reconciliation", "electronic health records (ehr)", "care planning"]),
    ("pharmacy", "Pharmacy & Life Sciences", ["healthcare"],
     ["pharmacovigilance", "regulatory affairs", "gmp", "good clinical practice (gcp)", "clinical research",
      "pharmacy dispensing", "quality assurance (gxp)", "medical writing", "drug discovery", "hplc"]),
    ("agriculture", "Agriculture & Environmental Science", ["environment"],
     ["crop management", "agronomy", "soil testing", "irrigation systems", "pest management", "livestock care",
      "environmental impact assessment", "environmental sampling", "esg reporting", "carbon accounting",
      "wastewater treatment", "water quality testing"]),
    ("hospitality", "Hospitality Management", ["hospitality"],
     ["front desk & guest services", "food & beverage service", "housekeeping operations", "culinary skills",
      "event planning & coordination", "property management systems (opera, pms)", "revenue management",
      "haccp", "guest relations"]),
    ("design", "Design", ["design", "media"],
     ["figma", "adobe creative suite", "photoshop", "illustrator", "ui design", "user research",
      "design systems", "wireframing", "prototyping", "typography", "motion graphics", "after effects"]),
]
PROGRAMME_BY_ID = {p[0]: p for p in PROGRAMMES}

PERSONA_TABS = {
    "edu": ["edu_home", "edu_skills", "edu_concepts", "edu_catalogue", "edu_curriculum", "edu_programmes", "edu_insights",
            "edu_compare", "edu_outreach", "edu_report"],
    "gov": ["gov_home", "gov_compare", "gov_fdi", "gov_clusters", "gov_skills", "gov_forecast", "gov_evidence"],
    "vc": ["vc_home", "vc_companies", "vc_company", "vc_peers", "vc_screener", "vc_map", "vc_radar"],
}
LIMITS = {"flow_weeks": FLOW_WEEKS, "forecast_weeks": 12, "portfolio": 500, "regions": 8,
          "concepts": 30, "keywords_per_concept": 20}

FILTER_DIMS = ("country", "state", "city", "function", "category", "seniority", "education", "yoe", "level",
               "arrangement", "sector", "industry", "funding_stage", "listed", "hq", "cap_band",
               "employee_band")
BREAKDOWN_DIMS = FILTER_DIMS + ("skill", "company", "home", "ticker")


# ---------------------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------------------
def _q1(query: dict, key: str, default: str = "") -> str:
    return ((query.get(key) or [default])[0] or default).strip()


def _list(query: dict, key: str) -> list:
    out = []
    for v in query.get(key) or []:
        out += [x.strip() for x in str(v).split(",") if x.strip()]
    return out


def _int(v, default, lo, hi) -> int:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        n = default
    return max(lo, min(n, hi))


def _flt(v, default) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _r(x, nd=4):
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else round(x, nd)


def _iso(ts) -> str:
    return _dt.datetime.fromtimestamp(float(ts), _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(ts) -> str:
    return _dt.datetime.fromtimestamp(float(ts), _dt.timezone.utc).strftime("%Y-%m-%d")


def label_of(dim: str, key: str) -> str:
    if dim == "state":
        return state_regions.label(key)
    if dim in ("country", "hq", "home"):
        return COUNTRY_NAMES.get(key, key.upper() if len(key) <= 3 else key.title())
    if dim == "category":
        return " / ".join("Data & AI" if p == "data_ai" else p.replace("_", " ").title() for p in key.split("/"))
    if dim == "function" and key == "data_ai":
        return "Data & AI"
    if dim in ("function", "seniority", "education", "arrangement", "level", "listed"):
        return key.replace("_", " ").title()
    if dim == "yoe":
        return {"unknown": "Not stated", "0-1": "0-1 years", "2-4": "2-4 years", "5-9": "5-9 years",
                "10+": "10+ years"}.get(key, key)
    if dim == "city":
        name, _, where = key.partition(" (")
        return name.title() + (f" ({where[:-1].upper() if len(where) == 3 else where[:-1].title()})" if where else "")
    if dim == "skill":
        return key if any(c in key for c in "+#./") or len(key) <= 3 else key[:1].upper() + key[1:]
    return key


def category_name(path: str) -> str:
    """The taxonomy's own name for a category or function ("Production Operations"), for sentences."""
    import taxonomy
    return (taxonomy.CATEGORY_INDEX.get(path) or {}).get("name") or label_of("category", path)


def _path_table(values, wanted) -> np.ndarray:
    """Per-vocabulary-entry bool (+1 trailing False) of paths equal to, or under, any wanted path."""
    want = tuple(wanted)
    pre = tuple(w + "/" for w in want)
    return np.array([v in want or v.startswith(pre) for v in values] + [False], dtype=bool)


def _vocab_table(values, fn):
    """Per-vocabulary-entry dim code table (+1 trailing slot = -1) and the dim's key list."""
    keys, kidx = [], {}
    tbl = np.full(len(values) + 1, -1, dtype=np.int32)
    for i, v in enumerate(values):
        k = fn(v)
        if k is None:
            continue
        j = kidx.get(k)
        if j is None:
            j = kidx[k] = len(keys)
            keys.append(k)
        tbl[i] = j
    return tbl, keys


_CITY_MEMO: dict = {}
_JUNK_CITY = city_resolver.NOT_A_PLACE


def _card_is_right(loc: str, scope: str, card: dict, p) -> bool:
    """Whether the city card names the posting's place. Not when the text says another country ("London, Ontario, Canada") or
    another state ("Portland, ME"). A suburb filed under its metro ("Cambridge, MA" under Boston) stays there."""
    if card["kind"] != "city" or card.get("multi") or not card.get("country"):
        return True
    if scope in COUNTRY_NAMES and scope != card["country"]:
        return False
    if scope != "us" or not p or not p[2]:
        return True
    lab = city_resolver.label(loc) or ""
    if geo.town_key(lab) == geo.town_key(p[1]):
        return False
    at = geo.job_place(lab, "us")
    far = at and p[3] and max(abs(at[3][0] - p[3][0]), abs(at[3][1] - p[3][1])) > 2      # "Arlington, TX" is not DC's
    return not far


def _town_key(loc: str) -> Optional[str]:
    """A place the 788 city cards do not have, from the towns the map uses: "middlesbrough", "darlington (sc)". Only where the
    posting's own text says which country it is in. A US town always carries its state, and a name that another country or a
    city card has too carries its country, so two places never share a key. No comma: region= is split on them."""
    try:
        if not re.search(r"[,;/|(]|\s-\s", loc):
            return None                 # a bare name says no country
        card, scope = city_resolver.resolve(loc), sector_adapters.classify_market_location_scope(loc)
        p = geo.job_place(loc, scope)
        if card["kind"] != "unresolved" and _card_is_right(loc, scope, card, p):
            return None
        if not p and card["kind"] == "city" and scope != "us":      # the map leaves "London" alone when the country is Canada
            first = loc.split(",")[0].strip()
            p = (scope, first, None, None) if geo.town(scope, first) else None
        if not p:
            return None
        name, same = geo.town_key(p[1]), city_resolver.resolve(p[1])
        # "St. Louis, MO" is the card's own St. Louis; "Portland, ME" is not the card's Portland. The point tells.
        card_at = geo.job_place(p[1], p[0]) if same["kind"] == "city" and same.get("country") == p[0] else None
        if card_at and (not p[3] or max(abs(card_at[3][0] - p[3][0]), abs(card_at[3][1] - p[3][1])) < 0.3):
            return city_resolver.label(p[1])
        if p[2]:
            return f"{name} ({p[2]})"
        if name in geo.shared_town_names() or same["kind"] != "unresolved":
            return f"{name} ({COUNTRY_NAMES.get(p[0], p[0]).lower()})"      # in full: "(ca)" is California
        return name
    except Exception:
        return None


def _city_key(loc: str) -> Optional[str]:
    if loc in _CITY_MEMO:
        return _CITY_MEMO[loc]
    out = None
    if loc and loc.strip():
        try:
            r = city_resolver.resolve(loc)
            lab = city_resolver.label(loc) if r["kind"] in ("city", "region") else None   # never guess a place
        except Exception:
            lab = None
        out = None if _JUNK_CITY.match(loc.strip()) else _town_key(loc)
        if out is None and lab and not _JUNK_CITY.match(lab):
            out = lab
    if len(_CITY_MEMO) > 400000:
        _CITY_MEMO.clear()
    _CITY_MEMO[loc] = out
    return out


def _segsum(flag: np.ndarray, bounds: np.ndarray) -> np.ndarray:
    """Sum of `flag` over each [bounds[i], bounds[i+1]) segment."""
    cs = np.concatenate(([0], np.cumsum(flag, dtype=np.int32)))
    return (cs[bounds[1:]] - cs[bounds[:-1]]).astype(np.int64)


# ---------------------------------------------------------------------------------------
# employer attributes (company_entities), refreshed hourly
# ---------------------------------------------------------------------------------------
_ENT = {"at": 0.0, "rows": None, "lock": threading.Lock()}


def _query_entities(conn) -> dict:
    base = ("SELECT raw_company, sector, industry, ticker, country, cap_band, employee_band, {fund}, "
            "market_cap_usd FROM company_entities WHERE sector IS NOT NULL OR industry IS NOT NULL "
            "OR ticker IS NOT NULL OR country IS NOT NULL OR cap_band IS NOT NULL "
            "OR employee_band IS NOT NULL{extra}")
    for with_fund in (True, False):
        sql = base.format(fund="funding_stage" if with_fund else "NULL::text AS funding_stage",
                          extra=" OR funding_stage IS NOT NULL" if with_fund else "")
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                rows = cur.fetchall()
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            if with_fund:
                continue          # a database without funding_stage (older schema)
            return {}
        out = {}
        for raw, sector, industry, ticker, country, cap, emp, fund, mcap in rows:
            hq = None
            if country:
                c = str(country).strip().upper()
                hq = ISO_TO_SCOPE.get(c, c.lower())
            out[raw] = {"sector": sector or None, "industry": industry or None,
                        "ticker": str(ticker).upper() if ticker else None, "hq": hq,
                        "cap_band": cap or None, "employee_band": emp or None,
                        "funding_stage": fund or None, "listed": bool(ticker) or bool(mcap) or bool(cap)}
        return out
    return {}


def load_entities(conn, force: bool = False) -> dict:
    with _ENT["lock"]:
        if force or _ENT["rows"] is None or time.time() - _ENT["at"] > ENT_TTL:
            try:
                _ENT["rows"] = _query_entities(conn)
                _ENT["at"] = time.time()
            except Exception:
                if _ENT["rows"] is None:
                    raise
        return _ENT["rows"]


# ---------------------------------------------------------------------------------------
# Ctx: derived per-row analytic columns for one FeedIndex build
# ---------------------------------------------------------------------------------------
class Ctx:
    def __init__(self, ix, entities: Optional[dict] = None, now: Optional[float] = None):
        self.ix = ix
        self.now = float(now if now is not None else time.time())
        self.n = int(ix.n)
        self.ent = entities if entities is not None else {}
        self.C = len(ix.v_company.values)
        self._d: dict = {}
        self._kw: dict = {}
        self._lock = threading.RLock()
        self.noagg = ix.agg == 0
        self._levels()
        self._first_seen()

    def _levels(self):
        ix = self.ix
        rt = ix.rt
        entry_t = ix.v_rt.mask(ENTRY_RT)[rt]
        exp_t = ix.v_rt.mask(EXPERIENCED_RT)[rt]
        yoe = ix.yoe.astype(np.int16)
        senior_title = (ix.grade & 2) > 0
        exp = exp_t | (~entry_t & (yoe >= 5))
        ent = ~exp_t & (entry_t | (~exp & (yoe >= 0) & (yoe <= 1) & ~senior_title))
        lvl = np.ones(self.n, dtype=np.int8)
        lvl[ent] = 0
        lvl[exp] = 2
        self.lvl = lvl
        yb = np.zeros(self.n, dtype=np.int8)
        yb[(yoe >= 0) & (yoe <= 1)] = 1
        yb[(yoe >= 2) & (yoe <= 4)] = 2
        yb[(yoe >= 5) & (yoe <= 9)] = 3
        yb[yoe >= 10] = 4
        self.yb = yb

    def _first_seen(self):
        ix = self.ix
        cof = np.full(self.C + 1, 2 ** 40, dtype=np.int64)
        live = np.flatnonzero(ix.alive & self.noagg)
        if len(live):
            co = ix.company[live].astype(np.int64)
            sc = ix.scraped[live].astype(np.int64)
            order = np.argsort(co, kind="stable")
            cs, ss = co[order], sc[order]
            starts = np.flatnonzero(np.concatenate(([True], cs[1:] != cs[:-1])))
            cof[cs[starts]] = np.minimum.reduceat(ss, starts)
        self.cofirst = cof          # earliest live role per employer: when our reading of it began
        scr = ix.scraped.astype(np.int64)
        self.newrow = (scr >= self.now - NEW_DAYS * 86400) & (scr >= cof[ix.company] + GRACE_DAYS * 86400)

    def set_entities(self, entities: dict):
        with self._lock:
            self.ent = entities
            for k in list(self._d):
                if k.startswith("co:") or k in ("sector", "industry", "funding_stage", "cap_band",
                                                "employee_band", "hq", "ticker", "listed", "home") \
                        or k.startswith("idx:"):
                    self._d.pop(k, None)

    def live(self, excl_agg: bool = True) -> np.ndarray:
        return (self.ix.alive & self.noagg) if excl_agg else self.ix.alive.copy()

    def co_attr(self, name: str):
        """(table over company codes -> key index or -1, keys) for an employer attribute."""
        k = "co:" + name
        with self._lock:
            hit = self._d.get(k)
            if hit is not None:
                return hit
            vals = self.ix.v_company.values
            if name == "home":
                hit = self._home()
            elif name == "listed":
                def f(co):
                    e = self.ent.get(co)
                    if not e:
                        return "unknown"
                    if e.get("ticker") or e.get("listed"):
                        return "listed"
                    return "private" if e.get("funding_stage") else "unknown"
                hit = _vocab_table(vals, f)
            else:
                hit = _vocab_table(vals, lambda co: (self.ent.get(co) or {}).get(name))
            self._d[k] = hit
            return hit

    def _home(self):
        ix = self.ix
        S = len(ix.v_scope.values) + 1
        ok = np.array([v not in NON_COUNTRY for v in ix.v_scope.values] + [False])
        rows = np.flatnonzero(ix.alive & self.noagg)
        rows = rows[ok[ix.scope[rows]]]
        tbl = np.full(self.C + 1, -1, dtype=np.int32)
        keys = [v for v in ix.v_scope.values if v not in NON_COUNTRY]
        kmap = {v: i for i, v in enumerate(keys)}
        if len(rows):
            combo = ix.company[rows].astype(np.int64) * S + ix.scope[rows]
            u, c = np.unique(combo, return_counts=True)
            co, sc = u // S, u % S
            order = np.lexsort((-c, co))
            co, sc = co[order], sc[order]
            first = np.concatenate(([True], co[1:] != co[:-1]))
            for a, b in zip(co[first], sc[first]):
                tbl[a] = kmap[ix.v_scope.values[b]]
        return tbl, keys

    def dim(self, name: str):
        """(codes int array len n with -1 = no value, keys list)."""
        with self._lock:
            hit = self._d.get(name)
            if hit is not None:
                return hit
            ix = self.ix
            if name == "country":
                t, keys = _vocab_table(ix.v_scope.values, lambda v: None if v in ("~null~", "unspecified") else v)
                hit = (t[ix.scope], keys)
            elif name == "city":
                t, keys = _vocab_table(ix.v_loc.values, _city_key)
                hit = (t[ix.loc], keys)
            elif name == "state":
                hit = self._state()
            elif name in ("function", "category"):
                def f(c):
                    if c in (feed_index.NULL, ""):
                        return None
                    return c.split("/", 1)[0] if name == "function" else "/".join(c.split("/")[:2])
                t, keys = _vocab_table(ix.v_cat.values, f)
                hit = (t[ix.cat], keys)
            elif name == "seniority":
                t, keys = _vocab_table(ix.v_rt.values, lambda v: None if v == feed_index.NULL else v)
                hit = (t[ix.rt], keys)
            elif name == "education":
                t, keys = _vocab_table(ix.v_edu.values, lambda v: None if v == feed_index.NULL else v)
                hit = (t[ix.edu], keys)
            elif name == "arrangement":
                t, keys = _vocab_table(ix.v_arr.values, lambda v: v or None)
                hit = (t[ix.arr], keys)
            elif name == "yoe":
                hit = (self.yb.astype(np.int32), list(YOE_KEYS))
            elif name == "level":
                hit = (self.lvl.astype(np.int32), list(LEVELS))
            elif name == "company":
                hit = (ix.company.astype(np.int32), ix.v_company.values)
            elif name in ("sector", "industry", "funding_stage", "cap_band", "employee_band", "hq", "listed",
                          "home", "ticker"):
                t, keys = self.co_attr(name)
                hit = (t[ix.company], keys)
            else:
                raise ValueError(f"Unknown dimension {name!r}")
            self._d[name] = hit
            return hit

    def cat_rows(self, values) -> np.ndarray:
        """Bool mask of rows under any of the category paths, whole segments at any depth:
        "engineering/core_eng" holds its leaves, "engineering/core_eng/mechanical" only itself."""
        return _path_table(self.ix.v_cat.values, values)[self.ix.cat]

    def _state(self):
        """State id per role, from the location text and the country it was tagged with. Only the
        countries state_regions covers; everything else has no value and is counted as unplaced."""
        ix = self.ix
        sv = ix.v_scope.values
        in_scope = np.array([v in state_regions.PREFIX for v in sv] + [False])
        codes = np.full(self.n, -1, dtype=np.int32)
        keys, kidx = [], {}
        rows = np.flatnonzero(in_scope[ix.scope])
        if len(rows):
            S = len(sv) + 1
            u, inv = np.unique(ix.loc[rows].astype(np.int64) * S + ix.scope[rows], return_inverse=True)
            tbl = np.full(len(u), -1, dtype=np.int32)
            for i, k in enumerate(u):
                st = state_regions.state_of(ix.v_loc.values[int(k // S)], sv[int(k % S)])
                if st is not None:
                    tbl[i] = kidx.setdefault(st, len(kidx))
            keys = list(kidx)
            codes[rows] = tbl[inv]
        return codes, keys

    def key_index(self, name: str) -> dict:
        k = "idx:" + name
        with self._lock:
            hit = self._d.get(k)
            if hit is None:
                hit = self._d[k] = {v.lower(): i for i, v in enumerate(self.dim(name)[1])}
            return hit

    def codes_for(self, name: str, value: str) -> list:
        """The codes a filter value stands for. "portland" is every Portland, so a view saved before they were told apart, or a
        name typed without its state, keeps working; "portland (me)" is one of them."""
        idx = self.key_index(name)
        out = [idx[value]] if value in idx else []
        if name != "city" or value.endswith(")"):
            return out
        same = self._cities_by_name(idx)
        out += same.get(value, [])
        if out:
            return out
        plain = geo.town_key(value)             # "stockton-on-tees"
        return list(same.get(plain, ())) or ([idx[plain]] if plain in idx else [])

    def _cities_by_name(self, idx: dict) -> dict:
        """{"portland": the codes of "portland (me)", "portland (or)", ...}, kept with this index."""
        with self._lock:
            same = self._d.get("same:city")
        if same is None:
            same = {}
            for key, i in idx.items():
                if key.endswith(")") and " (" in key:
                    same.setdefault(key.rsplit(" (", 1)[0], []).append(i)
            with self._lock:
                self._d["same:city"] = same
        return same

    def skills(self):
        """(sk_rows, bounds): rows naming each skill, concatenated in skill-code order."""
        with self._lock:
            hit = self._d.get("skills")
            if hit is not None:
                return hit
            ix = self.ix
            V = len(ix.v_skill.values)
            codes = ix.skills_codes
            lens = np.diff(ix.skills_ptr)
            entry_row = np.repeat(np.arange(self.n, dtype=np.int32), lens)
            kind = np.uint16 if V < 65000 else np.int32
            order = np.argsort(codes.astype(kind), kind="stable")
            sk_rows = entry_row[order]
            bounds = np.concatenate(([0], np.cumsum(np.bincount(codes, minlength=V)))).astype(np.int64)
            hit = self._d["skills"] = (sk_rows, bounds)
            return hit

    def skill_rows(self, skill: str) -> np.ndarray:
        c = self.ix.v_skill.codes.get(skill.lower().strip())
        if c is None:
            return np.zeros(0, dtype=np.int32)
        sk_rows, b = self.skills()
        return sk_rows[b[c]:b[c + 1]]

    def title_rows(self, kw: str) -> np.ndarray:
        kw = kw.lower().strip()
        if len(kw) < 3:
            return np.zeros(0, dtype=np.int32)
        tt = self.ix.title_table_for([kw])
        return np.flatnonzero(tt[self.ix.title] > 0).astype(np.int32)

    def kw_rows(self, kw: str):
        """(rows via skill tag, rows via title, rows via stored description) over every row.
        The description route only knows keywords lm_jd.ensure has scanned; it is cached with
        the scan's timestamp so a late scan is picked up."""
        kw = kw.lower().strip()
        with self._lock:
            hit = self._kw.get(kw)
            jd_known = lm_jd.known(kw)
            if hit is None or (jd_known and not hit[3]):
                if len(self._kw) > 600:
                    self._kw.clear()
                hit = self._kw[kw] = (self.skill_rows(kw), self.title_rows(kw),
                                      lm_jd.rows_for(self, kw), jd_known)
            return hit[:3]

    def company_codes(self, name: str) -> list:
        """Raw company codes whose name equals `name`, case-insensitively."""
        with self._lock:
            m = self._d.get("co_lower")
            if m is None:
                m = {}
                for i, v in enumerate(self.ix.v_company.values):
                    m.setdefault(v.lower(), []).append(i)
                self._d["co_lower"] = m
            return m.get(name.strip().lower(), [])


_CTX = {"key": None, "ctx": None}
_CTX_LOCK = threading.Lock()


def get_ctx(ix, conn=None, now=None) -> Ctx:
    if ix is None:
        raise NotReady("index_not_ready")
    key = (id(ix), getattr(ix, "loaded_at", 0))
    with _CTX_LOCK:
        if _CTX["key"] != key:
            ents = load_entities(conn) if conn is not None else {}
            _CTX["ctx"], _CTX["key"] = Ctx(ix, ents, now), key
        ctx = _CTX["ctx"]
    if conn is not None and _ENT["rows"] is not None and ctx.ent is not _ENT["rows"]:
        ctx.set_entities(_ENT["rows"])
    return ctx


# ---------------------------------------------------------------------------------------
# Selection: the common filters
# ---------------------------------------------------------------------------------------
def _norm_values(dim: str, vals: list) -> list:
    out = []
    for v in vals:
        v = v.strip().lower()
        if dim == "country":
            v = COUNTRY_ALIASES.get(v, v)
        elif dim == "hq":
            v = COUNTRY_ALIASES.get(v, ISO_TO_SCOPE.get(v.upper(), v))
        elif dim == "state":
            v = state_regions.find(v) or v
        elif dim == "level" and v == "all":
            continue
        if v == "*":
            continue
        out.append(v)
    return out


class Sel:
    """A filtered set of live rows plus what was applied and what was ignored."""

    def __init__(self, ctx, mask, applied, ignored):
        self.ctx, self.mask, self.applied, self.ignored = ctx, mask, applied, ignored
        self.rows = np.flatnonzero(mask)
        self.total = int(len(self.rows))

    def env(self, **extra) -> dict:
        out = {"as_of": _iso(self.ctx.ix.loaded_at), "filters": self.applied}
        if self.ignored:
            out["ignored"] = self.ignored
        out["total"] = self.total
        out.update(extra)
        return out


def entity_codes(ctx, conn, key: str) -> list:
    """Company codes for an entity key (T:/P:/S:/I:/M:/E:/F:/C: via company_entities) or a bare
    employer name (case-insensitive exact match on the index's names)."""
    key = key.strip()
    if key[:2].upper() == "N:":          # an employer group from lm_search (several spellings)
        import lm_search
        return lm_search.codes_for_group(ctx, key[2:])
    if len(key) > 2 and key[1] == ":" and key[0].upper() in "TPSIMEFC":
        import intel
        names = intel.resolve_entity(conn, key)["companies"]
        out = []
        for nm in names:
            c = ctx.ix.v_company.codes.get(nm)
            if c is not None:
                out.append(c)
        return out
    return list(ctx.company_codes(key))


def _category_paths() -> set:
    """Every path in the taxonomy: a leaf no live role carries today is valid, not a typo."""
    if not _CAT_PATHS:
        import taxonomy
        _CAT_PATHS.update(taxonomy.CATEGORY_ORDER)
    return _CAT_PATHS


_CAT_PATHS: set = set()


def parse_filters(ctx, conn, query: dict, defaults: Optional[dict] = None, skip=()) -> Sel:
    applied, ignored = {}, {}
    excl = _q1(query, "exclude_aggregators", "1").lower() not in ("0", "false", "no")
    mask = ctx.live(excl)
    applied["exclude_aggregators"] = excl
    for dim in FILTER_DIMS:
        if dim in skip:
            continue
        raw = _list(query, dim)
        if not raw and defaults and defaults.get(dim):
            raw = list(defaults[dim])
        vals = _norm_values(dim, raw)
        if not vals:
            continue
        leaves = [v for v in vals if v.count("/") >= 2] if dim == "category" else []
        idx = ctx.key_index(dim)
        hit = [i for v in vals for i in ctx.codes_for(dim, v)]
        none = dim in UNKNOWN_DIMS and "unknown" in vals and "unknown" not in idx      # "no value on record"
        # A value of a fixed enum that no live row carries today is valid, not a typo: it
        # matches nothing rather than being reported as ignored.
        miss = [v for v in vals if not ctx.codes_for(dim, v) and v not in FIXED_VALUES.get(dim, ())
                and not (leaves and v in _category_paths()) and not (none and v == "unknown")]
        applied[dim] = vals
        if miss:
            ignored[dim] = miss
        codes, keys = ctx.dim(dim)
        ok = np.zeros(len(keys) + 1, dtype=bool)
        if hit:
            ok[hit] = True
        ok[-1] = none                    # rows without a value carry code -1
        # The dimension stops at two segments; a leaf (three) is matched on the stored path.
        mask &= ok[codes] | ctx.cat_rows(leaves) if leaves else ok[codes]
    regs, miss = region_param(query)
    if (regs or miss) and "region" not in skip:
        m = np.zeros(ctx.n, dtype=bool)
        for kind, key in regs:                 # any of these places; a role in two of them counts once
            hit = ctx.codes_for(kind, key)
            if hit:
                m |= np.isin(ctx.dim(kind)[0], hit)
            else:
                miss.append(f"{kind}:{key}")
        mask &= m
        applied["region"] = [f"{k}:{v}" for k, v in regs]
        if miss:
            ignored["region"] = miss
    sk = [s.lower() for s in _list(query, "skill")]
    if sk and "skill" not in skip:
        rows = [ctx.skill_rows(s) for s in sk]
        m = np.zeros(ctx.n, dtype=bool)
        for r in rows:
            m[r] = True
        mask &= m
        applied["skill"] = sk
        miss = [s for s, r in zip(sk, rows) if not len(r)]
        if miss:
            ignored["skill"] = miss
    ents = _list(query, "entity")
    if ents and "entity" not in skip:
        cods = []
        for e in ents:
            cods += entity_codes(ctx, conn, e)
        ok = np.zeros(ctx.C + 1, dtype=bool)
        ok[cods] = True
        mask &= ok[ctx.ix.company]
        applied["entity"] = ents
    return Sel(ctx, mask, applied, ignored)


# ---------------------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------------------
def agg(ctx, rows: np.ndarray, g: np.ndarray, K: int) -> dict:
    """Metrics per group. `g` are group codes for `rows` (negative = no group)."""
    ok = g >= 0
    if not ok.all():
        rows, g = rows[ok], g[ok]
    g = g.astype(np.int64)
    ix = ctx.ix
    lv = ctx.lvl[rows]
    v = ix.visa[rows]
    pair = np.unique(g * (ctx.C + 1) + ix.company[rows])
    return {
        "roles": np.bincount(g, minlength=K),
        "new": np.bincount(g, weights=ctx.newrow[rows], minlength=K),
        "entry": np.bincount(g, weights=(lv == 0), minlength=K),
        "exp": np.bincount(g, weights=(lv == 2), minlength=K),
        "yes": np.bincount(g, weights=(v == 1), minlength=K),
        "stated": np.bincount(g, weights=(v >= 0), minlength=K),
        "employers": np.bincount(pair // (ctx.C + 1), minlength=K),
    }


def metric_row(a: dict, i: int, total: int) -> dict:
    n = int(a["roles"][i])
    st = int(a["stated"][i])
    return {"roles": n, "share": _r(n / total) if total else 0.0, "new_30d": int(a["new"][i]),
            "entry_share": _r(a["entry"][i] / n) if n else None,
            "experienced_share": _r(a["exp"][i] / n) if n else None,
            "visa_yes_share": _r(a["yes"][i] / st) if st else None, "visa_stated": st,
            "employers": int(a["employers"][i])}


def top_counts(codes: np.ndarray, keys, k: int, minlength: Optional[int] = None) -> list:
    """[(key, count)] for the k most frequent non-negative codes."""
    codes = codes[codes >= 0]
    if not len(codes):
        return []
    cnt = np.bincount(codes, minlength=minlength or len(keys))
    if len(cnt) > 4 * k:
        part = np.argpartition(-cnt, k)[:k]
        idx = part[np.lexsort((part, -cnt[part]))]
    else:
        idx = np.argsort(-cnt, kind="stable")[:k]
    return [(keys[i], int(cnt[i])) for i in idx if cnt[i] > 0]


def csr_take(ctx, rows: np.ndarray):
    """(skill codes of the given rows concatenated, owner position of each)."""
    ptr, codes = ctx.ix.skills_ptr, ctx.ix.skills_codes
    lens = (ptr[rows + 1] - ptr[rows]).astype(np.int64)
    tot = int(lens.sum())
    if not tot:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    offs = np.concatenate(([0], np.cumsum(lens)[:-1]))
    pos = np.repeat(ptr[rows].astype(np.int64), lens) + (np.arange(tot) - np.repeat(offs, lens))
    return codes[pos].astype(np.int64), np.repeat(np.arange(len(rows)), lens)


def skill_stats(ctx, mask: np.ndarray) -> dict:
    """Per-skill roles / new / entry / experienced over every skill, for rows in `mask`."""
    sk_rows, b = ctx.skills()
    with ctx._lock:
        fl = ctx._d.get("skill_flags")
        if fl is None:
            lv = ctx.lvl[sk_rows]
            fl = ctx._d["skill_flags"] = (ctx.newrow[sk_rows], lv == 0, lv == 2)
    m = mask[sk_rows]
    return {"roles": _segsum(m, b), "new": _segsum(m & fl[0], b),
            "entry": _segsum(m & fl[1], b), "exp": _segsum(m & fl[2], b)}


# ---------------------------------------------------------------------------------------
# Same-store growth (company_daily, bounded), salary medians, both cached
# ---------------------------------------------------------------------------------------
_GROWTH: dict = {}
_GROWTH_LOCK = threading.Lock()
_GROWTH_MAX = 24                       # whole-company windows plus the slices people opened lately
SLICE_COLS = {"country": "by_country", "function": "by_function"}
# Filters that keep whole employers: they change which companies are listed, not which of their roles count.
COMPANY_DIMS = {"exclude_aggregators", "sector", "industry", "funding_stage", "listed", "hq", "cap_band",
                "employee_band", "entity"}


def growth_slice(applied: dict):
    """(dim, key) when the role filters are exactly one country or one function (the panel can
    measure that slice), False when they are anything else, None when there are none."""
    role = {k: v for k, v in applied.items() if k not in COMPANY_DIMS}
    if not role:
        return None
    if len(role) == 1:
        (dim, vals), = role.items()
        if dim in SLICE_COLS and len(vals) == 1:
            return dim, vals[0]
    return False


def growth_basis(applied: dict, beside_theme: bool = False, g: Optional[dict] = None) -> dict:
    """What the growth_* columns measure, for the header: `scope` is all_roles (no role filter),
    slice (one country or one function) or whole_company (role counts are filtered, growth is not)."""
    sl = growth_slice(applied)
    win = {"since": (g or {}).get("since"), "as_of": (g or {}).get("as_of")}       # the 30-day window compared
    if sl:
        return {"scope": "slice", "dim": sl[0], "key": sl[1], "label": label_of(*sl), **win}
    if sl is None and not beside_theme:
        return {"scope": "all_roles", "label": None, **win}
    return {"scope": "whole_company", "label": "whole company", **win}


def growth_map(conn, days: int, part=None) -> dict:
    """{company: (open roles then, now)} over `days`, for every role or for one (dim, key) slice."""
    ck = (days,) + (tuple(part) if part else ())
    with _GROWTH_LOCK:
        hit = _GROWTH.get(ck)
        if hit and time.time() - hit["at"] < GROWTH_TTL:
            return hit
        import intel
        with conn.cursor() as cur:
            cur.execute(intel.LATEST_OBSERVED_SQL)
            d1 = cur.fetchone()[0]
            d0 = None
            if d1:
                # The baseline must be a well-read day, by the same 40% rule as the latest day.
                # The panel's first week read a few hundred boards a day, so a 90-day change
                # taken from one of those days compared one board with itself and read -84%.
                cur.execute("""SELECT MAX(snapshot_date) FROM panel_coverage
                               WHERE snapshot_date <= %s::date - %s AND companies_observed >= 0.4 *
                                     (SELECT MAX(companies_observed) FROM panel_coverage WHERE snapshot_date > %s::date - 14);""",
                            (d1, days, d1))
                d0 = cur.fetchone()[0]
            rows, retag = [], []
            if d0:
                val = "{t}.open_roles"
                if part:
                    val = "COALESCE(({t}.%s ->> %%(key)s)::int, 0)" % SLICE_COLS[part[0]]
                args = {"d1": d1, "d0": d0, "key": part[1] if part else None}
                cur.execute(f"""SELECT a.company, {val.format(t="b")}, {val.format(t="a")} FROM company_daily a
                               JOIN company_daily b USING (company)
                               WHERE a.snapshot_date = %(d1)s AND b.snapshot_date = %(d0)s AND a.observed AND b.observed;""",
                            args)
                rows = cur.fetchall()
                if part:
                    rows = [r for r in rows if r[1] or r[2]]
                    # A slice can also jump because our tags changed on roles we already had: the
                    # same guard intel.series applies day by day (_TAG_STEP_SQL).
                    moved = [c for c, b, a in rows if abs(int(a) - int(b)) >= intel.TAG_STEP_MIN]
                    if moved:
                        cur.execute(f"""
                            WITH d AS (SELECT company, snapshot_date, open_roles AS tot, {val.format(t="c")} AS v,
                                              LAG(open_roles) OVER w AS ptot, LAG({val.format(t="c")}) OVER w AS pv
                                       FROM company_daily c
                                       WHERE company = ANY(%(cos)s) AND observed AND snapshot_date BETWEEN %(d0)s AND %(d1)s
                                       WINDOW w AS (PARTITION BY company ORDER BY snapshot_date))
                            SELECT DISTINCT company FROM d WHERE tot * 20 BETWEEN ptot * 19 AND ptot * 21
                               AND ABS(v - pv) >= {intel.TAG_STEP_MIN} AND ABS(v - pv) * 4 >= GREATEST(pv, 1);""",
                                    dict(args, cos=moved))
                        retag = [r[0] for r in cur.fetchall()]
        excl = set(intel._new_board_companies(conn, d0, d1)) if d0 else set()
        conn.commit()
        hit = {"at": time.time(), "map": {c: (int(b or 0), int(a or 0)) for c, b, a in rows}, "excl": excl | set(retag), "retag": set(retag),
               "as_of": d1.isoformat() if d1 else None, "since": d0.isoformat() if d0 else None, "days": days}
        _GROWTH.pop(ck, None)
        _GROWTH[ck] = hit
        while len(_GROWTH) > _GROWTH_MAX:
            _GROWTH.pop(next(iter(_GROWTH)))
        return hit


def well_read_since(conn) -> Optional[_dt.date]:
    """First panel day that read at least 40% of today's employers (the rule growth_map and the
    latest-day banner use). Earlier days are our coverage starting, not hiring. None without a DB."""
    if conn is None:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT MIN(snapshot_date) FROM panel_coverage WHERE companies_observed >= 0.4 *
                           (SELECT MAX(companies_observed) FROM panel_coverage WHERE snapshot_date > CURRENT_DATE - 14);""")
            d = cur.fetchone()[0]
        conn.commit()
        return d
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return None


def growth_for(g: dict, names, min_base: int = 10):
    """(fraction | None, flag | None) for the employer names, same-store, exclusions honoured."""
    if not g.get("since"):
        return None, g.get("flag") or "short_history"
    b = a = 0
    seen, flagged = False, None
    for nm in names:
        if nm in g["excl"]:
            flagged = "retagged" if nm in g.get("retag", ()) else "new_board"
            continue
        t = g["map"].get(nm)
        if t:
            b, a, seen = b + t[0], a + t[1], True
    if not seen:
        return None, flagged or "unobserved"
    if b < min_base:
        return None, "thin_base"
    return (a - b) / b, None


def hist_cap(query: dict) -> int:
    return _int(_q1(query, "_hist", "0"), 0, 0, 100000)


def growth_window(conn, query: dict, days: int = 30, applied: Optional[dict] = None) -> Optional[dict]:
    """The growth map for `days`: of the one country or function the filters name (`applied`,
    see growth_slice), else of whole companies. When the plan's history window is shorter than
    `days` the map is empty and flagged `plan_window`; None when the panel cannot be read."""
    cap = hist_cap(query)
    if cap and days > cap:
        return {"map": {}, "excl": set(), "as_of": None, "since": None, "days": days, "flag": "plan_window"}
    try:
        return growth_map(conn, days, growth_slice(applied or {}) or None)
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return None


_SALARY = {"at": 0.0, "data": None}


def salary_table(conn) -> dict:
    """{scope: [{currency, period, median, n}]} over live roles that state pay, 6 h cache."""
    if _SALARY["data"] is not None and time.time() - _SALARY["at"] < SALARY_TTL:
        return _SALARY["data"]
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT LOWER(location_scope), salary_currency, salary_period, COUNT(*),
                       percentile_cont(0.5) WITHIN GROUP
                           (ORDER BY (salary_min + COALESCE(salary_max, salary_min)) / 2.0)
                FROM jobs
                WHERE is_active AND NOT COALESCE(is_aggregator, FALSE) AND salary_min > 0
                  AND salary_currency IS NOT NULL AND salary_period IS NOT NULL AND location_scope IS NOT NULL
                GROUP BY 1, 2, 3 HAVING COUNT(*) >= 5;""")
            rows = cur.fetchall()
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return _SALARY["data"] or {}
    out: dict = {}
    for sc, cur_, per, n, med in rows:
        out.setdefault(sc, []).append({"currency": cur_, "period": per, "median": _r(med, 2), "n": int(n)})
    for v in out.values():
        v.sort(key=lambda x: -x["n"])
    _SALARY.update(at=time.time(), data=out)
    return out


# ---------------------------------------------------------------------------------------
# Weekly first-seen flow (SQL once per 12 h) and the Holt damped-trend forecast
# ---------------------------------------------------------------------------------------
_FLOW_LEVEL_SQL = """CASE WHEN LOWER(j.role_type) IN ('senior', 'lead_exec') THEN 'experienced'
        WHEN LOWER(j.role_type) IN ('internship', 'new_grad', 'junior') THEN 'entry'
        WHEN j.yoe_min >= 5 THEN 'experienced'
        WHEN j.yoe_min BETWEEN 0 AND 1 AND NOT COALESCE(j.title ~* %(senior)s, FALSE) THEN 'entry'
        ELSE 'mid' END"""
# Postings first seen by us in the window, minus aggregators and minus the first 7 days of each
# careers board (target_id): a board new to us is coverage, not hiring.
_FLOW_BASE = """
    FROM jobs j LEFT JOIN (SELECT target_id, MIN(scraped_at) AS m FROM jobs WHERE target_id IS NOT NULL
                           GROUP BY target_id) t ON t.target_id = j.target_id
    WHERE j.scraped_at >= %(start)s AND NOT COALESCE(j.is_aggregator, FALSE)
"""
_FLOW_KEEP = " AND (t.m IS NULL OR j.scraped_at >= t.m + interval '7 days')"


# The stored path cut to three segments (roles) and two (skills): lower-case, as the index holds it.
_FLOW_PATH_SQL = "COALESCE(array_to_string((string_to_array(LOWER(j.category_path), '/'))[1:3], '/'), '')"
_FLOW_CAT_SQL = "COALESCE(array_to_string((string_to_array(LOWER(j.category_path), '/'))[1:2], '/'), '')"


class Flow:
    """The weekly tables as numpy columns. `weeks` are Mondays, oldest first; the last one is the
    week in progress (never plotted or forecast)."""

    def __init__(self, weeks, main_rows, skill_rows, excluded=0, built_at=None):
        self.weeks = list(weeks)
        self.W = len(self.weeks)
        self.excluded = int(excluded)
        self.built_at = built_at or time.time()
        widx = {w: i for i, w in enumerate(self.weeks)}
        self.vocab = {k: [] for k in FLOW_DIMS}
        # compact typed arrays and dict lookups: with cities this table has hundreds of
        # thousands of rows and a city vocabulary in the thousands
        codes = {k: {} for k in self.vocab}
        cols = {k: array.array("i") for k in self.vocab}
        wk, n = array.array("h"), array.array("q")
        # A row may end with its city, its category path (three segments) and its state. The path is kept
        # whole beside the two-segment category, so a programme can be read at its own leaf.
        leaf, leaf_codes, self.leaves = array.array("i"), {}, []
        for w, sc, root, rt, edu, lvl, cnt, *rest in main_rows:
            if w not in widx:
                continue
            wk.append(widx[w])
            n.append(cnt)
            city, path, state = (list(rest) + ["", "", ""])[:3]
            path = path or ""
            j = leaf_codes.get(path)
            if j is None:
                j = leaf_codes[path] = len(self.leaves)
                self.leaves.append(path)
            leaf.append(j)
            for k, v in zip(self.vocab, (sc, root, rt, edu, lvl, city, "/".join(path.split("/")[:2]), state)):
                v = v or ""
                j = codes[k].get(v)
                if j is None:
                    j = codes[k][v] = len(self.vocab[k])
                    self.vocab[k].append(v)
                cols[k].append(j)
        self.wk = np.array(wk, dtype=np.int16)
        self.n = np.array(n, dtype=np.int64)
        self.cols = {k: np.array(v, dtype=np.int32) for k, v in cols.items()}
        self.leaf = np.array(leaf, dtype=np.int16)
        # Split by category this table has several times the rows it had by country and level alone, so it
        # is held in the narrowest types that fit (13 bytes a row).
        sv = {k: [] for k in ("country", "level", "skill", "category")}
        scode = {k: {} for k in sv}
        dst = {"country": array.array("h"), "level": array.array("b"), "skill": array.array("i"), "category": array.array("h")}
        swk, sn = array.array("b"), array.array("i")
        for w, sc, lvl, skill, cnt, *cat in skill_rows:
            if w not in widx:
                continue
            swk.append(widx[w])
            sn.append(int(cnt))
            for k, v in (("country", sc or ""), ("level", lvl or ""), ("skill", skill), ("category", cat[0] if cat and cat[0] else "")):
                j = scode[k].get(v)
                if j is None:
                    j = scode[k][v] = len(sv[k])
                    sv[k].append(v)
                dst[k].append(j)
        self.sv = sv
        self.skwk = np.array(swk, dtype=np.int8)
        self.skn = np.array(sn, dtype=np.int32)
        self.skcol = {k: np.array(v, dtype=v.typecode) for k, v in dst.items()}
        self._mat: dict = {}

    @property
    def complete(self) -> int:
        return self.W - 1

    @property
    def first_valid(self) -> int:
        """First week the corpus was really being read: the leading weeks before total first-seen
        volume reaches 10% of its recent median are our own coverage starting, not hiring, and
        would anchor any trend or forecast on a ramp we built. ponytail: a fixed 10% threshold;
        per-country starts if a country's coverage began much later than the corpus."""
        return self._start(np.bincount(self.wk, weights=self.n, minlength=self.W))

    def city_start(self, city: str) -> int:
        """The same rule on one city's own volume, never earlier than the corpus: boards that
        cover a city can have joined long after the index as a whole was being read."""
        m = self._mask({"city": {city}})
        return max(self.first_valid, self._start(np.bincount(self.wk[m], weights=self.n[m], minlength=self.W)))

    def region_start(self, regions) -> int:
        """city_start for any list of (kind, key) places taken together."""
        m = self.region_mask(regions)
        return max(self.first_valid, self._start(np.bincount(self.wk[m], weights=self.n[m], minlength=self.W)))

    def region_mask(self, regions) -> np.ndarray:
        """Rows in any of the (kind, key) places."""
        m = np.zeros(len(self.n), dtype=bool)
        for kind, key in regions:
            m |= self._mask({kind: {key}})
        return m

    def _start(self, weekly: np.ndarray) -> int:
        c = self.complete
        tot = weekly[:c]
        if c < 1:
            return 0
        ref = float(np.median(tot[max(0, c - 8):c]))
        if ref <= 0:
            return 0
        ok = np.nonzero(tot >= 0.1 * ref)[0]
        return int(ok[0]) if len(ok) else 0

    def _mask(self, filt: dict) -> np.ndarray:
        m = np.ones(len(self.n), dtype=bool)
        for dim, vals in filt.items():
            if dim == "category":
                m &= _path_table(self.leaves, vals)[self.leaf]
                continue
            if dim == "region":
                m &= self.region_mask(vals)
                continue
            voc = self.vocab[dim]
            ok = np.array([v in vals for v in voc] + [False])
            m &= ok[self.cols[dim]]
        return m

    def series(self, filt: dict, by: Optional[str] = None, keys=None, top: int = 6):
        """[(key, weekly counts over all W weeks)]."""
        m = self._mask(filt)
        if by is None:
            return [("total", np.bincount(self.wk[m], weights=self.n[m], minlength=self.W))]
        voc = self.vocab[by]
        col = self.cols[by][m]
        tot = np.bincount(col, weights=self.n[m], minlength=len(voc))
        order = [i for i in np.argsort(-tot, kind="stable") if tot[i] > 0 and voc[i] != ""]
        if keys:
            kl = {k.lower() for k in keys}
            order = [i for i in order if voc[i].lower() in kl]
        else:
            order = order[:top]
        out = []
        for i in order:
            mm = m & (self.cols[by] == i)
            out.append((voc[i], np.bincount(self.wk[mm], weights=self.n[mm], minlength=self.W)))
        return out

    def skill_matrix(self, countries=(), levels=(), categories=()):
        """(matrix S x W of weekly mentions, skill -> row) under a country / level / category filter. The
        table stops at two category segments, so a leaf reads its parent category."""
        categories = {"/".join(c.split("/")[:2]) for c in categories}
        key = (tuple(sorted(countries)), tuple(sorted(levels)), tuple(sorted(categories)))
        hit = self._mat.get(key)
        if hit is not None:
            return hit
        m = np.ones(len(self.skn), dtype=bool)
        for dim, vals in (("country", countries), ("level", levels)):
            if vals:
                ok = np.array([v in vals for v in self.sv[dim]] + [False])
                m &= ok[self.skcol[dim]]
        if categories:
            m &= _path_table(self.sv["category"], categories)[self.skcol["category"]]
        S = len(self.sv["skill"])
        flat = np.bincount(self.skcol["skill"][m].astype(np.int64) * self.W + self.skwk[m],
                           weights=self.skn[m], minlength=S * self.W)
        mat = flat.reshape(S, self.W)
        hit = (mat, {s: i for i, s in enumerate(self.sv["skill"])})
        if len(self._mat) > 20:
            self._mat.clear()
        self._mat[key] = hit
        return hit

    def growth_4w(self, vec) -> Optional[float]:
        """Last 4 complete weeks vs the 4 before, as a fraction; None on a thin base, or when the
        count more than quintuples: at that size the jump is our tagger starting to recognise
        the term (prod 2026-12-03: 'safe' +25,837%) or a coverage step, not hiring."""
        c = self.complete
        if c < 8:
            return None
        prev, last = float(np.sum(vec[c - 8:c - 4])), float(np.sum(vec[c - 4:c]))
        if prev < 10 or last > MAX_GROWTH_RATIO * prev:
            return None
        return (last - prev) / prev

    def growth_why(self, vec) -> Optional[str]:
        """Why growth_4w is None, in words for the page; None when it is a number."""
        c = self.complete
        if c < 8:
            return f"needs eight full weeks, we have {c}"
        if self.growth_4w(vec) is not None:
            return None
        return "under 10 roles in the four weeks before" if float(np.sum(vec[c - 8:c - 4])) < 10 else \
            "the count jumped more than fivefold, which is our reading changing, not hiring"


def flow_weeks(today: Optional[_dt.date] = None) -> list:
    t = today or _dt.datetime.now(_dt.timezone.utc).date()
    monday = t - _dt.timedelta(days=t.weekday())
    return [monday - _dt.timedelta(days=7 * (FLOW_WEEKS - i)) for i in range(FLOW_WEEKS + 1)]


def query_flow(conn) -> Flow:
    import feed_index as _fi
    weeks = flow_weeks()
    params = {"start": _dt.datetime.combine(weeks[0], _dt.time(), tzinfo=_dt.timezone.utc),
              "senior": _fi.SENIOR_TITLE_SQL_FALLBACK}
    lvl = _FLOW_LEVEL_SQL
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) " + _FLOW_BASE + " AND t.m IS NOT NULL AND j.scraped_at < t.m + interval '7 days';",
                    params)
        excluded = cur.fetchone()[0]
    # Grouped by raw location so cities resolve the same way as the live index (_city_key).
    # Streamed through a server-side cursor and folded to cities as it arrives: the raw
    # groups are many times the folded ones and must not all sit in memory.
    folded: dict = {}
    with conn.cursor(name=f"lm_flow_{int(time.time() * 1000)}") as cur:
        cur.itersize = 20000
        cur.execute(f"""
            SELECT (date_trunc('week', j.scraped_at AT TIME ZONE 'UTC'))::date, LOWER(COALESCE(j.location_scope, '')),
                   {_FLOW_PATH_SQL}, LOWER(COALESCE(j.role_type, '')),
                   LOWER(COALESCE(j.education_req, '')), {lvl}, LOWER(COALESCE(j.location, '')), COUNT(*)
            {_FLOW_BASE} {_FLOW_KEEP} GROUP BY 1, 2, 3, 4, 5, 6, 7;""", params)
        for w, sc, path, rt, edu, level, loc, cnt in cur:
            k = (w, sc, path, rt, edu, level, _city_key(loc) or "",
                 state_regions.state_of(loc, sc) or "")
            folded[k] = folded.get(k, 0) + cnt
    main = ((k[0], k[1], k[2].split("/", 1)[0], *k[3:6], cnt, k[6], k[2], k[7]) for k, cnt in folded.items())
    # Streamed too: by category this result is several times what it was by country and level alone.
    with conn.cursor(name=f"lm_flow_sk_{int(time.time() * 1000)}") as cur:
        cur.itersize = 50000
        cur.execute(f"""
            SELECT wk, sc, lv, skill, n, cat FROM (
              SELECT wk, sc, lv, skill, n, cat, SUM(n) OVER (PARTITION BY skill) AS tot FROM (
                SELECT (date_trunc('week', j.scraped_at AT TIME ZONE 'UTC'))::date AS wk,
                       LOWER(COALESCE(j.location_scope, '')) AS sc, {lvl} AS lv, LOWER(s) AS skill, COUNT(*) AS n,
                       {_FLOW_CAT_SQL} AS cat
                FROM jobs j LEFT JOIN (SELECT target_id, MIN(scraped_at) AS m FROM jobs
                                       WHERE target_id IS NOT NULL GROUP BY target_id) t ON t.target_id = j.target_id
                CROSS JOIN LATERAL unnest(COALESCE(j.tech_stack, ARRAY[]::text[])) AS s
                WHERE j.scraped_at >= %(start)s AND NOT COALESCE(j.is_aggregator, FALSE) {_FLOW_KEEP}
                GROUP BY 1, 2, 3, 4, 6) a) b
            WHERE tot >= {MIN_SKILL_MENTIONS};""", params)
        flow = Flow(weeks, main, cur, excluded)
    conn.commit()
    return flow


_FLOW = {"at": 0.0, "flow": None}
_FLOW_LOCK = threading.Lock()


def get_flow(conn, force: bool = False) -> Flow:
    with _FLOW_LOCK:
        if force or _FLOW["flow"] is None or time.time() - _FLOW["at"] > FLOW_TTL:
            try:
                _FLOW["flow"], _FLOW["at"] = query_flow(conn), time.time()
            except Exception:
                try:
                    conn.rollback()
                except Exception:
                    pass
                if _FLOW["flow"] is None:
                    raise
        return _FLOW["flow"]


def flow_or_none(conn) -> Optional[Flow]:
    try:
        return get_flow(conn)
    except Exception:
        return None


Z80 = 1.2815515655446004
MIN_FORECAST_WEEKS = 8
FORECAST_METHOD = ("Holt damped-trend exponential smoothing (additive trend, damped), "
                   "80% interval from one-step residuals")


def _holt_run(y, alpha, beta, phi):
    n = len(y)
    k = min(3, n - 1)
    lvl, tr = y[0], (y[k] - y[0]) / k
    sse = 0.0
    for t in range(1, n):
        pred = lvl + phi * tr
        e = y[t] - pred
        sse += e * e
        new = pred + alpha * e
        tr = phi * tr + alpha * beta * e
        lvl = new
    return sse, lvl, tr


def holt_damped(values, horizon: int):
    """Forecast dict, or (None, reason) when the history is too short."""
    y = np.asarray(values, dtype=float)
    nz = np.flatnonzero(y > 0)
    y = y[nz[0]:] if len(nz) else y[:0]
    if len(y) < MIN_FORECAST_WEEKS:
        return None, f"needs at least {MIN_FORECAST_WEEKS} weeks of history, have {len(y)}"
    best = None
    for alpha in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8):
        for beta in (0.05, 0.1, 0.2, 0.3, 0.5):
            for phi in (0.8, 0.9, 0.95, 0.98):
                sse, lvl, tr = _holt_run(y, alpha, beta, phi)
                if best is None or sse < best[0]:
                    best = (sse, alpha, beta, phi, lvl, tr)
    sse, alpha, beta, phi, lvl, tr = best
    n = len(y)
    sigma = math.sqrt(sse / max(1, (n - 1) - 3))
    point, lo, hi = [], [], []
    ph = 0.0
    acc = 0.0                     # sum of squared MA(infinity) weights c_j, j < h
    for h in range(1, horizon + 1):
        ph += phi ** h
        p = lvl + ph * tr
        sd = sigma * math.sqrt(1.0 + acc)
        point.append(max(0.0, p))
        lo.append(max(0.0, p - Z80 * sd))
        hi.append(max(0.0, p + Z80 * sd))
        pj = sum(phi ** i for i in range(1, h + 1))
        acc += (alpha * (1 + beta * pj)) ** 2
    return {"method": FORECAST_METHOD, "point": [_r(x, 1) for x in point], "lo": [_r(x, 1) for x in lo],
            "hi": [_r(x, 1) for x in hi], "interval": 0.8,
            "params": {"alpha": alpha, "beta": beta, "phi": phi}, "history_weeks": int(n),
            "rmse": _r(math.sqrt(sse / max(1, n - 1)), 1)}, None


# ---------------------------------------------------------------------------------------
# Shared builders
# ---------------------------------------------------------------------------------------
METHOD_ROLES = ("Counts live roles in our index (aggregators excluded). new_30d is first seen by us in the "
                "last 30 days, not posted-on, and leaves out an employer's first week in our index.")


def by_group(rows: np.ndarray, g: np.ndarray, K: int):
    """(rows sorted by group, bounds) so a group's rows are rows_sorted[b[k]:b[k+1]]."""
    order = np.argsort(g, kind="stable")
    cnt = np.bincount(g[g >= 0], minlength=K)
    ok = g[order] >= 0
    start = int((~ok).sum())
    b = np.concatenate(([0], np.cumsum(cnt))) + start
    return rows[order], b


def metrics_for_rows(ctx, rows: np.ndarray, total: int) -> dict:
    if not len(rows):
        return {"roles": 0, "share": 0.0, "new_30d": 0, "entry_share": None, "experienced_share": None,
                "visa_yes_share": None, "visa_stated": 0, "employers": 0}
    ix = ctx.ix
    lv = ctx.lvl[rows]
    v = ix.visa[rows]
    seen = np.zeros(ctx.C + 1, dtype=bool)
    seen[ix.company[rows]] = True
    a = {"roles": [len(rows)], "new": [int(ctx.newrow[rows].sum())], "entry": [int((lv == 0).sum())],
         "exp": [int((lv == 2).sum())], "yes": [int((v == 1).sum())], "stated": [int((v >= 0).sum())],
         "employers": [int(seen.sum())]}
    return metric_row(a, 0, total)


# What a figure rests on, as a word. effective_employers = 1 / sum(share^2): one employer with 97 of
# 100 roles is about one independent source however many roles it posts. A grade needs all three.
GRADES = (("good", 300, 50, 15.0), ("usable", 100, 20, 8.0))      # (grade, roles, employers, effective employers)
MIN_THIN_ROLES = 30


def grade_of(roles: int, employers: int, effective: float) -> str:
    """good and usable: shares and changes may be shown. thin (more than 30 roles): counts and lists
    only. too_few: the postings themselves and nothing summed over them."""
    for g, r, e, x in GRADES:
        if roles >= r and employers >= e and effective >= x:
            return g
    return "thin" if roles > MIN_THIN_ROLES else "too_few"


def base_of(ctx, rows: np.ndarray) -> dict:
    """The base of every figure computed over `rows`: how many roles, from how many employers, how much
    hangs on the largest one, and the grade. One rule for every audience, the API and the exports."""
    n = len(rows)
    cnt = np.bincount(ctx.ix.company[rows], minlength=ctx.C + 1) if n else np.zeros(1, dtype=np.int64)
    share = cnt[cnt > 0] / n if n else np.zeros(0)
    eff = float(1.0 / np.sum(share ** 2)) if n else 0.0
    top = int(cnt.argmax()) if n else -1
    sect = ctx.dim("sector")[0][rows] if n else np.zeros(0)
    g = grade_of(n, int(len(share)), eff)
    return {"roles": int(n), "employers": int(len(share)), "effective_employers": _r(eff, 1), "grade": g,
            "shares_ok": g in ("good", "usable"),
            "top_employer": {"company": ctx.ix.v_company.values[top], "roles": int(cnt[top]), "share": _r(cnt[top] / n)} if n else None,
            "top10_share": _r(np.sort(share)[::-1][:10].sum()) if n else None,
            "sector_known_share": _r((sect >= 0).sum() / n) if n else None}


def split_counts(codes: np.ndarray, keys, total: int, limit: int, dim: str) -> dict:
    """The largest groups, the rest as one figure and the roles in no group: together they are all of
    `total`, so the shares add up to 100%."""
    top = top_counts(codes, keys, limit)
    none = int((codes < 0).sum())
    rest = int(total - none - sum(n for _, n in top))
    groups = int((np.bincount(codes[codes >= 0], minlength=1) > 0).sum()) if total > none else 0
    sh = lambda n: _r(n / total) if total else None
    return {"rows": [{"key": k, "label": label_of(dim, k), "roles": n, "share": sh(n)} for k, n in top],
            "rest": {"groups": max(0, groups - len(top)), "roles": rest, "share": sh(rest)},
            "unclassified": {"roles": none, "share": sh(none)}}


def _attr(ctx, name: str, c: int):
    t, keys = ctx.co_attr(name)
    j = int(t[c]) if c < len(t) else -1
    return keys[j] if j >= 0 else None


def hq_obj(ctx, c):
    v = _attr(ctx, "hq", c)
    return {"value": v, "basis": "sourced"}


def home_obj(ctx, c):
    return {"value": _attr(ctx, "home", c), "basis": "inferred_from_postings"}


def employer_row(ctx, rows_c: np.ndarray, c: int, g30=None, min_base: int = 10) -> dict:
    ix = ctx.ix
    name = ix.v_company.values[c]
    lv = ctx.lvl[rows_c]
    fc, fk = ctx.dim("function")
    cc, ck = ctx.dim("city")
    row = {"company": name, "roles": int(len(rows_c)), "new_30d": int(ctx.newrow[rows_c].sum()),
           "entry_roles": int((lv == 0).sum()), "experienced_roles": int((lv == 2).sum()),
           "functions": [{"key": k, "roles": n} for k, n in top_counts(fc[rows_c], fk, 3)],
           "cities": [{"key": k, "roles": n} for k, n in top_counts(cc[rows_c], ck, 3)],
           "sector": _attr(ctx, "sector", c), "industry": _attr(ctx, "industry", c),
           "ticker": _attr(ctx, "ticker", c), "listed": _attr(ctx, "listed", c),
           "funding_stage": _attr(ctx, "funding_stage", c), "cap_band": _attr(ctx, "cap_band", c),
           "employee_band": _attr(ctx, "employee_band", c), "hq": hq_obj(ctx, c), "home": home_obj(ctx, c)}
    if g30 is not None:
        gr, fl = growth_for(g30, [name], min_base)
        row["growth_30d"], row["growth_flag"] = _r(gr), fl
    return row


def company_rows(ctx, sel: Sel):
    """(rows sorted by company, bounds) over the selection, aggregators out."""
    rows = sel.rows[ctx.noagg[sel.rows]]
    return by_group(rows, ctx.ix.company[rows].astype(np.int64), ctx.C + 1)


def co_roles(ctx) -> np.ndarray:
    with ctx._lock:
        hit = ctx._d.get("co_roles")
        if hit is None:
            live = np.flatnonzero(ctx.live())
            hit = ctx._d["co_roles"] = np.bincount(ctx.ix.company[live], minlength=ctx.C + 1)
        return hit


def employer_groups(ctx):
    """(group index per company code or -1, group records): the picker's employer groups
    (lm_search), so one employer with several spellings is one row and one portfolio entry."""
    import lm_search
    recs = lm_search.companies(ctx)["index"].recs
    with ctx._lock:
        hit = ctx._d.get("groups")
        if hit is None or hit[1] is not recs:
            gid = np.full(ctx.C + 1, -1, dtype=np.int64)
            for i, r in enumerate(recs):
                gid[r["codes"]] = i
            hit = ctx._d["groups"] = (gid, recs)
        return hit


def new_board_codes(ctx, conn, days: int) -> set:
    """Company codes whose roles jumped because we started reading a new board for them in the
    window (intel's new_board / coverage_step rule). Their 'first' roles are our coverage, so an
    employer whose new board we just started reading must never show as a new entrant."""
    if conn is None:
        return set()
    names = set()
    for d in sorted({days, 30}):
        g = growth_window(conn, {}, d)
        names |= set((g or {}).get("excl") or ())
    if not names:
        return set()
    vals = ctx.ix.v_company.values
    return {i for i, n in enumerate(vals) if n in names}


def region_entrants(ctx, conn, here: np.ndarray, rows: np.ndarray, days: int = 90) -> list:
    """entrants() of the region (`here`: all its roles) that have a role in the filtered `rows`,
    counted there. An employer that has been here for years is not new because it now has a
    first role inside the filter."""
    cnt = np.bincount(ctx.ix.company[rows], minlength=ctx.C + 1)
    out = [(c, int(cnt[c]), f) for c, _n, f in entrants(ctx, here, days, new_board_codes(ctx, conn, days)) if cnt[c]]
    return sorted(out, key=lambda t: -t[1])


def entrants(ctx, rows: np.ndarray, days: int = 90, exclude: Optional[set] = None) -> list:
    """[(company code, roles in `rows`, first seen ts)] for employers first appearing in `rows`
    within `days` that were in the index before (a brand-new employer is a new board), leaving
    out `exclude` (new_board_codes: an existing employer whose new board we just started reading)."""
    if not len(rows):
        return []
    co = ctx.ix.company[rows].astype(np.int64)
    sc = ctx.ix.scraped[rows].astype(np.int64)
    order = np.argsort(co, kind="stable")
    cs, ss = co[order], sc[order]
    starts = np.flatnonzero(np.concatenate(([True], cs[1:] != cs[:-1])))
    first = np.minimum.reduceat(ss, starts)
    cnt = np.diff(np.concatenate((starts, [len(cs)])))
    comp = cs[starts]
    ok = (first >= ctx.now - days * 86400) & (ctx.cofirst[comp] <= ctx.now - (days + GRACE_DAYS) * 86400)
    out = [(int(c), int(n), int(f)) for c, n, f in zip(comp[ok], cnt[ok], first[ok]) if not exclude or int(c) not in exclude]
    out.sort(key=lambda t: -t[1])
    return out


REGION_KINDS = ("country", "state", "city")
GEO_PARAMS = REGION_KINDS + ("region",)            # every parameter that says where


def _region_list(items, ctx=None) -> list:
    out = []
    for it in items:
        kind, _, key = it.partition(":")
        kind, key = kind.strip().lower(), key.strip().lower()
        if kind not in REGION_KINDS or not key:
            raise ValueError(f"Region {it!r} must look like country:india, state:in-ka or city:bengaluru.")
        out.append((kind, _norm_values(kind, [key])[0] if key != "*" else key))
    return list(dict.fromkeys(out))


def region_param(query: dict) -> tuple:
    """(places in region=, values that are not places). Like every other filter, a value we cannot
    read matches nothing and is reported, never dropped in silence."""
    regs, bad = [], []
    for it in _list(query, "region"):
        try:
            regs += _region_list([it])
        except ValueError:
            bad.append(it)
    return list(dict.fromkeys(regs)), bad


def region_query(query: dict, regions) -> dict:
    """The query with its place replaced by the given (kind, key) regions."""
    q = {k: v for k, v in query.items() if k not in GEO_PARAMS}
    if "region" in query and len(regions) > 1:
        q["region"] = [",".join(f"{kd}:{k}" for kd, k in regions)]
        return q
    for kind in REGION_KINDS:
        vals = [k for kd, k in regions if kd == kind]
        if vals:
            q[kind] = [",".join(vals)]
    return q


def region_obj(regions) -> dict:
    if len(regions) == 1:
        kind, key = regions[0]
        return {"id": f"{kind}:{key}", "kind": kind, "key": key, "label": label_of(kind, key)}
    return {"id": ",".join(f"{k}:{v}" for k, v in regions), "kind": "combined",
            "key": ",".join(v for _, v in regions), "label": " + ".join(label_of(k, v) for k, v in regions)}


def region_countries(ctx, regions, rows: np.ndarray) -> set:
    """The countries a region is in, for "foreign" and for peers: named, or its states' country, or
    where most of a city's roles are."""
    out = {k for kd, k in regions if kd == "country"} | {state_regions.country_of(k) for kd, k in regions if kd == "state"}
    out.discard(None)
    if not out and len(rows):
        cc, ck = ctx.dim("country")
        top = top_counts(cc[rows], ck, 1)
        out = {top[0][0]} if top else set()
    return out


GEO_KEYS = GEO_PARAMS + ("exclude_aggregators",)


def region_rows(ctx, conn, query: dict) -> np.ndarray:
    """Every live employer role in the query's region, whatever other filters are on. "Is this
    employer here?" is asked of these rows: judged on the filtered ones, an employer with forty
    junior roles was listed as absent as soon as Level = Experienced was set."""
    q = {k: v for k, v in query.items() if k in GEO_KEYS}
    sel = parse_filters(ctx, conn, q)
    return sel.rows[ctx.noagg[sel.rows]]


def regions_from_query(query: dict) -> list:
    if _list(query, "region"):
        return region_param(query)[0]
    return [(kind, v) for kind in REGION_KINDS for v in _norm_values(kind, _list(query, kind))]


def theme_keywords(items: list) -> list:
    """Keywords from a `kw` list: preset ids expand to their keywords."""
    out = []
    for it in items:
        k = it.strip().lower()
        if k in CONCEPT_BY_ID:
            out += CONCEPT_BY_ID[k][3]
        elif k:
            out.append(k)
    seen, res = set(), []
    for k in out:
        if k not in seen:
            seen.add(k)
            res.append(k)
    return res[:60]


def theme_mask(ctx, kws: list):
    """(bool mask over rows, [{keyword, via, rows}]). A keyword matches a role through its skill
    tags, a whole word/phrase in its title, or (for the postings whose description we stored,
    see lm_jd) a whole word/phrase in the description."""
    live = ctx.live()
    m = np.zeros(ctx.n, dtype=bool)
    info = []
    for kw in kws:
        rs, rt, rj = ctx.kw_rows(kw)
        routes = [n for n, r in (("skill", rs), ("title", rt), ("description", rj)) if int(live[r].sum())]
        via = "+".join(routes) if routes else "none"
        m[rs] = True
        m[rt] = True
        m[rj] = True
        info.append({"keyword": kw, "via": via, "_rs": rs, "_rt": rt, "_rj": rj})
    return m, info


def kw_info(info: list, mask: np.ndarray) -> list:
    out = []
    scratch = np.zeros(len(mask), dtype=bool)
    for i in info:
        a = i["_rs"][mask[i["_rs"]]]
        b = i["_rt"][mask[i["_rt"]]]
        c = i["_rj"][mask[i["_rj"]]]
        scratch[a] = True
        nb = int((~scratch[b]).sum())
        scratch[b] = True
        nc = int((~scratch[c]).sum())
        scratch[a] = False
        scratch[b] = False
        out.append({"keyword": i["keyword"], "roles": int(len(a) + nb + nc), "via": i["via"],
                    "by_route": {"skill": int(len(a)), "title": int(len(b)), "description": int(len(c))}})
    return out


def _flow_filters(query: dict, applied: dict) -> tuple:
    countries = [v for v in applied.get("country", [])]
    levels = [v for v in applied.get("level", [])]
    return countries, levels


def growth_fn(ctx, conn, sel: Sel):
    """skill -> growth_4w from the weekly table, or None when the filters cannot be split there."""
    flow = flow_or_none(conn)
    field = [d for d in ("function", "category") if sel.applied.get(d)]
    # A function is the prefix of its categories. A leaf is finer than the weekly skill table, so it has no figure.
    if (flow is None or set(sel.applied) - {"exclude_aggregators", "country", "level", "function", "category"} or len(field) > 1
            or any(c.count("/") >= 2 for c in sel.applied.get("category", ()))):
        return lambda s: None
    countries, levels = _flow_filters({}, sel.applied)
    mat, idx = flow.skill_matrix(countries, levels, sel.applied[field[0]] if field else ())

    def g(skill):
        i = idx.get(skill)
        return _r(flow.growth_4w(mat[i])) if i is not None else None
    return g


def skill_row(ctx, sel: Sel, code: int, growth) -> dict:
    sk_rows, b = ctx.skills()
    rows = sk_rows[b[code]:b[code + 1]]
    rows = rows[sel.mask[rows]]
    name = ctx.ix.v_skill.values[code]
    m = metrics_for_rows(ctx, rows, sel.total)
    co = ctx.ix.company[rows]
    top = top_counts(co, ctx.ix.v_company.values, 3, ctx.C + 1) if len(rows) else []
    return {"skill": name, **m, "growth_4w": growth(name), "top_companies": [{"company": k, "roles": n} for k, n in top]}


def has_skill(ctx) -> np.ndarray:
    with ctx._lock:
        hit = ctx._d.get("has_skill")
        if hit is None:
            hit = ctx._d["has_skill"] = np.diff(ctx.ix.skills_ptr) > 0
        return hit


# ---------------------------------------------------------------------------------------
# lm_meta
# ---------------------------------------------------------------------------------------
def lm_meta(ctx, conn, query):
    rows = np.flatnonzero(ctx.live())
    dims = {}
    for dim, cap in (("country", None), ("state", None), ("city", 2500), ("function", None), ("category", None),
                     ("seniority", None), ("education", None), ("yoe", None), ("level", None),
                     ("arrangement", None), ("sector", None), ("industry", 400), ("funding_stage", None),
                     ("listed", None), ("hq", None), ("cap_band", None), ("employee_band", None)):
        codes, keys = ctx.dim(dim)
        c = codes[rows]
        cnt = np.bincount(c[c >= 0], minlength=len(keys))
        order = [i for i in np.argsort(-cnt, kind="stable") if cnt[i] > 0][:cap]
        dims[dim] = [{"key": keys[i], "label": label_of(dim, keys[i]), "roles": int(cnt[i])} for i in order]
    # How much of the index has no sector on record: most unlisted employers. A sector filter drops them.
    nosec = rows[ctx.dim("sector")[0][rows] < 0]
    unknown = {"sector": {"roles": int(len(nosec)), "companies": int(len(np.unique(ctx.ix.company[nosec])))}}
    # the country each listed city mostly sits in
    cc, ck = ctx.dim("city")
    sc, sk = ctx.dim("country")
    ok = (cc[rows] >= 0) & (sc[rows] >= 0)
    if ok.any():
        S = len(sk) + 1
        u, n = np.unique(cc[rows][ok].astype(np.int64) * S + sc[rows][ok], return_counts=True)
        best = {}
        for k, cnt in zip(u, n):
            city, country = int(k // S), int(k % S)
            if city not in best or cnt > best[city][1]:
                best[city] = (country, cnt)
        for r in dims["city"]:
            i = ctx.key_index("city").get(r["key"])
            r["country"] = sk[best[i][0]] if i in best else None
    for r in dims["state"]:
        r["country"] = state_regions.country_of(r["key"])
    st = skill_stats(ctx, ctx.live())
    order = [i for i in np.argsort(-st["roles"], kind="stable")[:300] if st["roles"][i] > 0]
    sv = ctx.ix.v_skill.values
    dims["skill"] = [{"key": sv[i], "label": label_of("skill", sv[i]), "roles": int(st["roles"][i])} for i in order]
    fl = _FLOW["flow"]
    return {"as_of": _iso(ctx.ix.loaded_at), "roles": int(len(rows)),
            "roles_incl_aggregators": int(ctx.ix.alive.sum()), "dims": dims, "unknown": unknown,
            "concepts": [{"id": i, "name": n, "group": g, "keywords": k} for i, n, g, k in CONCEPTS],
            "programmes": [{"id": i, "name": n, "functions": f, "skills": s} for i, n, f, s in PROGRAMMES],
            "personas": PERSONA_TABS, "limits": LIMITS,
            "flow": ({"first_week": fl.weeks[0].isoformat(), "last_week": fl.weeks[fl.complete - 1].isoformat(),
                      "built_at": _iso(fl.built_at)} if fl else None),
            "method": "Counts of live roles by dimension; a role has at most one value per dimension except skills."}


# ---------------------------------------------------------------------------------------
# lm_breakdown
# ---------------------------------------------------------------------------------------
def lm_breakdown(ctx, conn, query):
    sel = parse_filters(ctx, conn, query)
    by = [d.lower() for d in _list(query, "by")][:2] or ["function"]
    for d in by:
        if d not in BREAKDOWN_DIMS:
            raise ValueError(f"Unknown dimension {d!r}. Use one of: {', '.join(BREAKDOWN_DIMS)}.")
    limit = _int(_q1(query, "limit"), 25, 1, 200)
    total = sel.total
    method = METHOD_ROLES
    if by == ["skill"]:
        st = skill_stats(ctx, sel.mask)
        order = [i for i in np.argsort(-st["roles"], kind="stable")[:limit] if st["roles"][i] > 0]
        g = growth_fn(ctx, conn, sel)
        rows = [{"key": r["skill"], "label": label_of("skill", r["skill"]),
                 **{k: v for k, v in r.items() if k not in ("skill", "growth_4w", "top_companies")}}
                for r in (skill_row(ctx, sel, i, g) for i in order)]
        return sel.env(by=by, rows=rows, method=method + " A role counts under each skill it names, so shares add up above 1.")
    if "skill" in by:
        raise ValueError("skill can only be used on its own in by=.")
    if len(by) == 1:
        codes, keys = ctx.dim(by[0])
        g = codes[sel.rows]
        K = len(keys)
        a = agg(ctx, sel.rows, g, K)
        order = [i for i in np.argsort(-a["roles"], kind="stable") if a["roles"][i] > 0]
        rows = [{"key": keys[i], "label": label_of(by[0], keys[i]), **metric_row(a, i, total)} for i in order[:limit]]
        rest = order[limit:]
        return sel.env(by=by, rows=rows,
                       other={"roles": int(sum(a["roles"][i] for i in rest)), "groups": len(rest)},
                       unclassified={"roles": int((g < 0).sum())}, method=method)
    (da, db) = by
    ca, ka = ctx.dim(da)
    cb, kb = ctx.dim(db)
    ga, gb = ca[sel.rows], cb[sel.rows]
    ta = np.bincount(ga[ga >= 0], minlength=len(ka))
    tb = np.bincount(gb[gb >= 0], minlength=len(kb))
    top_a = [i for i in np.argsort(-ta, kind="stable")[:limit] if ta[i] > 0]
    top_b = [i for i in np.argsort(-tb, kind="stable")[:limit] if tb[i] > 0]
    ra = np.full(len(ka) + 1, -1, dtype=np.int64)
    ra[top_a] = np.arange(len(top_a))
    rb = np.full(len(kb) + 1, -1, dtype=np.int64)
    rb[top_b] = np.arange(len(top_b))
    xa, xb = ra[ga], rb[gb]
    g = np.where((xa >= 0) & (xb >= 0), xa * max(1, len(top_b)) + xb, -1)
    K = max(1, len(top_a) * len(top_b))
    a = agg(ctx, sel.rows, g, K)
    rows = []
    for i in np.argsort(-a["roles"], kind="stable"):
        if a["roles"][i] <= 0:
            break
        ia, ib = divmod(int(i), max(1, len(top_b)))
        rows.append({"keys": [ka[top_a[ia]], kb[top_b[ib]]], **metric_row(a, int(i), total)})
    return sel.env(by=by, rows=rows, method=method,
                   keys_a=[{"key": ka[i], "label": label_of(da, ka[i]), "roles": int(ta[i])} for i in top_a],
                   keys_b=[{"key": kb[i], "label": label_of(db, kb[i]), "roles": int(tb[i])} for i in top_b])


# ---------------------------------------------------------------------------------------
# lm_skills, lm_concepts (lm_curriculum is in labour_market_edu.py)
# ---------------------------------------------------------------------------------------
GROWTH_BASIS = "weekly first-seen mentions, last 4 complete weeks vs the 4 before"


def lm_skills(ctx, conn, query):
    sel = parse_filters(ctx, conn, query)
    limit = _int(_q1(query, "limit"), 40, 1, 200)
    min_roles = _int(_q1(query, "min_roles"), 5, 1, 100000)
    st = skill_stats(ctx, sel.mask)
    g = growth_fn(ctx, conn, sel)
    sv = ctx.ix.v_skill.values
    focus = _q1(query, "focus").lower()
    fcode = ctx.ix.v_skill.codes.get(focus) if focus else None
    order = [i for i in np.argsort(-st["roles"], kind="stable") if st["roles"][i] >= min_roles and i != fcode][:limit]
    if fcode is not None:
        order = order[:max(0, limit - 1)]
    out = [skill_row(ctx, sel, i, g) for i in order]
    cooccur = None
    ignored = dict(sel.ignored)
    if focus and fcode is None:
        ignored["focus"] = [focus]
    if fcode is not None:
        rows_f = ctx.skill_rows(focus)
        rows_f = rows_f[sel.mask[rows_f]]
        out.insert(0, skill_row(ctx, sel, fcode, g))
        codes, _ = csr_take(ctx, rows_f)
        cnt = np.bincount(codes, minlength=len(sv)) if len(codes) else np.zeros(len(sv), dtype=np.int64)
        cooccur = []
        for i in np.argsort(-cnt, kind="stable")[:60]:
            if i == fcode or cnt[i] < min(5, min_roles) or not st["roles"][i]:
                continue
            lift = (cnt[i] / len(rows_f)) / (st["roles"][i] / sel.total) if len(rows_f) and sel.total else None
            cooccur.append({"skill": sv[i], "co_roles": int(cnt[i]), "lift": _r(lift, 2)})
            if len(cooccur) >= 25:
                break
    scope = labour_market_gov.mark_growth(ctx, conn, sel, out)
    res = sel.env(roles_with_skills=int(has_skill(ctx)[sel.rows].sum()), growth_basis=GROWTH_BASIS, growth_scope=scope, skills=out,
                  method=METHOD_ROLES + " share = roles naming the skill / filtered roles.")
    if cooccur is not None:
        res["cooccur"] = cooccur
    if ignored:
        res["ignored"] = ignored
    return res


def parse_concepts(items: list) -> list:
    """[(id|None, name, keywords, preset)] from `c` values: `Name:kw|kw`, preset ids, or both."""
    out = []
    parts = []
    for it in items:
        parts += [p.strip() for p in str(it).split(";") if p.strip()]
    if not parts:
        return [(i, n, list(k), True) for i, n, _g, k in CONCEPTS]
    for p in parts[:LIMITS["concepts"]]:
        if p.lower().startswith("area:"):          # a taxonomy skill area as a (broader) concept
            import taxonomy
            aid = p[5:].strip().lower()
            hit = next((a for a in taxonomy.SKILL_AREAS if a[0] == aid), None)
            if not hit:
                raise ValueError(f"Unknown skill area {aid!r}.")
            out.append((p.lower(), hit[1], [x.lower() for x in hit[2]][:LIMITS["keywords_per_concept"] * 3], True))
        elif ":" in p:
            name, _, kws = p.partition(":")
            kw = [k.strip().lower() for k in kws.split("|") if k.strip()][:LIMITS["keywords_per_concept"]]
            if not name.strip() or not kw:
                raise ValueError(f"Concept {p!r} needs a name and keywords: Name:kw1|kw2.")
            out.append((None, name.strip()[:60], kw, False))
        else:
            pid = p.lower().replace(" ", "_")
            hit = CONCEPT_BY_ID.get(pid) or next((c for c in CONCEPTS if c[1].lower() == p.lower()), None)
            if not hit:
                raise ValueError(f"Unknown concept {p!r}. Presets: {', '.join(CONCEPT_BY_ID)}.")
            out.append((hit[0], hit[1], list(hit[3]), True))
    return out


def live_weekly(ctx, rows: np.ndarray, weeks: int = FLOW_WEEKS, grace: bool = True):
    """([week start dates], counts) of `rows` by the week we first saw them, newest complete week
    last. Roles first seen inside the first 7 days of their employer's board are left out (a board
    new to us is coverage, not hiring). Built from live roles only: a role that has closed is not
    here, so older weeks are understated; it is the shape of what is open today, not a hiring
    history. Used where the weekly skill table cannot answer (a keyword with no skill tag)."""
    ix = ctx.ix
    wk_days = 7
    today = _dt.datetime.fromtimestamp(ctx.now, tz=_dt.timezone.utc).date()
    monday = today - _dt.timedelta(days=today.weekday())
    starts = [monday - _dt.timedelta(days=7 * (weeks - i)) for i in range(weeks)]      # complete weeks only
    t0 = _dt.datetime.combine(starts[0], _dt.time(), tzinfo=_dt.timezone.utc).timestamp()
    if len(rows):
        scr = ix.scraped[rows].astype(np.int64)
        ok = (scr >= t0) & (scr < _dt.datetime.combine(monday, _dt.time(), tzinfo=_dt.timezone.utc).timestamp())             & ((scr >= ctx.cofirst[ix.company[rows]] + GRACE_DAYS * 86400) if grace else True)
        idx = ((scr[ok] - int(t0)) // (wk_days * 86400)).astype(np.int64)
        vals = np.bincount(idx, minlength=weeks)[:weeks]
    else:
        vals = np.zeros(weeks, dtype=np.int64)
    return [d.isoformat() for d in starts], [int(v) for v in vals]


def weekly_from_panel(rows, board_days: dict, since: _dt.date, today: _dt.date) -> dict:
    """{weeks, values, closed} per complete week from company_daily rows (company, date,
    open_roles, opened, closed, observed), oldest first.

    `values` counts every role first seen that week, closed since or not. Left out: the day one of
    the company's boards first produced postings (`board_days`: {company: {dates}}) and the seven
    days after it, and an overnight step our reader caused (intel's STEP rule). A week in which
    fewer than half of the company-days were read is None, a gap, never a zero; no week starts
    before `since`, the first well-read day."""
    import intel
    first = since + _dt.timedelta(days=-since.weekday() % 7)
    last = today - _dt.timedelta(days=today.weekday() + 7)            # Monday of the last complete week
    n = max(0, (last - first).days // 7 + 1)
    op, cl, seen = [0] * n, [0] * n, [0] * n
    cos = set()
    prev: dict = {}
    for co, d, tot, opened, closed, observed in rows:
        cos.add(co)
        if not observed:
            continue
        tot, p = int(tot or 0), prev.get(co)
        prev[co] = tot
        i = (d - first).days // 7
        if d < first or i >= n:
            continue
        seen[i] += 1
        if any(0 <= (d - b).days <= GRACE_DAYS for b in board_days.get(co, ())):
            continue
        if p is not None:
            hi, lo = max(tot, p), min(tot, p)
            if (hi >= 2 * lo and hi - lo >= intel.STEP_MIN) or (hi * 2 >= 3 * lo and hi - lo >= intel.BIG_STEP_MIN):
                continue
        op[i] += int(opened or 0)
        cl[i] += int(closed or 0)
    need = 0.5 * 7 * len(cos)
    ok = [bool(cos) and s >= need for s in seen]
    return {"weeks": [(first + _dt.timedelta(days=7 * i)).isoformat() for i in range(n)],
            "values": [v if k else None for v, k in zip(op, ok)], "closed": [v if k else None for v, k in zip(cl, ok)]}


WEEKLY_BASIS = ("Postings first seen and postings that went, by week, over the whole of each company (filters do not "
                "apply). From the daily read of each board, so a role that has closed still counts in the week it "
                "opened. A board's first week with us and any jump our reader caused are left out; a week we did not "
                "read well is a gap.")


def panel_weekly(conn, query: dict, names: list, today: Optional[_dt.date] = None) -> dict:
    """weekly_from_panel for these employers since the first well-read day (or the plan's window)."""
    out = {"weeks": [], "values": [], "closed": [], "since": None, "basis": WEEKLY_BASIS}
    since = well_read_since(conn)
    if since is None or not names:
        return dict(out, reason="unobserved")
    today = today or _dt.datetime.now(_dt.timezone.utc).date()
    cap = hist_cap(query)
    if cap:
        since = max(since, today - _dt.timedelta(days=cap))
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT company, snapshot_date, open_roles, opened, closed, observed FROM company_daily
                           WHERE company = ANY(%s) AND snapshot_date >= %s ORDER BY company, snapshot_date;""",
                        (names, since - _dt.timedelta(days=7)))
            rows = cur.fetchall()
            cur.execute("""SELECT company, MIN(scraped_at)::date FROM jobs WHERE company = ANY(%s) AND target_id IS NOT NULL
                           GROUP BY company, target_id HAVING MIN(scraped_at)::date >= %s;""",
                        (names, since - _dt.timedelta(days=GRACE_DAYS)))
            boards: dict = {}
            for co, d in cur.fetchall():
                boards.setdefault(co, set()).add(d)
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return dict(out, reason="unobserved")
    return dict(out, since=since.isoformat(), **weekly_from_panel(rows, boards, since, today))


def growth_from_series(vals: list):
    """Last 4 complete weeks against the 4 before, as a fraction; None on a thin base."""
    if len(vals) < 8:
        return None
    prev, last = float(sum(vals[-8:-4])), float(sum(vals[-4:]))
    if prev < 10 or last > MAX_GROWTH_RATIO * prev:
        return None
    return (last - prev) / prev


THIN_CONCEPT = 10


def _near_terms(ctx, kw: str, k: int = 4) -> list:
    """Vocabulary terms spelled close to `kw` (skill tags the index holds): 'did you mean'."""
    import difflib
    vals = ctx.ix.v_skill.values
    return difflib.get_close_matches(kw.lower().strip(), vals, n=k, cutoff=0.78)


def concept_health(ctx, conn, sel: Sel, kws: list, kwi: list, roles: int, cid=None) -> dict:
    """How a concept is matched, whether it has enough data, and what to try when it does not:
    never a silent zero. `broader` lists a parent concept (a preset or a taxonomy skill area that
    shares one of the keywords) with its live count."""
    cov = lm_jd.coverage()
    how = {"rule": "A role matches when a keyword is one of its skill tags, a whole word or phrase in its title, or a "
                   "whole word or phrase in its stored description. Case-insensitive; spaces and hyphens are the same.",
           "fields": ["skill tags (every role)", "job title (every role)",
                      "stored description (" + (_pct(cov["share"]) if cov.get("share") else "part of the roles") + ")"],
           "patterns": [{"keyword": k["keyword"], "roles": k["roles"], "via": k["via"]} for k in kwi]}
    out = {"how_matched": how, "status": "ok", "message": None, "broader": [], "did_you_mean": []}
    if roles >= THIN_CONCEPT:
        return out
    out["status"] = "none" if roles == 0 else "thin"
    zero = [k["keyword"] for k in kwi if k["roles"] == 0]
    dym = []
    for k in zero:
        near = _near_terms(ctx, k)
        if near:
            dym.append({"keyword": k, "try": near})
    out["did_you_mean"] = dym
    out["message"] = (f"No live role matches any of these {len(kwi)} keywords under the current filters."
                      if roles == 0 else
                      f"Only {roles} live role{'s' if roles != 1 else ''} match, too few to read a split or a trend.")
    low = {k.lower() for k in kws}
    cands = []
    try:
        import taxonomy
        for aid, label, skills in taxonomy.SKILL_AREAS:
            sk = [x.lower() for x in skills]
            if low & set(sk):
                cands.append(("area", "area:" + aid, label + " (skill area)", sk[:40]))
    except Exception:
        pass
    for pid, name, _g, pk in CONCEPTS:
        if pid != cid and low & {x.lower() for x in pk}:
            cands.append(("preset", pid, name, list(pk)))
    for kind, bid, bname, bk in cands[:6]:
        m, _info = theme_mask(ctx, bk)
        n = int((m & sel.mask).sum())
        if n > roles:
            out["broader"].append({"kind": kind, "id": bid, "name": bname, "roles": n, "keywords": bk[:12]})
    out["broader"].sort(key=lambda b: -b["roles"])
    out["broader"] = out["broader"][:3]
    return out


def _pct(v):
    return f"{round(v * 100)}%" if v is not None else ""


def sample_postings(ctx, rows: np.ndarray, n: int = 8) -> list:
    """Newest matching postings, at most two per employer: what a concept actually matched."""
    if not len(rows):
        return []
    ix = ctx.ix
    order = rows[np.argsort(-ix.scraped[rows].astype(np.int64), kind="stable")]
    cc, ck = ctx.dim("city")
    per: dict = {}
    out = []
    for r in order[:2000]:
        c = int(ix.company[r])
        if per.get(c, 0) >= 2:
            continue
        per[c] = per.get(c, 0) + 1
        out.append({"id": int(ix.id[r]), "title": ix.v_title.values[ix.title[r]], "company": ix.v_company.values[c],
                    "city": ck[cc[r]] if cc[r] >= 0 else None, "first_seen": _day(int(ix.scraped[r]))})
        if len(out) >= n:
            break
    return out


def concept_row(ctx, conn, sel: Sel, cid, name, kws, preset, flow=None, mat=None, idx=None, cc=None, ck=None) -> dict:
    sv = ctx.ix.v_skill
    m, info = theme_mask(ctx, kws)
    rows = np.flatnonzero(m & sel.mask)
    lv = np.bincount(ctx.lvl[rows], minlength=3) if len(rows) else np.zeros(3, dtype=np.int64)
    ccode, _ = csr_take(ctx, rows)
    own = {sv.codes[k] for k in kws if k in sv.codes}
    co_sk = []
    if len(ccode):
        cnt = np.bincount(ccode, minlength=len(sv.values))
        for c in own:
            cnt[c] = 0
        co_sk = [{"skill": sv.values[i], "roles": int(cnt[i])} for i in np.argsort(-cnt, kind="stable")[:8] if cnt[i] > 0]
    if cc is None:
        cc, ck = ctx.dim("country")
    # The weekly series is always built from the matched live roles (skill tag, title or stored
    # description), not from the weekly skill table: that table only holds skills the tagger
    # has a name for, with >= 30 mentions, so a concept made of untagged vendor terms read zero.
    weeks, vals = live_weekly(ctx, rows)
    series_note = ""
    if len(rows) and not sum(vals):
        # Every matched role belongs to a board new to us (or is older than the chart): show them
        # anyway, said so, rather than an empty chart over a non-zero count.
        weeks, vals = live_weekly(ctx, rows, grace=False)
        series_note = (" No matched role passed the new-board rule, so the first week of new boards is included here."
                       if sum(vals) else "")
    in_window = int(sum(vals))
    series = {"unit": "live roles matching the concept, by the week we first saw them", "weeks": weeks,
              "values": vals,
              "basis": "Matched live roles (skill tag, title or stored description) by first-seen week; the first "
                       "7 days of a board new to us are left out. Roles that have since closed are not counted, so "
                       "older weeks are understated: read the shape and the recent weeks, not a hiring history." + series_note,
              "roles_in_window": in_window, "roles_outside_window": int(len(rows)) - in_window}
    gr, gbasis = None, None
    if mat is not None:
        ids = [idx[k] for k in kws if k in idx]
        if ids:
            gr = _r(flow.growth_4w(mat[ids].sum(axis=0)))
            gbasis = "weekly skill-tag mentions (all roles seen, closed ones included)"
    if gr is None:
        g = growth_from_series(vals)
        if g is not None:
            gr, gbasis = _r(g), "live roles by first-seen week (closed roles absent: indicative)"
    kwi = kw_info(info, sel.mask)
    health = concept_health(ctx, conn, sel, kws, kwi, int(len(rows)), cid)
    return {"id": cid, "name": name, "preset": preset, "roles": int(len(rows)), **health,
            "share": _r(len(rows) / sel.total) if sel.total else 0.0,
            "new_30d": int(ctx.newrow[rows].sum()), "growth_4w": gr, "growth_basis": gbasis,
            "levels": {"entry": int(lv[0]), "mid": int(lv[1]), "experienced": int(lv[2])},
            "keywords": kwi,
            "by_route": {r: sum(k["by_route"][r] for k in kwi) for r in ("skill", "title", "description")},
            "top_countries": [{"key": k, "roles": n} for k, n in top_counts(cc[rows], ck, 5)],
            "top_employers": [{"company": k, "roles": n} for k, n in
                              top_counts(ctx.ix.company[rows[ctx.noagg[rows]]], ctx.ix.v_company.values, 5, ctx.C + 1)],
            "top_co_skills": co_sk, "series": series}


def lm_portfolio(ctx, conn, query):
    import lm_pf
    return lm_pf.lm_portfolio(ctx, conn, query)


def lm_changes(ctx, conn, query):
    import company_events
    return company_events.lm_changes(ctx, conn, query)


def lm_company(ctx, conn, query):
    import lm_company as C
    return C.lm_company(ctx, conn, query)


def lm_resolve(ctx, conn, query):
    import lm_pf
    return lm_pf.lm_resolve(ctx, conn, query)


def lm_portfolio_skills(ctx, conn, query):
    import lm_pf
    return lm_pf.lm_portfolio_skills(ctx, conn, query)


def lm_search(ctx, conn, query):
    import lm_search as _s
    return _s.search(ctx, _q1(query, "kind", "company"), _q1(query, "q"), _int(_q1(query, "limit"), 12, 1, 50))


def lm_concept_check(ctx, conn, query):
    """Live preview for one custom concept (c=Name:kw1|kw2 or a preset id): the count, how it is
    matched, a count per keyword, sample postings and, when the count is thin, what to try."""
    sel = parse_filters(ctx, conn, query)
    concepts = parse_concepts(query.get("c") or [])
    if len(concepts) != 1:
        raise ValueError("c= takes exactly one concept: Name:kw1|kw2 or a preset id.")
    cid, name, kws, preset = concepts[0]
    cov = lm_jd.ensure(conn, kws)
    row = concept_row(ctx, conn, sel, cid, name, kws, preset)
    m, _i = theme_mask(ctx, kws)
    row["samples"] = sample_postings(ctx, np.flatnonzero(m & sel.mask & ctx.noagg))
    return sel.env(concept=row, description_coverage=cov, method=METHOD_ROLES + " " + row["how_matched"]["rule"])


def lm_skill_tree(ctx, conn, query):
    """Skills organised by taxonomy skill area, with live counts: the picker and browser for skills
    and concepts. q filters by name; sort = roles | name | new_30d. Tagged skills outside every
    area are grouped as Other (most asked first, capped)."""
    import taxonomy
    sel = parse_filters(ctx, conn, query)
    q = _q1(query, "q").lower()
    sort = _q1(query, "sort", "roles")
    if sort not in ("roles", "name", "new_30d"):
        raise ValueError("sort must be roles, name or new_30d.")
    st = skill_stats(ctx, sel.mask)
    sv = ctx.ix.v_skill
    seen = set()
    areas = []

    def row(code):
        return {"skill": sv.values[code], "roles": int(st["roles"][code]), "new_30d": int(st["new"][code]),
                "share": _r(st["roles"][code] / sel.total) if sel.total else 0.0}
    for aid, label, skills in taxonomy.SKILL_AREAS:
        rows = []
        for sk in skills:
            c = sv.codes.get(sk.lower())
            if c is None or c in seen:
                continue
            seen.add(c)
            if st["roles"][c] > 0 and (not q or q in sk.lower() or q in label.lower()):
                rows.append(row(c))
        if rows:
            areas.append({"id": aid, "label": label, "roles": sum(r["roles"] for r in rows), "skills": rows})
    other = []
    for c in np.argsort(-st["roles"], kind="stable")[:600]:
        if st["roles"][c] <= 0:
            break
        if c in seen or (q and q not in sv.values[c]):
            continue
        other.append(row(int(c)))
    if other:
        areas.append({"id": "other", "label": "Other tagged skills", "roles": sum(r["roles"] for r in other),
                      "skills": other[:150]})
    for a in areas:
        a["skills"].sort(key=(lambda r: r["skill"]) if sort == "name" else (lambda r: -r[sort]))
    areas.sort(key=(lambda a: a["label"]) if sort == "name" else (lambda a: -a["roles"]))
    return sel.env(areas=areas, skills_total=sum(len(a["skills"]) for a in areas),
                   method=METHOD_ROLES + " Areas come from taxonomy.SKILL_AREAS; a skill is listed once, under the "
                   "first area that names it.")


def lm_concepts(ctx, conn, query):
    sel = parse_filters(ctx, conn, query)
    concepts = parse_concepts(query.get("c") or [])
    cov = lm_jd.ensure(conn, [k for _i, _n, kws, _p in concepts for k in kws])
    flow = flow_or_none(conn) if not (set(sel.applied) - {"exclude_aggregators", "country", "level"}) else None
    countries, levels = _flow_filters({}, sel.applied)
    mat = idx = None
    if flow is not None:
        mat, idx = flow.skill_matrix(countries, levels)
    cc, ck = ctx.dim("country")
    out = [concept_row(ctx, conn, sel, cid, name, kws, preset, flow, mat, idx, cc, ck)
           for cid, name, kws, preset in concepts]
    return sel.env(concepts=out, description_coverage=cov,
                   method=METHOD_ROLES + " A keyword matches a role that names it as a skill tag, as a whole word or "
                   "phrase in the title, or in its stored description; `via` and `by_route` show which. Descriptions "
                   "are stored for only part of the live roles (`description_coverage.share`), so the description "
                   "route finds a sample, not every mention; the skill and title routes cover every role.")


# ---------------------------------------------------------------------------------------
# lm_employers, lm_flow
# ---------------------------------------------------------------------------------------
def lm_employers(ctx, conn, query):
    sel = parse_filters(ctx, conn, query)
    sort = _q1(query, "sort", "roles")
    if sort not in ("roles", "new_30d", "entry", "growth"):
        raise ValueError("sort must be roles, new_30d, entry or growth.")
    limit = _int(_q1(query, "limit"), 50, 1, 200)
    min_roles = _int(_q1(query, "min_roles"), 1, 1, 100000)
    g30 = growth_window(conn, query, 30)
    rows_s, b = company_rows(ctx, sel)
    cnt = np.diff(b)
    cand = [c for c in np.flatnonzero(cnt >= min_roles)]
    names = ctx.ix.v_company.values
    keyf = {"roles": lambda c: -cnt[c],
            "new_30d": lambda c: -int(ctx.newrow[rows_s[b[c]:b[c + 1]]].sum()),
            "entry": lambda c: -int((ctx.lvl[rows_s[b[c]:b[c + 1]]] == 0).sum()),
            "growth": lambda c: -(growth_for(g30, [names[c]])[0] if g30 and growth_for(g30, [names[c]])[0] is not None else -9)}[sort]
    cand.sort(key=lambda c: (keyf(c), -cnt[c]))
    out = [employer_row(ctx, rows_s[b[c]:b[c + 1]], int(c), g30) for c in cand[:limit]]
    return sel.env(employers_total=len(cand), sort=sort, employers=out,
                   growth={"as_of": g30["as_of"], "since": g30["since"]} if g30 else None,
                   method=METHOD_ROLES + " growth_30d is the same-store change in open roles from the daily panel; "
                   "hq is the sourced headquarters country, home is inferred from where its postings are.")




def lm_flow(ctx, conn, query):
    flow = get_flow(conn)
    cap = hist_cap(query)
    weeks_n = _int(_q1(query, "weeks"), FLOW_WEEKS, 1, FLOW_WEEKS)
    if cap:
        weeks_n = min(weeks_n, max(1, -(-cap // 7)))
    horizon = _int(_q1(query, "forecast"), 8, 0, 12)
    by = _q1(query, "by").lower() or None
    skills = [s.lower() for s in _list(query, "skill")]
    keys = [k for k in _list(query, "keys")] or None
    if by is None and skills:
        by, keys = "skill", skills
    if by and by not in FLOW_DIMS + ("skill",):
        raise ValueError("by must be one of: " + ", ".join(FLOW_DIMS + ("skill",)))
    filt, unsupported, applied = {}, [], {}
    usable = SKILL_FLOW_DIMS if by == "skill" else FLOW_DIMS
    for dim in FILTER_DIMS + ("skill", "entity"):
        vals = _norm_values(dim, _list(query, dim))
        if not vals:
            continue
        if dim in usable:
            filt[dim] = set(vals)
            applied[dim] = vals
        elif not (dim == "skill" and by == "skill"):
            unsupported.append(dim)
    regs, bad_regions = region_param(query)
    if regs or bad_regions:
        if by == "skill":
            unsupported.append("region")
        else:
            filt["region"] = regs
            applied["region"] = [f"{k}:{v}" for k, v in regs]
    c = flow.complete
    if by == "skill":
        mat, idx = flow.skill_matrix(filt.get("country", ()), filt.get("level", ()), filt.get("category", ()))
        if keys:
            names = [k.lower() for k in keys if k.lower() in idx]
        else:
            tot = mat[:, :c].sum(axis=1)
            names = [flow.sv["skill"][i] for i in np.argsort(-tot, kind="stable")[:6] if tot[i] > 0]
        series = [(n, mat[idx[n]]) for n in names]
    else:
        series = flow.series(filt, by, keys)
    # Every city shown (filtered, or a series of by=city) must have been covered from the first
    # plotted week: summing in a city we started reading later would draw a step as hiring.
    cities = set(filt.get("city", ())) | ({k for k, _ in series} if by == "city" else set())
    start = max([flow.first_valid] + [flow.city_start(x) for x in cities])
    if regs and by != "skill":
        start = max(start, flow.region_start(regs))
    states = set(filt.get("state", ())) | ({k for k, _ in series} if by == "state" else set())
    start = max([start] + [flow.region_start([("state", x)]) for x in states])
    wr = well_read_since(conn)
    if wr:          # and never before the first week that starts on a well-read panel day
        start = max(start, next((i for i, w in enumerate(flow.weeks) if w >= wr), start))
    start = min(start, c)
    lo = max(0, c - weeks_n, start)
    out = []
    for key, vec in series:
        vals = vec[lo:c]
        f, why = holt_damped(vals, horizon) if horizon else (None, None)
        if f:
            f["weeks"] = [(flow.weeks[c] + _dt.timedelta(days=7 * i)).isoformat() for i in range(horizon)]
        out.append({"key": key, "label": "All roles" if key == "total" else label_of(by or "", key),
                    "values": [int(x) for x in vals], "forecast": f, "forecast_refused": why})
    partial = int(series[0][1][c]) if series else 0
    return {"as_of": _iso(flow.built_at), "filters": applied, "unsupported_filters": unsupported,
            **({"ignored": {"region": bad_regions}} if bad_regions else {}),
            "weeks": [w.isoformat() for w in flow.weeks[lo:c]],
            "history_starts": flow.weeks[start].isoformat(),
            "plan_days": cap or None,          # set when a trial's window, not our history, cut the weeks
            "partial_week": {"week": flow.weeks[c].isoformat(), "roles": partial},
            "unit": "roles first seen by us per week", "series": out,
            "excluded_new_board_roles": flow.excluded,
            "method": "Weekly count of postings first seen by us (not posted-on). Aggregators and the first 7 days "
                      "of any careers board new to us are left out, so coverage growth is not read as hiring. "
                      "Forecasts are labelled, carry an interval and are shown with the history they extend. "
                      "History starts at the first week our corpus was read at scale and the daily panel read at least 40% "
                      "of today's employers (history_starts); the "
                      "weeks before it are our coverage starting, not hiring. With cities the same rule is applied "
                      "to each city's own volume; excluded_new_board_roles counts all places."}


# ---------------------------------------------------------------------------------------
# lm_region, lm_regions, lm_fdi, lm_clusters
# ---------------------------------------------------------------------------------------
def _foreign(ctx, rows: np.ndarray, region_countries: set) -> dict:
    co = ctx.ix.company[rows].astype(np.int64)
    roles = np.bincount(co, minlength=ctx.C + 1)
    out = {}
    for basis, attr, note in (
            ("sourced", "hq", "sourced headquarters country (company_entities)"),
            ("inferred", "home", "inferred: country holding most of the employer's live postings")):
        t, keys = ctx.co_attr(attr)
        known = (t >= 0) & (roles > 0)
        foreign_keys = np.array([k not in region_countries for k in keys] + [False])
        isf = np.zeros(ctx.C + 1, dtype=bool)
        isf[known] = foreign_keys[t[known]]
        d = {"employers_with_hq" if basis == "sourced" else "employers": int(known.sum()),
             "foreign_employers": int(isf.sum()), "foreign_roles": int(roles[isf].sum()),
             "known_roles": int(roles[known].sum())}
        d["foreign_share"] = _r(d["foreign_roles"] / d["known_roles"]) if d["known_roles"] else None
        d["basis"] = note
        out[basis] = d
    return out


# Where a list of arrivals comes from. Live postings alone cannot tell an arrival from an employer
# whose older roles have closed, so they are only used when there is no daily panel to read.
ENTRANTS_BASIS = {True: "daily panel, 30 days", False: "live postings, 90 days: an employer whose older roles closed can appear"}


def measured(change: Optional[dict]) -> bool:
    return bool(change) and change.get("arrived_total") is not None


def read_since(regions, change: Optional[dict]) -> Optional[str]:
    """When reading of the region began: the first well-read panel day, or the first week the region
    itself was read at scale when that is later (from the weekly table, when it is in memory)."""
    fl = _FLOW["flow"]
    days = [((change or {}).get("baseline") or {}).get("from")]
    if fl is not None and regions:
        days.append(fl.weeks[min(fl.region_start(regions), fl.complete)].isoformat())
    return max((d for d in days if d), default=None)


def scorecard(ctx, conn, query: dict, limit: int, regions: list, market_total: int) -> dict:
    sel = parse_filters(ctx, conn, region_query(query, regions))
    rows = sel.rows[ctx.noagg[sel.rows]]
    total = len(rows)
    # Level shares describe the region, so they ignore a level filter: with level=experienced
    # applied they would read 100% / 0% by construction.
    lrows = rows
    if sel.applied.get("level"):
        ls = parse_filters(ctx, conn, region_query(query, regions), skip=("level",))
        lrows = ls.rows[ctx.noagg[ls.rows]]
    lv = np.bincount(ctx.lvl[lrows], minlength=3) if len(lrows) else np.zeros(3, dtype=np.int64)
    fc, fk = ctx.dim("function")
    sc_, sk_ = ctx.dim("sector")
    co = ctx.ix.company[rows]
    sect = sc_[rows]
    here = region_rows(ctx, conn, region_query(query, regions))
    change = labour_market_gov.region_change(ctx, conn, query, regions, int(len(here)), limit)
    ent = region_entrants(ctx, conn, here, rows) if not measured(change) else []
    codes, _ = csr_take(ctx, rows)
    fn_split, sec_split = split_counts(fc[rows], fk, total, limit, "function"), split_counts(sect, sk_, total, limit, "sector")
    sv = ctx.ix.v_skill.values
    sal = []
    if all(kd == "country" for kd, _ in regions):
        tab = salary_table(conn)
        for _, k in regions:
            sal += [dict(x) for x in tab.get(k, [])]
        sal.sort(key=lambda x: -x["n"])
    # The same region with none of the other filters: a scorecard that quietly carries a saved
    # level/sector/function filter reads as "the region has N roles" (a gov seat saw ~6k for
    # Bengaluru with level=experienced and sector filters on, against ~17.6k live roles).
    other = {k: v for k, v in sel.applied.items() if k not in GEO_KEYS}
    region_total = total
    if other:
        region_total = int(len(here))
    return {"region": region_obj(regions), "total": total, "region_total": region_total,
            "filters_excluded_roles": region_total - total, "other_filters": other, "filters": sel.applied,
            "share_of_market": _r(total / market_total) if market_total else None,
            "new_30d": int(ctx.newrow[rows].sum()),
            "levels": {k: _r(lv[i] / len(lrows)) if len(lrows) else None for i, k in enumerate(LEVELS)},
            "level_counts": {k: int(lv[i]) for i, k in enumerate(LEVELS)},
            "levels_basis": "all levels (the level filter is not applied to these shares)"
                            if sel.applied.get("level") else "current filters",
            "base": base_of(ctx, rows), "read_since": read_since(regions, change),
            "functions": fn_split["rows"], "functions_rest": fn_split["rest"], "function_unclassified": fn_split["unclassified"],
            "sectors": sec_split["rows"], "sectors_rest": sec_split["rest"], "sector_unclassified": sec_split["unclassified"],
            "sector_unclassified_share": _r((sect < 0).sum() / total) if total else None,
            "top_employers": [{"company": k, "roles": n, "share": _r(n / total)}
                              for k, n in top_counts(co, ctx.ix.v_company.values, limit, ctx.C + 1)],
            "top_skills": [{"skill": k, "roles": n, "share": _r(n / total)}
                           for k, n in top_counts(codes, sv, 15, len(sv))] if len(codes) else [],
            "foreign": _foreign(ctx, rows, region_countries(ctx, regions, here)) if total else {},
            "change": change,
            "new_entrants": [{"company": x["company"], "roles": x["roles"], "first_seen": x["first_seen"],
                              "hq": x["hq"]["value"]} for x in change["arrived"]] if measured(change) else
                            [{"company": ctx.ix.v_company.values[c], "roles": n, "first_seen": _day(f),
                              "hq": _attr(ctx, "hq", c)} for c, n, f in ent[:limit]],
            "new_entrants_total": change["arrived_total"] if measured(change) else len(ent),
            "new_entrants_basis": ENTRANTS_BASIS[measured(change)],
            "salary": sal[:6],
            "salary_note": "Median of the stated midpoint, country level only, roles that state pay."}


def lm_region(ctx, conn, query):
    regions = regions_from_query(query)
    if not regions:
        raise ValueError("lm_region needs a place: region=state:in-ka,city:hosur, or country=, state= or city=.")
    limit = _int(_q1(query, "limit"), 10, 1, 50)
    mkt = parse_filters(ctx, conn, region_query(query, []))
    card = scorecard(ctx, conn, query, limit, regions, int(len(mkt.rows[ctx.noagg[mkt.rows]])))
    out = {"as_of": _iso(ctx.ix.loaded_at), **card}
    out["method"] = (METHOD_ROLES + " foreign shows both bases: sourced HQ and inferred home. new_entrants: see "
                     "new_entrants_basis and change. functions and sectors with their _rest and _unclassified parts are every "
                     "role, so their shares add up to 1. base.grade says what the figures can carry: thin means counts and "
                     "lists only, too_few the postings only.")
    return out


def lm_regions(ctx, conn, query):
    regs = _list(query, "regions")
    if not regs:
        raise ValueError("regions= is required, e.g. regions=state:in-ka,city:bengaluru.")
    regions = _region_list(regs)[:LIMITS["regions"]]
    if _q1(query, "peers").lower() == "auto":
        here = region_rows(ctx, conn, region_query({}, regions[:1]))
        regions += [p for p in default_peers(ctx, regions[:1], here) if p not in regions]
        regions = regions[:LIMITS["regions"]]
    limit = _int(_q1(query, "limit"), 5, 1, 20)
    mkt = parse_filters(ctx, conn, region_query(query, []))
    mt = int(len(mkt.rows[ctx.noagg[mkt.rows]]))
    cards = []
    for r in regions:
        c = scorecard(ctx, conn, query, limit, [r], mt)
        c.pop("filters", None)
        cards.append(c)
    return {"as_of": _iso(ctx.ix.loaded_at), "filters": mkt.applied, "regions": cards,
            "method": METHOD_ROLES + " Every region is measured under the same other filters."}


def auto_peers(ctx, exclude: set, k: int = 5) -> list:
    """The k largest countries by live roles, other than `exclude`."""
    return largest_places(ctx, "country", None, exclude, k)


def largest_places(ctx, kind: str, countries: Optional[set], exclude: set, k: int) -> list:
    codes, keys = ctx.dim(kind)
    rows = np.flatnonzero(ctx.live())
    if countries:
        cc, ck = ctx.dim("country")
        ok = np.array([c in countries for c in ck] + [False])
        rows = rows[ok[cc[rows]]]
    c = codes[rows]
    cnt = np.bincount(c[c >= 0], minlength=len(keys))
    out = []
    for i in np.argsort(-cnt, kind="stable"):
        if cnt[i] <= 0 or len(out) >= k:
            break
        if keys[i] not in exclude and not (kind == "country" and keys[i] in NON_COUNTRY):
            out.append((kind, keys[i]))
    return out


PEERS = 3


def default_peers(ctx, regions: list, here: np.ndarray, k: int = PEERS) -> list:
    """Who a region is compared with when nobody was named: the largest places of the same kind in
    the same country, so Bengaluru stands beside Hyderabad and not beside the United States. Only a
    country is compared with countries. A saved group is compared at its first place's kind, without
    its own members."""
    kinds = [kd for kd, _ in regions]
    kind = "country" if "country" in kinds else kinds[0]
    own = {key for kd, key in regions if kd == kind}
    if kind == "country":
        return largest_places(ctx, "country", None, own, k)
    if kind == "city" and "state" not in kinds:
        return largest_places(ctx, "city", region_countries(ctx, regions, here), own, k)
    own |= {state_regions.state_of(key, c) for kd, key in regions if kd == "city" for c in region_countries(ctx, regions, here)}
    return largest_places(ctx, "state", region_countries(ctx, regions, here), own, k)


def lm_fdi(ctx, conn, query):
    regions = regions_from_query(query)
    if not regions:
        raise ValueError("lm_fdi needs a place: region=state:in-ka, or country=, state= or city=.")
    limit = _int(_q1(query, "limit"), 25, 1, 100)
    min_peer = _int(_q1(query, "min_peer_roles"), 10, 1, 100000)
    sel = parse_filters(ctx, conn, query)
    rows = sel.rows[ctx.noagg[sel.rows]]
    here = region_rows(ctx, conn, query)
    rcountries = region_countries(ctx, regions, here)
    g30 = growth_window(conn, query, 30)
    rows_s, b = company_rows(ctx, sel)
    cnt = np.diff(b)
    t_hq, k_hq = ctx.co_attr("hq")
    t_home, k_home = ctx.co_attr("home")
    sourced, inferred = [], []
    for c in np.flatnonzero(cnt > 0):
        hq = k_hq[t_hq[c]] if t_hq[c] >= 0 else None
        home = k_home[t_home[c]] if t_home[c] >= 0 else None
        if hq is not None and hq not in rcountries:
            sourced.append(int(c))
        elif hq is None and home is not None and home not in rcountries:
            inferred.append(int(c))
    sourced.sort(key=lambda c: -cnt[c])
    inferred.sort(key=lambda c: -cnt[c])
    def emp(c):
        return employer_row(ctx, rows_s[b[c]:b[c + 1]], c, g30)
    foreign_sourced = [emp(c) for c in sourced[:limit]]
    foreign_inferred = []
    for c in inferred[:limit]:
        r = emp(c)
        for k in ("hq", "growth_30d", "growth_flag", "functions", "cities", "industry", "cap_band", "entry_roles",
                  "experienced_roles"):
            r.pop(k, None)
        foreign_inferred.append(r)
    change = labour_market_gov.region_change(ctx, conn, query, regions, int(len(here)), limit)
    ent_rows, ent_all = [], region_entrants(ctx, conn, here, rows) if not measured(change) else []
    if measured(change):
        ent_rows = [{"company": x["company"], "roles": x["roles"], "first_seen_in_region": x["first_seen"],
                     "roles_elsewhere": max(0, x["roles_everywhere"] - x["roles"]), "hq": x["hq"], "home": x["home"],
                     "sector": x["sector"]} for x in change["arrived"]]
    for c, n, f in ent_all[:limit]:
        ent_rows.append({"company": ctx.ix.v_company.values[c], "roles": n, "first_seen_in_region": _day(f),
                         "roles_elsewhere": int(co_roles(ctx)[c]) - n, "hq": hq_obj(ctx, c)})
    peers = _region_list(_list(query, "peers"))[:LIMITS["regions"]] if _list(query, "peers") else default_peers(ctx, regions, here)
    in_filter = np.zeros(ctx.C + 1, dtype=bool)
    in_filter[ctx.ix.company[rows]] = True
    in_region = np.zeros(ctx.C + 1, dtype=bool)
    in_region[ctx.ix.company[here]] = True
    peer_roles = np.zeros(ctx.C + 1, dtype=np.int64)
    peer_new = np.zeros(ctx.C + 1, dtype=np.int64)
    by_peer = {}
    for kd, k in peers:
        ps = parse_filters(ctx, conn, region_query(query, [(kd, k)]))
        pr = ps.rows[ctx.noagg[ps.rows]]
        pc = np.bincount(ctx.ix.company[pr], minlength=ctx.C + 1)
        peer_roles += pc
        peer_new += np.bincount(ctx.ix.company[pr], weights=ctx.newrow[pr], minlength=ctx.C + 1).astype(np.int64)
        by_peer[f"{kd}:{k}"] = pc
    enough = peer_roles >= min_peer
    outside = int((enough & in_region & ~in_filter).sum())
    absent = np.flatnonzero(enough & ~in_region)
    cand = absent[np.argsort(-peer_roles[absent], kind="stable")][:limit]
    names = ctx.ix.v_company.values
    prospects = []
    for c in cand:
        c = int(c)
        gr, fl = growth_for(g30, [names[c]]) if g30 else (None, "unobserved")
        prospects.append({"company": names[c], "peer_roles": int(peer_roles[c]), "peer_new_30d": int(peer_new[c]),
                          "by_peer": [{"region": p, "roles": int(v[c])} for p, v in
                                      sorted(by_peer.items(), key=lambda kv: -kv[1][c])[:3] if v[c]],
                          "growth_30d": _r(gr), "growth_flag": fl, "hq": hq_obj(ctx, c), "home": home_obj(ctx, c),
                          "sector": _attr(ctx, "sector", c), "ticker": _attr(ctx, "ticker", c),
                          "funding_stage": _attr(ctx, "funding_stage", c),
                          "employee_band": _attr(ctx, "employee_band", c)})
    return sel.env(region=region_obj(regions),
                   peers=[{"id": f"{k}:{v}", "label": label_of(k, v)} for k, v in peers],
                   foreign_sourced=foreign_sourced, foreign_inferred=foreign_inferred, entrants=ent_rows,
                   prospects=prospects,
                   foreign_sourced_total=len(sourced), foreign_inferred_total=len(inferred),
                   entrants_total=change["arrived_total"] if measured(change) else len(ent_all),
                   entrants_basis=ENTRANTS_BASIS[measured(change)], change=change, base=base_of(ctx, rows),
                   prospects_total=int(len(absent)), here_outside_filter_total=outside,
                   method=METHOD_ROLES + " foreign_sourced uses the sourced HQ country, foreign_inferred only employers "
                   "with no sourced HQ and uses the inferred home; prospects hire in the peer regions under these filters "
                   "and have no live role here of any kind on the boards we read. here_outside_filter_total counts "
                   "employers that hire in the peer regions under these filters and here only outside them. Each list is "
                   "cut at limit; the *_total fields are the full counts.")


def lm_clusters(ctx, conn, query):
    cand_kind = _q1(query, "candidates", "country").lower()
    if cand_kind not in REGION_KINDS:
        raise ValueError("candidates must be country, state or city.")
    within = COUNTRY_ALIASES.get(_q1(query, "within").lower(), _q1(query, "within").lower())
    min_roles = _int(_q1(query, "min_roles"), 30, 1, 1000000)
    limit = _int(_q1(query, "limit"), 30, 1, 100)
    w = {"demand": _flt(_q1(query, "w_demand"), 0.4), "growth": _flt(_q1(query, "w_growth"), 0.25),
         "experienced": _flt(_q1(query, "w_experienced"), 0.2), "competition": _flt(_q1(query, "w_competition"), 0.15),
         "balance": _flt(_q1(query, "w_balance"), 0.0)}
    w = {k: max(0.0, v) for k, v in w.items()}
    if not sum(w.values()):
        raise ValueError("At least one weight must be above zero.")
    sel = parse_filters(ctx, conn, query, skip=GEO_PARAMS)
    rows = sel.rows[ctx.noagg[sel.rows]]
    codes, keys = ctx.dim(cand_kind)
    g = codes[rows]
    sc, sk = ctx.dim("country")
    if cand_kind != "country":
        S = len(sk) + 1
        ok = (g >= 0) & (sc[rows] >= 0)
        u, n = np.unique(g[ok].astype(np.int64) * S + sc[rows][ok], return_counts=True)
        dom = {}
        for kk, cnt in zip(u, n):
            ci, si = int(kk // S), int(kk % S)
            if ci not in dom or cnt > dom[ci][1]:
                dom[ci] = (si, cnt)
        if within:
            wi = {i for i, (s, _) in dom.items() if sk[s] == within}
            keep = np.zeros(len(keys) + 1, dtype=bool)
            keep[list(wi)] = True
            g = np.where(keep[g], g, -1)
    else:
        bad = np.array([k in NON_COUNTRY for k in keys] + [True])
        g = np.where(bad[g], -1, g)
    K = len(keys)
    a = agg(ctx, rows, g, K)
    # Experienced share is a property of the place: computed without the level filter, or a
    # level=experienced filter would make it 1.0 everywhere and the component meaningless.
    exp_n, exp_d = a["exp"], a["roles"]
    if sel.applied.get("level"):
        s2 = parse_filters(ctx, conn, query, skip=GEO_PARAMS + ("level",))
        r2 = s2.rows[ctx.noagg[s2.rows]]
        g2 = codes[r2]
        if cand_kind != "country":
            if within:
                g2 = np.where(keep[g2], g2, -1)
        else:
            g2 = np.where(bad[g2], -1, g2)
        ok2 = g2 >= 0
        exp_d = np.bincount(g2[ok2].astype(np.int64), minlength=K)
        exp_n = np.bincount(g2[ok2].astype(np.int64), weights=(ctx.lvl[r2][ok2] == 2), minlength=K)
    ok = g >= 0
    pair, pc = np.unique(g[ok].astype(np.int64) * (ctx.C + 1) + ctx.ix.company[rows][ok], return_counts=True)
    topc = np.zeros(K, dtype=np.int64)
    np.maximum.at(topc, pair // (ctx.C + 1), pc)
    cand = [i for i in range(K) if a["roles"][i] >= min_roles]
    growth, basis = {}, ""
    if cand_kind != "city":
        flow = flow_or_none(conn)
        if flow is not None:
            filt = {d: set(sel.applied[d]) for d in FLOW_DIMS if d in sel.applied and d not in GEO_PARAMS}
            for key, vec in flow.series(filt, cand_kind, None, top=10 ** 6):
                growth[key] = flow.growth_4w(vec)
            basis = "weekly_flow_filtered"
    else:
        g30 = growth_window(conn, query, 30)
        if g30:
            try:
                import intel
                m = intel.movers(conn, kind="city", days=30, group="market", min_base=1, limit=200)
                for r in m.get("surges", []) + m.get("declines", []):
                    if r.get("pct") is not None:
                        growth[r["key"]] = r["pct"] / 100.0
                basis = "same_store_all_functions"
            except Exception:
                conn.rollback()
    vals = {i: growth.get(keys[i]) for i in cand}
    def scale(xs):
        """0..1 across the candidates; None (no reading) stays None and is left out of the row's mean."""
        known = [x for x in xs if x is not None]
        if not known:
            return [None] * len(xs)
        lo, hi = min(known), max(known)
        return [None if x is None else 0.5 if hi == lo else (x - lo) / (hi - lo) for x in xs]
    comp = {}
    if cand:
        comp["demand"] = scale([float(a["roles"][i]) for i in cand])
        comp["growth"] = scale([vals[i] for i in cand])
        comp["experienced"] = scale([exp_n[i] / exp_d[i] if exp_d[i] else 0.0 for i in cand])
        comp["competition"] = scale([math.log1p(a["employers"][i]) for i in cand])
        comp["balance"] = scale([1.0 - topc[i] / a["roles"][i] for i in cand])
    sw = sum(w.values())
    out = []
    for j, i in enumerate(cand):
        c = {k: _r(comp[k][j], 3) for k in comp}
        used = {k: w[k] for k in w if comp[k][j] is not None}      # no growth reading: scored on the rest
        den = sum(used.values())
        out.append({"key": keys[i], "label": label_of(cand_kind, keys[i]),
                    "country": sk[dom[i][0]] if cand_kind != "country" and i in dom else (keys[i] if cand_kind == "country" else None),
                    "score": _r(100 * sum(v * comp[k][j] for k, v in used.items()) / den, 1) if den else None,
                    "roles": int(a["roles"][i]), "new_30d": int(a["new"][i]), "growth": _r(vals[i]),
                    "growth_basis": basis if vals[i] is not None else None,
                    "experienced_share": _r(exp_n[i] / exp_d[i]) if exp_d[i] else None, "employers": int(a["employers"][i]),
                    "top_employer_share": _r(topc[i] / a["roles"][i]), "components": c, "_i": i})
    out.sort(key=lambda r: -(r["score"] if r["score"] is not None else -1))
    for r in out[:limit]:
        r["grade"] = base_of(ctx, rows[g == r.pop("_i")])["grade"]
    return sel.env(candidates=cand_kind, within=within or None,
                   weights={k: _r(v / sw, 3) for k, v in w.items()}, rows=out[:limit],
                   method="Each component is min-max scaled across the candidates (0..1); score = weighted mean x 100. "
                          "competition is the breadth of the employer base (log of distinct employers): more employers score "
                          "higher. balance is 1 - the largest employer's share of the roles. A candidate with no growth "
                          "reading has components.growth null and is scored on its other parts.")


# ---------------------------------------------------------------------------------------
# lm_portfolio, lm_peers, lm_screener, lm_market_map, lm_radar
# ---------------------------------------------------------------------------------------
def match_company(ctx, conn, q: str):
    """(label, company codes) for a name or entity key; ([]) when nothing live matches."""
    codes = entity_codes(ctx, conn, q)
    names = [ctx.ix.v_company.values[c] for c in codes]
    label = names[0] if len(names) == 1 else (q.split(":", 1)[1] if ":" in q[:3] else q)
    if q[:2].upper() == "N:" and codes:
        import lm_search
        r = lm_search.companies(ctx)["by_canon"].get(q[2:].strip().lower())
        label = r["label"] if r else label
    return label, codes


def portfolio_entry(ctx, conn, query, q, sel, gs, rows_s, b) -> Optional[dict]:
    label, codes = match_company(ctx, conn, q)
    parts = [rows_s[b[c]:b[c + 1]] for c in codes if b[c + 1] > b[c]]
    if not parts:
        return None
    rows = np.concatenate(parts)
    ix = ctx.ix
    names = [ix.v_company.values[c] for c in codes]
    lv = ctx.lvl[rows]
    fc, fk = ctx.dim("function")
    cc, ck = ctx.dim("country")
    ci, cik = ctx.dim("city")
    sv = ix.v_skill.values
    skc, _ = csr_take(ctx, rows)
    exec_n = int((ix.rt[rows] == ix.v_rt.codes.get("lead_exec", -1)).sum())
    # a city is new when its first live role is inside the window and the employer is not itself new
    est = (ctx.cofirst[ix.company[rows]] <= ctx.now - (NEW_DAYS + GRACE_DAYS) * 86400)
    g_ = ci[rows]
    newc = []
    if g_.max(initial=-1) >= 0:
        okc = g_ >= 0
        order = np.argsort(g_[okc], kind="stable")
        gg, ss, ee = g_[okc][order], ix.scraped[rows][okc][order].astype(np.int64), est[okc][order]
        starts = np.flatnonzero(np.concatenate(([True], gg[1:] != gg[:-1])))
        first = np.minimum.reduceat(ss, starts)
        okk = np.minimum.reduceat(ee.astype(np.int8), starts) > 0
        newc = [cik[int(gg[s])] for s, f, o in zip(starts, first, okk) if o and f >= ctx.now - NEW_DAYS * 86400]
    gr30 = growth_for(gs[30], names) if gs.get(30) else (None, "unobserved")
    gr90 = growth_for(gs[90], names) if gs.get(90) else (None, "unobserved")
    c0 = codes[0]
    out = {"query": q, "company": label, "matched": names, "roles": int(len(rows)),
           "new_30d": int(ctx.newrow[rows].sum()), "entry_roles": int((lv == 0).sum()),
           "experienced_share": _r((lv == 2).sum() / len(rows)), "exec_roles": exec_n,
           "exec_share": _r(exec_n / len(rows)), "growth_30d": _r(gr30[0]), "growth_90d": _r(gr90[0]),
           "growth_flag": gr30[1], "growth_90d_flag": gr90[1],
           "functions": [{"key": k, "roles": n} for k, n in top_counts(fc[rows], fk, 5)],
           "countries": [{"key": k, "roles": n} for k, n in top_counts(cc[rows], ck, 5)],
           "new_cities_30d": newc[:10],
           "top_skills": [{"skill": k, "roles": n} for k, n in top_counts(skc, sv, 8, len(sv))] if len(skc) else [],
           "sector": _attr(ctx, "sector", c0), "funding_stage": _attr(ctx, "funding_stage", c0),
           "listed": _attr(ctx, "listed", c0), "ticker": _attr(ctx, "ticker", c0), "rank": None}
    t, keys = ctx.co_attr("sector")
    if t[c0] >= 0 and gs.get(30) is not None:
        peers = np.flatnonzero((t == t[c0]) & (co_roles(ctx) > 0))
        cr = co_roles(ctx)
        mine = int(sum(cr[c] for c in codes))
        gv = {int(p): growth_for(gs[30], [ix.v_company.values[p]])[0] for p in peers}
        mg = gr30[0]
        ranked = [v for v in gv.values() if v is not None]
        out["rank"] = {"group": f"sector: {keys[t[c0]]}", "n": int(len(peers)),
                       "by_roles": 1 + int((cr[peers] > mine).sum()),
                       "by_growth_30d": (1 + sum(1 for v in ranked if v > mg)) if mg is not None else None}
    return out


def _windows(conn, query, applied=None):
    return {d: growth_window(conn, query, d, applied) for d in (30, 90)}


def lm_portfolio_legacy(ctx, conn, query):
    names = _list(query, "companies")[:LIMITS["portfolio"]]
    if not names:
        raise ValueError("companies= is required (names or entity keys, comma-separated).")
    sel = parse_filters(ctx, conn, query)
    rows_s, b = company_rows(ctx, sel)
    gs = _windows(conn, query, sel.applied)
    out, miss = [], []
    for q in names:
        e = portfolio_entry(ctx, conn, query, q, sel, gs, rows_s, b)
        (out if e else miss).append(e or q)
    return sel.env(companies=out, unmatched=miss,
                   method=METHOD_ROLES + " growth_* is the same-store change in open roles from the daily panel "
                   "(boards new to us and coverage steps excluded; null with growth_flag / growth_90d_flag when not stateable).")


def talent_overlap(ctx, codes: list, limit: int) -> list:
    """Employers asking for the same skills in the same cities (signals.talent_competitors, computed
    from the live index): [(company code, shared skill-city pairs, overlapping postings)]."""
    ix = ctx.ix
    sk_rows, b = ctx.skills()
    cc, ck = ctx.dim("city")
    NC = len(ck) + 1
    live = ctx.live()
    mine_c = np.zeros(ctx.C + 1, dtype=bool)
    mine_c[codes] = True
    mrows = np.flatnonzero(live & mine_c[ix.company])
    sc, owner = csr_take(ctx, mrows)
    city_m = cc[mrows][owner]
    ok = city_m >= 0
    mp = np.unique(sc[ok] * NC + city_m[ok])
    if not len(mp):
        return []
    PM = int(len(ix.v_skill.values)) * NC + NC
    co_all, pr_all = [], []
    for s in np.unique(sc[ok]):
        rows = sk_rows[b[s]:b[s + 1]]
        rows = rows[live[rows] & ~mine_c[ix.company[rows]] & (cc[rows] >= 0)]
        pair = int(s) * NC + cc[rows].astype(np.int64)
        idx = np.searchsorted(mp, pair)
        idx[idx >= len(mp)] = 0
        hit = mp[idx] == pair
        co_all.append(ix.company[rows][hit].astype(np.int64))
        pr_all.append(pair[hit])
    if not co_all:
        return []
    cco, cpair = np.concatenate(co_all), np.concatenate(pr_all)
    postings = np.bincount(cco, minlength=ctx.C + 1)
    u = np.unique(cco * PM + cpair)
    shared = np.bincount(u // PM, minlength=ctx.C + 1)
    order = np.lexsort((-postings, -shared))[:limit]
    return [(int(c), int(shared[c]), int(postings[c])) for c in order if shared[c] > 0]


SIZE_BAND = 10.0


def similar_employers(ctx, codes: list, limit: int) -> list:
    """Competitors by what they hire for, normalised for size: [(code, shared pairs, postings, roles, size_ratio)].

    talent_overlap alone ranks by raw shared skill-city pairs, which a 40,000-role employer wins against
    anyone. Here the overlap is divided by sqrt(the candidate's roles) (so breadth is not rewarded), an
    employer in the same sector gets a 1.5x lift, and only employers within SIZE_BAND (10x) of the company's
    own live roles are kept, so a 30-person startup gets 3-300-role peers. When the band leaves fewer than
    `limit`, the nearest in size outside it fill the rest, still ranked the same way."""
    cr = co_roles(ctx)
    mine = max(1, int(sum(cr[c] for c in codes)))
    raw = talent_overlap(ctx, codes, max(limit * 40, 200))
    if not raw:
        return []
    try:
        t, _k = ctx.co_attr("sector")
        c0 = codes[0]
        my_sec = int(t[c0]) if len(t) > c0 else -1
    except Exception:
        t, my_sec = None, -1
    scored = []
    for c, shared, post in raw:
        r = max(1, int(cr[c]))
        ratio = r / mine
        s = shared / math.sqrt(r)
        if t is not None and my_sec >= 0 and int(t[c]) == my_sec:
            s *= 1.5
        scored.append((c, shared, post, r, ratio, s))
    inband = [x for x in scored if 1 / SIZE_BAND <= x[4] <= SIZE_BAND]
    inband.sort(key=lambda x: -x[5])
    out = inband[:limit]
    if len(out) < limit:
        rest = [x for x in scored if x not in inband]
        rest.sort(key=lambda x: (abs(math.log(x[4])), -x[5]))
        out += rest[:limit - len(out)]
    return [(c, sh, po, r, round(ra, 3)) for c, sh, po, r, ra, _s in out]


def lm_peers(ctx, conn, query):
    q = _q1(query, "company")
    if not q:
        raise ValueError("company= is required.")
    limit = _int(_q1(query, "limit"), 8, 1, 12)
    sel = parse_filters(ctx, conn, query)
    rows_s, b = company_rows(ctx, sel)
    gs = _windows(conn, query, sel.applied)
    me = portfolio_entry(ctx, conn, query, q, sel, gs, rows_s, b)
    if me is None:
        raise LookupError(f"No live roles found for {q!r}.")
    codes = entity_codes(ctx, conn, q)
    # peers_nl: one per line, for names with commas
    given = ([x.strip() for v in query.get("peers_nl") or [] for x in v.split("\n") if x.strip()] or _list(query, "peers"))[:12]
    peers, seen = [], set(codes)
    for p in given:
        e = portfolio_entry(ctx, conn, query, p, sel, gs, rows_s, b)
        if e:
            e["peer_source"] = "given"
            peers.append(e)
            seen.update(entity_codes(ctx, conn, p))
    if not given:
        for c, shared, post, _rank, ratio in similar_employers(ctx, codes, limit * 2):
            if len(peers) >= limit:
                break
            name = ctx.ix.v_company.values[c]
            e = portfolio_entry(ctx, conn, query, name, sel, gs, rows_s, b)
            if e:
                e.update(peer_source="talent_overlap", shared_skill_city_pairs=shared, overlapping_postings=post, size_ratio=ratio)
                peers.append(e)
                seen.add(c)
        t, keys = ctx.co_attr("sector")
        tf, kf = ctx.co_attr("funding_stage")
        tc, kc = ctx.co_attr("cap_band")
        c0 = codes[0]
        cr = co_roles(ctx)
        mine = max(1, int(sum(cr[c] for c in codes)))
        pool = [c for c in np.flatnonzero((t == t[c0]) & (cr > 0)) if t[c0] >= 0 and int(c) not in seen
                and 0.25 <= cr[c] / mine <= 4
                and ((tf[c0] >= 0 and tf[c] == tf[c0]) or (tf[c0] < 0 and tc[c0] >= 0 and tc[c] == tc[c0]) or (tf[c0] < 0 and tc[c0] < 0))]
        pool.sort(key=lambda c: abs(math.log(cr[c] / mine)))
        for c in pool[:5]:
            if len(peers) >= limit + 5:
                break
            e = portfolio_entry(ctx, conn, query, ctx.ix.v_company.values[int(c)], sel, gs, rows_s, b)
            if e:
                e["peer_source"] = "same_sector"
                peers.append(e)
    bench = []
    for metric in ("roles", "new_30d", "growth_30d", "growth_90d", "exec_share", "entry_roles"):
        mine_v = me.get(metric)
        vals = [p[metric] for p in peers if p.get(metric) is not None]
        if mine_v is None or not vals:
            continue
        bench.append({"metric": metric, "company": mine_v, "peer_median": _r(statistics.median(vals), 4),
                      "rank": 1 + sum(1 for v in vals if v > mine_v), "of": len(vals) + 1})
    return sel.env(company=me, peers=peers, benchmarks=bench, growth_basis=growth_basis(sel.applied, g=gs[30]),
                   method=METHOD_ROLES + " peer_source: given, talent_overlap (same skills in the same cities, from the "
                   "live index, normalised for size: peers within 10x of the company's own live roles rank first) or same_sector (same sector and stage/size band, roles within 0.25x-4x).")


def lm_screener(ctx, conn, query):
    import lm_search
    listed = _list(query, "listed")
    q2 = dict(query)
    # Default: no listing on record (funded private employers plus those with no record either way).
    q2["listed"] = [",".join(listed or ["private", "unknown"])]
    sel = parse_filters(ctx, conn, q2)
    min_roles = _int(_q1(query, "min_roles"), 20, 1, 1000000)
    min_base = _int(_q1(query, "min_base"), 10, 1, 1000000)
    sort = _q1(query, "sort", "growth")
    if sort not in ("growth", "roles", "new_30d"):
        raise ValueError("sort must be growth, roles or new_30d.")
    limit = _int(_q1(query, "limit"), 50, 1, 200)
    find = _q1(query, "q").strip()[:80]
    g30 = growth_window(conn, query, 30, sel.applied)
    gid, recs = employer_groups(ctx)
    G = len(recs)

    def grouped(rows):
        rows = rows[ctx.noagg[rows]]
        return by_group(rows, gid[ctx.ix.company[rows]], G)
    rows_s, b = grouped(sel.rows)
    cnt = np.diff(b)
    names = ctx.ix.v_company.values

    def change(i):
        """(fraction, flag, then, now) over every spelling of employer group i."""
        nms = [names[c] for c in recs[i]["codes"]]
        gr, fl = growth_for(g30, nms, min_base) if g30 else (None, "unobserved")
        pairs = [g30["map"][n] for n in nms if n in g30["map"] and n not in g30["excl"]] if g30 else []
        return gr, fl, sum(p[0] for p in pairs) if pairs else None, sum(p[1] for p in pairs) if pairs else None

    excl = {"flagged_new_board": 0, "thin_base": 0, "unobserved": 0}

    def why(fl):
        return "flagged_new_board" if fl == "new_board" else fl
    cand, left = [], {}
    for i in np.flatnonzero(cnt >= min_roles):
        ch = change(int(i))
        if sort == "growth" and ch[0] is None:
            excl[why(ch[1])] = excl.get(why(ch[1]), 0) + 1
            left[int(i)] = ch
            continue
        cand.append((int(i), ch))

    def key(t):
        i, ch = t
        if sort == "growth":
            return -ch[0]
        if sort == "roles":
            return -int(cnt[i])
        return -int(ctx.newrow[rows_s[b[i]:b[i + 1]]].sum())
    cand.sort(key=key)
    fc, fk = ctx.dim("function")
    cc, ck = ctx.dim("city")
    rank = {i: n + 1 for n, (i, _ch) in enumerate(cand)}

    def row(i, ch, reason=None):
        r, rec = rows_s[b[i]:b[i + 1]], recs[i]
        gr, fl, then, now = ch
        c = rec["codes"][0] if rec["codes"] else None
        at = (lambda k: _attr(ctx, k, c)) if c is not None else (lambda k: None)
        top = top_counts(fc[r], fk, 1)
        return {"company": rec["label"], "value": rec["value"], "spellings": [names[c_] for c_ in rec["codes"]][:12],
                "rank": rank.get(i), "not_ranked": reason, "roles": int(len(r)), "new_30d": int(ctx.newrow[r].sum()),
                "growth_30d": _r(gr), "growth_flag": fl, "before": then, "after": now,
                "funding_stage": at("funding_stage"), "sector": at("sector"), "employee_band": at("employee_band"),
                "focus": {"function": top[0][0], "share": _r(top[0][1] / len(r))} if top else None,
                "cities": [{"key": k, "roles": n} for k, n in top_counts(cc[r], ck, 3)],
                "hq": hq_obj(ctx, c) if c is not None else {"value": None, "basis": "sourced"}, "listed": at("listed")}
    out = {"ranked": len(cand), "min_roles": min_roles}
    if find:
        # Every employer we know by that name, ranked or not; one that is not says why.
        rows = []
        by_rec = {id(r): i for i, r in enumerate(recs)}
        for rec, _score in lm_search.lookup(ctx, find, 25):
            i = by_rec[id(rec)]
            if i in rank:
                rows.append(row(i, change(i)))
                continue
            if not rec["roles"]:
                reason = "no_open_roles"
            elif not cnt[i]:
                reason = "filtered_out"
            elif cnt[i] < min_roles:
                reason = "below_min_roles"
            else:
                reason = why(left[i][1])
            rows.append(row(i, change(i), reason))
        out["q"] = find
    else:
        rows = [row(i, ch) for i, ch in cand[:limit]]
    if _list(query, "sector") and "unknown" not in [v.lower() for v in _list(query, "sector")]:
        # What the sector filter itself removed: employers that pass everything else and have no sector on record.
        wide = parse_filters(ctx, conn, q2, skip=("sector",)).rows
        wide = wide[ctx.dim("sector")[0][wide] < 0]
        out["no_sector_removed"] = int((np.diff(grouped(wide)[1]) >= min_roles).sum())
    return sel.env(rows=rows, excluded=excl, growth_basis=growth_basis(sel.applied, g=g30), **out,
                   method=METHOD_ROLES + " One row per employer, its spellings together. Ranked by 30-day same-store growth; "
                   f"employers on a new board, with a thin base (< {min_base} roles) or not read on both days are counted in "
                   "`excluded`, not ranked. q= finds any employer we know and says in `not_ranked` why it is not. "
                   "private = funding data and no ticker.")


def lm_market_map(ctx, conn, query):
    kws = theme_keywords(_list(query, "kw"))
    if not kws:
        raise ValueError("kw= is required (skills, phrases or concept ids).")
    lm_jd.ensure(conn, kws)
    sel = parse_filters(ctx, conn, query)
    min_roles = _int(_q1(query, "min_roles"), 3, 1, 100000)
    sort = _q1(query, "sort", "roles")
    if sort not in ("roles", "focus", "growth", "new_30d"):
        raise ValueError("sort must be roles, focus, growth or new_30d.")
    limit = _int(_q1(query, "limit"), 50, 1, 200)
    m, info = theme_mask(ctx, kws)
    msel = np.flatnonzero(m & sel.mask & ctx.noagg)
    g30 = growth_window(conn, query, 30, sel.applied)
    names = ctx.ix.v_company.values
    allr = co_roles(ctx)
    mc = ctx.ix.company[msel].astype(np.int64)
    rows_s, b = by_group(msel, mc, ctx.C + 1)
    cnt = np.diff(b)
    cc, ck = ctx.dim("country")
    cand = [int(c) for c in np.flatnonzero(cnt >= min_roles)]
    def gr(c):
        return growth_for(g30, [names[c]]) if g30 else (None, "unobserved")
    sk = {"roles": lambda c: -cnt[c], "focus": lambda c: -cnt[c] / max(1, allr[c]),
          "growth": lambda c: -(gr(c)[0] if gr(c)[0] is not None else -9),
          "new_30d": lambda c: -int(ctx.newrow[rows_s[b[c]:b[c + 1]]].sum())}[sort]
    cand.sort(key=sk)
    gid, recs = employer_groups(ctx)
    out = []
    for c in cand[:limit]:
        r = rows_s[b[c]:b[c + 1]]
        lv = np.bincount(ctx.lvl[r], minlength=3)
        g, fl = gr(c)
        out.append({"company": names[c], "value": recs[gid[c]]["value"] if gid[c] >= 0 else names[c], "matching_roles": int(cnt[c]), "roles": int(allr[c]),
                    "focus": _r(cnt[c] / max(1, allr[c])), "theme_new_30d": int(ctx.newrow[r].sum()),
                    "growth_30d": _r(g), "growth_flag": fl,
                    "countries": [{"key": k, "roles": n} for k, n in top_counts(cc[r], ck, 3)],
                    "levels": {k: int(lv[i]) for i, k in enumerate(LEVELS)},
                    "listed": _attr(ctx, "listed", c), "ticker": _attr(ctx, "ticker", c),
                    "funding_stage": _attr(ctx, "funding_stage", c), "sector": _attr(ctx, "sector", c),
                    "hq": hq_obj(ctx, c)})
    return sel.env(keywords=kw_info(info, sel.mask), matching_roles=int(len(msel)), companies_total=len(cand),
                   growth_basis=growth_basis(sel.applied, beside_theme=True, g=g30),
                   rows=out, method=METHOD_ROLES + " focus = matching roles / all of the employer's live roles; "
                   "growth_30d is the employer's same-store change (growth_basis says of which roles), not the theme's.")


_ENTRANT_TITLE_SQL = """SELECT DISTINCT company FROM jobs_now WHERE company = ANY(%s) AND scraped_at < %s
    AND last_seen_at >= %s AND lower(title) ~ %s"""


def theme_entrants(ctx, conn, rows: np.ndarray, info: list, g: Optional[dict], skip: np.ndarray,
                   min_matches: int = 2, limit: int = 25) -> tuple:
    """([entrant], reason or None): employers that hire for the theme now and did not before.

    `rows` are the live rows under the filters, `info` theme_mask's keyword routes, `g` the 30-day
    growth map (an employer absent from it was not read at both ends), `skip` company codes to
    leave out. A keyword the tagger already knew before the window is judged "by tag": in no role on
    any day of the 60 days before the window (adopters.named_before). Any other keyword is judged
    "by title": in no title, open or closed since, of a posting still up in those 60 days. An
    employer that hired for the theme, closed the role and opened another is therefore not new.
    Description-only matches are not used: older descriptions were not kept, so "never before"
    cannot be checked."""
    import adopters
    if conn is None or not g:
        return [], "unobserved"
    if not g.get("since"):
        return [], g.get("flag") or "short_history"
    d0 = _dt.date.fromisoformat(g["since"])
    vocab = ctx.ix.v_skill.codes
    known = adopters.known_before(conn, [i["keyword"] for i in info if i["keyword"] in vocab], d0)
    tag, title = np.zeros(ctx.n, dtype=bool), np.zeros(ctx.n, dtype=bool)
    phrases = []
    for i in info:
        if i["keyword"] in known:
            tag[i["_rs"]] = True
        else:
            title[i["_rt"]] = True
            phrases.append(i["keyword"])
    title &= ~tag
    hit = rows[(tag | title)[rows]]
    rs, b = by_group(hit, ctx.ix.company[hit].astype(np.int64), ctx.C + 1)
    cnt, names = np.diff(b), ctx.ix.v_company.values
    cand = [int(c) for c in np.flatnonzero(cnt >= min_matches)
            if c < ctx.C and not skip[c] and names[c] in g["map"] and names[c] not in g["excl"]]
    nms = [names[c] for c in cand]
    old = adopters.named_before(conn, nms, sorted(known), d0)
    if phrases and nms:
        rx = "(^|[^a-z0-9])(" + "|".join(
            "[^a-z0-9]+".join(re.escape(w) for w in feed_index._TOKEN_RE.findall(p)) for p in phrases) + ")([^a-z0-9]|$)"
        with conn.cursor() as cur:
            cur.execute(_ENTRANT_TITLE_SQL, (nms, d0, d0 - _dt.timedelta(days=adopters.LOOKBACK), rx))
            old |= {r[0] for r in cur.fetchall()}
    conn.commit()
    out = []
    for c in sorted((c for c in cand if names[c] not in old), key=lambda c: (-cnt[c], names[c]))[:limit]:
        r = rs[b[c]:b[c + 1]]
        out.append({"company": names[c], "matching_roles": int(len(r)), "basis": "tag" if tag[r].any() else "title",
                    "first_seen": _day(int(ctx.ix.scraped[r].min())), "code": c})
    return out, None


def lm_radar(ctx, conn, query):
    import lm_pf
    names_q = lm_pf.parse_names(query)
    kws = theme_keywords(_list(query, "kw"))
    limit = _int(_q1(query, "limit"), 25, 1, 100)
    min_base = _int(_q1(query, "min_base"), 20, 1, 100000)
    sel = parse_filters(ctx, conn, query)
    ix = ctx.ix
    port = set()
    for r in lm_pf.resolve_all(ctx, conn, names_q):          # as the Portfolio page reads them
        if r["status"] == "matched":
            port.update(entity_codes(ctx, conn, r["value"]))
    min_match = _int(_q1(query, "min_matches"), 2, 1, 1000)
    pmask = np.zeros(ctx.C + 1, dtype=bool)
    pmask[list(port)] = True
    rows = sel.rows[ctx.noagg[sel.rows]]
    sv = ix.v_skill.values
    pskills = []
    if port:
        prow = rows[pmask[ix.company[rows]]]
        sc, _ = csr_take(ctx, prow)
        pskills = [k for k, _n in top_counts(sc, sv, 10, len(sv))] if len(sc) else []
    source = "kw"
    if not kws:
        if not pskills:
            raise ValueError("lm_radar needs kw= or companies= (the portfolio's top skills become the theme).")
        kws, source = pskills, "portfolio_top_skills"
    lm_jd.ensure(conn, kws)
    m, info = theme_mask(ctx, kws)
    g30 = growth_window(conn, query, 30, sel.applied)
    names = ix.v_company.values
    allr = co_roles(ctx)
    found, ent_why = theme_entrants(ctx, conn, rows, info, growth_window(conn, query, 30), pmask, min_match, limit)
    gid, recs = employer_groups(ctx)

    def val(c):
        return recs[gid[c]]["value"] if gid[c] >= 0 else names[c]
    ent_rows = []
    for e in found:
        c = e.pop("code")
        ent_rows.append({**e, "value": val(c), "roles": int(allr[c]), "listed": _attr(ctx, "listed", c),
                         "funding_stage": _attr(ctx, "funding_stage", c), "sector": _attr(ctx, "sector", c),
                         "hq": hq_obj(ctx, c), "ticker": _attr(ctx, "ticker", c)})
    contracting = []
    if g30:
        t, tk = ctx.co_attr("sector")
        okc = parse_filters(ctx, conn, query).mask
        livec = np.zeros(ctx.C + 1, dtype=bool)
        livec[ix.company[np.flatnonzero(okc & ctx.noagg)]] = True
        for nm, (bb, aa) in g30["map"].items():
            if bb < min_base or nm in g30["excl"] or aa > 0.7 * bb:
                continue
            cs = ix.v_company.codes.get(nm)
            if cs is None or not livec[cs]:
                continue
            contracting.append({"company": nm, "value": val(cs), "before": bb, "after": aa, "growth_30d": _r((aa - bb) / bb),
                                "in_portfolio": bool(pmask[cs]), "listed": _attr(ctx, "listed", cs),
                                "funding_stage": _attr(ctx, "funding_stage", cs), "sector": _attr(ctx, "sector", cs)})
        contracting.sort(key=lambda r: r["growth_30d"])
        contracting = contracting[:limit]
    # competitors hiring for the portfolio's top skills (outside the portfolio)
    overlap = []
    if pskills:
        om = np.zeros(ctx.n, dtype=bool)
        for s in pskills:
            om[ctx.skill_rows(s)] = True
        orows = np.flatnonzero(om & sel.mask & ctx.noagg)
        orows = orows[~pmask[ix.company[orows]]]
        oc = ix.company[orows].astype(np.int64)
        rs, bb = by_group(orows, oc, ctx.C + 1)
        cnt = np.diff(bb)
        for c in np.argsort(-cnt, kind="stable")[:limit]:
            if cnt[c] <= 0:
                break
            r = rs[bb[c]:bb[c + 1]]
            sc, _ = csr_take(ctx, r)
            cn = np.bincount(sc, minlength=len(sv)) if len(sc) else np.zeros(len(sv), dtype=np.int64)
            gr, fl = growth_for(g30, [names[c]]) if g30 else (None, "unobserved")
            overlap.append({"company": names[c], "value": val(int(c)), "overlap_roles": int(cnt[c]),
                            "skills": [{"skill": sv[i], "roles": int(cn[i])} for i in
                                       sorted((ix.v_skill.codes[s] for s in pskills), key=lambda i: -cn[i])[:3] if cn[i]],
                            "roles": int(allr[c]), "growth_30d": _r(gr), "growth_flag": fl, "listed": _attr(ctx, "listed", int(c)),
                            "ticker": _attr(ctx, "ticker", int(c))})
    return sel.env(theme={"keywords": kws, "source": source}, keywords=kw_info(info, sel.mask), entrants=ent_rows,
                   entrants_blank=ent_why, min_matches=min_match,
                   growth_basis=growth_basis(sel.applied, beside_theme=True, g=g30),
                   contracting=contracting, overlap=overlap,
                   method=METHOD_ROLES + f" entrants: {min_match} or more matching roles open now and none in the 60 days before the "
                   "30-day window, on a board we read at both ends. By tag: no role on any of those days carried the "
                   "skill. By title: no title, closed since or not, had the phrase. contracting: same-store open roles down 30% or more over 30 days. "
                   "overlap: employers outside the portfolio hiring for its top skills.")


# ---------------------------------------------------------------------------------------
ENDPOINTS = {
    "lm_meta": lm_meta, "lm_breakdown": lm_breakdown, "lm_skills": lm_skills, "lm_concepts": lm_concepts,
    "lm_employers": lm_employers, "lm_flow": lm_flow, "lm_region": lm_region,
    "lm_regions": lm_regions, "lm_fdi": lm_fdi, "lm_clusters": lm_clusters, "lm_portfolio": lm_portfolio,
    "lm_peers": lm_peers, "lm_company": lm_company, "lm_changes": lm_changes, "lm_screener": lm_screener, "lm_market_map": lm_market_map, "lm_radar": lm_radar,
    "lm_search": lm_search, "lm_concept_check": lm_concept_check, "lm_skill_tree": lm_skill_tree, "lm_resolve": lm_resolve, "lm_portfolio_skills": lm_portfolio_skills,
}
TTL = {"lm_meta": 1800, "lm_flow": 1800}


def compute(conn, sub: str, query: dict, ix) -> dict:
    """The answer for /api/intel/<sub> (sub in ENDPOINTS) from the live FeedIndex `ix`."""
    if sub not in ENDPOINTS:
        raise LookupError(f"Unknown endpoint {sub!r}.")
    if ix is None:
        raise NotReady("index_not_ready")
    ctx = get_ctx(ix, conn)
    return ENDPOINTS[sub](ctx, conn, query)


# Universities workspace endpoints live in labour_market_edu.py (it imports this module, so it
# registers itself last).
import labour_market_edu  # noqa: E402,F401  (registers its endpoints into ENDPOINTS)
import lm_roles  # noqa: E402,F401  (the evidence drawer's endpoint, shared by every audience)
import labour_market_gov  # noqa: E402  (lm_coverage, and the panel side of lm_region and lm_fdi)
