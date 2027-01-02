"""The job-category, seniority, geography and education vocabulary - one source of truth
for onboarding (what the user picks), ingestion (what a posting is tagged as) and the feed
(what gets filtered and scored).

Why this exists as its own module
---------------------------------
`industry_domain` has 18 buckets. That is the right granularity for a coarse "Field" chip
and it is what the whole index is already tagged with, so it stays. But it cannot express
what job seekers actually search on: Anthropic has ~10 distinct teams under "AI", JPMC ~10
under "finance", Narayana Health ~20 clinical departments, Rockstar ~10 game teams. A
single flat list of 18 either buries all of that under "tech"/"life_sciences", or explodes
into 300 sibling chips nobody can scan.

So this file holds a *tree*. The UI walks it one level at a time (progressive disclosure);
ingestion stores the deepest node a posting matches as `jobs.category_path`
("engineering/software/backend"); the feed filters on a path prefix, which means picking a
parent transparently includes every child - and, deliberately, also includes roles that
only matched the parent itself. Those are the misc roles no subcategory names, and
dropping them would silently hide real jobs (the failure this codebase keeps re-learning).

Three naming traps this taxonomy is built to survive, all of them real:
  * "IT & Support" is not "Customer Support". Different tree, different people.
  * "Solution Architect" has no "software" in its name and is a software role.
  * "Security Guard" is not cybersecurity.
Longest-phrase-wins matching (see `_phrase_hits`) is what resolves all three: the longer,
more specific phrase consumes the tokens before the shorter ambiguous one can match.

Matching is n-gram lookup against a dict, not a big alternation regex. With ~1,800
keywords a single compiled alternation is measurably slow on a 12KB description and gives
no longest-match guarantee; a dict of phrases keyed by their token join is O(tokens x 4)
and picks the longest match at each position for free.
"""

from __future__ import annotations

import re
from typing import Iterable

import subfields
import title_words

# ---------------------------------------------------------------------------
# CATEGORY TREE
# ---------------------------------------------------------------------------
# Node form: (id, "Display Name", "kw|kw|kw", [children])
#
# Keywords are lowercase phrases, matched on whole-token boundaries. Put the *specific*
# phrase on the specific node ("security guard" on trades) and the general one on the
# general node ("security" on cyber) - longest-match-wins does the disambiguation, so you
# never need a negative lookahead.
#
# A parent's own keywords are for roles that genuinely belong to it but to no child
# ("engineer" alone, "medical", "operations"). Those postings get stored at the parent
# path, which is exactly what makes "show me the parent's misc roles too" possible.

_T = [
 ("engineering", "Engineering & Technology",
  "engineer|engineering|technologist|technical|technology",
  [
   ("software", "Software Engineering",
    "software|software engineer|sde|swe|developer|programmer|software development|"
    "application developer|solution architect|solutions architect|software architect|"
    "technical architect|principal architect|programming|coding engineer|coding specialist",
    [
     ("backend", "Backend", "backend|back end|back-end|server side|api engineer|"
      "microservices|distributed systems|golang developer|node developer", []),
     ("frontend", "Frontend", "frontend|front end|front-end|ui engineer|ui developer|"
      "react developer|angular developer|vue developer|web developer|javascript developer", []),
     ("fullstack", "Full Stack", "full stack|fullstack|full-stack|mern|mean stack", []),
     ("mobile", "Mobile", "mobile developer|mobile engineer|mobile engineering|mobile app|"
      "mobile apps|mobile application|mobile software|mobile sdk|software engineer mobile|software developer mobile|"
      "mobile platform|mobile infrastructure|android|ios|swift developer|"
      "kotlin developer|react native|flutter", []),
     ("systems", "Systems & Low Level", "systems engineer|systems software|kernel|"
      "compiler|operating system|low level|firmware engineer|c++ developer|rust developer|"
      "performance engineer", []),
     ("platform", "Platform & Developer Tools", "platform engineer|developer platform|"
      "developer tools|internal tools|build engineer|developer productivity|"
      "developer experience", []),
     ("qa", "QA & Test Engineering", "qa engineer|quality engineer|sdet|test engineer|"
      "automation tester|software tester|test automation|quality assurance engineer", []),
     ("solutions", "Solutions & Sales Engineering", "sales engineer|solutions engineer|"
      "presales|pre-sales|implementation engineer|integration engineer|"
      "customer engineer|forward deployed|deployment strategist|deployment engineer", []),
     ("devrel", "Developer Relations", "developer relations|developer advocate|devrel|"
      "developer evangelist|community engineer", []),
     ("blockchain", "Blockchain & Web3", "blockchain|web3|solidity|smart contract|"
      "crypto engineer|defi engineer", []),
    ]),
   ("infra", "Infrastructure & Cloud",
    "infrastructure|infra engineer",
    [
     ("devops", "DevOps & SRE", "devops|site reliability|sre|reliability engineer|"
      "release engineer|ci/cd|cicd", []),
     ("cloud", "Cloud Engineering", "cloud engineer|cloud architect|aws engineer|"
      "azure engineer|gcp engineer|cloud infrastructure|kubernetes engineer", []),
     ("network", "Networking", "network engineer|network architect|noc engineer|"
      "networking|routing and switching|ccna|ccnp|sdn", []),
     ("datacenter", "Datacenter & Field Engineering", "datacenter|data centre|data center|"
      "field engineer|field service engineer|deployment engineer|"
      "critical facilities|colocation", []),
     ("dba", "Database Administration", "database administrator|dba|database engineer|"
      "oracle dba|postgres administrator", []),
     ("storage", "Storage & Virtualisation", "storage engineer|san engineer|"
      "virtualization engineer|virtualisation engineer|vmware", []),
    ]),
   ("security", "Cybersecurity",
    "security|cybersecurity|cyber security|infosec|information security",
    [
     ("appsec", "Application Security", "application security|appsec|product security|"
      "secure code|devsecops", []),
     ("secops", "Security Operations & Detection", "security operations|soc analyst|"
      "security analyst|threat detection|incident response|threat hunting|siem|"
      "detection engineer|blue team", []),
     ("offensive", "Offensive Security", "penetration tester|pentester|red team|"
      "offensive security|ethical hacker|vulnerability research|exploit development|"
      "bug bounty", []),
     ("secarch", "Security Engineering & Architecture", "security engineer|"
      "security architect|iam engineer|identity and access|zero trust|"
      "cloud security|network security", []),
     ("crypto", "Cryptography", "cryptography|cryptographer|cryptographic engineer|"
      "pki engineer|applied cryptography", []),
     ("secgrc", "Security GRC", "security compliance|iso 27001|soc 2|security governance|"
      "security risk", []),
    ]),
   ("hardware", "Hardware Engineering",
    "hardware|hardware engineer|electronics|electrical engineer|electrical engineering|"
    "electronics engineer|electrical design engineer|electrical technician|instrumentation engineer|"
    "controls engineer electrical|power systems engineer",
    [
     ("silicon", "Silicon, ASIC & VLSI", "asic|vlsi|rtl design|physical design|"
      "design verification|dv engineer|soc design|chip design|silicon engineer|"
      "silicon design|silicon design engineer|semiconductor|dft engineer|synthesis|"
      "timing closure|analog design|analog designer|analog ic|mixed signal|"
      "layout engineer|layout designer|layout design|ic designer|ic design|"
      "circuit design|circuit designer|rfic|fpga|verilog|vhdl|systemverilog|"
      "silicon packaging|semiconductor packaging|advanced packaging|chip packaging|ic packaging|"
      "wafer|fab engineer|process integration|tapeout|standard cell", []),
     ("compute", "GPU & Compute Architecture", "gpu architect|compute architecture|"
      "cpu architect|accelerator|hpc engineer|cuda engineer|kernel engineer|"
      "computer architecture|performance architect", []),
     ("pcb", "PCB & Board Design", "pcb|board design|schematic|altium|hardware layout|"
      "power electronics|signal integrity", []),
     ("embedded", "Embedded & Firmware", "embedded|firmware|rtos|microcontroller|"
      "bare metal|device driver|bsp engineer|iot engineer|embedded linux", []),
     ("rf", "RF & Wireless", "rf engineer|radio frequency|wireless engineer|antenna|"
      "5g engineer|baseband|microwave engineer", []),
     ("hwtest", "Test & Validation", "hardware test|validation engineer|"
      "product validation|reliability engineering hardware|ate engineer|"
      "characterization engineer", []),
     ("quantum", "Quantum Engineering", "quantum|qubit|quantum computing|"
      "quantum engineer|cryogenic", []),
     ("robotics", "Robotics & Mechatronics", "robotics|robotics engineer|mechatronics|"
      "motion control|autonomous systems|controls engineer", []),
    ]),
   ("core_eng", "Mechanical, Civil & Process Engineering",
    "design engineer|design engineering|product design engineer|"
    "systems design engineer|design and analysis engineer|design validation",
    [
     ("mechanical", "Mechanical", "packaging engineer|packaging design engineer|mechanical engineer|mechanical design|cad engineer|"
      "solidworks|thermal engineer|hvac engineer|tooling engineer|cae|fea engineer|"
      "mechanical engineering|mechanical technician|mechanical technologist|mechanical designer|"
      "mechanical draftsperson|mechanical maintenance|mechanical install|mechanical project|"
      "optomechanical|hydromechanical|thermomechanical|thermal mechanical|product design engineer mechanical|"
      "design engineer mechanical|piping engineer|piping designer|hvac design|mep engineer|"
      "plant engineer|maintenance engineer|reliability engineer|cad designer|cad draftsman|cad drafter", []),
     ("civil", "Civil & Structural", "civil engineering|structural engineering|civil design|civil draft|"
      "draftsperson|drafter|draftsman|bim modeler|bim modelling|bim coordinator|resident engineer|"
      "project engineer civil|highway design|land development engineer|water engineer|"
      "wastewater engineer|stormwater|civil engineer|structural engineer|"
      "construction engineer|site engineer|geotechnical|quantity surveyor|building surveyor|building surveying|quantity surveying|project surveyor|cost surveyor|commercial surveyor|"
      "bridge engineer|highway engineer", []),
     # No bare "gis": in power engineering it is gas-insulated switchgear (Hitachi Energy,
     # Siemens Energy "GIS Field Service Technician"). No bare "mapping specialist": that is
     # a cardiac electrophysiology role. "Quantity Surveyor" stays civil by longest match.
     ("geospatial", "Geospatial, GIS & Surveying", "gis analyst|gis engineer|"
      "gis developer|gis specialist|gis technician|gis consultant|gis manager|gis lead|"
      "gis coordinator|gis intern|gis executive|gis data|gis solution engineer|gis solutions engineer|"
      "gis industry solutions|gis administrator|gis mapping|gis professional|gis officer|gis trainer|"
      "gis integration|gis project|gis instructor|gis architect|gis scientist|gis support|"
      "gis operator|gis team|gis programmer|gis application|applied gis|agricultural gis|agriculture gis|urban gis|environmental gis|utility gis|network gis|hydrological gis|hydrology gis|water resources gis|natural resource gis|precision agriculture specialist|precision agriculture analyst|spatial planner|spatial planning analyst|infrastructure mapping|asset mapping|conservation mapping|natural resource analyst|watershed analyst|flood risk mapping|flood mapping|wetland mapping|spatial data engineer|geospatial python|geospatial data engineer|earth observation analyst|earth observation specialist|remote sensing specialist|enterprise gis|geospatial|geospatial analyst|"
      "geospatial engineer|geospatial developer|geospatial data|geospatial scientist|"
      "remote sensing|remote sensing scientist|remote sensing analyst|photogrammetry|"
      "photogrammetrist|cartographer|cartography|geomatics|geomatic|geoinformatics|"
      "geo informatics|surveyor|land surveyor|land survey|survey engineer|"
      "survey technician|survey manager|surveying|hydrographic surveyor|topographic surveyor|"
      "geodesy|geodetic|cadastral|lidar technician|lidar analyst|lidar processing|"
      "lidar data|lidar specialist|mobile mapping|earth observation|satellite imagery|"
      "imagery analyst|arcgis developer|arcgis analyst|arcgis specialist|qgis|spatial analyst|spatial data|spatial data scientist|"
      "location intelligence|map data|digital mapping|hd map|hd maps|map editor|"
      "gis digitizer", []),
     ("chemical", "Chemical & Process", "chemical engineering|process engineering|process technologist|"
      "chemical engineer|process engineer|"
      "petrochemical|refinery|polymer engineer|process safety", []),
     ("aerospace", "Aerospace & Defence Engineering", "aerospace|aeronautical|avionics|"
      "flight software|propulsion|spacecraft|satellite engineer|aerodynamics", []),
     ("automotive", "Automotive", "automotive engineer|vehicle engineer|powertrain|"
      "adas|autonomous driving|battery engineer|ev engineer|nvh", []),
     ("industrial", "Industrial & Manufacturing Engineering", "industrial engineer|"
      "manufacturing engineer|production engineer|process improvement engineer|"
      "lean engineer|tool and die", []),
     ("energy", "Energy & Power", "power engineer|energy engineer|renewable energy|"
      "solar engineer|wind engineer|nuclear engineer|grid engineer|substation|"
      "transmission engineer|oil and gas|gas insulated switchgear|gis switchgear|switchgear", []),
     ("marine_eng", "Marine & Naval Engineering", "marine engineer|naval architect|"
      "shipbuilding|offshore engineer|subsea", []),
     ("biomedical_eng", "Biomedical Engineering", "biomedical engineer|"
      "medical device engineer|clinical engineer|bioengineering", []),
    ]),
   ("it_support", "IT & Technical Support",
    "it support|information technology|it engineer|it specialist|it analyst|"
    "service desk|help desk|helpdesk|desktop support|it operations|"
    "technical support engineer|end user computing",
    [
     ("sysadmin", "Systems Administration", "system administrator|sysadmin|"
      "windows administrator|linux administrator|server administrator|"
      "active directory", []),
     ("enterprise_apps", "Enterprise Applications", "sap consultant|salesforce administrator|"
      "salesforce developer|erp consultant|workday consultant|servicenow|"
      "oracle consultant|dynamics 365|sharepoint", []),
     ("itsm", "IT Service Management", "itsm|itil|change management it|"
      "problem management|it asset management|configuration management", []),
    ]),
  ]),

 ("data_ai", "Data, AI & Research",
  "",
  [
   ("ai_ml", "AI & Machine Learning",
   "machine learning|artificial intelligence|ai|ai engineer|ai developer|ai researcher|"
   "ai scientist|ai builder|ml engineer|deep learning|neural network|foundation model",
    [
     ("mle", "ML Engineering", "machine learning engineer|ml engineer|mlops|"
      "ml infrastructure|ml platform|model deployment|feature store", []),
     ("applied_science", "Applied Science", "applied scientist|research scientist ai|"
      "machine learning scientist|decision scientist", []),
     ("nlp", "NLP & Large Language Models", "nlp|natural language processing|"
      "large language model|llm engineer|llm|prompt engineer|conversational ai|"
      "speech recognition|generative ai", []),
     ("cv", "Computer Vision", "computer vision|image processing|perception|perception engineer|"
      "visual recognition|slam", []),
     ("ai_safety", "AI Safety & Alignment", "ai safety|alignment researcher|"
      "responsible ai|ai policy|model evaluation|red teaming ai|interpretability", []),
     ("ai_infra", "AI Infrastructure & GPU Compute", "ml systems|training infrastructure|"
      "inference engineer|gpu cluster|distributed training|model serving|"
      "triton|tensorrt", []),
     ("rl", "Reinforcement Learning & Robotics Learning",
      "reinforcement learning|rlhf|imitation learning|control policy", []),
    ]),
   ("data", "Data",
    "data|data professional",
    [
     ("data_eng", "Data Engineering", "data engineer|etl developer|elt|data pipeline|"
      "data warehouse|data warehousing|data warehouse developer|data warehouse engineer|"
      "big data engineer|spark engineer|databricks|snowflake engineer|"
      "streaming engineer|kafka engineer", []),
     ("data_sci", "Data Science", "data scientist|data science|statistical modeling|"
      "predictive modeling|experimentation scientist", []),
     ("analytics", "Analytics & Business Intelligence", "data analyst|business analyst data|"
      "business intelligence|bi developer|bi analyst|tableau developer|power bi developer|"
      "looker|analytics engineer|reporting analyst|insights analyst|"
      "marketing analyst|product analyst", []),
     ("data_gov", "Data Governance & Quality", "data governance|data steward|"
      "data quality|master data management|data catalog|metadata management", []),
     ("data_arch", "Data Architecture", "data architect|data modeler|data modelling|"
      "warehouse architect|lakehouse", []),
    ]),
   ("research", "Research & Science",
    "research|researcher|scientist|r&d",
    [
     ("research_sci", "Research Scientist", "research scientist|senior researcher|"
      "principal researcher|research fellow", []),
     ("postdoc", "Postdoc & Academic Research", "postdoc|post-doctoral|post doctoral|"
      "phd position|doctoral researcher|research associate|research assistant", []),
     ("research_eng", "Research Engineering", "research engineer|research software engineer|"
      "prototype engineer", []),
     ("physical_sci", "Physical Sciences", "physicist|chemist|materials scientist|"
      "computational chemistry|photonics|optics engineer|astronomy", []),
    ]),
  ]),

 ("design", "Design & Creative",
  "design|designer|creative",
  [
   ("product_design", "Product Design",
    "product designer|ux|ui/ux|user experience|user interface",
    [
     ("ux_design", "UX & Interaction Design", "ux designer|interaction designer|"
      "experience designer|service designer|information architecture", []),
     ("ui_design", "UI & Visual Product Design", "ui designer|visual designer|"
      "digital designer|web designer", []),
     ("ux_research", "UX Research", "ux researcher|user researcher|design researcher|"
      "usability", []),
     # NOT "design engineer" / bare "designer". Measured against the live index, 279 rows
     # landed here on "design engineer" alone and essentially all of them were hardware or
     # mechanical: "Silicon Design Engineer", "Principal Design Engineer (Layout Design)",
     # "Mechanical Control Systems Design Engineer". In job titles "design engineer" means
     # a physical-product engineer far more often than a UX one, so it belongs to
     # core_eng, and the specific silicon phrasings below outrank it there.
     ("design_systems", "Design Systems", "design systems|design technologist", []),
    ]),
   ("graphic", "Graphic & Brand Design",
    "graphic designer|graphic design|brand designer|visual identity|"
    "illustrator|illustration|packaging design|print design|layout artist|"
    "presentation designer",
    []),
   ("motion_video", "Video, Motion & Post Production",
    "video editor|video editing|motion graphics|motion designer|post production|"
    "post-production|vfx|visual effects|compositor|video colorist|film colorist|color grading|"
    "animator|animation|3d artist|cgi|storyboard|videographer|cinematographer|"
    "video producer|content producer|video creator|reels editor|"
    "youtube editor|short form video|vfx artist|3d animator|2d animator|motion artist",
    []),
   # Its own node: photographers were scattered across motion/video, journalism and nothing.
   ("photography", "Photography",
    "photographer|photography|photo editor|retoucher|photo retoucher|image retoucher|"
    "studio photographer|product photographer|wedding photographer|fashion photographer|"
    "photo assistant|photography assistant|photo studio|photo producer",
    []),
   ("industrial_design", "Industrial & Physical Design",
    "industrial designer|product design engineer|cmf designer|"
    "furniture designer|fashion designer|textile designer|apparel design|"
    "interior designer|architect|architecture designer|space planner|jewellery design",
    []),
   ("writing", "Writing & Content",
    "writer|copywriter|copywriting|content writer|content designer|ux writer|"
    "technical writer|technical writing|documentation|editor|editorial|"
    "scriptwriter|content strategist|proofreader",
    []),
   ("audio", "Audio & Sound",
    "sound designer|audio engineer|sound engineer|music producer|audio producer|"
    "foley|mixing engineer|mastering engineer|voice over",
    []),
  ]),

 ("product", "Product & Program",
  "",
  [
   ("pm", "Product Management", "product manager|product management|"
    "associate product manager|apm|group product manager|"
    "principal product manager|head of product|product owner|"
    "technical product manager|chef de produit|chef de produits", []),
   ("tpm", "Technical Program Management", "technical program manager|tpm|"
    "engineering program manager|technical project manager", []),
   ("program", "Program & Project Management", "program manager|project manager|"
    "delivery manager|scrum master|agile coach|pmo|project coordinator|"
    "project lead|release manager|"
    # French "chef" is "head of", not a cook: "Chef de projet digital" is a project manager
    # (it was filed under food & beverage, 3 words away from the real meaning).
    "chef de projet|chef de projets|chef de mission|responsable de projet|"
    "jefe de proyecto|projektleiter|projektleiterin|gerente de projetos", []),
   ("product_ops", "Product Operations", "product operations|product ops|"
    "product analyst ops", []),
   ("pmm", "Product Marketing", "product marketing|product marketing manager|pmm|"
    "go to market manager|competitive intelligence", []),
   ("biz_analysis", "Business Analysis", "business analyst|systems analyst|"
    "functional consultant|requirements analyst|process analyst", []),
  ]),

 ("finance", "Finance & Accounting",
  "finance|financial|banking",
  [
   ("ib", "Investment Banking & Advisory", "investment banking|m&a|mergers and acquisitions|"
    "capital markets|debt capital markets|equity capital markets|"
    "corporate banking|leveraged finance|restructuring|advisory banking", []),
   ("markets", "Markets, Trading & Quant", "trader|trading|quantitative analyst|"
    "quantitative researcher|quant|quantitative developer|"
    "algorithmic trading|market maker|derivatives|structuring|"
    "sales and trading|execution trader|fixed income|commodities trading", []),
   ("research_fin", "Equity & Investment Research", "equity research|"
    "investment research|credit research|buy side analyst|sell side analyst|"
    "research analyst finance", []),
   ("am", "Asset & Wealth Management", "asset management|wealth management|"
    "portfolio manager|fund manager|investment analyst|relationship manager wealth|"
    "private banking|financial advisor|financial planner", []),
   ("pe_vc", "Private Equity & Venture Capital", "private equity|venture capital|"
    "growth equity|investment associate|deal team|portfolio operations|"
    "fund accounting|limited partner", []),
   ("corpfin", "Corporate Finance & FP&A", "fp&a|financial planning and analysis|"
    "corporate finance|finance business partner|financial analyst|budgeting analyst|"
    "commercial finance|business finance", []),
   ("accounting", "Accounting & Audit", "accountant|accounting|bookkeeper|"
    "chartered accountant|cpa|general ledger|accounts payable|accounts receivable|"
    "financial reporting|statutory audit|external audit|internal audit|auditor|"
    "record to report|controller|financial controller", []),
   ("tax", "Tax", "tax analyst|tax manager|taxation|transfer pricing|indirect tax|"
    "direct tax|gst|vat|tax consultant|tax associate", []),
   ("treasury", "Treasury & Capital", "treasury|cash management|liquidity management|"
    "fx trader corporate|capital planning", []),
   ("credit_risk", "Credit, Risk & Underwriting", "credit analyst|credit risk|"
    "underwriter|underwriting|loan officer|collections analyst|collections manager|"
    "collections executive|collections specialist|collections associate|credit and collections|"
    "market risk|counterparty risk|model risk|risk analyst|risk manager", []),
   ("insurance", "Insurance & Actuarial", "actuary|actuarial|insurance analyst|"
    "claims adjuster|claims manager|claims associate|claims management|claims processor|"
    "claims analyst|claims executive|claims specialist|claims examiner|claims representative|"
    "reinsurance|policy administration|"
    "insurance underwriter|loss control surveyor|insurance surveyor|"
    "loss adjuster|claims surveyor|risk surveyor|loss control", []),
   ("fin_ops", "Banking & Finance Operations", "banking operations|trade settlement|order to cash|procure to pay|o2c|p2p process|"
    "reconciliation analyst|clearing operations|custody operations|"
    "payments operations|kyc analyst|aml analyst|fund administration|"
    "middle office|back office", []),
   ("fintech", "Fintech & Payments", "payments product|fintech|merchant operations|"
    "card operations|lending operations|chargeback", []),
  ]),

 ("business", "Business, Sales & Marketing",
  "business",
  [
   ("sales", "Sales",
    "sales|selling|revenue",
    [
     ("ae", "Account Executive & Field Sales", "account executive|enterprise sales|"
      "field sales|territory manager|regional sales manager|"
      "key account manager|strategic account|account technology executive|technology account executive", []),
     ("sdr", "SDR / BDR & Inside Sales", "sales development representative|sdr|bdr|"
      "business development representative|inside sales|lead generation|"
      "demand generation rep|telecaller|telesales", []),
     ("retail_sales", "Retail & Counter Sales", "retail sales|sales associate|"
      "showroom sales|counter sales|store sales|sales executive retail", []),
     ("channel", "Channel & Partnerships", "channel sales|partner manager|"
      "partnerships|alliance manager|distributor management|reseller", []),
     ("sales_ops", "Sales Operations & Enablement", "sales operations|sales ops|"
      "revenue operations|revops|sales enablement|deal desk|"
      "sales compensation", []),
    ]),
   ("marketing", "Marketing",
    "marketing|marketer|advertising|brand",
    [
     ("growth", "Growth Marketing", "growth marketing|growth manager|"
      "user acquisition|retention marketing|lifecycle marketing|crm marketing|"
      "email marketing|conversion rate optimization", []),
     ("performance", "Performance & Paid Media", "performance marketing|paid media|"
      "paid search|ppc|sem|media buyer|google ads|meta ads|programmatic|"
      "campaign manager", []),
     ("seo_content", "SEO & Content Marketing", "seo|search engine optimization|"
      "content marketing|content marketer|blog manager|link building", []),
     ("brand_mktg", "Brand & Communications Marketing", "brand manager|brand marketing|"
      "creative strategist|marketing communications|campaign strategist", []),
     ("social", "Social Media & Influencer", "social media|community manager|"
      "influencer marketing|social media manager|creator partnerships", []),
     ("field_mktg", "Field & Event Marketing", "field marketing|event marketing|"
      "trade show|conference marketing|webinar", []),
    ]),
   ("bd_strategy", "Business Development & Strategy",
    "business development|corporate development|strategy|strategic|"
    "chief of staff|founder's office|founders office|founder's associate|founders associate|gtm strategy|"
    "commercial strategy|corporate strategy|market entry",
    []),
   ("consulting", "Consulting",
    "consultant|consulting|advisory|management consulting|strategy consulting|"
    "technology consulting|implementation consultant|transformation consultant|"
    "engagement manager",
    []),
   ("customer", "Customer Success & Support",
    "customer",
    [
     ("cs", "Customer Success & Account Management", "customer success|"
      "customer success manager|csm|account manager|client servicing|"
      "client partner|renewals manager|onboarding manager", []),
     ("support", "Customer Support & Service", "customer support|customer service|"
      "customer care|support specialist|support associate|contact center|"
      "call center|call centre|voice process|non voice process|"
      "chat support|customer experience|technical support associate|"
      "customer relations|bpo", []),
    ]),
   ("comms", "Communications & PR",
    "public relations|corporate communications|corporate communication|communications|communications manager|communications lead|"
    "internal communications|media relations|investor relations|"
    "press officer|publicist|spokesperson|corporate affairs",
    []),
  ]),

 ("operations", "Operations & Supply Chain",
  "operations|operational|ops",
  [
   ("supply_chain", "Supply Chain & Logistics",
    "supply chain|logistics|transportation|shipping|freight",
    [
     ("warehouse", "Warehouse & Fulfilment", "warehouse|fulfilment|fulfillment|"
      "picker|packer|inventory associate|material handler|stock associate|"
      "warehouse supervisor|distribution centre|distribution center", []),
     ("freight", "Freight, Air & Ocean", "air freight|ocean freight|freight forwarder|"
      "customs broker|customs clearance|import export|cargo|"
      "shipping coordinator|linehaul", []),
     ("lastmile", "Last Mile & Delivery", "delivery associate|delivery executive|"
      "delivery partner|last mile|courier|rider|dispatch coordinator|"
      "fleet manager|route planner", []),
     ("planning", "Planning & Inventory", "demand planner|supply planner|"
      "inventory planner|production planner|s&op|materials planner|"
      "inventory analyst|forecasting analyst", []),
     ("procurement", "Procurement & Sourcing", "procurement|sourcing manager|"
      "purchasing|buyer|category manager|vendor manager|supplier quality|"
      "contract manager procurement|strategic sourcing", []),
    ]),
   ("manufacturing", "Manufacturing & Quality",
    "manufacturing|production|factory|plant|shop floor|assembly",
    [
     ("prod_ops", "Production Operations", "production operator|machine operator|"
      "production supervisor|plant manager|shift incharge|line leader|"
      "assembly technician", []),
     ("quality", "Quality Assurance & Control", "quality control|quality assurance|"
      "qa/qc|quality inspector|quality engineer manufacturing|"
      "six sigma|quality manager|calibration|metrology|"
      "supplier audit|gmp|iso 9001", []),
     ("ehs", "EHS & Safety", "ehs|health and safety|safety officer|"
      "environmental health|hse|industrial safety|fire safety", []),
     ("maintenance", "Maintenance & Reliability", "maintenance technician|"
      "maintenance engineer|preventive maintenance|plant maintenance|"
      "reliability technician|breakdown maintenance", []),
    ]),
   ("bizops", "Business Operations",
    "business operations|bizops|strategy and operations|operations analyst|"
    "operations manager|city operations|market operations|"
    "process excellence|operational excellence|central operations",
    []),
   ("facilities", "Facilities & Real Estate",
    "facilities|facility manager|workplace|real estate|property manager|"
    "leasing|space management|building operations|janitorial supervisor|"
    "campus services|soft services",
    []),
   ("admin", "Administration & Office",
    "administrative assistant|executive assistant|office administrator|"
    "office manager|receptionist|front desk|data entry|back office executive|"
    "secretary|personal assistant|clerk|office coordinator",
    []),
   ("maritime_aviation", "Maritime & Aviation Operations",
    "",
    [
     ("seafarer", "Seafaring & Ship Crew", "seafarer|able seaman|deck officer|"
      "chief officer|second officer|ship captain|master mariner|"
      "chief engineer ship|marine crew|bosun|oiler|"
      "ship steward|offshore crew|dredging", []),
     ("aviation_crew", "Flight & Cabin Crew", "pilot|first officer|cabin crew|"
      "flight attendant|air hostess|flight steward|aircrew", []),
     ("ground_ops", "Airport & Ground Operations", "ground staff|ground handling|"
      "ramp agent|airport operations|baggage handler|"
      "load controller|air traffic|flight dispatcher", []),
     ("aircraft_maint", "Aircraft Maintenance", "aircraft maintenance|ame|"
      "licensed aircraft engineer|line maintenance|aircraft technician|"
      "avionics technician|avionic technician|avionics|aircraft structures", []),
    ]),
  ]),

 ("healthcare", "Healthcare & Life Sciences",
  "healthcare|health care|hospital|clinic|medical|clinical|patient",
  [
   ("physician", "Physicians & Clinical Specialties",
    "physician|doctor|consultant physician|resident doctor|medical officer|"
    "registrar|surgeon|surgery",
    [
     ("cardio", "Cardiology", "cardiology|cardiologist|cardiac surgeon|"
      "cardiothoracic|interventional cardiology|electrophysiology", []),
     ("neuro", "Neurology & Neurosurgery", "neurology|neurologist|neurosurgeon|"
      "neurosurgery|neurophysiology", []),
     ("onco", "Oncology", "oncology|oncologist|radiation oncology|medical oncology|"
      "surgical oncology|haemato oncology|hematology oncology", []),
     ("derm", "Dermatology", "dermatology|dermatologist|cosmetology|"
      "aesthetic medicine|trichology", []),
     ("obgyn", "Obstetrics & Gynaecology", "gynaecology|gynecology|gynaecologist|"
      "gynecologist|obstetrics|obstetrician|maternity consultant|fertility specialist|"
      "ivf consultant", []),
     ("paeds", "Paediatrics & Neonatology", "paediatrics|pediatrics|paediatrician|"
      "pediatrician|neonatology|neonatal|child specialist", []),
     ("ortho", "Orthopaedics", "orthopaedic|orthopedic|orthopaedics|orthopedics|"
      "joint replacement|spine surgeon|sports medicine surgeon", []),
     ("psych", "Psychiatry & Mental Health", "psychiatry|psychiatrist|psychologist|"
      "clinical psychology|counsellor|counselor|mental health|therapist mental", []),
     ("radiology", "Radiology & Imaging", "radiology|radiologist|"
      "interventional radiology|nuclear medicine|sonologist", []),
     ("anaesthesia", "Anaesthesia & Critical Care", "anaesthesia|anesthesia|"
      "anaesthesiologist|anesthesiologist|anaesthetist|consultant anaesthetist|intensivist|critical care physician", []),
     ("emergency_med", "Emergency Medicine", "emergency medicine|emergency physician|"
      "casualty medical officer|trauma surgeon|accident and emergency", []),
     ("general_med", "General & Internal Medicine", "general medicine|"
      "internal medicine|family physician|general practitioner|"
      "physician assistant|gastroenterology|nephrology|pulmonology|"
      "endocrinology|rheumatology|urology|ent specialist|ophthalmology|"
      "ophthalmologist", []),
     ("dental", "Dentistry", "dentist|dental surgeon|dental|orthodontist|"
      "endodontist|periodontist|dental hygienist", []),
    ]),
   ("nursing", "Nursing & Patient Care",
    "nurse|nursing|staff nurse|registered nurse|rn|gnm|anm|nursing officer|"
    "ward incharge|nurse practitioner|midwife|midwifery|"
    "patient care|caregiver|care assistant|home health aide|"
    "operation theatre|ot technician|icu nurse|critical care nurse|"
    "nursing superintendent",
    []),
   ("allied_health", "Allied Health & Therapy",
    "physiotherapy|physiotherapist|occupational therapy|occupational therapist|"
    "speech therapy|speech language pathologist|audiologist|"
    "radiographer|radiology technician|imaging technician|mri technician|"
    "ct technician|lab technician|laboratory technician|"
    "medical laboratory technologist|phlebotomist|dietitian|nutritionist|"
    "optometrist|prosthetist|respiratory therapist|dialysis technician|"
    "perfusionist|rehabilitation",
    []),
   ("emergency", "Emergency & Paramedical",
    "paramedic|emt|emergency medical technician|ambulance|first responder|"
    "emergency response|trauma technician",
    []),
   ("pharma", "Pharmacy & Pharmaceuticals",
    "pharmacist|pharmacy|pharmaceutical",
    [
     ("clinical_research", "Clinical Research & Trials", "clinical research|"
      "clinical trial|clinical research associate|cra|clinical data manager|"
      "site coordinator|principal investigator|clinical operations", []),
     ("reg_affairs", "Regulatory Affairs", "regulatory affairs|drug regulatory|"
      "dossier|cmc regulatory|fda submission|regulatory writer", []),
     ("pv", "Pharmacovigilance & Drug Safety", "pharmacovigilance|drug safety|"
      "adverse event|signal detection safety|aggregate reporting", []),
     ("medical_affairs", "Medical Affairs & MSL", "medical affairs|"
      "medical science liaison|msl|medical writer|medical advisor|"
      "medical information", []),
     ("formulation", "Formulation & Drug Development", "formulation|"
      "drug discovery|medicinal chemistry|analytical development|"
      "process chemistry|api manufacturing|adl|qc chemist", []),
    ]),
   ("biotech", "Biotech & Life Science R&D",
    "biotech|biotechnology|life sciences|molecular biology|microbiology|"
    "bioinformatics|genomics|computational biology|cell culture|"
    "immunology|biochemistry|biostatistics|assay development|"
    "protein engineering|crispr|sequencing|biomanufacturing|"
    "laboratory scientist|research technician",
    []),
   ("health_admin", "Healthcare Administration & Billing",
    "medical billing|medical coding|medical coder|clinical coding|clinical coder|"
    "coding analyst|coding officer|coding manager|coding auditor|revenue cycle|"
    "hospital administration|healthcare administrator|patient coordinator|"
    "front office hospital|health information management|"
    "claims processing medical|utilization review|credentialing",
    []),
   ("veterinary", "Veterinary",
    "veterinary|veterinarian|animal health|vet technician|livestock health",
    []),
   ("public_health", "Public & Community Health",
    "public health|epidemiology|epidemiologist|community health|"
    "health promotion|immunization|asha|health worker|"
    "global health|health policy",
    []),
  ]),

 ("legal", "Legal, Risk & Compliance",
  "legal|law|attorney|lawyer|counsel",
  [
   ("counsel", "Legal Counsel",
    "general counsel|corporate counsel|in-house counsel|legal counsel|"
    "commercial counsel|associate general counsel",
    [
     ("ip", "IP & Patents", "patent attorney|patent agent|intellectual property|"
      "trademark|patent prosecution|patent engineer|ip counsel", []),
     ("contracts", "Contracts & Commercial", "contract manager|contracts manager|contracts counsel|"
      "commercial contracts|contract negotiation|contract administrator|"
      "procurement counsel", []),
     ("corp_law", "Corporate & M&A Law", "corporate law|m&a counsel|"
      "securities counsel|capital markets counsel|company law", []),
     ("employment_law", "Employment & Labour Law", "employment law|labour law|"
      "labor law|employment counsel|industrial relations legal", []),
     ("privacy_law", "Privacy & Data Protection", "data protection officer|"
      "privacy counsel|gdpr|privacy program|data privacy", []),
    ]),
   ("litigation", "Litigation & Advocacy",
    "litigation|litigator|advocate|barrister|solicitor|"
    "dispute resolution|arbitration|trial attorney|prosecutor|"
    "public defender|court",
    []),
   ("paralegal", "Paralegal & Legal Operations",
    "paralegal|legal operations|legal assistant|legal executive|"
    "company secretary|cs trainee|legal researcher|documentation executive legal|"
    "notary|conveyancer",
    []),
   ("compliance", "Compliance, Risk & Governance",
    "compliance|regulatory compliance|governance|risk and compliance|"
    "grc|aml compliance|kyc compliance|sanctions|financial crime|"
    "fraud investigation|forensic audit|internal control|sox|"
    "operational risk|enterprise risk|third party risk|"
    "regulatory reporting|conduct risk|ethics officer",
    []),
  ]),

 ("people", "People & HR",
  "human resources|hr|people team|people operations|talent",
  [
   ("recruiting", "Talent Acquisition & Recruiting", "recruiter|recruitment|"
    "talent acquisition|technical recruiter|sourcer|staffing|"
    "hiring manager role|executive search|headhunter|"
    "recruitment consultant", []),
   ("campus_recruiting", "Campus & Early Careers Recruiting", "campus recruiter|"
    "university recruiting|early careers recruiter|"
    "graduate recruitment|early talent program manager", []),
   ("hrbp", "HR Business Partnering", "hr business partner|hrbp|"
    "people business partner|employee relations|hr generalist|"
    "hr manager|people partner", []),
   ("hr_ops", "HR Operations & Payroll", "hr operations|hr shared services|"
    "payroll|hris|workday hcm|hr analyst|onboarding specialist|"
    "employee lifecycle|hr administrator", []),
   ("comp_ben", "Compensation & Benefits", "compensation and benefits|"
    "total rewards|comp and ben|benefits administrator|"
    "compensation analyst|equity administration", []),
   ("learning", "Learning & Development", "learning and development|"
    "l&d|training manager|corporate trainer|capability development|"
    "leadership development|instructional design corporate", []),
   ("dei", "DEI & Culture", "diversity|inclusion|dei|belonging|"
    "culture manager|employee engagement", []),
  ]),

 ("education", "Education & Training",
  "education|teaching|academic|school|institute",
  [
   ("school_teaching", "School Teaching",
    "teacher|tgt|pgt|prt|primary teacher|nursery teacher|"
    "subject teacher|class teacher|montessori|kindergarten teacher|"
    "special educator|special education|homeroom",
    [
     # Curriculum board, nested under teaching the same way medical specialty is nested
     # under "Physicians" and practice area under "Counsel" above - a school hiring an
     # IB Hindi teacher and one hiring a CBSE Hindi teacher are looking for genuinely
     # different qualifications and experience, and a parent asking for "Teaching" still
     # gets both (ancestor credit, same as everywhere else in this tree).
     #
     # Every phrase here is a *plain literal phrase*, matched by exact n-gram lookup
     # (`_KW_INDEX`/`_phrase_hits`) - this file's keyword strings are not regex, whatever
     # they look like; `|` only separates alternatives, `_TOKEN_RE` only ever extracts
     # alnum words. That ruled out several natural-looking short forms: "IB" and "AP" are
     # both real acronyms elsewhere in ordinary English (investment banking, accounts
     # payable, Associated Press...) and matching them bare here would have miscategorised
     # any unrelated posting whose description happened to contain the letters, so every
     # short acronym below is written glued to a word that only occurs in a curriculum
     # context ("ib teacher", "ib pyp", "ap biology"), never on its own.
     ("board_ib", "IB (PYP / MYP / DP)",
      # Bare "pyp"/"myp" are safe - they name nothing outside the IB system. Bare "ib"
      # and "dp" are not (investment banking; deputy/down payment/display picture), so
      # those stay glued to a word that only occurs in a curriculum context. Titles
      # interpose the subject ("IB Hindi Teacher"), which an exact-phrase index cannot
      # bridge - accepted as a real, bounded miss rather than loosening the acronym.
      "pyp|myp|international baccalaureate|ib teacher|ib school|ib curriculum|"
      "ib coordinator|ib diploma|ib dp|dp teacher|dp coordinator|"
      "diploma programme coordinator|primary years programme|middle years programme",
      []),
     ("board_igcse", "IGCSE / Cambridge / A-Level",
      "igcse|cambridge international|cambridge curriculum|cambridge teacher|"
      "a level teacher|a levels teacher|edexcel|british curriculum|"
      "cie examiner|cambridge assessment",
      []),
     ("board_cbse", "CBSE",
      # Unlike IB/AP, CBSE (Central Board of Secondary Education) names nothing else in
      # ordinary English - safe bare.
      "cbse",
      []),
     ("board_icse", "ICSE / ISC",
      # ICSE is similarly unambiguous; bare "isc" is not (International Society for...,
      # exchange tickers), so that one stays glued to "school"/"board".
      "icse|isc school|isc board|council for the indian school",
      []),
     ("board_american", "American Curriculum (AP / Common Core)",
      "ap teacher|ap biology|ap chemistry|ap physics|ap calculus|"
      "advanced placement teacher|common core curriculum|american curriculum school",
      []),
     ("board_state", "State Board / NIOS",
      "state board teacher|state syllabus|state board school|"
      "nios teacher|matriculation board",
      []),
    ]),
   ("higher_ed", "Higher Education & Faculty",
    "professor|assistant professor|associate professor|lecturer|"
    "faculty|academic staff|dean|visiting faculty|adjunct|"
    "teaching assistant|research supervisor",
    []),
   ("edtech", "EdTech, Tutoring & Instructional Design",
    "tutor|tutoring|academic counsellor|academic counselor|mentor|"
    "instructional designer|curriculum developer|curriculum designer|"
    "content developer education|subject matter expert|"
    "learning experience designer|assessment developer|"
    "doubt solving|academic content",
    []),
   ("edu_admin", "Education Administration & Admissions",
    "principal school|vice principal|academic coordinator|"
    "admissions counsellor|admissions officer|registrar academic|"
    "school administrator|education coordinator|placement officer",
    []),
   ("coaching", "Coaching & Skill Training",
    "career coach|life coach|skill trainer|vocational trainer|"
    "soft skills trainer|language trainer|sports coach|fitness trainer|"
    "yoga instructor|personal trainer",
    []),
  ]),

 ("public", "Public Sector, Policy & Social Impact",
  "government|public sector|civil service|ngo|non profit|nonprofit",
  [
   ("policy", "Public Policy & Government Affairs", "public policy|policy analyst|"
    "policy manager|government affairs|government relations|"
    "legislative affairs|regulatory policy|policy research|"
    "think tank|lobbying", []),
   ("development", "Development & Social Impact", "development sector|"
    "programme officer|program officer ngo|monitoring and evaluation|"
    "livelihoods|community mobilizer|csr|social impact|"
    "grant writer|fundraising|philanthropy|humanitarian", []),
   ("urban", "Urban Planning & Infrastructure Policy", "urban planner|"
    "town planning|transport planner|smart city|"
    "infrastructure policy", []),
   ("diplomacy", "International Relations & Diplomacy", "diplomat|foreign service|"
    "international relations|multilateral|united nations|"
    "trade policy|geopolitical analyst", []),
   ("defence", "Defence, Armed Forces & Intelligence", "armed forces|"
    "defence services|military|soldier|officer cadet|"
    "intelligence analyst|border security|coast guard|"
    "defence research", []),
  ]),

 ("trades", "Skilled Trades & Field Services",
  "technician|tradesman|field service",
  [
   ("electrical_trade", "Electrical & Instrumentation", "electrician|"
    "electrical technician|instrumentation technician|wireman|"
    "lineman|panel wiring|electrical supervisor", []),
   ("mech_trade", "Mechanical Trades", "plumber|welder|fitter|machinist|"
    "cnc operator|turner|lathe operator|hvac technician|"
    "refrigeration technician|millwright|rigger|boilermaker", []),
   ("construction", "Construction & Site Work", "construction worker|mason|"
    "carpenter|painter|scaffolder|site supervisor|foreman|"
    "steel fixer|plasterer|roofer|heavy equipment operator|"
    "crane operator|chef de chantier|conducteur de travaux", []),
   ("auto_trade", "Automotive Service", "automotive technician|auto mechanic|"
    "vehicle technician|service advisor|body shop|"
    "two wheeler mechanic|diesel mechanic", []),
   ("driving", "Driving & Transport", "driver|truck driver|hgv|cdl driver|"
    "chauffeur|bus driver|forklift operator|cab driver", []),
   ("security_services", "Security Services", "security guard|security officer|"
    "security supervisor|bouncer|patrol officer|cctv operator|"
    "loss prevention|gunman|watchman", []),
   ("cleaning", "Cleaning & Housekeeping Services", "housekeeping|janitor|"
    "cleaner|custodian|sanitation worker|pest control|"
    "laundry attendant", []),
   ("landscaping", "Landscaping, Gardening & Grounds", "landscaping|gardener|"
    "horticulture|agronomist|farm supervisor|agriculture officer|"
    "dairy|aquaculture|plantation", []),
  ]),

 ("hospitality", "Hospitality, Travel & Retail",
  # `retail`, `store` and `guest` were bare tokens here and pulled in roles that have
  # nothing to do with hospitality - measured on the live index: "RETAIL RISK ASSOCIATE I"
  # at BBVA (a bank), "Senior Manager, Commerce & Retail Media" at Dentsu (advertising),
  # and a "Windows Systems Administrator" at BAE all sat under `hospitality`. Same rule
  # this file already applies to short ambiguous acronyms: a token that is ordinary
  # English elsewhere has to stay glued to a word that only occurs in this context. The
  # qualified forms ("retail manager", "retail operations", "store manager") already live
  # on hospitality/retail_ops, which is where they belong.
  "hospitality|hotel|resort|restaurant|guest services|guest relations|front office hotel",
  [
   ("hotel_ops", "Hotel Operations", "front office executive|guest relations|"
    "concierge|duty manager|hotel manager|reservations executive|"
    "housekeeping supervisor|bell desk|night auditor|"
    "rooms division|revenue manager hotel", []),
   ("fnb", "Food & Beverage", "chef|sous chef|commis|kitchen staff|cook|"
    "baker|pastry|bartender|barista|waiter|waitress|server restaurant|"
    "waiting staff|wait staff|waitstaff|bar staff|bar and waiting staff|"
    "kitchen team|kitchen assistant|kitchen porter|kitchen hand|dishwasher|"
    "boucher|charcutier|boulanger|plongeur|cuisinier|cuisiniere|serveur|serveuse|"
    "commis de cuisine|chef de rang|second de cuisine|koch|kochin|kuchenhilfe|"
    "cocinero|cocinera|camarero|camarera|mesero|mesera|"
    "steward|f&b|food and beverage|catering|banquet|"
    "restaurant manager|kitchen manager|food safety", []),
   ("travel", "Travel & Tourism", "travel consultant|travel agent|"
    "tour guide|tour operator|holiday consultant|"
    "visa consultant|cruise staff|destination manager|"
    "ticketing executive", []),
   ("retail_ops", "Retail Operations", "store manager|retail manager|"
    "assistant store manager|visual merchandiser|merchandising|"
    "cashier|checkout|stock associate retail|"
    "bottle shop|liquor store|bws liquor|"
    "category buyer|retail operations|shop floor", []),
   ("events", "Events & Banqueting", "event manager|event coordinator|"
    "event executive|wedding planner|banquet manager|"
    "conference producer|exhibition manager", []),
   # Salons, spas and personal care: a large employer of people who were landing in film
   # ("Freelance Makeup Artist") or motion design ("Hair Stylist / Colorist").
   ("beauty_wellness", "Beauty, Spa & Wellness", "hair stylist|hairstylist|hairdresser|"
    "barber|hair colorist|colorist hair|beautician|cosmetologist|esthetician|aesthetician|"
    "makeup artist|nail technician|nail artist|spa therapist|massage therapist|"
    "spa manager|spa attendant|salon manager|salon assistant|beauty advisor|"
    "beauty therapist|skin therapist|lash technician|brow artist", []),
  ]),

 ("media", "Media, Entertainment & Gaming",
  "media|entertainment|studio|publishing",
  [
   ("gaming", "Gaming",
    "game|gaming|video game",
    [
     ("game_design", "Game Design", "game designer|level designer|"
      "systems designer game|narrative designer|combat designer|"
      "economy designer|quest designer", []),
     ("game_art", "Game Art & Animation", "game artist|character artist|"
      "environment artist|concept artist|technical artist|"
      "3d modeler game|rigging artist|vfx artist game", []),
     ("game_eng", "Game Programming", "game programmer|gameplay|gameplay engineer|"
      "gameplay programmer|game developer|engine programmer|graphics programmer|"
      "rendering engineer|unreal engine|unreal developer|unity developer|"
      "game engine|physics programmer|network programmer game", []),
     ("game_prod", "Game Production & QA", "game producer|"
      "game qa|game tester|live ops|player support|"
      "release manager game", []),
    ]),
   ("film_tv", "Film, TV & Broadcast",
    "film|television|broadcast|production house|ott",
    [
     # Not bare "assistant director": in titles it is mostly "Assistant Director, Sales" or
     # "Assistant Director of Forensic Psychology", which landed here.
     ("film_prod", "Production & Direction", "line producer|"
      "first assistant director|1st assistant director|second assistant director|"
      "2nd assistant director|production manager film|director film|film director|"
      "showrunner|casting director|casting assistant|location manager|"
      "production coordinator film|production assistant film|film producer|"
      "tv producer|television producer|post production supervisor|film editor", []),
     ("film_craft", "Camera, Lighting & Craft", "gaffer|grip|"
      "director of photography|dop|lighting technician|"
      "sound recordist|boom operator|art director film|"
      "production designer film|costume designer|sfx makeup artist|prosthetics artist", []),
     ("screenwriting", "Screenwriting & Development",
      "screenwriter|script writer|story editor|development executive", []),
    ]),
   ("journalism", "Journalism & Publishing",
    "journalist|reporter|correspondent|news editor|sub editor|"
    "news anchor|newsroom|photojournalist|fact checker|"
    "publishing editor|acquisitions editor|commissioning editor",
    []),
   # People whose work is a channel and audience of their own, and the agencies that manage
   # them. Not bare "influencer" (influencer *marketing* is a brand role) or "talent manager"
   # (in HR, talent management means people development).
   ("creator", "Creators & Talent Management",
    "content creator|youtuber|youtube creator|video essayist|ugc creator|live streamer|"
    "creator manager|creator talent manager|talent manager creators|talent manager creator|"
    "influencer talent manager|artist manager|celebrity manager|talent management executive|"
    "creator success manager|creator operations",
    []),
   ("sports", "Sports & Athletics",
    "athlete|sports manager|sports analyst|team manager sports|"
    "scout|referee|umpire|sports physiotherapist|strength and conditioning",
    []),
  ]),
]


