"""Vendor and technology taxonomy for share-of-wallet intelligence.

WHY
---
The tagger knew 23 technologies - python, java, aws, kubernetes and friends. Fine for
matching a candidate to a job, useless for the question a fund actually asks: *is
Snowflake winning accounts against Databricks, and who is switching?* None of the
enterprise vendors whose share moves an earnings call were in the dictionary at all, so
`vendor_head_to_head()` came back empty for every pair worth asking about.

Adoption is measured in DISTINCT EMPLOYERS, not postings, which is why the category
grouping below matters more than the raw list: "62% of employers running a lakehouse
mention Databricks" is a market-share claim. "14,000 postings mention Databricks" is a
restatement of how big Databricks' customers are.

THE PATTERN DISCIPLINE
----------------------
Every entry here is a regex, and the rule learned the expensive way (see the `go` fix in
hierarchical_tagger: bare \\bgo\\b made Go the #1 skill on the B2B dashboard by matching
"go-to-market") is:

    an ambiguous short token must stay glued to something that only occurs in the
    right context.

So: `ray` only as "ray.io"/"ray serve"/"anyscale", never bare. `spark` only as "apache
spark"/"pyspark"/"spark sql"/"spark streaming", never the English noun. `beam`, `flow`,
`atlas`, `fusion`, `pega` and friends are either context-glued or omitted entirely. When
in doubt the entry is left out - a missing vendor understates a number, a false positive
discredits the whole dataset.
"""
import re

