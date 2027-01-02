import re
from typing import Dict, Any, Tuple, List

# ---------------------------------------------------------------------------
# UNIVERSAL OFF-CAMPUS PLUGGABLE SECTOR ADAPTERS ENGINE
# ---------------------------------------------------------------------------

INTERN_KEYWORDS = re.compile(r"\b(intern|internship|co-op|placement|trainee|apprentice|summer|fellow)\b", re.IGNORECASE)
FOUNDING_KEYWORDS = re.compile(r"\b(founding)\b", re.IGNORECASE)


# Company Name Cleaning Function
COMPANY_SUFFIX_RE = re.compile(
    r"\s+\b(india|pvt\s+ltd|private\s+limited|llc|inc|gmbh|corp|corporation|ltd|limited|co|technologies|solutions|services|group|holdings)\b.*$",
    re.IGNORECASE
)

def clean_company_name(company: str) -> str:
    """Cleans geographical and legal suffixes from company names (e.g. 'Qualcomm India' -> 'Qualcomm')."""
    if not company or company == "Unknown":
        return company
    cleaned = COMPANY_SUFFIX_RE.sub("", company).strip()
    return cleaned if cleaned else company

# Domain-specific priority keyword matchers
DOMAIN_MATCHERS = {
    # Terms that moved to the sub-domain matchers above were removed here (embedded,
    # firmware, ml, ai, data engineer/science, devops, cloud, security, cybersecurity,
    # infrastructure). Leaving them in both would have every such title match two domains
    # at the same title position, where the tie-break is dict order rather than anything
    # meaningful.
    "tech": re.compile(r"\b(software|swe|sde|systems|backend|frontend|fullstack|compiler|kernel|fpga|hdl|robotics|developer|programmer|digital\s+verification|asic|rtl|web\s+develop\w*|mobile\s+develop\w*|android|ios|qa\s+engineer|test\s+engineer|sdet)\b", re.IGNORECASE),
    "finance": re.compile(r"\b(quant|quantitative|trader|trading|hft|derivatives|portfolio|equity\s+research|fixed\s+income|investment\s+banking|m&a|valuation|market\s+maker|finance|financial|accounting|accountant|audit|auditor|tax|treasury|controller|banking|banker|risk|underwriter|credit|actuary)\b", re.IGNORECASE),
    # Hands-on clinical job titles were missing entirely, so "Registered Nurse - ICU",
    # "Physician, Radiologist" and "Behavioral Health Clinician" all fell through to the
    # tech default. These are the titles that actually appear on hospital/pharma careers
    # pages, not just the research-side terms.
    "life_sciences": re.compile(r"\b(bioinformatics|computational\s+biology|genomics|clinical|clinician|medical|pharma|pharmaceutical|biotech|drug\s+discovery|biostatistician|microbiology|chemistry|chemist|biologist|laboratory|lab\s+technician|regulatory\s+affairs|healthcare|nurse|nursing|physician|surgeon|dentist|dental|pharmacist|therapist|therapy|radiolog\w*|paramedic|veterinar\w*|midwife|phlebotom\w*|sonograph\w*|dietitian|nutritionist|oncolog\w*|cardiolog\w*|neurolog\w*|pediatric\w*|psychiatr\w*|anesthe\w*|patient\s+care|caregiver|medical\s+assistant|epidemiolog\w*)\b", re.IGNORECASE),
    "law_policy": re.compile(r"\b(legal|paralegal|law|public\s+policy|legislative|regulatory|compliance|counsel|patent|attorney|litigation|contracts|privacy|ethics)\b", re.IGNORECASE),
    "design_media": re.compile(r"\b(ui/ux|ux|product\s+design|visual\s+design|graphic\s+design|motion\s+design|animator|copywriter|video\s+producer|3d\s+artist|designer|creative|content|brand|art\s+director)\b", re.IGNORECASE),
    "consulting": re.compile(r"\b(management\s+consulting|strategy|corporate\s+strategy|advisory|engagement\s+manager|restructuring|consultant|consulting|transformation|business\s+analyst)\b", re.IGNORECASE),
    # Frontline/warehouse titles were the single biggest miscategorisation into tech
    # (~400 live rows: "Packer", "Material Handler", "Fleet Driver & Transportation").
    # NB "driver" is deliberately only matched in multi-word transport senses - a bare
    # \bdriver\b also matches "Linux Device Driver Engineer" (measured: 23% of titles
    # containing "driver" are the tech sense).
    "operations": re.compile(r"\b(supply\s+chain|logistics|procurement|inventory|fulfillment|manufacturing|plant\s+operations|qa/qc|facility|facilities|buyer|warehouse|operations|ops|ehs|quality\s+assurance|material\s+handler|forklift|picker|packer|palletiz\w*|loader|dispatcher|courier|(?:delivery|truck|cdl|fleet|bus|van|forklift|route)\s+driver|driver\s*&\s*transport\w*|millwright|assembler|fabricator|machinist|welder|maintenance\s+technician|janitor|custodian|housekeep\w*|groundskeep\w*|security\s+(?:guard|officer|patrol|screener|escort|agent|attendant))\b", re.IGNORECASE),
    # Marketing had no matcher at all, so ~1,100 live marketing roles scattered into
    # business/tech and the UI's "Marketing" filter chip could never match anything.
    "marketing": re.compile(r"\b(marketing|seo|sem|growth\s+marketing|demand\s+gen\w*|brand\s+manager|content\s+strateg\w*|social\s+media|communications|copywrit\w*|public\s+relations|pr\s+manager|campaign\s+manager)\b", re.IGNORECASE),
    # "product manager" moved to the dedicated "product" domain.
    "business": re.compile(r"\b(growth|business\s+ops|product\s+marketing|account\s+executive|bdr|sdr|revops|sales|account\s+manager|commercial|customer\s+success|business\s+development)\b", re.IGNORECASE),
}

# ---------------------------------------------------------------------------
# TECH SUB-DOMAINS
# ---------------------------------------------------------------------------
# "tech" was one bucket holding 93,586 rows - half the entire index - so a user looking
# for security work, data work or AI work had exactly one chip ("Software") that returned
# all of it. These split that bucket. They are declared *before* the generic matchers
# below so that on an equal title-position tie they win over "tech"; the generic "tech"
# pattern also had its overlapping terms (embedded/firmware, ml/ai, data engineer/science,
# devops/cloud, security) removed, so the two can't both claim the same title at the same
# position.
_SUBDOMAIN_MATCHERS = {
    "ai_ml": re.compile(
        r"\b(machine\s+learning|deep\s+learning|neural\s+network\w*|nlp|natural\s+language\s+processing|"
        r"computer\s+vision|llm|large\s+language\s+model\w*|generative\s+ai|genai|mlops|"
        r"ml\s+engineer\w*|ai\s+engineer\w*|ai/ml|ml/ai|reinforcement\s+learning|"
        r"speech\s+recognition|recommendation\s+system\w*|prompt\s+engineer\w*)\b", re.I),
    "data": re.compile(
        r"\b(data\s+engineer\w*|data\s+scien\w+|data\s+analy\w+|data\s+architect\w*|data\s+platform|"
        r"data\s+warehous\w*|data\s+governance|data\s+quality|analytics\s+engineer\w*|"
        r"business\s+intelligence|etl|elt|big\s+data|dbt|databricks|snowflake|"
        r"database\s+administrator|dba|data\s+steward)\b", re.I),
    # The negative lookahead keeps physical-security roles ("Security Guard", "Security
    # Officer") in operations where they belong - they share only the word.
    "security": re.compile(
        r"\b(cyber\s?security|infosec|information\s+security|appsec|application\s+security|"
        r"penetration\s+test\w*|pentest\w*|red\s+team|blue\s+team|soc\s+analyst|"
        r"threat\s+intel\w*|vulnerability\s+(?:management|analyst|research)|incident\s+response|"
        r"cryptograph\w+|identity\s+and\s+access|zero\s+trust|siem|"
        r"security(?!\s+(?:guard|officer|patrol|screener|escort|agent|attendant)))\b", re.I),
    "embedded": re.compile(
        r"\b(embedded|firmware|rtos|bare[-\s]metal|microcontroller|device\s+driver\w*|"
        r"bootloader|mcu|board\s+support|bsp|can\s+bus|autosar|zephyr|freertos)\b", re.I),
    "devops_cloud": re.compile(
        r"\b(devops|sre|site\s+reliability|platform\s+engineer\w*|cloud\s+engineer\w*|"
        r"cloud\s+architect\w*|cloud\s+infrastructure|kubernetes|k8s|terraform|"
        r"infrastructure\s+engineer\w*|ci/cd|observability|sysadmin|"
        r"systems?\s+administrator)\b", re.I),
    "product": re.compile(
        r"\b(product\s+manager\w*|product\s+owner\w*|product\s+management|"
        r"technical\s+program\s+manager|group\s+product\s+manager)\b", re.I),
    # Deliberately excludes a bare "phd": plenty of ordinary postings mention a PhD as a
    # qualification without being research roles.
    "research": re.compile(
        r"\b(research\s+scientist\w*|research\s+engineer\w*|applied\s+scientist\w*|"
        r"post[-\s]?doc\w*|research\s+fellow\w*|research\s+associate\w*|research\s+intern\w*|"
        r"research\s+assistant\w*)\b", re.I),
}