def _build(nodes, prefix=""):
    out = {}
    order = []
    for nid, name, kw, children in nodes:
        path = f"{prefix}{nid}"
        keywords = [k.strip() for k in kw.split("|") if k.strip()] if kw else []
        child_paths = []
        sub, sub_order = _build(children, path + "/")
        for cid, _n, _k, _c in children:
            child_paths.append(f"{path}/{cid}")
        out[path] = {
            "id": nid, "path": path, "name": name,
            "kw": keywords, "children": child_paths,
            "depth": path.count("/") + 1,
        }
        order.append(path)
        out.update(sub)
        order.extend(sub_order)
    return out, order


def _with_specialities(tree):
    """The tree plus what subfields.py adds: whole fields, missing specialities, and the third
    level under every speciality it splits. Written there, so this table keeps its shape."""
    def kids(path, children):
        have = {c[0] for c in children}
        return list(children) + [(sid, name, "", []) for sid, name, _rx in subfields.SUBFIELDS.get(path, ())
                                 if sid not in have]
    out = []
    for fid, fname, kw, children in list(tree) + [(f, n, "", [(i, t, "", []) for i, t in c])
                                                  for f, n, c in subfields.NEW_FIELDS]:
        children = list(children) + [(i, t, "", []) for f, i, t in subfields.NEW_SPECIALITIES if f == fid]
        out.append((fid, fname, kw, [(i, t, k, kids(f"{fid}/{i}", c)) for i, t, k, c in children]))
    return out


CATEGORY_INDEX, CATEGORY_ORDER = _build(_with_specialities(_T))
ROOT_CATEGORIES = [p for p in CATEGORY_ORDER if "/" not in p]

