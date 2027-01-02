"""A synthetic corpus of job-posting descriptions, shaped like production, for storage benchmarks.

Why this exists. How well Postgres stores posting texts and their edit history (TOAST compression,
`jd_texts` deltas, the write-ahead log an edit costs) depends on what the texts look like: how long
they are, how much of each one is the employer's standard paragraphs, how often two postings carry
the same text, and what an employer's edit usually changes. Random words compress nothing like a
real posting does, and the real corpus cannot be copied into a public repository. So this module
writes fictional postings from a fixed library of sentence templates, with the shape production has
(docs/corpus.md and description_store.py):

  - about 300,000 postings carrying about 252,000 distinct texts: the rest are the same role posted
    for several cities, word for word;
  - about 15,000 employer boards, with a Zipf-like number of postings each;
  - plain text, one line per paragraph or bullet, no blank lines, single spaces (what
    description_store.normalise() keeps), median around 4,000 characters, a long tail to about
    20,000 and never past the 60,000 cap;
  - every posting of an employer repeats that employer's long paragraphs (about us, benefits,
    equal-opportunity wording), and many employers use nearly the same equal-opportunity and
    benefits wording as each other;
  - some postings state pay ("$120,000 - $150,000", "₹18-24 LPA", "€60k"), years of experience,
    remote/hybrid/on-site and visa sponsorship, the things description_store.facts() reads.

Everything here is made up: employer names are built from word parts, people are never named, and
nothing is read from the database or the web. The same seed always gives the same corpus and the
same edits (random.Random instances only, never the global generator, never hash()).

    postings = corpus(300_000)                 # list of dicts, see corpus()
    for day in range(1, 31):
        changed = edit_day(postings, day)      # [(fingerprint, new_text)], postings updated in place

Run it to see the numbers:

    cd scraper && python3 scripts/audits/jd_corpus_synth.py [n_postings]
"""
import hashlib
import os
import random
import re
import statistics
import string
import sys
import time
from functools import lru_cache

MAX_CHARS = 60_000          # description_store.MAX_CHARS: longer is a page scrape, not a posting
MIN_CHARS = 200             # every text is at least this long
POSTINGS_PER_EMPLOYER = 20  # production: about 300,000 postings over about 15,000 boards
MULTI_CITY_SHARE = 0.105    # share of roles posted for more than one city; gives about 84% distinct texts

# ---------------------------------------------------------------------------------------------------------------------
# Vocabulary. Each role family brings its own titles, skills, things worked on, teams, people worked with and
# measures, so a template like "Own {domain} end to end" reads sensibly for a nurse and for a backend engineer.
# ---------------------------------------------------------------------------------------------------------------------

FAMILIES = {
    "software": {
        "titles": ["Backend Engineer", "Frontend Engineer", "Full Stack Engineer", "Software Engineer",
                   "Site Reliability Engineer", "Platform Engineer", "iOS Engineer", "Android Engineer",
                   "DevOps Engineer", "Security Engineer", "QA Automation Engineer", "Engineering Manager"],
        "skills": ["Python", "Go", "Java", "Kotlin", "TypeScript", "React", "Node.js", "Rust", "C++", "Kubernetes",
                   "Docker", "Terraform", "AWS", "GCP", "Azure", "PostgreSQL", "Redis", "Kafka", "gRPC", "GraphQL",
                   "Swift", "Next.js", "Django", "Spring Boot", "Linux", "GitHub Actions"],
        "domains": ["our core APIs", "the payments platform", "internal developer tooling", "the checkout flow",
                    "our mobile apps", "the data ingestion layer", "the authentication service",
                    "our cloud infrastructure", "the search backend", "the notifications system",
                    "our observability stack", "the web dashboard"],
        "teams": ["Platform", "Core Services", "Payments", "Growth Engineering", "Infrastructure",
                  "Developer Experience", "Mobile", "Identity", "Reliability"],
        "stakeholders": ["product managers", "designers", "data scientists", "other engineering teams",
                         "customer support", "security and compliance"],
        "metrics": ["latency", "uptime", "error rates", "deployment frequency", "page load time",
                    "p99 response time", "build times"],
        "artifacts": ["design documents", "runbooks", "code reviews", "technical specifications", "postmortems"],
    },
    "data": {
        "titles": ["Data Scientist", "Data Engineer", "Machine Learning Engineer", "Analytics Engineer",
                   "Data Analyst", "Applied Scientist", "BI Developer", "MLOps Engineer"],
        "skills": ["SQL", "Python", "Spark", "Airflow", "dbt", "Snowflake", "BigQuery", "PyTorch", "TensorFlow",
                   "scikit-learn", "pandas", "Tableau", "Power BI", "Looker", "Databricks", "Flink",
                   "experiment design", "A/B testing", "causal inference", "MLflow", "feature stores",
                   "time-series forecasting"],
        "domains": ["our data pipelines", "demand forecasting models", "the recommendation system",
                    "the experimentation platform", "customer segmentation", "fraud detection models",
                    "executive reporting dashboards", "the data warehouse", "pricing models"],
        "teams": ["Data Platform", "Analytics", "Machine Learning", "Decision Science", "Insights", "Risk Analytics"],
        "stakeholders": ["product managers", "business leaders", "engineers", "finance partners",
                         "marketing teams", "operations managers"],
        "metrics": ["model accuracy", "data freshness", "forecast error", "query cost", "conversion",
                    "pipeline reliability"],
        "artifacts": ["analyses", "model documentation", "data contracts", "dashboards", "experiment readouts"],
    },
    "hardware": {
        "titles": ["Embedded Software Engineer", "Hardware Design Engineer", "FPGA Engineer",
                   "ASIC Verification Engineer", "PCB Design Engineer", "Firmware Engineer", "Validation Engineer",
                   "Power Electronics Engineer", "RF Engineer", "Test Engineer"],
        "skills": ["Verilog", "SystemVerilog", "UVM", "VHDL", "embedded C", "RTOS", "ARM Cortex-M",
                   "Altium Designer", "Cadence Allegro", "SPICE", "MATLAB", "Simulink", "JTAG debugging",
                   "I2C and SPI", "CAN bus", "PCIe", "DDR memory interfaces", "signal integrity analysis",
                   "thermal simulation", "LabVIEW", "Yocto Linux", "oscilloscopes and logic analysers"],
        "domains": ["board bring-up", "the power delivery network", "motor control firmware",
                    "SoC verification environments", "sensor interfaces", "the battery management system",
                    "high-speed interfaces", "production test fixtures", "the next-generation controller board"],
        "teams": ["Silicon", "Hardware", "Embedded Systems", "Validation", "Power Electronics", "Devices"],
        "stakeholders": ["mechanical engineers", "manufacturing partners", "firmware teams", "test engineers",
                         "component suppliers", "product managers"],
        "metrics": ["yield", "power consumption", "test coverage", "thermal margins", "time to tape-out",
                    "field failure rates"],
        "artifacts": ["schematics", "test plans", "verification reports", "bring-up notes", "design reviews"],
    },
    "finance": {
        "titles": ["Financial Analyst", "Senior Accountant", "FP&A Manager", "Credit Analyst", "Treasury Analyst",
                   "Tax Associate", "Risk Analyst", "Internal Auditor", "Accounts Payable Specialist",
                   "Financial Controller"],
        "skills": ["Excel", "financial modelling", "IFRS", "US GAAP", "Ind AS", "SAP FICO", "Oracle NetSuite",
                   "QuickBooks", "Tally", "variance analysis", "budgeting", "account reconciliation",
                   "GST compliance", "transfer pricing", "Anaplan", "credit risk assessment", "Bloomberg Terminal",
                   "Power Query"],
        "domains": ["the monthly close", "annual budgets", "cash flow forecasts", "statutory reporting",
                    "revenue recognition", "vendor payments", "audit readiness", "the credit portfolio",
                    "management reporting"],
        "teams": ["Finance", "FP&A", "Treasury", "Controllership", "Tax", "Credit Risk"],
        "stakeholders": ["business unit leaders", "the CFO", "external auditors", "banking partners",
                         "the tax team", "procurement"],
        "metrics": ["close timelines", "forecast accuracy", "working capital", "days sales outstanding",
                    "cost variances"],
        "artifacts": ["board packs", "reconciliations", "financial models", "audit schedules", "policy documents"],
    },
    "healthcare": {
        "titles": ["Registered Nurse", "Clinical Research Coordinator", "Medical Coder", "Clinical Pharmacist",
                   "Physiotherapist", "Clinical Data Manager", "Healthcare Operations Manager",
                   "Medical Affairs Specialist", "Patient Care Coordinator", "Lab Technician"],
        "skills": ["Epic", "Cerner", "ICD-10 coding", "CPT coding", "HIPAA", "ICH-GCP guidelines",
                   "patient assessment", "medication administration", "clinical trial protocols",
                   "Medidata Rave", "pharmacovigilance", "infection control", "BLS certification", "care planning",
                   "medical terminology", "phlebotomy"],
        "domains": ["patient care plans", "clinical trial sites", "care coordination workflows",
                    "discharge planning", "clinical documentation", "the outpatient programme",
                    "sample processing", "the medication review process"],
        "teams": ["Clinical Operations", "Nursing", "Medical Affairs", "Patient Services", "Clinical Research"],
        "stakeholders": ["physicians", "nursing staff", "patients and families", "study sponsors",
                         "pharmacy teams", "hospital administrators"],
        "metrics": ["patient satisfaction", "readmission rates", "protocol compliance", "coding accuracy",
                    "turnaround times"],
        "artifacts": ["care notes", "case report forms", "incident reports", "standard operating procedures",
                      "audit findings"],
    },
    "sales": {
        "titles": ["Account Executive", "Sales Development Representative", "Enterprise Account Manager",
                   "Customer Success Manager", "Inside Sales Representative", "Business Development Manager",
                   "Sales Engineer", "Partnerships Manager", "Regional Sales Manager"],
        "skills": ["Salesforce", "HubSpot", "Outreach", "Gong", "LinkedIn Sales Navigator", "MEDDICC",
                   "consultative selling", "pipeline management", "contract negotiation", "account planning",
                   "solution selling", "ZoomInfo", "CPQ tools", "territory planning"],
        "domains": ["the mid-market segment", "new enterprise accounts", "the partner channel",
                    "renewals and expansions", "the APAC territory", "inbound leads", "strategic accounts"],
        "teams": ["Sales", "Revenue", "Customer Success", "Partnerships", "Commercial"],
        "stakeholders": ["marketing", "solutions engineers", "customer success", "finance and legal",
                         "channel partners", "senior buyers"],
        "metrics": ["quota attainment", "pipeline coverage", "net revenue retention", "win rates", "churn"],
        "artifacts": ["account plans", "proposals", "forecasts", "call notes", "business reviews"],
    },
    "operations": {
        "titles": ["Operations Manager", "Supply Chain Analyst", "Procurement Specialist", "Warehouse Supervisor",
                   "Logistics Coordinator", "Program Manager", "Business Operations Analyst", "Quality Manager",
                   "Production Planner"],
        "skills": ["SAP MM", "Oracle SCM", "Lean Six Sigma", "inventory planning", "demand planning",
                   "vendor management", "warehouse management systems", "process mapping", "Kaizen", "ISO 9001",
                   "S&OP", "JIRA", "Smartsheet", "root cause analysis"],
        "domains": ["last-mile delivery", "inbound logistics", "the supplier base", "fulfilment centre operations",
                    "production schedules", "the returns process", "quality inspections"],
        "teams": ["Operations", "Supply Chain", "Procurement", "Fulfilment", "Quality"],
        "stakeholders": ["suppliers", "finance", "warehouse teams", "customer service", "regional leadership",
                         "transport partners"],
        "metrics": ["on-time delivery", "inventory turns", "cost per order", "defect rates", "SLA adherence"],
        "artifacts": ["process documents", "supplier scorecards", "capacity plans", "weekly reports", "SOPs"],
    },
    "legal": {
        "titles": ["Corporate Counsel", "Legal Associate", "Paralegal", "Compliance Manager", "Contracts Manager",
                   "Privacy Counsel", "Company Secretary", "Regulatory Affairs Specialist"],
        "skills": ["contract drafting", "commercial negotiation", "GDPR", "the DPDP Act", "SEBI regulations",
                   "the Companies Act", "employment law", "intellectual property", "litigation management",
                   "legal research", "Ironclad", "DocuSign CLM", "AML and KYC rules", "anti-bribery compliance"],
        "domains": ["commercial contracts", "the privacy programme", "board governance", "regulatory submissions",
                    "vendor agreements", "the compliance framework", "policy updates"],
        "teams": ["Legal", "Compliance", "Governance", "Regulatory"],
        "stakeholders": ["the General Counsel", "sales leadership", "external counsel", "regulators",
                         "the board", "HR"],
        "metrics": ["contract turnaround time", "audit findings", "regulatory deadlines"],
        "artifacts": ["contract templates", "legal memos", "board minutes", "policies", "training materials"],
    },
    "design": {
        "titles": ["Product Designer", "UX Researcher", "UI Designer", "Visual Designer", "Design Systems Designer",
                   "Content Designer", "Motion Designer", "Brand Designer"],
        "skills": ["Figma", "Sketch", "Adobe Illustrator", "After Effects", "Photoshop", "prototyping",
                   "usability testing", "design systems", "interaction design", "information architecture",
                   "WCAG accessibility", "user interviews", "Framer", "journey mapping"],
        "domains": ["onboarding flows", "the design system", "the merchant dashboard", "the mobile app experience",
                    "marketing campaigns", "the brand identity", "the settings experience"],
        "teams": ["Design", "Product Design", "Research", "Brand"],
        "stakeholders": ["product managers", "engineers", "researchers", "marketing", "customers"],
        "metrics": ["task completion rates", "activation", "accessibility scores", "NPS"],
        "artifacts": ["prototypes", "research reports", "design specs", "component documentation", "style guides"],
    },
    "marketing": {
        "titles": ["Growth Marketing Manager", "Content Marketing Manager", "Performance Marketing Specialist",
                   "Product Marketing Manager", "SEO Specialist", "Social Media Manager", "Marketing Analyst",
                   "Brand Manager"],
        "skills": ["Google Ads", "Meta Ads", "Google Analytics 4", "technical SEO", "Marketo", "copywriting",
                   "lifecycle marketing", "Braze", "Mixpanel", "attribution modelling", "content strategy", "Canva",
                   "SEMrush", "email marketing"],
        "domains": ["paid acquisition", "our content programme", "product launches", "lifecycle campaigns",
                    "the brand", "organic search", "community channels"],
        "teams": ["Marketing", "Growth", "Brand", "Product Marketing", "Demand Generation"],
        "stakeholders": ["sales", "product managers", "agencies", "designers", "leadership"],
        "metrics": ["customer acquisition cost", "conversion rates", "organic traffic", "engagement", "ROAS"],
        "artifacts": ["campaign briefs", "messaging guides", "performance reports", "content calendars",
                      "launch plans"],
    },
    "people": {
        "titles": ["HR Business Partner", "Talent Acquisition Specialist", "Technical Recruiter",
                   "People Operations Manager", "Learning and Development Specialist", "Compensation Analyst",
                   "HR Generalist", "Payroll Specialist"],
        "skills": ["Workday", "Greenhouse", "Lever", "BambooHR", "Darwinbox", "employee relations",
                   "performance management", "compensation benchmarking", "payroll processing",
                   "labour law compliance", "HRIS administration", "structured interviewing", "talent mapping"],
        "domains": ["the hiring process", "onboarding", "performance reviews", "the compensation cycle", "payroll",
                    "employee engagement programmes", "HR policies"],
        "teams": ["People", "Talent", "HR Operations", "Total Rewards", "Learning"],
        "stakeholders": ["hiring managers", "employees", "leadership", "finance", "legal"],
        "metrics": ["time to hire", "offer acceptance rates", "attrition", "engagement scores"],
        "artifacts": ["job descriptions", "policies", "interview guides", "reports", "training content"],
    },
}

