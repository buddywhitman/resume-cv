"""Universities: one chapter per role (docs/research/b2b-users/universities.md), each walking that role's question to a decision."""
from acts import *
from engine import Step

PROG = "Bachelor of Technology (Electronics"


def clean_programmes(pg):
    """Start from an empty programme list so the demo is repeatable."""
    for _ in range(6):
        b = pg.locator("#view-org button", has_text=re.compile(r"^\s*Remove\s*$"))
        if not b.count() or not b.first.is_visible():
            return
        b.first.click()
        pg.wait_for_timeout(900)


def save_programme(pg):
    click(pg, vis(pg, "Save 1 selected programme"), 2500)


def check_coverage(pg):
    pick(pg, 0, index=1)                   # first saved programme (0 = custom list)
    click(pg, vis(pg, "Check coverage"), 1500)


STEPS = [
    Step("open", prep=open_home("edu")),
    Step("snapshot", chapter="1. For group leadership: is the graduate market improving?", stories=("U1", "U2", "U4"),
         say="This is the universities workspace in Employed. Each chapter follows one role on campus, from group leadership to the professor planning next semester. "
             "We start with leadership. Every figure comes from live postings on employers' own career pages. Today there are about two hundred thousand entry-level roles, a quarter of all roles, "
             "and about sixty-seven thousand were first seen in the last thirty days.",
         cap="For group leadership: live entry-level demand", focus=lambda pg: holder(pg, "Share of all roles", "New in 30 days"), zoom=1.2,
         cut="Employers hire graduates every day. This shows what for, live.", cutcap="Live graduate demand", facts=["Entry-level roles"]),
    Step("sentiment", stories=("U2", "U27", "G11"),
         say="The question a board asks first is whether the fresher market is getting better. This line answers it. Entry-level roles seen for the first time each week, in your regions. "
             "The headline compares the last four weeks with the four before. Careers boards new to us are left out for their first week, so wider coverage never reads as hiring.",
         cap="Is the entry-level market improving?", focus=lambda pg: holder(pg, "Is the entry-level market improving?", "first seen"), zoom=0),
    Step("cite", stories=("U32", "G5"),
         say="Every figure has a Cite button. It copies the number as a sentence, with its date, its source and a link to the method. That is the line that goes into a board pack, or a prospectus.",
         cap="Cite any figure", show=tryit(cite_first)),
    Step("function", stories=("U1", "U21"),
         say="By function, business, healthcare, operations and engineering lead. By education asked, a bachelor's degree is named in about two in five roles. "
             "Nearly three in ten state nothing. We count those as unspecified, and we infer nothing.",
         cap="By function and by degree asked", focus=lambda pg: holder(pg, "Entry roles by function", "Entry roles by education asked"), zoom=1.0),
    Step("collapse", say="Every card collapses. Fold the page down to the one figure a committee needs, then open it all again.", cap="Collapsible cards",
         show=both(btn("Collapse all"), wait(2200), btn("Expand all"))),
    Step("demand", prep=tab("Programme demand"), chapter="2. For the registrar: which programmes, which places", stories=("U1", "U5", "U6", "U7"),
         say="For a registrar, the question is where each programme has employers. Programme demand shows which degree levels employers ask for in each field. A dot means no roles at all. "
             "Below it, each field is split across the biggest places, so seat allocation can follow demand across cities, and a new campus city can be tested before capital is committed.",
         cap="For the registrar: field by place"),
    Step("report", prep=tab("Report and evidence"), stories=("U8", "U10", "U32"),
         say="When accreditation comes round, the report page makes a printable report for leadership and an evidence file for N A A C and N I R F. "
             "Figures are grouped under suggested slots, such as curricular aspects, industry linkages and internships. The slot names are suggestions for your own file, not an official mapping. "
             "Each row carries its date and method, so the I Q A C coordinator can cite it directly.",
         cap="Evidence CSV with slots and dates", focus=lambda pg: vis(pg, "Download evidence CSV"), zoom=0,
         cut="Export an evidence file for accreditation, with every figure dated.", cutcap="NAAC / NIRF evidence export"),
    Step("upload", prep=both(tab("My programmes"), tryit(clean_programmes)), chapter="3. For deans and heads of department: start from the syllabus", stories=("U16", "U22"),
         say="For a dean or a head of department, everything starts from your own programmes. Upload a brochure, a course plan or a syllabus. "
             "The reader is rule-based text matching. It is not an AI model, and nothing is stored except the programmes you confirm.",
         cap="For deans and heads: upload a syllabus", show=upload_syllabus, focus="#view-org input[type=file]"),
    Step("review", say="It found the programme, matched it to the closest catalogue programme, and pulled out sixteen skills. Fix a name, remove a skill that does not belong, or add one it missed. "
         "Nothing is saved until you press Save.", cap="Review what was read",
         focus=lambda pg: holder(pg, "Review what we read", "Skills found"), zoom=0, show=tryit(lambda pg: scroll(pg, 300))),
    Step("save", say="Save it. The programme now drives every insight, comparison and report.", cap="Confirm and save", show=tryit(save_programme)),
    Step("catalogue", stories=("U13",), say="No document? Choose from the catalogue instead, by level, then field, then programme, and add a specialisation that brings its own skills.",
         cap="Or pick from the catalogue", focus=lambda pg: holder(pg, "Pick from the catalogue", "Level, then field"), zoom=0),
    Step("curriculum", prep=tab("Curriculum check"), stories=("U16", "U17", "U18"),
         say="Now the board of studies question. Of what employers ask today, how much does this syllabus cover? The saved programme is already chosen. Press Check coverage.",
         cap="Curriculum check", show=tryit(check_coverage)),
    Step("gap", stories=("U16", "U24"),
         say="The check reads against the roles in this programme's own field, and says so above the result. Coverage is the share of those postings that ask for at least one skill you teach. "
             "Then the two lists that drive decisions. Skills employers ask for that you do not teach: candidates for a module, an elective or a lab. "
             "And skills you teach that employers rarely ask for. A professor may keep those for theory's sake, but now knowingly.",
         cap="Missing skills and low-demand skills", show=tryit(lambda pg: scroll(pg, 450))),
    Step("compare", prep=tab("Compare"), stories=("U4", "U12", "U15"),
         say="Compare sets programmes against each other, your campuses against each other, or your institute against a peer portfolio you define. A dean can argue for resources with it. "
             "It is market side only. We never infer another institution's placements, fees or outcomes.",
         cap="Programmes, campuses and peers", show=tryit(lambda pg: click(pg, vis(pg, "Campus, school or peer"), 1500))),
    Step("insights", prep=tab("Programme insights"), chapter="4. For academic directors: what a degree should require", stories=("U19", "U20", "U21"),
         say="An academic director sets degree rules: internships, minors, exit points. Programme insights is the one-page market case for a programme. For the electronics programme we just saved, "
             "about three thousand five hundred live entry-level roles, about four hundred thirty employers, and about a third of them internships. That tells you whether a mandatory internship is feasible. "
             "Every figure is labelled market side. None is a placement result.",
         cap="For academic directors: one programme's market", facts=["Entry-level roles"],
         cut="Pick a programme and see its roles, employers, cities and skills gap.", cutcap="Programme insights"),
    Step("insights2", say="Further down: cities, countries, the employers hiring these graduates, pay where it is stated, the weekly trend, and roles abroad.",
         cap="Cities, employers, pay, trend, abroad", show=tryit(lambda pg: scroll(pg, 1600, pause=30))),
    Step("concepts", prep=tab("Compare concepts"), stories=("U19",),
         say="For a new minor or an interdisciplinary track, compare concepts sets whole ideas side by side. Pick two, for example embedded firmware and chip design, "
             "and see which employers, countries and seniority levels ask for each.",
         cap="Test a minor or a track",
         show=both(tryit(lambda pg: click(pg, vis(pg, "Embedded & firmware"), 600)), tryit(lambda pg: click(pg, vis(pg, "VLSI & chip design"), 600)),
                   tryit(lambda pg: click(pg, vis(pg, "Compare", exact=True), 6000)))),
    Step("skills-list", prep=tab("Skill demand"), chapter="5. For professors: planning a course", stories=("U18", "U22"),
         say="For a professor planning next semester's course, skill demand lists every skill we track, grouped by field, with live roles, four-week growth and the share that are entry level.",
         cap="For professors: every tracked skill"),
    Step("skills-search", stories=("U22", "U23"),
         say="Search a topic from your course. Here, python. Click it to see the tools and skills employers name alongside it, which is what the lab exercises should use.",
         cap="What a skill travels with",
         show=both(lambda pg: type_in(pg, "#view-org input[placeholder*=patient]", "python"),
                   tryit(lambda pg: click(pg, pg.locator("#view-org table tbody tr").first, 2500)))),
    Step("skills-own", stories=("U22",), say="A topic is missing? Type it in under Track your own skill. You see how it will be matched, how many live roles it finds, and real postings to use as case studies, before anything is saved.",
         cap="Track your own topic", focus=lambda pg: holder(pg, "Track your own skill", "Save to my skills"), zoom=0),
    Step("outreach", prep=tab("Placement outreach"), chapter="6. For placement and careers: who to call, and when", stories=("U14", "U25", "U26"),
         say="For the placement director, outreach ranks the employers hiring graduates in your regions. Rank by entry-level roles, all roles, new roles in thirty days, or growth. "
             "A dean recruiting an industry advisory board starts from the same list.",
         cap="For placement: employers to call", show=tryit(lambda pg: click(pg, vis(pg, "New in 30 days"), 3000))),
    Step("outreach2", say="Added employers collect in My outreach list, ready to export. And the weekly entry-level line on the first page shows when employers post, so the drive calendar can follow it.",
         cap="Your outreach list", stories=("U27",),
         show=tryit(lambda pg: click(pg, pg.locator("#view-org button", has_text=re.compile(r"^\s*Add\s*$")).first, 2000))),
    Step("tools-visa", prep=tab("Visa & labour"), chapter="7. For admissions and international offices", stories=("U3", "U28", "U30", "U31"),
         say="For an international office or a careers adviser abroad, visa and labour shows where employers state sponsorship, by country. Stated sponsorship is shown as stated. "
             "Anything inferred is labelled inferred. Our own sponsorship tagging changed on the ninth of December, so the line starts there rather than showing our change as a policy shift.",
         cap="Stated sponsorship by country"),
    Step("tools-geo", prep=tab("Geography"), stories=("U33",),
         say="For admissions and marketing, geography shows where roles are, by country and city, so a programme page says something true about the cities students care about. Cite any figure from here, too.",
         cap="Geography for programme pages"),
    Step("tools-roles", prep=tab("Role explorer"), chapter="8. Everything else in the workspace", stories=("U23", "U29"),
         say="Role explorer lists the live roles behind any number, so a counsellor can show a student the actual postings, and every figure can be traced.", cap="Role explorer"),
    Step("tools-news", prep=both(tab("News"), news("Infosys")), say="News gathers hiring headlines for the employers and sectors you follow.", cap="News"),
    Step("tools-settings", prep=tab("Settings"), say="Settings keep your regions, programmes and saved concepts, so the workspace opens where you left it.", cap="Settings"),
    Step("help", prep=wait(300), say="Every screen has a help guide that explains what it measures and how to read it. Take the tour replays a short walkthrough.",
         cap="Built-in help and tour", show=tryit(help_guide)),
    Step("helpclose", prep=close_help),
    Step("dark", say="Dark mode follows your system, for long reading sessions.", cap="Dark mode", show=dark),
    Step("light", prep=light),
    Step("api", prep=tab("Data & API"), chapter="9. For institutional research and IT: API, datasets and Claude", stories=("U9", "U12", "G12"),
         say="For institutional research, everything here is also available by machine. A J S O N A P I takes the same filters. Daily point-in-time Parquet panels load into pandas, polars or DuckDB. "
             "The organisation's plan sets how much history each returns.", cap="API and Parquet datasets",
         cut="The same data by API, Parquet and inside Claude.", cutcap="API, datasets and MCP"),
    Step("api2", say="The quick start shows curl, the Python client, the command line and DuckDB. The same data is available inside Claude and ChatGPT through M C P, "
         "so a dean can ask in plain words and get the same numbers.", cap="curl, Python, CLI, DuckDB, MCP",
         show=tryit(lambda pg: scroll(pg, 500))),
    Step("limits", chapter="10. What is stated, what is inferred, what is not covered",
         say="Three honest limits. First, every figure is about employers' postings. It is never your own placement result. "
             "Second, a field is shown as stated where the posting or company record says so. Where we judge it, it is labelled inferred. "
             "Third, the daily panel is about eighty days deep, so trends are short, and a growth window longer than the panel says so instead of showing a number.",
         cap="Stated vs inferred, and the limits"),
]

SCENE = dict(
    desktop=STEPS, mobile=mobile_steps("edu", ["Curriculum check"]),
    meta=dict(title="Universities", lines=["Is your syllabus teaching for", "the jobs that exist today?"],
              hook="Your graduates will apply for the jobs that exist today. Does your syllabus teach for them?",
              cut_hook="Your syllabus, against the jobs that exist today.",
              cta="Upload one syllabus and see its skills gap in minutes. Ask for a demo seat at jobs dot g u a q a i dot me.",
              cut_cta="Upload one syllabus. See the gap. jobs dot g u a q a i dot me.",
              cta_lines=["Upload a syllabus. See the gap.", "Ask for a demo seat."], cta_cap="jobs.guaqai.me"))