# Titles the tree above missed, measured on the 27,792 live rows that had no category: store
# and warehouse floor roles, wealth and branch banking, plant and trade work, and the same
# roles as they are titled across Europe and Latin America (German postal and logistics
# boards alone were ~4,000 of them). Written accent-free; titles are folded the same way.
_EXTRA_KEYWORDS = {
    "operations/supply_chain/lastmile": [
        "postbote", "paketzusteller", "briefzusteller", "zusteller", "kurier", "kurierfahrer",
        "mail carrier", "postal carrier", "letter carrier", "rural carrier", "livreur", "livreuse",
        "repartidor", "repartidora", "mensajero", "entregador", "motoboy", "bezorger", "postbode",
        "dostawca", "fattorino", "corriere", "delivery driver"],
    "operations/supply_chain/warehouse": [
        "sortierer", "lagermitarbeiter", "lagerist", "lagerhelfer", "paketsortierung",
        "kommissionierer", "preparateur de commandes", "preparateur", "preparatrice", "cariste",
        "magasinier", "auxiliar logistico", "auxiliar de almacen", "almacenista", "operario de almacen",
        "magazijnmedewerker", "orderpicker", "pracownik magazynu", "magazynier", "magazziniere",
        "material handler", "package handler", "stock associate", "stocker", "forklift operator",
        "forklift driver", "inventory specialist", "warehouse associate"],
    "operations/supply_chain/planning": ["material planner", "materialdisponent", "disponent"],
    "hospitality/retail_ops": [
        "department supervisor", "store support", "store associate", "lot associate",
        "counter service", "retail merchandiser", "merchandiser", "front end associate",
        "sales floor associate", "store lead", "vendedor", "vendedora", "dependiente",
        "dependienta", "cajero", "cajera", "kassierer", "kassiererin", "verkaufer", "verkauferin",
        "vendeur", "vendeuse", "caissier", "caissiere", "employe libre service", "commesso",
        "commessa", "cassiere", "winkelmedewerker", "verkoper", "kasjer", "sprzedawca",
        "sprzedawczyni", "repositor", "reponedor"],
    "trades/security_services": [
        "asset protection", "loss prevention", "pracownik ochrony", "ochrona", "ochrony",
        "zastitar", "cuvar", "beveiliger", "agent de securite", "agent de surete", "vigile",
        "vigilante", "guardia de seguridad", "sicherheitsmitarbeiter", "sicherheitsdienst",
        "werkschutz", "guardia giurata"],
    "finance/am": ["investment advisor", "investment adviser", "client advisor", "wealth executive",
                   "wealth advisor", "financial advisor", "financial adviser", "private banker"],
    "finance/fin_ops": ["personal banker", "universal banker", "relationship banker", "branch banker",
                        "bank teller"],
    "finance/credit_risk": ["loan originator", "mortgage loan originator", "mortgage advisor",
                            "mortgage adviser", "credit officer"],
    "finance/accounting": ["f&a", "r2r", "record to report", "i2c", "invoice to cash", "comptable",
                           "buchhalter", "buchhalterin", "contable", "contador", "contadora",
                           "boekhouder", "ksiegowy", "ksiegowa", "contabile"],
    "finance/insurance": ["insurance agent", "life insurance agent", "auto damage", "claims representative",
                          "insurance sales agent", "insurance advisor"],
    "business/sales": ["entry level manager", "entry level leader", "asesor comercial", "ejecutivo comercial",
                       "ejecutivo de ventas", "attache commercial", "charge d'affaires", "conseiller commercial",
                       "vertriebsmitarbeiter", "aussendienst", "aussendienstmitarbeiter", "vertrieb", "verkoopadviseur",
                       "przedstawiciel handlowy", "account representative", "sales agent"],
    "business/marketing": ["campus ambassador", "brand ambassador", "marketeer"],
    "operations/manufacturing/prod_ops": [
        "assembler", "assembly operator", "assembly technician", "produktionsmitarbeiter",
        "produktionshelfer", "maschinenbediener", "maschinenfuhrer", "operario de produccion",
        "operario", "operaria", "operador de produccion", "ouvrier", "operateur de production",
        "operatrice de production", "operatore di produzione", "productiemedewerker",
        "operator produkcji", "pracownik produkcji", "line operator"],
    "operations/manufacturing/quality": ["quality specialist", "quality technician", "quality auditor"],
    "trades/auto_trade": ["automotive detailer", "detailer", "kfz", "kfz techniker", "kfz mechatroniker",
                          "kfz mechaniker", "mecanicien automobile", "mecanico automotriz", "autoteknieker"],
    "trades/mech_trade": ["mechatroniker", "monteur", "mecanicien", "mecanico", "schlosser",
                          "industriemechaniker", "zerspanungsmechaniker", "soudeur", "soldador",
                          "lasser", "spawacz", "tornero", "fresador"],
    "trades/electrical_trade": ["installationstechniker", "elektroniker", "elektriker", "electricien",
                                "electricista", "elektricien", "elektryk", "elettricista"],
    "trades": ["servicetechniker", "techniker", "technicien", "tecnico", "technik", "technicus"],
    "trades/construction": ["conducteur de travaux", "chef de chantier", "macon", "ouvrier du batiment",
                            "bauleiter", "maurer", "zimmermann", "albanil", "obrero", "carpintero",
                            "metselaar", "timmerman", "murarz", "ciesla", "muratore", "carpentiere",
                            "travaux"],
    "trades/driving": ["lkw fahrer", "fahrer", "berufskraftfahrer", "conducteur", "chofer", "conductor",
                       "motorista", "vrachtwagenchauffeur", "kierowca", "autista"],
    "trades/cleaning": ["reinigungskraft", "agent d'entretien", "agent de proprete", "limpiador",
                        "limpiadora", "schoonmaker", "sprzataczka", "addetto alle pulizie"],
    "hospitality/fnb": ["dietary aide", "food service worker", "kitchen helper", "kuchenhilfe",
                        "cuisinier", "cocinero", "cocinera", "camarero", "camarera", "serveur",
                        "serveuse", "kellner", "kellnerin", "barista"],
    "healthcare/allied_health": ["social worker", "social services", "msw", "master social worker"],
    "healthcare": ["clinician"],
    "people": ["human resource"],
    "people/learning": ["training associate", "training specialist", "trainer"],
    "education": ["instructor", "child and youth program", "youth program", "childcare", "child care",
                  "daycare", "preschool"],
    "media": ["translator", "translators", "linguist", "linguists", "interpreter", "localization specialist"],
}
# A second pass over what was still uncategorised after the first.
_MORE_KEYWORDS = {
    "finance": ["banker", "banquero", "banquera", "bancario", "relationship manager", "bank"],
    "finance/am": ["wealth manager", "wealth management advisor"],
    "finance/credit_risk": ["mortgage specialist", "mortgage", "loan processor", "loan specialist"],
    "trades/mech_trade": ["mechanic", "diesel mechanic", "heavy equipment mechanic", "millwright"],
    "trades/auto_trade": ["auto repair", "parts advisor", "parts specialist", "tire technician",
                          "lube technician"],
    "trades/construction": ["superintendent", "construction", "foreman", "estimator", "installer"],
    "trades/electrical_trade": ["betriebstechnik", "elektronikerin"],
    "trades/security_services": ["canine handler", "k9 handler"],
    "operations/manufacturing/quality": ["inspector", "quality inspector"],
    "operations/manufacturing/maintenance": ["maintenance"],
    "operations/manufacturing/ehs": ["safety"],
    "operations/supply_chain/planning": ["planner"],
    "operations/supply_chain": ["order management", "order handling", "inventory control"],
    "operations/supply_chain/warehouse": ["fachkraft lagerung", "lagerung", "lagerlogistik",
                                          "fachkraft fur lagerlogistik"],
    "operations/admin": ["virtual assistant", "kaufmann", "kauffrau", "burokaufmann", "burokauffrau",
                         "buromanagement", "secretaria", "secretaire", "assistente amministrativo"],
    "business/customer/support": ["kundenberatung", "kundendienstberater", "kundenberater",
                                  "kundenservice", "atencion al cliente", "service client"],
    "business/sales/sdr": ["tele commercial", "telecommercial", "telemarketer", "telesales"],
    "hospitality/retail_ops": ["shift supervisor", "district manager", "assistant store manager",
                               "responsable de departement"],
    "engineering": ["ingenieur", "ingenieurin", "ingeniero", "ingeniera", "ingegnere", "inzynier",
                    "engenheiro", "engenheira"],
}
# Sector title vocabulary measured missing on the live index (titles with these words had
# no field, or the field of whatever the description mentioned): US/UK/Indian forms of
# clinical, hotel, kitchen, sales and creative roles. Single words only where they are
# unambiguous as a job title; ambiguous ones ("server", "host") only inside a phrase.
_SECTOR_KEYWORDS = {
    "healthcare/nursing": ["lpn", "licensed practical nurse", "lvn", "licensed vocational nurse",
                           "cna", "certified nursing assistant", "nursing assistant", "nurse aide",
                           "patient care technician", "patient care assistant", "pct",
                           "nurse anesthetist", "crna", "nurse manager", "charge nurse",
                           "clinical nurse", "travel nurse", "rn case manager", "home care nurse",
                           "healthcare assistant", "health care assistant", "support worker",
                           "personal care assistant", "personal support worker",
                           "direct support professional"],
    "healthcare/allied_health": ["medical assistant", "certified medical assistant", "surgical technologist",
                                 "surgical tech", "sterile processing", "sterile processing technician",
                                 "histotechnician", "histotechnologist", "histology technician",
                                 "cytotechnologist", "medical technologist", "medical laboratory scientist",
                                 "clinical laboratory scientist", "lab assistant", "sonographer",
                                 "diagnostic medical sonographer", "ultrasound technician",
                                 "ultrasound technologist", "radiologic technologist", "rad tech",
                                 "x ray technician", "x ray technologist", "ct technologist",
                                 "mri technologist", "mammography technologist",
                                 "nuclear medicine technologist", "cardiovascular technologist",
                                 "ekg technician", "echocardiographer", "physical therapist",
                                 "physical therapist assistant", "physical therapy",
                                 "occupational therapy assistant", "cota", "speech therapist", "slp",
                                 "behavior technician", "registered behavior technician", "rbt",
                                 "behavior therapist", "aba therapist", "bcba", "audiology", "orthotist",
                                 "pharmacy technician", "pharmacy assistant", "dental assistant",
                                 "anesthesia technician", "eeg technician", "polysomnographic technologist",
                                 "athletic trainer", "exercise physiologist"],
    "healthcare/physician": ["hospitalist", "attending physician", "resident physician", "locum",
                             "locum tenens", "medical director", "mbbs", "surgeon", "general surgeon",
                             "urologist", "nephrologist", "pulmonologist", "endocrinologist",
                             "ent surgeon", "ophthalmologist", "pathologist", "rheumatologist"],
    "healthcare/physician/psych": ["mental health counselor", "mental health therapist", "lcsw",
                                   "licensed clinical social worker", "licensed professional counselor",
                                   "psychotherapist", "behavioral health", "substance abuse counselor",
                                   "addiction counselor", "marriage and family therapist", "lmft"],
    "healthcare/pharma": ["staff pharmacist", "clinical pharmacist", "retail pharmacist", "pharmacy manager",
                          "medical representative"],
    "healthcare/veterinary": ["vet tech", "veterinary technician", "veterinary assistant", "veterinary nurse",
                              "kennel attendant", "animal care attendant", "associate veterinarian"],
    "healthcare/health_admin": ["patient access representative", "patient service representative",
                                "medical receptionist", "unit secretary", "health unit coordinator",
                                "medical scribe", "medical records", "prior authorization"],
    "hospitality/hotel_ops": ["front desk agent", "front desk associate", "front desk clerk",
                              "front desk supervisor", "front desk manager", "front office manager",
                              "front office associate", "guest service agent", "guest service associate",
                              "guest services agent", "guest service representative",
                              "guest service manager", "guest service host", "guest experience",
                              "room attendant", "guest room attendant", "housekeeping attendant",
                              "hotel housekeeper", "executive housekeeper", "housekeeping manager",
                              "laundry attendant", "houseman", "house person", "bellman", "bellhop",
                              "bell attendant", "bell person", "valet attendant", "valet parker", "doorman",
                              "reservations agent", "reservations manager", "hotel general manager",
                              "director of rooms", "rooms division manager", "hotel sales manager",
                              "night audit", "lifeguard", "pool attendant", "recreation attendant"],
    "hospitality/fnb": ["line cook", "prep cook", "short order cook", "grill cook", "kitchen porter",
                        "dishwasher", "busser", "busperson", "food runner",
                        "lead server", "head server", "banquet server", "dining server", "cocktail server",
                        "food server", "restaurant server", "breakfast server", "room service server",
                        "server assistant", "server bartender", "fine dining server",
                        "restaurant host", "hostess", "executive chef", "chef de cuisine", "chef de partie",
                        "demi chef", "pastry chef", "pastry cook", "culinary", "kitchen supervisor",
                        "kitchen assistant", "food service worker", "food service", "dietary aide",
                        "cafeteria", "sommelier", "mixologist", "beverage manager", "bar manager",
                        "barback", "pizza maker", "sushi chef", "tandoor chef", "commis chef",
                        "restaurant general manager"],
    "hospitality/travel": ["cabin crew", "flight attendant", "ground staff", "check in agent", "gate agent",
                           "ticket agent", "tour manager", "travel advisor"],
    "hospitality/events": ["event planner", "event specialist", "event producer", "events manager",
                           "events coordinator", "catering sales manager", "venue manager"],
    "business/sales": ["sales representative", "sales rep", "sales specialist", "sales manager",
                       "sales consultant", "sales executive", "sales officer", "sales advisor",
                       "sales agent", "sales director", "head of sales", "sales lead",
                       "outside sales", "medical sales", "insurance sales", "insurance agent",
                       "real estate agent", "realtor", "leasing consultant", "leasing agent",
                       "loan officer", "mortgage loan officer", "area sales manager",
                       "territory sales", "sales trainee", "sales intern", "pre sales", "presales",
                       "telecaller", "tele caller", "field sales executive", "door to door sales",
                       "direct sales", "b2b sales", "saas sales"],
    "business/sales/ae": ["enterprise account executive", "strategic account manager", "client partner"],
    "business/marketing/social": ["content creator", "ugc creator", "social media specialist",
                                  "social media coordinator", "social media executive",
                                  "social media strategist", "social media intern", "tiktok",
                                  "instagram", "youtube", "creator manager", "influencer manager",
                                  "digital creator"],
    "design/motion_video": ["video specialist", "video production", "video content", "multimedia producer",
                            "multimedia specialist", "multimedia designer", "post producer",
                            "assistant editor", "finishing editor", "motion graphics designer"],
    "design/graphic": ["marketing designer", "creative designer", "art director", "associate art director",
                       "creative director", "junior designer", "senior designer", "packaging designer",
                       "print designer", "creative services"],
    "design/photography": ["photo stylist", "food stylist", "prop stylist", "imaging specialist"],
    "media/film_tv": ["documentary series", "camera operator", "camera assistant", "cameraman", "broadcast engineer", "broadcast technician", "master control operator",
                      "news producer", "tv production", "television production", "film production",
                      "post production coordinator", "camera assistant", "floor manager"],
    "media/journalism": ["news writer", "staff writer", "editor in chief", "managing editor",
                         "copy editor", "podcast producer", "video journalist"],
    "trades/cleaning": ["housekeeper", "environmental services", "evs technician"],
}
# UK (NHS) titles. Never bare "gp": in finance it is a general partner.
for _path, _extra in {
    "healthcare/physician/general_med": ["salaried gp", "locum gp", "gp partner", "pcn gp", "gp registrar",
                                         "gp trainee", "specialty doctor", "speciality doctor",
                                         "clinical fellow", "foundation doctor", "core trainee",
                                         "specialty registrar", "consultant in"],
    "healthcare/nursing": ["carer", "senior carer", "night carer", "care worker", "senior care worker",
                           "healthcare support worker", "health care support worker", "nursing associate",
                           "trainee nursing associate", "assistant practitioner", "staff nurse band",
                           "ward sister", "district nurse", "community nurse", "practice nurse",
                           "health visitor", "school nurse", "dental nurse", "theatre nurse"],
    "healthcare/allied_health": ["speech and language therapist", "biomedical scientist", "clinical scientist",
                                 "operating department practitioner", "theatre practitioner", "podiatrist",
                                 "orthoptist", "occupational therapist", "therapy assistant",
                                 "rehabilitation assistant", "healthcare scientist", "physiotherapy assistant",
                                 "diagnostic radiographer", "therapeutic radiographer", "dietetic assistant"],
    "healthcare/physician/psych": ["psychological wellbeing practitioner", "mental health practitioner",
                                   "mental health nurse", "cbt therapist", "clinical psychologist",
                                   "autism assessor", "talking therapies"],
    "healthcare/health_admin": ["ward clerk", "medical secretary", "gp receptionist", "patient services",
                                "practice manager", "clinical coder", "booking clerk"],
}.items():
    _SECTOR_KEYWORDS.setdefault(_path, []).extend(_extra)
# Hospital consultants by specialty ("Consultant Hepatologist" was filed under business consulting), the
# physiologists who work beside them, and pharma's field sales, which carries the specialty it sells in its name.
for _path, _extra in {
    "healthcare/physician": ["pathologist", "histopathologist", "cellular pathologist", "otolaryngologist",
                             "haematologist", "hematologist", "surgical consultant", "maxillofacial consultant",
                             "colorectal consultant", "consultant microbiologist", "clinical fellow", "trust doctor", "trust registrar",
                             "specialty doctor", "foundation doctor"],
    "healthcare/physician/general_med": ["gastroenterologist", "hepatologist", "rheumatologist", "geriatrician", "nephrologist",
                                         "endocrinologist", "pulmonologist", "urologist", "respiratory physician",
                                         "diabetologist", "allergist", "infectious diseases consultant"],
    "healthcare/physician/paeds": ["neonatologist"],
    "healthcare/allied_health": ["cardiac physiologist", "clinical physiologist", "respiratory physiologist", "neurophysiologist",
                                 "cardiac scientist", "hand therapist", "music therapist", "art therapist", "drama therapist"],
    "business/sales": ["specialty representative", "specialty sales representative", "pharma representative",
                       "pharma sales", "pharmaceutical sales"],
}.items():
    _SECTOR_KEYWORDS.setdefault(_path, []).extend(_extra)
# The commonest titles that had no category at all in 15,913 read from 260 boards on 1 January 2027: everyday French,
# German, Dutch, Spanish, Portuguese and Italian jobs, and some plain English ones.
for _path, _extra in {
    "healthcare/nursing": ["infirmier", "infirmiere", "infirmier diplome d'etat", "aide soignant", "aide soignante", "cadre de sante",
                           "pflegefachkraft", "pflegefachperson", "pflegefachfrau", "pflegefachmann", "pflegekraft", "pflegehelfer", "krankenpfleger",
                           "krankenschwester", "altenpfleger", "gesundheits und krankenpfleger", "verpleegkundige", "verzorgende",
                           "enfermera", "enfermero", "enfermeiro", "enfermeira", "infermiere", "infermiera", "pielegniarka"],
    "healthcare/allied_health": ["orthophoniste", "kinesitherapeute", "masseur kinesitherapeute", "ergotherapeute", "psychomotricien",
                                 "manipulateur en electroradiologie", "heilerziehungspfleger", "physiotherapeut", "sozialarbeiter", "sozialpadagoge",
                                 "ergotherapeut", "logopade", "fisioterapeuta"],
    "healthcare/physician": ["facharzt", "assistenzarzt", "oberarzt", "chefarzt", "medecin", "medico", "arzt"],
    "business/sales/retail_sales": ["conseiller de vente", "conseillere de vente", "conseiller de mode", "agent de ventes", "asesor de venta",
                                    "asesor de ventas", "asistente de ventas", "assistente de vendas", "assistente de venda", "consultor de vendas",
                                    "verkoopmedewerker", "addetto vendita", "addetto alla vendita", "addetto a vendita", "addetto vendite",
                                    "verkaufsmitarbeiter", "asistent vanzari", "asistent prodeje", "asistent ka prodeje", "asistent ka predaja"],
    "business/sales": ["account director", "specialist seller", "gebietsverkaufsleiter", "kam", "commercial excellence"],
    "hospitality/retail_ops": ["hote de caisse", "hotesse de caisse", "directeur magasin", "directeur de magasin", "directeur adjoint magasin",
                               "responsable magasin", "filialleitung", "stellvertretende filialleitung", "filialleiter", "gerente de tienda"],
    "operations/maritime_aviation/ground_ops": ["agentes de rampa", "agente de rampa", "agentes de pasaje", "agente de pasaje", "ramp agent"],
    "operations/supply_chain/procurement": ["supply manager", "global supply manager", "acheteur", "acheteuse", "einkaufer", "comprador", "commodity manager"],
    "operations/supply_chain/planning": ["master scheduler"],
    "operations/supply_chain/warehouse": ["manutentionnaire", "team member packing", "reachtruckchauffeur", "heftruckchauffeur", "materials associate", "material coordinator", "materials coordinator"],
    "operations/manufacturing/prod_ops": ["press operator", "bindery operator", "mitarbeiter endmontage", "produktionsmitarbeiter", "operateur de production"],
    "operations/manufacturing/ehs": ["eh&s specialist", "eh&s manager"],
    "trades/mech_trade": ["tuyauteur", "chaudronnier", "soudeur", "sheet metal worker", "schweisser", "industriemechaniker"],
    "trades/construction": ["light equipment operator", "heavy equipment operator"],
    "trades/security_services": ["luftsicherheitskontrollpersonal", "ordningsvakt", "ordningsvakter", "vaktare", "mobiel surveillant"],
    "trades/cleaning": ["agent de proprete", "chef d'equipe proprete", "reinigungskraft", "schoonmaker"],
    "engineering/it_support/sysadmin": ["systems administrator", "it systems administrator", "network administrator", "administrateur systemes"],
    "engineering/core_eng/mechanical": ["structural analyst"],
    "product/program": ["program management", "project management", "charge de projet", "charge de projets", "directeur de projet", "gerant de projets"],
    "business/customer/cs": ["client success", "client success specialist"],
    "people/hr_ops": ["benefits specialist", "personalverrechner"],
    "people/comp_ben": ["compensation manager", "compensation analyst", "benefits manager", "global benefits"],
    "people/recruiting": ["charge de recrutement", "candidate experience specialist"],
    "finance/tax": ["steuerberater", "steuerfachangestellter", "steuerfachangestellte"],
    "finance/accounting": ["controleur de gestion", "intercompany"],
    "finance/fin_ops": ["kyc officer", "payments & settlement"],
    "finance/credit_risk": ["collection specialist", "credit collection", "collections specialist", "collection manager", "lending collections"],
    "business/marketing/performance": ["paid social"],
    "legal": ["juriste"],
    "operations/supply_chain": ["inventory manager"],
    "trades": ["laborer", "labourer", "general laborer", "general labourer"],
    "trades/driving": ["autonomous vehicle operator"],
    "trades/auto_trade": ["autotechnicus", "autototechnicus"],
    "hospitality": ["live dealer", "casino dealer", "table games dealer"],
    "hospitality/beauty_wellness": ["friseur", "friseurin", "coiffeur", "coiffeuse", "fitness coach"],
    "operations/admin": ["centralist", "agent administratif", "assistant administratif", "assistante administrative"],
}.items():
    _SECTOR_KEYWORDS.setdefault(_path, []).extend(_extra)
# Indian titles. ABM/TBM are pharma field-sales roles and an Indian bank's "Relationship
# Manager - CASA" sells accounts: sales, whatever industry they sit in. Not bare "asm" (also
# assistant store manager), "rsm", "cmo" (chief marketing officer) or "colourist" (hair).
for _path, _extra in {
    "healthcare/physician": ["junior resident", "senior resident", "dnb", "dnb trainee", "dnb resident",
                             "cmo casualty", "duty medical officer", "emergency medical officer",
                             "rmo", "consultant physician", "visiting consultant", "bams", "bhms", "bums",
                             "ayurvedic doctor", "homeopathic doctor", "clinical associate"],
    "healthcare/nursing": ["ward boy", "ward girl", "ward attendant", "patient attendant", "gda",
                           "general duty assistant", "nursing aide", "nursing attendant", "bsc nursing",
                           "post basic nursing", "nursing tutor", "icu staff nurse", "dialysis nurse"],
    "healthcare/allied_health": ["dietician", "clinical dietician", "dmlt", "bmlt", "mlt", "lab assistant",
                                 "x ray technician", "cath lab technician", "dialysis technician",
                                 "anaesthesia technician", "ecg technician", "audiologist", "speech therapist",
                                 "occupational therapist", "optometrist", "radiology technician"],
    "healthcare/health_admin": ["front office executive hospital", "hospital front office", "tpa executive",
                                "insurance desk executive", "medical records technician", "mrd executive",
                                "billing executive hospital", "hospital administrator", "unit head hospital",
                                "facility director hospital", "patient relations executive"],
    "business/sales": ["area business manager", "territory business manager", "regional business manager",
                       "zonal business manager", "abm", "tbm", "bde", "bdm", "business development executive",
                       "business development manager", "relationship manager casa", "casa sales",
                       "acquisition manager", "sales coordinator", "sales officer", "tsm",
                       "territory sales manager", "zonal sales manager", "branch sales manager",
                       "counter sales", "showroom sales executive", "dealer sales", "distributor sales",
                       "field sales officer", "pre sales executive", "sales trainee", "medical sales"],
    "design/graphic": ["visualiser", "visualizer", "senior visualiser", "dtp operator", "dtp designer",
                       "creative designer", "packaging designer", "brand designer", "illustrator"],
    "design/motion_video": ["rotoscope artist", "roto artist", "matchmove artist", "prep artist",
                            "lighting artist", "fx artist", "di colourist", "di colorist", "colourist di",
                            "rigging artist", "texturing artist", "modeling artist", "video editor",
                            "offline editor", "motion graphics artist", "vfx supervisor"],
    "design/industrial_design": ["jewellery designer", "jewelry designer", "cad designer jewellery",
                                 "apparel designer", "garment designer"],
    "media/film_tv": ["assistant director films", "assistant director film", "editor films", "film editor",
                      "radio jockey", "tv anchor", "anchor presenter", "content producer tv",
                      "line producer", "casting director", "production manager films", "dop"],
}.items():
    _SECTOR_KEYWORDS.setdefault(_path, []).extend(_extra)
# Outsourced sales / GTM agencies and studio, streaming and creator-economy titles. Not bare
# "adr" (architecture decision records, depositary receipts) or "originals" (Adidas
# Originals retail).
for _path, _extra in {
    "business/sales/sdr": ["account development representative", "appointment setter", "cold caller",
                           "outbound sales representative", "outbound sales rep", "sales development",
                           "business development associate", "lead qualification", "market development representative"],
    "business/sales/sales_ops": ["gtm engineer", "go to market engineer", "gtm operations", "gtm ops",
                                 "go to market operations", "sales systems"],
    "business/sales/channel": ["channel account manager", "partner account manager", "channel partner manager",
                               "partner sales manager"],
    "business/marketing/growth": ["demand generation manager", "demand generation", "demand gen"],
    "design/graphic": ["thumbnail designer", "thumbnail artist", "youtube thumbnail"],
    "media/film_tv/film_prod": ["script supervisor", "associate producer", "documentary producer",
                                "series producer", "segment producer", "field producer", "executive producer",
                                "development producer", "content originals", "head of originals",
                                "commissioning executive", "researcher documentary", "researcher documentaries",
                                "documentary researcher", "post producer"],
}.items():
    _SECTOR_KEYWORDS.setdefault(_path, []).extend(_extra)
# Education, legal and journalism title vocabulary (measured on the live index: UK school
# titles - head of year, SENCo, cover supervisor, learning support assistant - carried no
# field at all, and attorney / solicitor / reporter titles fell back to the root). Phrases
# only, never a bare word that is ordinary English elsewhere.
for _path, _extra in {
    "education/school_teaching": [
        "headteacher", "head teacher", "deputy headteacher", "assistant headteacher", "deputy head",
        "head of year", "head of house", "head of sixth form", "head of key stage", "senco", "assistant senco",
        "higher level teaching assistant", "hlta", "learning support assistant", "cover supervisor",
        "early years practitioner", "early years educator", "nursery practitioner", "nursery nurse",
        "form tutor", "supply teacher", "newly qualified teacher", "teacher of", "teaching and learning",
        "special educational needs", "sen teaching assistant", "classroom assistant", "school counsellor",
        "school counselor", "substitute teacher", "elementary teacher", "high school teacher",
        "middle school teacher", "preschool teacher", "pre k teacher", "paraprofessional", "instructional aide",
        "teachers aide", "teacher s aide", "lead teacher", "reading specialist", "literacy coach",
        "school psychologist", "school librarian", "school social worker"],
    "education/edu_admin": [
        "school business manager", "school business leader", "exams officer", "examinations officer",
        "attendance officer", "school secretary", "school receptionist", "school office manager",
        "pastoral manager", "pastoral support", "midday supervisor", "lunchtime supervisor",
        "school caretaker", "school administrator", "academic registrar", "student services",
        "student support officer", "registrar s office", "financial aid", "enrollment services",
        "admissions coordinator", "assistant principal", "head of school", "school principal",
        "school director", "superintendent of schools"],
    "education/higher_ed": [
        "senior lecturer", "assistant lecturer", "principal lecturer", "professor of", "clinical professor",
        "teaching associate", "graduate teaching assistant", "course director",
        "programme leader", "program director academic", "reader in", "faculty member",
        "tenure track", "tenured", "visiting lecturer", "visiting professor", "research professor",
        "professor of practice", "lecturer in", "chair in", "department chair", "faculty position",
        "instructor of", "adjunct instructor", "adjunct professor", "sessional lecturer"],
    "legal/litigation": [
        "trial lawyer", "criminal defense", "criminal defence", "district attorney", "assistant district attorney",
        "assistant attorney general", "deputy attorney general", "county counsel", "city attorney",
        "public prosecutor", "crown prosecutor", "judicial clerk", "judge", "magistrate", "immigration attorney",
        "immigration lawyer", "immigration solicitor", "family law", "personal injury", "claims attorney",
        "malpractice", "estate planning", "probate", "mediator", "staff attorney", "associate attorney",
        "senior attorney", "managing attorney", "attorney advisor", "litigation associate", "legal advocate",
        "civil litigation", "defense attorney", "defence lawyer", "court officer", "court reporter legal",
        "tribunal", "legal officer", "legal advisor", "legal adviser", "law officer", "legal director"],
    "legal/paralegal": [
        "legal secretary", "litigation paralegal", "legal administrative assistant", "legal clerk",
        "law clerk", "legal analyst", "ediscovery", "e discovery", "litigation support", "legal support",
        "document reviewer", "contract attorney", "legal intern", "law student", "legal executive",
        "conveyancing", "legal cashier", "legal receptionist"],
    "legal/counsel/corp_law": ["corporate attorney", "corporate lawyer", "mergers and acquisitions attorney",
                               "corporate solicitor", "banking lawyer", "finance lawyer", "capital markets lawyer"],
    "legal/counsel/employment_law": ["employment attorney", "employment solicitor", "employment lawyer",
                                     "labor attorney", "labour lawyer"],
    "legal/counsel/ip": ["ip attorney", "patent counsel", "patent lawyer", "trademark attorney",
                         "ip solicitor", "patent examiner"],
    "legal/counsel/privacy_law": ["privacy attorney", "privacy lawyer", "data protection lawyer",
                                  "privacy solicitor"],
    "media/journalism": [
        "news reporter", "staff reporter", "senior reporter", "investigative reporter", "sports reporter",
        "sports journalist", "data journalist", "political reporter", "business reporter", "health reporter",
        "news anchor", "newsroom", "foreign correspondent", "bureau chief", "editorial assistant",
        "features editor", "commissioning editor", "production journalist", "audience editor",
        "social media editor", "fact checker", "news desk", "night editor", "assignment editor",
        "broadcast journalist", "multimedia journalist", "investigations editor", "photo editor",
        "sub editor", "deputy editor", "news director", "opinion editor", "section editor", "weather presenter",
        "trainee reporter", "junior reporter", "court reporter", "political correspondent",
        "news correspondent", "cub reporter", "reporter intern", "newsletter editor", "editorial director",
        "executive editor", "columnist",
        "copy chief", "news presenter", "radio presenter", "radio producer", "broadcast producer"],
}.items():
    _SECTOR_KEYWORDS.setdefault(_path, []).extend(_extra)
for _extra_set in (_EXTRA_KEYWORDS, _MORE_KEYWORDS, _SECTOR_KEYWORDS):
    for _path, _extra in _extra_set.items():
        if _path in CATEGORY_INDEX:
            CATEGORY_INDEX[_path]["kw"] = list(CATEGORY_INDEX[_path]["kw"]) + _extra
# The speciality lists are the later and more exact ones: a phrase in them belongs to that node
# only ("personal trainer" is fitness, no longer also skill training; "court reporter" is a court job).
_OWNED = {" ".join(k.split()): path for path, words in subfields.KEYWORDS.items() for k in words.split("|")}
for _path, _node in CATEGORY_INDEX.items():
    _node["kw"] = [k for k in _node["kw"] if _OWNED.get(" ".join(k.casefold().split()), _path) == _path]
for _phrase, _path in _OWNED.items():
    CATEGORY_INDEX[_path]["kw"].append(_phrase)