INDUSTRIES = {
    "fintech": {"label": "fintech", "products": ["payments platform", "lending platform", "banking app",
                                                  "expense management software", "trading platform"],
                "customers": ["small businesses", "consumers", "banks", "online merchants", "finance teams"],
                "missions": ["make money simple for everyone", "give every business access to fair credit",
                             "make payments invisible"],
                "families": {"software": 30, "data": 14, "finance": 14, "sales": 10, "operations": 7, "legal": 6,
                             "design": 6, "marketing": 6, "people": 4, "hardware": 1, "healthcare": 0}},
    "healthcare": {"label": "healthcare", "products": ["care platform", "hospital network", "telehealth service",
                                                        "clinical software", "diagnostics network"],
                   "customers": ["patients", "hospitals", "clinics", "insurers", "care teams"],
                   "missions": ["make good care available to everyone", "help clinicians spend more time with patients",
                                "make healthcare simpler and kinder"],
                   "families": {"healthcare": 40, "software": 14, "data": 8, "operations": 12, "sales": 6,
                                "finance": 6, "people": 5, "legal": 4, "design": 3, "marketing": 3, "hardware": 0}},
    "ecommerce": {"label": "e-commerce", "products": ["online marketplace", "shopping app", "storefront platform",
                                                       "grocery delivery service"],
                  "customers": ["shoppers", "independent sellers", "brands", "households"],
                  "missions": ["make shopping effortless", "help independent brands reach more people",
                               "bring the neighbourhood store online"],
                  "families": {"software": 24, "data": 12, "operations": 18, "marketing": 12, "sales": 8,
                               "design": 8, "finance": 8, "people": 5, "legal": 3, "hardware": 0, "healthcare": 0}},
    "logistics": {"label": "logistics", "products": ["freight network", "delivery platform", "warehousing service",
                                                      "fleet management software"],
                  "customers": ["shippers", "retailers", "manufacturers", "carriers"],
                  "missions": ["move goods faster and cleaner", "make supply chains predictable"],
                  "families": {"operations": 35, "software": 18, "data": 10, "sales": 12, "finance": 8,
                               "people": 6, "legal": 3, "marketing": 4, "design": 2, "hardware": 2, "healthcare": 0}},
    "saas": {"label": "B2B software", "products": ["collaboration platform", "customer support software",
                                                  "analytics platform", "security platform", "HR software"],
             "customers": ["growing companies", "enterprise teams", "IT teams", "developers"],
             "missions": ["help teams do their best work", "make work software people enjoy using",
                          "give every team the insight it needs"],
             "families": {"software": 32, "sales": 18, "data": 10, "marketing": 10, "design": 8, "finance": 6,
                          "people": 6, "legal": 4, "operations": 4, "hardware": 0, "healthcare": 0}},
    "semiconductors": {"label": "semiconductor", "products": ["chip platform", "AI accelerator", "power management ICs",
                                                              "connectivity chips"],
                       "customers": ["device makers", "automotive companies", "data centre operators"],
                       "missions": ["build the silicon behind the next generation of computing",
                                    "make computing more efficient"],
                       "families": {"hardware": 48, "software": 20, "data": 6, "operations": 8, "finance": 5,
                                    "sales": 5, "people": 4, "legal": 3, "design": 0, "marketing": 1,
                                    "healthcare": 0}},
    "education": {"label": "education", "products": ["learning platform", "test preparation app",
                                                      "school management software", "online degree programmes"],
                  "customers": ["students", "teachers", "schools", "universities", "working professionals"],
                  "missions": ["make quality learning accessible to everyone", "help every student reach their potential"],
                  "families": {"software": 20, "marketing": 14, "sales": 16, "design": 8, "data": 8, "operations": 12,
                               "people": 8, "finance": 6, "legal": 2, "hardware": 0, "healthcare": 0}},
    "insurance": {"label": "insurance", "products": ["insurance platform", "claims service", "health cover",
                                                      "motor insurance app"],
                  "customers": ["policyholders", "families", "brokers", "employers"],
                  "missions": ["make insurance honest and simple", "be there when it matters"],
                  "families": {"finance": 18, "software": 20, "data": 14, "operations": 14, "sales": 12, "legal": 8,
                               "people": 5, "marketing": 5, "design": 4, "healthcare": 2, "hardware": 0}},
    "manufacturing": {"label": "manufacturing", "products": ["industrial equipment", "automotive components",
                                                              "electric drivetrains", "consumer electronics"],
                      "customers": ["OEMs", "industrial customers", "distributors", "fleet operators"],
                      "missions": ["build things that last", "electrify transport"],
                      "families": {"hardware": 24, "operations": 30, "software": 10, "finance": 8, "sales": 10,
                                   "people": 7, "data": 5, "legal": 3, "design": 2, "marketing": 3, "healthcare": 0}},
    "media": {"label": "media", "products": ["streaming service", "news app", "creator platform", "podcast network"],
              "customers": ["audiences", "creators", "advertisers", "publishers"],
              "missions": ["tell stories that matter", "help creators earn a living"],
              "families": {"software": 22, "marketing": 18, "design": 14, "data": 10, "sales": 12, "operations": 8,
                           "legal": 6, "finance": 5, "people": 5, "hardware": 0, "healthcare": 0}},
    "energy": {"label": "clean energy", "products": ["solar installations", "grid software", "battery storage systems",
                                                      "EV charging network"],
               "customers": ["homeowners", "utilities", "commercial sites", "fleet operators"],
               "missions": ["speed up the move to clean energy", "make renewable power reliable"],
               "families": {"hardware": 20, "operations": 22, "software": 18, "data": 10, "sales": 12, "finance": 8,
                            "people": 4, "legal": 4, "marketing": 2, "design": 0, "healthcare": 0}},
    "consulting": {"label": "consulting", "products": ["technology consulting practice", "digital transformation services",
                                                        "managed services"],
                   "customers": ["Fortune 500 clients", "public sector clients", "mid-sized businesses"],
                   "missions": ["help clients solve their hardest problems", "turn strategy into results"],
                   "families": {"software": 30, "data": 16, "finance": 10, "operations": 10, "sales": 8, "people": 8,
                                "legal": 4, "design": 6, "marketing": 4, "hardware": 2, "healthcare": 2}},
    "travel": {"label": "travel", "products": ["booking platform", "travel app", "hotel software", "airline services"],
               "customers": ["travellers", "hotels", "airlines", "corporate travel teams"],
               "missions": ["make travel easy and affordable", "help people see more of the world"],
               "families": {"software": 24, "operations": 16, "marketing": 14, "sales": 12, "data": 10, "design": 8,
                            "finance": 7, "people": 5, "legal": 4, "hardware": 0, "healthcare": 0}},
    "biotech": {"label": "biotech", "products": ["drug discovery platform", "diagnostic tests", "gene therapy programme",
                                                  "lab automation systems"],
                "customers": ["patients", "research institutions", "pharma partners", "hospitals"],
                "missions": ["turn science into medicines", "make diagnosis faster and cheaper"],
                "families": {"healthcare": 26, "data": 18, "software": 12, "operations": 12, "legal": 8, "finance": 8,
                             "hardware": 6, "people": 5, "sales": 3, "marketing": 2, "design": 0}},
}

