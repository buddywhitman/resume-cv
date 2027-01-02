"""Specialities inside a field: the second step of the category tag.

`taxonomy._classify_category` decides the field from the whole title ("Registered Nurse - ICU -
Nights" is nursing). This module then names the speciality inside it ("Intensive & Critical Care").
Because the field is already settled, short words that would be unsafe on their own are safe here:
"bar" inside food and drink is a bar, "court" inside litigation is a court, "theatre" inside
nursing is an operating theatre. A rule can only go deeper into the field already chosen, never
to another one, so splitting a category cannot move a role out of it.

    SUBFIELDS = {parent path: [(id, display name, pattern), ...]}

Patterns are regular expressions read against the title, lower case, without accents, with
punctuation turned into spaces ("Med/Surg" is "med surg", "X-Ray" is "x ray") and "&" between
spaces as "and". Each alternative is matched on whole words, with an optional plural. The first
rule that matches wins, so the narrow ones come first. A title that matches none stays at the
parent, which is an honest answer: "Registered Nurse" says nothing about the ward.

`NOT_IF` holds the words that rule a speciality out.
"""

import re

SUBFIELDS = {
    # ------------------------------------------------------------------ healthcare
    "healthcare/nursing": [
        ("care_assistant", "Care Assistants, CNAs & Home Carers",
         r"care ?givers?|care ?taker|carer|care (?:worker|aide|aid|assistant|giver|partner|associate|staff|professional)|home (?:health|care) aide|"
         r"cna|cnas|hha|hca|stna|gna|nursing (?:assistant|aide|attendant)|nurse aide|nurses? aide|nurse assistant|nursing home assistant|"
         r"health ?care (?:support )?(?:assistant|worker)|support worker|direct support|direct care|dsp|pca|pcw|dcw|personal (?:care|support)|patient care (?:technician|assistant|tech)|pct|"
         r"ward (?:boy|girl|attendant)|patient attendant|general duty assistant|gda|companion|medication (?:aide|technician|tech)|med ?techs?|acma|"
         r"resident(?:ial)? (?:care )?(?:assistant|aide)|aide soignant|aide soignante|aide a domicile|auxiliaire de vie|pflegehelfer\w*|pflegeassist\w*|betreuungskraft|alltagsbegleiter\w*|"
         r"verzorgende|zorgassistent|auxiliar de (?:enfermeria|geriatria)|cuidador|cuidadora|gerocultor\w*|badante|operatore socio sanitario|opiekun\w*"),
        ("nurse_leadership", "Nurse Managers & Educators",
         r"nurs\w+ (?:manager|director|supervisor|superintendent|educator|leader|lead|tutor|instructor|executive|in charge|incharge)|director of nurs\w+|adon|don|matron|"
         r"ward (?:sister|manager|incharge)|chief nurs\w+|head nurse|charge nurse|clinical (?:nurse )?educator|nursing professional development|cadre de sante|pflegedienstleit\w*|stationsleit\w*"),
        ("nurse_practitioner", "Nurse Practitioners & Advanced Practice",
         r"nurse practitioner|np|nps|arnp|aprn|aprns|fnp|agnp|pmhnp|acnp|crna|nurse anesthe\w+|nurse anaesthe\w+|advanced (?:clinical|nurse|practice)\w*(?: \w+)?|clinical nurse specialist|cns"),
        ("midwifery", "Midwifery & Maternity",
         r"midwi\w+|maternity|maternal|labou?r and delivery|labou?r delivery|l&d|obstetric\w*|ob gyn|postpartum|ante ?natal|mother baby|lactation|hebamme|sage femme|matrona|verloskundige|ostetrica"),
        ("paeds_nurse", "Paediatric, Neonatal & School Nursing",
         r"paediatr\w*|pediatr\w*|neonat\w*|nicu|picu|school|children|kinderkrank\w*"),
        ("mental_health_nurse", "Mental Health & Addiction Nursing",
         r"mental health|psych|psychiatr\w*|behaviou?ral|addiction|substance (?:use|abuse)|detox|learning disabilit\w*|rmn|camhs"),
        ("med_surg", "Medical-Surgical & Ward Nursing", r"med(?:ical)? surg\w*|medsurg|ward|inpatient|general ward|acute care"),
        ("icu", "Intensive & Critical Care",
         r"icu|itu|ccu|micu|sicu|cvicu|critical care|intensive care|intensiv\w*|reanimation|hdu|high dependency|step ?down|telemetry|progressive care|pcu|uci"),
        ("emergency_nurse", "Emergency & Urgent Care Nursing",
         r"emergency|er|ed|a&e|accident and emergency|urgent care|urgences|notaufnahme|casualty|trauma|flight nurse|ems|transport"),
        ("theatre_nurse", "Theatre, Surgery & Recovery",
         r"theatre|operating (?:room|theatre)|peri ?operative|peri op|pacu|pre op|scrub|surg\w+|circulat\w+|recovery nurse|endoscopy|ot nurse|anaesthe\w*|anesthe\w*|bloc operatoire|ibode|iade|op pflege"),
        ("specialty_nurse", "Oncology, Dialysis, Cardiac & Speciality Nursing",
         r"oncolog\w*|chemo\w*|infusion|dialysis|renal|cardi\w*|cath lab|diabet\w*|wound|stoma|dermatolog\w*|aesthetic|cosmetic|ivf|fertility|neuro\w*|orthop\w*|respiratory|endocrin\w*|gastro\w*|urolog\w*|rheumatolog\w*|transplant"),
        ("community_nurse", "Community, Home & Hospice Nursing",
         r"community|district|home (?:health|care|infusion)|hospice|palliative|health visitor|field|visit\w*|private duty|in home|domiciliary|public health|a domicile|ambulante pflege"),
        ("clinic_nurse", "Clinic, Occupational & Case Management Nursing",
         r"clinic|practice nurse|occupational|ambulatory|outpatient|primary care|case manage\w*|care (?:coordinat\w*|management)|utili[sz]ation|telehealth|triage|health coach|dental nurse|assessor|clinical documentation|nocm"),
        ("practical_nurse", "Practical & Vocational Nurses",
         r"lpn|lpns|lvn|lvns|licensed (?:practical|vocational) nurse|enrolled nurse|nursing associate|anm|practical nurse|assistant practitioner"),
    ],
    "healthcare/allied_health": [
        ("dental_team", "Dental Assistants & Hygienists", r"dental|hygienist|orthodont\w*|dentaire|zahn\w*"),
        ("speech", "Speech, Language & Hearing",
         r"speech|slp|slpa|slt|audiolog\w*|hearing|orthophon\w*|logop\w*|language pathologist|fonoaudiolog\w*"),
        ("creative_therapy", "Activities, Art, Music & Play Therapy",
         r"(?:art|music|drama|play|dance|recreation\w*|activity|horticultural) therap\w*|activit\w*|life enrichment"),
        ("behaviour", "Behaviour & Autism Therapy",
         r"behaviou?r\w*|bcba|bcaba|rbt|aba|autism"),
        ("occupational", "Occupational Therapy",
         r"occupational therap\w*|ot|otr|cota|cotas|ergotherap\w*|terap\w* ocupacional|hand therap\w*"),
        ("physio", "Physiotherapy & Rehabilitation",
         r"physio\w*therap\w*|physio|physios|physical therap\w*|pta|ptas|dpt|kinesi\w*|masseur|psychomotric\w*|krankengymnast\w*|fisioterap\w*|exercise physiolog\w*|"
         r"athletic trainer|stretch|sports therap\w*|rehab\w*|therapy assistant|heilerziehungspfleg\w*"),
        ("imaging", "Radiography & Imaging",
         r"radiograph\w*|radiolog\w*|x ?ray|mri|mr|ct|sonograph\w*|ultrasound|imaging|mammograph\w*|nuclear medicine|rad tech|radiation therap\w*|dosimetr\w*|electroradiolog\w*|mtra|mtr|radiotherap\w*"),
        ("cardio_resp", "Cardiac, Respiratory, Sleep & Dialysis",
         r"cardi\w*|ekg|ecg|echo\w*|vascular|cath lab|respiratory|perfusion\w*|dialysis|sleep|polysomn\w*|eeg|neuro ?physiolog\w*|clinical physiolog\w*|neurodiagnostic"),
        ("pharmacy_tech", "Pharmacy Technicians & Assistants", r"pharmac\w*|apothek\w*"),
        ("lab", "Medical Laboratory & Pathology",
         r"lab|laborator\w*|laborant\w*|phlebotom\w*|histo\w*|cyto\w*|biomedical scientist|clinical scientist|health ?care scientist|medical technolog\w*|mlt|mls|dmlt|bmlt|"
         r"blood bank|transfusion|microbiolog\w*|patholog\w*|haematolog\w*|hematolog\w*|embryolog\w*|androlog\w*"),
        ("theatre_tech", "Theatre, Anaesthesia & Sterile Services",
         r"surgical tech\w*|surg tech|theatre|operating (?:room|department|theatre)|anaesthe\w*|anesthe\w*|steril\w*|scrub|odp|ot tech\w*|endoscop\w*"),
        ("optometry", "Optometry & Eye Care", r"optom\w*|optic\w*|orthopt\w*|ophthalm\w*|eye|optiker\w*|opticien\w*"),
        ("nutrition", "Nutrition & Dietetics", r"diet\w*|nutrition\w*|ernahrung\w*"),
        ("social_work", "Social Work & Case Management",
         r"social|msw|lcsw|lmsw|sozial\w*|case (?:manager|worker|management)|casework\w*|trabajador\w* social|assistant\w* social\w*|educateur\w*"),
        ("podiatry_po", "Podiatry, Chiropractic, Prosthetics & Orthotics",
         r"podiatr\w*|prosthet\w*|orthot\w*|chiropod\w*|chiropract\w*|osteopath\w*|orthopad\w*"),
        ("med_assistant", "Medical & Clinical Assistants",
         r"medical assistant|cma|rma|clinic\w* assistant|clinical support|medical office assistant|mfa|medizinische\w* fachangestellte\w*"),
    ],
    "healthcare/physician": [
        ("physician_assoc", "Physician Assistants & Associates", r"physician (?:assistant|associate)|pa c|pa|pas"),
        # These are in the tree already; a "Clinical Fellow, Cardiology" is a cardiologist in training.
        ("cardio", "Cardiology", r"cardi\w*"),
        ("neuro", "Neurology & Neurosurgery", r"neuro(?:log|surg)\w*|stroke"),
        ("onco", "Oncology", r"(?:haemato ?|hemato ?)?oncolog\w*"),
        ("anaesthesia", "Anaesthesia & Critical Care", r"anaesth\w*|anesth\w*|intensive care|critical care|icu"),
        ("obgyn", "Obstetrics & Gynaecology", r"obs|obstet\w*|gyna?e\w*|ob gyn|obgyn"),
        ("ortho", "Orthopaedics", r"orthop\w*|trauma and ortho\w*"),
        ("paeds", "Paediatrics & Neonatology", r"pa?ediatr\w*|neonat\w*"),
        ("derm", "Dermatology", r"dermatolog\w*"),
        ("psych", "Psychiatry & Mental Health", r"psychiatr\w*|mental health|camhs"),
        ("radiology", "Radiology & Imaging", r"radiolog\w*"),
        ("emergency_med", "Emergency Medicine", r"emergency|a&e"),
        ("surgery", "Surgery", r"surgeon|surgery|surgical|chirurg\w*|cirujan\w*"),
        ("ophthalmology", "Ophthalmology", r"ophthalm\w*|augenarzt\w*|eye"),
        ("ent", "Ear, Nose & Throat", r"ent|otolaryng\w*|otorhino\w*|hno"),
        ("pathology", "Pathology & Laboratory Medicine", r"(?:histo)?patholog\w*|microbiolog\w*|haematolog\w*|hematolog\w*"),
        ("gastro", "Gastroenterology & Hepatology", r"gastro\w*|hepatolog\w*"),
        ("renal_uro", "Nephrology & Urology", r"nephrolog\w*|renal|urolog\w*"),
        ("resp_infect", "Respiratory & Infectious Disease", r"pulmon\w*|respiratory|infectious|chest|pneumolog\w*"),
        ("endo_rheum", "Endocrinology, Diabetes & Rheumatology", r"endocrin\w*|diabet\w*|rheumatolog\w*|allerg\w*|immunolog\w*"),
        ("geriatrics", "Geriatrics & Palliative Care", r"geriatr\w*|elderly|palliative|hospice|older people"),
        ("rehab_med", "Rehabilitation, Pain & Occupational Medicine", r"rehabilitation|physiatr\w*|pmr|pain|occupational (?:medicine|health)|sports medicine"),
        ("gp", "General Practice & Family Medicine",
         r"gp|gps|general practi\w*|family (?:medicine|physician|practice|doctor)|primary care|urgent care|allgemeinmedizin\w*|hausarzt\w*|medecin generaliste"),
        ("hospitalist", "Hospital & Internal Medicine", r"hospitalist|internal medicine|internist|internal|nocturnist|innere medizin"),
        ("junior_doctor", "Residents, Registrars & Junior Doctors",
         r"resident|registrar|junior doctor|foundation|house officer|rmo|senior house officer|sho|clinical fellow|core trainee|trust doctor|assistenzarzt\w*|dnb|interne|duty medical officer"),
        ("medical_director", "Medical Directors & Leadership", r"medical (?:director|superintendent)|chief medical|clinical (?:director|lead)|chefarzt\w*|oberarzt\w*"),
    ],
    "healthcare/emergency": [
        ("paramedic", "Paramedics & EMTs", r"paramedic\w*|emts?|aemt|emergency medical|rettungs\w*|notfallsanitater\w*|ambulancier\w*"),
        ("ambulance_ops", "Ambulance & Patient Transport", r"ambulanc\w*|patient transport|ambulette|first responder"),
        ("er_tech", "Emergency Room & Trauma Technicians", r"emergency (?:room|department)|er|ed|trauma"),
    ],
    "healthcare/pharma": [
        ("pharma_mfg", "Pharma Manufacturing & Quality", r"gmp|manufactur\w*|production|quality|qa|qc|validation|aseptic"),
        ("pharmacist", "Pharmacists", r"pharmacist|pharmacien\w*|apotheker\w*|farmaceut\w*|farmacist\w*|farmaceutic\w*|pharmacy (?:manager|resident|director|lead|intern|operations)|pic"),
    ],
    "healthcare/biotech": [
        ("biostat", "Biostatistics", r"biostat\w*"),
        ("bioinformatics", "Bioinformatics & Computational Biology", r"bio ?informatic\w*|computational|genom\w* data|cheminformatic\w*"),
        ("genomics", "Molecular Biology & Genomics", r"molecular|genom\w*|sequencing|ngs|crispr|gene|dna|rna|pcr|genetic\w*"),
        ("bioprocess", "Bioprocess & Cell Culture", r"bio ?process\w*|bio ?manufactur\w*|cell culture|upstream|downstream|ferment\w*|purification|cell (?:therapy|line)"),
        ("immunology", "Immunology, Microbiology & Virology", r"immun\w*|microbio\w*|virolog\w*|vaccine\w*|antibod\w*"),
        ("protein", "Protein, Assay & Biochemistry", r"protein|assay|bio ?chem\w*|structural biolog\w*|peptide"),
        ("lab_ops", "Research Associates & Lab Operations", r"research (?:associate|technician|assistant)|lab\w*|scientist"),
    ],
    "healthcare/health_admin": [
        ("coding_billing", "Medical Coding, Billing & Revenue Cycle",
         r"cod(?:er|ers|ing)|billing|biller|revenue cycle|rcm|claims|denials?|reimbursement|prior authori[sz]ation|insurance|tpa|credentialing|utili[sz]ation"),
        ("records", "Health Records & Information", r"records?|health information|him|mrd|scribe|transcription\w*|clinical documentation|registrar"),
        ("patient_access", "Patient Access, Reception & Scheduling",
         r"patient (?:access|service|services|coordinator|care coordinator|registration|relations)|reception\w*|schedul\w*|front (?:desk|office)|booking|ward clerk|unit (?:secretary|clerk)|medical secretary|intake|appointment"),
        ("hospital_mgmt", "Hospital & Practice Management",
         r"practice (?:manager|administrator)|hospital (?:administrat\w*|director|manager)|(?:medical|nursing|hospital) superintendent|unit head|facility director|clinic (?:manager|director|administrator)|health ?care administrat\w*|administrator|nursing home administrator"),
    ],
    "healthcare/veterinary": [
        ("pet_care", "Grooming, Boarding & Pet Care",
         r"groom\w*|bather|pet|pets|dog|kennel|cat|animal care|animal (?:attendant|caretaker)|walker|daycare|boarding|shelter|zookeeper|zoo"),
        ("vet_nurse", "Veterinary Nurses & Technicians",
         r"(?:vet\w*|animal health) (?:nurse|tech\w*|assistant|receptionist)|tiermedizinische\w*|cvt|rvt|lvt"),
        ("vet_doctor", "Veterinarians", r"veterinarian|veterinary (?:surgeon|doctor|officer|physician)|vet surgeon|vet|vets|dvm|tierarzt\w*|veterinaire|veterinario"),
    ],
    "healthcare/public_health": [
        ("epidemiology", "Epidemiology & Surveillance", r"epidemiolog\w*|surveillance|infection (?:control|prevention)|outbreak"),
        ("chw", "Community Health Workers", r"community health|health worker|asha|outreach|promotora|navigator"),
        ("health_promotion", "Health Promotion & Prevention", r"promotion|prevention|education|educator|immuni[sz]ation|wellness|tobacco|sexual health"),
        ("health_policy", "Health Programmes & Policy", r"polic\w*|program\w*|global health|population health|systems"),
    ],
    # ------------------------------------------------------------------ hospitality
    "hospitality/fnb": [
        ("bakery", "Bakery & Pastry", r"bak(?:er|ers|ery|ing)|pastr\w*|patiss\w*|boulang\w*|konditor\w*|backer\w*|panader\w*|cake|confection\w*|chocolat\w*|dessert"),
        ("butchery", "Butchery, Meat & Fish Counters", r"butcher\w*|boucher\w*|charcut\w*|fleischer\w*|metzger\w*|carnicer\w*|meat|fishmonger|poissonn\w*|deli"),
        ("institutional", "School, Hospital & Workplace Catering",
         r"dietary|food service|foodservice|cafeteria|canteen|cantine|school|dining services|nutrition services|child nutrition|collective restauration|assisted living|senior living|care home"),
        ("restaurant_mgmt", "Restaurant & Kitchen Management",
         r"(?:restaurant|kitchen|bar|f&b|food and beverage|beverage|catering|culinary|dining|banquet|general|assistant|floor|shift|cafe|outlet|service|front of house|foh|boh)(?: \w+)? (?:manager|supervisor|director|lead|leader|gm)|"
         r"restaurant manager|director of (?:culinary|food|dining|restaurants)|vp of culinary|betriebsleit\w*|restaurantleit\w*|directeur de restaurant|maitre d\w*|food safety"),
        ("quick_service", "Fast Food & Counter Crew", r"crew|team member|counter|drive thru|drive through|sandwich|fast food|quick service|qsr|equipier\w*|cashier"),
        ("barista", "Baristas & Coffee", r"barista\w*|coffee|cafe"),
        ("bar", "Bartenders, Mixologists & Sommeliers", r"bar|bartend\w*|barback|barkeeper|mixolog\w*|sommelier\w*|wine|cocktail|barman|barmaid|brewer\w*|brewing|winemaker|cellar"),
        ("catering", "Catering & Banquets", r"cater\w*|banquet\w*|traiteur"),
        ("chefs", "Chefs", r"chef|chefs|souschef|commis(?! (?:de )?(?:salle|rang|waiter|sommelier|bar))|second de cuisine|kuchenchef\w*|cocinero jefe|jefe de cocina"),
        ("kitchen_porter", "Kitchen Porters & Dishwashers",
         r"dish\w*|porter|steward\w*|plongeur\w*|kitchen (?:hand|assistant|helper|porter|team member|steward|cleaner)|kuchenhilfe\w*|spuler\w*|utility|lavaplatos|friegaplatos|warewash\w*"),
        ("cooks", "Cooks & Line Cooks", r"cook|cooks|cuisin\w*|koch|kochin|cociner\w*|cuoco|cuoca|kok|kucharz|prep|grill|fry|pizza\w*|pizzaiolo|sushi|kitchen|culinary"),
        ("servers", "Waiting Staff, Hosts & Runners",
         r"server|servers|greeter|bus person|busperson|wait\w*|host|hosts|hostess\w*|buss\w*|runner|serveu\w*|kellner\w*|camarer\w*|meser\w*|cameriere|cameriera|garcom|kelner\w*|chef de rang|commis (?:de )?(?:salle|rang|waiter)|dining|f&b service|front of house"),
    ],
    "hospitality/hotel_ops": [
        ("leisure", "Pools, Lifeguards & Recreation", r"lifeguard\w*|pool|recreation|leisure|activities|aquatic\w*|kids club|animat\w*|bademeister\w*|socorrista"),
        ("hotel_housekeeping", "Hotel Housekeeping & Laundry",
         r"house ?keep\w*|room attendant|guest room|houseman|house person|laundry|linen|zimmermadchen|femme de chambre|valet de chambre|gouvernant\w*|camarera de pisos|public area"),
        ("valet_bell", "Porters, Bell & Valet", r"valet|bell\w*|door ?(?:man|person)|porter|bagagiste|luggage"),
        ("reservations", "Reservations & Revenue Management", r"reserv\w*|revenue|yield|distribution"),
        ("front_office", "Front Desk, Reception & Concierge",
         r"front (?:desk|office)|reception\w*|rezeption\w*|recepcion\w*|concierge|night audit\w*|night manager|empfang\w*|check in"),
        ("guest_relations", "Guest Services & Butlers", r"guest|butler|vip"),
        ("hotel_mgmt", "Hotel Management", r"manager|director|supervisor|general manager|rooms division|hotelleit\w*"),
    ],
    "hospitality/retail_ops": [
        ("merchandising", "Merchandising & Visual Display", r"merchandis\w*|visual|display|planogram|category buyer"),
        ("cashiers", "Cashiers & Checkout", r"cashier\w*|checkout|caisse|caissier\w*|kass\w*|cajer\w*|cassiere|kasjer\w*|till|front end"),
        ("store_mgmt", "Store & Area Management",
         r"(?:store|shop|retail|branch|department|district|area|regional|assistant|boutique|deputy)(?: \w+)? (?:manager|supervisor|lead|leader|director)|supervisor|filial(?:leit|chef|verantwort|fuhr)\w*|directeur\w*|responsable|gerente|store lead|marktleit\w*|shift (?:lead|leader)"),
        ("stock", "Stock & Replenishment", r"stock\w*|replenish\w*|reponedor\w*|reposit\w*|inventory|libre service|receiv\w*|lot associate"),
        ("store_associates", "Store Associates & Shop Floor",
         r"associate|assistant|seller|vendeu\w*|vended\w*|verkauf\w*|dependient\w*|commess\w*|winkelmedewerker\w*|verkoper\w*|sprzedaw\w*|sales floor|store support|counter|worker|advisor|clerk\w*"),
    ],
    "hospitality/travel": [
        ("ticketing_visa", "Ticketing & Visa Services", r"ticket\w*|visa|gate agent|check in"),
        ("tours", "Tour Guides & Destination Staff", r"tour|guide|destination|holiday rep\w*|excursion\w*"),
        ("cruise", "Cruise & Onboard Staff", r"cruise|onboard|cabin crew|flight attendant|shore"),
        ("car_rental", "Car Rental", r"rentals?"),
        ("travel_agents", "Travel Consultants & Agents", r"consultant|agent|advisor|adviser|counsell?or|specialist"),
    ],
    "hospitality/events": [
        ("weddings", "Weddings & Private Events", r"wedding|party|private events?|social events?"),
        ("exhibitions", "Exhibitions & Conferences", r"exhibition|conference|congress|trade ?show|expo|summit"),
        ("venue_ops", "Venues, Stewarding & Box Office", r"venue|steward\w*|usher|box office|crowd|ticket\w*|stadium|arena|attendant|staff"),
        ("event_sales", "Event & Catering Sales", r"sales|catering"),
        ("event_planning", "Event Planning & Production", r"manager|coordinator|co ordinator|planner|producer|executive|specialist|event|events"),
    ],
    "hospitality/beauty_wellness": [
        ("fitness", "Fitness, Yoga & Pilates",
         r"fitness|personal train\w*|yoga|pilates|zumba|barre|gym|strength|spin|cycle|crossfit|flexolog\w*|group exercise|aerobics|boxing|wellness coach|stretch\w*"),
        ("spa_massage", "Spa & Massage", r"spa|massage|masseu\w*|bodywork\w*|hydrotherap\w*|sauna"),
        ("nails_makeup", "Make-up, Nails & Lashes", r"make ?up|nail|nails|lash\w*|brow|manicur\w*|pedi|mani|maquill\w*"),
        ("skin_beauty", "Beauty & Skin Therapists", r"beaut\w*|skin|a?esthetician|aesthetic\w*|esthetic\w*|facial|waxing|laser|estheticien\w*|kosmetik\w*|cosmetic\w*"),
        ("hair", "Hairdressing & Barbering", r"hair\w*|barber\w*|stylist\w*|cosmetolog\w*|colou?rist|friseur\w*|coiffeu\w*|peluquer\w*|parrucchier\w*|kapper\w*"),
        ("salon_mgmt", "Salon & Studio Management", r"salon|studio|manager"),
    ],
    # ------------------------------------------------------------------ trades
    "trades/electrical_trade": [
        ("solar_wind", "Solar, Wind & EV Charging",
         r"solar|pv|photovolt\w*|wind|turbine|windkraft\w*|eolien\w*|ev (?:charg\w*|install\w*)|charging station|battery|bess|vestas|nordex|mhi|ge \d\S*"),
        ("low_voltage", "Low Voltage, AV, Alarm & Security Systems",
         r"low voltage|av|audio ?visual|audio video|alarm|fire (?:alarm|protection|sprinkler)|security system\w*|access control|cctv|cabling|structured cabling|smart home|sound"),
        ("telecom_trade", "Telecom & Fibre", r"telecom\w*|fib(?:er|re)|broadband|cable|tower|wireless|5g|splicer|ftth"),
        ("line_worker", "Line Workers & Substations", r"line ?(?:man|men|worker|person)|line work\w*|substation|high voltage|transmission|distribution|meter|utility|monteur reseaux|freileitung\w*"),
        ("instrumentation", "Instrumentation, Controls & Automation",
         r"instrument\w*|controls?|automation|automatisierung\w*|plc|scada|calibrat\w*|e&i|i&c|mechatron\w*"),
        ("electricians", "Electricians", r"electric\w*|elektri\w*|elektro\w*|elettric\w*|eletric\w*|wire ?man|wiring|journeyman|perito electricista"),
    ],
    "trades/mech_trade": [
        ("lifts", "Lifts, Escalators & Hoists", r"elevator|lift|escalator|aufzug\w*|ascenseur\w*|hoist"),
        ("hvac", "HVAC & Refrigeration",
         r"hvac\w*|refriger\w*|chiller|air condition\w*|heating|cooling|boiler|kalte\w*|klima\w*|frigorist\w*|climatisation|chauffag\w*|hydronic|furnace|ammonia|ac technician"),
        ("plumbing", "Plumbing, Pipefitting & Gas",
         r"plumb\w*|pipe ?fitt\w*|pipe|pipeline|steamfitt\w*|gas|sprinkler ?fitt\w*|drain|sewer|tuyaut\w*|plomb\w*|fontaner\w*|sanitar\w*|anlagenmechaniker\w*|idraulic\w*|loodgieter\w*|plombier\w*"),
        ("welding", "Welding & Metal Fabrication",
         r"weld\w*|fabricat\w*|sheet metal|boilermaker|soud\w*|soldad\w*|schweiss\w*|lasser|spawacz|chaudronn\w*|metallbau\w*|ironworker|blacksmith|saldator\w*|tig|mig"),
        ("machining", "Machining, CNC & Toolmaking",
         r"cnc|machin\w*|lathe|turner|mill operator|grinder|tool and die|tool ?mak\w*|die|zerspan\w*|dreher\w*|fraser\w*|werkzeug\w*|tourneur\w*|usin\w*|torner\w*|fresador\w*|edm|mold\w*|mould\w*"),
        ("heavy_mech", "Heavy Equipment, Diesel & Agricultural Mechanics",
         r"heavy|diesel|equipment|agricultur\w*|tractor|crane|forklift|marine|small engine|landmaschinen\w*|generator|fleet|truck|locomotive|rail"),
        ("industrial_mech", "Industrial Mechanics, Fitters & Millwrights",
         r"millwright|industrial|industrie\w*|maintenance|fitter|rigger|mechanical|schlosser\w*|monteur\w*|utilities|plant|line setter|mecanico|mecanicien\w*|mechatroniker\w*"),
    ],
    "trades/construction": [
        ("estimating", "Estimating & Quantity Surveying", r"estimat\w*|quantity survey\w*|metreur\w*|kalkulat\w*|takeoff"),
        ("site_mgmt", "Site Supervision & Superintendents",
         r"superintendent\w*|site (?:manager|supervisor|agent|lead)|foreman|foremen|forewoman|construction (?:manager|supervisor|lead|coordinator|project)|bauleit\w*|polier\w*|chef de chantier|conduct\w* de travaux|jefe de obra|general contractor|clerk of works|owners? rep\w*"),
        ("roofing", "Roofing, Glazing, Scaffolding & Insulation",
         r"roof\w*|glaz\w*|glass|scaffold\w*|insulat\w*|siding|cladding|dachdecker\w*|couvreur\w*|window\w*|gutter|greenhouse|solar"),
        ("interiors", "Kitchens, Bathrooms, Flooring & Tiling",
         r"kitchen|bath\w*|floor\w*|til(?:er|ers|ing|e)|cabinet\w*|countertop|carpet|shower|closet|carreleur\w*|fliesenleger\w*|appliance|door"),
        ("painting", "Painting, Plastering & Drywall", r"paint\w*|plaster\w*|dry ?wall|sheetrock|caulk\w*|peintre\w*|maler\w*|pintor\w*|stucc\w*|taper|decorator"),
        ("carpentry", "Carpentry & Joinery", r"carpent\w*|join(?:er|ers|ery)|wood\w*|framer|framing|menuisier\w*|charpentier\w*|zimmer\w*|tischler\w*|schreiner\w*|timmerman\w*|ciesla|falegname"),
        ("masonry", "Masonry, Concrete & Steel Fixing",
         r"mason\w*|brick\w*|concrete|cement|steel fix\w*|rebar|macon\w*|maurer\w*|albanil\w*|betonbau\w*|stone|paver|paving|murarz|metselaar|formwork|coffreur\w*"),
        ("equipment_ops", "Heavy Equipment & Crane Operators",
         r"equipment operator|crane|excavator|bulldozer|backhoe|loader|grader|drill\w*|operator|grutier\w*|baggerfahrer\w*|conducteur d engins|snowplow"),
        ("groundworks", "Roads, Utilities & Groundworks",
         r"road\w*|highway|utilit\w*|earthwork\w*|excavat\w*|civil|asphalt|groundwork\w*|pipe ?layer|underground|trench\w*|tiefbau\w*|strassenbau\w*|hardscape|landscape|demolition|abatement"),
        ("handyperson", "Handypersons & Restoration", r"handy\w*|restoration|remodel\w*|renovation|repair|maintenance|make ready"),
        ("labourer", "Construction Labourers & Apprentices", r"labou?r\w*|helper|apprentice|ouvrier\w*|obrero\w*|construction worker|crew|operative|bauhelfer\w*|general operative"),
    ],
    "trades/auto_trade": [
        ("parts", "Parts & Accessories", r"parts?|teile\w*|magasinier"),
        ("body_paint", "Body Shop & Paint", r"body|collision|paint\w*|karosserie\w*|dent|refinish\w*|carross\w*"),
        ("tyres_detail", "Tyres, Lube & Detailing", r"tire|tyre|lube|oil|detail\w*|car wash|valet\w*|porter|quick lane|lot"),
        ("service_advisor", "Service Advisors & Workshop Management", r"advis\w*|writer|service (?:manager|director|consultant|receptionist)|shop (?:manager|foreman)|dispatch\w*|estimator|serviceberater\w*"),
        ("two_wheeler", "Two-Wheeler, Bicycle & Small Vehicle Repair", r"two wheeler|motor ?cycle|bike|bicycle|zweirad\w*|scooter|powersport\w*"),
        ("auto_tech", "Car & Light Vehicle Technicians", r"techni\w*|mechanic\w*|mechatronik\w*|mecani\w*|kfz|electrician|apprentice"),
    ],
    "trades/driving": [
        ("bus", "Bus, Coach & School Transport", r"bus|coach|autobus|omnibus|busfahrer\w*|transit|school"),
        ("rail_driver", "Train, Tram & Metro Drivers", r"train|tram|metro|rail|lokfuhrer\w*|triebfahrzeug\w*|machinist|conducteur de train"),
        ("taxi_shuttle", "Taxi, Shuttle & Chauffeurs", r"taxi|cab|shuttle|chauffeur\w*|limousine|ambassador|ride\w*|valet|personal driver|ambulette|private driver|passenger|van driver"),
        ("truck", "Truck & HGV Drivers",
         r"cdl\w*|hgv|lgv|lkw|truck|class [12abce]|cat c|tanker|otr|ltl|poids lourd\w*|berufskraftfahrer\w*|vrachtwagen\w*|trailer|tractor|hazmat|haul\w*|camion\w*|semi|plow|dump|sweeper|vactor|flatbed|port"),
        ("plant_forklift", "Forklift & Yard Drivers", r"forklift|fork lift|reach truck|yard|stapler\w*|cariste\w*|switcher|shunter"),
        ("van_route", "Van & Route Drivers", r"deliver\w*|van|route|courier|box truck|livreu\w*|driver helper|meals|parts|auslieferung\w*|export|local|service driver"),
    ],
    "trades/security_services": [
        ("loss_prevention", "Loss Prevention & Retail Security", r"loss prevention|asset protection|store detective|retail security|shrink"),
        ("control_room", "CCTV, Control Room & Alarm Response", r"cctv|control room|surveillance|gsoc|soc|monitor\w*|alarm|dispatch\w*|centralist\w*|operator|telesurveill\w*"),
        ("aviation_security", "Airport, Event & Transport Security", r"airport|aviation|luftsicherheit\w*|surete|event|screener|screening|port|k ?9|canine|maritime"),
        ("close_protection", "Close Protection & Armed Security", r"close protection|executive protection|body ?guard|armed|gunman|protective|bouncer|door supervisor"),
        ("security_mgmt", "Security Supervisors & Managers", r"supervis\w*|manager|lead|director|chief|site (?:manager|lead)"),
        ("guards", "Guards, Officers & Patrol", r"guard\w*|officer|patrol\w*|agent|sicherheit\w*|watch ?man|vigil\w*|ochron\w*|beveilig\w*|ordningsvakt\w*|vakt\w*|werkschutz|surveillant|security"),
    ],
    "trades/cleaning": [
        ("pest_control", "Pest Control", r"pest|extermin\w*|schadling\w*|termite|fumigat\w*"),
        ("laundry", "Laundry & Dry Cleaning", r"laundr\w*|dry clean\w*|linen|wascherei\w*|blanchiss\w*|lavander\w*"),
        ("specialist_clean", "Window, Carpet, Floor & Industrial Cleaning", r"window|carpet|floor|industrial|pressure|restoration|vehicle|tank|kitchen clean\w*|sanitation|glasreinig\w*|biohazard"),
        ("hospital_clean", "Hospital & Care Home Cleaning", r"evs|environmental service\w*|hospital|clinic\w*|senior|care|living|ward|domestic"),
        ("housekeepers", "Housekeepers & Domestic Cleaners", r"house ?keep\w*|maid|residential|domestic|hauswirtschaft\w*|home clean\w*|femme de menage|empregada"),
        ("janitorial", "Janitors, Caretakers & Commercial Cleaners", r"janitor\w*|custodian\w*|caretaker|clean\w*|reinig\w*|proprete|entretien|schoonma\w*|limpiad\w*|sprzat\w*|pulizie|porter|hausmeister\w*"),
    ],
    "trades/landscaping": [
        ("arborist", "Tree Surgery & Arborists", r"arbor\w*|tree|baumpfleg\w*|elagueur\w*"),
        ("grounds", "Lawn, Turf & Groundskeeping", r"lawn|turf|ground\w*|golf|greenkeep\w*|greens?keeper|mow\w*|sports field"),
        ("irrigation_pools", "Irrigation, Ponds & Pools", r"irrigation|pool|pond|sprinkler|water feature"),
        ("gardeners", "Gardeners & Landscapers", r"garden\w*|landscap\w*|gartner\w*|jardin\w*|paysagis\w*|plant|horticult\w*|hovenier\w*|giardin\w*|ogrodnik"),
    ],
    # ------------------------------------------------------------------ education
    "education/childcare": [
        ("nanny", "Nannies, Babysitters & Au Pairs", r"nann(?:y|ies)|baby ?sitt\w*|au pair|governess|mother s helper|household manager|kinderfrau|ninera|garde d enfants"),
        ("after_school", "After-School, Camps & Youth Clubs", r"after ?school|after care|aftercare|before school|camp\w*|youth|group leader|play ?work\w*|holiday club|out of school|recreation|activity"),
        ("nursery", "Nursery, Preschool & Early Years Staff",
         r"nursery|pre ?school\w*|early|infant\w*|toddler\w*|child ?care|day ?care|creche|kita|kinderg\w*|erzieher\w*|kinderpfleg\w*|petite enfance|puericult\w*|pedagogisch medewerk\w*|head start|classroom|floater|child"),
    ],
    "education/school_teaching": [
        ("school_leadership", "Head Teachers & School Leaders",
         r"head ?teacher|headmaster|headmistress|deputy head\w*|assistant head\w*|principal|vice principal|head of (?:year|house|sixth form|key stage|school|department|faculty)|school leader|schulleit\w*"),
        ("teaching_assistant", "Teaching Assistants & Classroom Support",
         r"teach\w* (?:assistant|aide|support)|teachers? s? ?aide|ta|hlta|learning support|classroom (?:assistant|aide)|para ?professional|para ?educator|instructional (?:aide|assistant)|aesh"),
        ("cover", "Cover, Supply & Substitute Teachers", r"cover|supply teach\w*|substitut\w*|long term sub|perma sub|relief"),
        ("sen", "Special Educational Needs", r"special (?:ed\w*|needs)|sen|send|senco|sped|inclusion|resource teacher|intervention\w*|deaf|autism|sonderpadagog\w*"),
        ("early_years", "Early Years & Preschool Teachers", r"early|pre ?school|pre k|prek|nursery|kindergarten|montessori|infant|toddler|eyfs|reception teacher|prt?|play group"),
        ("arts_teacher", "Music, Art & Drama Teachers", r"music\w*|(?<!language )arts?|drama|theat\w*|piano|guitar|violin|voice|drum|dance|band|choir|orchestra|craft|musiklehrer\w*"),
        ("pe_teacher", "Physical Education & Sport", r"physical education|pe|sport\w*|games|swim\w*|pti|yoga|coach"),
        ("stem_teacher", "Maths, Science & Computing Teachers",
         r"math\w*|science\w*|physics|chemistry|biology|stem|comput\w*|technology|robotics|coding|engineering"),
        ("languages_teacher", "Language & Literacy Teachers",
         r"english|ela|ell|esl|eal|efl|tefl|eml|literacy|reading|languages?|french|spanish|german|hindi|mandarin|chinese|arabic|sanskrit|latin|italian|japanese|bilingual|dual language"),
        ("humanities_teacher", "Humanities & Social Studies Teachers", r"history|geography|social (?:studies|science)|econom\w*|business studies|civics|religio\w*|theology|psychology|commerce|accountancy|humanities"),
        ("primary", "Primary & Elementary Teachers", r"primary|elementary|grades? (?:k|[1-6])\w*|k (?:[1-8])|1st grade|2nd grade|3rd grade|4th grade|5th grade|key stage [12]|ks[12]|grundschul\w*|professeur des ecoles"),
        ("secondary", "Secondary & High School Teachers", r"secondary|high school|middle school|upper school|tgt|pgt|key stage [345]|ks[345]|sixth form|grades? (?:[7-9]|1[0-2])|gymnasium"),
    ],
    "education/higher_ed": [
        ("academic_leadership", "Deans & Academic Leadership", r"dean|provost|chancellor|head of department|department chair|chair|programme (?:leader|director)|program director|course director|director"),
        ("teaching_research_asst", "Teaching & Research Assistants", r"teaching (?:assistant|associate|fellow)|graduate assistant|research (?:assistant|associate|supervisor)|tutor|demonstrator|wissenschaftliche\w*"),
        ("adjunct", "Adjunct, Clinical & Visiting Faculty", r"adjunct|clinical|visiting|sessional|part time|casual|guest|instructor"),
        ("lecturer", "Lecturers", r"lecturer\w*|lektor\w*|docent\w*|maitre de conferences|reader|teaching"),
        ("professor", "Professors & Tenure-Track Faculty", r"prof\w*|tenure\w*|faculty"),
    ],
    "education/edtech": [
        ("instructional_design", "Instructional & Learning Design", r"instructional\w*|learning (?:experience )?design\w*|learning experience|e ?learning|digital learning|lxd"),
        ("curriculum", "Curriculum, Content & Assessment", r"curriculum|assessment|content|question|item writer|exam\w*|test"),
        ("tutors", "Tutors & Mentors", r"tutor\w*|mentor\w*|coach|doubt|nachhilfe\w*|homework|sat|academic support"),
        ("academic_counsel", "Academic & Study-Abroad Counselling", r"counsell?or|counsell?ing|advis\w*|study abroad"),
        ("sme", "Subject-Matter Experts", r"subject matter|sme|expert"),
    ],
    "education/edu_admin": [
        ("admissions", "Admissions & Enrolment", r"admission\w*|enrol\w*|recruit\w*"),
        ("registrar_exams", "Registry, Exams & Attendance", r"registrar\w*|registry|exam\w*|attendance|timetabl\w*|records"),
        ("student_services", "Student Services, Welfare & Careers", r"student|pastoral|financial aid|placement|career\w*|residen\w*|welfare|alumni|international"),
        ("school_leaders", "Principals & School Directors", r"principal|head of school|school director|superintendent|president"),
        ("school_office", "School Office & Operations", r"school|academic|office|coordinator|administrat\w*|supervisor|caretaker"),
    ],
    "education/coaching": [
        ("exam_prep", "Exam Coaching (JEE, NEET, UPSC, SAT)", r"jee|neet|iit|upsc|cat|gate|ssc|sat|gmat|gre|ielts|toefl|cuet|clat|olympiad|test prep|exam prep|competitive exam\w*"),
        ("sport_dance", "Swimming, Dance & Martial Arts Instructors",
         r"swim\w*|dance\w*|martial|karate|judo|taekwondo|tennis|ski|snowboard|golf|sport\w*|gymnast\w*|riding|climbing|surf|ballet|zumba"),
        ("hobby", "Art, Craft & Hobby Instructors", r"art|craft|knit\w*|sew\w*|jewell?ery|cook\w*|music|pottery|clay|photography|acting|theat\w*"),
        ("vocational", "Vocational & Skills Trainers", r"vocational|skill\w*|technical|trade|welding|construction|driving instructor|iti|career technical|cte|soft skills"),
        ("language_trainer", "Language Trainers", r"language|english|ielts|german|french|spanish|asl|sign"),
        ("career_life", "Career, Life & Executive Coaches", r"career|life|executive|leadership|wellness|health"),
    ],
    "education/library": [
        ("museums", "Museums, Galleries & Heritage", r"museum\w*|curator\w*|galler\w*|exhibit\w*|heritage|conservator|docent|collections|registrar|visitor"),
        ("archives", "Archives & Records", r"archiv\w*|records?|digiti[sz]ation"),
        ("librarians", "Librarians & Library Staff", r"librar\w*|bibliothe\w*|bibliothek\w*|media specialist|page"),
    ],
    # ------------------------------------------------------------------ public
    "public/emergency_services": [
        ("fire", "Firefighting & Rescue", r"fire\w*|feuerwehr\w*|pompier\w*|bombero\w*|rescue"),
        ("corrections", "Prisons, Probation & Youth Justice", r"correction\w*|prison|jail|detention|probation|parole|juvenile|youth justice|custody|justizvollzug\w*|rehabilitation"),
        ("dispatch_911", "Emergency Dispatch & Control", r"dispatch\w*|911|999|112|telecommunicat\w*|call (?:taker|handler)|communications? officer|control room"),
        ("emergency_mgmt", "Emergency Planning & Disaster Response", r"emergency (?:manage\w*|plan\w*|prepared\w*|response)|disaster|resilience|civil defen[cs]e"),
        ("police", "Police & Law Enforcement", r"police\w*|polizei\w*|sheriff|deputy|trooper|constable|detective|investigator|officer|law enforcement|crime|forensic\w*|gendarme\w*|resource officer"),
    ],
    "public/community": [
        ("victim_support", "Domestic Abuse & Victim Support", r"domestic (?:violence|abuse)|victim\w*|sexual (?:assault|violence)|survivor|safeguard\w*|crisis"),
        ("recovery", "Addiction & Recovery Support", r"recovery|addiction|substance|peer|harm reduction|prevention|sober"),
        ("disability", "Disability & Independent Living", r"disab\w*|idd|independent living|employment (?:specialist|support)|job coach|special needs|residential|supported employment|inclusion"),
        ("housing_support", "Housing & Homelessness Support", r"hous\w*|homeless\w*|shelter|tenan\w*|supported living"),
        ("youth_work", "Youth & Family Work", r"youth|child\w*|famil\w*|young|foster|adoption|parent\w*|jugend\w*|mentor"),
        ("refugee", "Refugee & Migrant Support", r"refugee\w*|resettle\w*|migrant\w*|immigra\w*|asylum"),
        ("outreach", "Community Outreach & Organising", r"outreach|communit\w*|organi[sz]er|engagement|neighbou?rhood|volunteer"),
    ],
    "public/faith": [
        ("clergy", "Clergy, Chaplains & Pastors", r"pastor\w*|priest|chaplain\w*|minister|imam|rabbi|vicar|clergy|spiritual|deacon|bishop|pfarrer\w*"),
        ("worship", "Worship, Music & Youth Ministry", r"worship|ministr\w*|choir|organist|youth|children|music"),
        ("faith_admin", "Church & Mission Administration", r"church|parish|mission\w*|diocese|temple|mosque|synagogue"),
    ],
    "public/local_gov": [
        ("customs_border", "Customs, Immigration & Border", r"customs|border|immigration|passport|visa|zoll\w*|douan\w*"),
        ("inspections", "Inspections, Permits & Licensing", r"inspect\w*|permit\w*|licen[sc]\w*|code (?:enforcement|compliance)|zoning|planning|building|assessor|apprais\w*|weights and measures"),
        ("transit_ops", "Public Transit & Parking", r"transit|parking|traffic|transport\w*"),
        ("parks", "Parks & Recreation", r"park\w*|recreation|community cent\w*"),
        ("clerks", "Clerks & Citizen Services", r"clerk|citizen|benefits|elections?|registrar|records|revenue|tax|customer|eligibility|sachbearbeit\w*|administrat\w*"),
        ("public_works", "Public Works", r"public works|street\w*|road\w*|maintenance|works"),
    ],
    "public/policy": [
        ("campaigns", "Campaigns, Elections & Advocacy", r"campaign\w*|election\w*|advoca\w*|organi[sz]\w*|lobby\w*|political"),
        ("gov_relations", "Government Relations & Public Affairs", r"government\w*|public affairs|external affairs|relations|legislat\w*|regulatory|affairs"),
        ("policy_research", "Policy Research & Analysis", r"research\w*|analy\w*|think tank|economist|fellow|polic\w*"),
    ],
    "public/development": [
        ("fundraising", "Fundraising & Donor Relations", r"fund ?rais\w*|donor|gift\w*|giving|philanthrop\w*|development (?:officer|manager|director|associate|coordinator)|spenden\w*|legac\w*|membership|foundation"),
        ("grants", "Grants & Proposals", r"grant\w*|proposal\w*|bid"),
        ("humanitarian", "Humanitarian & Emergency Relief", r"humanitarian|relief|emergency|protection|wash|field|refugee|conflict"),
        ("monitoring", "Monitoring, Evaluation & Learning", r"monitoring|evaluation|m&e|meal|impact (?:measure\w*|analyst|evaluation)"),
        ("csr", "CSR & Social Impact", r"csr|social impact|corporate (?:social|responsib\w*|citizen\w*)|impact"),
        ("programmes", "Programme Delivery", r"program\w*|project|livelihood\w*|mobili[sz]\w*|community|country"),
    ],
    "public/defence": [
        ("defence_intel", "Intelligence & Analysis", r"intelligen\w*|analyst|sigint|osint|threat|target\w*|geopolitic\w*"),
        ("training_planning", "Military Training & Planning", r"instructor|rotc|train\w*|plann\w*|doctrine|exercise|expert"),
        ("armed_forces", "Armed Forces", r"army|navy|air force|marine\w*|soldier\w*|cadet\w*|reserv\w*|officer|soldat\w*|guard|military|bundeswehr"),
    ],
    # ------------------------------------------------------------------ agriculture, environment
    "environment/farming": [
        ("livestock", "Livestock, Dairy & Poultry", r"livestock|dairy|milk\w*|poultry|cattle|swine|pig\w*|sheep|herd\w*|ranch\w*|animal|hatchery|feedlot|beef|melker\w*|eleveur\w*|egg"),
        ("greenhouse", "Greenhouses, Nurseries & Cultivation", r"greenhouse|glasshouse|nursery|cultivat\w*|grow\w*|hydroponic\w*|horticult\w*|propagat\w*|cannabis|floricult\w*|serriste\w*"),
        ("vineyards", "Vineyards, Orchards & Plantations", r"vineyard|viticult\w*|orchard|plantation|fruit|winery|viticol\w*|estate|tea|coffee|olive"),
        ("agronomy", "Agronomy & Crop Science", r"agronom\w*|crop|soil|seed\w*|plant (?:scien\w*|breed\w*|patholog\w*)|entomolog\w*|agricultur\w* (?:scien\w*|officer|specialist|consultant|research\w*|extension)|extension|precision ag\w*|irrigation"),
        ("farm_work", "Farm Workers & Harvesting", r"farm ?(?:hand|worker|labou?r\w*|assistant|operator)|harvest\w*|picker\w*|packer|tractor|field|seasonal|erntehelfer\w*|ouvrier agricole|vendang\w*|jornaler\w*"),
        ("farm_mgmt", "Farm Management", r"farm\w*|manager|supervisor|landwirt\w*|agricult\w*"),
    ],
    "environment/forestry_fishing": [
        ("fisheries", "Fisheries & Aquaculture", r"fish\w*|aquacult\w*|salmon|shrimp|hatchery|trawler|shellfish|oyster|pecheur\w*"),
        ("forestry", "Forestry & Timber", r"forest\w*|timber|logg\w*|lumber\w*|silvicult\w*|sawmill|wildland|arbor\w*|forst\w*"),
    ],
    "environment/conservation": [
        ("wildlife", "Wildlife, Ecology & Zoos", r"wildlife|ecolog\w*|biologist|zoo\w*|ornitholog\w*|marine|species|botan\w*|habitat|aquarium"),
        ("rangers", "Parks, Rangers & Land Management", r"ranger|park|trail|land|reserve|warden|countryside"),
        ("conservation_programmes", "Conservation Programmes", r"conservation\w*|natur\w*|biodivers\w*|restoration"),
    ],
    "environment/env_science": [
        ("remediation", "Remediation, Geology & Site Assessment", r"remediat\w*|contaminat\w*|geolog\w*|hydrogeolog\w*|site assess\w*|brownfield|soil|asbestos|phase (?:i|1|ii|2)"),
        ("air_climate", "Air Quality, Climate & Emissions", r"air (?:quality|emission\w*)|climate|emission\w*|carbon|atmospher\w*|meteorolog\w*|ghg"),
        ("env_planning", "Environmental Planning & Permitting", r"plann\w*|permit\w*|nepa|impact assess\w*|complian\w*|regulat\w*"),
        ("env_sampling", "Monitoring, Sampling & Field Work", r"monitor\w*|sampl\w*|field|technician|survey\w*|lab\w*"),
        ("env_consulting", "Environmental Scientists & Consultants", r"scien\w*|consult\w*|specialist|engineer\w*|environment\w*|umwelt\w*"),
    ],
    "environment/sustainability": [
        ("esg", "ESG Reporting & Finance", r"esg|reporting|disclosure|csrd|finance|invest\w*|rating\w*"),
        ("carbon", "Carbon, Net Zero & Energy Efficiency", r"carbon|net zero|decarboni[sz]\w*|energy|climate|emission\w*|ghg"),
        ("circular", "Circular Economy & Supply Chain", r"circular|supply|packaging|materials?|product|lca|life cycle"),
        ("sustain_strategy", "Sustainability Strategy", r"sustainab\w*|nachhaltig\w*|durab\w*|sostenib\w*|rse"),
    ],
    "environment/water_waste": [
        ("water_treatment", "Water & Wastewater Treatment", r"water|waste ?water|wwtp|sewage|sewer|abwasser\w*|desalinat\w*|eau|aguas"),
        ("recycling", "Waste Collection & Recycling", r"waste|recycl\w*|refuse|garbage|trash|landfill|dechet\w*|abfall\w*|entsorg\w*|scrap|sanitation|solid|eboueur\w*|donation|salvage"),
    ],
    "environment/mining": [
        ("mine_geology", "Geology & Exploration", r"geolog\w*|geoscien\w*|geophysic\w*|explor\w*|metallurg\w*|geochem\w*|geotechnic\w*|surveyor"),
        ("drill_blast", "Drilling & Blasting", r"drill\w*|blast\w*|explosive\w*|shotfirer"),
        ("mine_ops", "Mine & Quarry Operations", r"mine|mines|mining|miner\w*|quarr\w*|pit|underground|haul\w*|crusher|bergbau\w*|carriere"),
    ],
    "environment/oil_gas": [
        ("upstream", "Drilling, Wells & Rigs", r"drill\w*|well\w*|rig|derrick\w*|rough ?neck|roustabout|floorhand|mud|subsea|reservoir|frac\w*|wireline|upstream|offshore"),
        ("pipelines", "Pipelines & Terminals", r"pipeline\w*|terminal\w*|midstream|compressor|gas|lng|lpg|tank"),
        ("refining", "Refining & Petrochemicals", r"refin\w*|petrochem\w*|process operator|downstream"),
    ],
    # ------------------------------------------------------------------ legal
    "legal/litigation": [
        ("courts", "Courts, Judges & Court Reporting", r"court report\w*|stenograph\w*|judge|judicial|magistrate|court (?:clerk|officer|interpreter)|judicial law clerk|tribunal|bailiff|registrar|digital reporter|court"),
        ("criminal", "Criminal Law & Prosecution", r"criminal\w*|prosecut\w*|public defen\w*|district attorney|crown|strafrecht\w*|white collar"),
        ("family_law", "Family Law", r"family|divorce|child|custody|matrimonial|familienrecht"),
        ("immigration_law", "Immigration & Asylum Law", r"immigra\w*|asylum|visa|refugee|nationality"),
        ("injury_law", "Personal Injury & Claims", r"injury|malpractice|claims?|workers comp\w*|liability|negligence|insurance defen\w*|tort"),
        ("property_law", "Property & Construction Law", r"real estate|propert\w*|construction|planning law|conveyanc\w*"),
        ("probate", "Wills, Trusts & Estate Planning", r"probate|estate\w*|wills?|trusts?|elder law|erbrecht"),
        ("disputes", "Commercial Litigation & Arbitration", r"litigat\w*|dispute\w*|arbitrat\w*|mediat\w*|trial|commercial|antitrust|competition"),
        ("gov_lawyers", "Government & City Attorneys", r"county|city|state|attorney general|government|municipal|assistant attorney"),
        ("general_attorney", "Associates & General Practice", r"attorney\w*|solicitor\w*|barrister\w*|lawyer\w*|advocate|avocat\w*|anwalt\w*|rechtsanwalt\w*|abogad\w*|avvocat\w*|associate|legal (?:officer|advis\w*)"),
    ],
    "legal/paralegal": [
        ("legal_ops", "Legal Operations & Technology", r"legal (?:op\w*|tech\w*|project|innovation|engineer\w*)|billing|ediscovery|e discovery|document review\w*|litigation support|forensic\w*"),
        ("company_sec", "Company Secretarial", r"company secretar\w*|cs trainee|corporate secretar\w*|secretarial|governance"),
        ("conveyancing", "Conveyancing, Notary & Title", r"convey\w*|notar\w*|title|property|real estate|closing"),
        ("legal_interns", "Legal Interns & Trainees", r"intern\w*|law student|trainee|pupil\w*|vacation scheme|summer|stagiaire"),
        ("legal_secretary", "Legal Secretaries & Assistants", r"secretar\w*|assistant|recept\w*|(?:legal|office|filing|file|docket\w*) clerk|administrat\w*|rechtsanwaltsfachangestellt\w*"),
        ("paralegals", "Paralegals & Legal Analysts", r"paralegal\w*|legal (?:executive|analyst|support|researcher)|contract attorney"),
    ],
    "legal/compliance": [
        ("aml", "AML, KYC & Financial Crime", r"aml|kyc|financial crime\w*|fraud\w*|sanction\w*|bsa|anti money|mlro|geldwasche\w*"),
        ("trade_compliance", "Trade, Export & Customs Compliance", r"trade|export|customs|import"),
        ("grc", "Governance, Risk & Internal Control", r"grc|governance|internal control\w*|sox|enterprise risk|operational risk|third party|risk"),
        ("health_compliance", "Healthcare & Product Compliance", r"health\w*|clinical|product|medical|hipaa|quality|pharma\w*|food|environment\w*|hardware"),
        ("ethics", "Ethics, Conduct & Investigations", r"ethic\w*|conduct|investigat\w*|whistle\w*|integrity|complaint\w*"),
        ("regulatory", "Regulatory & Corporate Compliance", r"regulat\w*|complian\w*"),
    ],
    # ------------------------------------------------------------------ finance
    "finance/accounting": [
        ("ap_ar", "Accounts Payable, Receivable & Billing", r"payable\w*|receivable\w*|a p|a r|ap|ar|billing|invoic\w*|collections?|credit control\w*|kreditor\w*|debitor\w*|facturation"),
        ("audit", "Audit", r"audit\w*|wirtschaftsprufer\w*|commissaire aux comptes"),
        ("cost_mgmt", "Cost & Management Accounting", r"cost\w*|management account\w*|inventory|plant controller|controle de gestion|controleur\w* de gestion|project (?:controller|account\w*)|kostenrechn\w*"),
        ("controllers", "Controllers & Financial Reporting", r"controller\w*|financial report\w*|consolidat\w*|ifrs|gaap|technical account\w*|revenue account\w*|sec report\w*|bilanzbuchhalt\w*"),
        ("bookkeeping", "Bookkeeping & General Ledger", r"book ?keep\w*|general ledger|gl|ledger|accounting (?:clerk|assistant|technician)|accounts (?:assistant|clerk|executive)|buchhalt\w*|boekhoud\w*|aide comptable"),
        ("accountants", "Accountants", r"account\w*|comptab\w*|contad\w*|contab\w*|ksiegow\w*|f&a|r2r|record to report|cpa"),
    ],
    "finance/markets": [
        ("quant_dev", "Quantitative Development & Trading Technology", r"(?:quant\w*|trading|algo\w*)(?: \w+)* (?:develop\w*|engineer\w*|programmer|systems?)|c\+\+|python|low latency"),
        ("quant_research", "Quantitative Research", r"quant\w*(?: \w+)* research\w*|quant\w* (?:analyst|strateg\w*|modell?\w*)|signal\w*|alpha|volatility|quant\w*"),
        ("commodities", "Commodities & Energy Trading", r"commodit\w*|power|gas|lng|oil|energy|metals|grain|agri\w*|freight|poultry"),
        ("structuring", "Derivatives & Structuring", r"derivativ\w*|structur\w*|options?|swaps?|exotic\w*|xva"),
        ("trading_ops", "Trading Support & Operations", r"support|operations|assistant|surveillance|coordinator|middle office"),
        ("traders", "Traders & Market Makers", r"trad\w*|market mak\w*|dealer|execution|broker|fixed income|etf"),
    ],
    "finance/insurance": [
        ("actuarial", "Actuarial", r"actuar\w*|aktuar\w*|actuaire"),
        ("claims", "Claims & Loss Adjusting", r"claim\w*|adjust\w*|sinistre\w*|schaden\w*|auto damage"),
        ("loss_control", "Loss Control & Insurance Surveying", r"loss control|survey\w*|inspect\w*|risk engineer\w*"),
        ("brokers", "Insurance Agents, Advisors & Brokers", r"agent|advis\w*|broker\w*|sales|producer|account (?:manager|executive)|courtier\w*|versicherungs\w*"),
        ("policy_ops", "Policy Administration & Insurance Operations", r"polic\w*|operations|administrat\w*|servic\w*|reinsur\w*|analyst|underwrit\w*"),
    ],
    "finance/credit_risk": [
        ("collections", "Collections & Recovery", r"collect\w*|recover\w*|arrears|inkasso\w*|recouvrement"),
        ("underwriting", "Underwriting", r"underwrit\w*"),
        ("lending", "Loans & Mortgages", r"loan\w*|mortgage\w*|lending|originat\w*|home finance|kredit\w*"),
        ("market_risk", "Market, Model & Counterparty Risk", r"market risk|model\w*|counterparty|quant\w*|treasury risk|liquidity|valuation"),
        ("credit_analysis", "Credit Analysis", r"credit\w*"),
        ("risk_mgmt", "Risk Management", r"risk\w*"),
    ],
    "finance/am": [
        ("wealth", "Wealth & Financial Advice", r"wealth|financial (?:advis\w*|plann\w*)|private bank\w*|client advis\w*|investment advis\w*|relationship manager|advis\w*|vermogens\w*|conseiller\w*"),
        ("portfolio", "Portfolio & Fund Management", r"portfolio|fund manag\w*|asset manag\w*|cio|multi asset"),
        ("invest_analysis", "Investment Analysis", r"analyst\w*|research\w*|associate|investment"),
    ],
    "finance/fin_ops": [
        ("branch", "Branch Banking & Tellers", r"teller|branch|personal bank\w*|universal bank\w*|relationship bank\w*|guichet\w*|schalter\w*|bankkaufm\w*|bankkauffr\w*"),
        ("kyc_ops", "KYC & AML Operations", r"kyc|aml|onboarding|due diligence"),
        ("settlements", "Settlements, Custody & Fund Administration", r"settlement\w*|custod\w*|clearing|fund admin\w*|middle office|trade support|reconcil\w*"),
        ("payments_ops", "Payments & Order-to-Cash", r"payment\w*|order to cash|procure to pay|o2c|otc|p2p|cash"),
    ],
    "finance/corpfin": [
        ("fpa", "FP&A", r"fp&a|financial planning|planning|budget\w*|forecast\w*"),
        ("bizfin", "Finance Business Partnering", r"business partner\w*|commercial finance|business finance|partner"),
        ("fin_analyst", "Financial Analysts", r"analyst\w*|analysis|associate|intern\w*"),
    ],
    "finance/ib": [
        ("mna", "Mergers & Acquisitions", r"m&a|merger\w*|acquisition\w*|advisory|transaction\w*"),
        ("cap_markets", "Equity & Debt Capital Markets", r"capital markets|ecm|dcm|leveraged|syndicat\w*"),
        ("corp_bank", "Corporate Banking", r"corporate bank\w*|commercial bank\w*|relationship"),
        ("restructuring", "Restructuring & Turnaround", r"restructur\w*|turnaround|insolvenc\w*|distress\w*"),
    ],
    "finance/pe_vc": [
        ("venture", "Venture Capital", r"ventur\w*|vc|startup\w*"),
        ("fund_ops", "Fund Accounting & Operations", r"fund account\w*|fund (?:operations|controller|admin\w*)|limited partner\w*|investor"),
        ("private_equity", "Private Equity & Growth", r"private equity|pe|growth equity|buyout|portfolio|deal|investment"),
    ],
    "finance/tax": [
        ("indirect_tax", "Indirect Tax, VAT & GST", r"indirect|vat|gst|sales tax|customs|umsatzsteuer\w*|tva"),
        ("transfer_pricing", "Transfer Pricing & International Tax", r"transfer pricing|international"),
        ("personal_tax", "Personal Tax & Preparation", r"personal|private client|prepar\w*|individual|expat\w*|seasonal"),
        ("corp_tax", "Corporate Tax", r"corporate|direct tax|provision|m&a|compliance"),
    ],
    # ------------------------------------------------------------------ operations
    "operations/facilities": [
        ("property_mgmt", "Property Management & Leasing", r"propert\w*|leas\w*|apartment\w*|residential|community manager|tenant|block manag\w*|immobilienverwalt\w*|gestion locative|hausverwalt\w*|hoa|rental|lettings?"),
        ("re_dev", "Real Estate Development & Investment", r"real estate|development|invest\w*|acquisition\w*|land|site selection|valuation|valuer|apprais\w*|immobili\w*|construction"),
        ("workplace", "Workplace & Office Experience", r"workplace|office|space|occupancy|experience|move"),
        ("janitorial_mgmt", "Soft Services & Cleaning Management", r"janitor\w*|soft service\w*|clean\w*|campus service\w*|custodial"),
        ("facilities_mgmt", "Facilities Management", r"facilit\w*|building|maintenance|estates|operations"),
    ],
    "operations/admin": [
        ("exec_assistant", "Executive & Personal Assistants", r"executive assistant|personal assistant|ea|pa to|executive administrative|assistant to|assistant\w* de direction|private secretary|executive secretary"),
        ("virtual_assistant", "Virtual Assistants", r"virtual"),
        ("reception", "Reception & Front Desk", r"recept\w*|front (?:desk|office)|switchboard|telephone operator|empfang\w*|standardiste|accueil"),
        ("data_entry", "Data Entry & Clerical", r"data entry|clerk\w*|typist|typing|mail ?room|filing|document\w*|back office|scanner|records"),
        ("office_mgmt", "Office Management", r"office (?:manager|coordinator|administrator|lead|assistant)|manager|buroleit\w*"),
        ("secretarial", "Administrative Assistants & Secretaries", r"admin\w*|secretar\w*|sekretar\w*|kauf\w*|assistant\w*|buro\w*|centralist"),
    ],
    "operations/manufacturing": [
        ("food_mfg", "Food & Drink Production", r"food|beverage|meat|dairy|bak\w*|brew\w*|bottling|poultry|snack|lebensmittel\w*|agroalimentaire|oven|sanitation"),
        ("textiles", "Textiles, Garments & Footwear", r"textil\w*|garment\w*|apparel|sew\w*|tailor\w*|seam\w*|weav\w*|knit\w*|upholster\w*|footwear|shoe|leather|couturi\w*|schneider\w*|embroider\w*|fashion|pattern maker|cutter"),
        ("printing_packaging", "Printing & Packaging", r"print\w*|packag\w*|(?:offset|digital|flexo) press|binder\w*|label\w*|corrugat\w*|druck\w*|imprim\w*|prepress|laminat\w*"),
        ("wood_furniture", "Furniture & Woodworking", r"furnitur\w*|wood\w*|cabinet\w*|millwork|sawmill|mobel\w*|ebenist\w*"),
        ("electronics_mfg", "Electronics & Semiconductor Production", r"electronic\w*|smt|solder\w*|pcb\w*|semiconductor|wafer|fab|cleanroom|harness|cable|avionic\w*|circuit|battery|cell"),
        ("pharma_device_mfg", "Pharma & Medical Device Production", r"pharma\w*|medical device|aseptic|fill|sterile|bio\w*|gmp|cgmp|cell therapy|tablet|capsule"),
        ("metal_mfg", "Metals, Foundry & Casting", r"metal\w*|foundry|cast\w*|forg\w*|steel|aluminium|aluminum|stamp\w*|extru\w*|plating|furnace|rolling|giesser\w*|fonderie"),
        ("chem_plastics", "Chemicals, Plastics & Composites", r"chemi\w*|plastic\w*|composite\w*|rubber|mold\w*|mould\w*|inject\w*|resin|paint|coating\w*|polymer"),
        ("production_planning", "Production Planning & Control", r"planner|planning|schedul\w*|control\w*|coordinator"),
        ("mfg_eng", "Manufacturing Engineering", r"engineer\w*|ingenieur\w*|process|methodes"),
    ],
    "operations/maritime_aviation": [
        ("rail_ops", "Rail Operations", r"rail\w*|train|station|signal\w*|track"),
        ("ports", "Ports, Harbours & Terminals", r"port|harbou?r|dock\w*|stevedore|terminal|longshore\w*|marina|hafen\w*"),
        ("drones", "Drone Pilots & Operators", r"drone\w*|uas|uav|remote pilot"),
    ],
    # ------------------------------------------------------------------ people
    "people/recruiting": [
        ("exec_search", "Executive Search & Headhunting", r"executive search|executive recruit\w*|headhunt\w*|leadership recruit\w*"),
        ("tech_recruiting", "Technical Recruiting", r"technical|tech|engineering|gtm|product|r&d|it recruit\w*"),
        ("recruit_ops", "Recruiting Operations & Coordination", r"operations|coordinat\w*|ops|systems|programs?|analytics|scheduler|candidate experience|employer brand\w*"),
        ("sourcing", "Sourcing", r"sourc\w*|research\w*"),
        ("agency", "Agency, Staffing & Recruitment Consultants", r"staffing|recruitment consultant|agency|temp\w*|personalberat\w*|resourc\w*|personaldisponent\w*"),
        ("inhouse", "In-House Talent Acquisition", r"talent|recruit\w*|acquisition"),
    ],
    "people/hr_ops": [
        ("payroll", "Payroll", r"pay ?roll|lohn\w*|paie|nomina\w*|personalverrechn\w*|time and absence"),
        ("hris", "HR Systems & Analytics", r"hris|workday|systems?|analy\w*|successfactors|hcm|data"),
        ("benefits_admin", "Benefits Administration", r"benefit\w*|leave|pension\w*"),
        ("hr_admin", "HR Administration", r"admin\w*|assistant|coordinat\w*|onboarding|operations|specialist|shared services|officer|ops"),
    ],
    "people/learning": [
        ("leadership_dev", "Leadership & Organisation Development", r"leadership|organi[sz]ation\w*|od|talent development|capability"),
        ("trainers", "Trainers & Facilitators", r"train\w*|facilitat\w*|coach|instructor|formateur\w*|ausbilder\w*"),
        ("l_and_d", "Learning Programmes", r"learning|l&d|development|education|enablement"),
    ],
    # ------------------------------------------------------------------ business
    "business/sales": [
        ("real_estate_sales", "Real Estate Sales & Letting", r"real estate|realtor|propert\w*|leasing|lettings?|estate agent|immobili\w*|new homes?|home sales|apartment\w*"),
        ("insurance_sales", "Insurance & Financial Product Sales", r"insurance|life insurance|casa|loan\w*|mortgage\w*|policy|versicherung\w*|bank\w*|wealth"),
        ("pharma_sales", "Pharma & Medical Device Sales", r"pharma\w*|medical|clinical|specialty|hospital|surgical|abm|tbm|area business|territory business|device\w*|diagnostic\w*|oncolog\w*|dental|therapeutic\w*|rheumatolog\w*|migraine|psychiatry"),
        ("auto_sales", "Vehicle Sales", r"automotive|auto|car|vehicle\w*|dealership|truck|motorcycle|automobil\w*|pre owned"),
        ("direct_sales", "Door-to-Door & Direct Sales", r"door to door|direct sales|entry level|canvass\w*|d2d|home improvement|solar|roofing|event sales|fundraiser"),
        ("technical_sales", "Technical & Industrial Sales", r"technical|industrial|equipment|engineering|application\w*|hvac|construction|electrical|machin\w*|technische\w*|building|materials|presales|pre sales"),
        ("fmcg_sales", "FMCG, Food & Distribution Sales", r"fmcg|food|beverage|grocery|distribut\w*|dealer|wholesale|trade|consumer|horeca|wine|spirits"),
        ("sales_mgmt", "Sales Management", r"sales (?:manager|director|lead|supervisor|head)|head of sales|director|vp|regional|area|zonal|vertriebsleit\w*|responsable commercial\w*|chief"),
    ],
    "business/marketing": [
        ("market_research", "Market Research & Consumer Insights", r"research\w*|insight\w*|consumer|survey\w*|marktforsch\w*"),
        ("martech", "Marketing Operations, CRM & Automation", r"operations|ops|crm|automation|technolog\w*|martech|systems|hubspot|salesforce|lifecycle|email"),
        ("ambassadors", "Brand Ambassadors & Promotions", r"ambassador\w*|promot\w*|street team|demonstrat\w*|sampling|hostess|activation\w*"),
        ("trade_mktg", "Trade, Retail & Channel Marketing", r"trade|retail|shopper|channel|partner\w*|customer|field"),
        ("ecommerce", "E-commerce & Marketplaces", r"e ?commerce|amazon|marketplace\w*|shopify|online"),
        ("digital_mktg", "Digital Marketing", r"digital|web\w*|online|sem|campaign\w*"),
        ("mktg_mgmt", "Marketing Management", r"manager|director|head|vp|chief|cmo|leiter\w*|responsable"),
    ],
    "trades/crafts": [
        ("tailoring", "Tailoring, Sewing & Upholstery", r"tailor\w*|seamstress\w*|sew\w*|stitch\w*|upholster\w*|alteration\w*|dressmak\w*|embroider\w*|schneider\w*|couturi\w*"),
        ("jewellery", "Jewellery, Watches & Engraving", r"jewel\w*|goldsmith\w*|silversmith\w*|watch\w*|horolog\w*|engrav\w*|gemolog\w*|diamond|bijouti\w*|juwelier\w*"),
        ("craft_makers", "Makers, Restorers & Instrument Technicians", r"furniture|cabinet|luthier|piano|instrument|potter\w*|ceramic\w*|glass\w*|restor\w*|conservator\w*|artisan\w*|cobbler|shoe\w*|leather\w*|basket"),
    ],
    "business/leadership": [
        ("executives", "Chief Executives & Managing Directors", r"ceo|coo|cfo|c[a-z]o|chief|managing director|president|chair\w*|board|founder\w*|geschaftsfuhr\w*|directeur general|director general|executive director"),
        ("regional_mgmt", "Country, Regional & Area Management", r"country|regional|region|area|territory|zonal|cluster|multi unit|multi site"),
        ("branch_mgmt", "Branch & Site Management", r"branch|site|location|store|niederlassung\w*|filial\w*"),
        ("general_mgmt", "General Management", r"general manager|gm|manager|management trainee|management train\w*"),
    ],
    "business/customer": [
        ("call_centre", "Call Centre & Telephone Support", r"call cent\w*|contact cent\w*|telephon\w*|telecall\w*|bpo|inbound|voice process|teleagent\w*"),
        ("member_services", "Member & Client Services", r"member\w*|client (?:service\w*|experience|care|relations|representative)|guest|resident"),
    ],
    "operations/trust_safety": [
        ("moderation", "Content Moderation", r"moderat\w*|content review\w*|reviewer"),
        ("fraud_abuse", "Fraud & Abuse Prevention", r"fraud|abuse|integrity|investigat\w*|risk"),
        ("ts_policy", "Trust & Safety Policy", r"polic\w*|legal|compliance|standards"),
    ],
    "business/consulting": [
        ("it_consulting", "Technology & Implementation Consulting", r"technolog\w*|implement\w*|it|sap|erp|salesforce|oracle|cloud|digital|systems?|software|data|functional|techno|technical|cyber|servicenow|dynamics|ai"),
        ("hr_consulting", "People & Organisation Consulting", r"hr|people|human|talent|organi[sz]\w*|change|payroll|benefits?|workday"),
        ("fin_consulting", "Finance, Risk & Deals Consulting", r"financ\w*|risk|deal\w*|tax|account\w*|transaction\w*|valuation|forensic\w*|insolvenc\w*|m&a|economic\w*"),
        ("ops_consulting", "Operations & Supply Chain Consulting", r"operation\w*|supply|procure\w*|lean|manufactur\w*|logistic\w*|process"),
        ("mgmt_consulting", "Strategy & Management Consulting", r"strateg\w*|management|engagement|transformation|business|partner|principal|associate"),
    ],
    "business/bd_strategy": [
        ("corp_dev", "Corporate Development & M&A", r"corporate development|corp dev|m&a|acquisition\w*|inorganic"),
        ("founders_office", "Founder's Office & Chief of Staff", r"chief of staff|founder\w*|office of the ceo|ceo office|special projects"),
        ("bids", "Bids, Tenders & Capture", r"bid\w*|tender\w*|proposal\w*|capture|rfp|presales"),
        ("strategy", "Strategy", r"strateg\w*"),
        ("bd", "Business Development", r"business development|development|growth|partner\w*|bd"),
    ],
    "business/comms": [
        ("investor_rel", "Investor Relations", r"investor\w*"),
        ("internal_comms", "Internal & Employee Communications", r"internal|employee|change"),
        ("pr_media", "PR & Media Relations", r"pr|public relations|media|press\w*|publicist|spokes\w*|newsroom"),
        ("corp_comms", "Corporate Communications", r"corporate|communicat\w*|kommunikation\w*|affairs|external"),
    ],
    # ------------------------------------------------------------------ design
    "design/industrial_design": [
        ("landscape_arch", "Landscape & Urban Design", r"landscape|urban"),
        ("interior", "Interior Design & Space Planning", r"interior\w*|space|innenarchitekt\w*|decorat\w*|set design\w*|exhibition|retail design\w*"),
        ("fashion", "Fashion, Textile & Jewellery Design", r"fashion|textil\w*|apparel|garment|jewell?ery|accessor\w*|footwear|shoe|stylist\w*|bijou\w*|modedesign\w*|pattern"),
        ("furniture_design", "Furniture & Lighting Design", r"furnitur\w*|lighting|mobel\w*|kitchen"),
        ("architecture", "Architecture", r"architect\w*|architekt\w*|arquitect\w*|bim|building|architettura"),
        ("product_ind", "Industrial & Product Design", r"industrial|product|cmf|packaging|cad|toy\w*|model ?mak\w*"),
    ],
    "design/graphic": [
        ("art_direction", "Art & Creative Direction", r"art director|creative (?:director|lead)|head of (?:design|creative)|directeur artistique|artdirect\w*"),
        ("illustration", "Illustration", r"illustrat\w*|comic|cartoon\w*|tattoo"),
        ("packaging_print", "Packaging, Print & Layout", r"packag\w*|print\w*|layout|dtp|pre ?press|sign\w*|production|mediengestalt\w*"),
        ("presentation", "Presentation & Marketing Design", r"presentation|marketing|thumbnail|social|email|web|digital|campaign"),
        ("branding", "Brand & Visual Identity", r"brand\w*|identity|visual"),
        ("graphic_designers", "Graphic Designers", r"graphi\w*|grafik\w*|design\w*|creative|visuali[sz]er"),
    ],
    "design/motion_video": [
        ("vfx_3d", "VFX & 3D", r"vfx|visual effects|3d|cgi|composit\w*|roto\w*|matchmove|lighting|fx|textur\w*|rigging|model\w*|houdini|maya"),
        ("motion", "Motion Graphics & Animation", r"motion\w*|animat\w*|storyboard\w*|2d|explainer"),
        ("video_editing", "Video Editing & Post Production", r"edit\w*|post|colou?r\w*|monteu\w*|cutter\w*|finishing"),
        ("videography", "Videography & Video Production", r"video\w*|cinematograph\w*|camera|content|multimedia|producer"),
    ],
    "design/writing": [
        ("technical_writing", "Technical Writing & Documentation", r"technical|documentation|docs|medical writ\w*|scientific|api|redakteur technisch\w*|manuals?"),
        ("ux_writing", "UX Writing & Content Design", r"ux|content design\w*|product content|conversation\w*"),
        ("copywriting", "Copywriting", r"copy ?writ\w*|copy|ad writer|texter\w*|redacteur\w*|creative writ\w*"),
        ("proofreading", "Editing & Proofreading", r"edit\w*|proof\w*|lektor\w*|correct\w*|fact check\w*"),
        ("scripts", "Scripts, Comedy & Storytelling", r"script\w*|comedy|story\w*|narrative|fiction|playwright"),
        ("content_strategy", "Content Writing & Strategy", r"content|blog\w*|writer\w*|strateg\w*"),
    ],
    # ------------------------------------------------------------------ media
    "media/performing": [
        ("musicians", "Musicians, Singers & Composers", r"music\w*|sing\w*|compos\w*|pianist|guitarist|organist|accompanist|orchestra\w*|dj|vocal\w*|violin\w*|band|songwriter|conductor"),
        ("actors", "Actors, Voice & Models", r"act(?:or|ors|ress|ing)|voice ?over\w*|voice (?:actor|artist|talent)|model|models|performer\w*|extras?|puppet\w*|character"),
        ("dance", "Dance & Choreography", r"danc\w*|choreograph\w*|ballet"),
        ("stage_tech", "Stage Management & Technical Theatre", r"stage\w*|theat\w*|light\w*|sound|props?|wardrobe|costum\w*|fly|rigger|scenic|technical director|audio|set|scenery|box office"),
    ],
    "media/language": [
        ("sign_language", "Sign Language", r"sign language|asl|bsl|deaf"),
        ("localization", "Localisation & Language Quality", r"locali[sz]\w*|language (?:lead|quality|specialist|expert|manager)|linguist\w*|transcreat\w*|subtitl\w*|caption\w*|transcri\w*"),
        ("interpreters", "Interpreters", r"interpret\w*|dolmetsch\w*|interprete\w*"),
        ("translators", "Translators", r"translat\w*|ubersetz\w*|traduct\w*|traduttor\w*|into \w+"),
    ],
    "media/sports": [
        ("sport_coaching", "Sports Coaching", r"coach\w*|entraineur\w*|entrenador\w*|trainer\w*|instructor"),
        ("scouting", "Scouting & Performance Analysis", r"scout\w*|analy\w*|performance|data|strength|conditioning"),
        ("officials", "Referees & Officials", r"referee\w*|umpire\w*|official\w*|timekeeper"),
        ("sport_mgmt", "Sports Management & Operations", r"manager|operations|director|coordinator|athletic\w*|marketing|administrat\w*|leisure"),
        ("athletes", "Athletes & Players", r"athlete\w*|player\w*|esports?"),
    ],
    "media/journalism": [
        ("photojournalism", "Photo & Video Journalism", r"photo\w*|video\w*|multimedia|mmj|visual"),
        ("presenters", "Anchors & Presenters", r"anchor\w*|present\w*|weather|meteorolog\w*|moderator\w*|host|rj|traffic"),
        ("producers", "News Production", r"produc\w*|news director|assignment|broadcast\w*|news desk"),
        ("book_publishing", "Books, Journals & Magazine Publishing", r"publish\w*|acquisitions?|commissioning|magazine|book|journal\b|verlag\w*|lektor\w*|managing editor|columnist"),
        ("editors", "News Editors", r"edit\w*|redakt\w*|newsroom|copy chief"),
        ("reporters", "Reporters & Correspondents", r"report\w*|correspond\w*|journalist\w*|writer|investigat\w*|bureau|periodist\w*|giornalist\w*"),
    ],
    "media/film_tv": [
        ("broadcast_eng", "Broadcast Engineering & Operations", r"broadcast\w*|master control|transmission|playout|studio (?:engineer|technical)|engineer\w*|technician|systems"),
        ("camera_sound", "Camera, Sound & Lighting Crew", r"camera\w*|sound|boom|light\w*|gaffer|grip|dop|floor manager"),
        ("tv_production", "TV & Streaming Production", r"produc\w*|television|tv|series|documentar\w*|research\w*|originals|post"),
    ],
    # ------------------------------------------------------------------ product
    "product/pm": [
        ("ai_pm", "AI & Data Products", r"ai|ml|machine learning|data|analytics|genai|llm|agents?|agentic"),
        ("growth_pm", "Growth & Monetisation", r"growth|moneti[sz]\w*|pricing|retention|activation|conversion|ads?|advertising"),
        ("platform_pm", "Platform, API & Infrastructure Products", r"platform|api|apis|infrastructure|developer|cloud|security|core|technical|integrations?|identity"),
        ("payments_pm", "Payments & Fintech Products", r"payment\w*|fintech|lending|card\w*|banking|crypto|wallet|billing|risk|fraud"),
        ("consumer_pm", "Consumer & Mobile Products", r"consumer|mobile|app|ios|android|experience|marketplace|search|social|commerce|shopping"),
        ("hardware_pm", "Hardware & Device Products", r"hardware|device\w*|robot\w*|silicon|battery|vehicle\w*|sensor\w*|medical|iot"),
        ("product_owner", "Product Owners", r"product owner|owner"),
        ("product_leaders", "Product Leadership", r"head|director|vp|chief|cpo|group|lead|principal"),
    ],
    "product/program": [
        ("construction_pm", "Construction & Engineering Projects", r"construct\w*|engineering|infrastructure|civil|energy|electrical|mechanical|building|capital|install\w*|solar|data ?cent\w*|(?<!on )site|bau\w*|travaux|rail|water"),
        ("it_delivery", "IT Delivery, Agile & Scrum", r"it|scrum\w*|agile|delivery|software|release|sap|digital|erp|systems?|technology|cloud|cyber"),
        ("pmo", "PMO & Portfolio", r"pmo|portfolio|governance|coordinat\w*|planner|controls?"),
        ("clinical_pm", "Clinical & Life-Science Projects", r"clinical|pharma\w*|medical|health\w*|study|trial|bio\w*|regulatory"),
        ("creative_pm", "Marketing, Creative & Event Projects", r"marketing|creative|event\w*|content|media|design|brand|campaign|studio|localization"),
        ("program_mgmt", "Programme Management", r"program\w*"),
    ],
}

