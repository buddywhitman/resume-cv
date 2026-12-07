"""Source of truth for scraper/data/programmes.json (built by build_programmes.py).

Tiers: level -> discipline -> programme (field) -> specialisation. A programme can be offered at
several levels, so one entry carries a `levels` map instead of one row per degree.

Provenance. The programme names come from published lists, fetched on SOURCES[*]["fetched"]:
  m  MAHE programme pages (https://www.manipal.edu/sitemap.xml lists 443 pages under
     /academics/programs/<programme>-<institute>; each slug names the institute that offers it).
  a  Amity University's course finder (https://www.amity.edu/course-list.aspx?fd=All, about 590
     distinct full-time titles across its Indian campuses).
  c  Common Indian and international programmes that neither site lists, added so a college that
     is neither MAHE nor Amity still finds its programme.
What is NOT in here: fees, seats, accreditation, per-campus availability, or syllabi. Taught
skills are a reviewed, generic reading of what each programme teaches (they are an editable
starting point, never a claim about one institution's syllabus); the upload path exists to
replace them with the institution's own documents.

Skills are written as people write them and resolved by build_programmes.py to the exact skill
keys the live index carries (hierarchical_tagger.extract_skills), so a skill with no live
vocabulary entry is reported at build time and never silently kept.

Levels: certificate, diploma (a PG diploma is a diploma with pg=True), ug, pg, doctoral.
"""

SOURCES = [
    {"id": "m", "name": "MAHE (Manipal Academy of Higher Education) programme pages",
     "url": "https://www.manipal.edu/sitemap.xml", "pattern": "https://www.manipal.edu/academics/programs/<programme>-<institute>",
     "fetched": "2026-12-06", "note": "443 programme pages; the page is rendered client-side, so the sitemap slugs were used."},
    {"id": "a", "name": "Amity University programme finder",
     "url": "https://www.amity.edu/course-list.aspx?fd=All", "fetched": "2026-12-06",
     "note": "Full-time courses across Indian campuses; durations as listed."},
    {"id": "c", "name": "Common Indian and international programmes (reviewed, no single URL)",
     "url": "", "fetched": "2026-12-06", "note": "Added where the two institutions publish nothing for the field."},
]

# MAHE institute codes as used in its URLs.
MAHE_UNITS = {
    "mit": "Manipal Institute of Technology (Manipal, Bengaluru)", "kmc": "Kasturba Medical College (Manipal, Mangalore)",
    "mcops": "Manipal College of Pharmaceutical Sciences", "mcods": "Manipal College of Dental Sciences",
    "mcon": "Manipal College of Nursing", "mchp": "Manipal College of Health Professions",
    "msls": "Manipal School of Life Sciences", "wgsha": "Welcomgroup Graduate School of Hotel Administration",
    "dod": "Department of Design", "msap": "Manipal School of Architecture and Planning",
    "mls": "Manipal Law School (Bengaluru)", "mic": "Manipal Institute of Communication",
    "msce": "Manipal School of Commerce and Economics", "dlhs": "Dept. of Liberal and Health Sciences (Bengaluru)",
    "psph": "Prasanna School of Public Health", "misha": "Manipal Institute of Social Sciences and Humanities",
    "miap": "Manipal Institute of Applied Physics", "msis": "Manipal School of Information Sciences",
    "mirm": "Manipal Institute of Regenerative Medicine", "cimr": "Centre for Integrative Medicine and Research",
    "dbms": "Dept. of Basic Medical Sciences", "dlis": "Dept. of Library and Information Sciences",
    "miv": "Manipal Institute of Virology", "mtmc": "Manipal Tata Medical College (Jamshedpur)",
    "icas": "International Centre for Applied Sciences",
}

# discipline id: (name, school group, default functions, default categories, shared skills)
DISCIPLINES = {
    "eng_cs": ("Computer science & IT", "Engineering & technology", ["engineering", "data_ai"], ["engineering/software", "data_ai/ai_ml", "engineering/security"],
               "python, sql, data structures and algorithms, git, linux administration, rest api design, unit testing"),
    "eng_elec": ("Electronics, electrical & communication", "Engineering & technology", ["engineering", "trades"], ["engineering/hardware", "engineering/core_eng"],
                 "circuit design, matlab, signal processing, embedded c"),
    "eng_mech": ("Mechanical, aerospace & automotive", "Engineering & technology", ["engineering", "operations"], ["engineering/core_eng", "operations/manufacturing"],
                 "autocad, solidworks, thermodynamics, matlab, gd&t"),
    "eng_civil": ("Civil, environmental & construction", "Engineering & technology", ["engineering", "trades"], ["engineering/core_eng", "trades/construction"],
                  "autocad, staad pro, revit, surveying, structural analysis"),
    "eng_chem": ("Chemical, materials & process", "Engineering & technology", ["engineering", "operations"], ["engineering/core_eng", "operations/manufacturing"],
                 "thermodynamics, heat transfer, fluid mechanics, matlab"),
    "eng_frontier": ("Space, energy & frontier technology", "Engineering & technology", ["engineering"], ["engineering/core_eng", "engineering/hardware"],
                     "matlab, python, signal processing"),
    "medicine": ("Medicine & surgery", "Medicine & health sciences", ["healthcare"], ["healthcare/physician"],
                 "patient assessment, patient care, electronic health records (ehr), bls, acls"),
    "dental": ("Dental sciences", "Medicine & health sciences", ["healthcare"], ["healthcare/allied_health", "healthcare/physician"],
               "patient care, infection control"),
    "nursing": ("Nursing & midwifery", "Medicine & health sciences", ["healthcare"], ["healthcare/nursing"],
                "nursing care, patient care, patient assessment, bls, infection control, wound care, iv cannulation"),
    "allied": ("Allied health & rehabilitation", "Medicine & health sciences", ["healthcare"], ["healthcare/allied_health", "healthcare/emergency"],
               "patient care, infection control, bls, electronic health records (ehr)"),
    "pharmacy": ("Pharmacy & pharmaceutical sciences", "Medicine & health sciences", ["healthcare"], ["healthcare/pharma"],
                 "pharmacovigilance, regulatory affairs, gmp, good clinical practice (gcp), clinical research"),
    "pubhealth": ("Public health & health management", "Medicine & health sciences", ["healthcare", "public"], ["healthcare/health_admin", "healthcare/public_health"],
                  "epidemiology, biostatistics, health informatics, hospital administration"),
    "life_sci": ("Life sciences, biotechnology & genomics", "Sciences", ["healthcare", "data_ai"], ["healthcare/biotech", "healthcare/pharma", "data_ai/research"],
                 "molecular biology, cell culture, pcr, lab techniques, bioinformatics"),
    "phys_sci": ("Physical sciences & mathematics", "Sciences", ["data_ai", "engineering"], ["data_ai/data", "data_ai/research"],
                 "python, matlab, statistics, sql"),
    "geo_env": ("Earth, environment & geospatial", "Sciences", ["engineering", "public"], ["engineering/core_eng", "public/development"],
                "qgis, arcgis, remote sensing, environmental impact assessment, python"),
    "law": ("Law", "Law", ["legal"], ["legal/counsel", "legal/compliance", "legal/litigation"],
            "legal research, legal writing, contract drafting & review, regulatory compliance"),
    "mgmt": ("Management & business", "Management & commerce", ["business", "finance", "operations", "product"], ["business/bd_strategy", "business/marketing", "business/sales", "operations/bizops"],
             "advanced excel, stakeholder management, market research, strategic planning, project management"),
    "commerce": ("Commerce, finance & accounting", "Management & commerce", ["finance"], ["finance/accounting", "finance/corpfin", "finance/tax", "finance/fin_ops"],
                 "advanced excel, accounting (gaap/ifrs), financial reporting, taxation, tally prime"),
    "design": ("Design (fashion, interior, product, UX)", "Design & architecture", ["design", "media"], ["design/product_design", "design/graphic", "design/industrial_design"],
               "figma, adobe creative suite, photoshop, illustrator, typography, prototyping"),
    "arch": ("Architecture & planning", "Design & architecture", ["design", "engineering", "public"], ["engineering/core_eng", "public/urban"],
             "autocad, revit, sketchup, rhino, bim"),
    "hospitality": ("Hospitality, culinary & tourism", "Hospitality & tourism", ["hospitality"], ["hospitality/hotel_ops", "hospitality/fnb", "hospitality/travel", "hospitality/events"],
                    "front desk & guest services, food & beverage service, guest relations, event planning & coordination"),
    "media": ("Media, communication, film & animation", "Media & arts", ["media", "design", "business"], ["media/journalism", "media/film_tv", "business/comms", "design/motion_video", "media/gaming"],
              "copywriting, content writing, social media strategy, adobe premiere pro, after effects"),
    "arts": ("Fine, performing & visual arts", "Media & arts", ["design", "media"], ["design/graphic", "media/film_tv", "design/photography"],
             "adobe creative suite, illustrator, photoshop"),
    "humanities": ("Humanities, social sciences & languages", "Liberal arts & social sciences", ["public", "education", "business", "media"], ["public/policy", "public/development", "education/higher_ed", "business/comms"],
                   "research methodology, qualitative research, policy analysis, content writing"),
    "psych": ("Psychology, counselling & social work", "Liberal arts & social sciences", ["healthcare", "education", "public", "people"], ["healthcare/allied_health", "education/school_teaching", "public/development", "people/hrbp"],
              "mental health assessment, qualitative research, survey design, care planning"),
    "education": ("Education & teacher training", "Education", ["education"], ["education/school_teaching", "education/higher_ed", "education/edu_admin"],
                  "curriculum design, lesson planning, classroom management, assessment design"),
    "agri": ("Agriculture, food & forestry", "Agriculture & food", ["operations", "healthcare", "public"], ["operations/manufacturing", "healthcare/biotech", "public/development"],
             "food safety, haccp, quality assurance (gxp), lab techniques"),
    "sports_wellness": ("Sports, yoga & wellness", "Wellness & sports", ["healthcare", "hospitality", "media"], ["healthcare/allied_health", "hospitality/beauty_wellness", "media/sports"],
                        "patient care, coaching"),
    "library": ("Library & information science", "Liberal arts & social sciences", ["education", "public"], ["education/higher_ed"], "data management, research methodology"),
}