REGIONS = {
    "india": {"weight": 40, "country": "India", "cities": [
        ("Bengaluru", "Karnataka"), ("Hyderabad", "Telangana"), ("Pune", "Maharashtra"), ("Mumbai", "Maharashtra"),
        ("Chennai", "Tamil Nadu"), ("Gurugram", "Haryana"), ("Noida", "Uttar Pradesh"), ("New Delhi", "Delhi"),
        ("Kolkata", "West Bengal"), ("Ahmedabad", "Gujarat"), ("Kochi", "Kerala"), ("Jaipur", "Rajasthan"),
        ("Chandigarh", "Chandigarh"), ("Coimbatore", "Tamil Nadu"), ("Indore", "Madhya Pradesh")]},
    "us": {"weight": 30, "country": "United States", "cities": [
        ("San Francisco", "CA"), ("New York", "NY"), ("Seattle", "WA"), ("Austin", "TX"), ("Boston", "MA"),
        ("Chicago", "IL"), ("Los Angeles", "CA"), ("Denver", "CO"), ("Atlanta", "GA"), ("Washington", "DC"),
        ("San Diego", "CA"), ("Raleigh", "NC"), ("Dallas", "TX"), ("Miami", "FL"), ("San Jose", "CA")]},
    "uk": {"weight": 10, "country": "United Kingdom", "cities": [
        ("London", "England"), ("Manchester", "England"), ("Edinburgh", "Scotland"), ("Cambridge", "England"),
        ("Bristol", "England"), ("Leeds", "England"), ("Belfast", "Northern Ireland")]},
    "eu": {"weight": 14, "country": None, "cities": [
        ("Berlin", "Germany"), ("Munich", "Germany"), ("Hamburg", "Germany"), ("Amsterdam", "Netherlands"),
        ("Rotterdam", "Netherlands"), ("Paris", "France"), ("Lyon", "France"), ("Dublin", "Ireland"),
        ("Barcelona", "Spain"), ("Madrid", "Spain"), ("Lisbon", "Portugal"), ("Milan", "Italy"),
        ("Vienna", "Austria"), ("Brussels", "Belgium"), ("Helsinki", "Finland")]},
    "sg": {"weight": 6, "country": "Singapore", "cities": [("Singapore", None)]},
}
LEGAL_FORMS = {"india": ["Pvt Ltd", "Private Limited", "Technologies", "Labs", ""],
               "us": ["Inc.", "Inc.", "LLC", "Technologies", ""], "uk": ["Ltd", "Ltd", "Group", ""],
               "eu": ["GmbH", "B.V.", "SAS", "", ""], "sg": ["Pte. Ltd.", "Pte. Ltd.", ""]}

# Employer names are two invented parts ("Bluefin" + "Harbor"): 170 x 110 = 18,700 names before a legal form.
NAME_A = ("Acorn Aether Alder Alpine Amber Anchor Apex Arbor Archway Argent Arrow Aspen Astra Atlas Aurora Axiom "
          "Banyan Beacon Birch Bluefin Bolt Bramble Brightwater Brook Cairn Canopy Cedar Celadon Cinder Cirrus Clay "
          "Clearwing Cobalt Comet Copper Coral Corvid Cove Crest Crimson Cypress Dawn Delta Drift Dune Ember Emerald "
          "Everfield Falcon Fathom Fern Fieldstone Firefly Fjord Flint Foxglove Gable Garnet Glacier Glen Granite "
          "Greenleaf Grove Halcyon Harbor Hawthorn Heron Highland Hollow Horizon Indigo Iris Ironwood Ivory Jade "
          "Juniper Kestrel Kite Lark Laurel Lumen Lunar Magnolia Maple Marble Marigold Meadow Meridian Mesa Mistral "
          "Monsoon Mosaic Nimbus Northwind Oakridge Obsidian Ocelot Onyx Orchid Osprey Palisade Pebble Pelican "
          "Peregrine Pinecone Pinnacle Plover Prairie Prism Quarry Quill Rainier Raven Redwood Ridge Riverbend Rook "
          "Rowan Saffron Sage Sandpiper Sapphire Sequoia Shoreline Sierra Silverline Skylark Slate Solace Sorrel "
          "Sparrow Spruce Starling Stonebridge Summit Sunbeam Swift Sycamore Tamarind Teal Thistle Thunder Tidal "
          "Timber Topaz Tundra Umber Vale Vantage Verdant Vesper Willow Windward Wren Yarrow Zenith Zephyr Kaveri "
          "Nilgiri Tejas Vayu Agni Prana Saras Kiran Akash Vistara Sahyadri Indus Narmada Godavari Tapti").split()
NAME_B = ("Labs Systems Health Logistics Analytics Works Dynamics Robotics Finance Capital Payments Bio Energy Power "
          "Networks Software Cloud Data Learning Studios Media Foods Mobility Motors Devices Semiconductor Silicon "
          "Therapeutics Diagnostics Care Clinics Insurance Partners Consulting Digital Commerce Retail Markets Freight "
          "Fleet Supply Materials Instruments Sensors Security Identity Pay Credit Lending Ledger Wealth Advisors "
          "Health\u00a0Tech Medical Pharma Genomics Vision Audio Games Interactive Travel Stays Homes Realty Build "
          "Infra Grid Solar Wind Water Agritech Farms Textiles Fashion Beauty Wellness Fitness Education Academy "
          "Schools Talent People Workforce Legal Compliance Research Sciences Technologies Innovations Ventures "
          "Industries Engineering Automation Aerospace Marine Rail Transit Telecom Connect Signal Circuits Photonics "
          "Quantum Fabrication Components Electronics Machines Tools Platforms Apps Stack Forge Foundry Hub").split()
NAME_B = [b.replace("\u00a0", "") for b in NAME_B]

# ---------------------------------------------------------------------------------------------------------------------
# Headings. Each employer picks one wording per section, once, so its postings share them.
# ---------------------------------------------------------------------------------------------------------------------

HEADINGS = {
    "about": ["About {company}", "About us", "Who we are", "Our story", "About the company", "Company overview",
              "Life at {company}"],
    "role": ["About the role", "The role", "Role overview", "The opportunity", "Job description", "Position summary",
             "What this role is about", "Job summary"],
    "resp": ["What you'll do", "Responsibilities", "Key responsibilities", "In this role, you will", "Your responsibilities",
             "What you will be doing", "Day to day", "Roles and responsibilities", "Your impact"],
    "req": ["What you'll bring", "Requirements", "Qualifications", "Who you are", "What we're looking for",
            "Basic qualifications", "Must have", "Skills and experience", "About you"],
    "nice": ["Nice to have", "Preferred qualifications", "Bonus points", "It would be great if you have",
             "Good to have", "Preferred skills"],
    "loc": ["Location", "Where you'll work", "Work location", "Location and work arrangement", "Working pattern"],
    "pay": ["Compensation", "Salary range", "Pay range", "Pay transparency", "Salary"],
    "ben": ["Benefits", "What we offer", "Perks and benefits", "Why join us", "Our benefits", "What's in it for you",
            "Why you'll love working here"],
    "first90": ["In your first 90 days", "What success looks like", "Your first six months", "How you'll grow"],
    "values": ["Our values", "How we work", "What we believe", "Our culture"],
    "process": ["Our hiring process", "How we hire", "What to expect", "Interview process"],
    "privacy": ["Applicant privacy notice", "Candidate privacy notice", "Privacy notice for applicants",
                "Data protection notice"],
    "eeo": ["Equal opportunity", "Diversity and inclusion", "Our commitment to inclusion", "Equal employment opportunity"],
}

# ---------------------------------------------------------------------------------------------------------------------
# Sentence templates. Slots are filled from the role's family and the employer's profile.
# ---------------------------------------------------------------------------------------------------------------------

ABOUT = [
    "{company} is a {industry} company on a mission to {mission}.",
    "Founded in {year}, {company} builds the {product} trusted by {customers} across {countries} countries.",
    "We are {company}, and we {mission_verb} for {customers}.",
    "Headquartered in {hq}, we have grown to more than {employees} people in offices around the world.",
    "Our {product} serves over {users} {customers} every month.",
    "We are backed by leading investors and have been profitable since {year2}.",
    "Since {year}, {company} has helped {customers} get more done with less effort.",
    "Our team brings together people from technology, design, operations and {industry}.",
    "We believe the best products come from small teams with clear goals and the freedom to pursue them.",
    "{company} was started by a group of engineers and operators who saw how hard it was for {customers} to find a {product} that simply worked.",
    "Today we are one of the fastest-growing {industry} companies in {country_name}.",
    "We work with {customers} of every size, from first-time founders to household names.",
    "Our {product} processes millions of transactions a day with the reliability our customers expect.",
    "We have been recognised as a great place to work for {n_awards} years running.",
    "Our customers include some of the largest {customers} in {country_name} and beyond.",
    "We are a team of {employees} people across {n_offices} offices, united by a simple goal: to {mission}.",
    "At {company}, we take on problems that matter and we solve them with care.",
    "We are building the {product} we always wished existed.",
    "{company} combines deep {industry} expertise with modern technology to deliver better outcomes for {customers}.",
    "Our work is guided by a long-term view: we would rather build something lasting than something loud.",
    "We raised our Series {series} in {year2} and are investing heavily in our product and our people.",
    "We are proud to be a B Corp, and we hold ourselves to high standards of transparency and accountability.",
    "We operate in {countries} countries and support customers in more than {languages} languages.",
    "Every day, our teams ship improvements that make life a little easier for {customers}.",
    "Our culture is built on trust, candour and a shared commitment to our customers.",
    "We are an equal parts engineering, operations and customer company.",
    "What started as a small team in {hq} is now a global business with customers on five continents.",
    "We design our {product} around the people who use it, and we talk to them every week.",
    "{company} is part of a group that has served {customers} for more than {n_decades} decades.",
    "We invest in long-term relationships with our customers, our partners and our communities.",
    "Our engineering and product teams work closely together, and decisions are made by the people closest to the problem.",
    "We are growing quickly, and the people who join us now will shape how we work for years to come.",
    "We value curiosity, humility and a bias towards action.",
    "Our platform is used by {customers} in more than {countries} countries.",
    "We publish our progress openly and share what we learn with the wider {industry} community.",
    "As a remote-friendly company, we have learned to work well across time zones.",
    "We hire people who care deeply about their craft and about each other.",
    "Our leadership team has built and scaled companies across {industry}, technology and consumer markets.",
    "We reinvest a share of our profits into programmes that support {customers} in underserved communities.",
    "{company} is where ambitious people come to do the best work of their careers.",
]
MISSION_VERBS = ["build better tools", "make hard problems simple", "deliver reliable service",
                 "create products people love", "build the infrastructure of the future"]