# ------------------------------------------------------------------ specialities, and the words for them
# Specialities that were missing altogether: (field, id, display name). `taxonomy` adds them to
# its tree; the words that lead to them are in KEYWORDS below.
NEW_SPECIALITIES = [
    ("education", "childcare", "Childcare & Early Years"),
    ("education", "library", "Libraries, Museums & Archives"),
    ("public", "emergency_services", "Police, Fire & Emergency Services"),
    ("public", "local_gov", "Local Government & Citizen Services"),
    ("public", "community", "Community & Social Support"),
    ("public", "faith", "Faith & Ministry"),
    ("business", "leadership", "General & Executive Management"),
    ("operations", "trust_safety", "Trust, Safety & Content Moderation"),
    ("trades", "crafts", "Crafts, Tailoring, Jewellery & Repair"),
    ("hospitality", "casino", "Casino & Betting"),
    ("hospitality", "funeral", "Funeral & Memorial Services"),
    ("media", "performing", "Performing Arts & Music"),
    ("media", "language", "Translation & Language Services"),
]
NEW_FIELDS = [
    ("environment", "Agriculture, Environment & Natural Resources", [
        ("farming", "Farming, Livestock & Crops"),
        ("forestry_fishing", "Forestry & Fisheries"),
        ("conservation", "Conservation, Wildlife & Parks"),
        ("env_science", "Environmental Science & Consulting"),
        ("sustainability", "Sustainability & ESG"),
        ("water_waste", "Water, Waste & Recycling"),
        ("mining", "Mining, Geology & Quarrying"),
        ("oil_gas", "Oil & Gas Field Operations"),
    ]),
]