def _fold(text: str) -> str:
    """Lower case without accents: "Préparateur" and "Verkäufer" match "preparateur", "verkaufer"."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", text or "")
                   if not unicodedata.combining(c)).casefold()


# phrase -> [paths]. Built once; the same phrase may legitimately belong to several nodes
# (a role that is honestly both), in which case each gets credit.
_KW_INDEX: dict[str, list[str]] = {}
CATEGORY_RANK = {p: i for i, p in enumerate(CATEGORY_INDEX)}
for _path, _node in CATEGORY_INDEX.items():
    for _kw in _node["kw"]:
        _KW_INDEX.setdefault(" ".join(_fold(_kw).split()), []).append(_path)

_MAX_NGRAM = max((len(k.split()) for k in _KW_INDEX), default=1)
_TOKEN_RE = re.compile(r"[a-z0-9&+#']+")

# How much of a description the category scan reads. Same reasoning as
# hierarchical_tagger.DOMAIN_SCAN_CHARS: what a posting *is* is stated in its title and
# opening paragraphs, never in the closing EEO boilerplate, and this is the one signal
# whose cost scales with text length. Every *other* signal still reads the whole posting.
DESC_SCAN_CHARS = 6000


def _phrase_hits(text: str, max_tokens: int = _MAX_NGRAM):
    """Yield (phrase, paths, token_index) for the longest keyword at each position.

    Longest-match-and-consume is the entire disambiguation strategy: "security guard"
    matches as one phrase and never lets "security" match those tokens, so a guard is
    never filed as a cybersecurity engineer. Same for "customer support" vs "it support",
    and "solution architect" (software) vs a bare "architect" (building design).
    """
    # A standalone "&" reads as "and" ("Food & Beverage" is "food and beverage"); "f&b" stays one token.
    toks = ["and" if t == "&" else t for t in _TOKEN_RE.findall(_fold(text or ""))]
    n = len(toks)
    i = 0
    while i < n:
        upper = min(max_tokens, n - i)
        for size in range(upper, 0, -1):
            phrase = " ".join(toks[i:i + size])
            paths = _KW_INDEX.get(phrase)
            if paths:
                yield phrase, paths, i
                i += size
                break
        else:
            i += 1


# A title hit is worth far more than a description hit, for the reason the domain
# classifier already encodes: a title names the role, a description mentions everything
# the role touches. Depth multiplies both, so a leaf match beats its own parent.
_W_TITLE = 10
_W_DESC = 1
# Ceiling on how much one description can contribute to a single category, chosen to sit
# just under the weakest possible title hit (10 x depth 1). A posting that says "partner
# with our marketing and sales teams" thirty times is not thirty times the evidence - it
# is one weak signal - and without this cap that repetition outvoted the title outright:
# "Senior Backend Engineer" classified as marketing. The description still decides on its
# own when the title names nothing, which is the case this scan exists for.
_DESC_CAP = 9.0
# Words that name a field in a title and nothing in a description. Every Polish posting ends with
# "ochrony danych osobowych" (data protection), which filed them under
# security guards; "data" is in every privacy notice, in Danish, Swedish and German too.
_NOT_IN_A_DESCRIPTION = frozenset({"data", "ochrona", "ochrony"})

# A benefits paragraph ("medical, dental and vision insurance, 401(k)") is in almost every US
# posting and named no field: it filed Servers and Housekeepers under dentistry. A sentence
# naming two or more benefits is dropped from the description scan.
_BENEFIT_WORDS_RE = re.compile(
    r"\b(dental|vision|401\s*\(?k\)?|insurance|pto|paid time off|retirement|benefits?|"
    r"coverage|wellness|disability|tuition|pension|hsa|fsa)\b", re.I)


def _strip_benefits(text: str) -> str:
    return " . ".join(s for s in re.split(r"[.\n;•·]+", text)
                      if len(set(m.lower() for m in _BENEFIT_WORDS_RE.findall(s))) < 2)


# The noun that names the job. A title hit ending in one of these names the role; any other hit
# names its subject. "Neurology Sales Representative" is sales, "Mobile Associate - Retail
# Sales" is retail, "Staff Pharmacist - Accredo Fulfillment" is pharmacy: the subject word was
# deeper or earlier and won. Used to pick the top-level field, not the leaf within it.
_ROLE_NOUNS = frozenset(
    "engineer developer programmer nurse midwife physiotherapist physiologist pharmacist physician doctor surgeon dentist "
    "hygienist therapist technician technologist tech assistant associate representative rep "
    "executive manager specialist consultant analyst designer photographer videographer editor "
    "producer chef cook baker server bartender barista attendant agent officer coordinator "
    "director scientist researcher teacher tutor driver writer copywriter artist animator "
    "illustrator architect accountant auditor lawyer attorney counsel paralegal recruiter clerk "
    "cashier housekeeper caregiver aide administrator operator inspector planner buyer advisor "
    "adviser supervisor receptionist host hostess waiter waitress stylist hairdresser barber "
    "concierge auditor sonographer radiographer phlebotomist optometrist veterinarian "
    "paramedic counselor counsellor psychologist psychiatrist dietitian nutritionist "
    "journalist reporter correspondent anchor presenter actor dancer musician mechanic "
    "electrician plumber welder carpenter machinist guard steward stewardess practitioner "
    "professor lecturer nanny babysitter groomer lifeguard cleaner janitor custodian interpreter translator "
    "pastor chaplain firefighter geologist farmer arborist landscaper installer dispatcher".split())
_W_ROLE = 2
# On their own these name no field ("AI Architect" is not building design, "Security
# Researcher" is not academic research); they count as a role only inside a phrase.
_GENERIC_ROLES = frozenset(
    "engineer developer assistant associate representative rep executive manager specialist "
    "consultant analyst designer editor producer attendant agent officer coordinator director "
    "scientist researcher writer artist architect clerk administrator operator inspector planner "
    "buyer advisor adviser supervisor host server technician technologist tech aide guard "
    "steward counsel".split())


# Words that name the field in a title and mean little in a description ("tax-free", "privacy
# policy"), so they are read in titles only, and only when no phrase above matched.
_TITLE_ONLY = tuple((re.compile(rf"\b(?:{words})\b", re.I), path) for words, path in (
    (r"tax(?:es)?", "finance/tax"),
    (r"commissions?\s+(?:analyst|specialist|accountant|manager)", "business/sales/sales_ops"),
    (r"(?:policy|external affairs|geopolitics|public affairs)", "public/policy"),
    (r"trust\s*(?:&|and)\s*safety|safeguards?\s+enforcement|content\s+moderat\w*", "operations/trust_safety"),
    (r"recruiting|internal mobility", "people/recruiting"),
    (r"(?:gtm|sales|revenue|field)\s+enablement|gtm\s+(?:support|operations|ops|systems)", "business/sales/sales_ops"),
    (r"partnerships?|partner\s+(?:community|manager|lead|success)", "business/sales/channel"),
    (r"(?:mid[\s-]?market|key\s+accounts?|accounts?\s+development|federal\s+accounts?|regional\s+(?:alliances|accounts?))", "business/sales"),
    (r"channels?\s+development", "business/sales/channel"),
    (r"solutions\s+architecture", "engineering/software/solutions"),
    (r"product\s+support", "business/customer/support"),
    (r"aml|(?:anti[\s-]?)?money\s+laundering", "legal/compliance/aml"),
    (r"branding", "business/marketing/brand_mktg"),
    (r"people\s+(?:manager|director|lead)", "people"),
    (r"store\s?person|sales\s+floor", "hospitality/retail_ops/store_associates"),
    (r"fuel\s+(?:island\s+)?attendant", "trades/auto_trade"),
    (r"(?:client|customer)\s+(?:manager|lead|partner|director|executive|specialist|relations)", "business/customer"),
))
# A title that names a subject we do not know ("Leak Division Manager") used to take its field
# from the description alone, and at a data or AI company every description says data and AI:
# client managers were filed under data and tax leads under AI. Without one of these words in
# the title, a description may not make a role a data, AI or software one.
_TECHNICAL_TITLE_RE = re.compile(
    r"\b(?:data|analytics?|ai|ml|nlp|llms?|genai|machine|deep|model(?:s|ling|ing)?|algorithms?|quant\w*|statistic\w*|"
    r"insights?|intelligence|bi|software|technical|technology|tech|it|ict|digital|web|cloud|systems?|platform|sde|swe|"
    r"engineer\w*|ingenieur\w*|ingénieur\w*|ingenier\w*|develop(?:er|ers|eur|euse)|entwickl\w*|desarrollad\w*|"
    r"desenvolvedor\w*|programm(?:er|ers|ierer\w*|eur|euse)|scientist\w*|research\w*|architect\w*|cyber\w*|security|"
    r"computer|computing|informati\w*|automation|robotics?|devops|sre|r&d)\b|[^\x00-\u024f]", re.I)
_LEVEL_WORDS = frozenset(
    "intern interns internship trainee graduate grad fresher apprentice junior jr senior sr staff principal lead head chief "
    "vp avp mid level entry i ii iii iv v 1 2 3 4 the a an of and for in at to with or m f d w x h all gender new program "
    "programme summer winter fall spring 2025 2026 2027 2028 part full time remote hybrid contract student working".split())


def _not_a_technical_title(title: str) -> bool:
    """True for a title that names some subject, and no technical one. "Intern" and "Analyst II" name no
    subject at all, so there the description is the only evidence and is believed."""
    words = [w for w in _TOKEN_RE.findall(_fold(title)) if w not in _LEVEL_WORDS and w not in _GENERIC_ROLES]
    return bool(words) and not _TECHNICAL_TITLE_RE.search(title)


_DESK_JOB_RE = re.compile(r"\b(?:manager|director|lead|head|vp|president|analyst|specialist|strateg\w+|co-?ordinator|marketing|sales|"
                          r"commercial|account|access|representative|administrator|officer|scientist|intern|partner)\b", re.I)
_CLINICIAN_RE = re.compile(r"\b(?:doctor|physician|consultant|registrar|fellow|surgeon|resident|medical director|clinical (?:director|lead|"
                           r"specialist)|cns|gp|rn|lpn|nurse|nursing|practitioner|worker|\w+(?:ologist|iatrician|iatrist|aesthetist|therapist))\b", re.I)
# French "chef" is a head of something except in a kitchen: "Chef de programme", "Chef.fe d'équipe DSP". Chef de projet,
# de produit and de chantier are jobs we know by name and keep.
_CHEF_FE_RE = re.compile(r"\bchef\s?(?:[.·/-]fe|\(fe\)|/cheffe|fe)(?!\w)", re.I)
# Endings for both genders: "Agent·e de ventes", "Chargé(e) de projets", "Laborant*in", "Mitarbeiter/in".
_GENDER_RE = re.compile(r"(?<=[a-zà-ÿ]{3})(?:[·.•](?:e|ère|ere|rice|trice|se|euse|ne)|\((?:e|ère|rice|trice|se|euse|ne|in|innen|a)\)|"
                        r"[/*:_](?:in|innen|rice|trice|euse|ère|e|a|ka))(?![a-zà-ÿ])", re.I)
_FRENCH_HEAD_RE = re.compile(r"\bchef\s*(?:principale?\s+|adjointe?\s+)?(?:(?:de\s+|d['’]\s*)(?!partie|cuisine|rang|p[aâ]tissi|salle|bar\b|"
                             r"projets?\b|produits?\b|chantier)|,\s*(?:strat[eé]gie|excellence|marketing|d[eé]veloppement))", re.I)


def _is_role_phrase(toks: list) -> bool:
    return toks[-1] in _ROLE_NOUNS and (len(toks) > 1 or toks[-1] not in _GENERIC_ROLES)
_BARE_TITLES = {"server": "hospitality/fnb", "servers": "hospitality/fnb", "host": "hospitality/fnb",
                "host server": "hospitality/fnb", "crew member": "hospitality/fnb",
                "team member": "hospitality/fnb", "busser": "hospitality/fnb"}


# Tools and terms only a geospatial job names. Three distinct ones in a description make a
# generically titled posting ("Analyst", "Project Engineer", "Data Analyst") a geospatial
# role: the title names no field of its own and the description is what it is about. Never
# applied over a specific software/AI/clinical leaf - an Esri backend engineer stays a
# backend engineer and is found by geospatial seekers through the ArcGIS skill instead.
_GEO_DESC_RE = re.compile(
    r"\b(arcgis|arcpy|arcmap|qgis|postgis|gdal|geoserver|google earth engine|erdas|envi|"
    r"global mapper|pix4d|metashape|terrascan|lidar|photogrammetr\w*|remote sensing|"
    r"geospatial|gis|geodatabase|shapefiles?|cartograph\w*|gnss|total station|"
    r"orthophotos?|orthomosaics?|satellite imagery|spatial analysis|geomatics|"
    r"land survey\w*|georeferenc\w*|digitiz\w* (?:of )?maps?|map digitiz\w*)\b")
_GEO_MIN_DESC_TERMS = 3
# Outcomes a geospatial description may override: no field, a bare root, or a generic
# family a title like "Analyst"/"Engineer"/"Technician"/"Consultant" lands in. Sales,
# marketing, programme management and HR are not here: a geospatial firm's Market Director
# or Project Manager mentions GIS on every line and is still a sales or PM job.
GEO_OVERRIDABLE = frozenset({
    "engineering", "engineering/core_eng", "engineering/core_eng/civil",
    "data_ai", "data_ai/data", "data_ai/data/analytics", "data_ai/research",
    "public", "public/urban", "trades", "trades/construction", "business/consulting"})
GEOSPATIAL_PATH = "engineering/core_eng/geospatial"


def _geo_desc_terms(description: str) -> set:
    return {m.group(1).split()[0][:8] for m in _GEO_DESC_RE.finditer(_fold(_strip_benefits(
        description[:DESC_SCAN_CHARS])))}


# Skills that boilerplate scatters across every field ("due diligence screening", "we respect
# your privacy", a hospital's web-accessibility statement). Measured on 682k live rows:
# "talent acquisition" was on 27% engineering rows, "intellectual property" 47%, "computer vision"
# on 11% of operations, "google analytics" 49% healthcare. A skill listed here is kept only when
# the posting's top-level field is one of its roots - or its words are in the title.
_TECH = {"engineering", "data_ai", "product", "design"}
SKILL_ROOTS = {
    "talent acquisition": {"people"},
    "performance management": {"people", "business"},
    "learning & development": {"people", "education"},
    "due diligence": {"finance", "legal", "business"},
    "intellectual property": {"legal", "business"},
    "privacy law": {"legal"},
    "audit": {"finance", "legal", "operations"},
    "risk management": {"finance", "legal", "operations"},
    "regulatory compliance": {"legal", "finance", "healthcare", "operations"},
    "advocacy": {"public", "legal", "healthcare", "education", "media"},
    "conflict resolution": {"people", "healthcare", "education", "public", "legal", "hospitality"},
    "change management": {"people", "business", "operations", "product", "finance", "public"},
    "strategic planning": {"business", "finance", "operations", "product", "public", "people"},
    "account management": {"business", "finance", "media"},
    "computer vision": _TECH,
    "google analytics": {"business", "media", "design", "product", "data_ai"},
    "google ads": {"business", "media", "design", "product", "data_ai"},
    "email marketing": {"business", "media", "design", "product", "education"},
    "product analytics": {"product", "data_ai", "business", "design", "engineering"},
    "social media strategy": {"business", "media", "design", "product", "hospitality", "education", "public"},
    "accessibility design": {"design", "engineering", "product"},
    "prds / specs": {"product", "engineering", "design", "data_ai"},
    "csharp": _TECH | {"finance"},
    "swift": _TECH,
    "react": _TECH,
    # A privacy notice, a list of benefits, "acting as the bridge".
    "arbitration": {"legal", "public"},
    "telemedicine": {"healthcare", "product"},
    "childcare": {"education", "healthcare", "hospitality", "public"},
    "acting": {"media", "education"},
}


def filter_skills(skills, category_path: str, title: str = ""):
    """Drop the skills SKILL_ROOTS says do not belong to this posting's field, unless the
    title itself names them. No category means no evidence either way: keep everything."""
    root = (category_path or "").split("/")[0]
    if not root or not skills:
        return skills
    t = _fold(title)
    return [s for s in skills
            if s not in SKILL_ROOTS or root in SKILL_ROOTS[s] or s.replace("&", "and") in t or s in t]


# "Integration Engineers (Java)", "Account Executives": the phrases are written in the singular. Only the noun that ends the
# title's first part: in "Influencer Lead, Accountants" the plural is the audience.
_PLURAL_ROLE_RE = re.compile(r"^([^,(|:\u2013-]*\b(?:" + "|".join(sorted(w for w in _ROLE_NOUNS if not w.endswith("s"))) + r"))s\b(?=\s*(?:$|[,(|:\u2013-]))", re.I)


def classify_category(title: str, description: str = "") -> str:
    title = _HIRING_EVENT_RE.sub(" ", title or "")
    title = _FRENCH_HEAD_RE.sub("responsable ", _GENDER_RE.sub("", _CHEF_FE_RE.sub("chef", title)))
    if _TEST_ROLE_RE.search(title or ""):
        return "engineering/software/qa"
    if _PLURAL_ROLE_RE.search(title) and not _classify_category(title):
        title = _PLURAL_ROLE_RE.sub(r"\1", title)
    path = _classify_category(title, description)
    if not path.startswith("people/") and _RECRUITER_RE.search(title) and not _NOT_A_RECRUITER_RE.search(title):
        path = "people/recruiting"
    if path and "/" not in path:                # "Técnico em Enfermagem": a broad field from one shared word
        deeper = title_words.find(title)
        path = deeper if "/" in deeper else path
    if path.startswith("design/industrial_design") and _IT_ARCHITECT_RE.search(title or ""):
        path = "engineering/software"
    if description and (not path or path in GEO_OVERRIDABLE) \
            and len(_geo_desc_terms(description)) >= _GEO_MIN_DESC_TERMS:
        return GEOSPATIAL_PATH
    return refine_category(path, title)


def refine_category(path: str, title: str) -> str:
    """The speciality of `path` the title names ("Registered Nurse - ICU" in nursing is intensive
    care), or `path`. It only ever goes deeper, so a role never leaves its field here."""
    return subfields.refine(path, _fold(title or "")) if path else path


def find_fields(query: str, limit: int = 6) -> list:
    """The fields a typed job or subject belongs to, best first: [{path, name, trail}]. What
    the title classifier makes of the whole text leads, then fields named like it, then fields
    one of whose job titles starts with it ("phleb" finds Phlebotomists)."""
    q = " ".join(_TOKEN_RE.findall(_fold(query or "")))
    if len(q) < 2:
        return []
    score: dict[str, float] = {}

    def add(path, s):
        if path and s > score.get(path, 0):
            score[path] = s
    add(classify_category(q), 10)
    for path, node in CATEGORY_INDEX.items():
        name = " ".join(_TOKEN_RE.findall(_fold(node["name"])))
        if (" " + name).find(" " + q) >= 0:
            add(path, 9 - 0.1 * path.count("/") if name.startswith(q) else 7)
    if len(q) >= 3:
        for phrase, paths in _KW_INDEX.items():
            if phrase.startswith(q):
                for p in paths:                     # the closest phrase to what was typed wins
                    add(refine_category(p, phrase), 6 - min(len(phrase) - len(q), 30) / 10)
    out = []
    for path in sorted(score, key=lambda p: (-score[p], CATEGORY_RANK[p]))[:limit]:
        parts = path.split("/")
        trail = [CATEGORY_INDEX["/".join(parts[:i])]["name"] for i in range(1, len(parts))]
        out.append({"path": path, "name": CATEGORY_INDEX[path]["name"], "trail": trail})
    return out


def category_candidates(title: str, description: str = "", k: int = 3) -> list:
    """The k best leaves with their scores, best first: [(path, score), ...]. The same vote
    `_classify_category` takes the maximum of, kept so a tag can say how sure it is
    (EvidenceRank phase 2: top-k and margin instead of one thrown-away argmax)."""
    ranked: list = []
    _classify_category(title, description, _ranked=ranked)
    return ranked[:max(1, int(k))]


# "Architect" alone designs buildings; an SAP, cloud or systems architect does not.
_IT_ARCHITECT_RE = re.compile(
    r"(?=.*\barchitect)(?=.*\b(?:cloud|enterprise|systems?|software|platform|sap|java|oracle|crm|erp|data\w*|ml|ai|hpc|integrations?|it|"
    r"tech|technology|technical|techno|qa|test|automation|network|security|solutions?|process|portfolio|hyperscaler|informatics|"
    r"infrastructure|api|salesforce|devops|agent|information)\b)", re.I | re.S)


# A test role is a test role whatever it tests: "Data Science SDET" is not a data scientist.
_TEST_ROLE_RE = re.compile(r"\b(?:sdet|engineer in test|test automation engineer|qa (?:engineer|analyst|automation))\b", re.I)
# A recruiter is a recruiter whoever they recruit: a "Travel Nurse Recruiter" is not a nurse, nor is "Manager, Business Recruiting -
# Enterprise Sales" in sales. Someone who builds or sells the recruiting product is not one, and recruiting students, patients,
# donors or volunteers is other work.
_RECRUITER_RE = re.compile(r"\b(?:recruiters?|(?:talent|technical|tech|candidate) sourcers?|talent acquisition|head ?hunters?|"
                           r"recruiting (?:manager|director|lead|partner|business partner|operations|coordinator|co-ordinator|specialist|associate|assistant|intern|"
                           r"biz ops|sourcer|consultant)|(?:manager|director|head|lead|vp|president),? (?:of )?(?:\w+ ){0,2}recruit(?:ing|ment)|"
                           r"recruitment (?:consultant|manager|specialist|co-?ordinator|officer|advis[eo]r|partner|lead|associate|executive|"
                           r"assistant|intern|resourcer|administrator|operations))\b", re.I)
# "[Recruitment Drive] Process Engineer", "Physician (Recruitment/Relocation Incentive)": how or with what they hire, not the job.
_HIRING_EVENT_RE = re.compile(r"\brecruit(?:ment|ing)(?:\s*[/&,]\s*relocation)?\s+(?:drive|days?|events?|fair|hub|incentives?|bonus(?:es)?)\b"
                              r"(?:\s+(?:available|authorized|authorised))?", re.I)
_NOT_A_RECRUITER_RE = re.compile(r"\b(?:students?|patients?|donors?|volunteers?|participants?|subjects?|foster|franchise\w*|admissions?|enrol\w*|clinical trials?|"
                                 r"engineer(?!ing)|developer|designer|data scientist|product manager|account (?:executive|manager)|sales (?:executive|manager|"
                                 r"representative)|marketing (?:manager|director|lead|specialist|executive|associate|co-?ordinator)|counsel)\b", re.I)


def _classify_category(title: str, description: str = "", _ranked: list | None = None) -> str:
    """The deepest category path this posting belongs to, or "" when nothing matched.

    Ancestors are implicit in the returned path, so a job stored at
    "engineering/software/backend" is reachable by filtering on "engineering",
    "engineering/software" or the leaf.
    """
    scores: dict[str, float] = {}
    first_at: dict[str, int] = {}
    # Top-level field from the title alone: score, longest phrase, earliest position.
    roots: dict[str, list] = {}
    role_paths: set[str] = set()

    def _scan(into: dict, text: str, weight: int, record_pos: bool, settings: bool = False):
        for _phrase, paths, idx in _phrase_hits(text):
            if _phrase in subfields.SETTING_WORDS and not settings:
                continue
            if not record_pos and _phrase in _NOT_IN_A_DESCRIPTION:
                continue
            ptoks = _phrase.split()
            for path in paths:
                node = CATEGORY_INDEX[path]
                into[path] = into.get(path, 0.0) + weight * node["depth"]
                if record_pos:
                    top, role = path.split("/")[0], _is_role_phrase(ptoks)
                    r = roots.setdefault(top, [0.0, 0, -idx])
                    r[0] += weight * node["depth"] * (_W_ROLE if role else 1)
                    if role:
                        role_paths.add(path)
                    r[1] = max(r[1], len(ptoks))
                if record_pos and path not in first_at:
                    first_at[path] = idx
                # A leaf hit is also evidence for its ancestors, at a discount. Without
                # this, a posting whose only signal is "gameplay engineer" would score
                # nothing for "media" and a user who picked the parent card would miss it.
                parent = path
                while "/" in parent:
                    parent = parent.rsplit("/", 1)[0]
                    into[parent] = into.get(parent, 0.0) + weight * 0.5
                    if record_pos and parent not in first_at:
                        first_at[parent] = idx

    _scan(scores, title or "", _W_TITLE, True)
    if description:
        desc_scores: dict[str, float] = {}
        _scan(desc_scores, _strip_benefits(description[:DESC_SCAN_CHARS]), _W_DESC, False)
        for path, val in desc_scores.items():
            scores[path] = scores.get(path, 0.0) + min(val, _DESC_CAP)

    if not roots:
        # A title that is only an ambiguous word is the restaurant role; "Server Engineer" never
        # gets here because its phrase matched.
        bare = " ".join(_TOKEN_RE.findall(_fold(re.split(r"\s[-–|(]|[(,/]", title or "")[0])))
        bare = re.sub(r"^(?:lead|head|senior|part time|full time|ft|pt|seasonal)\s+", "", bare)
        if bare in _BARE_TITLES:
            return _BARE_TITLES[bare]
        # "IHOP Server - Hixson": the restaurant's name in front of the same word.
        if re.search(r" servers?$", bare) \
                and not re.search(r"\b(?:process|linux|unix|windows|sql|exchange|network|game|proxy|file|mail)\b", bare) \
                and not _TECHNICAL_TITLE_RE.search(title or ""):
            return "hospitality/fnb"
        for pattern, path in _TITLE_ONLY:
            if pattern.search(title or ""):
                if _ranked is not None:
                    _ranked.append((path, float(_W_TITLE)))
                return path
        foreign = title_words.find(title or "")
        if foreign:
            if _ranked is not None:
                _ranked.append((foreign, float(_W_TITLE)))
            return foreign
        # No word for a job at all: the setting is what is left ("Retail Supervisor", "Farm Crew").
        _scan(scores, title or "", _W_TITLE, True, settings=True)
    if not roots:
        if _not_a_technical_title(title or ""):
            scores = {p: v for p, v in scores.items() if not p.startswith(("data_ai", "engineering/software"))}
            # What is left of the parents of dropped leaves says nothing by itself.
            if set(scores) == {"engineering"}:
                scores = {}
    if not scores:
        return ""
    if roots:
        root = max(roots.items(), key=lambda kv: tuple(kv[1]))[0]
        if root == "healthcare":
            under = lambda paths, top: [p for p in paths if p == top or p.startswith(top + "/")]      # noqa: E731
            clinical, doctor = under(role_paths, "healthcare"), under(role_paths, "healthcare/physician")
            other = [p for p in under(scores, "healthcare") if p not in under(scores, "healthcare/physician") and p != "healthcare"]
            if under(role_paths, "business/sales") and not clinical:
                root = "business"           # "Pharmaceutical Sales Specialist - Oncology": what is sold does not outvote the job
            elif under(scores, "healthcare/physician") and not doctor:
                if clinical:                # "Nurse Practitioner, Cardiology": the specialty is where the nurse works
                    scores = {p: v for p, v in scores.items() if not p.startswith("healthcare/physician")}
                elif _DESK_JOB_RE.search(title) and not _CLINICIAN_RE.search(title):
                    # "Associate Director, Marketing - Oncology", "Manager, Pharmacovigilance, Oncology": nobody here treats
                    # patients, so it is the desk the title names, or healthcare in general.
                    rest = {k: v for k, v in roots.items() if k != "healthcare"}
                    if other and not any(p.split("/")[0] in rest for p in role_paths):
                        scores = {p: scores[p] for p in other}
                    elif rest:
                        root = max(rest.items(), key=lambda kv: tuple(kv[1]))[0]
                    else:
                        return "healthcare"
        scores = {p: v for p, v in scores.items() if p.split("/")[0] == root}
    # Highest score, then deepest (most specific), then earliest in the title - the same
    # tie-break the domain classifier uses, and for the same reason: a title names the
    # role first and its subject matter after.
    order = lambda kv: (kv[1], CATEGORY_INDEX[kv[0]]["depth"], -first_at.get(kv[0], 10_000))
    if _ranked is not None:
        _ranked.extend((p, round(v, 2)) for p, v in sorted(scores.items(), key=order, reverse=True))
    best = max(scores.items(), key=order)
    return best[0]


def category_ancestors(path: str) -> list[str]:
    """["engineering", "engineering/software", "engineering/software/backend"]."""
    if not path:
        return []
    parts = path.split("/")
    return ["/".join(parts[:i + 1]) for i in range(len(parts))]


def category_family(path: str) -> str:
    """A leaf pick widened to the family it sits in: NLP -> AI / ML, Backend -> Software.

    Someone whose résumé reads as NLP wants the computer-vision, MLE and AI-infra roles
    next to it too, and would have ticked AI / ML had they gone through the picker by
    hand. A pick that still has children is already a family and comes back unchanged.
    """
    node = CATEGORY_INDEX.get(path)
    if not node or node["children"] or "/" not in path:
        return path
    return path.rsplit("/", 1)[0]


def widen_leaves(paths) -> list:
    """Each pick plus its family, so a saved preference reaches the adjacent subfields."""
    out = []
    for p in paths or []:
        for q in (category_family(p), p):
            if q not in out:
                out.append(q)
    return out


# Top-level fields people move between. Used for the filter pane's "related fields" and as
# the last category loosening before the category is dropped altogether: a thin AI feed
# fills with software and product roles before it fills with nursing ones.
ADJACENT_ROOTS = {
    "engineering": ["data_ai", "product"],
    "data_ai": ["engineering", "product"],
    "design": ["product", "media"],
    "product": ["engineering", "design", "business"],
    "finance": ["business", "legal"],
    "business": ["product", "finance", "people"],
    "operations": ["business", "trades"],
    "healthcare": ["public", "education"],
    "legal": ["finance", "public"],
    "people": ["business", "education"],
    "education": ["people", "public"],
    "public": ["legal", "education", "healthcare"],
    "environment": ["trades", "operations", "public"],
    "trades": ["operations", "hospitality"],
    "hospitality": ["business", "operations"],
    "media": ["design", "business"],
}


def adjacent_roots(paths) -> list:
    """The top-level fields of `paths` followed by the ones next to them, no repeats."""
    roots = []
    for p in paths or []:
        r = str(p).split("/", 1)[0]
        if r in CATEGORY_INDEX and r not in roots:
            roots.append(r)
    out = list(roots)
    for r in roots:
        for a in ADJACENT_ROOTS.get(r, []):
            if a not in out:
                out.append(a)
    return out


def root_distances(paths) -> dict:
    """{top-level field: hops from the nearest field of `paths`} over ADJACENT_ROOTS (taken as
    undirected). 0 is a field they picked, 1 its neighbours; a field no chain reaches is absent.
    Orders the roles after the adjacent fields: the nearer an unrelated field, the earlier."""
    roots = {str(p).split("/", 1)[0] for p in paths or [] if str(p).split("/", 1)[0] in CATEGORY_INDEX}
    graph = {}
    for a, bs in ADJACENT_ROOTS.items():
        for b in bs:
            graph.setdefault(a, set()).add(b)
            graph.setdefault(b, set()).add(a)
    dist, frontier = {r: 0 for r in roots}, list(roots)
    while frontier:
        nxt = []
        for r in frontier:
            for n in graph.get(r, ()):
                if n not in dist:
                    dist[n] = dist[r] + 1
                    nxt.append(n)
        frontier = nxt
    return dist


# Regions that border one another or share a labour market, for ordering far-away places.
REGION_NEIGHBOURS = {
    "south_asia": ["middle_east", "asia_pacific", "central_asia"],
    "north_america": ["latam", "europe_west"],
    "europe_west": ["europe_nordic", "europe_east", "north_america", "middle_east", "africa"],
    "europe_nordic": ["europe_west", "europe_east"],
    "europe_east": ["europe_west", "europe_nordic", "central_asia", "middle_east"],
    "middle_east": ["south_asia", "africa", "europe_west", "europe_east", "central_asia"],
    "central_asia": ["south_asia", "middle_east", "europe_east", "asia_pacific"],
    "africa": ["middle_east", "europe_west"],
    "asia_pacific": ["south_asia", "central_asia"],
    "latam": ["north_america"],
}
def _scope_region() -> dict:
    return {COUNTRY_TO_SCOPE[c["code"]]: r["id"] for r in REGIONS for c in r["countries"]}


def scope_distances(scopes) -> dict:
    """{location_scope: 1 | 2 | 3} for every country not in `scopes`: 1 shares a region with
    one of them (adjacent countries), 2 sits in a neighbouring region, 3 is anywhere else.
    The chosen scopes themselves are left out (distance 0 is the caller's exact match)."""
    chosen = {str(s).lower() for s in scopes or []}
    _SCOPE_REGION = _scope_region()
    home = {_SCOPE_REGION[s] for s in chosen if s in _SCOPE_REGION}
    near = {n for r in home for n in REGION_NEIGHBOURS.get(r, [])} - home
    out = {}
    for scope, region in _SCOPE_REGION.items():
        if scope in chosen:
            continue
        out[scope] = 1 if region in home else 2 if region in near else 3
    return out


def category_affinity(job_path: str, wanted: Iterable[str]) -> float:
    """0..1 - how well a posting's category answers what the user asked for.

    Exact match is 1.0. A posting *inside* a category the user picked is also 1.0 (picking
    "Engineering" means you want backend roles). A posting at an ancestor of what they
    picked scores 0.55: they asked for "Backend" and this is a generic "Software Engineer"
    that might be it - worth showing, ranked below the exact ones, which is precisely the
    "parent roles still visible but lower" behaviour the product needs. Siblings sharing a
    parent get 0.25. Nothing in common is 0.
    """
    wanted = [w for w in (wanted or []) if w]
    if not job_path or not wanted:
        return 0.0
    job_anc = category_ancestors(job_path)
    best = 0.0
    for w in wanted:
        if w == job_path:
            return 1.0
        if w in job_anc:                       # job is inside a category they picked
            # A family that was picked alongside something narrower inside it (NLP plus
            # the AI / ML it was widened to) is the wider net: its other members rank
            # under the narrow pick, not level with it.
            wider = any(v.startswith(w + "/") for v in wanted)
            best = max(best, 0.7 if wider else 1.0)
        elif job_path in category_ancestors(w):  # job is the generic parent of their pick
            best = max(best, 0.55)
        else:
            w_anc = category_ancestors(w)
            shared = len(set(w_anc) & set(job_anc))
            if shared:
                best = max(best, 0.25)
    return best


def ui_tree() -> list[dict]:
    """The tree as the browser needs it: id/name/children only, no keywords.

    Keywords are ~60KB of matcher vocabulary the UI has no use for; shipping them would
    triple the payload of every page load to render a card list.
    """
    def node(path):
        n = CATEGORY_INDEX[path]
        return {"path": path, "name": n["name"],
                "children": [node(c) for c in n["children"]]}
    return [node(p) for p in ROOT_CATEGORIES]


# ---------------------------------------------------------------------------
# SENIORITY
# ---------------------------------------------------------------------------
# Careers portals do not agree on a ladder. Google/Microsoft filter on "Early/Mid/Senior";
# banks use Analyst -> Associate -> VP -> Director -> MD, where "VP" is roughly six years
# in and emphatically not an executive; consulting uses Analyst -> Consultant -> Manager
# -> Partner. Mapping all of them onto the single `role_type` ladder this index already
# stores is what lets one filter work across every employer.
#
# (label, regex, role_type, leadership) - leadership: "ic" | "manager" | "" (unknown).
# Order is precedence: the first match wins, so the most specific phrasings come first.
# Rank and leadership are two independent questions and were one rule table, which forced
# an impossible precedence: putting the generic "manager" rule above "senior" made "Senior
# Product Manager" mid, and below it made "Engineering Manager" an IC. They are separate
# passes now. Order within each table is precedence - first match wins.
#
# (label, regex, role_type)
RANK_RULES = [
    ("intern",      r"\bintern(ship)?s?\b|\bco[\s-]?op\b|\bapprentice(ship)?\b|"
                    r"\bsummer analyst\b|\bindustrial trainee\b|\bwerkstudent\b|"
                    r"\bpraktikum\b|\bbecario\b", "internship"),
    # "Graduate Engineer Trainee" and "Management Trainee" are full-time new-grad
    # programmes, especially in India - not internships. `intern` comes first so
    # "Graduate Engineering Internship" is still an internship.
    ("new_grad",    r"\bnew grad(uate)?\b|\bcampus hire\b|\buniversity graduate\b|"
                    r"\bgraduate (engineer|trainee|program|programme|scheme|analyst|developer|role)\b|"
                    r"\bmanagement trainee\b|\bfresher\b|\bentry[\s-]?level\b|"
                    r"\bearly career\b|\bcampus\b|\btrainee\b|\bgraduate rotational\b",
                    "new_grad"),
    # Assistants named after the executive they support are not executives. Measured:
    # "Executive Assistant, Chief People Officer" and "AO/Executive Assistant to CEO" both
    # read as CXO roles, so this has to be decided before the cxo rule sees the title.
    ("exec_assistant",
                    r"\bexecutive assistant\b|\bassistant to (the )?c[teofmr]o\b|"
                    r"\bassistant to the\b|\bpersonal assistant\b|\bsecretary to\b|"
                    r"\badministrative (assistant|officer)\b", "junior"),
    # A bank AVP is roughly a senior IC, nowhere near a real vice president. Must precede
    # the vp rule, which would otherwise promote every one of them to lead_exec.
    ("avp",         r"\bassistant vice president\b|\bavp\b", "senior"),
    # Consulting/PE/law use a bare "Partner" as the top title, but partner-*facing* roles
    # are ordinary sales jobs - measured, "Cloud Partner Enablement Lead" and "Partner
    # Account Manager, DACH" both read as executives, and "HR Business Partner" did too.
    # An exclusion list cannot win that (the noun after "partner" is unbounded), so the
    # rank sense is positionally anchored, which is how it is actually written.
    ("cxo",         r"\bchief [a-z]+ officer\b|\bc[teofmr]o\b|\bchief of staff\b|"
                    r"\bpresident\b|\bmanaging director\b|\bfounder\b|"
                    r"\b(?:managing|senior|equity|general|founding|named)\s+partner\s*(?:[,\-(]|$)|"
                    r"^partner\s*(?:[,\-(]|$)", "lead_exec"),
    ("vp",          r"\bvice president\b|\b[se]vp\b|\bvp\b|\bhead of\b|\bglobal head\b|"
                    r"\bgeneral manager\b|\bcountry manager\b", "lead_exec"),
    ("director",    r"\bdirector\b", "lead_exec"),
    ("sr_manager",  r"\bsenior manager\b|\bsr\.? manager\b|\bgroup manager\b", "senior"),
    # Bare \bstaff\b is safe here only because strip_non_rank_senses() has already removed
    # the noun senses ("Staff Nurse", "Kitchen Staff"). Trying to express that as a
    # qualifier instead - \bstaff\s+(?:\w+\s+){0,2}(engineer|...) - was tried and dropped:
    # it missed "Staff+ Application Security Engineer", "Staff Memory Circuit Design
    # Engineer" and "Principal Member of Technical Staff", because the rank sense puts an
    # unbounded number of words between "staff" and the role noun.
    ("principal",   r"\bprincipal\b|\bdistinguished\b|\bfellow\b|\barchitect\b|\bstaff\b",
                    "senior"),
    # Above the generic manager rule, so "Senior Product Manager" is senior, not mid.
    ("senior",      r"\bsenior\b|\bsr\.?\b|\biii\b|\biv\b", "senior"),
    # A team lead / supervisor / foreman is a first-line role, not a senior IC - so it
    # sits below "senior" but above the generic "lead", which it would otherwise lose to.
    ("team_lead",   r"\bteam lead(er)?\b|\bsupervisor\b|\bforeman\b|\bshift in-?charge\b|"
                    r"\bward in-?charge\b", "mid"),
    ("lead",        r"\blead\b", "senior"),
    ("manager",     r"\bmanager\b|\bmanagement\b", "mid"),
    ("mid",         r"\bmid[\s-]?level\b|\bii\b|\bengineer 2\b|\bconsultant\b|"
                    r"\bspecialist\b|\bofficer\b", "mid"),
    ("associate",   r"\bassociate\b|\bexecutive\b", "junior"),
    ("analyst",     r"\banalyst\b", "junior"),
    # `\s+i$` and not `\bi\b`: a bare "I" matches the English pronoun anywhere, whereas a
    # level suffix only ever appears at the end of a title.
    ("junior",      r"\bjunior\b|\bjr\.?\b|\bengineer 1\b|\s+i$|\bassistant\b", "junior"),
]
_RANK_COMPILED = [(lbl, re.compile(pat, re.I), rt) for lbl, pat, rt in RANK_RULES]

# Grade suffixes: "Software Engineer III", "Analyst II", "SDE-2", "Scientist IV". The number
# is the employer's own ladder, so it outranks a years phrase lifted from the description.
# Measured before this: of ~2,560 live "... III" rows only 276 were stored senior (667 junior,
# 1,615 mid), and students were shown them. Only after a role noun, so "Class II Driver",
# "Tier III support" and "Phase 2" are not grades, and never before a unit ("2 years",
# "3 positions") or inside a longer token ("5G", "2026"). A range ("II/III") takes the lower.
_RANK_NOUN = (r"(?:engineer|developer|programmer|sde|sdet|sre|swe|analyst|scientist|specialist|associate|"
              r"technician|technologist|designer|consultant|accountant|administrator|"
              r"representative|coordinator|manager|officer|nurse|researcher|writer|editor|"
              r"advisor|adviser|auditor|tester|planner|buyer|chemist|biologist|economist|"
              r"statistician|attorney|counsel|paralegal|recruiter|instructor|teacher|"
              r"therapist|pharmacist|mechanic|operator|machinist|electrician|inspector|"
              r"clerk|assistant|architect|investigator|underwriter|actuary|geologist)s?")
_RANK_NUM = r"(?:iv|v|i{1,3}|[1-5])"
_RANK_NUMERAL_RE = re.compile(
    rf"\b{_RANK_NOUN}\b\s*[-,–(]?\s*({_RANK_NUM})(?:\s*[/\-–]\s*({_RANK_NUM}))?\b"
    r"(?![+.%:]|\s*(?:years?|yrs?|months?|weeks?|days?|hours?|hrs?|positions?|openings?|"
    r"vacanc\w*|roles?|nos?\b|shifts?|nights?|p\.?m\b|a\.?m\b|\d))", re.I)
_RANK_NUM_VALUE = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5,
                   "1": 1, "2": 2, "3": 3, "4": 4, "5": 5}