# ---------------------------------------------------------------------------
# NON-ENGLISH VOCABULARY
# ---------------------------------------------------------------------------
# Measured on the live index: 9,966 titles are written in a non-English script or carry
# diacritics, and 8,255 of them (83%) sat in "tech" - not because they were classified as
# tech, but because *nothing matched* and "tech" was the fallback. A Spanish nurse
# ("Enfermero/a"), a Spanish lawyer ("Abogado Corporativo"), a French accountant
# ("Comptable") and a German salesperson ("Vertriebsmitarbeiter") were all filed as
# software engineers. Same class of bug as the location classifier's old "remote"
# default: a default wearing a classification's clothes.
_CJK_RE = re.compile(r"[぀-ヿ一-鿿가-힯]")

INTL_DOMAIN_TERMS = {
    "tech": [
        # es / pt / fr / de / it / nl
        "desarrollador", "desarrolladora", "programador", "informático", "informatica",
        "desenvolvedor", "desenvolvedora", "programação",
        "développeur", "développeuse", "informatique", "logiciel",
        "softwareentwickler", "entwickler", "entwicklerin", "programmierer", "informatik",
        "sviluppatore", "ontwikkelaar", "programista", "oprogramowania",
        # cjk
        "ソフトウェア", "エンジニア", "開発", "開発者", "软件", "工程师", "开发",
        "소프트웨어", "엔지니어", "개발자",
    ],
    "data": ["datos", "données", "daten", "dados", "データ", "데이터", "数据"],
    "ai_ml": [
        "inteligencia artificial", "aprendizaje automático", "intelligence artificielle",
        "apprentissage automatique", "künstliche intelligenz", "maschinelles lernen",
        "inteligência artificial", "機械学習", "人工知能", "인공지능", "머신러닝",
        "人工智能", "机器学习",
    ],
    "security": [
        "seguridad", "sécurité", "sicherheit", "segurança", "sicurezza", "beveiliging",
        "セキュリティ", "보안", "网络安全", "信息安全",
    ],
    "life_sciences": [
        "enfermero", "enfermera", "enfermería", "médico", "medica", "farmacéutico",
        "enfermagem", "enfermeiro", "médica", "farmacêutico",
        "infirmier", "infirmière", "médecin", "pharmacien", "soignant",
        "krankenpfleger", "krankenschwester", "pflegefachkraft", "pflege", "arzt", "ärztin",
        "apotheker", "infermiere", "medico", "verpleegkundige",
        "看護", "看護師", "医師", "薬剤師", "간호", "간호사", "의사", "护士", "医生", "药剂师",
    ],
    "law_policy": [
        "abogado", "abogada", "jurídico", "juridico", "cumplimiento", "advogado",
        "avocat", "juriste", "juridique", "conformité",
        "rechtsanwalt", "jurist", "recht", "avvocato", "legale",
        "弁護士", "法務", "변호사", "법무", "律师", "法务",
    ],
    "finance": [
        "contable", "contador", "contabilidad", "financiero", "finanzas", "auditoría",
        "contabilidade", "contador", "financeiro", "fiscalidade",
        "comptable", "comptabilité", "financier", "trésorerie",
        "buchhalter", "buchhaltung", "finanzen", "wirtschaftsprüfer", "steuerberater",
        "contabile", "finanza", "boekhouder",
        "会計", "経理", "財務", "회계", "재무", "财务", "会计",
    ],
    "design_media": [
        "diseñador", "diseñadora", "diseño", "gráfico", "designer gráfico", "redator",
        "graphiste", "rédacteur", "conception",
        "gestalter", "grafiker", "redakteur", "grafico",
        "デザイナー", "デザイン", "디자이너", "디자인", "设计师", "设计",
    ],
    "operations": [
        "almacén", "almacen", "logística", "logistica", "producción", "mantenimiento",
        "armazém", "manutenção", "produção",
        "logistique", "entrepôt", "entretien", "production", "magasinier",
        "lager", "logistik", "produktion", "wartung", "instandhaltung", "lagerist",
        "magazzino", "manutenzione", "magazijn", "magazyn",
        "物流", "倉庫", "生産", "保全", "물류", "창고", "생산", "설비", "仓库", "生产",
    ],
    "business": [
        "ventas", "vendedor", "comercial", "atención al cliente",
        "vendas", "vendedor", "atendimento",
        "vente", "vendeur", "commercial", "service client",
        "vertrieb", "verkauf", "verkäufer", "kundenservice", "kundenbetreuung",
        "vendite", "verkoop",
        "営業", "販売", "영업", "판매", "销售",
    ],
    "marketing": [
        "mercadotecnia", "mercadeo", "publicidad", "comunicación",
        "publicidade", "comunicação", "publicité", "communication",
        "werbung", "kommunikation", "marketingowy",
        "マーケティング", "마케팅", "市场营销", "营销",
    ],
    "hr_people": [
        "recursos humanos", "reclutador", "selección de personal",
        "ressources humaines", "recrutement", "recruteur",
        "personalwesen", "personalreferent", "recruiter", "personalabteilung",
        "risorse umane", "rekrutacja",
        "人事", "採用", "인사", "채용", "人力资源", "招聘",
    ],
    "consulting": [
        "consultor", "consultoría", "consultoria", "conseil", "consultant",
        "berater", "beraterin", "beratung", "consulente", "doradca",
        "コンサルタント", "컨설턴트", "顾问",
    ],
    "hardware_engineering": [
        "eléctrico", "electricista", "mecánico", "electrónica",
        "elétrico", "mecânico", "eletrônica",
        "électrique", "mécanicien", "électronique",
        "elektroniker", "elektrotechnik", "mechaniker", "maschinenbau", "elektriker",
        "elettrico", "meccanico",
        "電気", "機械", "電子", "전기", "기계", "电气", "机械", "电子",
    ],
}


# ---------------------------------------------------------------------------
# SUPPLEMENTARY ENGLISH VOCABULARY
# ---------------------------------------------------------------------------
# Derived by measurement, not guesswork: after the sub-domain split, 53,442 live rows fell
# to `unspecified`, and counting the most frequent tokens in those titles showed they were
# overwhelmingly ordinary roles the patterns simply never named - "Full Stack Engineer"
# (the pattern had `fullstack` but not `full stack`), "Network Engineer", "Pharmacy
# Technician", "Customer Service Representative", "Design Verification Engineer".
# Replacing "everything unknown is tech" with "everything unknown is unclassified" is only
# an improvement if the unknown pile is genuinely small.
#
# These are regex fragments, not literals, and are appended to the domain's existing
# pattern the same way the international terms are.
SUPPLEMENTARY_EN_TERMS = {
    "tech": [
        r"full[-\s]?stack", r"network\s+engineer\w*", r"systems?\s+engineer\w*",
        r"applications?\s+(?:engineer\w*|developer\w*|analyst\w*)",
        r"integration\s+engineer\w*", r"automation\s+engineer\w*",
        r"solutions?\s+(?:architect\w*|engineer\w*)", r"software\s+architect\w*",
        r"technical\s+(?:lead|architect\w*)", r"support\s+engineer\w*",
        r"microservices?", r"scrum\s+master", r"sdet\b",
    ],
    "devops_cloud": [
        r"\bcloud\b", r"platform\s+(?:architect\w*|ops|operations)",
    ],
    # The lookahead keeps "Data Center Technician" out - that's a facilities role that
    # shares only the word.
    "data": [r"\bdata\b(?!\s*(?:cent(?:er|re)|hall))"],
    "hardware_engineering": [
        r"design\s+verification", r"verification\s+engineer\w*", r"validation\s+engineer\w*",
        r"silicon", r"analog", r"power\s+(?:electronics|engineer\w*|systems?)",
        r"design\s+engineer\w*", r"controls?\s+engineer\w*", r"equipment\s+engineer\w*",
        r"process\s+engineer\w*", r"test\s+technician", r"\bmechanic\b",
    ],
    "operations": [
        r"\boperator\w*", r"\bmaintenance\b", r"\bsupervisor\w*",
        r"quality\s+(?:engineer\w*|technician|inspector|control|specialist)",
        r"field\s+service", r"service\s+technician", r"\bassembly\b",
        r"production\s+(?:operator|supervisor|associate|technician|planner|manager)",
        r"store\s+(?:manager|associate|lead)", r"shift\s+(?:lead|supervisor)",
        r"inspector\b", r"shipping|receiving",
    ],
    "business": [
        r"customer\s+(?:service|support|care|experience|success)",
        r"client\s+(?:advisor|partner|executive|manager|director|service)",
        r"account\s+(?:executive|director|representative)", r"sales\s+representative",
        r"business\s+partner", r"service\s+desk", r"help\s?desk",
        r"(?:contact|call)\s+cent(?:er|re)", r"branch\s+(?:manager|leader)",
        r"territory\s+manager", r"\brelationship\s+manager",
    ],
    "product": [r"product\s+(?:analyst|specialist|lead|director|designer)?", r"program\s+manager"],
    # No bare "scientist": it is ambiguous and, sitting at position 0, beat more specific
    # matches later in the title - "Scientist, Data Science" classified as research rather
    # than data. The qualified forms (research/applied scientist) are in the base pattern.
    "research": [r"\bresearcher\w*"],
    "marketing": [r"marketeer\w*", r"\bmarketer\w*"],
    "consulting": [r"enterprise\s+architect\w*"],
    "life_sciences": [r"\bpharmacy\b", r"\bdentistry\b", r"\bmedic\w+", r"\bcare\s+(?:worker|assistant)"],
    "hr_people": [r"\btrainer\w*", r"\binstructor\w*", r"\blearning\s+(?:partner|specialist)"],
}