INTRO = [
    "We are looking for a {title} to join our {team} team.",
    "As a {title} at {company}, you will work on {domain} and help shape how we grow.",
    "This is an opportunity to take ownership of {domain} at a company that is scaling quickly.",
    "You will join a small, senior team that works closely with {stakeholder} to deliver results.",
    "In this role you will report to the Head of {team} and work across the business.",
    "We are hiring a {title} who is excited about {domain} and wants to make a visible impact.",
    "The {team} team is responsible for {domain}, and this role sits at the centre of that work.",
    "You will have the autonomy to make decisions and the support to see them through.",
    "This role is a great fit for someone who enjoys solving ambiguous problems with {stakeholder}.",
    "Our {team} team is growing, and we need a {title} to help us raise the bar on {metric}.",
    "You will be joining at an exciting time as we expand {domain} into new markets.",
    "Reporting to the {team} lead, you will own {domain} from planning through to delivery.",
    "We need someone who can balance speed with quality and who takes pride in the details.",
    "This is a hands-on role with plenty of room to grow into a leadership position.",
    "As our next {title}, you will help {customers} get more value from our {product}.",
    "You will be the go-to person for {domain} and a trusted partner to {stakeholder}.",
    "The ideal candidate is comfortable with {skill} and has a track record of delivering in a fast-moving environment.",
    "Your work will directly improve {metric} for thousands of {customers}.",
    "This position is part of the {team} organisation and offers broad exposure to the business.",
    "We are building out {domain} and want a {title} who can help us do it well.",
]
TEAM = [
    "The {team} team is made up of {n_team} people with backgrounds in {family_label}, product and operations.",
    "We work in short cycles, review our progress every {cadence} and write things down.",
    "The team partners closely with {stakeholder} and {stakeholder2}.",
    "You will be part of a team that values clear communication, thoughtful feedback and shipping often.",
    "Our {team} team has grown from {n_small} to {n_team} people in the last year.",
    "We hold {cadence} planning sessions and keep meetings to a minimum.",
    "The team owns {domain} end to end, from the first idea to the last support ticket.",
    "Most of the team is based in {hq}, with colleagues in several other offices.",
    "We care about mentoring and regularly pair with each other on hard problems.",
    "You will have a dedicated onboarding buddy for your first {n_small} weeks.",
    "The team uses {skill} and {skill2} every day.",
    "We measure ourselves on {metric} and {metric2}, and we share those numbers openly.",
]
RESP = [
    "Design, build and maintain {domain} using {skill} and {skill2}.",
    "Own {domain} end to end, from planning through to delivery and support.",
    "Work closely with {stakeholder} to understand requirements and turn them into clear plans.",
    "Improve {metric} across {domain} through careful measurement and iteration.",
    "Write clear {artifact} and share them with {stakeholder}.",
    "Mentor junior team members and help raise the bar for the whole team.",
    "Identify risks early and propose practical solutions.",
    "Partner with {stakeholder} to prioritise work and set realistic timelines.",
    "Lead {cadence} reviews of {domain} and track progress against goals.",
    "Drive continuous improvement in how the team plans, delivers and measures its work.",
    "Use {skill} to automate repetitive tasks and free up time for higher-value work.",
    "Investigate and resolve issues affecting {domain}, and make sure they do not happen again.",
    "Contribute to the roadmap for {domain} and help decide what to build next.",
    "Prepare {artifact} for {stakeholder} and present findings clearly.",
    "Build strong relationships with {stakeholder} across the business.",
    "Take part in the on-call rotation for {domain}, with support from the wider team.",
    "Define and track the metrics that show whether {domain} is working, including {metric}.",
    "Evaluate new tools and approaches, including {skill}, and recommend what to adopt.",
    "Keep documentation for {domain} accurate and up to date.",
    "Collaborate with {stakeholder} on cross-functional projects that span several teams.",
    "Support {customers} directly when complex issues need an expert.",
    "Plan and run experiments to test ideas before we commit to them.",
    "Review the work of peers and give specific, constructive feedback.",
    "Help hire and onboard new members of the {team} team.",
    "Set standards for quality in {domain} and hold the team to them.",
    "Translate business goals into clear priorities for the team.",
    "Analyse data to find opportunities to improve {metric}.",
    "Manage relationships with external partners involved in {domain}.",
    "Ensure our work meets relevant regulatory and security requirements.",
    "Break large projects into smaller milestones and deliver them predictably.",
    "Communicate progress, risks and trade-offs to {stakeholder} in a clear and timely way.",
    "Champion the needs of {customers} in every decision the team makes.",
    "Lead the rollout of changes to {domain} across regions.",
    "Build tools and dashboards that help {stakeholder} make better decisions.",
    "Own the {cadence} reporting on {metric} and explain what is driving changes.",
    "Work with {skill} and {skill2} to deliver reliable, well-tested solutions.",
    "Reduce manual effort in {domain} by simplifying processes and removing unnecessary steps.",
    "Represent the {team} team in planning meetings with leadership.",
    "Create and maintain {artifact} that others can rely on.",
    "Shape the long-term technical and operational direction of {domain}.",
    "Respond to incidents calmly, communicate clearly and lead the follow-up.",
    "Coordinate with {stakeholder} to launch new features and services.",
    "Stay up to date with developments in {family_label} and bring useful ideas to the team.",
    "Make thoughtful trade-offs between speed, cost and quality.",
    "Identify gaps in our current approach to {domain} and close them.",
    "Support the team in meeting {cadence} targets for {metric}.",
    "Develop a deep understanding of our {product} and the problems it solves for {customers}.",
    "Build processes that scale as the business grows.",
    "Guide {stakeholder} through changes and make sure they have what they need to succeed.",
    "Run {cadence} one-to-ones with direct reports and support their growth.",
    "Handle escalations from {customers} with care and urgency.",
    "Use {skill} to model scenarios and support key decisions.",
    "Drive adoption of {skill} across the team.",
    "Maintain a high standard of accuracy and attention to detail in everything you deliver.",
    "Work across time zones with colleagues in {other_city} and {hq}.",
    "Collaborate with {stakeholder} to define success criteria for new initiatives.",
    "Lead post-launch reviews and turn lessons into concrete improvements.",
    "Help define the budget for {domain} and track spend against it.",
    "Own vendor evaluations for {domain} and negotiate sensible terms.",
    "Build prototypes quickly to test ideas with {stakeholder}.",
    "Ensure {domain} is accessible, reliable and easy to use.",
    "Contribute to internal training and knowledge sharing sessions.",
    "Set up monitoring and alerting so problems in {domain} are caught early.",
    "Take ownership of complex problems and see them through to resolution.",
    "Keep {stakeholder} informed through {cadence} updates.",
    "Balance multiple priorities and adjust plans when circumstances change.",
    "Drive initiatives that reduce cost while improving {metric}.",
    "Help the team adopt good practices around testing, review and documentation.",
    "Serve as a subject matter expert on {skill} for the wider organisation.",
    "Prepare for and support internal and external audits of {domain}.",
    "Deliver high-quality work with minimal supervision.",
    "Bring structure to ambiguous problems and help others do the same.",
    "Lead workshops with {stakeholder} to gather requirements and align on priorities.",
    "Track industry trends and competitor activity relevant to {domain}.",
    "Maintain and improve existing systems while planning their replacements.",
    "Work with {stakeholder} to resolve conflicts between competing priorities.",
    "Own the quality of data flowing through {domain}.",
    "Contribute to a culture of openness, feedback and continuous learning.",
    "Measure the impact of your work and share results with the team.",
    "Support the expansion of {domain} into new regions and customer segments.",
    "Help define career paths and skills frameworks for the {team} team.",
    "Collaborate on the design of new services from the earliest stages.",
    "Keep a close eye on {metric} and act quickly when it moves.",
]
REQ = [
    "Strong experience with {skill} and {skill2}.",
    "A track record of delivering results in a fast-paced environment.",
    "Excellent written and verbal communication skills.",
    "Ability to work independently and manage your own priorities.",
    "Experience working with {stakeholder}.",
    "A bachelor's degree in a relevant field, or equivalent practical experience.",
    "Solid understanding of {domain} and the trade-offs involved.",
    "Hands-on experience with {skill}.",
    "Comfort working with ambiguity and changing priorities.",
    "Strong analytical and problem-solving skills.",
    "Attention to detail and a commitment to quality.",
    "Experience mentoring or coaching others.",
    "Familiarity with {skill} or similar tools.",
    "Ability to explain complex topics to non-specialist audiences.",
    "Proven ability to build strong working relationships across teams.",
    "Experience improving {metric} in a previous role.",
    "A customer-focused mindset.",
    "Fluency in English; additional languages are a plus.",
    "Experience in the {industry} industry.",
    "Working knowledge of {skill}, {skill2} and {skill3}.",
    "Ability to prioritise effectively and meet deadlines.",
    "A high level of integrity and discretion.",
    "Experience writing clear {artifact}.",
    "Confidence presenting to senior leaders.",
    "Strong organisational skills and the ability to manage several projects at once.",
    "A genuine interest in {domain}.",
    "Experience working in a regulated environment.",
    "The ability to learn new tools and domains quickly.",
    "A collaborative approach and a willingness to help others.",
    "Experience with {skill} in a production setting.",
    "Good judgement about when to move fast and when to be careful.",
    "A master's degree in a related discipline is preferred but not required.",
    "Demonstrated ownership of projects from start to finish.",
    "Experience scaling {domain} as a business grows.",
    "Understanding of data privacy and security best practices.",
    "Strong stakeholder management skills.",
    "Comfortable working with data and drawing sound conclusions from it.",
    "Experience working with distributed teams across time zones.",
    "Ability to travel occasionally for team events and customer visits.",
    "Relevant professional certification, or willingness to obtain one.",
    "A portfolio or examples of work you are proud of.",
    "Experience leading small teams or projects.",
    "A structured approach to solving problems.",
    "Knowledge of industry standards and best practices in {family_label}.",
    "Experience building processes from scratch.",
    "Resilience and a positive attitude when things do not go to plan.",
    "Ability to give and receive candid feedback.",
    "Experience with {skill2} is highly desirable.",
    "Strong time management and planning skills.",
    "An eye for simplicity in complex systems.",
    "Experience working with {customers}.",
    "Proficiency with {skill} and the ability to pick up {skill2} quickly.",
    "Sound business judgement.",
    "Excellent listening skills.",
    "Experience managing budgets or vendor relationships.",
    "Comfort with {cadence} reporting and accountability for targets.",
    "Strong sense of ownership and accountability.",
    "Ability to influence without authority.",
    "Experience working in a startup or high-growth company.",
    "Willingness to roll up your sleeves and do what it takes.",
    "A clear and concise writing style.",
    "Experience supporting {stakeholder} in a fast-moving environment.",
]
NICE = [
    "Experience with {skill3}.",
    "Prior work in {industry}.",
    "Exposure to {domain} at scale.",
    "Contributions to open source or community projects.",
    "Experience working in {other_city} or other international markets.",
    "Familiarity with {skill2} and {skill3}.",
    "An advanced degree in a related field.",
    "Experience at an early-stage startup.",
    "Knowledge of a second language.",
    "Experience presenting at conferences or meetups.",
    "Certifications related to {skill}.",
    "Experience building teams from the ground up.",
    "Interest in {family_label} research and new approaches.",
    "Experience with international expansion.",
    "Previous experience working with {customers}.",
    "Familiarity with agile ways of working.",
    "A side project you are excited to tell us about.",
    "Experience with budgeting and forecasting.",
    "Experience working with {stakeholder2}.",
    "Comfort with public speaking.",
]
YEARS_LINES = [
    "{years} years of experience in {family_label} or a related field.",
    "{years} years of professional experience, including work with {skill}.",
    "At least {min_years} years of experience working on {domain}.",
    "{years} years of hands-on experience with {skill} and {skill2}.",
    "{years} years of relevant experience, ideally in {industry}.",
    "Minimum {years} years of experience in a similar role.",
]
YEARS_BY_LEVEL = {"junior": ["0-2", "1+", "0-1", "1-3"], "mid": ["2-4", "3+", "2+", "3-5"],
                  "senior": ["5+", "5-8", "6+", "4-7"], "lead": ["8+", "10+", "8-12", "7+"]}