def title_rank_numeral(title: str) -> str:
    """"junior" / "mid" / "senior" from a grade suffix in the title, or "" when there is none."""
    m = _RANK_NUMERAL_RE.search(title or "")
    if not m:
        return ""
    n = min(_RANK_NUM_VALUE[g.lower()] for g in m.groups() if g)
    return {1: "junior", 2: "mid"}.get(n, "senior")

# Two words carry both a rank sense and an ordinary sense, and the ordinary sense is
# common enough in real titles that leaving it in mislabels hundreds of live rows.
# Stripping the ordinary sense before rank matching is the only approach that works:
# Python cannot express it as a lookbehind (variable width), and expressing it as a
# lookahead qualifier fails the rank sense, which puts unbounded words between the rank
# word and the role noun ("Staff Memory Circuit Design Engineer").
#
#   staff   - "Staff Engineer" is a rank; "Staff Nurse" is a base-grade RN, "Staff
#             Accountant" is the US entry grade, and "Kitchen Staff" is the workforce.
#   partner - "Partner, Corporate Law" is the top of the ladder; "Partner Sales Manager"
#             and "HR Business Partner" are ordinary mid-level roles. Measured on the
#             live index, 73 rows were classified lead_exec purely on this word.
# Only the unambiguous workforce senses. "technical staff" and "security staff" were
# tried and removed: "Member of Technical Staff" and "SoC Offensive Security Staff
# Engineer" are senior IC titles, and stripping the word demoted both.
_STAFF_NOUN_RE = re.compile(
    r"\b(?:kitchen|ground|cabin|support|office|catering|hotel|cruise|nursing|"
    r"housekeeping|cleaning|waiting)\s+staff\b"
    r"|\bstaff\s+(?:nurse|accountant|attendant|assistant|augmentation)\b", re.I)
# More ordinary senses of rank words, each measured on live rows:
#   senior   - "Senior Living Specialist", "Senior Care Aide": care OF seniors, not a rank.
#   principal- "Principal's Office Assistant", "Assistant to the Principal" (a school head).
#   lead     - "Lead Generation Associate": a sales lead, not the person who leads.
#   staff    - "Camp Staff Coordinator": the workforce again.
#   junior   - "Junior High School Teacher": a school stage, not a rank.
_SENIOR_NOUN_RE = re.compile(
    r"\bsenior\s+(?:living|care|citizens?|center|centre|housing|lifestyle|companion|adults?)\b", re.I)
_PRINCIPAL_NOUN_RE = re.compile(
    r"\bprincipal(?:'s|\u2019s|s'?)\s+(?:office|assistant|secretary)\b"
    r"|\b(?:assistant|secretary|pa|ea|executive\s+assistant)\s+to\s+(?:the\s+)?principal\b", re.I)
_LEAD_NOUN_RE = re.compile(
    r"\blead\s+(?:generation|gen|qualification|nurturing|sourcing|research|response|routing|"
    r"management\s+(?:specialist|associate|analyst|executive))\b|\blead[\s-]?gen\b", re.I)
_JUNIOR_NOUN_RE = re.compile(
    r"\bjunior\s+(?:high|school|college|secondary|cycle|varsity|kindergarten|achievement|league|"
    r"ranger|doctor)\b", re.I)
_CAMP_STAFF_RE = re.compile(
    r"\b(?:camp|park|event|restaurant|retail|store|field|clinic|hospital)\s+staff\b", re.I)
_PARTNER_RANK_RE = re.compile(
    r"\b(?:managing|senior|equity|general|founding|named)\s+partner\s*(?:[,\-(]|$)"
    r"|^partner\s*(?:[,\-(]|$)", re.I)
_PARTNER_ANY_RE = re.compile(r"\bpartner\w*\b", re.I)


# "Executive Assistant to General Manager", "Assistant to the Engineering Manager", "Secretary
# to the Director": the boss named after "to" is who the role SERVES, not its own rank. They were
# filed senior / lead_exec / people-managing off the boss's title.
_ASSISTANT_TO_RE = re.compile(r"\b(?:assistant|secretary|pa|aide)\s+to\b.*$", re.I)


def strip_non_rank_senses(title: str) -> str:
    """Remove occurrences of rank words that are not being used as a rank.

    Shared with hierarchical_tagger.EXP_LEVELS, which had the identical bug - two
    hand-maintained copies of one rule is exactly how this codebase's domain lists drifted
    apart before, so there is one copy and both classifiers call it.
    """
    t = title or ""
    t = _ASSISTANT_TO_RE.sub(" assistant", t)
    t = _STAFF_NOUN_RE.sub(" ", t)
    t = _CAMP_STAFF_RE.sub(" ", t)
    t = _SENIOR_NOUN_RE.sub(" ", t)
    t = _PRINCIPAL_NOUN_RE.sub(" ", t)
    t = _LEAD_NOUN_RE.sub(" ", t)
    t = _JUNIOR_NOUN_RE.sub(" ", t)
    if not _PARTNER_RANK_RE.search(t):
        t = _PARTNER_ANY_RE.sub(" ", t)
    return t

# Titles that genuinely carry direct reports. Deliberately does NOT include Product /
# Program / Project / Account / Marketing Manager: those are normally individual
# contributors, and asserting otherwise hides every PM from anyone filtering for IC roles.
# When neither table matches, leadership stays unknown rather than being guessed.
_TITLE_MANAGER = re.compile(
    r"\b(engineering|people|plant|floor|shift|store|branch|restaurant|hotel|nurse|"
    r"nursing|warehouse|site|production|team|dept|department|district|area|regional|kitchen|"
    r"call\s+cent(?:er|re)|contact\s+cent(?:er|re)|facilit(?:y|ies)|maintenance|operations|"
    r"fleet|bar|catering|front\s+office|housekeeping|distribution|logistics)\s+manager\b|"
    r"\bpeople manager\b|\bsenior manager\b|\bgroup manager\b|\bsupervisor\b|"
    r"\bteam lead(er)?\b|\bforeman\b|\bward in-?charge\b|\bshift in-?charge\b|"
    r"\bhead of\b|\bglobal head\b|\bdirector\b|\bvice president\b|\b[se]vp\b|\bvp\b|"
    r"\bchief [a-z]+ officer\b|\bmanaging director\b|\bgeneral manager\b|"
    # "Manager, Electronic Trading Consultant" / "Supervisor - Night Shift": the comma
    # form reads "manager OF x", which is the opposite of the "<noun> Manager" form the
    # exclusions above are about. "Product Manager" is an IC; "Manager, Product" runs a
    # team. Anchored to the start so it only fires on the head noun - a trailing
    # ", Manager" in a department string is not a rank. 3,920 live rows carry this shape.
    r"^(manager|supervisor)\s*[,:]",
    re.I)


_ENTRY_MARK_RE = re.compile(r"\b(junior|jr\.?|entry[\s-]?level|trainee|intern|fresher)\b", re.I)


def names_people_management(title: str) -> bool:
    """Does this TITLE (not its description) name a role with direct reports?

    Shared with hierarchical_tagger for the same reason strip_non_rank_senses() is: two
    hand-maintained copies of one rule is exactly how this codebase's domain lists drifted
    apart before. Title-only on purpose - classify_leadership() also reads the description,
    where "manage a team of stakeholders" is boilerplate in plenty of IC postings, and this
    is used to *reject* an entry-level classification, so a false positive costs a real
    junior role its audience.
    """
    t = strip_non_rank_senses(title or "")
    # "Junior Art Director", "Entry Level Sales Manager": the entry marker is the level, the
    # noun after it names the field (an art director is a design discipline, not a boss).
    if _ENTRY_MARK_RE.search(t):
        return False
    return bool(_TITLE_MANAGER.search(t))
# The cohort a programme is FOR (interns, graduates, campus, early careers) versus the
# person who RUNS or RECRUITS for it. "Director, Internship Programs", "Research Intern
# Supervisor", "Intern Program Coordinator", "Graduate Recruitment Manager" and
# "Manager, Early in Career Sales Talent" all contain a cohort word and were all filed as
# internship/new_grad/junior openings - the feed students rely on, showing them jobs
# that manage students. Rank adjectives (junior, associate, entry-level) are deliberately
# not cohort words: "Junior Project Manager" and "Associate Product Manager" are junior.
_COHORT_RE = re.compile(
    r"\b(interns?|internships?|co-?ops?|apprentices?|apprenticeships?|trainees?|"
    r"graduates?|grads?|campus|early[\s-]?(?:in[\s-]?)?careers?|students?|freshers?)\b", re.I)
# Nouns that only ever name the programme's staff. Generic ones (manager, specialist,
# lead) are not here: "Graduate Project Manager" is a graduate-scheme job.
_PROGRAMME_STAFF_RE = re.compile(
    r"\b(director|head\s+of|supervisor|coordinator|administrator|chief|vice\s+president|"
    r"recruit\w*|sourcer|talent\s+(?:acquisition|development|partner)|"
    r"program(?:me)?s?\s+(?:manager|lead|director|specialist|officer))\b", re.I)
_STAFF_HEAD_RE = re.compile(
    r"^\s*(manager|supervisor|director|head|coordinator|lead)\s*[,:(]", re.I)
_TITLE_HEAD_SPLIT_RE = re.compile(r"\s*[,(|:\u2013\u2014]\s*|\s+-\s+")


def staffs_entry_programme(title: str) -> bool:
    """Does this TITLE name someone who runs, supervises or recruits for an intern/
    graduate/early-careers programme, rather than a place on one?

    Decided by the head of the title (the part before the first comma/dash): the role is
    whichever comes last there, the cohort word or a staff noun. So "Program Manager
    Intern" and "Recruiting Intern" stay internships, "Research Intern Supervisor" does
    not. A staff noun heading the title ("Director, Internship Programs", "Manager, Early
    in Career ...") or governing it ("Supervisor of Interns") wins outright."""
    t = strip_non_rank_senses(title or "")
    if not _COHORT_RE.search(t):
        return False
    if _STAFF_HEAD_RE.search(t):
        return True
    head = _TITLE_HEAD_SPLIT_RE.split(t, 1)[0]
    staff = list(_PROGRAMME_STAFF_RE.finditer(head))
    if not staff:
        return False
    if re.search(r"\s+(of|for)\b", head[staff[0].end():staff[0].end() + 5]):
        return True
    cohort = list(_COHORT_RE.finditer(head))
    return not cohort or staff[-1].start() > cohort[-1].start()


_TITLE_IC = re.compile(
    # Bare \bstaff\b, like the principal rank rule - strip_non_rank_senses() ran first.
    r"\bstaff\b|"
    r"\bprincipal\b|\bdistinguished\b|\bfellow\b|\barchitect\b|\bindividual contributor\b|"
    r"\bintern(ship)?\b|\bexecutive assistant\b|\bassistant vice president\b|\bavp\b",
    re.I)

# What the onboarding slider / the feed's level chips show. Ordered least -> most senior.
SENIORITY_UI = [
    ("internship", "Internship"),
    ("new_grad", "New grad / Campus"),
    ("junior", "Junior / Analyst / Associate"),
    ("mid", "Mid / Consultant / Manager"),
    ("senior", "Senior / Staff / Principal"),
    ("lead_exec", "Director / VP / CXO"),
]


def classify_seniority(title: str) -> tuple[str, str, str]:
    """(label, role_type, leadership) from a title. ("", "", "") when nothing matched.

    `label` is the employer's own word, `role_type` the normalised rung, `leadership` the
    IC-vs-people-manager axis. The last is deliberately independent of the rung: a Staff
    Engineer and an Engineering Manager sit at the same one and are different jobs.
    """
    if not title:
        return "", "", ""
    t = strip_non_rank_senses(title)
    label = role_type = ""
    for lbl, pat, rt in _RANK_COMPILED:
        if pat.search(t):
            label, role_type = lbl, rt
            break
    # IC checked first: "Assistant Vice President" and "Executive Assistant" both contain
    # a manager phrase they are not.
    if _TITLE_IC.search(t):
        leadership = "ic"
    elif _TITLE_MANAGER.search(t):
        leadership = "manager"
    elif role_type in ("internship", "new_grad", "junior"):
        leadership = "ic"          # nobody enters at this rung with direct reports
    else:
        leadership = ""
    return label, role_type, leadership


_IC_HINT = re.compile(
    r"\bindividual contributor\b|\bic role\b|\bhands[\s-]on (engineer|coder|builder)\b|"
    r"\bno direct reports\b", re.I)
_MGR_HINT = re.compile(
    r"\bpeople manager\b|\bmanage a team\b|\bdirect reports\b|\bteam of \d+\b|"
    r"\bhiring and (developing|growing)\b|\bline management\b|\bmanaging a team\b", re.I)


def classify_leadership(title: str, description: str = "") -> str:
    """"ic" | "manager" | "" - read from the title first, description as backup."""
    lead = classify_seniority(title)[2]
    if lead:
        return lead
    text = re.sub(r"\bpeople manager roles?\s*:", " ", (description or "")[:DESC_SCAN_CHARS], flags=re.I)  # not this role
    if _MGR_HINT.search(text):
        return "manager"
    if _IC_HINT.search(text):
        return "ic"
    return ""


# ---------------------------------------------------------------------------
# CAMPUS / EARLY-CAREERS SOURCES
# ---------------------------------------------------------------------------
# Several large employers run a *separate* board for students that their main careers
# search does not surface - Goldman Sachs at higher.gs.com/campus, Jane Street at
# janestreet.com/join-jane-street/internships, JPMorgan's "students and graduates" site.
# Scraping only the main board silently loses exactly the roles this platform's core
# audience wants, and no amount of title parsing recovers a posting that was never fetched.
#
# Detection is on the URL, because that is the one thing every such board has in common
# and it is available before a single byte of the page is parsed.
CAMPUS_URL_RE = re.compile(
    # A path *segment* that starts with one of these words. The trailing (?![a-z]) is a
    # word boundary rather than a strict "/" or end-of-string, because these boards spell
    # it every way there is: /students-and-graduates, /campus_hiring, /early-careers.
    r"/(campus|students?|university|universities|college|graduates?|grad|"
    r"early-?careers?|earlytalent|early-?talent|freshers?|internships?|"
    r"student-?programs?|campus-?hiring|school-?leavers?)(?![a-z])"
    r"|(^|\.)(higher|campus|students?|university|grad|careers-?campus)\.",
    re.I)


def is_campus_url(url: str) -> bool:
    """True when this apply link comes from a student / early-careers board."""
    return bool(url) and bool(CAMPUS_URL_RE.search(url))


# ---------------------------------------------------------------------------
# ORGANISATION TYPE
# ---------------------------------------------------------------------------
_STARTUP_TEXT = re.compile(
    r"\bfounding (engineer|team|member|designer)\b|\bearly[\s-]stage\b|"
    r"\bseed[\s-]stage\b|\bseries [abc]\b|\bpre[\s-]seed\b|\b0 to 1\b|\bzero to one\b|"
    r"\bfirst (engineering|technical) hire\b|\bwear many hats\b|\bstartup\b|\bstart-up\b|"
    r"\byc[\s-]backed\b|\bventure[\s-]backed\b", re.I)
_ENTERPRISE_TEXT = re.compile(
    r"\bfortune (500|100)\b|\bmultinational\b|\bmnc\b|\bglobal capability (centre|center)\b|"
    r"\bgcc\b|\bglobal leader\b|\bfortune global\b|\bnyse[:\s]|\bnasdaq[:\s]", re.I)

# How many live roles a single employer's board returns, used as a size proxy. This is
# free - the scrape already knows the count - and it is a far better signal than anything
# a title can say. A board with 400 open roles is not a startup whatever its copy claims.
MNC_ROLE_COUNT = 150
STARTUP_ROLE_COUNT = 25


def classify_org_type(title: str, description: str = "", target_role_count: int | None = None,
                      role_type: str = "", yoe_min: int = 0) -> str:
    """"startup" | "mnc" | "midsize" | "unspecified".

    Explicit text wins over the size proxy: a Series A company posting on a big shared
    board is still a startup, and "Fortune 500" in the description is not something a
    small company writes about itself.
    """
    blob = f"{title or ''}\n{(description or '')[:DESC_SCAN_CHARS]}"
    if _STARTUP_TEXT.search(blob):
        return "startup"
    # A senior/lead title asking for almost no experience is the shape of an early-stage
    # role - "Head of Engineering, 2+ years" is not a job a large company posts.
    if role_type in ("senior", "lead_exec", "founding_engineer") and (yoe_min or 0) <= 2:
        return "startup"
    if _ENTERPRISE_TEXT.search(blob):
        return "mnc"
    if target_role_count is not None:
        if target_role_count >= MNC_ROLE_COUNT:
            return "mnc"
        if target_role_count <= STARTUP_ROLE_COUNT:
            return "startup"
        return "midsize"
    return "unspecified"


# ---------------------------------------------------------------------------
# GRADUATION BATCH
# ---------------------------------------------------------------------------
# Postings aimed at a specific cohort say so - "Class of 2026", "2026 batch",
# "graduating in 2025/2026", "Summer 2026 Internship". Matching that against the user's
# own graduation month/year is the single strongest relevance signal a student has, and
# it is worth more than any keyword overlap: a 2027 grad cannot take a 2025 start date.
_BATCH_RE = re.compile(
    r"\b(?:class of|batch of|batch|graduating (?:in|by)?|graduation year|"
    r"passing out(?: in)?|cohort)\s*[:\-]?\s*(20\d{2})\b"
    r"|\b(20\d{2})\s*(?:batch|grad(?:uates?)?|passouts?|pass[\s-]?outs?)\b"
    r"|\b(?:summer|fall|autumn|winter|spring)\s+(20\d{2})\b",
    re.I)


def extract_grad_batches(text: str) -> list[int]:
    """Every graduation/start year a posting names, in order of appearance."""
    out = []
    for m in _BATCH_RE.finditer(text or ""):
        for g in m.groups():
            if g:
                y = int(g)
                if 2000 <= y <= 2100 and y not in out:
                    out.append(y)
    return out


# ---------------------------------------------------------------------------
# GEOGRAPHY
# ---------------------------------------------------------------------------
# Region -> country cards for the work-authorisation and location steps. `visas` is the
# work-authorisation vocabulary that country's postings actually name; it is only offered
# for countries where a posting realistically states a specific status, because a picker
# full of statuses no employer ever writes down is noise the user has to click through.
# The full list, not a shortlist of "interesting" markets. It used to hold 45 countries
# while the location classifier could already file a posting under 105 - so 28 countries
# had live roles in the index that literally no user could claim the right to work in
# (337 rows, measured: Romania, Hungary, Ukraine, Greece, Türkiye, Egypt, Czechia, Qatar,
# Costa Rica, Peru, Morocco, Armenia, the Baltics, ...). Those rows could only ever be
# reached by someone who had switched every eligibility filter off, which is the opposite
# of the mission: every person who could plausibly be job-hunting, any geography.
#
# So: all 193 UN member states, plus the four non-member markets that employ people and
# that the classifier already emits (Taiwan, Hong Kong, Macau, Puerto Rico).
# tests/test_un_country_coverage.py holds the line - a scope the classifier can produce
# but the picker cannot claim is a test failure now, not something noticed in production
# a year later.

# Most countries' postings name work authorisation no more precisely than "a citizen, or
# somebody who already holds a permit"; a picker full of statuses no employer in that
# country ever writes down is just clicking. Only the markets people actually plan a visa
# strategy around carry a longer vocabulary, and those are spelled out per country below.
_ANY = ("citizen", "work_permit")
_EU = ("citizen", "eu_national", "need_sponsorship")


def _cs(spec):
    """(code, name) or (code, name, visas) -> the country dicts the UI consumes."""
    return [{"code": c[0], "name": c[1], "visas": list(c[2] if len(c) > 2 else _ANY)}
            for c in spec]