# A field: (id, name, discipline, levels, sources, specialisations, skills, extra)
#   levels "ug:B.Tech:4;pg:M.Tech:2;doctoral:Ph.D:3"  (level:degree:years; years may be 0.5)
#   specialisations "A;B=skill,skill;C"  (= adds taught skills for that specialisation)
#   extra: dict(funcs=, cats=, mahe=[unit codes], aliases=[], pg_diploma=True)
F = []


def field(fid, name, disc, levels, src, spec="", skills="", **extra):
    F.append((fid, name, disc, levels, src, spec, skills, extra))


# ------------------------------------------------------------- Computer science & IT
field("cse", "Computer Science & Engineering", "eng_cs", "ug:B.Tech:4;pg:M.Tech:2;doctoral:Ph.D:3", "m,a",
      "Artificial Intelligence & Machine Learning=machine learning,pytorch,tensorflow,nlp,computer vision;Data Science=pandas,numpy,scikit-learn,tableau,spark;Cyber Security=penetration testing,siem,cryptography,network security;"
      "Cloud Computing=aws,azure,docker,kubernetes,terraform;DevOps=ci/cd,jenkins,docker,kubernetes,ansible;Full Stack Development=react,node.js,javascript,typescript,rest api design;"
      "Internet of Things=embedded c,arduino,raspberry pi;Blockchain;Fintech;Quantum Computing;Robotics;Data Analytics=sql,power bi,tableau,advanced excel;Business Systems;Software Engineering",
      "python, java, c++, javascript, sql, data structures and algorithms, design patterns, rest api design, linux administration, docker, aws, react, node.js, unit testing, git",
      mahe=["mit", "msis"], aliases=["CSE", "computer engineering", "computer science", "BE Computer Science"])
field("it", "Information Technology", "eng_cs", "ug:B.Tech:4;ug:B.Sc:3;pg:M.Sc:2", "m,a",
      "Graphics & Animation;Networks;Information Security", "python, java, sql, javascript, linux administration, rest api design, docker, aws, git, tcp/ip",
      aliases=["IT", "B.Sc IT", "information systems"])
field("ai_ds", "Artificial Intelligence & Data Science", "eng_cs", "ug:B.Tech:4;ug:B.Sc:3;pg:M.Sc:2;pg:M.Tech:2", "m,a",
      "Machine Learning=machine learning,scikit-learn,pytorch;Generative AI=llm,rag,prompt engineering,fine-tuning;Data Analytics=sql,power bi,tableau;Healthcare Informatics=electronic health records (ehr)",
      "python, sql, pandas, numpy, scikit-learn, pytorch, tensorflow, statistics, machine learning, nlp, computer vision, mlops, llm, tableau, power bi, spark",
      funcs=["data_ai", "engineering"], cats=["data_ai/ai_ml", "data_ai/data", "engineering/software"],
      aliases=["data science", "AI", "AIML", "analytics", "machine learning"])
field("cyber", "Cyber Security", "eng_cs", "ug:B.Tech:4;ug:B.Sc:3;pg:M.Tech:2;pg:M.Sc:2;diploma:PG Diploma:1", "m,a",
      "Network & Information Security;Digital Forensics=digital forensics;Cyber Law;Blockchain Security",
      "network security, penetration testing, vulnerability assessment, siem, incident response, cryptography, application security, linux administration, python, wireshark, owasp",
      cats=["engineering/security", "engineering/infra"], aliases=["information security", "cyber forensics"])
field("bca_mca", "Computer Applications", "eng_cs", "ug:BCA:3;pg:MCA:2", "m,a",
      "Data Science & AI;Cyber Security;Generative AI=llm,generative ai;Cloud & DevOps=aws,docker;Full Stack Development=react,node.js",
      "python, java, sql, javascript, html, data structures and algorithms, rest api design, git, linux administration",
      mahe=["mit"], aliases=["BCA", "MCA"])
field("embedded_vlsi", "Embedded Systems & VLSI", "eng_elec", "ug:B.Tech:4;pg:M.Tech:2", "m,a",
      "VLSI Design=verilog,systemverilog,vlsi,fpga;Embedded Systems=embedded c,rtos;Microelectronics;Semiconductor Technology and Instrumentation",
      "verilog, systemverilog, vhdl, vlsi, fpga, embedded c, rtos, circuit design, signal processing, python, matlab",
      cats=["engineering/hardware"], aliases=["VLSI", "semiconductor", "microelectronics"])

# ------------------------------------------------------------- Electronics, electrical
field("ece", "Electronics & Communication Engineering", "eng_elec", "ug:B.Tech:4;pg:M.Tech:2;doctoral:Ph.D:3", "m,a",
      "Electronics & Telecommunication;VLSI Design and Technology=vlsi,verilog;Communication Systems=rf design;Digital Electronics;Microelectronics",
      "embedded c, verilog, vhdl, vlsi, fpga, signal processing, circuit design, pcb design, matlab, rtos, rf design, arduino, python",
      cats=["engineering/hardware"], mahe=["mit", "msis"], aliases=["ECE", "electronics engineering", "telecommunication"])
field("eee", "Electrical & Electronics Engineering", "eng_elec", "ug:B.Tech:4;pg:M.Tech:2;doctoral:Ph.D:3", "m,a",
      "Electric Vehicle Technology=battery management systems,power electronics;Power Electronics & Drives=power electronics,motor control;Power Systems=power systems,etap;Instrumentation & Control=plc / scada",
      "power systems, plc / scada, motor control, power electronics, autocad electrical, circuit design, protection relays, etap, solar pv design, matlab",
      mahe=["mit"], aliases=["EEE", "electrical engineering"])
field("ee_cs", "Electrical & Computer Engineering", "eng_elec", "ug:B.Tech:4", "a", "", "python, c++, embedded c, circuit design, signal processing, matlab")
field("instrumentation", "Instrumentation & Industrial Automation", "eng_elec", "ug:B.Tech:4;pg:M.Tech:2", "m,c", "Industrial Automation & Robotics=plc / scada,robotics",
      "plc / scada, instrumentation calibration, motor control, matlab, circuit design", mahe=["mit"])
field("biomedical_eng", "Biomedical Engineering", "eng_elec", "ug:B.Tech:4;pg:M.Tech:2", "m,a", "Medical Informatics=electronic health records (ehr)",
      "circuit design, signal processing, matlab, medical device development, python, anatomy", funcs=["engineering", "healthcare"], cats=["engineering/hardware", "healthcare/biotech"], mahe=["mit"])