# Words that settle the speciality (depth 2), in the same form as taxonomy's own lists: folded,
# whole words, longest phrase first. Found in the titles of 1,646 small employers (salons, clinics,
# contractors, churches, farms) whose roles had no category. An ordinary word is here only inside a
# phrase that has one meaning.
KEYWORDS = {
    "operations/supply_chain/lastmile": """delivery boy|delivery partner|delivery executive|delivery associate""",
    "finance/markets": """stockbroker""",
    "public": """civil service""",
    "data_ai/research": """archaeological|archaeology|archaeological technician|cultural resource|cultural resources|cultural resource technician|archaeologist|anthropologist|economist|economists|sociologist|historian|astronomer|astrophysicist|oceanographer|seismologist|entomologist|social scientist|demographer|lexicographer""",
    "operations/maritime_aviation": """deckhand|deck hand|able seaman|bosun|boatswain|ship crew|stevedore|docker worker|longshoreman|drone operator|uav operator""",
    "healthcare/biotech": """bioinformatician|bioinformaticians|biostatistician""",
    "hospitality/funeral": """funeral|funeral director|funeral arranger|funeral attendant|mortician|embalmer|undertaker|crematorium|crematory|cemetery|gravedigger|grave digger|memorial counselor|memorial park|thanatopraxie|bestatter|pompes funebres""",
    "hospitality/casino": """dealer trainee|dual dealer|dual rate dealer|dual rate supervisor|21 dealer|craps dealer|baccarat dealer|roulette dealer|race and sports|keno|slot host|casino host|player development|croupier|casino dealer|casino|table games|table games dealer|slot attendant|slot technician|pit boss|poker dealer|cage cashier|betting|bookmaker|sportsbook|bingo|gaming floor|game dealer|
dice dealer|dealer 21|slot floorperson|slot floor person|slot service|slot supervisor|slot assistant shift manager|slot shift manager|slot operations|cage shift manager|cage supervisor|cage manager|cage player services|cage services|count team|count team member|count room|card room|main banker|casino banker|gaming supervisor""",
    "trades/crafts": """tailor|tailors|seamstress|seamstresses|sewing|sewer operator|sewing machine operator|upholsterer|upholstery|alterations|dressmaker|embroidery|embroiderer|jeweller|jeweler|jewellery maker|jewelry|jewellery|bench jeweler|goldsmith|silversmith|watchmaker|horologist|engraver|gemologist|piano tuner|piano technician|luthier|instrument repair technician|potter|glassblower|glass blower|furniture maker|furniture restorer|cobbler|shoemaker|shoe repair|leatherworker|artisan|farrier|taxidermist|chimney sweep|schneider|couturiere|bijoutier""",
    "engineering/hardware": """secure communications""",
    "people/hr_ops": """benefit administrator|benefits administrator|benefits associate|benefits coordinator|employee experience|hr administrator|
people analytics""",
    "public/defence": """osint|osint analyst|open source intelligence|intelligence officer""",
    "finance/corpfin": """cfo|chief financial officer|finance director|directeur financier|fractional cfo""",
    "product/pmm": """director of product marketing""",
    "product/product_ops": """director of product operations""",
    "design/product_design": """director of product design""",
    "media/film_tv": """senior producer|producer|multimedia|
av manager|a v manager""",
    "design/graphic": """graphics artist|visual communication|web designer print""",
    "product/pm": """director of product|product director""",
    "operations/supply_chain": """logistician|transport coordinator|transportation coordinator|edi specialist|returns coordinator|postman|postwoman|mail carrier|letter carrier|mail sorter|postal worker|postbote|facteur""",
    "operations/supply_chain/warehouse": """inventory clerk|parts clerk|dispatch clerk|order selector|order selectors|warehouseman|material handling|receiver|sorter|furniture movers|mover|movers|warehouse clerk|loader|unloader|stocker|stockers|cross dock|cross docking|lagerarbeiter|lagermitarbeiter|lagerist|staplerfahrer|magazziniere|
warehouser|reach stacker operator|yard tech|yard supervisor|stockperson""",
    "operations/manufacturing/quality": """nde|ndt|ndt technician|cwi|welding inspector|qa manager|quality director|director of quality|quality supervisor|quality coordinator|csv specialist|fsqa|quality systems specialist|quality systems manager|quality assurance auditor|quality auditor|food safety auditor|food safety|in process qa""",
    "operations/manufacturing/prod_ops": """line lead|team assembler|extrusion operator|lamination operator|saw operator|press brake operator|casting operator|melting operator|die operator|hand weaver|machine setter|quality operator|packaging specialist|utilities operator|boat builder|engine builder|paint line|production shift supervisor|process operator|chemical operator|cleanroom operator|plant operator|pattern maker|production worker""",
    "operations/facilities": """right of way agent|property management|leasing agent|leasing consultant|community association manager|site selection|building services|building manager|tenant|resident manager|apartment manager|real estate agent property|estates""",
    "operations/admin": """office assistant|administrative specialist|administrative assistants|administrative associate|administrative officer|administrative coordinator|administrative support|administrative services|admin assistant|administrator|document control|document control specialist|document controller|typist|clerical|executive support|front office|front office specialist|front office supervisor|branch admin|office boy|office helper|peon|burokaufmann|burokauffrau|sachbearbeiter""",
    "product/program": """program coordinator|program analyst|program director|program assistant|program aide|program support|program administrator|management and program analyst|project coordinator|project executive|preconstruction|preconstruction manager|commissioning manager|implementation specialist|implementation manager|programme coordinator|
project controls|project controls specialist|programme delivery""",
    "business/comms": """communication officer|communications specialist|communications coordinator|communications officer corporate""",
    "business/bd_strategy": """proposal manager|proposal coordinator|proposal analyst|proposal specialist|proposal writer|entrepreneur in residence""",
    "business/sales": """salesperson|salespeople|salesman|saleswoman|canvasser|canvassers|field canvasser|lead generator|account coordinator|commercial director|commercieel medewerker|business owner|promoter|vertriebsmitarbeiter|commerciale|agente de ventas|field executive|field sales executive|tele caller|telecaller|
national accounts manager|territory executive""",
    "business/customer": """client services representative|client service representative|client services|client experience|client representative|client solutions|member services|member service representative|member service advisor|member service advisors|membership coordinator|membership|merchant success|telephone operator|appointment specialist|client relations|resident services""",
    "legal/counsel/contracts": """contract specialist|contracts specialist|contract analyst|contracts analyst|contracts|director of contracts""",
    "legal/compliance": """due diligence analyst|due diligence specialist|kyc|kyb|public records""",
    "finance/credit_risk": """loss mitigation|risk officer|risk associate|loan processor|loan originator|mortgage loan originator|mortgage""",
    "finance/am": """wealth associate|investment professional|investments""",
    "finance/insurance": """adjuster|adjusters|claims adjusters|insurance agent|insurance agents|insurance advisor|insurance broker|insurance producer|claims coordinator|claims|liability examiner|insurance agency""",
    "finance/accounting": """audit associate|audit associates|audit intern|audit internship|audit senior|audit staff|audit manager|audit supervisor|audit analyst|audit|billing specialist|billing clerk|billing coordinator|billing analyst|billing|bookkeeping|fiscal officer|treasurer|controllers|budget analyst|budget coordinator|cost analyst|premium auditor|ksiegowa|ksiegowy|contabile|boekhouder|contador|contadora|comptable|buchhalter|buchhalterin|ca articleship|articleship|article assistant|articled assistant""",
    "finance/tax": """tax intelligence analyst|steuerberatung|salt manager|tax preparer|tax preparers|tax accountant""",
    "engineering/security": """threat intelligence analyst|
ot security officer|it security officer|cyber security officer|cybersecurity officer|ot security""",
    "business/marketing": """market intelligence|market intelligence analyst|influencer strategist|digital strategist|amazon ad specialist|amazon account specialist|multimedia associate""",
    "engineering/core_eng": """system safety|systems safety|system safety engineer|systems safety engineer|functional safety|functional safety engineer|passive safety|homologation engineer|homologation|civil eit|eit|job captain""",
    "operations/manufacturing/ehs": """safety engineer|safety manager|safety specialist|safety coordinator|safety director|safety supervisor|safety technician|safety advisor|safety trainer|safety inspector|occupational safety|industrial hygienist|prevencionista de riesgos|prevencion de riesgos laborales|sicherheitsfachkraft|
hse qa manager|hse manager|industrial hygiene manager|industrial hygiene""",
    "operations/trust_safety": """trust and safety|trust safety|content moderator|content moderators|content moderation|content reviewer|community moderator|moderation|safeguards enforcement""",
    "business/leadership": """ceo|coo|chief executive officer|chief executive|chief operating officer|chief commercial officer|chief administrative officer|managing director|executive director|executive chairman|board member|board of directors|country manager|general manager|assistant general manager|regional manager|regional director|area manager|area director|branch manager|assistant branch manager|multi unit manager|cluster manager|management trainee|management training program|geschaftsfuhrer|directeur general|niederlassungsleiter""",
    "data_ai/data": """data mining|datamining|statistician|sql analyst|statisticians""",
    "operations/bizops": """process mining""",
    "healthcare/nursing": """personal care aide|personal care aides|personal care attendant|personal care worker|home care aide|home care aides|home care worker|
        care aide|care aid|care partner|care companion|caregivers|care givers|care giver|companion caregiver|live in companion|home companion|companion|resident assistant|resident aide|
        resident care assistant|resident care aide|resident care associate|resident care partner|resident care coordinator|resident care director|direct care worker|direct care staff|direct care|
        direct support|direct support professionals|hha|pca|pcw|stna|gna|cnas|hhas|lpns|lvns|rns|nurses|nps|np|aprn|aprns|arnp|fnp|pmhnp|agnp|don|adon|director of nursing|
        medication aide|medication technician|med tech|med aide|medication tech|acma|nurse practitioners|nurse midwife|school nurse|hospice nurse|hospice aide|wellness nurse|
        assisted living caregiver|residential support worker|sterile nurse|mds coordinator|private duty|house parent|relief care worker|respite worker|respite care|respite provider|habilitation|
        pielegniarka|enfermera|enfermero|enfermeiro|enfermeira|infirmiere|infirmier|krankenschwester|krankenpfleger|verpleegkundige|infermiere|infermiera|sjukskoterska|sykepleier|care manager|care managers|care associate|resident care|resident care aides|memory care|medtech|care tech|health services director|director of health and wellness|respite|doula|residential dsp|support dsp|dsp customized|professional dsp|dsp job coach|dsp overnight|dsp group home|dsp caregiver|dsp residential|dsp weekend|dsp part time|dsp full time""",
    "healthcare/allied_health": """echo technician|echo vascular technician|vascular technician|vascular technologist|cath lab technologist|cath lab technician|cath lab tech|ekg technician|ecg technician|physical therapist assistant|physical therapy assistant|pta|ptas|cota|cotas|slp|slps|slpa|speech language pathology|speech language pathologists|speech pathologist|speech therapist|
        bcba|bcbas|bcaba|rbt|rbts|registered behavior technician|behavior analyst|board certified behavior analyst|behavior technician|behaviour technician|behavioral technician|behaviour analyst|behavior interventionist|aba therapist|aba|autism|
        licensed clinical social worker|lcsw|lmsw|lcswa|social workers|clinical social worker|optician|opticians|ophthalmic technician|ophthalmic assistant|optometric technician|optometrist|optometry|
        nuclear medicine technologist|ct technologist|mri technologist|mammography technologist|mammographer|x ray tech|xray tech|x ray technologist|rad tech|radiologic technologist|radiation therapist|ultrasound tech|ultrasound technologist|echo tech|cath lab tech|ekg technician|
        dental assistant|dental assistants|dental hygienists|dental nurse|dental receptionist|orthodontic assistant|pharmacy technician|pharmacy assistant|pharmacy tech|
        medical assistants|ccma|medical laboratory technician|mlt|mls|histotech|phlebotomists|polysomnographic technologist|sleep technologist|eeg technologist|athletic trainer|athletic trainers|exercise physiologist|kinesiologist|
        recreation therapist|recreational therapist|music therapist|art therapist|play therapist|activity therapist|chiropractor|chiropractic assistant|podiatrist|osteopath|orthotist|therapy assistant|rehab technician|rehab aide|physical therapy aide|
        psychometrist|psychometrician|surgical technician|surgical technologists|anesthesia technician|endoscopy technician|dietician|dietitians|registered dietitian|hearing aid specialist|hearing instrument specialist|hearing|activities coordinator|activities director|activities assistant|activity assistant|activity coordinator|activity director|life enrichment|physiotherapie|physiotherapeut|physiotherapeutin|ergotherapeut|ergotherapeutin|logopade|logopadin|ergotherapie|kinesitherapeute|orthophoniste|ergotherapeute|fisioterapeuta|fysiotherapeut|lifestyle assistant|lifestyle director|life engagement|celebrations coordinator|celebrations|efda|expanded function dental assistant|hygienist|augenoptiker|optico|opticien|ottico|ophthalmic tech|ophthalmic|x ray mri|ultra sound|hyperbaric|nuclear med|developmental therapist|nutrition aide|surgical coordinator|kinderpsychologe|resident transport|embryologist|andrologist|acupuncture|genetic counselor|genetic counsellor|dental hygienist|dental technician|medical physicist|dosimetrist|radiation protection|health physicist""",
    "healthcare/physician/psych": """licensed professional counselor|lpc|lmft|lmhc|lcmhc|lcmhca|marriage and family therapist|residential counselor|behavioral health|behavioural health|mental health therapist|mental health counselor|psychotherapist|outpatient therapist|
        clinical therapist|family therapist|school psychologist|neuropsychologist|substance abuse counselor|addiction counselor|cadc|psychiatric technician|psychological associate|therapist|therapists|primary therapist|dbt therapist|act therapist|telepsychiatrist|treatment specialist|residential treatment|psychologue|psycholog|psychologe|psychologin|psicologo|psicologa|spravato""",
    "healthcare/pharma/medical_affairs": """thought leader liaison|field medical|medical affairs director""",
    "healthcare/health_admin": """medical superintendent|nursing superintendent|hospital superintendent|unit clerk|unit secretary|patient care coordinator|patient care representative|medical biller|medical front desk|medical office|medical office manager|medical office receptionist|medical scheduler|patient scheduler|scheduling specialist|
        surgery scheduler|authorization specialist|insurance verification|ehr|emr|referral coordinator|intake coordinator|intake specialist|clinic manager|clinic coordinator|clinic administrator|nursing home administrator|
        assisted living director|executive director senior living|assisted living administrator|care center administrator|program nurse administrator|front office medical|patient navigator|patient advocate|certified coder|outpatient coding|inpatient coding|coding appeals|rcm|treatment coordinator|treatment co ordinator|administrative care coordinator|home health liaison|health services manager|patient billing|patient billing specialist""",
    "healthcare/veterinary": """dog walker|dog walkers|dog groomer|pet groomer|groomer|pet sitter|pet sitters|pet care|dog trainer|dog bather|bather|kennel|kennel technician|kennel assistant|doggy daycare|dog daycare|animal caretaker|animal care|animal shelter|
        veterinary receptionist|veterinary|veterinarians|dvm|zookeeper|zoo keeper|horse trainer|groom|cat sitter|tiermedizinische fachangestellte|tierarzt|veterinaire|veterinario|pet|dog handler|groomers|grooming manager|pet stylist|vet|vets|farm vet|equine""",
    "healthcare/emergency": """emts|paramedics|ambulance driver|rettungssanitater|notfallsanitater|ambulancier|emergency room technician|er technician|er tech""",
    "hospitality/fnb": """bus person|busperson|greeter|servers|servers and bartenders|restaurant server|server assistant|food server|cocktail server|banquet server|dining server|dining room server|dining room|dining room attendant|dining services|food runner|food runners|runner|runners|host hostess|hostess|hosts|restaurant host|
        bussers|busser|busboy|barback|bar back|bar manager|bar lead|baristas|bartenders|mixologist|sommelier|brewer|brewmaster|cellarman|cooks|line cooks|prep cooks|pizza maker|pizza cook|pizzaiolo|sushi chef|grill|deli clerk|deli|meat cutter|butcher|cake decorator|pastry cook|bakers|bakery|
        dishwashers|dish washer|dishwasher|front of house|back of house|foh|boh|expeditor|expo|restaurant team member|restaurant shift leader|restaurant shift manager|restaurant general manager|restaurant assistant manager|restaurant supervisor|restaurant crew|kitchen|kitchen staff|kitchen crew|
        breakfast attendant|breakfast cook|cafe|coffee shop|coffee|catering assistant|caterer|concession|concessions|concession stand|food service|foodservice|cafeteria|school cafeteria|food prep|food preparation|sandwich artist|sandwich maker|crew member|crew leader restaurant|cheesemonger|
        fishmonger|chocolatier|pastry chef|garde manger|culinary|waiters|waitresses|winery|wine steward|tasting room|catering driver|dietary cook|dietary|cantine|pizza|pizza manager|steakhouse|smoothie|ice cream|cold prep|front counter|counter team member|curbside|dining room manager|miembro del equipo de cocina|sandwich|dishwashier|taco|burger|bagel|hourly manager|winemaker|distiller|cheesemaker|brewery|cellar hand|food technologist|cameriere|kucharz|garcom|kelner|kelnerka|kitchen hand|aiuto cuoco|
beverage server|snack bar|snack bar attendant|beverage porter|beverage assistant manager|beverage manager|beverage supervisor|concessions supervisor|concessions attendant""",
    "hospitality/hotel_ops": """hotel night clerk|hotel clerk|front desk hotel|hotel front desk|hotel housekeeping|hotel housekeeper|hotel assistant general manager|lifeguard|lifeguards|pool attendant|recreation attendant|recreation assistant|valet|valets|guest service|guest services|butler|night audit|
        resort manager|innkeeper|hostel|room cleaner|campground|houseperson|door person|doorperson|restroom attendant|sorority house director|marina attendant|
guest room attendant|guest room assistant supervisor|guest room supervisor|evs attendant|evs operator|heavy duty porter""",
    "hospitality/retail_ops": """retail associate|retail assistant|retail shift lead|retail supervisor|retail team member|retail|budtender|dispensary associate|dispensary manager|dispensary|key holder|keyholder|shop assistant|shop manager|shopkeeper|store clerk|
        grocery clerk|produce clerk|retail clerk|grocery night clerk|store night clerk|courtesy clerk|front end clerk|fuel clerk|dairy clerk|frozen food clerk|meat clerk|seafood clerk|
        bakery clerk|floral clerk|liquor clerk|general merchandise clerk|merchandise clerk|e commerce clerk|ecommerce clerk|stock clerk|night stock clerk|grocery stock clerk|night crew clerk|overnight clerk|supermarket clerk|
        produce|grocery|cashiers|florist|floral designer|floral|sales floor|thrift store|boutique|store director|store team member|store keeper|department manager|convenience store|merchandise associate|cash register|shopper|trading card|trading cards|collectibles|auctioneer|pawnbroker|antiques|
mercantile""",
    "hospitality/beauty_wellness": """stylist|hair stylists|salon|salon coordinator|salon receptionist|barbers|lash artist|lash|waxing specialist|nail tech|manicurist|massage therapists|massage|lmt|masseuse|masseur|spa|spa receptionist|spa coordinator|med spa|estheticians|tanning|
        yoga teacher|yoga|pilates instructor|pilates|barre instructor|group fitness instructor|fitness instructor|fitness|fitness manager|gym manager|gym|personal trainers|personal trainer|fitness trainer|yoga instructor|stretch therapist|flexologist|zumba instructor|cycle instructor|spin instructor|tattoo artist|piercer|kosmetikerin|estheticienne|crossfit coach|strength coach|stretch and mobility|kidstrong coach|personal training|boxing coach|makeup artist|make up artist|acupuncturist|reflexologist|aromatherapist|reiki|body piercer|mehendi artist|mehndi artist|mehndi""",
    "hospitality/events": """event staff|event server|event assistant|event host|event attendant|event captain|party host|event setup|usher|ushers|box office|ticket taker|event sales manager|weddings|wedding coordinator|banquet captain|venue coordinator|event operations|guest experience associate|event services|event services manager|event center|conference manager|event development manager|events|
tour coordinator|booking coordinator|event meeting manager|will call coordinator""",
    "hospitality/travel": """travel coordinator|travel specialist|tour leader|travel planner|tourism|excursion guide|reisekaufmann|reiseberater|agent de voyages|car rental|car rentals|rental agent|rental ambassador|program leader travel""",
    "trades/electrical_trade": """electricians|journeyman electrician|apprentice electrician|electrician apprentice|electrical helper|solar installer|solar technician|solar|solar panel|pv installer|wind technician|wind turbine|wind turbine technician|
        low voltage technician|low voltage|fire alarm technician|fire alarm|alarm technician|alarm installer|security system installer|security systems technician|access control technician|av technician|audio visual technician|av installer|av install technician|
        fiber technician|fiber optic|fiber splicer|cable technician|cable installer|telecommunications technician|telecom technician|tower technician|tower climber|controls technician|instrument technician|instrumentation|plc technician|generator technician|
        linemen|journeyman lineman|line worker|lineworker|groundman|meter technician|ev charging|electrical installer|electrical foreman|elektrohelfer|monteur reseaux|electrical assistant|electrical service manager|alarm operator|ev charger|battery technician""",
    "trades/mech_trade": """heavy equipment technician|heavy equipment technicians|heavy equipment mechanic|heavy equipment mechanics|heavy equipment pm technician|mobile equipment technician|mobile equipment mechanic|mobile compactor repair|compactor technician|repair technician overhead crane|overhead crane technician|hvac|hvac installer|hvac service technician|hvac technicians|hvac tech|refrigeration|refrigeration mechanic|plumbers|plumbing|plumber helper|plumbing technician|plumbing service technician|pipefitter|pipe fitter|pipefitters|pipe layer|steamfitter|sprinkler fitter|
        welders|welding|fabricator|metal fabricator|fitter welder|cnc|cnc machinist|cnc programmer|cnc lathe|cnc mill|cnc operator|machinists|machine shop|toolmaker|tool maker|tool and die maker|mold maker|grinder|elevator mechanic|elevator technician|elevator constructor|lift engineer|
        boiler|boiler operator|boiler technician|chiller|chiller technician|gas fitter|gas engineer|drain technician|drain cleaning|septic|diesel technician|diesel mechanics|crane mechanic|fleet mechanic|mechanics|locksmith|appliance technician|appliance repair|garage door technician|garage door installer|sheet metal|ironworker|blacksmith|mechanical helper|millwrights|small engine mechanic|kaltetechniker|anlagenmechaniker|frigoriste|chauffagiste|plombier|fontanero|idraulico|loodgieter|
diesel tech|diesel technicians|diesel shop|fleet technician|pm tech|truck to truck technician|drill bit repair technician|mud motor shop tech|
fixture and tooling specialist""",
    "trades/construction": """carpenters|carpentry|cabinet installer|cabinet maker|cabinetmaker|finish carpenter|trim carpenter|framer|framing|painters|painting|house painter|caulker|drywall|drywall finisher|drywaller|taper|plasterers|concrete|concrete finisher|cement mason|masons|bricklayer|brick mason|
        paver|pavers|paving|asphalt|earthwork|excavator operator|excavation|heavy civil|heavy equipment operators|heavy equipment|equipment operator|equipment operators|drill operator|drill rig operator|driller|skid steer operator|roofers|roofing|siding|insulation|insulator|glazier|glass installer|window installer|
        window tint|gutter installer|scaffolding|flooring|flooring installer|floor installer|tile setter|tile installer|tiler|countertop|bath installer|bathroom installer|bathroom remodeler|kitchen installer|shower installer|remodeler|remodeling|renovation|handyman|handyperson|handymen|handy person|
        restoration technician|water damage|mitigation technician|abatement|demolition|general labor|general labour|laborers|labourers|construction laborer|helper|site manager|site superintendent|superintendents|construction superintendent|foremen|forewoman|estimators|general contractor|pool technician|
        fence installer|fencing|sign installer|installers|furniture installer|steel erector|steel worker|ironworkers|surveyor helper|home inspector|building inspector|construction manager|construction inspector|joinery|carpenter joiner|bench joiner|shopfitter|door installer|drilling operator|paint crew|windows and doors|sidewalk|driveway crew|craftsman|utility line locator|underground utility|commercial diver|cad technician|pedreiro|maler und lackierer|maler|lackierer|bauhelfer|muratore|elevateur""",
    "trades/auto_trade": """automotive technicians|automotive|auto technician|auto technicians|auto tech|automotive mechanic|automotive service|tire tech|tyre fitter|tyre technician|lube tech|body technician|body shop technician|auto body|auto body technician|collision|collision technician|collision repair|car detailer|
        auto detailer|detailers|car wash|car wash attendant|service director automotive|service writer|lot porter|porter automotive|lot attendant|auto glass|auto glass technician|windshield|motorcycle technician|bike mechanic|bicycle mechanic|rv technician|rv|automotive parts|parts counter|dealership|smog technician|vehicle inspector|parts department|parts manager|parts associate|parts employee|service porter|service bdc|service department|powersports|vehicle attendant""",
    "trades/driving": """yard hostler|hostler|yard spotter|shunt driver|cdl|cdl a|cdl b|class a driver|truck drivers|drivers|box truck|box truck driver|route driver|school bus|school bus driver|transit operator|transit driver|bus operator|bus operators|shuttle driver|shuttle|van driver|dispatcher|truck dispatcher|dump truck|tow truck|tow truck operator|
        yard switcher|yard jockey|yard driver|snow plow|snow plow operator|owner operator|owner operators|taxi|street sweeper|school bus monitor|bus monitor|bus attendant|train driver|lokfuhrer|triebfahrzeugfuhrer|machinist trein|yard goat|driving team|hauler|equipment hauler|transport driver""",
    "trades/security_services": """security guards|security officers|unarmed security|armed security|armed guard|armed officer|armed security officer|unarmed|security patrol|door supervisor|executive protection|close protection|protective services officer|security agent|security shift supervisor|surveillance officer|safety and security|security and safety|safety security|surveillance|store detective""",
    "trades/cleaning": """hydroblast|hydroblast technician|hydroblasting|hydroblasting technician|hydro blaster|industrial cleaning|industrial cleaner|industrial cleaning technician|tank cleaner|tank cleaning|vacuum truck technician|janitorial|janitors|custodial|custodians|cleaners|cleaning|cleaning technician|house cleaner|house cleaners|residential cleaner|maid|maids|housekeepers|carpet cleaning|carpet cleaner|window cleaner|window washer|pressure washer|pest control technician|pest technician|pest|exterminator|laundry|laundry worker|
        dry cleaner|presser|sanitation|sanitation technician|sanitor|caretaker|hausmeister|femme de menage|hauswirtschaft""",
    "trades/landscaping": """landscaper|landscapers|landscape technician|landscape crew|landscape foreman|landscape laborer|landscape|lawn care|lawn technician|lawn|turf|turf care|irrigation technician|irrigation|arborist|tree climber|tree trimmer|tree care|groundskeeper|groundskeeping|grounds|grounds crew|grounds maintenance|greenkeeper|greenskeeper|
        golf course|gardeners|garden center|garden|gartner|landschaftsgartner|paysagiste|jardinier|jardinero|hovenier|pond technician|snow removal|salt truck|groundperson|irrigator|horticulturalist|tree surgeon""",
    "trades": """field technician|service technicians|technicians|utility locator|field tech|apprentice|utility worker|utility""",
    "education/childcare": """trainee educator|nursery supervisor|infant nursery|early childhood|room leader childcare|teacher s aide pre k|childcare|child care|childcare worker|childcare provider|child care worker|child care provider|daycare|day care|daycare teacher|daycare assistant|nanny|nannies|nanny housekeeper|household manager|babysitter|babysitters|baby sitter|au pair|nursery assistant|nursery worker|nursery attendant|nursery practitioner|nursery nurse|nursery manager|
        infant teacher|toddler teacher|infant toddler|infant toddler teacher|toddler|classroom floater|floater teacher|head start|early head start|early childhood|early childhood educator|early childhood teacher|early learning|early years|early years practitioner|early years educator|after school|after school program|afterschool|before and after school|
        group leader|group leaders|camp counselor|camp counselors|camp director|summer camp|day camp|child development|preschool assistant|preschool director|child watch|kids club|youth counselor|youth program|child and youth program|erzieher|erzieherin|padagogische fachkraft|kinderpfleger|kinderpflegerin|kita|kindergarten|creche|auxiliaire de puericulture|educateur de jeunes enfants|nursery jobs|babysitting|babysitting jobs|nursery caregiver|group leader school|kids|preschool teaching assistant|preschool teacher assistant|childminder|governess|anganwadi worker|anganwadi|
early educator|lead early educator|educational leader|pre k teacher|pre k teachers aide""",
    "education/library": """librarian|librarians|library|library assistant|library technician|library media specialist|archivist|archives|museum|museum educator|curator|gallery assistant|gallery manager|docent|bibliothecaire|bibliothekar|collections manager museum|conservator|heritage""",
    "education/school_teaching": """teachers|elementary teachers|elementary|sped|sped teacher|sped ta|ese teacher|math teacher|science teacher|english teacher|music teacher|art teacher|dance teacher|piano teacher|guitar teacher|voice teacher|dedicated aide|instructional aide|instructional assistant|teacher aide|teachers aide|teacher assistant|teaching assistants|paraeducator|paraprofessionals|
        special education paraprofessional|learning specialist|reading specialist|literacy coach|reading interventionist|interventionist|substitute teachers|substitute|long term substitute|student teacher|school counselors|guidance counselor|lead teacher|assistant teacher|co teacher|theatre teacher|physical education teacher|resource teacher|lehrer|lehrerin|lehrkraft|professeur|enseignant|enseignante|profesor|profesora|maestra|insegnante|nauczyciel|perma sub|instructional|visual arts teacher|english language arts|instructors fine arts|intervention specialist|lerarenopleiding|leerkracht|docente|docenti|language arts|tgt|pgt|prt teacher|shiksha""",
    "education/higher_ed": """adjunct faculty|clinical faculty|adjunct lecturer|adjuncts|postdoctoral|faculty instructor|nursing instructor|clinical instructor|assistant dean|associate dean|provost|academic dean""",
    "education/edu_admin": """principal elementary|dean of students|school operations|school operations manager|campus director|academic advisor|career services|career services advisor|admissions representative|admissions advisor|admissions|enrollment|enrollment counselor|enrollment advisor|school leader|head of lower school|head of upper school|school office|residence hall|residence life|residential life|student success|student affairs|exam invigilator|invigilator|exams officer|careers adviser|careers advisor|career counselor|career counsellor|career development specialist""",
    "education/edtech": """tutors|math tutor|reading tutor|online tutor|private tutor|homework help|instructional design|curriculum specialist|curriculum writer|nachhilfelehrer|education consultant""",
    "education/coaching": """swim instructor|swim instructors|swim teacher|swim coach|swimming teacher|dance instructor|dance instructors|martial arts instructor|martial arts|karate instructor|gymnastics coach|gymnastics instructor|gymnastics|tennis instructor|ski instructor|snowboard instructor|riding instructor|climbing instructor|art instructor|music instructor|guitar instructor|piano instructor|
        drum instructor|voice instructor|cooking instructor|craft instructor|driving instructor|asl instructor|welding instructor|cte instructor|vocational instructor|job coach|executive coach|wellness coach|health coach|activity specialist|hip hop coach|hip hop|fine arts instructor|visual arts|bootcamp instructor|workforce training|neet faculty|jee faculty|jee|neet|iit jee|upsc faculty|test prep|sat tutor|ielts trainer|kabaddi coach|tuition teacher""",
    "public/emergency_services": """police|police officer|police officers|police sergeant|police captain|police chief|deputy sheriff|sheriff|trooper|constable|detective|firefighter|firefighters|firefighter emt|firefighter paramedic|fire chief|fire captain|fire lieutenant|fire marshal|fire inspector|fire department|volunteer firefighter|
        corrections officer|correctional officer|corrections|correctional|detention officer|detention|jailer|probation officer|parole officer|juvenile|youth care worker|public safety|public safety officer|public safety dispatcher|911 dispatcher|911|emergency dispatcher|communications officer|emergency management|emergency manager|emergency preparedness|school resource officer|
        law enforcement|park ranger police|crime analyst|crime scene|forensic technician|pompier|sapeur pompier|feuerwehr|polizei|policia|bombero|justizvollzug|correction officer|disaster recovery|prison officer|intelligence officer police""",
    "public/local_gov": """city clerk|town clerk|county clerk|municipal clerk|deputy clerk|court clerk municipal|city manager|town manager|county administrator|assistant city manager|city administrator|code enforcement|code enforcement officer|code compliance|zoning|zoning administrator|permit technician|permit specialist|plans examiner|public works|public works director|
        streets and sanitation|parks and recreation|parks|recreation coordinator|recreation leader|recreation supervisor|recreation director|recreation program|community center|transit supervisor|transit|parking enforcement|parking attendant|parking|customs officer|immigration officer|border force|border patrol|passport|eligibility specialist|eligibility worker|benefits officer|
        election|elections|municipal|municipality|county|sachbearbeiter verwaltung|verwaltungsfachangestellte|town planner|council|property appraiser|tax assessor|planning officer|civil servant|trading standards|environmental health officer|meter reader|gram sevak|patwari|tehsildar|block development officer|panchayat|village officer""",
    "public/community": """case manager|case managers|case worker|caseworker|case management|case aide|peer support specialist|peer support|peer specialist|peer recovery|peer recovery specialist|recovery coach|recovery support|recovery specialist|prevention specialist|harm reduction|housing|housing specialist|housing navigator|housing case manager|homeless|homeless services|homeless outreach|
        shelter|shelter staff|shelter monitor|victim advocate|victim|domestic violence|domestic violence advocate|youth worker|youth development|youth specialist|youth advocate|youth mentor|youth|family support|family support worker|family support specialist|family advocate|foster care|adoption|parent educator|refugee|refugee resettlement|resettlement|outreach worker|outreach specialist|outreach coordinator|
        community outreach|community organizer|community engagement|community worker|community support|community support worker|community coordinator|volunteer coordinator|volunteer manager|volunteers|volunteer|idd|developmental disabilities|independent living|independent living specialist|employment specialist|supported employment|residential manager|residential supervisor|group home|house manager|
        sober living|food bank|food pantry|educateur specialise|trabajador social|jugendarbeit|streetworker|family services|family services manager|day program|host home|home share|social care|social care manager|social care coordinator|supports coordinator|house director|treatment house|organizer|tenant organizer|veteran support|residence manager|residence coordinator|qualified professional""",
    "public/faith": """pastor|pastors|associate pastor|lead pastor|youth pastor|worship pastor|worship leader|worship|chaplain|chaplains|minister|ministry|ministries|church|parish|priest|imam|rabbi|cantor|clergy|missionary|missionaries|spiritual care|spiritual|diocese|diaconal|pfarrer|deacon|religious|childrens ministry|youth ministry""",
    "public/development": """development officer|major gifts|major gift officer|major gifts officer|gift officer|regular giving|individual giving|planned giving|annual giving|annual fund|foundation relations|donor relations|donor|development director|director of development|development associate|development coordinator|grants manager|grants|grant manager|grant coordinator|fundraiser|fundraisers|
        advancement|advancement officer|corporate partnerships charity|legacy giving|program officer|nonprofit|non governmental|alumni engagement|alumni relations|monitoring and evaluations""",
    "media/performing": """musician|musicians|music director|pianist|organist|accompanist|singer|singers|vocalist|drummer|violinist|guitarist|orchestra|choir|choir director|composer|dj|actor|actors|actress|performer|performers|dancer|dancers|choreographer|stage manager|stagehand|stage technician|stage crew|theater|theatre technician|theatre manager|light board operator|
        sound board operator|audio engineer live|wardrobe|costume|costume shop|scenic|scenic artist|scenic carpenter|props|props master|puppeteer|voice actor|voice over|voice over artist|model casting|background actor|entertainer|entertainers|comedian|magician|circus|performing arts|playwriting|theatre maker""",
    "media/language": """translator|translators|translation|translations|interpreter|interpreters|interpreting|medical interpreter|court interpreter|sign language|sign language interpreter|asl interpreter|linguist|linguists|localization|localisation|localization specialist|transcriptionist|transcriber|transcription|captioner|captioning|subtitler|subtitling|ubersetzer|
        ubersetzerin|dolmetscher|dolmetscherin|traducteur|traductrice|traductor|traductora|interprete|traduttore|traduttrice|
quality rater|ads quality rater|relevance rater|search quality evaluator|linguistic evaluator|linguistic tester|linguistic evaluators|voice contributor|voice recording|audio recording project|language analyst|metadata specialist|culture expert|language expert|language specialist|interpretation opportunity|video annotator|personalization quality reviewer""",
    "media/sports": """coach soccer|soccer coach|soccer|basketball coach|basketball|football coach|volleyball coach|volleyball|baseball|softball|hockey|lacrosse|tennis coach|track coach|cheer coach|cheerleading|assistant coach|head coach|varsity|athletic director|athletics|sports|sport|sports official|esports|golf professional|golf starter|golf pro|sportlehrer|entraineur|athletic coaches|golf professionals|cheering|sports scientist""",
    "legal/litigation": """judge|judicial|judicial law clerk|term law clerk|judicial assistant|court clerk|court reporter|digital reporter|certified court reporter|stenographer|magistrate|bailiff|associate attorney|attorney|attorneys|litigation attorney|litigation associate|family law|family law attorney|criminal defense attorney|personal injury|personal injury attorney|immigration attorney|immigration lawyer|immigration law|immigration|
        estate planning|estate planning attorney|probate|workers compensation attorney|assistant attorney general|mediator|rechtsanwalt|rechtsanwaltin|avocat|abogado|abogada|avvocato|advocaat""",
    "legal/paralegal": """notary public|mobile notary|paralegals|title examiner|escrow officer|escrow assistant|escrow|title officer|closing coordinator|document reviewer|document review|contract attorney|title abstractor|title reviewer|title supervisor|closing officer""",
    "environment/farming": """farm|farmer|farmers|farm manager|farm hand|farmhand|farm worker|farm laborer|farm supervisor|ranch|ranch hand|livestock|dairy|dairy farm|milker|herdsman|herd|poultry|swine|cattle|hatchery|agronomist|agronomy|agriculture|agricultural|agriculture officer|agricultural technician|agricultural scientist|agricultural extension|crop|crop scientist|crops|soil scientist|plant scientist|plant breeder|
        seed|seeds|horticulture|horticulturist|horticultural|greenhouse|greenhouse grower|greenhouse technician|grower|growers|cultivation|cultivation technician|cultivator|nursery grower|plant nursery|harvester|harvest|fruit picker|vineyard|viticulture|viticulturist|orchard|plantation|landwirt|landwirtschaft|agriculteur|agricole|agricola|agronome|agronomo|erntehelfer|vendangeur|tractor operator|pollination|beekeeper|stable hand|shepherd|tractor driver|jockey|operaio agricolo|ouvrier agricole""",
    "environment/forestry_fishing": """forester|forestry|forest technician|forest|logger|logging operator|timber|sawmill|silviculture|aquaculture|fisheries|fishery|fish farm|fisherman|fish hatchery|deckhand fishing|forstwirt|sylviculture|
prescribed fire|fire and stewardship crew|fuels module|wildland firefighter""",
    "environment/conservation": """conservation|conservationist|conservation officer|conservation biologist|wildlife|wildlife biologist|ecologist|ecology|field biologist|biologist|marine biologist|park ranger|ranger|naturalist|botanist|ornithologist|land steward|habitat|trail crew|zoo|zoologist|aquarium|aquarist|nature|natural resources|biodiversity|okologe|
stewardship field assistant|stewardship crew|preserve steward""",
    "environment/env_science": """environmental scientist|environmental consultant|environmental specialist|environmental technician|environmental planner|environmental engineer|environmental analyst|environmental monitoring|environmental impact|environmental compliance|environmental permitting|environmental field|environmental project manager|environmental manager|environmental geologist|environmental inspector|environmental chemist|
        environmental educator|environmental intern|environmental|environmental science|hydrologist|hydrogeologist|hydrology|air quality|climate scientist|climate analyst|climate|meteorologist|remediation|remediation technician|asbestos|umweltingenieur|umwelttechnik|umwelt|ingenieur environnement""",
    "environment/sustainability": """sustainability|sustainability manager|sustainability analyst|sustainability consultant|sustainability reporting|sustainability specialist|esg|esg analyst|esg manager|net zero|decarbonization|decarbonisation|carbon|carbon analyst|carbon accounting|circular economy|corporate sustainability|energy efficiency|energy auditor|nachhaltigkeit|nachhaltigkeitsmanager|developpement durable|sostenibilidad""",
    "environment/water_waste": """landfill laborer|landfill operations|landfill supervisor|landfill gas technician|landfill technician|laborer landfill|operations supervisor landfill|transfer station|transfer station laborer|transfer station operator|scale attendant|scale operator|scalehouse operator|gate attendant|convenience site attendant|mrf operator|sorter recycling|ops supervisor hauling|operations supervisor hauling|operations manager hauling|ops manager hauling|septic pumper|leachate|biosolids|water treatment|water treatment operator|water operator|water treatment technician|water technician|water plant operator|wastewater|wastewater operator|waste water|wastewater treatment|sewer|sewage|water utility|water quality|waste|solid waste|waste management|waste collector|refuse|refuse collector|garbage collector|recycling|recycling operative|recycler|landfill|landfill operator|
        scale house|hazardous waste|hazmat technician|abwassertechnik|entsorgung|dechets|eboueur|ripeur|donation attendant|donation center attendant|donation station attendant|salvage|wwtp|wwtp operator|donations manager|street cleansing|
scalehouse|scalehouse attendant|convenience site worker|container shop|container washer|incinerator operator|transfer stations|landfill gas|hazardous material tech|hazmat|hazmat laborer|hazmat general laborer|decoking operator|mrf|line handler|treatment operator|leak detection technician|hazardous building materials""",
    "environment/mining": """haul truck|haul truck operator|operator haul truck|mine engineer|mine operations|mining operations|underground operations|mill operator trainee|quarry operations|quarry supervisor|quarry laborer|aggregates operations|operador de mina|operador mina|mecanico mina|mecanico de mina|supervisor de mina|ingeniero de minas|operador de camion minero|mining|miner|mine|mine planning|mine geologist|mining engineer|geologist|geologists|geology|geologic|exploration geologist|geoscientist|geophysicist|geochemist|metallurgist|quarry|quarry operator|blaster|blasting|shotfirer|surface miner|underground miner|bergbau|geologue|geologo|geologe|
jumbo operator|tailings|metallurgy|tailings management|tailings dam|heap leach|mill operator|roaster operator|pit supervisor|shovel operator|geometallurgical|metallurgy intern|underground trainee|crusher operator|trituracion|sondeo|aggregates|mine closure|dewatering operator""",
    "environment/oil_gas": """solids control|solids control operator|solids control technician|drilling fluids|mud logger|drill bit technician|coiled tubing|flowback|snubbing|cementing operator|well testing|perforador|operador de inyeccion|oilfield|oil field|drilling|drilling engineer|drilling supervisor|roughneck|roustabout|derrickhand|floorhand|rig|rig manager|rig hand|wellsite|well site|well intervention|completions engineer|reservoir engineer|petroleum|petroleum engineer|petrophysicist|landman|wireline|frac|pipeline technician|pipeline operator|pipeline integrity|gas plant operator|refinery operator|terminal operator|
        lng|upstream|mud engineer|directional driller|lease operator|pumper|
cement operator|cement field supervisor|pumping specialist|pumping operator|pumpdown operator|wellbore|wellbore specialist|drill string|rcd operator|swd operator|offshore operator|wireline operator|frac operator|mud motor|terminal manager oil|oil terminal|
artificial lift|completion tools""",
    "engineering/core_eng/civil": """traffic engineer|traffic engineering|transportation engineering|subsurface utility engineering|geotechnical intern""",
    "engineering/hardware/robotics": """process automation engineer|process automation technician|automation supporter|industrial networks|
commissioning specialist""",
    "operations/manufacturing": """coating operator|blending operator|centrifuge operator|dehulling operator|pelletizing operator|chemical processing operator|foundry worker|fiberglass finisher|tank finisher|washline operator|reactor operator|milk powder|operator frontline""",
    "operations/supply_chain/planning": """demand planning|supply planning|inventory coordinator|inventory planning|
supply network manager|supply network senior manager|supply network planner|replenishment planning|materials planning|replenishment planner""",
    "operations/supply_chain/freight": """export trade|trade execution""",
    "business/bd_strategy/bids": """tender specialist|tender manager|tendering specialist|
bid manager""",
    "business/customer/call_centre": """call taker""",
    "engineering/it_support": """application support analyst|supervisor information services|manager information services|
application support|application support lead|technical application support""",
    "people/hrbp": """labor negotiator|labour negotiator|labor relations|labour relations|employee relations""",
    "people/comp_ben": """benefits analyst|compensation analyst""",
    "operations/admin/exec_assistant": """executive pa|admin support coordinator""",
    "finance/accounting/controllers": """external reporting|financial controlling|controladoria|director external reporting""",
    "finance/credit_risk/credit_analysis": """credit representative""",
    "public/urban": """permitting specialist|permitting coordinator|permitting manager""",
    "engineering/software/qa": """test manager|test lead|software test manager""",
    "business/marketing/growth": """cro strategist|cro specialist|cro manager|conversion rate optimisation|conversion rate optimization""",
    "operations/facilities/facilities_mgmt": """unit facility management""",
    "hospitality/hotel_ops/front_office": """night manager|pbx operator""",
    "hospitality/hotel_ops/valet_bell": """pool boy|pool girl""",
    "operations/maritime_aviation/seafarer": """staff captain""",
    "engineering/infra/cloud": """cloud platform manager""",
    "finance/fin_ops": """corporate actions""",
    "finance/credit_risk/collections": """consumer collecting""",
    "operations/supply_chain/procurement": """sourcing associate|raw material and trims""",
}