REGIONS = [
    {"id": "south_asia", "name": "South Asia", "countries": _cs([
        ("in", "India", ("citizen", "oci", "work_permit")),
        ("pk", "Pakistan"), ("bd", "Bangladesh"), ("lk", "Sri Lanka"), ("np", "Nepal"),
        ("af", "Afghanistan"), ("bt", "Bhutan"), ("mv", "Maldives"),
    ])},
    {"id": "north_america", "name": "North America", "countries": _cs([
        ("us", "United States", ("citizen", "green_card", "h1b", "l1", "o1", "tn",
                                 "f1_opt", "f1_cpt", "j1", "e3", "need_sponsorship")),
        ("ca", "Canada", ("citizen", "pr", "work_permit", "pgwp", "need_sponsorship")),
        ("mx", "Mexico"),
    ])},
    {"id": "europe_west", "name": "Western & Southern Europe", "countries": _cs([
        ("uk", "United Kingdom", ("citizen", "settled_status", "skilled_worker",
                                  "graduate_visa", "need_sponsorship")),
        ("ie", "Ireland", ("citizen", "eu_national", "critical_skills", "need_sponsorship")),
        ("de", "Germany", ("citizen", "eu_national", "blue_card", "need_sponsorship")),
        ("fr", "France", ("citizen", "eu_national", "talent_passport", "need_sponsorship")),
        ("nl", "Netherlands", ("citizen", "eu_national", "highly_skilled_migrant",
                               "need_sponsorship")),
        ("ch", "Switzerland", ("citizen", "b_permit", "c_permit", "need_sponsorship")),
        ("be", "Belgium", _EU), ("at", "Austria", _EU), ("es", "Spain", _EU),
        ("it", "Italy", _EU), ("pt", "Portugal", _EU), ("lu", "Luxembourg", _EU),
        ("gr", "Greece", _EU), ("cy", "Cyprus", _EU), ("mt", "Malta", _EU),
        ("li", "Liechtenstein", _EU),
        ("ad", "Andorra"), ("mc", "Monaco"), ("sm", "San Marino"),
    ])},
    {"id": "europe_nordic", "name": "Nordics", "countries": _cs([
        ("se", "Sweden", _EU), ("dk", "Denmark", _EU),
        ("no", "Norway", ("citizen", "work_permit", "need_sponsorship")),
        ("fi", "Finland", _EU), ("is", "Iceland", _EU),
    ])},
    # Split out of what used to be "Nordics & Eastern Europe": one region cannot usefully
    # hold Denmark and the Caucasus' neighbours at once, and once the Balkans and the
    # Baltics were added it was the longest list in the picker by a wide margin. Region
    # ids are navigation only - never stored on a profile, see the `region:` guards in
    # dashboard_template.html - so re-grouping costs nobody their saved answers. `pl`
    # moves here from the Nordics; its own key is unchanged, which is what a profile holds.
    {"id": "europe_east", "name": "Central & Eastern Europe", "countries": _cs([
        ("pl", "Poland", _EU), ("cz", "Czechia", _EU), ("sk", "Slovakia", _EU),
        ("hu", "Hungary", _EU), ("ro", "Romania", _EU), ("bg", "Bulgaria", _EU),
        ("hr", "Croatia", _EU), ("si", "Slovenia", _EU), ("ee", "Estonia", _EU),
        ("lv", "Latvia", _EU), ("lt", "Lithuania", _EU),
        ("rs", "Serbia"), ("ba", "Bosnia and Herzegovina"), ("me", "Montenegro"),
        ("mk", "North Macedonia"), ("al", "Albania"),
        ("ua", "Ukraine"), ("by", "Belarus"), ("md", "Moldova"), ("ru", "Russia"),
    ])},
    {"id": "middle_east", "name": "Middle East", "countries": _cs([
        ("ae", "United Arab Emirates", ("citizen", "residence_visa", "need_sponsorship")),
        ("sa", "Saudi Arabia", ("citizen", "iqama", "need_sponsorship")),
        ("il", "Israel"), ("tr", "Türkiye"), ("qa", "Qatar"), ("kw", "Kuwait"),
        ("bh", "Bahrain"), ("om", "Oman"), ("jo", "Jordan"), ("lb", "Lebanon"),
        ("iq", "Iraq"), ("ir", "Iran"), ("sy", "Syria"), ("ye", "Yemen"),
    ])},
    {"id": "central_asia", "name": "Central Asia & the Caucasus", "countries": _cs([
        ("kz", "Kazakhstan"), ("uz", "Uzbekistan"), ("kg", "Kyrgyzstan"),
        ("tj", "Tajikistan"), ("tm", "Turkmenistan"),
        ("ge", "Georgia"), ("am", "Armenia"), ("az", "Azerbaijan"),
    ])},
    # Africa was four countries inside "Middle East & Africa". It is 54 UN member states,
    # and it is the continent the mission means when it says any geography, so it gets its
    # own region rather than four tokens on the end of someone else's.
    {"id": "africa", "name": "Africa", "countries": _cs([
        ("za", "South Africa"), ("ng", "Nigeria"), ("ke", "Kenya"), ("eg", "Egypt"),
        ("gh", "Ghana"), ("et", "Ethiopia"), ("tz", "Tanzania"), ("ug", "Uganda"),
        ("rw", "Rwanda"), ("sn", "Senegal"), ("ci", "Côte d'Ivoire"),
        ("ma", "Morocco"), ("dz", "Algeria"), ("tn", "Tunisia"), ("ly", "Libya"),
        ("sd", "Sudan"), ("ss", "South Sudan"), ("ao", "Angola"), ("mz", "Mozambique"),
        ("zm", "Zambia"), ("zw", "Zimbabwe"), ("bw", "Botswana"), ("na", "Namibia"),
        ("mw", "Malawi"), ("mg", "Madagascar"), ("mu", "Mauritius"), ("sc", "Seychelles"),
        ("cm", "Cameroon"), ("cd", "DR Congo"), ("cg", "Congo"), ("ga", "Gabon"),
        ("gq", "Equatorial Guinea"), ("cf", "Central African Republic"), ("td", "Chad"),
        ("ne", "Niger"), ("ml", "Mali"), ("bf", "Burkina Faso"), ("bj", "Benin"),
        ("tg", "Togo"), ("gn", "Guinea"), ("gw", "Guinea-Bissau"), ("sl", "Sierra Leone"),
        ("lr", "Liberia"), ("gm", "Gambia"), ("mr", "Mauritania"), ("cv", "Cabo Verde"),
        ("st", "São Tomé and Príncipe"), ("km", "Comoros"), ("dj", "Djibouti"),
        ("er", "Eritrea"), ("so", "Somalia"), ("bi", "Burundi"), ("ls", "Lesotho"),
        ("sz", "Eswatini"),
    ])},
    {"id": "asia_pacific", "name": "Asia Pacific", "countries": _cs([
        ("sg", "Singapore", ("citizen", "pr", "employment_pass", "s_pass",
                             "need_sponsorship")),
        ("jp", "Japan", ("citizen", "work_visa", "need_sponsorship")),
        ("kr", "South Korea", ("citizen", "work_visa", "need_sponsorship")),
        ("cn", "China"), ("tw", "Taiwan"),
        ("hk", "Hong Kong", ("citizen", "work_visa", "need_sponsorship")),
        ("mo", "Macau"),
        ("my", "Malaysia", ("citizen", "employment_pass")),
        ("id", "Indonesia"), ("ph", "Philippines"), ("vn", "Vietnam"), ("th", "Thailand"),
        ("kh", "Cambodia"), ("la", "Laos"), ("mm", "Myanmar"), ("bn", "Brunei"),
        ("tl", "Timor-Leste"), ("mn", "Mongolia"), ("kp", "North Korea"),
        ("au", "Australia", ("citizen", "pr", "482_visa", "485_visa", "need_sponsorship")),
        ("nz", "New Zealand", ("citizen", "pr", "work_visa")),
        ("pg", "Papua New Guinea"), ("fj", "Fiji"), ("sb", "Solomon Islands"),
        ("vu", "Vanuatu"), ("ws", "Samoa"), ("to", "Tonga"), ("ki", "Kiribati"),
        ("tv", "Tuvalu"), ("nr", "Nauru"), ("fm", "Micronesia"),
        ("mh", "Marshall Islands"), ("pw", "Palau"),
    ])},
    {"id": "latam", "name": "Latin America & the Caribbean", "countries": _cs([
        ("br", "Brazil"), ("ar", "Argentina"), ("cl", "Chile"), ("co", "Colombia"),
        ("pe", "Peru"), ("ve", "Venezuela"), ("ec", "Ecuador"), ("bo", "Bolivia"),
        ("py", "Paraguay"), ("uy", "Uruguay"), ("gy", "Guyana"), ("sr", "Suriname"),
        ("cr", "Costa Rica"), ("pa", "Panama"), ("gt", "Guatemala"), ("hn", "Honduras"),
        ("sv", "El Salvador"), ("ni", "Nicaragua"), ("bz", "Belize"),
        ("cu", "Cuba"), ("do", "Dominican Republic"), ("ht", "Haiti"), ("jm", "Jamaica"),
        ("tt", "Trinidad and Tobago"), ("bb", "Barbados"), ("bs", "Bahamas"),
        ("ag", "Antigua and Barbuda"), ("dm", "Dominica"), ("gd", "Grenada"),
        ("kn", "Saint Kitts and Nevis"), ("lc", "Saint Lucia"),
        ("vc", "Saint Vincent and the Grenadines"), ("pr", "Puerto Rico"),
    ])},
]

VISA_LABEL = {
    # The answer to "can you work here" when the person does not want to name which
    # document says so. Picking a country card without drilling into a status is a real
    # answer, and without a value to store it silently sent nothing - the user saw their
    # country ticked and the server saw an empty work_auth map.
    "authorised": "I can work here",
    "citizen": "Citizen / National", "oci": "OCI", "pr": "Permanent resident",
    "green_card": "Green card", "eu_national": "EU / EEA national",
    "settled_status": "Settled / pre-settled status",
    "work_permit": "Existing work permit", "work_visa": "Existing work visa",
    "h1b": "H-1B", "l1": "L-1", "o1": "O-1", "tn": "TN", "e3": "E-3",
    "f1_opt": "F-1 OPT / STEM OPT", "f1_cpt": "F-1 CPT", "j1": "J-1",
    "pgwp": "PGWP", "skilled_worker": "Skilled Worker visa",
    "graduate_visa": "UK Graduate visa", "critical_skills": "Critical Skills permit",
    "blue_card": "EU Blue Card", "talent_passport": "Talent Passport",
    "highly_skilled_migrant": "Highly Skilled Migrant",
    "b_permit": "B permit", "c_permit": "C permit",
    "employment_pass": "Employment Pass", "s_pass": "S Pass",
    "residence_visa": "Residence visa", "iqama": "Iqama",
    "482_visa": "TSS 482", "485_visa": "Temporary Graduate 485",
    "need_sponsorship": "I would need sponsorship",
}
# Statuses that end or hang on an employer. They let someone work, never hold a security clearance.
TEMPORARY_STATUSES = frozenset((
    "need_sponsorship", "work_permit", "work_visa", "h1b", "l1", "o1", "tn", "e3", "f1_opt", "f1_cpt", "j1", "pgwp",
    "skilled_worker", "graduate_visa", "critical_skills", "blue_card", "talent_passport", "highly_skilled_migrant",
    "b_permit", "employment_pass", "s_pass", "residence_visa", "iqama", "482_visa", "485_visa"))
# Statuses that may answer "citizens only".
CITIZEN_STATUSES = frozenset(("citizen", "eu_national", "authorised"))
# Countries whose clearances hierarchical_tagger.classify_clearance reads: a cleared role that names no country is in one.
CLEARANCE_SCOPES = ("au", "ca", "nz", "uk", "us")

# code -> the location_scope value the index stores, so a country card can be pushed
# straight into SQL. They agree for almost everything; the exceptions are here.
def country_names() -> dict[str, str]:
    """{"ph": "Philippines"} for every country the product offers."""
    return {c["code"]: c["name"] for r in REGIONS for c in r["countries"]}


COUNTRY_TO_SCOPE = {c["code"]: c["code"]
                    for r in REGIONS for c in r["countries"]}
COUNTRY_TO_SCOPE["in"] = "india"
COUNTRY_NAME = {c["code"]: c["name"] for r in REGIONS for c in r["countries"]}
SCOPE_TO_COUNTRY = {v: k for k, v in COUNTRY_TO_SCOPE.items()}

# Same-place-different-spelling. `location` is free scraped text, so a city card has to
# reach every spelling an employer might use or picking it hides more than it shows -
# "Bangalore" is a substring of 4,510 live rows and "Bengaluru" of another 3,050.
CITY_ALIASES = {
    "bengaluru": ["bengaluru", "bangalore", "bangaluru"],
    "mumbai": ["mumbai", "bombay", "navi mumbai", "thane"],
    "delhi": ["delhi", "new delhi", "ncr", "noida", "gurgaon", "gurugram"],
    "gurugram": ["gurugram", "gurgaon"],
    "hyderabad": ["hyderabad", "secunderabad", "hitec city"],
    "chennai": ["chennai", "madras"],
    "kolkata": ["kolkata", "calcutta"],
    "pune": ["pune", "pimpri"],
    "ahmedabad": ["ahmedabad", "gandhinagar"],
    "new york": ["new york", "nyc", "manhattan", "brooklyn", "new york city"],
    "san francisco": ["san francisco", "sf bay", "bay area", "south san francisco"],
    "bay area": ["bay area", "san francisco", "palo alto", "mountain view", "sunnyvale",
                 "san jose", "santa clara", "menlo park", "cupertino", "redwood city"],
    "seattle": ["seattle", "bellevue", "redmond", "kirkland"],
    "los angeles": ["los angeles", "la ", "santa monica", "culver city", "burbank"],
    "washington dc": ["washington", "dc", "arlington", "bethesda", "mclean"],
    "boston": ["boston", "cambridge, ma", "somerville"],
    "london": ["london", "greater london"],
    "dublin": ["dublin, ireland", "dublin, co", "dublin 1", "dublin 2", "dublin 4"],
    "munich": ["munich", "münchen", "muenchen"],
    "berlin": ["berlin"],
    "zurich": ["zurich", "zürich"],
    "amsterdam": ["amsterdam"],
    "paris": ["paris", "la défense", "la defense"],
    "singapore": ["singapore"],
    "tokyo": ["tokyo", "東京"],
    "dubai": ["dubai", "abu dhabi"],
    "sydney": ["sydney, australia", "sydney nsw"],
    "toronto": ["toronto", "mississauga", "north york"],
    "sao paulo": ["são paulo", "sao paulo"],
}


# Which cities are offered, per country scope. THE city vocabulary: dashboard's
# _live_city_options() counts live rows for exactly these names (dropping any that are
# too thin to offer) and the onboarding location cascade's `city:` keys are their
# lowercased form - so resume_parser has to emit the same spellings or a pre-filled city
# is silently discarded the moment the user reaches the location step. Lived here rather
# than in dashboard.py because two modules now need it, which is how sector_adapters and
# hierarchical_tagger's domain lists drifted apart the last time a list had two homes.
CITIES_BY_COUNTRY = {
    # Large markets: every centre with a real job market. The rest of the world: the capital
    # and the main commercial cities. Only cities with live roles are ever offered (dashboard
    # _live_city_options drops any with fewer than ten), so a long list costs nothing on
    # screen. Names that are ordinary English words (Reading, Bath, Nice, Mobile) are left
    # out: the résumé parser matches this list as whole words.
    "india": ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune",
              "Gurugram", "Noida", "Kolkata", "Ahmedabad", "Kochi", "Jaipur",
              "Indore", "Coimbatore", "Chandigarh", "Thiruvananthapuram", "Mysuru",
              "Mangaluru", "Nagpur", "Lucknow", "Bhubaneswar", "Visakhapatnam", "Vadodara",
              "Surat", "Nashik", "Bhopal", "Kanpur", "Patna", "Ranchi", "Guwahati",
              "Dehradun", "Goa", "Vijayawada", "Madurai", "Tiruchirappalli", "Hubballi",
              "Aurangabad", "Raipur", "Ludhiana", "Mohali", "Faridabad", "Ghaziabad",
              "Navi Mumbai", "Thane", "Greater Noida", "Gandhinagar", "Rajkot", "Jamshedpur",
              "Vellore", "Kozhikode", "Thrissur", "Udaipur", "Jodhpur", "Amritsar", "Agra",
              "Varanasi", "Hosur", "Manesar", "Sriperumbudur", "Belagavi", "Puducherry"],
    "us": ["Bay Area", "New York", "Seattle", "Los Angeles", "Washington DC",
           "Boston", "Austin", "Chicago", "Denver", "Atlanta", "San Diego",
           "Dallas", "Phoenix", "Portland", "Houston", "San Francisco", "San Jose",
           "Philadelphia", "Miami", "Minneapolis", "Detroit", "Pittsburgh", "Raleigh",
           "Charlotte", "Nashville", "Salt Lake City", "San Antonio", "Sacramento",
           "Columbus", "Indianapolis", "Kansas City", "St. Louis", "Cincinnati",
           "Cleveland", "Baltimore", "Tampa", "Orlando", "Jacksonville", "Las Vegas",
           "Albuquerque", "Tucson", "Oklahoma City", "Tulsa", "Omaha", "Milwaukee",
           "Madison", "Louisville", "Memphis", "New Orleans", "Richmond", "Hartford",
           "Providence", "Buffalo", "Rochester", "Irvine", "Boulder", "Ann Arbor",
           "Durham", "Huntsville", "Honolulu", "Boise", "Des Moines", "Fort Worth",
           "El Paso", "Fresno", "Spokane", "Reno", "Knoxville", "Greenville"],
    "uk": ["London", "Manchester", "Edinburgh", "Cambridge", "Bristol", "Leeds",
           "Birmingham", "Glasgow", "Oxford", "Belfast", "Cardiff", "Liverpool",
           "Newcastle", "Sheffield", "Nottingham", "Leicester", "Southampton",
           "Milton Keynes", "Aberdeen", "Brighton", "Coventry", "York", "Swindon",
           "Guildford", "Slough", "Norwich", "Exeter", "Plymouth", "Dundee", "Watford",
           "Basingstoke", "Warrington", "Crawley", "Derby", "Stoke-on-Trent", "Bournemouth"],
    "de": ["Berlin", "Munich", "Hamburg", "Frankfurt", "Stuttgart", "Cologne",
           "Düsseldorf", "Leipzig", "Dresden", "Nuremberg", "Karlsruhe", "Hanover",
           "Bremen", "Essen", "Dortmund", "Bonn", "Mannheim", "Heidelberg", "Aachen",
           "Wolfsburg", "Ingolstadt", "Regensburg", "Darmstadt", "Freiburg", "Münster",
           "Augsburg", "Erlangen", "Jena", "Potsdam", "Kiel", "Walldorf"],
    "ca": ["Toronto", "Vancouver", "Montreal", "Ottawa", "Calgary", "Edmonton",
           "Waterloo", "Kitchener", "Mississauga", "Winnipeg", "Quebec City", "Halifax",
           "Saskatoon", "Regina", "Markham", "Burnaby", "Oakville", "Brampton", "Kelowna",
           "Fredericton", "Moncton", "Guelph"],
    "sg": ["Singapore"], "ae": ["Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Ras Al Khaimah"],
    "ie": ["Dublin", "Cork", "Galway", "Limerick", "Waterford", "Athlone"],
    "nl": ["Amsterdam", "Rotterdam", "Eindhoven", "Utrecht", "The Hague", "Delft", "Leiden",
           "Groningen", "Hoofddorp", "Amstelveen", "Nijmegen", "Arnhem", "Breda", "Tilburg",
           "Enschede", "Veldhoven"],
    "fr": ["Paris", "Lyon", "Toulouse", "Marseille", "Nantes", "Lille", "Bordeaux",
           "Grenoble", "Sophia Antipolis", "Rennes", "Strasbourg", "Montpellier",
           "Aix-en-Provence", "Rouen", "Clermont-Ferrand"],
    "ch": ["Zurich", "Geneva", "Basel", "Lausanne", "Bern", "Zug", "Lugano", "Lucerne",
           "Winterthur", "St. Gallen"],
    "au": ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Canberra", "Gold Coast",
           "Hobart", "Darwin", "Geelong"],
    "jp": ["Tokyo", "Osaka", "Kyoto", "Yokohama", "Nagoya", "Fukuoka", "Sapporo", "Kobe",
           "Sendai", "Kawasaki"],
    "br": ["Sao Paulo", "Rio de Janeiro", "Belo Horizonte", "Brasília", "Curitiba",
           "Porto Alegre", "Campinas", "Recife", "Florianópolis", "Fortaleza", "Goiânia",
           "Manaus", "São José dos Campos"],
    "pl": ["Warsaw", "Krakow", "Wroclaw", "Gdansk", "Poznan", "Lodz", "Katowice", "Lublin",
           "Szczecin", "Bydgoszcz", "Gdynia"],
    "es": ["Madrid", "Barcelona", "Valencia", "Seville", "Malaga", "Bilbao", "Zaragoza",
           "Palma", "Alicante", "Las Palmas", "Granada", "Vigo"],
    "mx": ["Mexico City", "Guadalajara", "Monterrey", "Querétaro", "Tijuana", "Puebla",
           "León", "Mérida", "Cancún", "Chihuahua", "Ciudad Juárez", "Aguascalientes",
           "Saltillo", "Hermosillo", "San Luis Potosí"],
    "it": ["Milan", "Rome", "Turin", "Bologna", "Florence", "Naples", "Genoa", "Padua",
           "Verona", "Venice", "Pisa", "Trieste", "Bari", "Catania"],
    "pt": ["Lisbon", "Porto", "Braga", "Coimbra", "Aveiro", "Faro"],
    "be": ["Brussels", "Antwerp", "Ghent", "Leuven", "Liège", "Mechelen", "Charleroi"],
    "at": ["Vienna", "Graz", "Linz", "Salzburg", "Innsbruck"],
    "lu": ["Luxembourg"], "gr": ["Athens", "Thessaloniki", "Patras", "Heraklion"],
    "cy": ["Nicosia", "Limassol", "Larnaca"], "mt": ["Valletta", "Sliema", "St. Julian's"],
    "li": ["Vaduz"], "ad": ["Andorra la Vella"], "mc": ["Monaco"], "sm": ["San Marino"],
    "se": ["Stockholm", "Gothenburg", "Malmö", "Uppsala", "Lund", "Linköping", "Västerås"],
    "dk": ["Copenhagen", "Aarhus", "Odense", "Aalborg"],
    "no": ["Oslo", "Bergen", "Trondheim", "Stavanger"],
    "fi": ["Helsinki", "Espoo", "Tampere", "Oulu", "Turku"], "is": ["Reykjavik"],
    "cz": ["Prague", "Brno", "Ostrava", "Plzen"], "sk": ["Bratislava", "Kosice"],
    "hu": ["Budapest", "Debrecen", "Szeged"],
    "ro": ["Bucharest", "Cluj-Napoca", "Iasi", "Timisoara", "Brasov", "Sibiu", "Constanta",
           "Craiova", "Oradea"],
    "bg": ["Sofia", "Plovdiv", "Varna"], "hr": ["Zagreb", "Split", "Rijeka"],
    "si": ["Ljubljana", "Maribor"], "ee": ["Tallinn", "Tartu"], "lv": ["Riga"],
    "lt": ["Vilnius", "Kaunas"], "rs": ["Belgrade", "Novi Sad", "Nis"],
    "ba": ["Sarajevo", "Banja Luka"], "me": ["Podgorica"], "mk": ["Skopje"], "al": ["Tirana"],
    "ua": ["Kyiv", "Lviv", "Kharkiv", "Odesa", "Dnipro"], "by": ["Minsk"], "md": ["Chisinau"],
    "ru": ["Moscow", "Saint Petersburg", "Novosibirsk", "Kazan", "Yekaterinburg"],
    "sa": ["Riyadh", "Jeddah", "Dammam", "Khobar", "Dhahran", "NEOM", "Mecca", "Medina"],
    "il": ["Tel Aviv", "Jerusalem", "Haifa", "Herzliya", "Petah Tikva", "Ra'anana", "Beersheba"],
    "tr": ["Istanbul", "Ankara", "Izmir", "Bursa", "Antalya"], "qa": ["Doha"],
    "kw": ["Kuwait City"], "bh": ["Manama"], "om": ["Muscat"], "jo": ["Amman"],
    "lb": ["Beirut"], "iq": ["Baghdad", "Erbil", "Basra"],
    "ir": ["Tehran", "Isfahan", "Mashhad", "Shiraz"], "sy": ["Damascus", "Aleppo"],
    "ye": ["Sanaa", "Aden"],
    "kz": ["Almaty", "Astana"], "uz": ["Tashkent", "Samarkand"], "kg": ["Bishkek"],
    "tj": ["Dushanbe"], "tm": ["Ashgabat"], "ge": ["Tbilisi", "Batumi", "Kutaisi"], "am": ["Yerevan"],
    "az": ["Baku"],
    "pk": ["Karachi", "Lahore", "Islamabad", "Rawalpindi", "Faisalabad", "Peshawar", "Multan"],
    "bd": ["Dhaka", "Chittagong", "Sylhet"], "lk": ["Colombo", "Kandy"],
    "np": ["Kathmandu", "Lalitpur", "Pokhara"], "af": ["Kabul"], "bt": ["Thimphu"],
    "mv": ["Malé"],
    "kr": ["Seoul", "Busan", "Incheon", "Pangyo", "Daejeon", "Suwon", "Daegu", "Gwangju"],
    "cn": ["Shanghai", "Beijing", "Shenzhen", "Guangzhou", "Hangzhou", "Chengdu", "Suzhou",
           "Nanjing", "Wuhan", "Xi'an", "Tianjin", "Chongqing", "Xiamen", "Qingdao", "Dalian",
           "Shenyang", "Hefei", "Changsha", "Zhengzhou", "Jinan", "Ningbo", "Dongguan",
           "Zhuhai", "Kunming"],
    "tw": ["Taipei", "Hsinchu", "Taichung", "Kaohsiung", "Tainan", "Taoyuan"],
    "hk": ["Hong Kong"], "mo": ["Macau"],
    "my": ["Kuala Lumpur", "Penang", "Petaling Jaya", "Cyberjaya", "Johor Bahru", "Kuching",
           "Kota Kinabalu", "Shah Alam", "Ipoh", "Putrajaya"],
    "id": ["Jakarta", "Surabaya", "Bandung", "Denpasar", "Medan", "Yogyakarta", "Semarang",
           "Batam", "Tangerang"],
    "ph": ["Manila", "Makati", "Taguig", "Cebu", "Quezon City", "Pasig", "Davao", "Clark",
           "Iloilo", "Bacolod"],
    "vn": ["Ho Chi Minh City", "Hanoi", "Da Nang", "Hai Phong", "Can Tho"],
    "th": ["Bangkok", "Chiang Mai", "Phuket", "Pattaya", "Chonburi"],
    "kh": ["Phnom Penh", "Siem Reap"], "la": ["Vientiane"], "mm": ["Yangon", "Mandalay"],
    "bn": ["Bandar Seri Begawan"], "tl": ["Dili"], "mn": ["Ulaanbaatar"], "kp": ["Pyongyang"],
    "nz": ["Auckland", "Wellington", "Christchurch", "Dunedin", "Tauranga"],
    "pg": ["Port Moresby"], "fj": ["Suva"], "sb": ["Honiara"], "vu": ["Port Vila"],
    "ws": ["Apia"], "to": ["Nuku'alofa"], "ki": ["Tarawa"], "tv": ["Funafuti"], "nr": ["Yaren"],
    "fm": ["Palikir"], "mh": ["Majuro"], "pw": ["Koror"],
    "ar": ["Buenos Aires", "Córdoba", "Rosario", "Mendoza", "La Plata"],
    "cl": ["Santiago", "Valparaíso", "Concepción", "Viña del Mar"],
    "co": ["Bogotá", "Medellín", "Cali", "Barranquilla", "Cartagena", "Bucaramanga"],
    "pe": ["Lima", "Arequipa", "Trujillo", "Cusco"], "ve": ["Caracas", "Maracaibo"],
    "ec": ["Quito", "Guayaquil", "Cuenca"], "bo": ["La Paz", "Santa Cruz de la Sierra", "Cochabamba"],
    "py": ["Asunción"], "uy": ["Montevideo"], "gy": ["Georgetown"], "sr": ["Paramaribo"],
    "cr": ["San José", "Heredia", "Alajuela"], "pa": ["Panama City"],
    "gt": ["Guatemala City"], "hn": ["Tegucigalpa", "San Pedro Sula"], "sv": ["San Salvador"],
    "ni": ["Managua"], "bz": ["Belize City", "Belmopan"], "cu": ["Havana"],
    "do": ["Santo Domingo", "Santiago de los Caballeros"], "ht": ["Port-au-Prince"],
    "jm": ["Kingston", "Montego Bay"], "tt": ["Port of Spain"], "bb": ["Bridgetown"],
    "bs": ["Nassau"], "ag": ["Saint John's"], "dm": ["Roseau"], "gd": ["St. George's"],
    "kn": ["Basseterre"], "lc": ["Castries"], "vc": ["Kingstown"], "pr": ["San Juan"],
    "za": ["Johannesburg", "Cape Town", "Durban", "Pretoria", "Sandton", "Centurion",
           "Gqeberha", "Stellenbosch", "Bloemfontein"],
    "ng": ["Lagos", "Abuja", "Port Harcourt", "Ibadan", "Kano", "Benin City", "Enugu"],
    "ke": ["Nairobi", "Mombasa", "Kisumu"], "eg": ["Cairo", "Alexandria", "Giza", "New Cairo"],
    "gh": ["Accra", "Kumasi", "Takoradi"], "et": ["Addis Ababa"],
    "tz": ["Dar es Salaam", "Dodoma", "Arusha", "Zanzibar"], "ug": ["Kampala", "Entebbe"],
    "rw": ["Kigali"], "sn": ["Dakar"], "ci": ["Abidjan", "Yamoussoukro"],
    "ma": ["Casablanca", "Rabat", "Marrakesh", "Tangier", "Fes"], "dz": ["Algiers", "Oran"],
    "tn": ["Tunis", "Sfax"], "ly": ["Tripoli", "Benghazi"], "sd": ["Khartoum"], "ss": ["Juba"],
    "ao": ["Luanda"], "mz": ["Maputo"], "zm": ["Lusaka"], "zw": ["Harare", "Bulawayo"],
    "bw": ["Gaborone"], "na": ["Windhoek"], "mw": ["Lilongwe", "Blantyre"],
    "mg": ["Antananarivo"], "mu": ["Port Louis", "Ebene"], "sc": ["Mahé"],
    "cm": ["Douala", "Yaoundé"], "cd": ["Kinshasa", "Lubumbashi"],
    "cg": ["Brazzaville", "Pointe-Noire"], "ga": ["Libreville"], "gq": ["Malabo"],
    "cf": ["Bangui"], "td": ["N'Djamena"], "ne": ["Niamey"], "ml": ["Bamako"],
    "bf": ["Ouagadougou"], "bj": ["Cotonou", "Porto-Novo"], "tg": ["Lomé"], "gn": ["Conakry"],
    "gw": ["Bissau"], "sl": ["Freetown"], "lr": ["Monrovia"], "gm": ["Banjul"],
    "mr": ["Nouakchott"], "cv": ["Praia"], "st": ["São Tomé"], "km": ["Moroni"],
    "dj": ["Djibouti"], "er": ["Asmara"], "so": ["Mogadishu", "Hargeisa"], "bi": ["Bujumbura"],
    "ls": ["Maseru"], "sz": ["Mbabane", "Manzini"],
}