# A second measured pass over what was still unclassified after the batch above. This is
# where the additions stop: the remainder is a genuine long tail - requisition numbers
# ("COR034541 JR10009256"), domain-free titles ("Team Lead"), and rows that aren't jobs at
# all ("Join our talent network") - and more patterns would start inventing signal rather
# than reading it.
SUPPLEMENTARY_EN_TERMS.setdefault("hardware_engineering", []).extend([
    r"\boptical\b", r"\bphotonic\w*", r"\belectronic\w*", r"\bthermal\b",
    r"\bsemiconductor\w*", r"\bpcb\b", r"\bthin\s+film", r"\bfabrication\b",
    r"\bcad\s+engineer\w*", r"\bmodeling\s*&?\s*simulation", r"\bproject\s+engineer\w*",
])
SUPPLEMENTARY_EN_TERMS.setdefault("security", []).extend([r"\bthreat\s+detection", r"\baccess\s+management"])
SUPPLEMENTARY_EN_TERMS.setdefault("operations", []).extend([
    r"\bdangerous\s+goods", r"\bsafety\b", r"\bmodule\s+equipment",
])
SUPPLEMENTARY_EN_TERMS.setdefault("tech", []).extend([
    r"\bsalesforce\b", r"\bsap\b", r"\berp\b", r"\bdevsecops\b",
])


def _extend_with_supplementary(matchers: dict) -> dict:
    out = {}
    for domain, pattern in matchers.items():
        extra = SUPPLEMENTARY_EN_TERMS.get(domain)
        if extra:
            out[domain] = re.compile(
                pattern.pattern + "|" + "|".join(f"(?:{e})" for e in extra), re.I)
        else:
            out[domain] = pattern
    return out


def _intl_alternation(terms) -> str:
    """Regex alternation for non-English keywords.

    CJK terms get no `\\b` anchors: Chinese, Japanese and Korean are written without
    spaces, so a word boundary next to a CJK character never matches what you meant.

    Latin terms get a leading `\\b` but a trailing `\\w*`, not a closing `\\b`. German
    compounds ("Vertriebsmitarbeiter" contains "vertrieb", "Krankenpflegerin" contains
    "krankenpfleger") and Romance languages inflect for gender and number, so a closing
    boundary misses most real titles - measured, it matched none of Vertriebsmitarbeiter,
    Krankenpflegerin, Buchhalterin, Personalreferent or "Diseñadores Gráficos". The
    leading boundary still stops a term firing inside an unrelated word.
    """
    latin, cjk = [], []
    for t in terms:
        (cjk if _CJK_RE.search(t) else latin).append(re.escape(t))
    parts = []
    if latin:
        parts.append(r"\b(?:" + "|".join(latin) + r")\w*")
    if cjk:
        parts.append("(?:" + "|".join(cjk) + ")")
    return "|".join(parts)


def _extend_with_intl(matchers: dict) -> dict:
    """Append each domain's non-English vocabulary to its existing pattern.

    Appending to `.pattern` rather than rewriting the matchers by hand keeps the tuned
    English regexes (negative lookaheads, the deliberately narrow "driver" senses) exactly
    as they are - there is no second copy of them to drift.
    """
    out = {}
    for domain, pattern in matchers.items():
        terms = INTL_DOMAIN_TERMS.get(domain)
        if terms:
            out[domain] = re.compile(pattern.pattern + "|" + _intl_alternation(terms), re.I)
        else:
            out[domain] = pattern
    return out


# The live matcher set. Sub-domains first so they win a same-position tie against the
# generic buckets, then the originals - all extended with their non-English vocabulary.
# hierarchical_tagger imports this, so the ingest classifier and sector_adapters can never
# disagree about what a domain means.
DOMAIN_MATCHERS = _extend_with_supplementary(
    _extend_with_intl({**_SUBDOMAIN_MATCHERS, **DOMAIN_MATCHERS}))


def classify_primary_domain(title: str, description: str = "") -> str:
    """Classify a job title into a single primary domain.

    Ties are broken by earliest match position, matching
    `hierarchical_tagger.tag_job_hierarchical` - a title names the role first and its
    subject matter after, so the earlier match is the head noun ("Bioinformatics
    Scientist" is life sciences, not research).

    This used to return the first match in *dict order*, which silently disagreed with the
    ingest classifier whenever a title matched two domains. That went unnoticed only
    because the dict happened to be ordered favourably; adding the tech sub-domains ahead
    of the generic ones changed the order and "Bioinformatics Scientist" started coming
    back as research from this function while the ingest path still said life_sciences.
    Two implementations of one rule, exactly the drift this codebase keeps paying for.
    """
    text = f"{title} {description}".lower()

    best_domain, best_pos = None, None
    for domain_id, pattern in DOMAIN_MATCHERS.items():
        m = pattern.search(text)
        if not m:
            continue
        if best_pos is None or m.start() < best_pos:
            best_domain, best_pos = domain_id, m.start()

    return best_domain or "business"


SENIOR_EXCLUDES = re.compile(
    r"\b("
    r"senior|sr|staff|principal|lead|director|manager|mgr|vp|vice\s+president|head\s+of|chief|"
    r"managing\s+director|partner|global\s+head|executive|controller|expert|architect|"
    r"5\+?\s*years?|6\+?\s*years?|7\+?\s*years?|8\+?\s*years?|10\+?\s*years?"
    r")\b",
    re.IGNORECASE,
)

JUNIOR_KEYWORDS = re.compile(r"\b(junior|jr|entry|associate|graduate|1-2\s*years?|0-2\s*years?|1-3\s*years?|level\s*1|level\s*i|analyst\s*1|engineer\s*1|specialist\s*1)\b", re.IGNORECASE)
MID_KEYWORDS = re.compile(r"\b(mid|level\s*2|level\s*ii|level\s*3|level\s*iii|sde\s*2|swe\s*ii|3-5\s*years?|4-6\s*years?|experienced|specialist\s*2|analyst\s*2|engineer\s*2)\b", re.IGNORECASE)

def classify_role_level(title: str) -> str:
    """Classifies role level into internship, new_grad, or founding_engineer."""
    if INTERN_KEYWORDS.search(title):
        return "internship"
    if FOUNDING_KEYWORDS.search(title):
        return "founding_engineer"
    return "new_grad"

def classify_exp_level(title: str) -> str:
    """Classifies experience level into internship, new_grad, junior, mid, senior."""
    if INTERN_KEYWORDS.search(title):
        return "internship"
    if SENIOR_EXCLUDES.search(title):
        return "senior"
    if MID_KEYWORDS.search(title):
        return "mid"
    if JUNIOR_KEYWORDS.search(title):
        return "junior"
    return "new_grad"


# Comprehensive Top 100 Global Economies Location Classification Engine
TOP_100_COUNTRY_MATCHERS = {
    "us": re.compile(r"\b(us|usa|united\s+states|san\s+francisco|sf|new\s+york|nyc|austin|seattle|boston|chicago|los\s+angeles|la|san\s+jose|sunnyvale|santa\s+clara|palo\s+alto|mountain\s+view|atlanta|dallas|denver|california|texas|washington|massachusetts|virginia|georgia|florida)\b", re.I),
    "india": re.compile(r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|chennai|noida|gurugram|gurgaon|delhi|ncr|kolkata|ahmedabad|gift\s+city)\b", re.I),
    "uk": re.compile(r"\b(uk|united\s+kingdom|london|cambridge|oxford|edinburgh|manchester|bristol|birmingham|leeds|glasgow|england|scotland)\b", re.I),
    "ca": re.compile(r"\b(canada|toronto|vancouver|montreal|ottawa|calgary|waterloo)\b", re.I),
    "de": re.compile(r"\b(germany|berlin|munich|frankfurt|hamburg|cologne|stuttgart)\b", re.I),
    "fr": re.compile(r"\b(france|paris|lyon|marseille|toulouse)\b", re.I),
    "jp": re.compile(r"\b(japan|tokyo|osaka|kyoto|yokohama)\b", re.I),
    "au": re.compile(r"\b(australia|sydney|melbourne|brisbane|perth|canberra)\b", re.I),
    "sg": re.compile(r"\b(singapore|sg)\b", re.I),
    "ch": re.compile(r"\b(switzerland|zurich|geneva|basel|lausanne)\b", re.I),
    "nl": re.compile(r"\b(netherlands|amsterdam|rotterdam|utrecht|eindhoven)\b", re.I),
    "se": re.compile(r"\b(sweden|stockholm|gothenburg|malmo)\b", re.I),
    "kr": re.compile(r"\b(south\s+korea|korea|seoul|busan|incheon)\b", re.I),
    "ae": re.compile(r"\b(uae|united\s+arab\s+emirates|dubai|abu\s+dhabi)\b", re.I),
    "sa": re.compile(r"\b(saudi\s+arabia|riyadh|jeddah)\b", re.I),
    "br": re.compile(r"\b(brazil|sao\s+paulo|rio\s+de\s+janeiro)\b", re.I),
    "mx": re.compile(r"\b(mexico|mexico\s+city|monterrey|guadalajara)\b", re.I),
    "es": re.compile(r"\b(spain|madrid|barcelona|valencia)\b", re.I),
    "it": re.compile(r"\b(italy|milan|rome|turin)\b", re.I),
    "ie": re.compile(r"\b(ireland|dublin|cork|galway)\b", re.I),
    "pl": re.compile(r"\b(poland|warsaw|krakow|wroclaw)\b", re.I),
    "il": re.compile(r"\b(israel|tel\s+aviv|jerusalem|haifa)\b", re.I),
    "dk": re.compile(r"\b(denmark|copenhagen|aarhus)\b", re.I),
    "no": re.compile(r"\b(norway|oslo|bergen)\b", re.I),
    "fi": re.compile(r"\b(finland|helsinki|espoo)\b", re.I),
    "at": re.compile(r"\b(austria|vienna|salzburg)\b", re.I),
    "be": re.compile(r"\b(belgium|brussels|antwerp)\b", re.I),
    "pt": re.compile(r"\b(portugal|lisbon|porto)\b", re.I),
    "nz": re.compile(r"\b(new\s+zealand|auckland|wellington)\b", re.I),
    "za": re.compile(r"\b(south\s+africa|johannesburg|cape\s+town)\b", re.I),
    "tw": re.compile(r"\b(taiwan|taipei|hsinchu)\b", re.I),
    "id": re.compile(r"\b(indonesia|jakarta|bali)\b", re.I),
    "my": re.compile(r"\b(malaysia|kuala\s+lumpur|penang)\b", re.I),
    "vn": re.compile(r"\b(vietnam|ho\s+chi\s+minh|hanoi)\b", re.I),
    "th": re.compile(r"\b(thailand|bangkok)\b", re.I),
    "ph": re.compile(r"\b(philippines|manila|cebu)\b", re.I),
    "remote": re.compile(r"\b(remote|worldwide|global|anywhere|distributed|virtual|work\s+from\s+home)\b", re.I)
}