BENEFITS = [
    "Competitive salary and {equity}.",
    "Comprehensive health insurance for you and your family.",
    "{leave} days of paid annual leave, plus public holidays.",
    "A learning budget of {learning} per year for courses, books and conferences.",
    "Flexible working hours.",
    "Parental leave that goes beyond the legal minimum.",
    "A home office setup allowance.",
    "Regular team offsites and social events.",
    "Wellness allowance for gym memberships, yoga or mental health support.",
    "Access to a confidential employee assistance programme.",
    "Pension or retirement plan with employer contributions.",
    "Life and accident insurance.",
    "Annual performance bonus.",
    "Relocation support where needed.",
    "Free lunches and snacks in the office.",
    "The latest equipment of your choice.",
    "Sabbatical leave after {sabbatical} years of service.",
    "Employee referral bonus.",
    "Volunteering days to support causes you care about.",
    "A clear career framework with regular promotion cycles.",
    "Mentorship from experienced leaders.",
    "Commuter benefits.",
    "Annual health check-ups.",
    "Paid sick leave.",
    "Meal vouchers.",
    "Childcare support.",
    "Company-paid internet and phone allowance.",
    "Stock options so you share in our success.",
    "Top-up insurance for parents.",
    "Quarterly recognition awards.",
    "Dedicated time for learning and experimentation.",
    "An inclusive and supportive team culture.",
    "The chance to work on problems that matter.",
    "Transparent salary bands.",
    "Generous leave for life events, including bereavement and moving home.",
    "Subsidised transport to and from the office.",
    "Global offsite once a year.",
    "Matching charitable donations.",
    "Access to online learning platforms.",
    "Birthday leave.",
    "Dental and vision cover.",
    "Support for professional certifications.",
]
EEO = [
    "{company} is an equal opportunity employer. We welcome applications from all qualified candidates regardless of race, colour, religion, sex, sexual orientation, gender identity, national origin, age, disability or veteran status.",
    "We are committed to building a diverse and inclusive team. We do not discriminate on the basis of race, religion, colour, national origin, gender, sexual orientation, age, marital status, veteran status or disability status.",
    "{company} provides equal employment opportunities to all employees and applicants for employment and prohibits discrimination and harassment of any type without regard to race, colour, religion, age, sex, national origin, disability status, genetics, protected veteran status, sexual orientation, gender identity or expression, or any other characteristic protected by federal, state or local laws.",
    "We believe diverse teams build better products. We encourage people from all backgrounds to apply, even if you do not meet every requirement listed above.",
    "At {company}, we value diversity and are committed to creating an inclusive environment for all employees. All qualified applicants will receive consideration for employment without regard to race, colour, religion, gender, gender identity or expression, sexual orientation, national origin, genetics, disability, age or veteran status.",
    "We are an equal opportunities employer and welcome applications from all suitably qualified persons regardless of their race, sex, disability, religion or belief, sexual orientation, gender reassignment, marriage or civil partnership, pregnancy and maternity, or age.",
    "{company} is proud to be an equal opportunity workplace. We are committed to equal employment opportunity regardless of race, colour, ancestry, religion, sex, national origin, sexual orientation, age, citizenship, marital status, disability, gender identity or veteran status.",
    "We are committed to providing reasonable accommodations for candidates with disabilities in our recruiting process. If you need any assistance or accommodations, please let us know.",
    "Diversity, equity and inclusion are at the heart of how we work. We hire on merit and we do not tolerate discrimination of any kind.",
    "All employment decisions at {company} are based on business needs, job requirements and individual qualifications, without regard to race, colour, religion or belief, family or parental status, or any other status protected by the laws or regulations in the locations where we operate.",
    "{company} is an equal opportunity employer committed to diversity and inclusion. We are pleased to consider all qualified applicants for employment without regard to race, colour, religion, sex, sexual orientation, gender identity, national origin, age, disability, protected veteran status or any other legally protected characteristic.",
    "We do not discriminate in hiring or employment on the basis of caste, creed, religion, gender, marital status, disability, age or any other characteristic protected by law.",
]
EEO_EXTRA = [
    "If you require an accommodation during the application process, please contact our recruiting team.",
    "Women, people with disabilities and members of under-represented groups are especially encouraged to apply.",
    "Research shows that some candidates only apply when they meet every requirement. If you are excited about this role but your experience does not match every point, we encourage you to apply anyway.",
    "We will consider qualified applicants with arrest and conviction records in accordance with applicable law.",
]
VALUES = [
    "Customers first: we start with the people we serve and work backwards.",
    "Own the outcome: we take responsibility for results, not just tasks.",
    "Be candid and kind: we say what we think, and we say it with care.",
    "Keep it simple: we prefer clear solutions to clever ones.",
    "Learn constantly: we treat mistakes as information and share what we learn.",
    "Move with urgency: we act quickly when it matters and take time when it counts.",
    "Win together: we succeed as a team and support each other through hard problems.",
    "Think long term: we make decisions we will be proud of in five years.",
    "Act with integrity: we do the right thing, even when no one is watching.",
    "Raise the bar: we hold ourselves to high standards and help each other meet them.",
    "Be curious: we ask questions, challenge assumptions and explore new ideas.",
    "Make it better: we leave every process, product and conversation better than we found it.",
]
PROCESS = [
    "Step 1: a short call with our recruiting team to learn about you and answer your questions.",
    "Step 2: a conversation with the hiring manager about your experience and the role.",
    "Step 3: a practical exercise based on the kind of work you would do here, reviewed with the team.",
    "Step 4: a final round of interviews with future colleagues and a member of the leadership team.",
    "We aim to complete the process within three weeks and to give feedback at every stage.",
    "If you need any adjustments to the process, let us know and we will make them.",
    "We will never ask you to pay a fee at any point in our hiring process, and we only contact candidates from our official email domain.",
    "All interviews are held over video unless you prefer to meet in person.",
]
PRIVACY = [
    "When you apply for a role with {company}, we collect the personal information you provide in your application, such as your name, contact details, work history, education and any other information you choose to share with us. We use this information to assess your suitability for the role, to communicate with you about your application and to comply with our legal obligations. We do not use your information for any unrelated purpose without telling you first.",
    "We may also collect information about you from third parties, such as recruitment agencies, background check providers and referees you have nominated, where permitted by law. Where we do this, we will tell you what we have collected and why, and we will only use it for the purposes described in this notice.",
    "Your information will be shared internally with the people involved in the recruitment process, including members of the recruiting team, interviewers and the hiring manager. It may also be shared with service providers who help us run our recruitment process, such as our applicant tracking system provider, who process it on our behalf and under our instructions.",
    "Some of the service providers we use may be located outside the country in which you live. Where your information is transferred internationally, we put appropriate safeguards in place, such as standard contractual clauses, to make sure it remains protected to the standard required by applicable data protection laws.",
    "We keep your information for as long as necessary to complete the recruitment process and for a limited period afterwards, typically twelve to twenty-four months, so that we can consider you for future roles and respond to any legal claims. If you would like us to delete your information sooner, please let us know and we will do so unless we are required to keep it.",
    "Depending on where you live, you may have the right to access the personal information we hold about you, to ask us to correct it, to ask us to delete it, to object to or restrict how we use it, and to receive a copy of it in a portable format. You may also have the right to withdraw your consent at any time where we rely on consent to process your information.",
    "We rely on different legal bases to process your information, including our legitimate interest in recruiting suitable candidates, the steps necessary to enter into a contract of employment with you, compliance with our legal obligations and, where required, your consent. We will tell you which basis applies if you ask.",
    "We take appropriate technical and organisational measures to protect your information against unauthorised access, loss or misuse. Access to candidate information is limited to the people who need it, and our systems are reviewed regularly to make sure they remain secure.",
    "We do not make hiring decisions based solely on automated processing. Where we use tools to help us review applications, a member of our team always reviews the outcome and makes the final decision.",
    "If you are offered a role, we may carry out pre-employment checks, such as verifying your identity, your right to work, your qualifications and your employment history. We will tell you before any checks are carried out and explain what they involve.",
    "Equal opportunity monitoring information is optional. If you choose to provide it, we use it only to review the effectiveness of our diversity and inclusion efforts, and it is kept separately from your application and never used in hiring decisions.",
    "If you have any questions about this notice or how we handle your information, or if you would like to exercise any of your rights, please contact our data protection team through the contact details on our careers site. You also have the right to lodge a complaint with your local data protection authority.",
    "We may update this notice from time to time to reflect changes in our practices or in the law. The latest version will always be available on our careers site, and we will tell you about any significant changes that affect how we use your information.",
    "California residents may have additional rights under the California Consumer Privacy Act, as amended by the California Privacy Rights Act, including the right to know what categories of personal information we collect and the purposes for which we use them. We do not sell or share candidate personal information for cross-context behavioural advertising.",
    "Residents of the European Economic Area and the United Kingdom are protected by the General Data Protection Regulation and equivalent national laws. Our representative in the region can be contacted through the details on our careers site for any questions relating to these laws.",
    "Candidates in India are protected by the Digital Personal Data Protection Act. We process your personal data only for the lawful purpose of recruitment, with your consent where required, and you may contact our grievance officer with any concerns about how your data is handled.",
]
PAY_TRANSPARENCY = [
    "The salary range shown reflects the minimum and maximum target for new hires in this role across all US locations. Individual pay is determined by work location and additional factors, including job-related skills, experience and relevant education or training.",
    "In addition to base salary, this role may be eligible for an annual bonus, equity and a full range of benefits. Your recruiter can share more about the specific salary range for your preferred location during the hiring process.",
    "We are committed to fair and equitable pay. Our compensation ranges are reviewed every year against market data, and we do not negotiate based on previous salary.",
    "Colorado, New York, Washington and California applicants: the pay range for this role in your location is available on request from our recruiting team, in line with local pay transparency laws.",
]
MODE_LINES = {
    "remote": ["This role is fully remote within {country_name}.",
               "This is a remote position; you can work from anywhere in {country_name}.",
               "Remote (within {country_name}), with occasional travel for team offsites.",
               "You can work remotely from home, and we meet in person once a quarter."],
    "hybrid": ["This is a hybrid role based in {city}, with three days a week in the office.",
               "Hybrid: two to three days a week in our {city} office.",
               "We work in a hybrid model, spending Tuesdays and Thursdays together in the office.",
               "This role is hybrid, with a flexible mix of office and home working from {city}."],
    "on_site": ["This is an on-site role at our {city} office, five days a week.",
                "This position is on-site in {city}.",
                "You will be based on-site at our {city} facility.",
                "The role is on-site, working from our office in {city} Monday to Friday."],
}
MULTI_CITY = ["This role can be based in {cities}.", "We are hiring for this position in {cities}.",
              "Open to candidates in {cities}."]