# Words that name a setting or a trade's subject, not a job: "Account Executive, Retail", "DSP
# Engineer", "Landscape Architect". They decide only when nothing else in the title names a field.
SETTING_WORDS = frozenset(" ".join(w.split()) for w in """retail|mercantile|tailings|metallurgy|hazmat|automotive|sport|sports|kitchen|cafe|coffee|grill|deli|bakery|culinary|winery|runner|runners|concession|concessions|food service|foodservice|crew member|produce|grocery|floral|boutique|department manager|
    mining|mine|farm|ranch|agriculture|agricultural|agricole|agricola|crop|crops|seed|seeds|harvest|horticulture|greenhouse|cultivation|nursery grower|dairy|poultry|livestock|timber|forest|forestry|fisheries|aquaculture|nature|natural resources|habitat|conservation|wildlife|ecology|
    climate|carbon|esg|net zero|sustainability|decarbonization|decarbonisation|circular economy|energy efficiency|environmental|environmental science|environmental compliance|environmental monitoring|environmental impact|air quality|remediation|asbestos|umwelt|hydrology|
    waste|solid waste|waste management|hazardous waste|recycling|refuse|salvage|sewer|sewage|wastewater|waste water|water treatment|wastewater treatment|water quality|water utility|landfill|geology|quarry|drilling|rig|lng|upstream|petroleum|oilfield|oil field|frac|wireline|
    housing|homeless|youth|youth program|youth development|shelter|volunteer|volunteers|victim|domestic violence|foster care|adoption|refugee|resettlement|community engagement|community support|independent living|developmental disabilities|idd|outreach coordinator|
    grants|donor|advancement|nonprofit|development director|development coordinator|development associate|parks|transit|parking|county|municipal|municipality|council|election|elections|passport|public works|zoning|public safety|juvenile|detention|corrections|correctional|police|911|
    spa|salon|fitness|gym|massage|yoga|pilates|cosmetology|irrigation|landscape|garden|lawn|turf|grounds|golf course|hvac|plumbing|solar|welding|cnc|concrete|painting|paving|asphalt|framing|insulation|flooring|roofing|siding|fencing|demolition|remodeling|renovation|excavation|earthwork|heavy civil|
    heavy equipment|general contractor|site manager|helper|apprentice|boiler|chiller|grinder|refrigeration|wind turbine|low voltage|fire alarm|fiber optic|instrumentation|generator technician|ev charging|controls technician|dealership|rv|collision|windshield|cleaning|sanitation|laundry|pest|cdl|taxi|shuttle|dispatcher|unarmed|
    library|museum|heritage|archives|childcare|child care|early childhood|early learning|early years|head start|after school|summer camp|child development|elementary|substitute|enrollment|admissions|career services|student success|student affairs|test prep|tutors|
    soccer|basketball|volleyball|baseball|softball|hockey|lacrosse|athletics|esports|optometry|autism|aba|ehr|emr|medical office|pet|kennel|groom|veterinary|hearing|dsp|don|np|pca|pcw|hha|companion|autism|habilitation|
    translation|translations|localization|localisation|interpreting|transcription|subtitling|theater|orchestra|composer|costume|props|worship|ministry|ministries|religious|spiritual|church|immigration|judicial|escrow|case management|hostess|technicians|case manager|case managers|intake specialist|intake coordinator|group leader|group leaders|mechanics|employment specialist|ceo|coo|cfo|chief executive officer|chief executive|chief operating officer|chief financial officer|chief commercial officer|chief administrative officer|managing director|executive director|executive chairman|board member|board of directors|country manager|general manager|assistant general manager|regional manager|regional director|area manager|area director|branch manager|assistant branch manager|multi unit manager|cluster manager|management trainee|management training program|directeur general|district manager|safety|audit|therapist|therapists|memory care|claims|parts|rental|rentals|investment professional|investments|contracts|client services|events|celebrations|groomers|administrator|clerical|front office|program coordinator|program director|program analyst|program assistant|program aide|program support|program administrator|project coordinator|implementation specialist|implementation manager|account coordinator|commissioning manager|membership|billing|kyc|document control|insurance agency|promoter|care manager|care managers|respite|resident care|kids|visual arts|hip hop|tenant|estates|instructional|utility|craftsman|receiver|sorter|loader|organizer|family services|day program|social care|producer|multimedia|document control|medtech|nde|cost analyst|mortgage|safety specialist|safety coordinator|osint|administrative support|administrative specialist|supervisor safety""".split("|"))