# --- Location classification -------------------------------------------------------
#
# The previous implementation matched a hardcoded city list anywhere in the string and
# fell back to "remote". Measured against 46,795 live rows that was wrong in both
# directions, badly:
#
#   FALSE NEGATIVES - 32.8% of all jobs landed in "remote", most of them on-site US
#   roles whose city simply wasn't on the list: 'Hawthorne, CA' (800 rows), 'Bastrop, TX'
#   (622), 'Redmond, WA' (468), 'Starbase, TX' (392). There were no US state codes at all.
#
#   FALSE POSITIVES - bare city names are ambiguous and the first dict entry won:
#   'Cambridge, MA' -> uk, 'Birmingham, AL' -> uk, 'Manchester, NH' -> uk,
#   'Dublin, OH' -> ie, 'Sydney, Nova Scotia' -> au, and 'La Defense, France' -> us
#   because the US pattern contained the bare token "la".
#
# Both matter to a job seeker filtering by market: they lose real matches *and* get shown
# roles on the wrong continent.
#
# The rewrite reads a location the way it is actually written - most specific signal
# first - and, critically, distinguishes "we don't know" from "this is remote". Treating
# unknown as remote is what made a third of the index look location-free.

# US towns whose names are also country names, and which appear in real job feeds.
# Deliberately a short explicit list rather than a general rule - see the comment in
# classify_market_location_scope() for the 646-row misfire the general version caused.
# Only consulted when the very next token is a US state, so 'Mexico, DF' or
# 'Peru, Lima' are untouched.
# Two-word places whose last word is a country somewhere else. Every New Mexico role that did not
# also say "US" was filed under Mexico until 1 January 2027.
_NOT_THE_LAST_WORD = {"new mexico", "nuevo mexico", "new england"}
US_TOWNS_NAMED_AFTER_COUNTRIES = {
    "holland", "jordan", "mexico", "chile", "lebanon", "peru", "china", "denmark",
    "norway", "poland", "cuba", "egypt", "sweden", "wales", "ghana", "malta",
}

US_STATE_CODES = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id", "il", "in",
    "ia", "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt", "ne", "nv",
    "nh", "nj", "nm", "ny", "nc", "nd", "oh", "ok", "or", "pa", "ri", "sc", "sd", "tn",
    "tx", "ut", "vt", "va", "wa", "wv", "wi", "wy", "dc",
}
US_STATE_NAMES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa",
    "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan",
    "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada",
    "new hampshire", "new jersey", "new mexico", "new york", "north carolina",
    "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania", "rhode island",
    "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "west virginia", "wisconsin", "wyoming",
    "district of columbia",
}

# Canadian provinces, so 'Sydney, Nova Scotia' and 'Ontario, ON' stop reading as Australia.
CA_PROVINCES = {
    "ab", "bc", "mb", "nb", "nl", "ns", "nt", "nu", "on", "pe", "qc", "sk", "yt",
    "alberta", "british columbia", "manitoba", "new brunswick", "newfoundland",
    "nova scotia", "ontario", "prince edward island", "quebec", "saskatchewan", "yukon",
}

# Country names / ISO-2 codes -> our market code. ISO-2 is included because several ATS
# feeds prefix the country ('CN,Shanghai-B49', 'RO,Iasi' are both real live values that
# used to classify as "remote").
COUNTRY_ALIASES = {
    "united states": "us", "usa": "us", "u.s.": "us", "u.s.a.": "us", "america": "us", "us": "us",
    "india": "india", "bharat": "india", "in": "india",
    "united kingdom": "uk", "great britain": "uk", "england": "uk", "scotland": "uk",
    "wales": "uk", "northern ireland": "uk", "gb": "uk", "uk": "uk",
    "canada": "ca", "germany": "de", "deutschland": "de", "france": "fr", "japan": "jp",
    "australia": "au", "singapore": "sg", "switzerland": "ch", "netherlands": "nl",
    "holland": "nl", "sweden": "se", "south korea": "kr", "korea": "kr",
    "united arab emirates": "ae", "uae": "ae", "saudi arabia": "sa", "brazil": "br",
    "brasil": "br", "mexico": "mx", "spain": "es", "españa": "es", "italy": "it",
    "italia": "it", "ireland": "ie", "poland": "pl", "polska": "pl", "israel": "il",
    "denmark": "dk", "norway": "no", "finland": "fi", "austria": "at", "belgium": "be",
    "portugal": "pt", "new zealand": "nz", "south africa": "za", "taiwan": "tw",
    "indonesia": "id", "malaysia": "my", "vietnam": "vn", "viet nam": "vn",
    "thailand": "th", "philippines": "ph",
    # Countries the old list simply didn't have.
    "china": "cn", "cn": "cn", "prc": "cn",
    "hong kong": "hk", "hk": "hk", "hongkong": "hk",
    "romania": "ro", "ro": "ro", "czech republic": "cz", "czechia": "cz", "cz": "cz",
    "hungary": "hu", "greece": "gr", "turkey": "tr", "türkiye": "tr",
    "nigeria": "ng", "kenya": "ke", "egypt": "eg", "argentina": "ar", "chile": "cl",
    "colombia": "co", "peru": "pe", "pakistan": "pk", "bangladesh": "bd",
    "sri lanka": "lk", "ukraine": "ua", "russia": "ru", "luxembourg": "lu",
    "iceland": "is", "estonia": "ee", "latvia": "lv", "lithuania": "lt",
    "slovakia": "sk", "slovenia": "si", "croatia": "hr", "bulgaria": "bg",
    "serbia": "rs", "morocco": "ma", "tunisia": "tn", "qatar": "qa", "kuwait": "kw",
    "bahrain": "bh", "oman": "om", "jordan": "jo",
    "armenia": "am", "georgia country": "ge", "azerbaijan": "az", "kazakhstan": "kz",
    "uzbekistan": "uz", "belarus": "by", "moldova": "md", "cyprus": "cy", "malta": "mt",
    "ghana": "gh", "ethiopia": "et", "tanzania": "tz", "uganda": "ug", "rwanda": "rw",
    "senegal": "sn", "ivory coast": "ci", "algeria": "dz", "ecuador": "ec",
    "uruguay": "uy", "paraguay": "py", "bolivia": "bo", "costa rica": "cr",
    "panama": "pa", "guatemala": "gt", "dominican republic": "do", "puerto rico": "pr",
    # "la country", not "la", was the stored market code here - the disambiguating
    # suffix that belongs on a *key* ("georgia country", above, keeps the US state out)
    # copied onto the value by mistake, so every Laotian posting would have been filed
    # under a scope no filter, country card or SQL pushdown knows. It never bit because
    # the index has no Laos rows yet; the picker now offers Laos, so it would have.
    "nepal": "np", "myanmar": "mm", "cambodia": "kh", "laos": "la",
    "mongolia": "mn", "brunei": "bn", "macau": "mo", "macao": "mo",
    # Two-letter forms for the codes already used above.
    "ca": "ca", "de": "de", "fr": "fr", "jp": "jp", "au": "au", "sg": "sg", "ch": "ch",
    "nl": "nl", "se": "se", "kr": "kr", "ae": "ae", "sa": "sa", "br": "br", "mx": "mx",
    "es": "es", "it": "it", "ie": "ie", "pl": "pl", "il": "il", "dk": "dk", "no": "no",
    "fi": "fi", "at": "at", "be": "be", "pt": "pt", "nz": "nz", "za": "za", "tw": "tw",
    "id": "id", "my": "my", "vn": "vn", "th": "th", "ph": "ph",
}