# name -> (category, hint substrings, pattern)
# The hint is a cheap substring prefilter; the regex still decides. Every hint must be a
# superset of what its regex can match or the skill silently never fires.
VENDOR_DEFS: dict[str, tuple[str, tuple[str, ...], str]] = {
    # --- Data platform / lakehouse: the flagship share-of-wallet question -------------
    "snowflake":     ("data_platform", ("snowflake",), r"\bsnowflake\b"),
    "databricks":    ("data_platform", ("databricks",), r"\bdatabricks\b"),
    "bigquery":      ("data_platform", ("bigquery", "big query"), r"\bbig\s?query\b"),
    "redshift":      ("data_platform", ("redshift",), r"\bredshift\b"),
    "synapse":       ("data_platform", ("synapse",), r"\b(azure\s+)?synapse\b"),
    "teradata":      ("data_platform", ("teradata",), r"\bteradata\b"),
    "clickhouse":    ("data_platform", ("clickhouse",), r"\bclickhouse\b"),
    "duckdb":        ("data_platform", ("duckdb",), r"\bduckdb\b"),

    # --- Data engineering / ELT -------------------------------------------------------
    "dbt":           ("data_eng", ("dbt",), r"\bdbt\b"),
    "airflow":       ("data_eng", ("airflow",), r"\bairflow\b"),
    "fivetran":      ("data_eng", ("fivetran",), r"\bfivetran\b"),
    "spark":         ("data_eng", ("spark",),
                      r"\bapache\s+spark\b|\bpy\s?spark\b|\bspark\s+(sql|streaming|jobs?|cluster)\b"),
    "kafka":         ("data_eng", ("kafka",), r"\bkafka\b"),
    "flink":         ("data_eng", ("flink",), r"\bflink\b"),
    "snowpark":      ("data_eng", ("snowpark",), r"\bsnowpark\b"),

    # --- BI -----------------------------------------------------------------------------
    "tableau":       ("bi", ("tableau",), r"\btableau\b"),
    "powerbi":       ("bi", ("power bi", "powerbi"), r"\bpower\s?bi\b"),
    "looker":        ("bi", ("looker",), r"\blooker\b"),
    "qlik":          ("bi", ("qlik",), r"\bqlik\w*\b"),

    # --- Databases ----------------------------------------------------------------------
    "postgres":      ("database", ("postgres",), r"\bpostgre?s(ql)?\b"),
    "mysql":         ("database", ("mysql",), r"\bmy\s?sql\b"),
    "mongodb":       ("database", ("mongo",), r"\bmongo\s?db\b|\bmongodb\b"),
    "cassandra":     ("database", ("cassandra",), r"\bcassandra\b"),
    "redis":         ("database", ("redis",), r"\bredis\b"),
    "elasticsearch": ("database", ("elastic", "opensearch"), r"\belastic\s?search\b|\bopensearch\b"),
    "dynamodb":      ("database", ("dynamo",), r"\bdynamo\s?db\b"),
    "neo4j":         ("database", ("neo4j",), r"\bneo4j\b"),
    "cockroachdb":   ("database", ("cockroach",), r"\bcockroach\s?db\b"),
    "oracle_db":     ("database", ("oracle",), r"\boracle\s+(database|db|rac|exadata|plsql|pl/sql)\b"),

    # --- Infra / platform ---------------------------------------------------------------
    "terraform":     ("infra", ("terraform",), r"\bterraform\b"),
    "ansible":       ("infra", ("ansible",), r"\bansible\b"),
    "pulumi":        ("infra", ("pulumi",), r"\bpulumi\b"),
    "openshift":     ("infra", ("openshift",), r"\bopenshift\b"),
    "vmware":        ("infra", ("vmware", "vsphere"), r"\bvmware\b|\bvsphere\b"),
    "helm":          ("infra", ("helm",), r"\bhelm\s+(charts?|3)\b|\bhelmfile\b"),
    "argocd":        ("infra", ("argo",), r"\bargo\s?cd\b|\bargo\s+workflows?\b"),

    # --- Observability --------------------------------------------------------------------
    "datadog":       ("observability", ("datadog",), r"\bdatadog\b"),
    "splunk":        ("observability", ("splunk",), r"\bsplunk\b"),
    "newrelic":      ("observability", ("new relic", "newrelic"), r"\bnew\s?relic\b"),
    "grafana":       ("observability", ("grafana",), r"\bgrafana\b"),
    "prometheus":    ("observability", ("prometheus",), r"\bprometheus\b"),
    "dynatrace":     ("observability", ("dynatrace",), r"\bdynatrace\b"),
    "opentelemetry": ("observability", ("opentelemetry", "otel"), r"\bopen\s?telemetry\b|\botel\b"),

    # --- Security ---------------------------------------------------------------------------
    "crowdstrike":   ("security", ("crowdstrike",), r"\bcrowdstrike\b"),
    "paloalto":      ("security", ("palo alto",), r"\bpalo\s+alto\s+networks?\b|\bprisma\s+cloud\b|\bcortex\s+x[sd]r\b"),
    "okta":          ("security", ("okta",), r"\bokta\b"),
    "sailpoint":     ("security", ("sailpoint",), r"\bsailpoint\b"),
    "cyberark":      ("security", ("cyberark",), r"\bcyberark\b"),
    "wiz":           ("security", ("wiz",), r"\bwiz\.io\b|\bwiz\s+(cloud|cnapp|security)\b"),
    "snyk":          ("security", ("snyk",), r"\bsnyk\b"),
    "zscaler":       ("security", ("zscaler",), r"\bzscaler\b"),
    "sentinelone":   ("security", ("sentinelone",), r"\bsentinel\s?one\b"),

    # --- Enterprise apps: the ERP/CRM footprint an IB diligence deck asks for ------------
    "salesforce":    ("enterprise_app", ("salesforce",), r"\bsalesforce\b|\bsfdc\b"),
    "sap":           ("enterprise_app", ("sap",), r"\bsap\s+(s/?4|hana|erp|abap|fico|mm|sd|successfactors|ariba|bw)\b|\bsap\b(?=\s+(consultant|developer|analyst))"),
    "workday_app":   ("enterprise_app", ("workday",), r"\bworkday\s+(hcm|financials?|adaptive|integration|prism|extend|studio)\b"),
    "netsuite":      ("enterprise_app", ("netsuite",), r"\bnetsuite\b"),
    "dynamics365":   ("enterprise_app", ("dynamics",), r"\bdynamics\s?365\b|\bd365\b"),
    "hubspot":       ("enterprise_app", ("hubspot",), r"\bhubspot\b"),
    "servicenow":    ("enterprise_app", ("servicenow",), r"\bservice\s?now\b"),

    # --- AI / ML ------------------------------------------------------------------------------
    "tensorflow":    ("ai_ml", ("tensorflow",), r"\btensor\s?flow\b"),
    "huggingface":   ("ai_ml", ("hugging",), r"\bhugging\s?face\b"),
    "langchain":     ("ai_ml", ("langchain",), r"\blang\s?chain\b"),
    "openai_api":    ("ai_ml", ("openai", "gpt-4", "chatgpt"), r"\bopen\s?ai\s+api\b|\bgpt-?[45]\b|\bazure\s+openai\b"),
    "anthropic_api": ("ai_ml", ("anthropic", "claude"), r"\banthropic\b|\bclaude\s+(api|models?|sonnet|opus)\b"),
    "sagemaker":     ("ai_ml", ("sagemaker",), r"\bsage\s?maker\b"),
    "vertexai":      ("ai_ml", ("vertex",), r"\bvertex\s+ai\b"),
    "mlflow":        ("ai_ml", ("mlflow",), r"\bml\s?flow\b"),
    "kubeflow":      ("ai_ml", ("kubeflow",), r"\bkubeflow\b"),
    # "ray" bare is hopeless (x-ray, ray tracing, a person's name) - context only.
    "ray":           ("ai_ml", ("ray",), r"\bray\.io\b|\bray\s+(serve|tune|train|cluster|core)\b|\banyscale\b"),
    "triton":        ("ai_ml", ("triton",), r"\btriton\s+(inference|server)\b|\bopenai\s+triton\b"),
    "vllm":          ("ai_ml", ("vllm",), r"\bvllm\b"),
    "sglang":        ("ai_ml", ("sglang",), r"\bsglang\b"),
    "deepspeed":     ("ai_ml", ("deepspeed",), r"\bdeepspeed\b"),
    "megatron":      ("ai_ml", ("megatron",), r"\bmegatron\b"),
    "flashattention": ("ai_ml", ("flashattention", "flash attention"), r"\bflash\s?attention\b"),
    "rocm":          ("ai_ml", ("rocm",), r"\brocm\b"),
    # "mlx" and "xla" bare are a cable maker's part prefix and an airport code: only beside what they run.
    "mlx":           ("ai_ml", ("mlx",), r"\bapple('s)?\s+mlx\b|\bmlx\s+(framework|lm|swift)\b"),
    "xla":           ("ai_ml", ("xla",), r"\bopen\s?xla\b|\bxla\b[^.]{0,60}\b(mlir|jax|tensorflow|pytorch|compilers?|hlo|llvm)\b|"
                      r"\b(mlir|jax|tensorflow|pytorch|compilers?|llvm|tvm)\b[^.]{0,60}\bxla\b"),
    "slurm":         ("infra", ("slurm",), r"\bslurm\b"),

    # --- Payments / fintech infra ----------------------------------------------------------------
    "stripe_api":    ("fintech", ("stripe",), r"\bstripe\s+(api|connect|billing|integration)\b"),
    "adyen":         ("fintech", ("adyen",), r"\badyen\b"),
    "plaid":         ("fintech", ("plaid",), r"\bplaid\s+(api|integration|link)\b"),

    # --- Semiconductor / EDA: the SemiconductorInsight half ---------------------------------------
    "cadence_eda":   ("eda", ("cadence",), r"\bcadence\s+(virtuoso|innovus|genus|spectre|xcelium|design\s+systems)\b|\bvirtuoso\b|\binnovus\b|\bxcelium\b"),
    "synopsys_eda":  ("eda", ("synopsys",), r"\bsynopsys\b|\bdesign\s?compiler\b|\bprimetime\b|\bvcs\b|\bicc2\b"),
    "siemens_eda":   ("eda", ("mentor", "questa", "calibre"), r"\bmentor\s+graphics\b|\bquesta\b|\bcalibre\b"),
    "systemverilog": ("eda", ("systemverilog", "system verilog"), r"\bsystem\s?verilog\b"),
    "verilog":       ("eda", ("verilog",), r"\bverilog\b"),
    "vhdl":          ("eda", ("vhdl",), r"\bvhdl\b"),
    "uvm":           ("eda", ("uvm",), r"\buvm\b"),
    "tsmc_process":  ("eda", ("tsmc", "nm node", "finfet"), r"\btsmc\b|\b[357]\s?nm\s+(node|process|tape\s?out)\b|\bfinfet\b|\bgaa\b"),

    # --- Languages / frameworks not already covered -------------------------------------------------
    "scala":         ("language", ("scala",), r"\bscala\b"),
    "ruby":          ("language", ("ruby",), r"\bruby\b(?!\s+tuesday)"),
    "php":           ("language", ("php",), r"\bphp\b"),
    "csharp":        ("language", ("c#", "csharp", ".net"), r"(?<![\w.@/-])c#(?![\w+#])|\bcsharp\b|\bdotnet\b|\basp\.net\b|\bvb\.net\b"
                                                               r"|(?<![\w@.-])\.net\s*(?:core|framework|developer|engineer|standard|maui|\d)"),
    "matlab":        ("language", ("matlab",), r"\bmatlab\b"),
    "julia":         ("language", ("julia",), r"\bjulia\s+(language|programming)\b|\bjulialang\b"),
    "solidity":      ("language", ("solidity",), r"\bsolidity\b"),
    # "R" is unusable bare. Only the unambiguous collocations.
    "r_lang":        ("language", ("r/", " r ", "rstudio", "shiny"),
                      r"\brstudio\b|\br\s+shiny\b|\b(?:in|using|with)\s+r\s+(?:and|,)\s*(?:python|sas|stata)\b|\bpython\s*(?:,|/|and)\s*r\b"),
    "nextjs":        ("language", ("next.js", "nextjs"), r"\bnext\.?js\b"),
    "svelte":        ("language", ("svelte",), r"\bsvelte\b"),
    "tailwind":      ("language", ("tailwind",), r"\btailwind\b"),
    "terraform_cdk": ("infra", ("cdktf", "cdk"), r"\bcdktf\b|\baws\s+cdk\b"),
}