# ------------------------------------------------------------- Mechanical, aerospace, automotive
field("mech", "Mechanical Engineering", "eng_mech", "ug:B.Tech:4;pg:M.Tech:2;doctoral:Ph.D:3", "m,a",
      "Automation & Robotics=robotics & mechatronics;Thermal Sciences & Energy Systems=cfd,hvac design;Manufacturing Technology & Automation=cnc machining,lean manufacturing;Applied CFD=cfd,ansys;Computer Aided Analysis & Design=fea,ansys;Mechanical & Automation",
      "solidworks, autocad, catia, ansys, gd&t, cfd, fea, thermodynamics, cnc machining, six sigma, lean manufacturing, matlab, 3d printing, hvac design",
      mahe=["mit"], aliases=["mechanical", "ME"])
field("mechatronics", "Mechatronics & Robotics", "eng_mech", "ug:B.Tech:4;pg:M.Tech:2", "m,a", "Robotics & AI=machine learning;Robotics & IoT",
      "robotics & mechatronics, matlab, plc / scada, solidworks, embedded c, python, circuit design", mahe=["mit"], aliases=["robotics", "automation"])
field("aero", "Aerospace & Aeronautical Engineering", "eng_mech", "ug:B.Tech:4;pg:M.Tech:2", "m,a", "Avionics",
      "catia, ansys, cfd, matlab, aircraft structures, thermodynamics, solidworks", mahe=["mit"], aliases=["aeronautical", "avionics"],
      cats=["engineering/core_eng", "operations/maritime_aviation"])
field("auto", "Automobile Engineering", "eng_mech", "ug:B.Tech:4;pg:M.Tech:2", "m,a", "Electric Vehicles=battery management systems;Part-time for Working Professionals",
      "catia, solidworks, autocad, powertrain design, ansys, matlab, thermodynamics, gd&t", mahe=["mit"])
field("industrial_eng", "Industrial & Production Engineering / Engineering Management", "eng_mech", "ug:B.Tech:4;pg:M.Tech:2", "m,c", "Engineering Management;Project Management",
      "lean manufacturing, six sigma, supply chain planning, project management, advanced excel, root cause analysis (8d/5-why)", mahe=["mit"], aliases=["production", "engineering management"],
      funcs=["operations", "engineering"], cats=["operations/manufacturing", "operations/supply_chain"])
field("marine_eng", "Marine & Naval Engineering", "eng_mech", "ug:B.Tech:4", "c", "", "autocad, thermodynamics, fluid mechanics, matlab", cats=["operations/maritime_aviation"], funcs=["operations", "engineering"])

# ------------------------------------------------------------- Civil
field("civil_eng", "Civil Engineering", "eng_civil", "ug:B.Tech:4;pg:M.Tech:2;doctoral:Ph.D:3", "m,a",
      "Structural Engineering=staad pro,etabs;Construction Engineering & Management=primavera;Environmental Engineering;Geotechnical Engineering",
      "autocad civil 3d, staad pro, etabs, revit, bim, primavera, surveying, structural analysis, quantity estimation, concrete design, construction scheduling",
      mahe=["mit"], aliases=["civil"])
field("construction_mgmt", "Construction & Real Estate Management", "eng_civil", "ug:BBA;pg:MBA;pg:M.Tech:2;diploma:PG Diploma:1;certificate:Certificate:0.5", "a,c",
      "Construction Project Management=primavera;Construction Economics & Quantity Surveying=quantity estimation;Real Estate & Urban Infrastructure;Facilities Management",
      "primavera, quantity estimation, project management, advanced excel, bim, construction scheduling", funcs=["operations", "trades", "business"],
      cats=["trades/construction", "operations/facilities"], aliases=["real estate", "quantity surveying", "facilities management"])
field("urban_planning", "Urban & Regional Planning", "arch", "ug:B.Plan:4;pg:M.Plan:2;pg:M.Tech:2", "m,a", "Urban Design & Development;Transport Planning", "qgis, arcgis, autocad, remote sensing, urban planning, policy analysis", cats=["public/urban"], funcs=["public", "engineering"], mahe=["msap"])
field("environmental_eng", "Environmental Science & Engineering", "geo_env", "ug:B.Sc:3;ug:B.Tech:4;pg:M.Sc:2;pg:M.Tech:2", "m,a", "Environmental Health Safety & Management;Water Technology & Management;Environmental Biotechnology",
      "environmental impact assessment, esg reporting, life cycle assessment, qgis, python, hse management", cats=["public/development", "engineering/core_eng"], aliases=["environment", "sustainability"])

# ------------------------------------------------------------- Chemical, materials
field("chem_eng", "Chemical Engineering", "eng_chem", "ug:B.Tech:4;pg:M.Tech:2;doctoral:Ph.D:3", "m,a", "Process Engineering;Petroleum",
      "thermodynamics, heat transfer, fluid mechanics, pumps and compressors, gmp, hplc, six sigma, root cause analysis (8d/5-why), matlab, pressure vessel design, lean manufacturing", mahe=["mit"])
field("materials", "Materials Science & Nanotechnology", "eng_chem", "ug:B.Tech:4;ug:B.Sc:4;pg:M.Tech:2;pg:M.Sc:2", "m,a", "Nanomedicine;Materials & Devices;Photonics", "matlab, python, lab techniques, hplc, spectroscopy", aliases=["nanotechnology", "nanoscience"],
      cats=["engineering/core_eng", "data_ai/research"])
field("food_tech", "Food Science & Technology", "agri", "ug:B.Tech:4;ug:B.Sc:3;pg:M.Tech:2;pg:M.Sc:2", "m,a", "Food Processing;Food Biotechnology", "food safety, haccp, quality assurance (gxp), lab techniques, six sigma, hplc", aliases=["food technology"])

# ------------------------------------------------------------- Frontier
field("space_sci", "Space Science & Technology", "eng_frontier", "ug:B.Tech:4;pg:M.Sc:2;pg:M.Tech:2", "a", "Astrobiology & Space Sciences", "matlab, python, signal processing, aircraft structures, remote sensing")
field("nuclear", "Nuclear Science & Technology", "eng_frontier", "ug:B.Tech:4;pg:M.Sc:2", "a", "Medical Physics;Radiation Technology", "matlab, python, thermodynamics, radiation safety")
field("energy", "Renewable & Solar Energy", "eng_frontier", "ug:B.Tech:4;pg:M.Sc:2;pg:M.Tech:2", "a,c", "Solar & Alternate Energy=solar pv design;Electric Vehicle Technology=battery management systems",
      "solar pv design, power systems, pvsyst, matlab, thermodynamics", cats=["engineering/core_eng", "trades/electrical_trade"])
field("quantum", "Quantum Technologies", "eng_frontier", "pg:M.Sc:2;pg:M.Tech:2;ug:B.Tech:4", "a", "Quantum Communication;Quantum Sensors;Quantum Materials", "python, matlab, signal processing, linear algebra")
field("defence_tech", "Defence Technology", "eng_frontier", "ug:B.Tech:4;pg:M.Tech:2", "a", "", "matlab, python, signal processing, rf design", funcs=["engineering", "public"], cats=["public/defence", "engineering/core_eng"])

# ------------------------------------------------------------- Medicine
field("mbbs", "Medicine (MBBS)", "medicine", "ug:MBBS:5.5", "m,c", "", "patient assessment, patient care, electronic health records (ehr), bls, acls, ecg interpretation, emergency medicine",
      cats=["healthcare/physician", "healthcare/emergency"], mahe=["kmc", "mtmc"], aliases=["MBBS", "medicine"])
field("md_ms", "Postgraduate Medicine & Surgery (MD / MS / DM / MCh)", "medicine", "pg:MD:3;pg:MS:3;pg:DM:3;pg:MCh:3", "m,c",
      "General Medicine;General Surgery;Paediatrics;Obstetrics & Gynaecology;Orthopaedics;Anaesthesiology;Radiodiagnosis;Dermatology;Psychiatry;Ophthalmology;Otorhinolaryngology;Pathology;Microbiology;Pharmacology;Community Medicine;"
      "Emergency Medicine;Cardiology;Neurology;Nephrology;Neonatology;Medical Oncology;Radiation Oncology;Surgical Oncology;Urology;Plastic & Reconstructive Surgery;Neurosurgery;Cardiothoracic Surgery;Critical Care Medicine;Endocrinology;Gastroenterology",
      "patient assessment, patient care, electronic health records (ehr), clinical research, ecg interpretation, critical/icu care", cats=["healthcare/physician"], mahe=["kmc", "msls", "mtmc"], aliases=["MD", "MS", "DM", "MCh", "residency", "specialist"])