def _fold(text: str) -> str:
    """Accents removed, case kept: "São Paulo" -> "Sao Paulo", "Cần Thơ" -> "Can Tho"."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))


# ISO short names carry an inverted part after a comma; read them whole.
_OFFICIAL_COUNTRY_NAMES = {
    "korea, democratic people's republic of": "north korea", "korea, republic of": "south korea",
    "iran, islamic republic of": "iran", "moldova, republic of": "moldova",
    "tanzania, united republic of": "tanzania", "congo, the democratic republic of the": "dr congo",
    "bolivia, plurinational state of": "bolivia", "venezuela, bolivarian republic of": "venezuela",
    "micronesia, federated states of": "micronesia", "taiwan, province of china": "taiwan",
    "palestine, state of": "palestine",
    # Hyphenated country names would split into another country's name ("Guinea").
    "guinea-bissau": "guinea bissau", "timor-leste": "timor leste",
}


# Country names added from taxonomy.REGIONS. Many are also US towns ("Jamaica, NY",
# "West Lebanon, NH", "Peru, IN"), so beside a US state they read as the town.
_ADDED_COUNTRY_NAMES = set()


def _extend_country_aliases():
    """Every supported country's own name (taxonomy.REGIONS) and the common alternates, so
    "Kitwe, Zambia" or "Durrës, Albania" stop reading as unknown. "Georgia" stays out: it is
    also a US state, and classify resolves it from the city beside it."""
    import taxonomy
    extra = {"north korea": "kp", "dprk": "kp", "south korea": "kr", "republic of korea": "kr",
             "russian federation": "ru", "syrian arab republic": "sy", "viet nam": "vn",
             "lao people's democratic republic": "la", "turkey": "tr", "turkiye": "tr",
             "czech republic": "cz", "ivory coast": "ci", "cote d'ivoire": "ci", "dr congo": "cd",
             "democratic republic of the congo": "cd", "republic of the congo": "cg",
             "macedonia": "mk", "burma": "mm", "swaziland": "sz", "cape verde": "cv",
             "east timor": "tl", "holland": "nl", "the netherlands": "nl", "the bahamas": "bs",
             "the gambia": "gm", "brunei darussalam": "bn", "united arab emirates": "ae", "uae": "ae",
             "ksa": "sa", "hong kong sar": "hk", "macao": "mo"}
    for region in taxonomy.REGIONS:
        for c in region["countries"]:
            name = _fold(c["name"]).lower()
            if name != "georgia":
                extra.setdefault(name, taxonomy.COUNTRY_TO_SCOPE.get(c["code"], c["code"]))
    for name, scope in extra.items():
        if name not in COUNTRY_ALIASES:
            _ADDED_COUNTRY_NAMES.add(name)
        COUNTRY_ALIASES.setdefault(name, scope)
    # Mexican states named after California would read as the US state through the
    # suffix widening ("Baja California, Tijuana").
    extra2 = {"guinea bissau": "gw", "timor leste": "tl", "baja california": "mx",
              "baja california sur": "mx"}
    for name, scope in extra2.items():
        COUNTRY_ALIASES.setdefault(name, scope)
    # Tokens lose apostrophes ("Côte d'Ivoire" -> "cote divoire"), so the aliases need that
    # spelling too, besides the accent-free one.
    for name in list(COUNTRY_ALIASES):
        folded = _fold(name).lower()
        COUNTRY_ALIASES.setdefault(folded, COUNTRY_ALIASES[name])
        COUNTRY_ALIASES.setdefault(folded.replace("'", ""), COUNTRY_ALIASES[name])


_extend_country_aliases()


# Only genuinely unambiguous cities. Anything that also names a US/other town
# (Cambridge, Birmingham, Manchester, Dublin, Sydney, Perth, Ontario) is deliberately
# absent - those need a state/country qualifier to be safe, and guessing them wrong is
# exactly the bug being fixed here.
UNAMBIGUOUS_CITIES = {
    "bengaluru": "india", "bangalore": "india", "hyderabad": "india", "mumbai": "india",
    "chennai": "india", "kolkata": "india", "gurugram": "india", "gurgaon": "india",
    "noida": "india", "ahmedabad": "india", "pune": "india", "new delhi": "india",
    "san francisco": "us", "new york city": "us", "nyc": "us", "los angeles": "us",
    "san jose": "us", "sunnyvale": "us", "santa clara": "us", "palo alto": "us",
    "mountain view": "us", "seattle": "us", "redmond": "us", "hawthorne": "us",
    "cupertino": "us", "menlo park": "us", "chicago": "us", "philadelphia": "us",
    "phoenix": "us", "houston": "us", "atlanta": "us", "denver": "us", "austin": "us",
    "dallas": "us", "boston": "us", "brooklyn": "us",
    "london": "uk", "edinburgh": "uk", "glasgow": "uk", "leeds": "uk", "bristol": "uk",
    "toronto": "ca", "vancouver": "ca", "montreal": "ca", "ottawa": "ca", "calgary": "ca",
    "berlin": "de", "munich": "de", "münchen": "de", "frankfurt": "de", "hamburg": "de",
    "stuttgart": "de", "cologne": "de", "köln": "de",
    "paris": "fr", "lyon": "fr", "toulouse": "fr", "marseille": "fr",
    "tokyo": "jp", "osaka": "jp", "kyoto": "jp", "yokohama": "jp",
    "sydney": "au", "melbourne": "au", "brisbane": "au", "canberra": "au",
    "zurich": "ch", "zürich": "ch", "geneva": "ch", "basel": "ch", "lausanne": "ch",
    "amsterdam": "nl", "rotterdam": "nl", "eindhoven": "nl", "utrecht": "nl",
    "stockholm": "se", "gothenburg": "se", "seoul": "kr", "busan": "kr",
    "dubai": "ae", "abu dhabi": "ae", "riyadh": "sa", "jeddah": "sa",
    "sao paulo": "br", "são paulo": "br", "rio de janeiro": "br",
    "mexico city": "mx", "guadalajara": "mx", "monterrey": "mx",
    "madrid": "es", "barcelona": "es", "milan": "it", "rome": "it", "turin": "it",
    "warsaw": "pl", "krakow": "pl", "kraków": "pl", "wroclaw": "pl",
    "tel aviv": "il", "jerusalem": "il", "haifa": "il",
    "copenhagen": "dk", "oslo": "no", "helsinki": "fi", "vienna": "at", "wien": "at",
    "brussels": "be", "lisbon": "pt", "porto": "pt", "auckland": "nz",
    "wellington": "nz", "johannesburg": "za", "cape town": "za",
    "taipei": "tw", "hsinchu": "tw", "jakarta": "id", "kuala lumpur": "my",
    "penang": "my", "ho chi minh": "vn", "hanoi": "vn", "bangkok": "th",
    "manila": "ph", "cebu": "ph", "shanghai": "cn", "beijing": "cn", "shenzhen": "cn",
    "guangzhou": "cn", "bucharest": "ro", "cluj": "ro", "iasi": "ro", "prague": "cz",
    "budapest": "hu", "athens": "gr", "istanbul": "tr", "dublin": "ie",
    "miami": "us", "san diego": "us", "portland": "us", "minneapolis": "us",
    "detroit": "us", "pittsburgh": "us", "raleigh": "us", "charlotte": "us",
    "nashville": "us", "salt lake city": "us", "san antonio": "us", "sacramento": "us",
    "bellevue": "us", "irvine": "us", "santa monica": "us", "boulder": "us",
    "ann arbor": "us", "cambridge ma": "us", "sf": "us", "bay area": "us",
    "yishun": "sg", "chennai": "india", "coimbatore": "india", "trivandrum": "india",
    "thiruvananthapuram": "india", "kochi": "india", "indore": "india", "jaipur": "india",
    "chandigarh": "india", "bhubaneswar": "india", "vizag": "india", "nagpur": "india",
    "manchester uk": "uk", "birmingham uk": "uk", "reading": "uk", "belfast": "uk",
    "dusseldorf": "de", "düsseldorf": "de", "leipzig": "de", "dresden": "de",
    "nuremberg": "de", "karlsruhe": "de", "dortmund": "de",
    "grenoble": "fr", "nantes": "fr", "lille": "fr", "bordeaux": "fr", "nice": "fr",
    "shenyang": "cn", "chengdu": "cn", "hangzhou": "cn", "wuhan": "cn", "xian": "cn",
    "suzhou": "cn", "nanjing": "cn", "tianjin": "cn",
}

# Every other city in the vocabulary (taxonomy.CITIES_BY_COUNTRY) whose name points at one
# country only. Names shared with a town elsewhere, usually in the US or UK, are left out
# and need their country stated beside them.
_AMBIGUOUS_CITY_NAMES = {
    "cambridge", "birmingham", "manchester", "perth", "newcastle", "richmond", "durham",
    "rochester", "kingston", "georgetown", "santiago", "valencia", "córdoba", "cordoba",
    "san josé", "san jose", "hamilton", "victoria", "york", "regina", "medina", "lima",
    "florence", "naples", "athens", "alexandria", "mecca", "cali", "clark", "lalitpur",
    "waterloo", "oakville", "brampton", "halifax", "oxford", "liverpool", "leicester",
    "southampton", "aberdeen", "brighton", "coventry", "norwich", "exeter", "plymouth",
    "warrington", "derby", "hanover", "bremen", "potsdam", "kiel", "split", "bergen", "lund",
    "darwin", "nassau", "tripoli", "san juan", "panama city", "león", "leon", "mérida",
    "merida", "granada", "trujillo", "la paz", "concepción", "concepcion", "huntsville",
    "hartford", "irvine", "saint petersburg", "saint john's", "st. george's", "rosario",
    "santa cruz de la sierra", "salvador", "columbus", "goa", "reno", "jena", "palma",
}


def _vocabulary_cities():
    import taxonomy
    import unicodedata

    def fold(text):
        return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    out = {}
    for scope, cities in taxonomy.CITIES_BY_COUNTRY.items():
        for city in cities:
            for name in {city.lower(), fold(city)}:
                if name not in _AMBIGUOUS_CITY_NAMES and len(name) > 3:
                    out.setdefault(name, scope)
    return out


for _name, _scope in _vocabulary_cities().items():
    UNAMBIGUOUS_CITIES.setdefault(_name, _scope)
# Locations are folded before matching, so every key needs its accent-free spelling too.
for _name in list(UNAMBIGUOUS_CITIES):
    UNAMBIGUOUS_CITIES.setdefault(_fold(_name).lower(), UNAMBIGUOUS_CITIES[_name])
# One pass over the string for every city at once, longest name first ("new york city"
# before "york"). A regex per city overflowed re's cache and made a 458k-row retag crawl.
_UNAMBIGUOUS_CITY_RE = re.compile(
    r"\b(" + "|".join(re.escape(c) for c in sorted(UNAMBIGUOUS_CITIES, key=len, reverse=True)) + r")\b")

# Multi-market regions. Not one country, but not "unknown" either - telling a user we
# don't know where a job is when the posting said "EMEA" throws away real information.
REGION_HINTS = re.compile(
    r"\b(emea|apac|apj|latam|anz|nordics?|benelux|dach|mena|"
    r"asia|europe|africa|americas|middle\s+east|worldwide|global)\b", re.IGNORECASE)

_REMOTE_RE = re.compile(
    r"\b(remote|fully[\s-]remote|work\s+from\s+home|wfh|anywhere|home[\s-]?based|"
    r"distributed|virtual|telecommut\w*|telework\w*|home\s?office|"
    r"remoto|teletrabajo|t[ée]l[ée]travail)\b", re.IGNORECASE)

# Regions that *restrict* where a remote role may be worked from. "Worldwide" and "global"
# are deliberately NOT here: they widen the role rather than narrow it, so they must keep
# reading as plain remote.
_RESTRICTING_REGION_RE = re.compile(
    r"\b(emea|apac|apj|latam|anz|nordics?|benelux|dach|mena|"
    r"asia|europe|africa|americas|middle\s+east)\b", re.IGNORECASE)
# "2 Locations" / "Multiple Locations" / "Various" say a job spans places, not that it is
# remote. They were 800+ rows filed as remote.
_MULTI_RE = re.compile(r"\b(\d+\s+locations|multiple\s+locations|various\s+locations|multiple|various)\b",
                       re.IGNORECASE)
# A placeholder that names no place at all: Workday's "5 Locations", "Multiple Locations".
# The posting does list its places, we just were not given them. That is a missing field,
# not evidence the role is abroad, so it reads as 'unspecified' (shown to everyone it does
# not exclude, ranked low) rather than 'multiple' (which no one's work authorisation
# matches, and which hid 29,354 roles from almost everyone).
_PLACEHOLDER_RE = re.compile(
    r"^\s*(\d+\s+locations?|multiple\s+(locations|cities|sites|offices)|various(\s+locations)?|multiple)\b",
    re.IGNORECASE)


def _norm_token(tok: str) -> str:
    return re.sub(r"[^a-z\s\.]", "", tok.strip().lower()).strip()


# Words that are country ALIASES but, read inside a segment rather than as a whole
# segment, are almost always ordinary English. `in` is the dangerous one: it is India's
# alias, and step 1 only escapes it by matching whole comma-separated segments. The
# word-level check for "<country> remote" strings lost that protection and immediately
# reclassified 13 'Remote in EMEA' rows as India - Europe/Middle East/Africa read as
# India because of a preposition.
_NOT_A_COUNTRY_WORD = frozenset({
    "in", "at", "or", "and", "the", "for", "from", "within", "on", "to", "of", "is",
    "any", "all", "no", "we", "it",
})


# "USA VA Vienna": the feed wrote country and state, so the town's name decides nothing (it read as Austria).
_US_STATE_PREFIX_RE = re.compile(r"^\s*USA?[\s-]+([A-Z]{2})[\s-]+[A-Z]")

# "United States Utah Roy" (no commas to split on), "Washington D.C." (the comma form was already read).
_US_WORDS_RE = re.compile(r"^\s*united\s+states\b(?!\s+(?:minor|virgin))|\bwashington,?\s+d\.?\s?c\b", re.I)


# Codes that are a US state and a country. In front of a town either reading is in use: "CA - Livermore", "IL - Chicago" and
# "DE - Berlin", "IN - Bangalore" (4,000 Californian and Illinois roles were filed in Canada and Israel until 3 January 2027).
_STATE_OR_COUNTRY = {"CA": "ca", "DE": "de", "ID": "id", "IL": "il", "IN": "india"}
_STATE_OR_COUNTRY_RE = re.compile(r"^\s*(CA|DE|ID|IL|IN)\s*[-\u2013,:]\s*([^;|]+)")

# Parts of Los Angeles and San Diego that postings name as towns and the gazetteer does not.
_CALIFORNIAN = frozenset("van nuys|woodland hills|sherman oaks|beverly hills|north hollywood|hollywood|encino|tarzana|canoga park|reseda|northridge|"
                         "la jolla|studio city|chatsworth|sylmar|san pedro|granada hills|north hills|panorama city|playa vista|marina del rey|city of industry".split("|"))


def _state_in_front(location_str: str):
    """"us" when a location opens with one of those codes and its first town that only one of the two has is in that state."""
    m = _STATE_OR_COUNTRY_RE.match(location_str or "")
    if not m:
        return None
    import geo
    state, country = m.group(1).lower(), _STATE_OR_COUNTRY[m.group(1)]
    for town in re.split(r"[-\u2013,/()]", m.group(2)):
        town = _norm_token(_fold(town))
        known = "us" if state == "ca" and town in _CALIFORNIAN else UNAMBIGUOUS_CITIES.get(town)
        here, abroad = known == "us" or bool(geo.town(f"us:{state}", town)), known == country or bool(geo.town({"india": "in"}.get(country, country), town))
        if here != abroad:
            return "us" if here else None
    return None


def _country_at_the_end(location_str: str):
    """The country of an address that ends in its two-letter code: "Stadtlohn, NW, DE, 48703", "Toronto, ON, CA", "Lima, LIM, PE"
    (SuccessFactors boards). Of 1,516 such addresses on nine boards 120 read as another country, mostly Germany as Delaware and
    Canada as California. None when the address is written another way or nothing settles a code that is also a US state's."""
    import geo
    import taxonomy
    raw = re.sub(r"\s*\+\d+ more\W*$", "", location_str or "")
    if re.search(r"[;|\n]", raw):
        return None
    seg = [s.strip() for s in raw.split(",")]
    while len(seg) > 2 and (re.search(r"\d", seg[-1]) or not re.search(r"\w", seg[-1])):
        seg.pop()                                                   # a postcode
    if len(seg) < 2 or not re.fullmatch(r"[A-Z]{2}", seg[-1]) or re.search(r"\bremote\b", raw, re.I):
        return None
    code, region, town = seg[-1].lower(), _norm_token(_fold(seg[-2])) if len(seg) > 2 else "", _norm_token(_fold(re.sub(r"\(.*?\)|/.*", "", seg[0])))
    country = "uk" if code == "gb" else taxonomy.COUNTRY_TO_SCOPE.get(code)
    if not country or not town or any(len(s) == 2 and s.isupper() or _norm_token(_fold(s)) in COUNTRY_ALIASES and len(s) > 2 for s in seg[:1]):
        return None                                                 # no country's code, or the country stands in front: "US, CA, San Jose"
    if country == "us":
        return "us"

    def has(scope, group):
        return UNAMBIGUOUS_CITIES.get(town) == scope or bool(geo.town(group, town))
    there = has(country, code)
    if not there and len(seg) == 2 and UNAMBIGUOUS_CITIES.get(town) not in (None, country):
        return None                                                 # "Mumbai, MH": a state again
    if code in US_STATE_CODES or code in CA_PROVINCES:
        if there:
            # "Dublin, CA" is not in Canada's list and "London, CA" is in both: two parts alone say California.
            return country if len(seg) > 2 or not (code in US_STATE_CODES and geo.town(f"us:{code}", town)) else None
        if code in US_STATE_CODES and geo.town(f"us:{code}", town):
            return None
        if code == "ca":
            return country if region in CA_PROVINCES else None
        if code == "de" and re.search(r",\s*(?!19[789])\d{5}\s*$", raw):
            return country                                          # Delaware's postcodes start 197 to 199
        return country if re.fullmatch(r"[A-Z]{1,3}", seg[-2] if len(seg) > 2 else "") and region not in COUNTRY_ALIASES else None
    if not there and len(region) == 2 and region in taxonomy.COUNTRY_TO_SCOPE and has(taxonomy.COUNTRY_TO_SCOPE[region], region):
        return None                                                 # "Berlin, DE, BE": the country, then its state
    return country


