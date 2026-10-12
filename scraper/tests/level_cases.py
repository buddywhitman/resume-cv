"""Real-world title and JD-snippet cases for the seniority ladder (shared by the unit test and
scripts/audits/level_audit.py).

Each row is (title, description, expected). `expected` is a class, not an exact rung, because the
ladder may be unsure between neighbouring rungs but must never be wrong about the side of the
line the feed cares about:

  E   entry: internship / new_grad / junior. Must reach still-studying and new-grad profiles.
  S   senior: senior / lead_exec / founding_engineer. Must never reach a student or <3 YOE profile.
  M   in between: mid or unstated. Anything but a clear senior or entry.
  NS  not senior (entry or mid both fine).
  NE  not entry (mid or senior both fine).
"""

ENTRY = {"internship", "new_grad", "junior"}
SENIOR = {"senior", "lead_exec", "founding_engineer"}

CASES = [
    # --- explicit senior words
    ("Senior Software Engineer", "", "S"), ("Sr. Software Engineer", "", "S"),
    ("Sr Data Analyst", "", "S"), ("Staff Software Engineer", "", "S"),
    ("Principal Engineer", "", "S"), ("Lead Data Scientist", "", "S"),
    ("Engineering Manager, Payments", "", "S"), ("Director of Engineering", "", "S"),
    ("Head of Product", "", "S"), ("VP, Marketing", "", "S"), ("Vice President, Finance", "", "S"),
    ("Chief Financial Officer", "", "S"), ("Software Architect", "", "S"),
    ("Solutions Architect", "", "S"), ("Senior Staff Engineer", "", "S"),
    ("Distinguished Engineer", "", "S"), ("Engineering Fellow", "", "S"),
    ("Associate Director, Clinical Operations", "", "S"),
    ("Senior Manager, Supply Chain", "", "S"), ("Group Product Manager", "", "S"),
    ("Managing Director", "", "S"), ("General Manager, EMEA", "", "S"),
    ("Senior Vice President", "", "S"), ("Principal Scientist", "", "S"),
    ("Tech Lead, Backend", "", "S"),
    ("Team Lead - Customer Support", "", "S"), ("Senior Associate, Audit", "", "NE"),
    ("Software Engineer III", "", "S"), ("Software Engineer IV", "", "S"),
    ("Data Engineer 4", "", "S"), ("SDE 3", "", "S"), ("SDE-III", "", "S"),
    ("Software Development Engineer 3", "", "S"), ("Senior Engineer L5", "", "S"),
    ("Staff Engineer L6", "", "S"), ("Engineer, Grade 7", "", "NE"),
    ("Analyst III", "", "S"), ("Specialist IV, Operations", "", "S"),
    ("Senior Living Specialist", "", "NS"), ("Principal's Office Assistant", "", "NS"),
    ("Lead Generation Associate", "", "NS"), ("Staff Nurse", "", "NS"),
    ("Staff Accountant", "", "NS"), ("Staff Nurse - Night Shift", "", "NS"),
    ("Kitchen Staff", "", "NS"), ("Partner Sales Manager", "", "NS"),
    ("Senior Caregiver", "", "S"),
    # --- explicit entry words
    ("Software Engineering Intern", "", "E"), ("Summer Intern - Marketing", "", "E"),
    ("Intern, Data Science", "", "E"), ("Internship: Mechanical Design", "", "E"),
    ("Co-op Software Developer", "", "E"), ("Graduate Software Engineer", "", "E"),
    ("Graduate Engineer Trainee", "", "E"), ("Management Trainee", "", "E"),
    ("Junior Developer", "", "E"), ("Jr. Accountant", "", "E"),
    ("Junior Data Analyst", "", "E"), ("Entry Level Software Engineer", "", "E"),
    ("Entry-Level Marketing Coordinator", "", "E"), ("New Grad Software Engineer", "", "E"),
    ("Software Engineer, New Grad", "", "E"), ("Software Engineer - University Graduate 2027", "", "E"),
    ("Fresher - Java Developer", "", "E"), ("Associate Software Engineer", "", "E"),
    ("Engineer I", "", "E"), ("Analyst I", "", "E"), ("Software Engineer I", "", "E"),
    ("SDE 1", "", "E"), ("SDE-1", "", "E"), ("SDE I", "", "E"), ("Developer I", "", "E"),
    ("Graduate Programme - Finance", "", "E"), ("Early Career Software Engineer", "", "E"),
    ("Campus Hire - Analyst", "", "E"), ("Apprentice Electrician", "", "E"),
    ("Apprenticeship: Software Development", "", "E"),
    ("Trainee Accountant", "", "E"), ("Software Developer Trainee", "", "E"),
    ("Junior Art Director", "", "E"), ("Junior Architect", "", "E"),
    ("Junior Project Manager", "", "E"), ("Associate Product Manager", "", "E"),
    ("Entry Level Marketing Lead", "", "E"), ("Junior Hotel Team Lead (m/w/d)", "", "E"),
    ("Junior PLM Solution Architect (m/w/d)", "", "E"),
    ("Jr Lead Cumplimiento SPEI", "", "E"), ("Lead Operations Associate | Entry Level", "", "E"),
    ("Graduate Trainee - Branch Operations", "", "E"),
    ("Branch Operations Lead Trainee", "", "E"), ("Junior Camp Staff Coordinator", "", "E"),
    ("Werkstudent Marketing (m/w/d)", "", "E"), ("Praktikum Softwareentwicklung", "", "E"),
    ("Praktikant Controlling (m/w/d)", "", "E"), ("Stagiaire Marketing", "", "E"),
    ("Pasante de Ingenieria", "", "E"),
    ("Estagiario de Engenharia", "", "E"), ("Estagio em Marketing", "", "E"),
    ("Becario de Marketing", "", "E"), ("Tirocinio Ingegneria", "", "E"),
    ("Ausbildung zum Fachinformatiker (m/w/d)", "", "E"),
    ("Azubi Industriekaufmann (m/w/d)", "", "E"),
    ("Duales Studium BWL (m/w/d)", "", "E"),
    ("Berufseinsteiger Vertrieb (m/w/d)", "", "E"),
    ("Alternance - Assistant Marketing", "", "E"), ("Apprenti Ingenieur", "", "E"),
    ("Junior Softwareentwickler (m/w/d)", "", "E"),
    ("Engenheiro de Software Junior", "", "E"), ("Desarrollador Junior", "", "E"),
    ("Analista Junior de Datos", "", "E"), ("Sviluppatore Junior", "", "E"),
    ("Ingeniero Junior", "", "E"), ("Praktykant IT", "", "E"),
    ("Graduate Engineer - Mechanical", "", "E"), ("Fresher Graduate Engineer Trainee", "", "E"),
    ("Associate Software Developer", "", "E"), ("Software Engineer, Early Career", "", "E"),
    ("Technician Trainee", "", "E"), ("Management Trainee - Sales", "", "E"),
    ("Intern - Hardware Engineering (Summer 2027)", "", "E"),
    ("Research Intern", "", "E"),
    # --- people running programmes are not the cohort
    ("Director, Internship Programs", "", "S"), ("Campus Recruiter", "", "NE"),
    ("Early Career Talent Development Programs Specialist", "", "NE"),
    ("Graduate Recruitment Manager", "", "NE"), ("Intern Program Coordinator", "", "NE"),
    # --- plain titles: no level stated
    ("Software Engineer", "", "M"), ("Data Analyst", "", "M"), ("Marketing Manager", "", "NS"),
    ("Product Manager", "", "M"), ("Account Executive", "", "NS"), ("Registered Nurse", "", "NS"),
    ("Mechanical Engineer", "", "M"), ("Accountant", "", "NS"),
    ("Software Engineer II", "", "M"), ("Engineer II", "", "M"), ("Data Scientist 2", "", "M"),
    ("SDE 2", "", "M"), ("SDE-II", "", "M"), ("Level 2 Engineer", "", "M"),
    ("Business Analyst", "", "NS"), ("Project Manager", "", "NS"),
    # --- India conventions
    ("Sr. Executive - Sales", "", "S"), ("Senior Executive- Administration", "", "S"),
    ("Executive - Marketing", "", "NS"), ("Business Development Executive", "", "NS"),
    ("Associate Manager - Field Marketing", "", "NS"),
    ("Deputy Manager - Finance", "", "NE"), ("Assistant Manager - Operations", "", "NS"),
    ("Management Trainee (Finance)", "", "E"),
    ("Territory Sales Officer", "", "NS"), ("Sr. Associate - Operations", "", "NE"),
    # --- ranges and slashes: open to juniors
    ("Generative AI Engineer (Junior - Senior)", "", "NS"),
    ("Junior/ Senior GL Analyst", "", "NS"),
    ("Jr/ Sr Software Engineer", "", "NS"),
    ("Software Engineer (Entry Level & Senior)", "", "NS"),
    # --- managers with reports are nobody's first job, even when a stray number says 0-2
    ("District Manager", "0-2 years of experience", "NE"),
    ("Call Center Manager", "1+ years of experience", "NE"),
    ("Kitchen Manager", "1 year of experience", "NE"),
    ("Trainee to Team Lead", "", "NE"), ("Principal Engineer / Junior Program Manager", "", "S"),
    ("Cybersecurity / VAPT Professionals - Trainee to Team Lead", "", "NE"),
    ("Senior Service Representative (New or Recent Graduate)", "", "S"),
    ("Senior Services Coordinator", "", "S"),
    # --- JD snippets: years state the bar
    ("Software Engineer", "Requires 5+ years of experience in backend development.", "NE"),
    ("Software Engineer", "Minimum of 3 yrs of experience with Java.", "NE"),
    ("Software Engineer", "We are looking for someone with 0-2 years of experience.", "E"),
    ("Data Analyst", "0-1 years of experience required. Freshers welcome.", "E"),
    ("Data Analyst", "3-5 years of experience in analytics.", "NE"),
    ("Data Analyst", "At least 8 years of relevant experience.", "S"),
    ("Accountant", "10+ years of experience in audit.", "S"),
    ("Marketing Specialist", "1-2 years of experience preferred.", "NS"),
    ("Software Engineer", "New graduates welcome to apply. No experience required.", "E"),
    ("Software Engineer", "Bachelor's degree and 7 years of professional experience.", "S"),
    ("Engineer", "Mindestens 5 Jahre Berufserfahrung in der Entwicklung.", "NE"),
    ("Ingeniero", "Mas de 6 anos de experiencia en desarrollo de software.", "NE"),
    ("Developer", "Minimum 2 years experience in Python", "NS"),
    ("Sales Executive", "Experience: 0 to 2 years", "NS"),
    ("Sales Executive", "Experience: 5 to 8 years", "NE"),
    ("Graphic Designer", "2-4 years of experience with Adobe Creative Suite.", "NS"),
]


def ok(want: str, level: str) -> bool:
    return {"E": level in ENTRY, "S": level in SENIOR,
            "M": level not in ENTRY and level not in SENIOR,
            "NS": level not in SENIOR, "NE": level not in ENTRY}[want]