VISA_LINES = {
    "yes": ["We are able to sponsor visas for this role.", "Visa sponsorship is available for this position.",
            "We sponsor work visas and support relocation for the right candidate."],
    "no": ["We are unable to sponsor visas for this role; candidates must already have the right to work in {country_name}.",
           "This position does not offer visa sponsorship.",
           "Applicants must be authorised to work in {country_name}; we cannot sponsor a visa now or in the future."],
    "maybe": ["Visa sponsorship may be available for exceptional candidates.",
              "We consider visa sponsorship on a case-by-case basis."],
}
UK_VISA = "Sponsorship under the Skilled Worker visa route is available for this role."
APPLY = [
    "To apply, submit your CV through our careers site and tell us briefly why this role interests you.",
    "Please apply with your CV; a cover letter is optional.",
    "If this sounds like you, we would love to hear from you.",
    "Applications are reviewed on a rolling basis, so we encourage you to apply early.",
    "We read every application and aim to respond within two weeks.",
    "Not sure you meet every requirement? Apply anyway and tell us what you would bring.",
]
FIRST90 = [
    "Within your first month, you will have met {stakeholder} and learned how {domain} works today.",
    "By the end of your first quarter, you will have shipped your first improvement to {domain}.",
    "Within three months, you will own the {cadence} review of {metric}.",
    "Within six months, you will be leading a project that improves {metric} across the business.",
    "You will have built a clear plan for {domain} and agreed it with {stakeholder}.",
    "You will be the person the team turns to for questions about {skill}.",
    "You will have completed our onboarding programme and paired with colleagues across the {team} team.",
    "You will have identified the biggest opportunities in {domain} and started on the first of them.",
]
OPENING = [
    "{company} is hiring a {title} to join our {team} team.",
    "Job title: {title}",
    "Position: {title} ({team})",
    "Join {company} as a {title}.",
]
SYNONYMS = [("Design, build", "Build"), ("Work closely with", "Partner with"), ("Improve", "Increase"),
            ("Strong", "Solid"), ("Excellent", "Strong"), ("Ability to", "Able to"), ("Experience with", "Experience using"),
            ("Own ", "Take ownership of "), ("clear", "concise"), ("help", "support"), ("across", "throughout"),
            ("and", "&"), ("team", "group"), ("Drive", "Lead"), ("ensure", "make sure"), ("high", "strong")]

# Pay: US base salary in thousands of dollars for a mid-level hire, and India in lakh rupees per year. The UK, the
# euro area and Singapore are derived from the US figure.
PAY_US = {"software": 150, "data": 145, "hardware": 140, "finance": 95, "healthcare": 85, "sales": 90,
          "operations": 80, "legal": 140, "design": 120, "marketing": 100, "people": 85}
PAY_IN = {"software": 22, "data": 20, "hardware": 16, "finance": 12, "healthcare": 7, "sales": 10, "operations": 9,
          "legal": 14, "design": 16, "marketing": 11, "people": 9}
LEVEL_MULT = {"junior": 0.7, "mid": 1.0, "senior": 1.3, "lead": 1.65}
LEVEL_PREFIX = {"junior": ["Junior ", "Associate ", "Graduate ", ""], "mid": ["", "", ""],
                "senior": ["Senior ", "Senior ", "Sr. "], "lead": ["Lead ", "Staff ", "Principal ", "Head of "]}
PAY_PROB = {"us": 0.55, "uk": 0.45, "eu": 0.35, "india": 0.2, "sg": 0.25}

_FMT = string.Formatter()
_SYNONYMS = [(re.compile(r"\b" + re.escape(x.strip()) + r"\b"), y.strip()) for x, y in SYNONYMS]
_MONEY_RE = re.compile(r"[$€£₹]|\bSGD\b|\bRs\.|\bLPA\b")
_YEARS_RE = re.compile(r"\b\d{1,2}\s*\+?\s*(?:-\s*\d{1,2}\s*\+?\s*)?(?=\s*years?\b)")
_BAD_WS = re.compile(r"[\t\r\f\v]")
_MODE_RE = re.compile(r"\b(?:remote|remotely|hybrid|on-site)\b", re.I)


def _compile(templates):
    """Each template with the slot names it uses, so filling one draws only what it needs."""
    return [(t, tuple(f for _, f, _, _ in _FMT.parse(t) if f)) for t in templates]


T_ABOUT, T_INTRO, T_TEAM, T_RESP, T_REQ, T_NICE, T_YEARS, T_OPEN, T_FIRST90 = (
    _compile(x) for x in (ABOUT, INTRO, TEAM, RESP, REQ, NICE, YEARS_LINES, OPENING, FIRST90))


def _fill(r: random.Random, tpl, ctx: dict) -> str:
    text, fields = tpl
    if not fields:
        return text
    kw = {}
    for f in fields:
        if f in kw:
            continue
        v = ctx[f]
        if isinstance(v, (list, tuple)):
            v = v[int(r.random() * len(v))]
            if f in ("skill2", "skill3", "stakeholder2", "metric2") and v in kw.values():
                v = ctx[f][int(r.random() * len(ctx[f]))]
        kw[f] = v
    return text.format(**kw)


def _sample(r: random.Random, pool, k: int) -> list:
    """k distinct items in draw order; random.sample is several times slower and this runs millions of times."""
    n = len(pool)
    if k * 3 > n:
        return r.sample(pool, k)
    out, seen = [], set()
    while len(out) < k:
        i = int(r.random() * n)
        if i not in seen:
            seen.add(i)
            out.append(pool[i])
    return out


def _sentences(r, pool, ctx, k) -> list:
    return [_fill(r, t, ctx) for t in _sample(r, pool, k)]


def _inr(n: int) -> str:
    """12,00,000: Indian digit grouping."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


# ---------------------------------------------------------------------------------------------------------------------
# Employers
# ---------------------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=4)
def _names(seed: int) -> tuple:
    """Every employer name, in a seed-dependent order. Taking the first n keeps names the same for any n."""
    pairs = [(a, b) for a in NAME_A for b in NAME_B]
    random.Random(f"names:{seed}").shuffle(pairs)
    return tuple(pairs)


@lru_cache(maxsize=None)
def _employer(seed: int, idx: int) -> dict:
    """One employer's profile and its standard paragraphs, the same in every posting it makes."""
    r = random.Random(f"employer:{seed}:{idx}")
    pairs = _names(seed)
    a, b = pairs[idx % len(pairs)]
    region = r.choices(list(REGIONS), weights=[v["weight"] for v in REGIONS.values()])[0]
    form = r.choice(LEGAL_FORMS[region])
    name = f"{a} {b}" + (f" {form}" if form and form != b else "")
    if idx >= len(pairs):
        name += f" {idx // len(pairs) + 1}"
    ind_key = r.choice(list(INDUSTRIES))
    ind = INDUSTRIES[ind_key]
    reg = REGIONS[region]
    hq_city, hq_state = r.choice(reg["cities"])
    country = reg["country"] or hq_state
    offices = [(c, s, region) for c, s in r.sample(reg["cities"], min(len(reg["cities"]), r.randint(1, 5)))]
    if (hq_city, hq_state, region) not in offices:
        offices.insert(0, (hq_city, hq_state, region))
    if r.random() < 0.2:                    # a multinational with offices in a second region
        other = r.choice([k for k in REGIONS if k != region])
        offices += [(c, s, other) for c, s in r.sample(REGIONS[other]["cities"],
                                                        min(len(REGIONS[other]["cities"]), r.randint(1, 3)))]
    colon = r.random() < 0.3
    headings = {}
    for sec, opts in HEADINGS.items():
        h = r.choice(opts).format(company=name)
        headings[sec] = h + ":" if colon and not h.endswith(":") else h
    bullet = r.choices(["• ", "- ", "* ", "", "– ", "· "], weights=[30, 30, 8, 22, 5, 5])[0]
    currency = {"us": "$", "uk": "£", "eu": "€", "india": "₹", "sg": "SGD "}[region]
    ctx = {
        "company": name, "industry": ind["label"], "mission": ind["missions"], "product": ind["products"],
        "customers": ind["customers"], "hq": hq_city, "year": str(r.randint(1985, 2022)),
        "year2": str(r.randint(2016, 2025)), "employees": f"{r.choice([40, 80, 120, 250, 500, 900, 1500, 3000, 8000, 20000]):,}",
        "countries": str(r.randint(2, 60)), "users": f"{r.choice([10, 50, 200, 800])},000",
        "n_awards": str(r.randint(2, 6)), "n_offices": str(len(offices)), "country_name": country,
        "series": r.choice("ABCDE"), "languages": str(r.randint(3, 30)), "n_decades": str(r.randint(2, 9)),
        "mission_verb": MISSION_VERBS,
    }
    # About: two to four paragraphs, each one line of two to four sentences.
    about_pool = r.sample(T_ABOUT, 14)
    about, i = [], 0
    for _ in range(r.choices([1, 2, 3, 4], weights=[5, 25, 45, 25])[0]):
        k = r.randint(2, 4)
        about.append(" ".join(_fill(r, t, ctx) for t in about_pool[i:i + k]))
        i += k
    # Benefits: region-flavoured amounts, six to twelve bullets.
    bctx = {"equity": "equity" if region in ("us", "uk", "eu") else "ESOPs" if region == "india" else "stock options",
            "leave": str(r.choice([20, 24, 25, 28, 30])), "sabbatical": str(r.choice([3, 4, 5])),
            "learning": {"us": "$1,500", "uk": "£1,000", "eu": "€1,200", "india": "₹50,000", "sg": "SGD 1,500"}[region]}
    benefits = [bullet + b.format(**bctx) for b in r.sample(BENEFITS, r.randint(7, 15))]
    # Many employers copy the same equal-opportunity paragraph; a few add their own sentence.
    eeo = [EEO[r.choices(range(len(EEO)), weights=[6, 5, 6, 3, 4, 3, 3, 2, 2, 2, 3, 2])[0]].format(company=name)]
    if r.random() < 0.5:
        eeo.append(r.choice(EEO_EXTRA))
    if r.random() < 0.4:
        eeo.insert(0, headings["eeo"])
    # The long tail: some employers append values, a hiring process and a full privacy notice to every posting.
    tail = []
    extra = r.choices([0, 1, 2], weights=[70, 22, 8])[0]
    if extra >= 1:
        tail += [headings["values"]] + [bullet + v for v in r.sample(VALUES, r.randint(4, 7))]
        if r.random() < 0.6:
            tail += [headings["process"]] + [bullet + p for p in PROCESS[:r.randint(4, 8)]]
    if extra >= 2:
        tail += [headings["privacy"]] + [p.format(company=name) for p in r.sample(PRIVACY, r.randint(4, len(PRIVACY)))]
    pay_notes = r.sample(PAY_TRANSPARENCY, r.randint(1, 3)) if region == "us" and r.random() < 0.5 else []
    families = [f for f, w in ind["families"].items() if w]
    return {
        "idx": idx, "name": name, "region": region, "industry": ind_key, "hq": hq_city, "country": country,
        "offices": offices, "bullet": bullet, "headings": headings, "heading_set": frozenset(headings.values()),
        "about": about, "about_last": r.random() < 0.25, "benefits": benefits, "eeo": eeo, "tail": tail,
        "pay_notes": pay_notes, "currency": currency, "pay_prob": min(0.95, PAY_PROB[region] * r.uniform(0.3, 1.8)),
        "mode": r.choices(["remote", "hybrid", "on_site"], weights=[r.random(), 2 * r.random(), 1.5 * r.random()])[0],
        "mode_prob": r.uniform(0.3, 1.0), "visa": r.choices(["yes", "no", "maybe"], weights=[3, 5, 2])[0],
        "visa_prob": r.uniform(0.0, 0.6), "apply_prob": r.uniform(0.0, 0.6), "opening_prob": r.uniform(0.0, 0.5),
        "families": families, "family_weights": [ind["families"][f] for f in families], "ctx": ctx,
    }