_CA_POSTCODE_RE = re.compile(r"\b[ABCEGHJ-NPRSTVXY]\d[A-Z] ?\d[A-Z]\d\b")       # a UK one ends in two letters
_ISO3_FRONT_RE = re.compile(r"^\s*([A-Z]{3})\s+[-–]\s")


def classify_market_location_scope(location_str: str) -> str:
    """Market code for a scraped location string: a country written in front the way feeds do
    ("USA VA Arlington", "CHN-Xinjiang-Urumqi"), else what `_scope_from_text` reads."""
    import place_resolver
    m = _US_STATE_PREFIX_RE.match(location_str or "")
    if m and m.group(1).lower() in US_STATE_CODES:
        return "us"
    if _state_in_front(location_str):
        return "us"
    at_the_end = _country_at_the_end(location_str)
    if at_the_end:
        return at_the_end
    # "CAN - London ON N6N 1E4" read as England: a feed's own country code, or a Canadian postcode, settles which London.
    if not re.search(r"[;|]", location_str or ""):
        if _CA_POSTCODE_RE.search(location_str or ""):
            return "ca"
        front = _ISO3_FRONT_RE.match(location_str or "")
        named = front and place_resolver.prefix_scope(f"{front.group(1)}-XX")
        if named:
            return named
    got = _scope_from_text(location_str)
    if got != "unspecified":
        return got
    if _US_WORDS_RE.search(location_str or ""):
        return "us"
    return place_resolver.prefix_scope(location_str) or got