field("fellowship", "Clinical Fellowships", "medicine", "diploma:Fellowship:1", "m", "Interventional Radiology;Spine Surgery;Fetal Medicine;Glaucoma;Gynaecologic Oncology;Regional Anaesthesia;Advanced GI Endoscopy;Paediatric Haematology-Oncology;Head & Neck Oncology",
      "patient care, clinical research", cats=["healthcare/physician"], mahe=["kmc"])
field("ayush", "Ayush, Yoga & Integrative Medicine", "sports_wellness", "ug:B.Sc:3;pg:M.Sc:2;diploma:PG Diploma:1;certificate:Certificate:0.5", "m,a", "Yoga Therapy;Panchakarma;Siddha Varmam Therapy;Yoga Science",
      "patient care, physiotherapy, counselling, nutrition & dietetics", cats=["healthcare/allied_health", "hospitality/beauty_wellness"], mahe=["cimr"], aliases=["yoga", "ayurveda", "naturopathy"])

# ------------------------------------------------------------- Dental
field("dental", "Dental Surgery", "dental", "ug:BDS:5;pg:MDS:3;certificate:Certificate:0.5;diploma:PG Certificate:1", "m,c",
      "Orthodontics;Periodontology;Prosthodontics;Oral & Maxillofacial Surgery;Endodontics;Paediatric Dentistry;Oral Pathology;Public Health Dentistry;Oral Implantology;Aesthetic Dentistry;Laser Dentistry",
      "patient care, infection control, dental hygiene, sterile technique", mahe=["mcods"], aliases=["BDS", "MDS", "dentistry"])

# ------------------------------------------------------------- Nursing
field("nursing_prog", "Nursing", "nursing", "ug:B.Sc:4;pg:M.Sc:2;diploma:GNM:3;certificate:Post-Basic:2", "m,a,c",
      "Critical Care Nursing=critical/icu care;Emergency & Trauma Care;Medical-Surgical Nursing;Paediatric Nursing;Community Health Nursing;Mental Health Nursing;Nurse Practitioner in Critical Care",
      "nursing care, patient care, patient assessment, bls, acls, infection control, wound care, iv cannulation, medication reconciliation, electronic health records (ehr), care planning",
      mahe=["mcon"], aliases=["B.Sc Nursing", "GNM", "midwifery"])

# ------------------------------------------------------------- Allied health
field("physio", "Physiotherapy", "allied", "ug:BPT:5;pg:MPT:2", "m,a",
      "Musculoskeletal Sciences;Neurosciences;Cardiopulmonary Sciences;Paediatrics & Neonatal;Sports Sciences;Geriatrics;Obstetrics & Gynaecology;Oncological Sciences;Community Rehabilitation",
      "physiotherapy, patient assessment, patient care, rehabilitation, exercise prescription", mahe=["mchp"], aliases=["BPT", "MPT", "physical therapy"])
field("ot", "Occupational Therapy", "allied", "ug:BOT:5;pg:MOT:2", "m,a", "Neuroscience;Paediatrics & Neonatology;Mental Health;Hand Therapy;Geriatrics", "occupational therapy, patient assessment, care planning, rehabilitation", mahe=["mchp"])
field("mlt", "Medical Laboratory Science", "allied", "ug:B.Sc:4;pg:M.Sc:2;pg:MMLS:2", "m,a", "Medical Biochemistry;Medical Microbiology;Haematology & Immunohaematology",
      "clinical chemistry, haematology, microbiology, phlebotomy, lab techniques, quality assurance (gxp)", mahe=["mchp", "mtmc"], aliases=["MLT", "pathology technology"])
field("radiology_tech", "Medical Radiology & Imaging Technology", "allied", "ug:B.Sc:4;pg:M.Sc:2;ug:BRTT:4", "m,a", "Nuclear Medicine Technology;Radiation Therapy Technology;MRI & CT Technology=mri scanning,ct scanning;Ultrasound=ultrasound",
      "diagnostic imaging (radiology), ct scanning, mri scanning, ultrasound, patient care, infection control", mahe=["mchp", "kmc"], aliases=["radiography", "imaging"])
field("optometry", "Optometry & Vision Sciences", "allied", "ug:B.Optom:4;pg:M.Optom:2", "m,a", "", "patient assessment, patient care, optometry", mahe=["mchp", "mtmc"])
field("audio_slp", "Audiology & Speech-Language Pathology", "allied", "ug:B.Sc:4;pg:M.Sc:2", "m,a", "Audiology;Speech Language Pathology", "speech therapy, patient assessment, care planning, patient care", mahe=["mchp", "kmc"])
field("emergency_tech", "Emergency, Critical Care & Perfusion Technology", "allied", "ug:B.Sc:4;pg:M.Sc:2", "m", "Emergency Medical Technology;Anaesthesia & Operation Theatre Technology=anesthesiology,surgical assistance;Cardiac Catheterisation & Interventional Technology;Perfusion Technology;Dialysis Therapy=dialysis;Respiratory Therapy=ventilator management;Advanced Care Paramedics;Echocardiography",
      "bls, acls, patient care, critical/icu care, infection control, ecg interpretation", cats=["healthcare/emergency", "healthcare/allied_health"], mahe=["mchp", "kmc", "mtmc"], aliases=["paramedic", "OT technology"])
field("physician_assoc", "Physician Associate & Clinical Practice", "allied", "ug:B.Sc:4;pg:M.Sc:2", "m", "", "patient assessment, patient care, electronic health records (ehr), bls", mahe=["mchp", "kmc"])
field("health_info", "Health Information & Informatics", "pubhealth", "ug:B.Sc:3;pg:M.Sc:2", "m,a", "Health Information Management;Healthcare IT Management;Healthcare Informatics", "medical coding (icd-10/cpt), electronic health records (ehr), health informatics, sql, python",
      cats=["healthcare/health_admin"], funcs=["healthcare", "data_ai"], mahe=["mchp", "mtmc"], aliases=["medical records", "health IT"])
field("nutrition", "Nutrition & Dietetics", "allied", "ug:B.Sc:3;pg:M.Sc:2", "m,a", "Clinical Nutrition;Dietetics & Applied Nutrition;Sports Nutrition", "nutrition & dietetics, patient assessment, care planning, patient care", mahe=["mchp", "wgsha"], cats=["healthcare/allied_health"])
field("exercise_sci", "Exercise & Sports Science", "sports_wellness", "ug:B.Sc:3;pg:M.Sc:2;ug:B.P.Ed:2;pg:M.P.Ed:2", "m,a", "Sports Management;Sports Communication", "coaching, exercise prescription, patient assessment", mahe=["mchp", "msce"], cats=["media/sports", "healthcare/allied_health"])
field("prosthetics", "Prosthetics & Orthotics", "allied", "ug:B.Sc:4", "m", "", "patient assessment, patient care, rehabilitation", mahe=["mchp"])

# ------------------------------------------------------------- Pharmacy
field("pharm", "Pharmacy", "pharmacy", "ug:B.Pharm:4;pg:M.Pharm:2;ug:Pharm.D:6;diploma:D.Pharm:2;doctoral:Ph.D:3", "m,a",
      "Pharmaceutics;Industrial Pharmacy;Pharmaceutical Analysis=hplc;Pharmaceutical Chemistry;Pharmacology;Pharmacognosy / Phytopharmacy;Pharmacy Practice;Pharmaceutical Quality Assurance=quality assurance (gxp);Pharmaceutical Regulatory Affairs=regulatory affairs;Pharmaceutical Biotechnology;Pharmaceutical Technology",
      "pharmacovigilance, regulatory affairs, gmp, good clinical practice (gcp), clinical research, pharmacy dispensing, quality assurance (gxp), medical writing, drug discovery, hplc",
      mahe=["mcops"], aliases=["B.Pharm", "M.Pharm", "Pharm.D", "pharmacology"])
field("clin_research", "Clinical Research & Regulatory Affairs", "pharmacy", "ug:B.Sc:4;pg:M.Sc:2;certificate:Certificate:0.5;diploma:PG Diploma:1", "a,c", "Pharmacovigilance;Clinical Data Management=clinical data management;Regulatory Affairs",
      "clinical research, good clinical practice (gcp), pharmacovigilance, regulatory affairs, clinical trials management, medical writing, sas programming", cats=["healthcare/pharma"])