VENDOR_PATTERNS = {k: re.compile(v[2], re.I) for k, v in VENDOR_DEFS.items()}
VENDOR_HINTS = {k: v[1] for k, v in VENDOR_DEFS.items()}
VENDOR_CATEGORY = {k: v[0] for k, v in VENDOR_DEFS.items()}

# Skills the core tagger (hierarchical_tagger.TECH_KEYWORDS) already writes into tech_stack,
# which belong in a category's denominator even though this file has no pattern for them.
# Without them "language" held only scala/ruby/php/csharp/matlab/..., so a share "of all
# languages" was a share of the niche ones: MATLAB read +11 pts and C# -20 pts on /index/vendors
# while Python, Java, Go and TypeScript were missing from the table altogether.
CATEGORY_CORE: dict[str, tuple[str, ...]] = {
    "language": ("python", "java", "javascript", "typescript", "go", "cpp", "rust", "kotlin",
                 "swift", "react", "vue", "angular"),
}

# category -> [vendor, ...]; the grouping that turns a word count into a market-share claim.
CATEGORY_MEMBERS: dict[str, list[str]] = {}
for _cat, _core in CATEGORY_CORE.items():
    CATEGORY_MEMBERS.setdefault(_cat, []).extend(_core)
for _name, (_cat, _h, _p) in VENDOR_DEFS.items():
    CATEGORY_MEMBERS.setdefault(_cat, []).append(_name)