# More spellings people (and postings) use for the cities above. Accent-free forms are
# added automatically (dashboard.city_like_patterns), so only real alternates live here.
CITY_ALIASES.update({
    "kochi": ["kochi", "cochin"], "thiruvananthapuram": ["thiruvananthapuram", "trivandrum"],
    "mysuru": ["mysuru", "mysore"], "mangaluru": ["mangaluru", "mangalore"],
    "visakhapatnam": ["visakhapatnam", "vizag"], "vadodara": ["vadodara", "baroda"],
    "hubballi": ["hubballi", "hubli"], "belagavi": ["belagavi", "belgaum"],
    "puducherry": ["puducherry", "pondicherry"], "tiruchirappalli": ["tiruchirappalli", "trichy"],
    "gurugram": ["gurugram", "gurgaon"], "navi mumbai": ["navi mumbai"],
    "ho chi minh city": ["ho chi minh", "saigon", "hcmc"], "kyiv": ["kyiv", "kiev"],
    "cluj-napoca": ["cluj-napoca", "cluj napoca", "cluj"], "the hague": ["the hague", "den haag"],
    "cologne": ["cologne", "köln", "koeln"], "düsseldorf": ["düsseldorf", "duesseldorf"],
    "nuremberg": ["nuremberg", "nürnberg", "nuernberg"], "hanover": ["hanover", "hannover"],
    "malmö": ["malmö", "malmoe"], "krakow": ["krakow", "kraków", "cracow"],
    "wroclaw": ["wroclaw", "wrocław"], "gdansk": ["gdansk", "gdańsk"],
    "poznan": ["poznan", "poznań"], "lodz": ["lodz", "łódź"],
    "bogotá": ["bogotá"], "mexico city": ["mexico city", "cdmx", "ciudad de méxico"],
    "tel aviv": ["tel aviv", "tel-aviv", "tel aviv-yafo"], "xi'an": ["xi'an", "xian"],
    "saint petersburg": ["saint petersburg", "st. petersburg, russia", "st petersburg, russia"],
    "belgrade": ["belgrade", "beograd"], "prague": ["prague", "praha"],
    "warsaw": ["warsaw", "warszawa"], "lisbon": ["lisbon", "lisboa"], "vienna": ["vienna", "wien"],
    "copenhagen": ["copenhagen", "københavn"], "gothenburg": ["gothenburg", "göteborg"],
    "brussels": ["brussels", "bruxelles", "brussel"], "antwerp": ["antwerp", "antwerpen"],
    "ghent": ["ghent", "gent"], "geneva": ["geneva", "genève"], "milan": ["milan", "milano"],
    "rome": ["rome", "roma"], "turin": ["turin", "torino"], "naples": ["naples", "napoli"],
    "florence": ["florence, italy", "firenze"], "seville": ["seville", "sevilla"],
    "athens": ["athens, greece", "athina"], "moscow": ["moscow", "moskva"],
    "beijing": ["beijing", "peking"], "dhaka": ["dhaka", "dacca"],
    "chittagong": ["chittagong", "chattogram"], "yangon": ["yangon", "rangoon"],
    "almaty": ["almaty", "alma-ata"], "astana": ["astana", "nur-sultan"],
    "gqeberha": ["gqeberha", "port elizabeth"], "marrakesh": ["marrakesh", "marrakech"],
    "fes": ["fes, morocco", "fez, morocco"], "abu dhabi": ["abu dhabi"],
    "washington dc": ["washington dc", "washington, dc", "washington, d.c.", "arlington", "bethesda", "mclean"],
    "san josé": ["san josé, costa rica", "san jose, costa rica"],
    "santiago": ["santiago, chile", "santiago de chile"],
    "valencia": ["valencia, spain", "valència"], "córdoba": ["córdoba, argentina", "cordoba, argentina"],
    "panama city": ["panama city, panama", "ciudad de panamá"],
    "kingston": ["kingston, jamaica"], "split": ["split, croatia"],
    "perth": ["perth, australia", "perth wa", "perth, wa"], "newcastle": ["newcastle upon tyne", "newcastle, uk"],
    "cambridge": ["cambridge, uk", "cambridge, england", "cambridge, united kingdom", "cambridgeshire"],
    "birmingham": ["birmingham, uk", "birmingham, england", "birmingham, united kingdom"],
    "richmond": ["richmond, va", "richmond, virginia"], "durham": ["durham, nc", "durham, north carolina"],
    "columbus": ["columbus, oh", "columbus, ohio"], "rochester": ["rochester, ny", "rochester, mn"],
    "georgetown": ["georgetown, guyana"], "saint john's": ["st. john's, antigua", "saint john's, antigua"],
    "santa cruz de la sierra": ["santa cruz de la sierra", "santa cruz, bolivia"],
    "clark": ["clark, pampanga", "clark freeport"], "madison": ["madison, wi", "madison, wisconsin"],
    "charlotte": ["charlotte, nc", "charlotte, north carolina"],
    # Names that are also words, first names, or part of a longer place ("York" is inside
    # "New York"): the résumé parser needs the country beside them before it believes them.
    "york": ["york, uk", "york, england", "york, united kingdom"],
    "regina": ["regina, sk", "regina, saskatchewan"], "sofia": ["sofia, bulgaria"],
    "darwin": ["darwin, nt", "darwin, australia"], "medina": ["medina, saudi arabia"],
    "lund": ["lund, sweden"], "bergen": ["bergen, norway"], "nassau": ["nassau, bahamas"],
    "lima": ["lima, peru"], "mendoza": ["mendoza, argentina"], "jena": ["jena, germany"],
    "cali": ["cali, colombia"], "reno": ["reno, nv", "reno, nevada"], "essen": ["essen, germany"],
    "zug": ["zug, switzerland"], "faro": ["faro, portugal"], "padua": ["padua", "padova"],
    "genoa": ["genoa, italy", "genova"], "mecca": ["mecca, saudi arabia", "makkah"],
})

# "bengaluru" -> "india". Same table read the other way, for turning a detected city back
# into the country it implies.
CITY_TO_SCOPE = {c.lower(): scope
                 for scope, cities in CITIES_BY_COUNTRY.items() for c in cities}


# A spelling (or former name) of a city maps back to it; a neighbouring area never does.
# CITY_ALIASES groups both kinds under one canonical key - "mumbai" holds "bombay" and also
# "thane" - and the forward direction (pick Mumbai, see Thane) is intended. The reverse is
# only right for spellings: "bangalore" is Bengaluru, but "thane", "noida", "palo alto" or
# "secunderabad" are not their whole region, and widening them filled a Noida search with
# every Gurugram role. Look-alike spellings are detected; renames that share few letters
# with the current name are listed.
_CITY_RENAMES = {
    "bombay", "madras", "calcutta", "trivandrum", "vizag", "baroda", "trichy", "saigon",
    "hcmc", "nyc", "den haag", "köln", "koeln", "cdmx", "ciudad de méxico", "praha",
    "københavn", "moskva", "nur-sultan", "port elizabeth", "ciudad de panamá", "makkah",
    "東京", "cluj",
}
_CITY_NOT_SPELLINGS = {"secunderabad", "south san francisco", "arlington", "cambridgeshire",
                       "navi mumbai"}
_CITY_SPELLING_OF: dict = {}


def _city_spelling_index() -> dict:
    if not _CITY_SPELLING_OF:
        import difflib
        import unicodedata

        def fold(x):
            return "".join(c for c in unicodedata.normalize("NFKD", x)
                           if not unicodedata.combining(c)).lower()

        keys = {str(k).lower() for k in CITY_ALIASES}
        cities = {c.lower() for cs in CITIES_BY_COUNTRY.values() for c in cs}
        for canonical, variants in CITY_ALIASES.items():
            k = str(canonical).lower()
            for v in variants:
                v = str(v).strip().lower()
                if v == k or v in keys or v in cities or "," in v or v in _CITY_NOT_SPELLINGS:
                    continue
                if v in _CITY_RENAMES or difflib.SequenceMatcher(None, fold(v), fold(k)).ratio() >= 0.6:
                    _CITY_SPELLING_OF.setdefault(v, k)
        _CITY_SPELLING_OF.setdefault("", "")  # built, even if empty
    return _CITY_SPELLING_OF


def city_spellings(city: str) -> list[str]:
    """Every spelling of a city, whichever spelling was asked for, the asked one first.

    CITY_ALIASES is keyed on the canonical name, so a plain .get() only worked when the
    caller already said "bengaluru". "bangalore" - what onboarding stores and most people
    type - matched only the rows spelled Bangalore: 456 of 728 India chip-design roles on
    13 Dec 2026 in the /v1 API, and none of NVIDIA's 121 "India, Bengaluru" roles. A
    spelling now behaves exactly like the canonical name; a neighbouring area stays itself."""
    key = (city or "").strip().lower()
    if not key:
        return []
    canonical = key if key in CITY_ALIASES else _city_spelling_index().get(key)
    group = [str(v).lower() for v in CITY_ALIASES.get(canonical, [])] if canonical else []
    return list(dict.fromkeys([key] + ([canonical] if canonical else []) + group))


def city_patterns(city: str) -> list[str]:
    """ILIKE patterns covering every spelling of one city card."""
    # The bare name too: callers match within the city's own country, which is what keeps
    # "Cambridge" (UK) off Cambridge, Massachusetts; the aliases add other spellings.
    return [f"%{v}%" for v in city_spellings(city)]


# ---------------------------------------------------------------------------
# EDUCATION
# ---------------------------------------------------------------------------
# Ordinal, so eligibility is "the role asks for no more than I hold". Mirrors
# dashboard.EDUCATION_LADDER, which stays the SQL-side authority; this adds the levels a
# person can actually *be at* (including "no degree" and "currently studying") plus the
# field-of-study tree the onboarding needs.
EDUCATION_LEVELS = [
    ("high_school", "High school / Secondary",
     "Never went to or finished college."),
    ("diploma", "Vocational / Diploma / Associate",
     "Polytechnic, ITI, associate degree, HND, foundation degree."),
    ("bachelors", "Bachelor's degree",
     "B.Tech / B.E. / B.Sc / BA / BBA / BCom / MBBS-equivalent undergraduate."),
    ("masters", "Master's degree",
     "M.Tech / M.Sc / MA / MBA / MS and equivalents."),
    ("phd", "Doctorate",
     "PhD, MD, JD and other terminal degrees."),
]

# Fields of study, one tree reused at every level - a "Mechanical Engineering" diploma and
# a "Mechanical Engineering" PhD name the same field, so duplicating the list per level
# would just be four copies to drift apart. `levels` narrows the ones that genuinely do
# not exist below a rung.
FIELDS_OF_STUDY = [
    ("engineering", "Engineering & Technology", [
        ("cs", "Computer Science & IT"),
        # BCA/MCA (Bachelor's/Master's of Computer Applications) is its own recognised
        # stream at Indian universities, run alongside - not underneath - a B.Tech/M.Tech
        # CS programme, and graduates from it don't read "Computer Science & IT" as their
        # degree. Reported directly: a software architect with an MCA opened this list at
        # the postgrad level and found nothing that named his degree, only "Engineering &
        # Technology" as the top-level bucket he'd had to guess into.
        ("comp_apps", "Computer Applications (BCA / MCA)"),
        ("ece", "Electronics & Communication"),
        ("ee", "Electrical Engineering"), ("mech", "Mechanical Engineering"),
        ("civil", "Civil Engineering"), ("chem_eng", "Chemical Engineering"),
        ("aero", "Aerospace Engineering"), ("biotech_eng", "Biotechnology & Biomedical"),
        ("industrial", "Industrial & Production"), ("mat_sci", "Materials & Metallurgy"),
        ("mining", "Mining & Petroleum"), ("marine", "Marine & Naval Architecture"),
        ("agri_eng", "Agricultural Engineering"), ("other_eng", "Other engineering"),
    ]),
    ("sciences", "Natural & Formal Sciences", [
        ("physics", "Physics"), ("chemistry", "Chemistry"), ("maths", "Mathematics"),
        ("statistics", "Statistics & Data Science"), ("biology", "Biology & Life Sciences"),
        ("earth", "Earth & Environmental Science"), ("geology", "Geology & Geophysics"),
        ("ocean_atmos", "Oceanography & Meteorology"), ("astronomy", "Astronomy & Astrophysics"),
        ("other_sci", "Other sciences"),
    ]),
    ("medicine", "Medicine & Health Sciences", [
        ("mbbs", "Medicine (MBBS / MD)"), ("dental", "Dentistry"),
        ("nursing", "Nursing & Midwifery"), ("pharmacy", "Pharmacy"),
        ("allied", "Allied Health & Therapy"), ("public_health", "Public Health"),
        ("veterinary", "Veterinary Science"), ("ayush", "Ayurveda / Homeopathy / AYUSH"),
    ]),
    ("agriculture", "Agriculture, Food & Natural Resources", [
        ("agronomy", "Agriculture & Agronomy"), ("horticulture", "Horticulture"),
        ("forestry", "Forestry & Wildlife"), ("fisheries", "Fisheries & Aquaculture"),
        ("animal_sci", "Animal & Dairy Science"), ("food_sci", "Food Science & Technology"),
        ("env_mgmt", "Environmental Management & Sustainability"),
    ]),
    ("business", "Business & Management", [
        ("management", "General Management / MBA"), ("finance", "Finance & Accounting"),
        ("marketing", "Marketing"), ("hr", "Human Resources"),
        ("operations", "Operations & Supply Chain"), ("economics", "Economics"),
        ("commerce", "Commerce"), ("entrepreneurship", "Entrepreneurship"),
        ("hospitality_mgmt", "Hotel & Hospitality Management"),
    ]),
    ("arts", "Arts, Design & Humanities", [
        ("design", "Design (Product / Graphic / Industrial)"),
        ("fine_arts", "Fine Arts"), ("architecture", "Architecture & Planning"),
        ("film_media", "Film, Media & Communication"),
        ("literature", "Literature & Languages"), ("history", "History & Archaeology"),
        ("philosophy", "Philosophy"), ("performing", "Performing Arts & Music"),
        ("fashion", "Fashion & Textile"),
    ]),
    ("social", "Social Sciences & Policy", [
        ("psychology", "Psychology"), ("sociology", "Sociology & Anthropology"),
        ("polsci", "Political Science & IR"), ("public_policy", "Public Policy & Administration"),
        ("social_work", "Social Work & Development"), ("criminology", "Criminology & Criminal Justice"),
        ("theology", "Theology & Religious Studies"), ("geography", "Geography & Urban Studies"),
    ]),
    ("law", "Law", [
        ("llb", "Law (LLB / JD)"), ("corporate_law", "Corporate & Commercial Law"),
        ("ip_law", "Intellectual Property Law"), ("criminal_law", "Criminal Law"),
        ("company_sec", "Company Secretaryship"),
    ]),
    ("education_fos", "Education", [
        ("bed", "Education (B.Ed / M.Ed)"), ("special_ed", "Special Education"),
        ("elementary_ed", "Elementary Education"), ("early_childhood", "Early Childhood Education"),
        ("sports_ed", "Sports Science & Physical Education"),
        ("library_sci", "Library & Information Science"), ("edtech_fos", "Educational Technology"),
    ]),
    ("vocational", "Vocational & Trades", [
        ("iti_electrical", "Electrical & Electronics trades"),
        ("iti_mech", "Mechanical & Fitter trades"),
        ("iti_auto", "Automotive trades"), ("iti_construction", "Construction, Plumbing & Welding trades"),
        ("tailoring_voc", "Tailoring, Jewellery & Crafts"), ("security_voc", "Security & Public Safety"),
        ("healthcare_voc", "Care Assistant & Health Support"), ("culinary", "Culinary Arts"),
        ("beauty", "Beauty & Wellness"), ("aviation_voc", "Aviation & Ground Handling"),
        ("maritime_voc", "Maritime & Seafaring"), ("other_voc", "Other vocational"),
    ]),
    ("other_fos", "Other / Not listed", []),
]


# ---------------------------------------------------------------------------
# EMPLOYMENT TYPE
# ---------------------------------------------------------------------------
# Three groups, offered in the order that matters to whoever is answering: a student is
# choosing among internships, a graduating student among new-grad programmes, and
# everybody else among full-time shapes. Nothing is mutually exclusive.
EMPLOYMENT_TYPES = [
    ("internship", "Internship", "student"),
    ("apprenticeship", "Apprenticeship", "student"),
    ("trainee", "Trainee / Articleship", "student"),
    ("new_grad_program", "New grad / Graduate programme", "grad"),
    ("campus_hire", "Campus placement", "grad"),
    ("full_time", "Full time", "pro"),
    ("part_time", "Part time", "pro"),
    ("contract", "Contract / Temporary", "pro"),
    ("permanent", "Permanent", "pro"),
    ("fellowship", "Fellowship / Residency", "pro"),
    ("postdoc", "Postdoc", "pro"),
    ("freelance", "Freelance / Consulting", "pro"),
    ("volunteer", "Volunteer", "pro"),
]

# Two choices, because there are two kinds of job to a seeker: one that needs you at an office
# (in office or hybrid, so you live or move near it) and one that does not. Saved answers in
# the older three-way vocabulary map onto these (feed_relax.WORK_MODE_IDS).
WORK_ARRANGEMENTS_UI = [
    ("remote", "Remote"), ("office", "In office or hybrid"),
]

# Skills offered at onboarding: a two-level tree, Area -> Skill, rendered by the same
# Cascade component the category/work-authorisation/location steps already use - a
# tester's "no skills related to mechanical engineering" was really two separate
# problems. The narrower one, four hardcoded arrays that were all programming, is fixed
# by having any coverage at all outside software. The broader one is that a flat wall of
# chips does not scale to real coverage: `SKILL_GROUPS` (13 areas, 167 skills) still left
# out HR, teaching, government, every trade, hospitality, and half of media, because
# there was nowhere for them to live that did not make the step longer than the roles it
# is trying to describe. A cascade - pick the area, then see only its skills - is what
# makes actually covering all fifteen top-level categories tractable in the same UI.
#
# `SKILL_AREAS` is 24 areas, ~470 skills. It does not mirror the category tree's 226 nodes
# one-for-one - skills are a flatter axis than career taxonomy, and a third level here
# would be drilling for its own sake - but every one of the 16 top-level categories has at
# least one area that speaks to it, several (engineering, business, media) have more than
# one, and the ones that had none before (people, education, public, trades, hospitality)
# now do.
#
# Keep the labels here in step with `suitability_scorer.SKILL_DICTIONARY` where you can: a
# skill offered here that the scorer has never heard of still contributes to matching as
# an ordinary TF-IDF term, just without the 3x "recognised skill" weight boost - not
# broken, just weaker than it could be. `skill_syncer.py` exists to close that gap over
# time from what real users actually type into "Other".
SKILL_AREAS = [
    ("programming", "Programming languages", [
        "Python", "JavaScript", "TypeScript", "C++", "C", "Java", "Go", "Rust",
        "Swift", "Kotlin", "C#", "Ruby", "PHP", "Scala", "R", "MATLAB", "Perl",
        "Dart", "Haskell", "Assembly",
    ]),
    ("data_ai", "Data & AI", [
        "SQL", "Pandas", "NumPy", "PyTorch", "TensorFlow", "Scikit-Learn", "Spark",
        "Hadoop", "Airflow", "Kafka", "LLM", "RAG", "Prompt engineering", "NLP",
        "Computer Vision", "Reinforcement learning", "Statistics", "A/B testing",
        "Power BI", "Tableau", "Looker", "dbt", "Snowflake", "BigQuery",
        "Data warehousing", "ETL pipelines", "MLOps", "Feature engineering",
    ]),
    ("web_cloud", "Web, cloud & DevOps", [
        "React", "Next.js", "Vue", "Angular", "Node.js", "Django", "Flask", "FastAPI",
        "Spring", "GraphQL", "REST API design", "Tailwind", "AWS", "Azure", "GCP",
        "Docker", "Kubernetes", "Terraform", "Ansible", "CI/CD", "Linux administration",
        "Jenkins", "Nginx", "Microservices",
    ]),
    ("cybersecurity", "Cybersecurity", [
        "Penetration testing", "Vulnerability assessment", "SIEM", "Incident response",
        "Threat hunting", "Application security", "Network security", "Cryptography",
        "Identity & access management", "SOC operations", "Malware analysis",
        "Security compliance (ISO 27001, SOC 2)", "Zero trust architecture",
        "Cloud security", "Red teaming",
        # A red-teaming analyst's own toolkit and adjacent disciplines - named directly
        # by a test user's feedback as missing, alongside the verification/RTL gap below.
        "Purple teaming", "Social engineering assessment", "OSINT",
        "Exploit development", "Reverse engineering", "CTF / wargames",
        "Metasploit / Cobalt Strike", "Burp Suite", "Nmap", "MITRE ATT&CK framework",
        "Physical security assessment", "Digital forensics", "GRC (governance, risk, compliance)",
    ]),
    ("mechanical", "Mechanical & manufacturing", [
        "SolidWorks", "AutoCAD", "CATIA", "Creo", "NX", "ANSYS", "Fusion 360",
        "GD&T", "FEA", "CFD", "Thermodynamics", "CNC machining", "Six Sigma",
        "Lean manufacturing", "Injection moulding", "Sheet metal design",
        "Tolerance stack-up", "Product lifecycle management (PLM)", "3D printing",
        "Reliability engineering",
        "HVAC design", "Fluid mechanics", "Machine design", "Vibration analysis",
        "DFM / DFA", "Robotics & mechatronics", "Powertrain design",
        "Hydraulics & pneumatics", "Mold flow analysis", "Root cause analysis (8D/5-Why)",
        "Manufacturing process planning", "Metrology & GD&T inspection",
    ]),
    ("electrical", "Electrical, electronics & semiconductor", [
        "Circuit design", "PCB design", "Altium", "KiCad", "VLSI", "Verilog",
        "VHDL", "Embedded C", "RTOS", "Arduino", "Raspberry Pi", "PLC / SCADA",
        "Power systems", "Signal processing", "RF design", "Motor control",
        "FPGA", "Battery management systems", "Analog circuit design",
        # Directly from a test user's own words - a hardware persona's skills were being
        # reduced to "C/C++", which surfaces plain SDE roles instead of the RTL/
        # verification/physical-design roles this vocabulary actually targets.
        "SystemVerilog", "UVM (Universal Verification Methodology)", "RTL design",
        "DFT (Design for Test)", "Static timing analysis (STA)",
        "Logic synthesis", "Physical design / place & route",
        "Formal verification", "Vivado", "Quartus", "ModelSim / QuestaSim",
        "Cadence Virtuoso", "Synopsys Design Compiler", "SPICE simulation",
        "CPU microarchitecture", "GPU architecture", "SoC design & integration",
        "Memory systems (DDR/HBM)", "JTAG / boundary scan", "Perl / TCL scripting",
        "AMS (analog mixed-signal) design", "Semiconductor process/device physics",
    ]),
    ("civil", "Civil & construction engineering", [
        "AutoCAD Civil 3D", "STAAD Pro", "ETABS", "Revit", "BIM", "Primavera",
        "Surveying", "Quantity estimation", "Structural analysis",
        "Geotechnical analysis", "Site supervision", "Construction scheduling",
        "Building codes & compliance", "Concrete design", "Land development",
    ]),
    ("geospatial", "Geospatial, GIS & surveying", [
        "ArcGIS", "ArcGIS Pro", "QGIS", "ArcPy", "PostGIS", "GDAL", "GeoServer",
        "Google Earth Engine", "ERDAS Imagine", "ENVI", "Global Mapper", "Pix4D",
        "Agisoft Metashape", "TerraScan", "LiDAR", "Photogrammetry",
        "Remote sensing", "Satellite image processing", "Spatial analysis", "Cartography",
        "Geodatabase design", "GNSS / GPS surveying", "Total station", "AutoCAD Map 3D",
        "OpenLayers", "Web mapping",
    ]),
    ("design", "Design", [
        "Figma", "Sketch", "Adobe XD", "Photoshop", "Illustrator", "After Effects",
        "Blender", "Prototyping", "Design systems", "User research", "Wireframing",
        "Interaction design", "Typography", "Brand identity design",
        "Industrial design", "3D modelling", "Accessibility design (WCAG)",
    ]),
    ("product_program", "Product & program management", [
        "Product roadmapping", "User story writing", "Agile / Scrum", "Kanban",
        "Jira", "Confluence", "Stakeholder management", "Go-to-market strategy",
        "A/B testing", "Product analytics", "Technical program management",
        "Risk management", "Cross-functional leadership", "PRDs / specs",
    ]),
    ("finance", "Finance & accounting", [
        "Financial modelling", "Valuation (DCF, comps)", "Advanced Excel",
        "Accounting (GAAP/IFRS)", "Audit", "Taxation", "Financial reporting",
        "Corporate finance", "Treasury management", "Risk management",
        "Equity research", "Fixed income", "Derivatives", "Bloomberg Terminal",
        "SAP FICO", "Investment analysis", "Actuarial modelling", "Underwriting",
    ]),
    ("consulting_strategy", "Business, consulting & strategy", [
        "Market research", "Competitive analysis", "Business case development",
        "Process improvement", "Change management", "Strategic planning",
        "Management consulting frameworks", "Data storytelling", "Client management",
        "Operating model design",
    ]),
    ("sales_marketing", "Sales & marketing", [
        "SEO", "SEM", "Google Ads", "Meta Ads", "LinkedIn Ads", "Content writing",
        "Copywriting", "Email marketing", "Social media strategy", "Google Analytics",
        "CRM (Salesforce, HubSpot)", "Brand strategy", "Cold outreach", "Lead generation",
        "Account-based marketing", "Marketing automation", "Sales negotiation",
        "Pipeline management", "Affiliate marketing", "Influencer marketing",
    ]),
    ("customer_ops", "Customer success & support", [
        "Customer onboarding", "Account management", "Churn reduction", "Zendesk",
        "Intercom", "Technical troubleshooting", "Escalation handling",
        "Customer health scoring", "Upselling & renewals", "Live chat support",
    ]),
    ("law", "Law & compliance", [
        "Legal research", "Contract drafting & review", "Due diligence",
        "Litigation support", "Corporate law", "Intellectual property",
        "Regulatory compliance", "Company secretarial practice", "Arbitration",
        "Employment law", "Privacy law (GDPR)", "Mergers & acquisitions",
        "Legal writing", "Case management",
        "Patent drafting & prosecution", "Trademark law", "Litigation & trial advocacy",
        "Real estate law", "Tax law", "Banking & finance law", "Competition/antitrust law",
        "International trade law", "Legal tech / e-discovery", "Paralegal support",
        "Court/tribunal procedure", "Contract negotiation",
    ]),
    ("healthcare", "Healthcare & life sciences", [
        "Clinical research", "Patient care", "Pharmacovigilance", "Regulatory affairs",
        "GMP", "Good Clinical Practice (GCP)", "Molecular biology", "Cell culture", "Bioinformatics",
        "Medical coding (ICD-10/CPT)", "Clinical trials management", "Lab techniques",
        "Nursing care", "Electronic health records (EHR)", "Medical writing",
        "Biostatistics", "Public health surveillance", "Veterinary medicine",
        "Diagnostic imaging (radiology)", "Surgical assistance", "Anesthesiology",
        "Critical/ICU care", "Emergency medicine", "Telemedicine", "Physiotherapy",
        "Medical device development", "Drug discovery", "Genomics & NGS analysis",
        "Hospital administration", "Health informatics", "Epidemiology",
    ]),
    ("hr_people", "HR & people operations", [
        "Talent acquisition", "Technical recruiting", "Campus recruiting",
        "Employee relations", "Compensation & benefits design", "HRIS (Workday, SAP)",
        "Performance management", "Learning & development", "Onboarding programme design",
        "DEI programme management", "HR policy & compliance", "Employer branding",
        "Workforce planning", "Conflict resolution",
    ]),
    ("education_training", "Education & training", [
        "Curriculum design", "Lesson planning", "Classroom management",
        "Instructional design", "Learning management systems (LMS)",
        "Assessment design", "Special education", "Academic advising",
        "e-Learning content development", "Tutoring", "Higher-ed administration",
        "Educational research",
    ]),
    ("public_policy", "Public policy & government", [
        "Policy analysis", "Legislative research", "Stakeholder engagement",
        "Grant writing", "Public administration", "Program evaluation",
        "Diplomacy & foreign affairs", "Urban planning", "Public budgeting",
        "Community outreach", "Regulatory affairs (government)", "Advocacy",
    ]),
    ("agri_environment", "Agriculture, environment & natural resources", [
        "Crop management", "Agronomy", "Soil testing", "Irrigation systems", "Pest management",
        "Livestock care", "Milking operations", "Greenhouse operations", "Tractor operation",
        "Precision agriculture", "Aquaculture", "Forestry management", "Chainsaw operation",
        "Wildlife surveys", "Habitat restoration", "Ecological surveying", "Environmental impact assessment",
        "Environmental sampling", "Environmental permitting", "Groundwater monitoring", "Site remediation",
        "Hazardous waste management", "Wastewater treatment", "Water quality testing", "Recycling operations",
        "ESG reporting", "Carbon accounting", "GHG inventory", "Life cycle assessment", "Energy auditing",
        "Mine planning", "Blasting", "Core logging", "Mineral exploration", "Well completions",
        "Drilling operations", "Reservoir simulation", "Pipeline integrity",
    ]),
    ("trades_electrical_mech", "Electrical & mechanical trades", [
        "Electrical wiring & installation", "Electrical licensing (journeyman)",
        "HVAC installation & repair", "Refrigeration systems", "Plumbing",
        "Automotive repair", "Diesel engine repair", "Welding (MIG/TIG/Arc)",
        "Machinery maintenance", "Solar panel installation", "Elevator maintenance",
    ]),
    ("trades_construction", "Construction & field trades", [
        "Carpentry", "Masonry", "Heavy equipment operation", "Blueprint reading",
        "Scaffolding", "Painting & finishing", "Site safety (OSHA)", "Roofing",
        "Concrete work", "Rigging & crane operation",
    ]),
    ("driving_logistics_trade", "Driving, security & field services", [
        "Commercial driver's license (CDL)", "Route planning", "Fleet maintenance",
        "Forklift operation", "Warehouse management systems (WMS)",
        "Security guard licensing", "CCTV monitoring", "Loss prevention",
        "First aid / CPR certification", "Cleaning & janitorial operations",
        "Landscaping & groundskeeping equipment",
    ]),
    ("hospitality_travel", "Hospitality, travel & retail", [
        "Front desk & guest services", "Property management systems (Opera, PMS)",
        "Food & beverage service", "Culinary skills", "Menu planning",
        "Event planning & coordination", "Travel booking (GDS/Amadeus/Sabre)",
        "Tour operations", "Retail merchandising", "Point of sale (POS) systems",
        "Housekeeping operations", "Bartending",
    ]),
    ("care_community", "Childcare, community & public safety", [
        "Childcare", "Early childhood education", "Safeguarding", "Child development",
        "Youth work", "Case management", "Crisis intervention", "Motivational interviewing",
        "Volunteer coordination", "Housing support", "Disability support", "Positive behaviour support",
        "Firefighting", "Emergency management", "Emergency dispatch", "Search and rescue",
        "Crime prevention", "Report writing", "Pastoral care", "Cataloguing", "Archival processing",
        "Collections management",
    ]),
    ("performing_crafts", "Performing arts, languages & crafts", [
        "Acting", "Choreography", "Ballet", "Singing", "Music performance", "Music theory",
        "Stage management", "Stage lighting", "Live sound", "Costume design", "Set construction",
        "Translation", "Simultaneous interpreting", "Consecutive interpreting", "Sign language interpreting",
        "Subtitling", "Transcription", "Localisation", "Sewing", "Pattern cutting", "Upholstery",
        "Jewellery making", "Watch repair", "Leatherwork", "Ceramics", "Woodworking",
        "Hair styling", "Hair colouring", "Barbering", "Make-up artistry", "Nail technology",
        "Massage therapy", "Skincare treatments", "Dog grooming",
    ]),
    ("media_creative", "Media, film & journalism", [
        "Photography", "Videography", "Video editing", "Premiere Pro",
        "DaVinci Resolve", "Illustration", "Animation", "2D/3D animation",
        "Audio production & mixing", "Scriptwriting", "Journalism & reporting",
        "Investigative research", "Broadcast production", "Podcast production",
        "Cinematography", "Color grading",
    ]),
    ("gaming_sports", "Gaming & sports", [
        "Game design", "Unity", "Unreal Engine", "Game level design",
        "Gameplay programming", "Esports operations", "Sports coaching",
        "Sports performance analysis", "Athletic training", "Sports broadcasting",
    ]),
    ("ways_of_working", "Ways of working", [
        "Communication", "Project management", "Stakeholder management",
        "Public speaking", "Problem solving", "Mentoring", "Technical writing",
        "Cross-cultural collaboration", "Time management", "Negotiation",
    ]),
]