# ------------------------------------------------------------- Public health
field("public_health", "Public Health", "pubhealth", "ug:B.Sc:3;pg:MPH:2;pg:M.Sc:2;doctoral:Ph.D:3", "m,a", "Biostatistics=biostatistics,sas programming;Health Technology Assessment;Epidemiology;Health Economics", "epidemiology, biostatistics, public health surveillance, program evaluation, survey design, stata",
      cats=["healthcare/public_health", "public/development"], funcs=["healthcare", "public"], mahe=["psph"], aliases=["MPH"])
field("hosp_admin", "Hospital & Healthcare Administration", "pubhealth", "pg:MHA:2;pg:MBA:2;ug:BBA:3;pg:MD:3", "m,a", "", "hospital administration, health informatics, revenue cycle management, project management, advanced excel",
      cats=["healthcare/health_admin"], mahe=["psph"], aliases=["healthcare management"])

# ------------------------------------------------------------- Life sciences
field("biotech", "Biotechnology", "life_sci", "ug:B.Sc:3;ug:B.Tech:4;pg:M.Sc:2;pg:M.Tech:2;doctoral:Ph.D:3", "m,a", "Industrial Biotechnology;Medical Biotechnology;Environmental Biotechnology;Food Biotechnology;Plant Molecular Biology;Genome Engineering=crispr",
      "molecular biology, cell culture, pcr, elisa, western blot, hplc, bioinformatics, lab techniques, gmp", mahe=["msls", "mit"])
field("genomics", "Genetics, Genomics & Molecular Medicine", "life_sci", "ug:B.Sc:3;pg:M.Sc:2;diploma:PG Diploma:1", "m,a", "Molecular Medicine & Stem Cell Technologies;Genetic Counselling;Clinical Embryology;Reproductive Genetics;Translational Medicine;Molecular Cancer Biology",
      "molecular biology, genomics & ngs analysis, pcr, cell culture, bioinformatics, crispr, lab techniques", mahe=["msls", "mirm", "kmc"])
field("bioinformatics", "Bioinformatics & Computational Biology", "life_sci", "ug:B.Sc:3;ug:B.Tech:4;pg:M.Sc:2", "m,a", "Systems Biology;Biomolecular Physics", "bioinformatics, python, r, genomics & ngs analysis, sql, statistics",
      funcs=["data_ai", "healthcare"], cats=["healthcare/biotech", "data_ai/research"], mahe=["msls"], aliases=["bio informatics", "bio-informatics"])
field("microbio", "Microbiology, Virology & Immunology", "life_sci", "ug:B.Sc:3;pg:M.Sc:2", "m,a", "Medical Microbiology;Industrial Microbiology;Virology;Immunology", "microbiology, lab techniques, pcr, elisa, cell culture, good laboratory practice", mahe=["msls", "miv"])
field("biochem", "Biochemistry & Zoology/Botany", "life_sci", "ug:B.Sc:3;pg:M.Sc:2", "a,c", "Biochemistry;Zoology;Botany", "lab techniques, hplc, pcr, molecular biology")
field("neuro", "Neurosciences & Cognitive Science", "life_sci", "ug:B.Sc:4;pg:M.Sc:2", "m,a", "Cognitive Science;Neuroscience Technology;Translational Neuroscience", "python, statistics, research methodology, lab techniques, mental health assessment", cats=["data_ai/research", "healthcare/allied_health"], mahe=["mchp", "mirm"])
field("basic_med_sci", "Basic Medical Sciences (Anatomy, Physiology, Biochemistry)", "life_sci", "pg:M.Sc:2;ug:B.Sc:3", "m", "Anatomy;Physiology;Medical Biochemistry;Medical Pharmacology", "lab techniques, research methodology, histology", mahe=["kmc", "dbms"])

# ------------------------------------------------------------- Physical sciences & maths
field("physics", "Physics", "phys_sci", "ug:B.Sc:3;pg:M.Sc:2;doctoral:Ph.D:3", "m,a", "Applied Physics;Astrophysics;Photonics & Quantum Optics;Material Sciences;Nuclear Physics;Medical Physics;Radiation Technology", "python, matlab, statistics, lab techniques, signal processing", mahe=["miap"])
field("chemistry", "Chemistry", "phys_sci", "ug:B.Sc:3;pg:M.Sc:2;doctoral:Ph.D:3", "m,a", "Organic;Inorganic;Physical;Applied Chemistry;Molecular Chemistry", "hplc, lab techniques, spectroscopy, gmp, good laboratory practice", cats=["healthcare/pharma", "data_ai/research"], mahe=["mit"])
field("maths_stats", "Mathematics & Statistics", "phys_sci", "ug:B.Sc:3;pg:M.Sc:2;doctoral:Ph.D:3", "m,a", "Applied Mathematics & Computing;Statistics;Actuarial Science=actuarial modelling;Operations Research", "python, r, statistics, sql, matlab, time series forecasting",
      mahe=["mit"], aliases=["statistics", "maths", "actuarial"])
field("actuarial", "Actuarial Science", "phys_sci", "ug:B.Sc:3;pg:M.Sc:2", "a,c", "", "actuarial modelling, statistics, r, python, sql, advanced excel, risk management", funcs=["finance", "data_ai"], cats=["finance/insurance", "data_ai/data"])
field("geology_geo", "Geology, Geography & Geoinformatics", "geo_env", "ug:B.Sc:3;pg:M.Sc:2", "m,a", "Applied Geology;GIS & Remote Sensing;Geo-Informatics", "qgis, arcgis, remote sensing, gnss / gps surveying, python, spatial analysis", mahe=["mit"], aliases=["GIS", "geoinformatics"])
field("forensic", "Forensic Science", "life_sci", "ug:B.Sc:4;pg:M.Sc:2;ug:B.Com:4", "a", "Cyber Forensics=digital forensics;Forensic Psychology;Forensic Accounting=fraud detection", "digital forensics, lab techniques, research methodology, legal research", funcs=["legal", "healthcare"], cats=["legal/compliance", "healthcare/biotech"])

# ------------------------------------------------------------- Law
field("law_prog", "Law", "law", "ug:LL.B:3;ug:BA LL.B:5;ug:BBA LL.B:5;ug:B.Com LL.B:5;pg:LL.M:1;doctoral:Ph.D:3;diploma:PG Diploma:1", "m,a",
      "Business & Corporate Law;Constitutional Law;Criminal Law;Intellectual Property=intellectual property;Cyber Law & Cyber Security;Human Rights;Tax Law=tax law;Banking & Insurance Law;Construction Law & Arbitration=arbitration;International Investment & Commercial Arbitration;Data Privacy & Information Technology Law=privacy law (gdpr)",
      "legal research, legal writing, contract drafting & review, due diligence, corporate law, intellectual property, litigation support, regulatory compliance, westlaw, lexisnexis",
      mahe=["mls"], aliases=["LLB", "LLM", "legal", "BA LLB", "BBA LLB"])

# ------------------------------------------------------------- Management & commerce
field("mba", "Management (MBA / PGDM)", "mgmt", "pg:MBA:2;pg:PGDM:2;pg:Executive MBA:1;doctoral:Ph.D:3", "a,c",
      "Finance=financial modelling,valuation (dcf, comps);Marketing & Sales=crm (salesforce, hubspot),go-to-market strategy;Human Resources=talent acquisition,hris platforms;Business Analytics=sql,power bi,tableau,python;Operations & Supply Chain=supply chain planning;"
      "Banking Financial Services & Insurance;FinTech;Digital Marketing=seo,google ads,google analytics;Entrepreneurship;Healthcare & Hospital Management;Hospitality Management;Media Management;Agribusiness;Real Estate & Urban Infrastructure;Sustainability Management;Fashion Management;Advertising & PR;Logistics & Supply Chain Management",
      "financial modelling, market research, strategic planning, stakeholder management, product roadmapping, go-to-market strategy, crm (salesforce, hubspot), advanced excel, business case development, change management, project management",
      aliases=["MBA", "PGDM", "management", "business administration"])