# How a tag reads on a page. Anything missing is shown as its tag.
SKILL_LABEL: dict[str, str] = {
    "python": "Python", "java": "Java", "javascript": "JavaScript", "typescript": "TypeScript",
    "go": "Go", "cpp": "C++", "rust": "Rust", "kotlin": "Kotlin", "swift": "Swift", "react": "React",
    "vue": "Vue", "angular": "Angular", "csharp": "C#", "scala": "Scala", "ruby": "Ruby", "php": "PHP",
    "matlab": "MATLAB", "julia": "Julia", "solidity": "Solidity", "r_lang": "R", "nextjs": "Next.js",
    "svelte": "Svelte", "tailwind": "Tailwind", "terraform_cdk": "CDK", "powerbi": "Power BI",
    "bigquery": "BigQuery", "dbt": "dbt", "clickhouse": "ClickHouse", "duckdb": "DuckDB",
    "pytorch": "PyTorch", "cuda": "CUDA", "aws": "AWS", "gcp": "Google Cloud", "azure": "Azure",
    "kubernetes": "Kubernetes", "docker": "Docker", "llm": "LLMs", "sql": "SQL", "nosql": "NoSQL",
    "fpga": "FPGA", "cadence_eda": "Cadence", "synopsys_eda": "Synopsys", "siemens_eda": "Siemens EDA",
    "systemverilog": "SystemVerilog", "verilog": "Verilog", "vhdl": "VHDL", "uvm": "UVM",
    "tsmc_process": "TSMC process", "jquery": "jQuery", "graphql": "GraphQL", "mongodb": "MongoDB",
    "postgresql": "PostgreSQL", "postgres": "PostgreSQL", "mysql": "MySQL", "nodejs": "Node.js",
    "node": "Node.js", "html": "HTML", "css": "CSS", "gpu": "GPU", "ios": "iOS", "api": "API",
    "sap": "SAP", "salesforce": "Salesforce", "servicenow": "ServiceNow", "github": "GitHub",
    "gitlab": "GitLab", "openai": "OpenAI", "tensorflow": "TensorFlow", "numpy": "NumPy",
    "vllm": "vLLM", "sglang": "SGLang", "deepspeed": "DeepSpeed", "megatron": "Megatron-LM", "flashattention": "FlashAttention",
    "rocm": "ROCm", "mlx": "MLX", "xla": "XLA",
    "dynamodb": "DynamoDB", "cockroachdb": "CockroachDB", "oracle_db": "Oracle Database",
}


# A category as it reads inside a sentence ("share of data platform mentions"), acronyms kept.
CATEGORY_LABEL = {"ai_ml": "AI and ML", "bi": "BI", "data_eng": "data engineering", "data_platform": "data platform",
                  "database": "database", "eda": "EDA", "enterprise_app": "enterprise app", "fintech": "fintech",
                  "infra": "infrastructure", "language": "language", "observability": "observability",
                  "security": "security"}


def category_label(cat: str) -> str:
    return CATEGORY_LABEL.get(cat) or cat.replace("_", " ")


def skill_label(tag) -> str:
    t = str(tag or "")
    return SKILL_LABEL.get(t.lower()) or (t[:1].upper() + t[1:] if t.islower() and len(t) > 3 else t)