# Skills the market advertises that this hand-written list does not name yet. Grown offline by
# scripts/maintenance/build_skill_catalogue.py from recurring phrases in ingested job
# descriptions (skill_syncer.note_description mines them during a scrape), reviewed, and
# committed as skill_catalogue.json: {"<area id>": ["Skill", ...]}. Read once at import, so
# serving it costs nothing per request, and appended after the hand-written skills so they
# keep their order. A name already offered, in any spelling, is never added twice.
def _skill_norm(s: str) -> str:
    return re.sub(r"[^a-z0-9+#]", "", (s or "").lower())


def _load_skill_catalogue(areas):
    import json as _json
    import os as _os
    path = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "skill_catalogue.json")
    try:
        with open(path, encoding="utf-8") as fh:
            extra = _json.load(fh)
    except (OSError, ValueError):
        return areas
    if not isinstance(extra, dict):
        return areas
    have = {_skill_norm(s) for _a, _l, items in areas for s in items}
    out = []
    for aid, label, items in areas:
        add = []
        for s in extra.get(aid) or []:
            k = _skill_norm(s)
            if isinstance(s, str) and 2 <= len(s) <= 40 and k and k not in have:
                have.add(k)
                add.append(s.strip())
        out.append((aid, label, list(items) + add))
    return out


SKILL_AREAS = _load_skill_catalogue(SKILL_AREAS)

# The spelling a person would write for a skill the way a résumé reader or a dictionary
# lowercases it. Keyed by _skill_norm. Only needed where the normalised label is not
# enough: aliases, and acronyms that title-casing would mangle.
SKILL_ALIASES = {
    "cpp": "C++", "golang": "Go", "postgres": "PostgreSQL", "postgresql": "PostgreSQL",
    "mongodb": "MongoDB", "redis": "Redis", "git": "Git", "restapi": "REST API design",
    "huggingface": "Hugging Face", "opencv": "OpenCV", "tensorrt": "TensorRT",
    "langchain": "LangChain", "onnx": "ONNX", "jax": "JAX", "cuda": "CUDA", "kpis": "KPIs",
    "gotomarket": "Go-to-market", "powerbi": "Power BI", "scikitlearn": "Scikit-Learn",
    "nodejs": "Node.js", "reactjs": "React", "javascript": "JavaScript",
    "typescript": "TypeScript",
}
_SKILL_ACRONYMS = {"sql", "nlp", "llm", "rag", "plc", "scada", "crm", "seo", "sem", "iot",
                   "cad", "ui", "ux", "hft", "vlsi", "fpga", "hdl", "api", "aws", "gcp",
                   "erp", "hr", "qa", "etl", "ci", "cd", "sap", "gmp", "ehr", "ml", "ai"}


def skill_label(raw: str) -> str:
    """The skill as the onboarding list spells it ("java" -> "Java", "node.js" -> "Node.js").

    The résumé reader and a saved profile both carry whatever case they were typed in; the
    picker matches by exact text, so "java" sat beside a "Java" that stayed unticked. A name
    the list knows maps to the list's own spelling; an unknown one is tidied (spacing, case)
    rather than rejected, because a typed skill is still the person's answer."""
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return ""
    k = _skill_norm(s)
    for _aid, _label, items in SKILL_AREAS:
        for item in items:
            if _skill_norm(item) == k:
                return item
    if k in SKILL_ALIASES:
        return SKILL_ALIASES[k]
    words = [w.upper() if w.lower() in _SKILL_ACRONYMS else (w if w != w.lower() else w.capitalize())
             for w in s.split(" ")]
    return " ".join(words)


# Which skill area's branch to open first in the cascade, keyed by a category path or
# path prefix - checked longest-prefix-first, same discipline as taxonomy matching
# elsewhere in this file. Falls back to nothing pre-opened (every area collapsed) rather
# than guessing, which is the honest behaviour for a category with no obvious skill match.
SKILL_AREA_FOR_CATEGORY = {
    "engineering/software": "programming",
    "engineering/infra": "web_cloud",
    "engineering/security": "cybersecurity",
    "engineering/hardware": "electrical",
    "engineering/core_eng/mechanical": "mechanical",
    "engineering/core_eng/civil": "civil",
    "engineering/core_eng/geospatial": "geospatial",
    "engineering/core_eng": "mechanical",
    "engineering/it_support": "web_cloud",
    "engineering": "programming",
    "data_ai": "data_ai",
    "design": "design",
    "product": "product_program",
    "finance": "finance",
    "business/sales": "sales_marketing",
    "business/marketing": "sales_marketing",
    "business/customer": "customer_ops",
    "business/consulting": "consulting_strategy",
    "business/bd_strategy": "consulting_strategy",
    "business": "consulting_strategy",
    "operations/supply_chain": "driving_logistics_trade",
    "operations/manufacturing": "mechanical",
    "operations/maritime_aviation": "driving_logistics_trade",
    "operations": "consulting_strategy",
    "legal": "law",
    "healthcare": "healthcare",
    "people": "hr_people",
    "education": "education_training",
    "education/childcare": "care_community",
    "education/library": "care_community",
    "public": "public_policy",
    "public/community": "care_community",
    "public/emergency_services": "care_community",
    "public/faith": "care_community",
    "environment": "agri_environment",
    "trades/electrical_trade": "trades_electrical_mech",
    "trades/mech_trade": "trades_electrical_mech",
    "trades/auto_trade": "trades_electrical_mech",
    "trades/construction": "trades_construction",
    "trades/driving": "driving_logistics_trade",
    "trades/security_services": "driving_logistics_trade",
    "trades/cleaning": "driving_logistics_trade",
    "trades/landscaping": "driving_logistics_trade",
    "trades/crafts": "performing_crafts",
    "trades": "trades_electrical_mech",
    "hospitality/beauty_wellness": "performing_crafts",
    "hospitality": "hospitality_travel",
    "media/gaming": "gaming_sports",
    "media/sports": "gaming_sports",
    "media/performing": "performing_crafts",
    "media/language": "performing_crafts",
    "media": "media_creative",
}

# What `jobs.employment_type` may contain, and how to detect it. This lives here rather
# than inside the tagger because the onboarding offers these as choices and the feed
# filters on them: three copies of one vocabulary is how a chip ends up offering a value
# the classifier cannot produce, which reads to the user as "there are no part-time jobs".
#
# The tagger previously knew only internship / contract / full-time - so "Part time",
# "Apprenticeship", "Fellowship" and "Postdoc" were all offered and all matched nothing.
#
# Order is precedence, first match wins; the most specific forms come first.
EMPLOYMENT_TYPE_PATTERNS = [
    # The same rungs as titled in German, French, Spanish, Portuguese, Italian and Polish. A
    # title in another language named its engagement and the classifier read nothing (251
    # "Praktikum ..." rows were internships only because a description said so; 259
    # "Duales Studium" ones apprenticeships), so a title-only repair would have demoted them.
    ("internship", r"\bintern(ship)?s?\b|\bco[\s-]?op\b|\bsummer (analyst|associate)\b"
                   r"|\b(?:praktikum|praktikant(?:in)?|werkstudent(?:in)?|stagiaire|estagi[a\u00e1]ri[oa]|"
                   r"est[a\u00e1]gio|becari[oa]|pasante|stagista|tirocin\w+|sta[z\u017c]ysta|praktykant(?:ka)?)\b"
                   r"|^\s*\[?stage\]?\b(?!\s+(?:manager|hand|crew|technician|director|designer|lighting|\d|i{1,3}\b|iv\b|v\b))"
                   r"|\bstage\s+(?:de|en|d['\u2019]|\()|\bstage\s*[-\u2013:/]"),
    ("apprenticeship", r"\bapprentice(ship)?s?\b|\bausbildung\b|\bearn while you learn\b"
                       r"|\b(?:azubi|auszubildende[rn]?|duales?\s+studium|dual\s+student|alternan(?:ce|t|te)|"
                       r"apprenti(?:e|s|ssage)?|contrat\s+d.apprentissage|contrat\s+de\s+professionnalisation|"
                       r"lehrling|aprendiz|learnership)\b"),
    ("trainee", r"\btrainee\b|\barticleship\b|\barticled clerk\b|\bgraduate trainee\b"),
    ("postdoc", r"\bpost[\s-]?doc(toral)?\b"),
    ("fellowship", r"\bfellowship\b|\bresidency\b|\bfellow programme?\b"),
    ("volunteer", r"\bvolunteer\b|\bpro bono\b|\bunpaid\b"),
    ("part_time", r"\bprn\b|^\s*per[\s-]diem\b|\bpart[\s-]?time\b|\bpart time\b|\bteilzeit\b|\btiempo parcial\b|\btemps\s+partiel\b|"
                  r"\bmi-temps\b|\btempo\s+parcial\b|"
                  r"\b(20|24|25|30)\s*(hours|hrs)\s*(a|per)\s*week\b"),
    ("freelance", r"\bfreelance\b|\bfreelancer\b|\bindependent contractor\b|\b1099\b"),
    ("contract", r"\bcontract\b|\bcontractor\b|\bfixed[\s-]term\b|\btemporary\b|\bbefristet\b|"
                 r"\bzeitvertrag\b|\bcdd\b|\bdur[e\u00e9]e\s+d[e\u00e9]termin[e\u00e9]e\b|\bcontrato\s+temporal\b|"
                 r"\btempo\s+determinado\b|\binterim\b|"
                 r"\btemp\b|\bsecondment\b|\bc2h\b|\bcontract to hire\b"),
    ("permanent", r"\bpermanent\b|\bregular full[\s-]?time\b|\bunbefristet\b|\bcdi\b|"
                  r"\bdur[e\u00e9]e\s+ind[e\u00e9]termin[e\u00e9]e\b|\bcontrato\s+indefinido\b"),
    ("full_time", r"\bfull[\s-]?time\b|\bvollzeit\b|\btiempo completo\b"),
]
_EMP_COMPILED = [(v, re.compile(p, re.I)) for v, p in EMPLOYMENT_TYPE_PATTERNS]

# "volunteer" collides with an extremely common HR benefits term ("paid Volunteer Time
# Off", "employees are encouraged to volunteer in the community") that says nothing about
# the posting's own engagement shape. Trusting it from the description made real full-time
# Boeing postings classify as volunteer roles off a benefits blurb. Only the title is
# specific enough to mean the job itself is voluntary.
# "fellowship" and "postdoc" are title-only for the same reason: the description words are
# "residency" (a work-authorisation phrase), "fellowship" (a benefits or tuition line) and
# "postdoc experience preferred", none of which make the job itself a fellowship. Measured
# 2026-10-13 on live rows: 4,550 of 4,730 fellowship and 459 of 745 postdoc rows had no such
# word in the title (a BIM coordinator, a CNA, a Boeing technician), and 2,684 of 2,771
# volunteer rows (#183).
_TITLE_ONLY_EMP_TYPES = {"volunteer", "fellowship", "postdoc"}
_STUDENT_EMP_TYPES = {"internship", "apprenticeship", "trainee", "new_grad_program",
                      "campus_hire"}

# Rows written before this vocabulary existed spell it with a hyphen, and there are tens
# of thousands of them. A filter has to reach both spellings or it silently loses the
# entire pre-existing catalogue the day the ids change.
EMPLOYMENT_TYPE_ALIASES = {
    "full_time": ["full_time", "full-time", "fulltime"],
    "part_time": ["part_time", "part-time", "parttime"],
    "new_grad_program": ["new_grad_program", "full_time", "full-time"],
    "campus_hire": ["campus_hire", "full_time", "full-time"],
}


def employment_type_values(chosen) -> list[str]:
    """Every DB spelling covered by the chosen employment-type ids."""
    out = []
    for c in (chosen or []):
        for v in EMPLOYMENT_TYPE_ALIASES.get(c, [c]):
            if v not in out:
                out.append(v)
    return out


def classify_employment_type(text: str, title: str = "", entry_level: bool = True) -> str:
    """The posting's engagement shape, defaulting to full_time when it says nothing.

    Full time is the honest default here, unlike everywhere else in this codebase where an
    absent signal returns "unspecified": a job posting that does not qualify itself IS a
    full-time role, and treating the majority of the index as unknown would make the
    filter useless in the other direction.

    The title is checked alone first, same precedent as role_type/EXP_LEVELS ("an explicit
    level in the title beats a YOE phrase"). A real "Senior Systems Engineer" description
    routinely says "employees can take paid volunteer time off" or similar EEO/benefits
    boilerplate - scanning the whole blob flipped real full-time senior roles (Boeing) to
    employment_type=volunteer on that one word. The description still decides when the
    title names nothing, which is the case this fallback exists for.

    entry_level=False (the caller's seniority says the role is not an internship or new-grad
    opening) stops a description from making it a student engagement. Descriptions mention
    interns constantly ("you will mentor our interns", a LinkedIn page's similar-jobs list),
    and first-match-wins put "internship" ahead of "full-time": 25,647 live mid, senior and
    principal roles (Datadog, Mastercard, Microsoft) were typed as internships.
    """
    # "Director, Internship Programs" is a full-time job running an internship
    # programme; neither its title nor its description (which will talk about interns
    # at length) makes it an internship.
    staff = staffs_entry_programme(title)
    for value, pat in _EMP_COMPILED:
        if staff and value in _STUDENT_EMP_TYPES:
            continue
        if pat.search(title or ""):
            return value
    t = text or ""
    # A labelled field ("Employment Type: Part-time", "Type of contract: Fixed-Term") is the
    # posting stating its own shape, and beats any phrase scan of the prose around it.
    labelled = _labelled_engagement(t)
    if labelled and not ((staff or not entry_level) and labelled in _STUDENT_EMP_TYPES):
        return labelled
    for value, pat in _EMP_COMPILED:
        if value in _TITLE_ONLY_EMP_TYPES or ((staff or not entry_level) and value in _STUDENT_EMP_TYPES):
            continue
        # The adult-engagement words are everywhere in a posting's boilerplate ("federal
        # contractor", "contracts", "part-time employees are eligible", "permanent resident"),
        # so the description may only claim them through a phrase that is about THIS job.
        strict = _STRICT_DESC_EMP.get(value)
        if strict is not None:
            if strict(t):
                return value
            continue
        if pat.search(t):
            return value
    return "full_time"


# Description-side evidence for the engagement types whose bare word is boilerplate. Measured
# 2026-10-13 by reading the pages behind 38 of 60 sampled "contract" rows with no such word in
# the title: the match was a federal-contractor EEO line, "care contracts", "Contract type:
# Permanent", or a search-filter widget ("Type of contract: All"). 77,887 of 83,476 live
# contract rows had no title support. #183.
_EMP_LABEL = re.compile(
    r"\b(?:employment|job|position|worker|contract)\s+type|\btype\s+of\s+(?:contract|employment)"
    r"|\bworking\s+pattern|\btime\s+type|\bemployment\s+(?:status|category)|\bwork\s+schedule"
    r"|\bcontract\s+length\s*/?\s*type|\bemployment\s*:"
    # "Schedule: Part time (20 hours)", "Shifts Available: Part-Time Night Shift"
    r"|\bschedule(?=\s*:)|\bshift\s+details(?=\s*:)|\bshifts?\s+available(?=\s*:)", re.I)
_EMP_VALUES = [
    ("internship", re.compile(r"^(?:intern(?:ship)?|co[\s-]?op|placement|stage)\b", re.I)),
    ("apprenticeship", re.compile(r"^apprentice", re.I)),
    ("freelance", re.compile(r"^(?:freelance|independent\s+contractor|1099)", re.I)),
    ("part_time", re.compile(r"^part[\s-]?time\b", re.I)),
    ("contract", re.compile(r"^(?:fixed[\s-]?term|temporary|temp\b|contract(?:or)?\b|casual|seasonal|secondment)", re.I)),
    ("permanent", re.compile(r"^(?:permanent|regular)\b", re.I)),
    ("full_time", re.compile(r"^full[\s-]?time\b", re.I)),
]


def _labelled_engagement(text: str) -> str:
    """The engagement a posting states in a labelled field, or "" (e.g. "Contract type:
    Permanent", "Working pattern: Part-time", "Type of contract ASSYSTEM: Fixed-Term")."""
    nhs = re.search(r"\bcontract\s+(permanent|fixed[\s-]?term|temporary|bank)\s+working\s+pattern", text, re.I)
    if nhs:
        return "permanent" if nhs.group(1).lower() == "permanent" else "contract"
    for m in _EMP_LABEL.finditer(text):
        tail = text[m.end():m.end() + 60].lstrip(" \t:-|\u2013")
        for value, pat in _EMP_VALUES:
            if pat.match(tail):
                return value
        # "Type of contract ASSYSTEM: Fixed-Term Contract": one company token before the value.
        if ":" in tail[:30]:
            tail = tail.split(":", 1)[1].lstrip()
            for value, pat in _EMP_VALUES:
                if pat.match(tail):
                    return value
        # "Contract Permanent Working pattern Full-time": the label word itself leads.
        lead = re.match(r"^contract\s+(permanent|fixed|temporary)", text[m.start():m.start() + 40], re.I)
        if lead:
            return "permanent" if lead.group(1).lower() == "permanent" else "contract"
    return ""


_FULL_OR_PART = re.compile(r"full[\s-]?time\s*(?:and|or|/|&|,)\s*part[\s-]?time|part[\s-]?time\s*(?:and|or|/|&|,)\s*full[\s-]?time", re.I)
_STRICT_CONTRACT = re.compile(
    r"\b(?:fixed[\s-]?term|temporary|temp)\s+(?:contract|position|role|assignment|basis|employment|appointment|post|cover)\b"
    r"|\bcontract\s+(?:position|role|assignment|to\s+hire|duration|period|basis|opportunity|length|for\s+\d)"
    r"|\bcontract\b[,:;\s-]+(?:of\s+)?\d+[\s-]*(?:months?|weeks?|years?)"
    r"|\b\d+[\s-]*(?:months?|weeks?|years?)\s+(?:fixed[\s-]?term\s+)?contract\b"
    r"|\b(?:maternity|parental|sickness)\s+(?:leave\s+)?cover\b"
    r"|\bthis\s+is\s+a\s+(?:temporary|contract|fixed[\s-]?term)\b|\bc2h\b|\bsecondment\b", re.I)
_STRICT_PART_TIME = re.compile(
    r"\bthis\s+is\s+a\s+part[\s-]?time\b|\bpart[\s-]?time\s+(?:position|role|basis|hours|opportunity|job|only)\b"
    r"|\b(?:20|24|25|30)\s*(?:hours|hrs)\s*(?:a|per|/)\s*week\b|\bteilzeit\b|\btiempo\s+parcial\b", re.I)
_STRICT_PERMANENT = re.compile(
    r"\bpermanent\s+(?:position|role|contract|employment|basis|post|vacancy)\b|\bregular\s+full[\s-]?time\b", re.I)
_STRICT_FREELANCE = re.compile(
    r"\bfreelance(?:r)?\s+(?:position|role|basis|contract|opportunity|assignment)\b"
    r"|\bindependent\s+contractor\s+(?:position|role|basis|agreement|opportunity)\b"
    r"|\b1099\s+(?:position|contractor|role|basis|employee)\b|\bthis\s+is\s+a\s+(?:freelance|1099)\b", re.I)


def _strict_part_time(t: str) -> bool:
    for m in _STRICT_PART_TIME.finditer(t):
        # "full-time and part-time employees" describes who gets the benefits, not this role.
        if not _FULL_OR_PART.search(t[max(0, m.start() - 24):m.end() + 24]):
            return True
    return False


_STRICT_DESC_EMP = {
    "contract": lambda t: bool(_STRICT_CONTRACT.search(t)),
    "part_time": _strict_part_time,
    "permanent": lambda t: bool(_STRICT_PERMANENT.search(t)),
    "freelance": lambda t: bool(_STRICT_FREELANCE.search(t)),
}


def demo() -> None:
    """Self-check: the disambiguation traps this taxonomy exists to survive."""
    cases = [
        ("Senior Backend Engineer", "engineering/software/backend"),
        ("Solution Architect", "engineering/software"),
        ("Security Guard", "trades/security_services"),
        ("Security Engineer", "engineering/security/secarch"),
        ("Customer Support Associate", "business/customer/support"),
        ("IT Support Engineer", "engineering/it_support"),
        ("Staff Nurse - ICU", "healthcare/nursing"),
        ("Consultant Gynaecologist", "healthcare/physician/obgyn"),
        ("PGT Physics Teacher", "education/school_teaching"),
        ("Gameplay Programmer", "media/gaming/game_eng"),
        ("Able Seaman", "operations/maritime_aviation/seafarer"),
        ("Air Freight Coordinator", "operations/supply_chain/freight"),
        ("Investment Banking Analyst", "finance/ib"),
        ("Patent Attorney", "legal/counsel/ip"),
        ("Motion Graphics Designer", "design/motion_video"),
    ]
    for title, expected in cases:
        got = classify_category(title)
        assert got == expected, f"{title!r}: expected {expected}, got {got!r}"

    # Seniority across the three ladders employers actually use.
    assert classify_seniority("Summer Analyst")[1] == "internship"
    assert classify_seniority("Vice President, Equity Derivatives")[1] == "lead_exec"
    assert classify_seniority("Engineering Manager")[2] == "manager"
    assert classify_seniority("Staff Software Engineer")[2] == "ic"
    assert classify_seniority("Graduate Engineer Trainee")[1] == "new_grad"

    # Parent roles stay reachable from a child pick and rank below exact matches.
    assert category_affinity("engineering/software/backend", ["engineering"]) == 1.0
    assert category_affinity("engineering/software", ["engineering/software/backend"]) == 0.55
    assert category_affinity("engineering/software/frontend",
                             ["engineering/software/backend"]) == 0.25
    assert category_affinity("healthcare/nursing", ["engineering"]) == 0.0

    assert is_campus_url("https://higher.gs.com/campus/roles/123")
    assert is_campus_url("https://www.jpmorgan.com/careers/students-and-graduates")
    assert not is_campus_url("https://boards.greenhouse.io/acme/jobs/9")

    assert extract_grad_batches("Class of 2026 hires, batch 2027 also welcome") == [2026, 2027]
    assert classify_org_type("Founding Engineer") == "startup"
    assert classify_org_type("Software Engineer", target_role_count=400) == "mnc"
    print("taxonomy self-check ok - "
          f"{len(CATEGORY_INDEX)} categories, {len(_KW_INDEX)} phrases")


if __name__ == "__main__":
    demo()


# The broad "fields" an older onboarding (and the résumé parser) stored instead of categories:
# "Sales", "Healthcare", "Creative". Without a category the feed had no field to rank by, so a
# sales profile got whatever was most numerous (engineering). Each maps to category subtrees.
FIELD_LABEL_CATEGORIES = {
    "software": ["engineering/software"], "engineering": ["engineering"], "tech": ["engineering/software"],
    "hardware": ["engineering/hardware"], "data": ["data_ai/data"], "ai": ["data_ai/ai_ml"],
    "ai/ml": ["data_ai/ai_ml"], "machine learning": ["data_ai/ai_ml"], "data science": ["data_ai"],
    "research": ["data_ai/research"], "product": ["product"], "design": ["design"],
    "ux": ["design/product_design"], "creative": ["design", "media"], "art": ["design"],
    "photography": ["design/photography"], "video": ["design/motion_video"], "film": ["media/film_tv"],
    "media": ["media"], "entertainment": ["media"], "gaming": ["media/gaming"], "music": ["design/audio", "media"],
    "journalism": ["media/journalism"], "writing": ["design/writing"], "content": ["design/writing", "business/marketing/seo_content"],
    "social media": ["business/marketing/social"], "marketing": ["business/marketing"], "sales": ["business/sales"],
    "business": ["business"], "business development": ["business/bd_strategy", "business/sales"],
    "consulting": ["business/consulting"], "customer success": ["business/customer"], "support": ["business/customer/support"],
    "finance": ["finance"], "accounting": ["finance/accounting"], "banking": ["finance"], "investment": ["finance/am"],
    "insurance": ["finance/insurance"], "legal": ["legal"], "law": ["legal"], "hr": ["people"], "people": ["people"],
    "recruiting": ["people/recruiting"], "operations": ["operations"], "supply chain": ["operations/supply_chain"],
    "manufacturing": ["operations/manufacturing"], "healthcare": ["healthcare"], "health": ["healthcare"],
    "medical": ["healthcare/physician", "healthcare"], "medicine": ["healthcare/physician"], "doctor": ["healthcare/physician"],
    "nursing": ["healthcare/nursing"], "pharma": ["healthcare/pharma"], "pharmacy": ["healthcare/pharma"],
    "biotech": ["healthcare/biotech"], "life sciences": ["healthcare/biotech", "healthcare/pharma"],
    "sciences": ["healthcare/biotech", "data_ai/research"], "allied health": ["healthcare/allied_health"],
    "veterinary": ["healthcare/veterinary"], "public health": ["healthcare/public_health"],
    "hospitality": ["hospitality"], "hotel": ["hospitality/hotel_ops"], "hotels": ["hospitality/hotel_ops"],
    "culinary": ["hospitality/fnb"], "food": ["hospitality/fnb"], "travel": ["hospitality/travel"],
    "retail": ["hospitality/retail_ops", "business/sales/retail_sales"], "beauty": ["hospitality/beauty_wellness"],
    "education": ["education"], "teaching": ["education/school_teaching"], "government": ["public"],
    "public sector": ["public"], "nonprofit": ["public/development"], "trades": ["trades"],
    "construction": ["trades/construction"], "logistics": ["operations/supply_chain"],
    "agriculture": ["environment/farming"], "farming": ["environment/farming"], "environment": ["environment"],
    "sustainability": ["environment/sustainability"], "climate": ["environment/sustainability", "environment/env_science"],
    "forestry": ["environment/forestry_fishing"], "fishing": ["environment/forestry_fishing"],
    "conservation": ["environment/conservation"], "mining": ["environment/mining"],
    "oil and gas": ["environment/oil_gas"], "oil & gas": ["environment/oil_gas"], "water": ["environment/water_waste"],
    "waste": ["environment/water_waste"], "energy": ["environment/oil_gas", "engineering/core_eng/energy", "trades/electrical_trade"],
    "childcare": ["education/childcare"], "libraries": ["education/library"], "museums": ["education/library"],
    "police": ["public/emergency_services"], "fire": ["public/emergency_services"], "emergency services": ["public/emergency_services"],
    "social work": ["healthcare/allied_health/social_work", "public/community"], "charity": ["public/development", "public/community"],
    "local government": ["public/local_gov"], "religion": ["public/faith"], "theatre": ["media/performing"],
    "performing arts": ["media/performing"], "dance": ["media/performing"], "translation": ["media/language"],
    "languages": ["media/language"], "fitness": ["hospitality/beauty_wellness/fitness"], "sports": ["media/sports"],
    "security": ["trades/security_services", "engineering/security"], "cleaning": ["trades/cleaning"],
    "driving": ["trades/driving"], "automotive": ["trades/auto_trade", "engineering/core_eng/automotive"],
    "aviation": ["operations/maritime_aviation"], "maritime": ["operations/maritime_aviation"],
    "real estate": ["operations/facilities", "business/sales/real_estate_sales"], "casino": ["hospitality/casino"],
    "fashion": ["design/industrial_design/fashion", "trades/crafts"], "jewellery": ["trades/crafts"],
    "management": ["business/leadership"], "admin": ["operations/admin"], "administration": ["operations/admin"],
}


def categories_for_fields(fields) -> list:
    """Category paths for broad field labels; unknown labels fall back to a category whose
    name is that label ("Sales" -> business/sales, "Film, TV & Broadcast" -> media/film_tv)."""
    out = []
    for f in fields or []:
        key = _fold(str(f)).strip().replace("&", "and")
        key = " ".join(key.split())
        paths = FIELD_LABEL_CATEGORIES.get(key) or FIELD_LABEL_CATEGORIES.get(key.replace(" and ", " & "))
        if not paths:
            exact = [p for p, n in CATEGORY_INDEX.items()
                     if _fold(n["name"]).replace("&", "and") == key or _fold(n["name"]) == key]
            if not exact:
                exact = sorted((p for p, n in CATEGORY_INDEX.items()
                                if key and (key in _fold(n["name"]).split(" & ") or key in n["kw"])),
                               key=lambda p: p.count("/"))[:1]
            paths = exact
        out.extend(p for p in paths if p in CATEGORY_INDEX and p not in out)
    return out