def _scope_from_text(location_str: str) -> str:
    """Market code for a scraped location string.

    Returns an ISO-ish country code ('us', 'india', 'uk', 'de', 'cn', ...), 'remote' for
    a genuinely location-free role, or **'unspecified'** when the location is missing or
    unrecognised. That last value is the important one: it used to be 'remote', which told
    every remote-seeking user that a third of the index was remote when most of it was
    on-site work whose city we simply failed to parse.

    Signals are read most-specific-first, because a bare city name is ambiguous
    ('Cambridge' is in both England and Massachusetts) and guessing is what produced the
    false positives this replaces.
    """
    if not location_str or not location_str.strip():
        return "unspecified"

    # Accents folded first: "Cần Thơ" lost its accented letters to _norm_token and became
    # "cn th" (Thailand), "Nam Định" became "nh" (New Hampshire).
    raw = _fold(location_str.strip())
    # Official names with an internal comma ("Korea, Democratic People's Republic of")
    # would split into "korea" (South Korea); read them as their short names first.
    for official, short in _OFFICIAL_COUNTRY_NAMES.items():
        raw = re.sub(re.escape(official), short, raw, flags=re.I)
    low = raw.lower()

    # Split on the separators ATS feeds actually use - including bare hyphens, which
    # Workday-style feeds use as the *primary* separator
    # ('USA-Colorado-Fort Collins-4380 Ziegler Road', 'Singapore-Yishun').
    # Parentheses are separators too: "USA (home based)" is one token without them, so the
    # country never matched and the string fell through to the remote check - a US-only
    # role was being published as location-independent.
    #
    # A two-letter piece INSIDE a hyphenated name is a word, not a code, unless written in
    # capitals the way feeds write codes ("US-CA-San Jose", "IN-Bangalore"): "Stoke-on-Trent"
    # read as Ontario, "Port-au-Prince" as Australia, "Al-Kut" and "Port-de-Paix" as US states.
    toks, weak, upper_tail = [], set(), set()
    for seg in re.split(r"[,/|;•·\n()]+", raw):
        pieces = [p for p in re.split(r"-+", seg) if p.strip()]
        for piece in pieces:
            tok = _norm_token(piece)
            if not tok:
                continue
            if len(pieces) > 1 and len(tok) <= 2 and not piece.strip().isupper():
                weak.add(len(toks))
            # A capitalised two-letter last word is a code ("1983 - COUNTRYSIDE IL").
            words_in = piece.split()
            if words_in and len(words_in[-1]) == 2 and words_in[-1].isupper():
                upper_tail.add(tok)
            toks.append(tok)
    # Some feeds omit the comma before the country ('San Mateo, CA United States'), so a
    # segment can hold both a state and a country. Add the trailing 1-3 word suffixes of
    # each segment as candidate tokens; they are only ever *matched* against known
    # country names, so this widens recall without inventing matches.
    # Keep the real comma-separated segments separately: the widened suffix tokens below
    # are appended to the end of `toks`, so index adjacency in the combined list does not
    # mean adjacency in the address. ('Tijuana, Baja California, Mexico' widens to include
    # 'california', and reading that as the token after 'mexico' filed a Mexican job as US.)
    seg_toks = list(toks)
    for t in list(toks):
        words = t.split()
        if " ".join(words[-2:]) in _NOT_THE_LAST_WORD:
            toks.append("united states")
            continue        # "Dulce, New Mexico" is the US: the last word alone names another country
        for n in (2, 3):
            if len(words) > n:
                toks.append(" ".join(words[-n:]))
        # Never a bare two-letter word ("Abu al-..." ends in "al", Alabama): this widening
        # is for country NAMES a feed glued onto a segment.
        if len(words) > 1 and (len(words[-1]) > 2 or t in upper_tail):
            toks.append(words[-1])
    strong = [t for i, t in enumerate(toks) if i not in weak]

    # 1. An explicit country anywhere in the string is the strongest signal. Checked over
    #    whole comma-separated segments only, so the "la" in "La Defense" can't match
    #    Louisiana and "in" inside a sentence can't match India.
    #
    #    Two-letter codes that are *both* a country and a US state (CA, IN, DE, GA, ID,
    #    IL, CO, AL, MD, MT, ...) are resolved by position, which is how these strings are
    #    actually written: ATS feeds that emit an ISO country put it first
    #    ('CN,Shanghai', 'MY,Penang', 'US,CA,San Jose'), while a US address puts the state
    #    after the city ('Hawthorne, CA'). Without this, every Californian job read as
    #    Canadian.
    #    A handful of US towns are named after countries ('Holland, MI', 'Jordan, MN',
    #    'Mexico, MO', 'Chile, NY'), and those were classified as the country - measured
    #    in production, 'Holland, MI, US, 49424' showed up under the EU location filter.
    #    Such a name is treated as a city only when the *immediately following* token is a
    #    US state qualifier.
    #
    #    The obvious general rule - "any country name before any US state token is a city"
    #    - was tried and reverted: measured against the live index it changed 646 rows and
    #    most of the changes were wrong. 328 Indian offices became US because the address
    #    carried a floor number ('India, Hyderabad, ... SEZ-1 ... FL 7,8' -> 'FL' reads as
    #    Florida), 'USA - New York - Malta' became Malta, 'US, New Mexico, Albuquerque'
    #    became Mexico (the suffix-token widening above emits 'mexico' from 'new mexico'),
    #    and 'Brazil, PA, Juruti' became US because Pará shares an abbreviation with
    #    Pennsylvania. An explicit list cannot misfire that way.
    state_named = any(t in US_STATE_CODES or t in US_STATE_NAMES
                      for i, t in enumerate(toks) if i not in weak and t != "georgia")
    # The city named in the string, when it points at one country: it settles a two-letter
    # code that is both a country and a state/province ("München, DE" is Germany, not
    # Delaware; "Nagpur, MH, IN" is India, not Indiana; "Bratislava, SK" is Slovakia).
    m_city = _UNAMBIGUOUS_CITY_RE.search(low)
    city_country = UNAMBIGUOUS_CITIES[m_city.group(1)] if m_city else None
    # Full country names before two-letter codes: "Magdeburg, SA, Germany" names Germany
    # (SA is Saxony-Anhalt), "Sanand - AT/SSD/MOD, India" names India.
    # Suffix words the widening derived ("mexico" from "New Mexico") come after every token
    # the string actually has, codes included: "US, New Mexico, Albuquerque" is the US.
    order = sorted(range(len(toks)), key=lambda i: (i >= len(seg_toks), len(toks[i]) <= 2, i))
    for idx in order:
        t = toks[idx]
        if idx in weak:
            continue
        if t == "benin" and "nigeria" in toks:
            continue  # 'Benin-Stadt, Nigeria' is Benin City
        if t in _ADDED_COUNTRY_NAMES and state_named:
            continue  # 'Jamaica, NY' -> Queens, not Jamaica
        if t in COUNTRY_ALIASES:
            if len(t) == 2 and city_country and COUNTRY_ALIASES[t] == city_country:
                return city_country
            if len(t) == 2 and t in US_STATE_CODES and idx > 0:
                continue  # 'Hawthorne, CA' -> California, not Canada
            nxt = seg_toks[idx + 1] if idx + 1 < len(seg_toks) else None
            if (t in US_TOWNS_NAMED_AFTER_COUNTRIES and idx < len(seg_toks) and nxt
                    and (nxt in US_STATE_CODES or nxt in US_STATE_NAMES)):
                continue  # 'Holland, MI' -> Michigan; step 2 resolves it to 'us'
            if t in US_TOWNS_NAMED_AFTER_COUNTRIES and idx >= len(seg_toks) and state_named:
                continue  # 'East Jordan, Michigan': the country is only the last word of a town
            return COUNTRY_ALIASES[t]

    # 2. A US state or Canadian province qualifier ('Hawthorne, CA', 'Sydney, Nova Scotia').
    #    This is what makes the huge on-site-US population classify correctly.
    #    US states are checked across *all* tokens before provinces, not interleaved:
    #    'Ontario, CA' is Ontario, California (a real city, and the standard US address
    #    form) - Canada would be written 'Ontario, Canada'. Interleaving let the province
    #    name "ontario" win before the state code "ca" was ever seen.
    # A two-letter code that is the named city's own country code ("Bratislava, SK") is that
    # country, not a province. "London, ON" stays Ontario: ON is not the UK's code.
    if city_country and city_country not in ("us", "ca"):
        import taxonomy
        codes = {k for k, v in taxonomy.COUNTRY_TO_SCOPE.items() if v == city_country} | (
            {"gb", "uk"} if city_country == "uk" else set())
        if any(len(t) == 2 and t in codes for t in strong):
            return city_country
    us_hits = {t for t in strong if t in US_STATE_CODES or t in US_STATE_NAMES}
    # "Georgia" is a state and a country: "Tbilisi, Georgia" is the country.
    if us_hits == {"georgia"}:
        m = _UNAMBIGUOUS_CITY_RE.search(low)
        if m and UNAMBIGUOUS_CITIES[m.group(1)] == "ge":  # Athens, Georgia stays US
            return "ge"
    if us_hits:
        return "us"
    if any(t in CA_PROVINCES for t in strong):
        return "ca"

    # 3. Genuinely remote, stated as such - and only when nothing restricts *where* from.
    #    "Remote - EMEA" is not a job someone in San Francisco can take, but returning
    #    "remote" makes the feed treat it as location-independent and show it to everyone.
    #    Measured: 429 live rows state a remote role with a region attached, and the region
    #    was being discarded. `worldwide`/`global` are excluded from the restricting set
    #    on purpose - they widen the role rather than narrow it.
    if _REMOTE_RE.search(low):
        # A leading capitalised ISO3 code ("CAN - ON GTA (Remote)", "IRL - Remote").
        m3 = re.match(r"\s*(USA|CAN|GBR|IRL|AUS|DEU|MYS|PHL|SGP|IND)\b", raw)
        if m3:
            return COUNTRY_ALIASES[{"USA": "usa", "CAN": "canada", "GBR": "united kingdom",
                                    "IRL": "ireland", "AUS": "australia", "DEU": "germany",
                                    "MYS": "malaysia", "PHL": "philippines", "SGP": "singapore",
                                    "IND": "india"}[m3.group(1)]]
        # A US state glued in front of the marker ("North Carolina Remote Work").
        for seg in seg_toks:
            words = seg.split()
            if len(words) > 2 and " ".join(words[:2]) in US_STATE_NAMES:
                return "us"
        # A country named ALONGSIDE "remote" restricts it just as surely as a region does.
        # Step 1 misses these because its suffix widening only adds TRAILING words of a
        # segment, and this family puts the country first: 'US Remote', 'USA Remote',
        # 'India Remote', 'Remote - US: Select locations', 'U.S. Remote'. All of them
        # classified as location-independent and were shown to everyone on earth, which
        # is the "I keep seeing remote US roles and I'm an Indian citizen" report.
        #
        # Deliberately scoped to strings that already say "remote": this is the one shape
        # where a leading token is reliably a country rather than part of an address, so
        # widening stays narrow. A general leading-prefix rule would read 'Georgia Tech
        # Research Institute' as the country Georgia - the class of over-generalisation
        # this function has already had to revert once.
        for seg in seg_toks:
            words = seg.split()
            for n in (1, 2):
                if len(words) > n:
                    cand = " ".join(words[:n])
                    if cand in COUNTRY_ALIASES and cand not in _NOT_A_COUNTRY_WORD:
                        return COUNTRY_ALIASES[cand]
            # 'Remote - US: Select locations' splits to a segment whose FIRST word is the
            # marker, so also test the word right after it.
            if len(words) > 1 and words[0] in ("remote", "remotely"):
                if words[1] in COUNTRY_ALIASES and words[1] not in _NOT_A_COUNTRY_WORD:
                    return COUNTRY_ALIASES[words[1]]
        if _RESTRICTING_REGION_RE.search(low):
            return "multiple"
        if _MULTI_RE.search(low):
            return "unspecified"
        # A named, unambiguous city pins the country even when the role is remote-friendly:
        # 'San Francisco (Remote)' is a US role you may work remotely, not a role open to
        # anyone anywhere. 676 rows read 'San Francisco (Remote)', 153 'London (Remote)'.
        # Checked here rather than by reordering step 4, so a bare 'Remote' is untouched.
        for t in toks:
            if t in UNAMBIGUOUS_CITIES:
                return UNAMBIGUOUS_CITIES[t]
        return "remote"

    # 4. An unambiguous city, only where it cannot mean somewhere else.
    for t in toks:
        if t in UNAMBIGUOUS_CITIES:
            return UNAMBIGUOUS_CITIES[t]
    m = _UNAMBIGUOUS_CITY_RE.search(low)
    if m:
        return UNAMBIGUOUS_CITIES[m.group(1)]
    # 4b. Any other city in the world whose name points at one country (GeoNames, ~55,000
    #     names): a whole token only, never a substring, and only after every explicit
    #     signal above. "Metzingen", "Velizy-Villacoublay", "Kitwe" stop reading as unknown.
    #     Whole segments only: a piece of "Komsomolsk-on-Amur" or "Croix-des-Bouquets" is
    #     not a city of its own; "Velizy-Villacoublay" as a whole is.
    for seg in re.split(r"[,/|;•·\n()]+", low):
        seg = re.sub(r"^[\W\d_]+|[\W\d_]+$", "", seg).strip()
        hit = world_city(seg) if seg else None
        if hit:
            return hit[0]

    # 5. "EMEA", "APAC", "Multiple Countries": real and multi-market, but not remote and not
    #    one country. Reporting these as unknown would discard information the posting gave
    #    us. A bare "3 Locations" names no place, so it is unknown (see _PLACEHOLDER_RE).
    if _PLACEHOLDER_RE.search(low) and not REGION_HINTS.search(low):
        return "unspecified"
    if _MULTI_RE.search(low) or REGION_HINTS.search(low):
        return "multiple"

    return "unspecified"