def _location(city, state, region) -> str:
    if region == "sg":
        return "Singapore"
    if region == "eu":
        return f"{city}, {state}"
    return f"{city}, {state}, {REGIONS[region]['country']}"


# ---------------------------------------------------------------------------------------------------------------------
# Roles and their text
# ---------------------------------------------------------------------------------------------------------------------

def _role_ctx(meta: dict, emp: dict) -> dict:
    fam = FAMILIES[meta["family"]]
    ctx = dict(emp["ctx"])
    ctx.update({
        "title": meta["title"], "team": meta["team"], "skill": fam["skills"], "skill2": fam["skills"],
        "skill3": fam["skills"], "domain": fam["domains"], "stakeholder": fam["stakeholders"],
        "stakeholder2": fam["stakeholders"], "metric": fam["metrics"], "metric2": fam["metrics"],
        "artifact": fam["artifacts"], "cadence": ["weekly", "monthly", "quarterly", "fortnightly"],
        "family_label": meta["family"] if meta["family"] not in ("people", "operations") else
        {"people": "HR", "operations": "operations"}[meta["family"]],
        "n_team": str(4 + meta["id"] % 20), "n_small": str(2 + meta["id"] % 4),
        "other_city": [c for c, _, _ in emp["offices"]] if len(emp["offices"]) > 1 else ["our partner offices"],
        "city": meta["cities"][0][0],
    })
    return ctx


def _years_phrase(level: str, r: random.Random, avoid: str = "") -> str:
    opts = [y for y in YEARS_BY_LEVEL[level] + YEARS_BY_LEVEL[r.choice(list(YEARS_BY_LEVEL))] if y != avoid]
    return r.choice(opts)


def _pay_line(meta: dict, emp: dict, factor: float) -> str:
    """The role's pay line. Its format and base figures are fixed per role, so a pay edit changes only the numbers."""
    r = random.Random(f"pay:{meta['seed']}:{meta['id']}")
    mult = LEVEL_MULT[meta["level"]] * r.uniform(0.85, 1.2) * factor
    spread = r.uniform(1.15, 1.4)
    region = meta["cities"][0][2]
    fmt = r.randrange(4)
    if region == "india":
        lo = max(2, round(PAY_IN[meta["family"]] * mult))
        hi = max(lo + 1, round(lo * spread))
        return [f"CTC: ₹{lo}-{hi} LPA", f"Compensation: ₹{lo} - {hi} LPA (fixed) plus performance bonus.",
                f"Rs. {lo}-{hi} LPA depending on experience.",
                f"₹{_inr(lo * 100_000)} - ₹{_inr(hi * 100_000)} per annum."][fmt]
    base = PAY_US[meta["family"]] * mult
    if region == "us":
        if meta["family"] in ("healthcare", "operations") and fmt == 3:
            lo = round(base * 1000 / 2080)
            return f"${lo} - ${round(lo * spread)} per hour, depending on experience."
        lo = round(base / 5) * 5_000
        hi = round(lo * spread / 5_000) * 5_000
        return [f"The base salary range for this role is ${lo:,} - ${hi:,} per year.", f"Salary: ${lo:,} - ${hi:,}",
                f"${lo:,} - ${hi:,} + equity + benefits", f"US base pay range: ${lo:,} - ${hi:,} annually."][fmt]
    if region in ("uk", "eu"):
        cur = "£" if region == "uk" else "€"
        lo = round(base * 0.55)
        hi = round(lo * spread)
        return [f"{cur}{lo:,}k - {cur}{hi:,}k", f"Salary: {cur}{lo * 1000:,} - {cur}{hi * 1000:,} per annum plus benefits.",
                f"The salary for this position is {cur}{lo * 1000:,} – {cur}{hi * 1000:,} gross annually.",
                f"{cur}{lo}k - {cur}{hi}k depending on experience."][fmt]
    lo = round(base * 60 / 100) * 100
    return f"SGD {lo:,} - {round(lo * spread / 100) * 100:,} per month."


def _mode_line(mode: str, meta: dict, emp: dict, r: random.Random) -> str:
    return r.choice(MODE_LINES[mode]).format(city=meta["cities"][0][0], country_name=emp["country"])


def _role_text(meta: dict, variant: int = 0, payf: float = 1.0) -> str:
    """A role's full text. The employer's paragraphs come from its profile; the rest from a per-role generator, so
    a rewrite (variant + 1) replaces the role's own lines and keeps the employer's."""
    emp = _employer(meta["seed"], meta["emp"])
    r = random.Random(f"role:{meta['seed']}:{meta['id']}:{variant}")
    ctx = _role_ctx(meta, emp)
    H, B = emp["headings"], emp["bullet"]
    lines = []
    if r.random() < emp["opening_prob"]:
        lines.append(_fill(r, r.choice(T_OPEN), ctx))
    if not emp["about_last"]:
        lines += [H["about"]] + emp["about"]
    lines.append(H["role"])
    lines.append(" ".join(_sentences(r, T_INTRO, ctx, r.randint(2, 4))))
    if r.random() < 0.55:
        lines.append(" ".join(_sentences(r, T_TEAM, ctx, r.randint(1, 3))))
    size = r.random()           # about 3% of roles list far more duties than usual, a few of them very many
    long_role = size < 0.03
    n_resp = r.randint(40, len(T_RESP)) if size < 0.004 else r.randint(16, 34) if long_role else r.randint(6, 13)
    lines.append(H["resp"])
    lines += [B + s for s in _sentences(r, T_RESP, ctx, n_resp)]
    if r.random() < 0.3:
        lines.append(H["first90"])
        lines += [B + s for s in _sentences(r, T_FIRST90, ctx, 3)]
    lines.append(H["req"])
    req = []
    if r.random() < 0.8:
        yp = _years_phrase(meta["level"], r)
        req.append(_fill(r, r.choice(T_YEARS), dict(ctx, years=yp, min_years=re.match(r"\d+", yp).group(0))))
    req += _sentences(r, T_REQ, ctx, r.randint(12, 24) if long_role else r.randint(5, 10))
    lines += [B + s for s in req]
    if r.random() < 0.55:
        lines.append(H["nice"])
        lines += [B + s for s in _sentences(r, T_NICE, ctx, r.randint(2, 5))]
    loc = []
    if r.random() < emp["mode_prob"]:
        mode = emp["mode"] if r.random() < 0.8 else r.choice(list(MODE_LINES))
        loc.append(_mode_line(mode, meta, emp, r))
    if len(meta["cities"]) > 1:
        names = [c for c, _, _ in meta["cities"]]
        loc.append(r.choice(MULTI_CITY).format(cities=", ".join(names[:-1]) + " or " + names[-1]))
    if r.random() < emp["visa_prob"]:
        loc.append(UK_VISA if meta["cities"][0][2] == "uk" and emp["visa"] == "yes" and r.random() < 0.5
                   else r.choice(VISA_LINES[emp["visa"]]).format(country_name=emp["country"]))
    if loc:
        lines += [H["loc"]] + loc
    if r.random() < emp["pay_prob"]:
        lines += [H["pay"], _pay_line(meta, emp, payf)] + emp["pay_notes"]
    lines += [H["ben"]] + emp["benefits"]
    if emp["about_last"]:
        lines += [H["about"]] + emp["about"]
    lines += emp["tail"]
    if r.random() < emp["apply_prob"]:
        lines.append(r.choice(APPLY))
    lines += emp["eeo"]
    return _join(lines)


def _join(lines) -> str:
    """Lines to a stored text: what description_store.normalise() would keep, cut on a line at the cap."""
    text = "\n".join(ln for ln in lines if ln)
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rsplit("\n", 1)[0]
    return text


def corpus(n_postings: int, seed: int = 0, n_employers: int | None = None) -> list:
    """`n_postings` synthetic postings, the same for the same arguments.

    Each is a dict: fingerprint (40 hex), company, title, location, target_id (the employer's board) and text.
    About 16% of postings repeat another posting's text word for word: the same role posted for several cities
    by the same employer. Keys starting with "_" are the generator's own state, used by edit_day()."""
    r = random.Random(f"corpus:{seed}")
    if n_employers is None:
        n_employers = max(1, round(n_postings / POSTINGS_PER_EMPLOYER))
    # Group sizes first (how many cities each role is posted for), so the number of roles is known.
    sizes, total = [], 0
    while total < n_postings:
        k = 1
        if r.random() < MULTI_CITY_SHARE:
            k = 2
            while k < 10 and r.random() < 0.42:
                k += 1
        k = min(k, n_postings - total)
        sizes.append(k)
        total += k
    # Every employer gets one role, then the rest by a Zipf-Mandelbrot weight: a few big boards, a long tail.
    n_roles = len(sizes)
    cum, acc = [], 0.0
    for i in range(n_employers):
        acc += 1.0 / (i + 20) ** 1.05
        cum.append(acc)
    emps = list(range(min(n_employers, n_roles)))
    emps += r.choices(range(n_employers), cum_weights=cum, k=n_roles - len(emps))
    r.shuffle(emps)
    postings, idx = [], 0
    for rid, (k, e) in enumerate(zip(sizes, emps)):
        emp = _employer(seed, e)
        family = r.choices(emp["families"], weights=emp["family_weights"])[0]
        level = r.choices(list(LEVEL_MULT), weights=[20, 35, 30, 15])[0]
        fam = FAMILIES[family]
        base = r.choice(fam["titles"])
        prefix = r.choice(LEVEL_PREFIX[level])
        if prefix == "Head of ":
            title = "Head of " + r.choice(fam["teams"])
        elif "Manager" in base or "Head" in base:
            title = ("Senior " if level in ("senior", "lead") else "") + base
        else:
            title = prefix + base
        home = [o for o in emp["offices"] if o[2] == emp["region"]]
        pool = home if k <= len(home) else home + [(c, s, emp["region"]) for c, s in REGIONS[emp["region"]]["cities"]
                                                  if (c, s, emp["region"]) not in home]
        if k == 1 and len(emp["offices"]) > len(home) and r.random() < 0.15:
            pool = emp["offices"]
        cities = r.sample(pool, min(k, len(pool)))
        meta = {"seed": seed, "id": rid, "emp": e, "family": family, "level": level, "title": title,
                "team": r.choice(fam["teams"]), "cities": cities}
        text = _role_text(meta)
        for j in range(k):
            c = cities[j % len(cities)]
            postings.append({
                "fingerprint": hashlib.sha1(f"{seed}:{idx}".encode()).hexdigest(),
                "company": emp["name"], "title": title, "location": _location(*c),
                "target_id": 10_000 + e, "text": text,
                "_meta": meta, "_variant": 0, "_payf": 1.0, "_prev": None,
            })
            idx += 1
    return postings


# ---------------------------------------------------------------------------------------------------------------------
# Edits
# ---------------------------------------------------------------------------------------------------------------------

EDIT_KINDS = ["tweak", "pay", "years", "mode", "layout", "rewrite", "revert"]
EDIT_WEIGHTS = [55, 12, 8, 5, 8, 7, 5]