field("bba", "Business Administration (BBA)", "mgmt", "ug:BBA:3;ug:BBA:4;ug:BBA-MBA Dual:5", "a,m",
      "Artificial Intelligence;Business Analytics=sql,power bi;Business Intelligence & Data Analytics;Banking Financial Services & Insurance;Banking & Finance;Digital Marketing=seo,google analytics;Marketing & Sales;Business Development;Family Business & Entrepreneurship;FinTech;Healthcare Management;Hospital & Healthcare Management;"
      "Hospitality Services & Events Management;Tourism Management;Sports Management;Real Estate & Urban Infrastructure;Fashion Business Management;Business Psychology;International Business",
      "advanced excel, accounting (gaap/ifrs), market research, business development, financial reporting, stakeholder management, project management, crm (salesforce, hubspot)",
      mahe=["msce"], aliases=["BBA", "business", "management undergraduate"])
field("supply_chain", "Supply Chain & Logistics", "mgmt", "pg:MBA:2;pg:M.Sc:2;diploma:PG Diploma:1;ug:BBA:3", "m,a", "", "supply chain planning, demand planning, warehouse management systems (wms), freight forwarding, strategic sourcing, advanced excel, sap mm",
      funcs=["operations"], cats=["operations/supply_chain"], mahe=["msce"], aliases=["logistics"])
field("biz_analytics", "Business Analytics & Data-driven Management", "mgmt", "ug:B.Com:3;pg:M.Sc:2;pg:MBA:2;diploma:Certificate:0.5", "m,a", "", "sql, power bi, tableau, python, advanced excel, statistics, r",
      funcs=["data_ai", "business", "finance"], cats=["data_ai/data", "product/biz_analysis", "business/bd_strategy"], mahe=["msce"])
field("marketing_comm", "Marketing, Advertising & Digital Marketing", "mgmt", "pg:MA:2;pg:MBA:2;ug:BBA:3;diploma:PG Diploma:1", "a,m", "Digital & Creative Marketing=seo,social media strategy;Advertising & PR;Public Relations & Event Management", "seo, google ads, social media strategy, content marketing, copywriting, google analytics, email marketing",
      funcs=["business", "media"], cats=["business/marketing", "business/comms"], mahe=["msce"])
field("hr", "Human Resources & Organisational Behaviour", "mgmt", "pg:MBA:2;pg:M.A.:2", "a,c", "Organisational Psychology", "talent acquisition, employee relations, hris platforms, performance management, labour law", funcs=["people"], cats=["people/hrbp", "people/recruiting"])
field("entrepreneurship", "Entrepreneurship & Innovation", "mgmt", "pg:MBA:2;ug:BBA:3", "a,c", "Family Business", "business case development, market research, financial modelling, go-to-market strategy", funcs=["business", "product"], cats=["business/bd_strategy"])
field("bcom", "Commerce (B.Com / M.Com)", "commerce", "ug:B.Com:3;ug:B.Com:4;pg:M.Com:2;doctoral:Ph.D:3", "m,a",
      "Banking & Finance;Capital Markets;Corporate Accounting;Corporate Secretaryship=company secretarial practice;Business Analytics;FinTech & Data Analytics;Financial Analytics;Finance & Accounting;Forensic Accounting=fraud detection;Banking & Capital Markets;Professional (CA/CMA integrated)",
      "advanced excel, accounting (gaap/ifrs), tally prime, gst, taxation, financial reporting, budgeting and forecasting, audit, sap fico, quickbooks, business development",
      mahe=["msce"], aliases=["B.Com", "M.Com", "commerce", "accounting"])
field("accounting_acca", "Accounting, Audit & Professional Qualifications (ACCA / CA / CMA / CFA)", "commerce", "ug:B.Com:4;pg:M.Com:2;certificate:Professional:2", "m,a,c", "ACCA Integrated=ifrs;Chartered Accountancy;Cost & Management Accounting", "ifrs, audit, taxation, financial reporting, advanced excel, internal audit, gst",
      cats=["finance/accounting", "finance/tax"], mahe=["msce"], aliases=["ACCA", "CA", "CMA", "CFA"])
field("economics", "Economics", "commerce", "ug:B.A.:3;ug:B.A.:4;ug:B.Sc:3;pg:M.A.:2;pg:M.Sc:2;doctoral:Ph.D:3", "m,a", "Business Economics;Financial Economics=financial modelling;Health Economics;Development Studies;Economics, Mathematics & Statistics", "stata, r, python, econometrics, statistics, advanced excel, policy analysis, research methodology",
      funcs=["finance", "data_ai", "public"], cats=["finance/research_fin", "data_ai/data", "public/policy"], mahe=["msce", "misha"])
field("banking_fin", "Banking, Financial Markets & FinTech", "commerce", "ug:B.Com:3;ug:BBA:3;pg:MBA:2;pg:M.Sc:2", "m,a", "Capital Markets=valuation (dcf, comps);Financial Services & Markets;FinTech;Financial Technology", "financial modelling, valuation (dcf, comps), advanced excel, bloomberg terminal, risk management, kyc",
      funcs=["finance"], cats=["finance/markets", "finance/ib", "finance/fintech", "finance/credit_risk"], mahe=["msce", "mit"])
field("insurance_risk", "Insurance & Risk Management", "commerce", "pg:MBA:2;ug:BBA:3", "a,c", "", "underwriting, risk management, claims adjudication, advanced excel", funcs=["finance"], cats=["finance/insurance"])

# ------------------------------------------------------------- Design
field("fashion", "Fashion Design, Technology & Management", "design", "ug:B.Des:4;ug:B.FTech:4;pg:M.Des:2;pg:MA:2;pg:MBA:2;certificate:Certificate:0.5", "m,a",
      "Fashion Design;Fashion Communication;Fashion Styling & Image Design;Fashion Technology;Textile Design;Textile Product Design;Fashion Retail Management;Fashion Business Management;Luxury Brand Management", "adobe creative suite, illustrator, photoshop, typography, garment construction, merchandising, trend forecasting",
      cats=["design/product_design", "design/industrial_design", "hospitality/retail_ops"], funcs=["design", "business", "hospitality"], mahe=["msap", "dod"], aliases=["fashion", "textile", "apparel"])
field("interior", "Interior Design", "design", "ug:B.Des:4;pg:M.Des:2;pg:M.Interior Design:2", "m,a", "", "autocad, sketchup, revit, v-ray, space planning, interior design, adobe creative suite", cats=["design/product_design", "design/industrial_design"], mahe=["dod"])
field("product_ux", "Product, Industrial & UX Design", "design", "ug:B.Des:4;pg:M.Des:2", "m,a", "Product Design;User Experience Design=figma,user research,wireframing;Design Computation;Sustainable Design", "figma, user research, wireframing, prototyping, design systems, solidworks, adobe creative suite, usability testing",
      cats=["design/product_design", "design/industrial_design"], mahe=["dod", "msap"], aliases=["UX", "UI", "industrial design"])
field("visual_comm", "Visual Communication & Graphic Design", "design", "ug:BFA:4;ug:B.Des:4;pg:MFA:2;pg:M.Des:2", "m,a", "Animation;Applied Arts;Visual Communication;Graphic Design & Digital Media Marketing", "adobe creative suite, photoshop, illustrator, typography, indesign, figma, motion graphics",
      cats=["design/graphic", "design/motion_video"], mahe=["mic", "dod"], aliases=["graphic design"])

# ------------------------------------------------------------- Architecture
field("architecture", "Architecture", "arch", "ug:B.Arch:5;pg:M.Arch:2;doctoral:Ph.D:3", "m,a", "Urban Design & Development;Energy & Environment;Sustainable Design", "autocad, revit, sketchup, rhino, bim, lumion, architectural design, adobe creative suite",
      cats=["engineering/core_eng", "design/industrial_design"], mahe=["msap"], aliases=["B.Arch", "M.Arch"])

# ------------------------------------------------------------- Hospitality
field("hotel_mgmt", "Hotel & Hospitality Management", "hospitality", "ug:BHM:4;ug:B.Sc:3;pg:MHM:2;pg:MBA:2", "m,a", "Hospitality Service Management;Culinary Science;Events Management;Hotel Operations;Revenue Management", "front desk & guest services, food & beverage service, housekeeping operations, culinary skills, event planning & coordination, property management systems (opera, pms), revenue management, haccp, guest relations",
      mahe=["wgsha"], aliases=["BHM", "hotel management", "hospitality"])