_WORLD_CITIES = None


def world_city(name: str):
    """(location_scope, display name, population) for a city name that points at one country
    anywhere in the world (data/world_cities.json, from GeoNames), else None."""
    global _WORLD_CITIES
    if _WORLD_CITIES is None:
        import json
        import os
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "world_cities.json")
        try:
            with open(path, encoding="utf-8") as f:
                _WORLD_CITIES = json.load(f).get("cities", {})
        except (OSError, ValueError):
            _WORLD_CITIES = {}
    return _WORLD_CITIES.get(_fold(name or "").lower().strip())


def is_location_placeholder(location_str: str) -> bool:
    """"5 Locations", "Multiple Locations": a location that names no place."""
    low = (location_str or "").strip().lower()
    return not low or bool(_PLACEHOLDER_RE.search(low) and not REGION_HINTS.search(low))


def _region_countries():
    import taxonomy
    by_id = {r["id"]: [taxonomy.COUNTRY_TO_SCOPE.get(c["code"], c["code"]) for c in r["countries"]]
             for r in taxonomy.REGIONS}
    europe = by_id["europe_west"] + by_id["europe_nordic"] + by_id["europe_east"]
    north_africa = ["eg", "ma", "dz", "tn", "ly"]
    asia = by_id["asia_pacific"] + by_id["south_asia"]
    groups = {
        "emea": europe + by_id["middle_east"] + by_id["africa"],
        "europe": europe, "eu": europe, "nordic": by_id["europe_nordic"],
        "nordics": by_id["europe_nordic"], "dach": ["de", "at", "ch"],
        "benelux": ["be", "nl", "lu"], "middle east": by_id["middle_east"],
        "mena": by_id["middle_east"] + north_africa, "africa": by_id["africa"],
        "apac": asia, "apj": asia, "asia pacific": asia, "asia": asia + by_id["central_asia"],
        "anz": ["au", "nz"], "latam": by_id["latam"] + ["mx"],
        "latin america": by_id["latam"] + ["mx"],
        "americas": by_id["north_america"] + by_id["latam"],
        "north america": by_id["north_america"],
    }
    return {k: sorted(set(v)) for k, v in groups.items()}


_REGION_COUNTRIES = None
_REGION_WORD_RE = re.compile(
    r"\b(emea|apac|apj|asia\s+pacific|asia|anz|latam|latin\s+america|americas|north\s+america|"
    r"europe|eu|nordics?|dach|benelux|middle\s+east|mena|africa)\b", re.IGNORECASE)
# How multi-place strings separate their places: "Bengaluru; Hyderabad", "London | Paris",
# Workday's joined primary + additional locations, "Pune or Mumbai".
_PLACE_SPLIT_RE = re.compile(r"\s*(?:;|\||\n|\s+/\s+|\s+or\s+)\s*", re.IGNORECASE)


def location_scopes(location_str: str) -> list:
    """Every country a posting can be worked from, as location_scope codes.

    `location_scope` holds one value, which cannot say "Bengaluru; Hyderabad; Singapore" or
    "Remote - APAC". This lists them all, so work authorisation and place preferences match
    a role offered in several countries when ANY of them fits, and a region-locked remote
    role ("Remote - APAC") reaches the people inside that region instead of no one.
    Empty when nothing is known: a missing place never excludes."""
    global _REGION_COUNTRIES
    if not location_str or not location_str.strip():
        return []
    if _REGION_COUNTRIES is None:
        _REGION_COUNTRIES = _region_countries()
    out = set()
    for part in _PLACE_SPLIT_RE.split(location_str):
        if not part or not part.strip():
            continue
        scope = classify_market_location_scope(part)
        if scope not in ("unspecified", "remote", "multiple"):
            out.add(scope)
        elif scope == "multiple":
            for m in _REGION_WORD_RE.finditer(part):
                out.update(_REGION_COUNTRIES.get(re.sub(r"\s+", " ", m.group(1).lower()), []))
    whole = classify_market_location_scope(location_str)
    if whole not in ("unspecified", "remote", "multiple"):
        out.add(whole)
    return sorted(out)


SECTOR_DOMAINS = [
    {"id": "tech", "name": "Software Engineering"},
    {"id": "ai_ml", "name": "AI & Machine Learning"},
    {"id": "data", "name": "Data & Analytics"},
    {"id": "security", "name": "Cybersecurity"},
    {"id": "embedded", "name": "Embedded & Firmware"},
    {"id": "devops_cloud", "name": "DevOps, Cloud & Platform"},
    {"id": "product", "name": "Product Management"},
    {"id": "research", "name": "Research & Applied Science"},
    {"id": "finance", "name": "Quant Finance, HFT, PE & Investment Banking"},
    {"id": "life_sciences", "name": "Medical, Life Sciences & Pharma"},
    {"id": "law_policy", "name": "Law, Public Policy & Compliance"},
    {"id": "design_media", "name": "UI/UX Design, Creative & Media"},
    {"id": "consulting", "name": "Management Consulting & Strategy"},
    {"id": "operations", "name": "Supply Chain, Logistics & Operations"},
    {"id": "marketing", "name": "Marketing & Communications"},
    {"id": "business", "name": "Business, Growth & Sales"},
    {"id": "hardware_engineering", "name": "Hardware & Electronics"},
    {"id": "hr_people", "name": "HR & People"},
    {"id": "unspecified", "name": "Other / Unclassified"}
]

def get_all_supported_domains() -> List[Dict[str, str]]:
    return SECTOR_DOMAINS