def _section(lines, emp, key):
    """(first, end) line indexes of a section's content, or None when the posting has no such heading."""
    h = emp["headings"][key]
    try:
        i = lines.index(h)
    except ValueError:
        return None
    j = i + 1
    while j < len(lines) and lines[j] not in emp["heading_set"]:
        j += 1
    return i + 1, j


def _insert_before_benefits(lines, emp, new):
    i = lines.index(emp["headings"]["ben"]) if emp["headings"]["ben"] in lines else len(lines)
    lines[i:i] = new


def _tweak(lines, meta, emp, r) -> None:
    ctx = _role_ctx(meta, emp)
    B = emp["bullet"]
    for _ in range(r.randint(1, 3)):
        key = "resp" if r.random() < 0.6 else "req"
        sec = _section(lines, emp, key)
        if not sec or sec[1] - sec[0] < 1:
            continue
        a, b = sec
        op = r.choices(["reword", "add", "remove"], weights=[50, 28, 22])[0]
        pool = T_RESP if key == "resp" else T_REQ
        if op == "remove" and b - a > 3:
            del lines[r.randrange(a, b)]
        elif op == "add":
            lines.insert(r.randint(a, b), B + _fill(r, r.choice(pool), ctx))
        else:
            i = r.randrange(a, b)
            old = lines[i]
            hits = [(rx, y) for rx, y in _SYNONYMS if rx.search(old)]
            if hits and r.random() < 0.6:
                rx, y = r.choice(hits)
                lines[i] = rx.sub(y, old, count=1)
            else:
                lines[i] = B + _fill(r, r.choice(pool), ctx)


def _pay(lines, meta, emp, posting, r) -> None:
    sec = _section(lines, emp, "pay")
    if sec and r.random() < 0.1:                        # pay taken off the posting
        a, b = sec
        del lines[a - 1:b]
        return
    f = posting["_payf"] * r.choice([0.9, 0.95, 1.05, 1.08, 1.1, 1.15])
    posting["_payf"] = f
    line = _pay_line(meta, emp, f)
    if sec:
        lines[sec[0]] = line
    else:
        _insert_before_benefits(lines, emp, [emp["headings"]["pay"], line])


def _years(lines, meta, emp, r) -> bool:
    sec = _section(lines, emp, "req")
    if not sec:
        return False
    for i in range(*sec):
        m = _YEARS_RE.search(lines[i])
        if m:
            cur = m.group(0).strip().replace(" ", "")
            new = _years_phrase(meta["level"], r, avoid=cur)
            lines[i] = lines[i][:m.start()] + new + " " + lines[i][m.end():].lstrip(" ")
            return True
    ctx = _role_ctx(meta, emp)
    yp = _years_phrase(meta["level"], r)
    lines.insert(sec[0], emp["bullet"] + _fill(r, r.choice(T_YEARS), dict(ctx, years=yp,
                                                                           min_years=re.match(r"\d+", yp).group(0))))
    return True


def _mode(lines, meta, emp, r) -> None:
    sec = _section(lines, emp, "loc")
    if sec:
        for i in range(*sec):
            m = _MODE_RE.search(lines[i])
            if m:
                cur = {"remote": "remote", "remotely": "remote", "hybrid": "hybrid"}.get(m.group(0).lower(), "on_site")
                lines[i] = _mode_line(r.choice([k for k in MODE_LINES if k != cur]), meta, emp, r)
                return
        lines.insert(sec[0], _mode_line(r.choice(list(MODE_LINES)), meta, emp, r))
        return
    _insert_before_benefits(lines, emp, [emp["headings"]["loc"], _mode_line(r.choice(list(MODE_LINES)), meta, emp, r)])


def _layout(lines, emp, r) -> bool:
    """Same words, different line breaks: two bullets run onto one line, or a paragraph split after a sentence."""
    heads = emp["heading_set"]
    merges = [i for i in range(len(lines) - 1) if lines[i] not in heads and lines[i + 1] not in heads]
    splits = [i for i, ln in enumerate(lines) if ln not in heads and ". " in ln]
    if merges and (not splits or r.random() < 0.55):
        i = r.choice(merges)
        lines[i:i + 2] = [lines[i] + " " + lines[i + 1]]
        return True
    if splits:
        i = r.choice(splits)
        cuts = [m.end() for m in re.finditer(r"\. ", lines[i])]
        c = r.choice(cuts)
        lines[i:i + 1] = [lines[i][:c - 1], lines[i][c:]]
        return True
    return False


def _apply(kind, text, posting, r):
    """The text after one edit of `kind`, and the kind actually made (a revert with nothing to revert is a tweak)."""
    meta = posting["_meta"]
    emp = _employer(meta["seed"], meta["emp"])
    if kind == "revert":
        if posting["_prev"] and posting["_prev"] != text:
            return posting["_prev"], kind
        kind = "tweak"
    if kind == "rewrite":
        posting["_variant"] += 1
        return _role_text(meta, posting["_variant"], posting["_payf"]), kind
    lines = text.split("\n")
    if kind == "pay":
        _pay(lines, meta, emp, posting, r)
    elif kind == "years":
        if not _years(lines, meta, emp, r):
            kind = "tweak"
            _tweak(lines, meta, emp, r)
    elif kind == "mode":
        _mode(lines, meta, emp, r)
    elif kind == "layout":
        if not _layout(lines, emp, r):
            kind = "tweak"
            _tweak(lines, meta, emp, r)
    else:
        _tweak(lines, meta, emp, r)
    return _join(lines), kind


def edit_day(postings: list, day: int, rate: float = 0.02, seed: int = 0) -> list:
    """The employer edits of one day: [(fingerprint, new_text)], with each posting's text updated in place.

    Edits are made per role: when an employer edits a role posted for several cities, every copy usually changes
    together (85%); otherwise one copy changes alone and stops matching the others. The kind is recorded in
    posting["last_edit"] (and the day in "last_edit_day"); the text before the edit is kept for a later revert."""
    r = random.Random(f"edit:{seed}:{day}")
    groups = {}
    for p in postings:
        groups.setdefault(p["_meta"]["id"], []).append(p)
    # A posting edited before is more likely to be edited again, and only it can be reverted. Its edit rate and its
    # chance of a revert are set so that overall about `rate` of roles change and about 5% of edits are reverts.
    hist = {gid for gid, ms in groups.items() if any(p["_prev"] for p in ms)}
    h = len(hist) / max(1, len(groups))
    p_hist = min(1.0, 3 * rate)
    p_new = max(rate * 0.3, (rate - h * p_hist) / (1 - h)) if h < 1 else 0.0
    p_rev = min(0.5, EDIT_WEIGHTS[-1] / 100 * rate / (h * p_hist)) if h else 0.0
    out = []
    for gid, members in groups.items():
        if r.random() >= (p_hist if gid in hist else p_new):
            continue
        if gid in hist and r.random() < p_rev:
            kind = "revert"
        else:
            kind = r.choices(EDIT_KINDS[:-1], weights=EDIT_WEIGHTS[:-1])[0]
        if len(members) > 1 and r.random() < 0.15:
            members = [r.choice(members)]
        gr = random.Random(f"edit:{seed}:{day}:{members[0]['fingerprint']}")
        done = {}               # (old text, previous text) -> the edit, so every copy gets the same one
        for p in members:
            old = p["text"]
            key = (old, p["_prev"] if kind == "revert" else None)
            if key not in done:
                new, made = _apply(kind, old, p, gr)
                done[key] = (new, made, p["_variant"], p["_payf"])
            new, made, p["_variant"], p["_payf"] = done[key]
            if new == old:
                continue
            p["_prev"] = old
            p["text"] = new
            p["last_edit"] = made
            p["last_edit_day"] = day
            out.append((p["fingerprint"], new))
    return out


# ---------------------------------------------------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------------------------------------------------

def stats(postings: list) -> dict:
    lens = sorted(len(p["text"]) for p in postings)
    distinct = {p["text"] for p in postings}
    counts = {}
    for p in postings:
        counts[p["text"]] = counts.get(p["text"], 0) + 1
    shared = sum(1 for p in postings if counts[p["text"]] > 1)
    q = statistics.quantiles(lens, n=10) if len(lens) > 1 else lens * 9
    return {"count": len(postings), "distinct_texts": len(distinct),
            "distinct_share": round(len(distinct) / max(1, len(postings)), 3),
            "postings_sharing_a_text": round(shared / max(1, len(postings)), 3),
            "median_chars": int(statistics.median(lens)), "p90_chars": int(q[8]), "max_chars": lens[-1],
            "min_chars": lens[0], "employers": len({p["company"] for p in postings})}


def boilerplate_share(postings: list) -> float:
    """Of the characters in employers' distinct texts (employers with two or more), the share in lines that appear
    in at least two of that employer's distinct texts."""
    by_emp = {}
    for p in postings:
        by_emp.setdefault(p["target_id"], set()).add(p["text"])
    shared = total = 0
    for texts in by_emp.values():
        if len(texts) < 2:
            continue
        seen = {}
        for t in texts:
            for ln in set(t.split("\n")):
                seen[ln] = seen.get(ln, 0) + 1
        for t in texts:
            for ln in t.split("\n"):
                total += len(ln) + 1
                if seen[ln] > 1:
                    shared += len(ln) + 1
    return shared / max(1, total)


def check(postings: list, sample: int | None = None) -> None:
    """Every text is what description_store.normalise() keeps, and long enough.

    normalise() itself takes about 0.2 ms a text (its whitespace pattern matches every space), so with `sample` it
    runs on that many texts and the rest get the same test written out: no tab-like characters, no double spaces,
    no blank or space-only lines, nothing to strip at either end."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
    from description_store import normalise
    texts = sorted({p["text"] for p in postings})
    full = set(random.Random("check").sample(range(len(texts)), min(sample, len(texts)))) if sample else None
    for i, t in enumerate(texts):
        assert MIN_CHARS <= len(t) <= MAX_CHARS, len(t)
        if full is None or i in full:
            assert normalise(t) == t, t[:200]
        else:
            assert t == t.strip() and "  " not in t and not _BAD_WS.search(t), t[:200]
            assert all(ln.strip() for ln in t.split("\n")), t[:200]


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 20_000
    t0 = time.perf_counter()
    ps = corpus(n)
    t1 = time.perf_counter()
    print(f"corpus({n:,}) in {t1 - t0:.1f}s")
    for k, v in stats(ps).items():
        print(f"  {k:26} {v:,}" if isinstance(v, int) else f"  {k:26} {v}")
    print(f"  {'same-employer boilerplate':26} {boilerplate_share(ps):.1%} of characters")
    check(ps)
    print("  every text passes normalise() unchanged and is 200-60,000 characters")
    t2 = time.perf_counter()
    for day in range(1, 6):
        changed = edit_day(ps, day)
        by_kind = {}
        fps = {fp for fp, _ in changed}
        for p in ps:
            if p["fingerprint"] in fps:
                by_kind[p["last_edit"]] = by_kind.get(p["last_edit"], 0) + 1
        print(f"day {day}: {len(changed):,} postings edited  " +
              "  ".join(f"{k} {by_kind.get(k, 0)}" for k in EDIT_KINDS))
    check(ps)
    print(f"5 edit days in {time.perf_counter() - t2:.1f}s; texts still pass normalise()")
    print(f"total {time.perf_counter() - t0:.1f}s")