field("culinary", "Culinary Arts & Food Studies", "hospitality", "ug:B.Sc:3;pg:MA:2;certificate:Certificate:1", "m,a", "Indian Cuisine & Food Culture;Bakery & Patisserie", "culinary skills, haccp, food safety, food & beverage service, menu planning", cats=["hospitality/fnb"], mahe=["wgsha"])
field("tourism", "Tourism & Travel Management", "hospitality", "ug:B.A.:3;ug:BBA:3;pg:MA:2;pg:MBA:2;pg:Master of Tourism:2", "a,c", "Tourism Administration;Travel & Tourism Management;Aviation & Airport Management", "customer service, event planning & coordination, travel operations, advanced excel, guest relations",
      cats=["hospitality/travel", "operations/maritime_aviation"], funcs=["hospitality", "operations"])

# ------------------------------------------------------------- Media
field("journalism", "Journalism & Mass Communication", "media", "ug:B.A.:3;ug:B.A.:4;pg:M.A.:2;diploma:PG Diploma:1;doctoral:Ph.D:3", "m,a", "Media & Communication;Advertising & PR;Digital Media;Broadcast Journalism;Sports Communication", "content writing, copywriting, video editing, social media strategy, adobe premiere pro, news writing",
      cats=["media/journalism", "business/comms", "media/creator"], mahe=["mic", "dlhs"], aliases=["mass communication", "media"])
field("film", "Film, Television & Web Series", "media", "ug:B.A.:3;ug:B.A.:4;pg:M.A.:2;diploma:PG Diploma:1", "m,a", "Film Making;Film & TV Production;Film, TV & OTT Production;Acting;Multimedia & Gaming", "adobe premiere pro, video editing, storyboarding, after effects, scriptwriting, cinematography",
      cats=["media/film_tv"], mahe=["mic"], aliases=["acting", "cinema"])
field("animation_vfx", "Animation, VFX & Game Design", "media", "ug:B.Sc:3;ug:B.A.:3;ug:B.Des:4;pg:M.Sc:2;pg:M.A.:2", "m,a", "Animation & Visual Graphics;Visual Effects, Animation & Comics;Game Design & Development;Animation & VFX", "blender, maya, after effects, unity, unreal engine, storyboarding, 3d modelling, adobe creative suite",
      cats=["media/gaming", "design/motion_video"], funcs=["media", "design"], mahe=["mic"], aliases=["gaming", "VFX"])

# ------------------------------------------------------------- Arts
field("fine_arts", "Fine Arts", "arts", "ug:BFA:4;pg:MFA:2", "a,c", "Painting;Applied Arts;Sculpture;Photography", "adobe creative suite, photoshop, illustrator, drawing, art direction", cats=["design/graphic", "design/photography"])
field("performing_arts", "Performing Arts (Music, Dance, Theatre)", "arts", "ug:B.P.A.:4;pg:MPA:2", "a,c", "Hindustani Music (Vocal);Instrumental Music;Tabla;Dance;Theatre", "performance, music production", cats=["media/creator"], funcs=["media"])

# ------------------------------------------------------------- Humanities
field("english_lang", "English & Foreign Languages", "humanities", "ug:B.A.:3;ug:B.A.:4;pg:M.A.:2;doctoral:Ph.D:3", "m,a", "English Literature;French;German;Spanish;Sanskrit;Applied Linguistics;Chinese;Japanese", "content writing, copywriting, translation, research methodology, editing",
      cats=["media/journalism", "business/comms", "education/higher_ed"], mahe=["dlhs", "misha"], aliases=["english", "languages", "linguistics"])
field("social_sci", "Political Science, Sociology, History & International Relations", "humanities", "ug:B.A.:3;ug:B.A.:4;pg:M.A.:2;pg:M.Sc:2;doctoral:Ph.D:3", "m,a", "Political Science;Sociology;History;Philosophy;Geography;Anthropology;International Relations;Public Policy & Governance;Gender Studies;Development Studies;Geopolitics & International Relations;Defence & Strategic Studies;Philosophy, Politics & Economics",
      "policy analysis, research methodology, qualitative research, survey design, stata, programme evaluation, grant writing, public administration", cats=["public/policy", "public/diplomacy", "public/development", "public/defence"], funcs=["public", "education"], mahe=["misha", "dlhs"])
field("liberal_arts", "Liberal Arts", "humanities", "ug:B.A.:3;ug:B.A.:4;pg:M.A.:2", "m,a", "", "research methodology, content writing, policy analysis, qualitative research", mahe=["misha", "dlhs"])
field("public_admin", "Public Administration", "humanities", "ug:B.A.:3;ug:B.A.:4;pg:M.A.:2", "a", "", "policy analysis, public administration, public finance, e-governance", cats=["public/policy"], funcs=["public"])
field("library_sci", "Library & Information Science", "library", "ug:B.Lib.I.Sc:1;pg:M.Lib.I.Sc:1", "m", "", "data management, research methodology, cataloguing", mahe=["dlis"])

# ------------------------------------------------------------- Psychology & social work
field("psychology", "Psychology", "psych", "ug:B.A.:3;ug:B.Sc:3;ug:B.A.:4;pg:M.A.:2;pg:M.Sc:2;doctoral:Psy.D:4;doctoral:Ph.D:3;diploma:PG Diploma:1", "m,a",
      "Clinical Psychology;Counselling Psychology;Applied Psychology;Organisational Psychology;Forensic Psychology;Rehabilitation Psychology;Psycho-Oncology;Business Psychology", "mental health assessment, counselling, qualitative research, survey design, care planning, research methodology",
      cats=["healthcare/allied_health", "people/hrbp", "education/school_teaching"], mahe=["mchp", "kmc", "dlhs", "mtmc"], aliases=["clinical psychology", "counselling"])
field("social_work", "Social Work", "psych", "ug:BSW:3;pg:MSW:2", "m,a", "Medical & Psychiatric Social Work;Community Development", "case management, programme evaluation, grant writing, community outreach, qualitative research", cats=["public/development"], funcs=["public", "healthcare"], mahe=["psph", "kmc"])

# ------------------------------------------------------------- Education
field("education_prog", "Education (B.Ed / M.Ed / Special Education)", "education", "ug:B.Ed:2;ug:B.El.Ed:4;pg:M.Ed:2;diploma:Diploma:2;ug:Integrated B.A. B.Ed:4", "a,c", "Special Education (Autism, Learning Disability, Intellectual Disability);Elementary Education;Early Childhood Education;Physical Education;Global Teaching & Learning", "curriculum design, lesson planning, classroom management, assessment design, special education, instructional design",
      aliases=["B.Ed", "teacher training", "special education"])

# ------------------------------------------------------------- Agriculture
field("agri_sci", "Agriculture & Horticulture", "agri", "ug:B.Sc:4;pg:M.Sc:2;pg:MBA:2", "a", "Agronomy;Horticulture (Post Harvest Technology);Agricultural Extension & Communication;Organic Agriculture;Agribusiness", "lab techniques, food safety, advanced excel, research methodology", mahe=[])
field("forestry", "Forestry & Wildlife Science", "agri", "ug:B.Sc:4;pg:M.Sc:2", "a", "Wildlife Science", "qgis, remote sensing, environmental impact assessment, research methodology", cats=["public/development"], funcs=["public", "operations"])
field("veterinary", "Veterinary Science", "agri", "ug:BVSc:5.5;pg:MVSc:2", "c", "", "veterinary medicine, patient assessment", cats=["healthcare/veterinary"], funcs=["healthcare"])

# ------------------------------------------------------------- Dual / foreign pathways (common)
field("ccna_diploma", "Polytechnic & Diploma Engineering", "eng_mech", "diploma:Diploma:3", "a,c", "Computer Science & IT;Engineering;Fashion;Management", "autocad, solidworks, python, electrical installation, circuit design", funcs=["engineering", "trades"], cats=["engineering/core_eng", "trades/mech_trade", "trades/electrical_trade"])
field("cert_skills", "Short Certificates & Skilling", "eng_cs", "certificate:Certificate:0.5", "a,c", "Business Analytics;Photography;Podcast & Vodcast;Real Estate Management;Life Skills Training;Data Science", "advanced excel, sql, python, power bi, content writing",
      funcs=["data_ai", "business"], cats=["data_ai/data", "business/marketing"])