# Words that rule a speciality out: "RN or LPN" is not a practical nurse's job, a nurse in a
# title beside "CNA" is a nurse, "Head Start" is not a head teacher.
NOT_IF = {
    "healthcare/nursing/care_assistant": r"rn|rns|registered nurse|lpn|lpns|lvn|licensed practical|nurse practitioner|staff nurse|care ?giver (?:trainer|recruit\w*)",
    "healthcare/nursing/practical_nurse": r"rn|rns|registered",
    "healthcare/physician/physician_assoc": r"psychiatr\w*|personal assistant|patient",
    "education/school_teaching/cover": r"cover letter",
    "education/school_teaching/school_leadership": r"lead teacher",
    "hospitality/fnb/chefs": r"chef de rang",
    "hospitality/fnb/bar": r"barista\w*",
    "trades/driving/truck": r"box truck|bus|van",
}

_RULES = {
    parent: [(f"{parent}/{sid}", re.compile(rf"\b(?:{words})s?\b"),
              re.compile(rf"\b(?:{NOT_IF[f'{parent}/{sid}']})\b") if f"{parent}/{sid}" in NOT_IF else None)
             for sid, _name, words in kids]
    for parent, kids in SUBFIELDS.items()
}
# A leaf that holds several specialities of its own family: "Gastroenterologist" was filed under
# general medicine, which is now a sibling of gastroenterology.
_FROM = {"healthcare/physician/general_med": "healthcare/physician",
         "operations/manufacturing/prod_ops": "operations/manufacturing"}
_SPACES = re.compile(r"[^a-z0-9&+]+|\b(?:part|full)[ -]?time\b")


def normalise(folded: str) -> str:
    """Folded title -> words with single spaces: "med/surg - nights" is "med surg nights"."""
    return " ".join("and" if w == "&" else w for w in _SPACES.sub(" ", folded).split())


def refine(path: str, folded_title: str) -> str:
    """The speciality inside `path` the title names, or `path` itself."""
    rules = _RULES.get(_FROM.get(path, path))
    if not rules:
        return path
    text = normalise(folded_title)
    for sub, want, unless in rules:
        if want.search(text) and not (unless and unless.search(text)):
            return sub
    return path