# Existing preset ids stay valid and keep their reviewed skills: build_programmes.py re-reads
# labour_market.PROGRAMMES and attaches each as a "preset" family on the field it matches.
LEGACY_FAMILY = {
    "cse_it": "cse", "ece": "ece", "eee": "eee", "mechanical": "mech", "civil": "civil_eng", "chemical": "chem_eng",
    "data_ai": "ai_ds", "mba": "mba", "bba_commerce": "bcom", "law": "law_prog", "nursing": "nursing_prog",
    "pharmacy": "pharm", "hospitality": "hotel_mgmt", "design": "visual_comm",
}


# ------------------------------------------------------------------ institutions
# basis: "sourced" = read from the institution's own published pages on the fetch date;
#        "known" = general knowledge of the institution's structure, NOT on the fetched lists,
#                  shown with that label so nobody mistakes it for a source.
INSTITUTIONS = {
    "mahe": {
        "name": "MAHE (Manipal Academy of Higher Education)", "short": "MAHE", "kind": "Deemed university (Institution of Eminence)",
        "website": "https://www.manipal.edu",
        "campuses": [
            {"id": "manipal", "name": "Manipal", "country": "india", "city": "udupi", "basis": "sourced", "note": "Manipal sits in Udupi district"},
            {"id": "bengaluru", "name": "Bengaluru", "country": "india", "city": "bengaluru", "basis": "sourced"},
            {"id": "mangalore", "name": "Mangaluru", "country": "india", "city": "mangalore", "basis": "sourced"},
            {"id": "jamshedpur", "name": "Jamshedpur", "country": "india", "city": "jamshedpur", "basis": "sourced"},
            {"id": "dubai", "name": "Dubai", "country": "ae", "city": "dubai", "basis": "known"},
        ],
        "extra_units": {"tapmi": ["T. A. Pai Management Institute (management)", "known"],
                        "mcns": ["Manipal College of Nursing (Sciences)", "known"]},
        "catchments": {"manipal": ["udupi", "mangalore"], "bengaluru": ["bengaluru"], "mangalore": ["mangalore", "udupi"],
                       "jamshedpur": ["jamshedpur"], "dubai": ["dubai"]},
    },
    "amity": {
        "name": "Amity University", "short": "Amity", "kind": "Private university group (Amity Education Group)",
        "website": "https://www.amity.edu",
        "campuses": [
            {"id": "noida", "name": "Noida", "country": "india", "city": "noida", "basis": "sourced"},
            {"id": "greater-noida", "name": "Greater Noida", "country": "india", "city": "greater noida", "basis": "sourced"},
            {"id": "lucknow", "name": "Lucknow", "country": "india", "city": "lucknow", "basis": "sourced"},
            {"id": "jaipur", "name": "Jaipur", "country": "india", "city": "jaipur", "basis": "sourced"},
            {"id": "gurugram", "name": "Gurugram (Manesar)", "country": "india", "city": "gurgaon", "basis": "sourced"},
            {"id": "gwalior", "name": "Gwalior", "country": "india", "city": "gwalior", "basis": "sourced"},
            {"id": "mumbai", "name": "Mumbai", "country": "india", "city": "mumbai", "basis": "sourced"},
            {"id": "raipur", "name": "Raipur", "country": "india", "city": "raipur", "basis": "sourced"},
            {"id": "kolkata", "name": "Kolkata", "country": "india", "city": "kolkata", "basis": "sourced"},
            {"id": "ranchi", "name": "Ranchi", "country": "india", "city": "ranchi", "basis": "sourced"},
            {"id": "patna", "name": "Patna", "country": "india", "city": "patna", "basis": "sourced"},
            {"id": "mohali", "name": "Mohali", "country": "india", "city": "mohali", "basis": "sourced"},
            {"id": "bengaluru", "name": "Bengaluru", "country": "india", "city": "bengaluru", "basis": "sourced"},
            {"id": "hyderabad", "name": "Hyderabad", "country": "india", "city": "hyderabad", "basis": "sourced"},
            {"id": "dubai", "name": "Dubai", "country": "ae", "city": "dubai", "basis": "sourced"},
            {"id": "london", "name": "London", "country": "uk", "city": "london", "basis": "sourced", "note": "overseas campus listed on amity.edu; programmes there are not on the Indian course finder"},
            {"id": "singapore", "name": "Singapore", "country": "sg", "city": "singapore", "basis": "sourced", "note": "overseas campus listed on amity.edu"},
            {"id": "mauritius", "name": "Mauritius", "country": "mu", "city": "port louis", "basis": "sourced", "note": "overseas campus listed on amity.edu"},
            {"id": "abu-dhabi", "name": "Abu Dhabi", "country": "ae", "city": "abu dhabi", "basis": "sourced", "note": "overseas campus listed on amity.edu"},
            {"id": "amsterdam", "name": "Amsterdam", "country": "nl", "city": "amsterdam", "basis": "sourced", "note": "overseas campus listed on amity.edu"},
            {"id": "tashkent", "name": "Tashkent", "country": "uz", "city": "tashkent", "basis": "sourced", "note": "overseas campus listed on amity.edu"},
        ],
        "schools": {
            "aset": "Amity School of Engineering & Technology (ASET)", "aiit": "Amity Institute of Information Technology (AIIT)",
            "abs": "Amity Business School (ABS)", "als": "Amity Law School", "aip": "Amity Institute of Pharmacy",
            "aib": "Amity Institute of Biotechnology", "asft": "Amity School of Fashion Technology",
            "asco": "Amity School of Communication", "aiht": "Amity Institute of Hospitality & Tourism",
            "aips": "Amity Institute of Psychology & Allied Sciences", "asap": "Amity School of Architecture & Planning",
            "asfa": "Amity School of Fine Arts", "aifs": "Amity Institute of Forensic Sciences",
            "aihas": "Amity Institute of Health Allied Sciences", "acn": "Amity College of Nursing",
            "aipt": "Amity Institute of Physiotherapy", "ashss": "Amity School of Humanities & Social Sciences",
            "ase": "Amity School of Economics", "aie": "Amity Institute of Education",
            "aias": "Amity Institute of Applied Sciences",
        },
        "schools_basis": "known: Amity's course finder lists no school per course, so a programme is assigned to a school by its field (inferred, shown as such)",
        "catchments": {"noida": ["noida", "delhi", "gurgaon", "ghaziabad", "greater noida"], "greater-noida": ["greater noida", "noida", "delhi"],
                       "gurugram": ["gurgaon", "delhi", "noida"], "bengaluru": ["bengaluru"], "mumbai": ["mumbai", "navi mumbai", "thane", "pune"],
                       "hyderabad": ["hyderabad"], "kolkata": ["kolkata"], "lucknow": ["lucknow"], "jaipur": ["jaipur"], "gwalior": ["gwalior"],
                       "raipur": ["raipur"], "ranchi": ["ranchi"], "patna": ["patna"], "mohali": ["mohali", "chandigarh"], "dubai": ["dubai"]},
    },
}
# discipline -> Amity schools (inferred); field overrides win
AMITY_SCHOOL_OF_DISCIPLINE = {
    "eng_cs": ["aset", "aiit"], "eng_elec": ["aset"], "eng_mech": ["aset"], "eng_civil": ["aset"], "eng_chem": ["aset"],
    "eng_frontier": ["aset"], "nursing": ["acn"], "allied": ["aihas"], "pharmacy": ["aip"], "pubhealth": ["aihas"],
    "life_sci": ["aib", "aias"], "phys_sci": ["aias"], "geo_env": ["aias"], "law": ["als"], "mgmt": ["abs"],
    "commerce": ["abs", "ase"], "design": ["asft"], "arch": ["asap"], "hospitality": ["aiht"], "media": ["asco"],
    "arts": ["asfa"], "humanities": ["ashss"], "psych": ["aips"], "education": ["aie"], "agri": ["aias"],
    "sports_wellness": ["aihas"], "medicine": ["aihas"], "dental": [], "library": [],
}
AMITY_SCHOOL_OF_FIELD = {"economics": ["ase"], "forensic": ["aifs"], "physio": ["aipt"], "bca_mca": ["aiit"], "cyber": ["aset", "aiit"],
                         "it": ["aiit"], "biotech": ["aib"], "genomics": ["aib"], "bioinformatics": ["aib"], "microbio": ["aib"]}
# Cities shown first in every city table for these institutions' catchments (priority order)
PRIORITY_CITIES = ["bengaluru", "mangalore", "udupi", "delhi", "gurgaon", "noida", "greater noida", "ghaziabad", "faridabad"]
