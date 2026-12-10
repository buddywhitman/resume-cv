"""Universities: question -> clicks -> what the data shows -> decision, one chapter per workflow."""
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
    Step("snapshot", chapter="1. The entry-level market today",
         say="This is the universities workspace in Employed. The question it answers is simple. What are employers hiring graduates for, right now, and does your teaching match? "
             "Every figure comes from live postings on employers' own career pages. Today there are about one hundred ninety thousand entry-level roles. That is a quarter of all roles. "
             "And about sixty-seven thousand were first seen in the last thirty days. Boards we only just began reading are excluded, so coverage growth is never counted as hiring.",
         cap="Live entry-level demand", focus=lambda pg: holder(pg, "Share of all roles", "New in 30 days"), zoom=1.2,
         cut="Employers hire graduates every day. This shows what for, live.", cutcap="Live graduate demand", facts=["Entry-level roles"]),
    Step("function", say="By function, business, healthcare, operations and engineering lead. By education asked, a bachelor's degree is named in about two in five roles. "
         "Nearly three in ten state nothing. We count those as unspecified, and we infer nothing.",
         cap="By function and by degree asked", focus=lambda pg: holder(pg, "Entry roles by function", "Entry roles by education asked"), zoom=1.0),
    Step("collapse", say="Every card collapses. Fold the page down to the one figure a committee needs, then open it all again.", cap="Collapsible cards",
         show=both(btn("Collapse all"), wait(2200), btn("Expand all"))),
    Step("skills-list", prep=tab("Skill demand"), chapter="2. Which skills employers ask for",
         say="Skill demand lists every skill we track, grouped by field, with live roles, four-week growth and the share that are entry level. "
             "Sort by fastest growing to see what is rising, or by most entry level to see what a graduate can be hired on.",
         cap="Every tracked skill, live"),
    Step("skills-search", say="Search any skill. Here, python. Click it to see what it travels with, which tells you what to teach alongside it.",
         cap="What a skill travels with",
         show=both(lambda pg: type_in(pg, "#view-org input[placeholder*=patient]", "python"),
                   tryit(lambda pg: click(pg, pg.locator("#view-org table tbody tr").first, 2500)))),
    Step("skills-own", say="Your own term is missing? Type it in under Track your own skill. We show how it will be matched, how many live roles it finds and examples, before anything is saved.",
         cap="Track your own skill", focus=lambda pg: holder(pg, "Track your own skill", "Save to my skills"), zoom=0),
    Step("concepts", prep=tab("Compare concepts"),
         say="Compare concepts sets whole ideas side by side. Pick two presets, for example embedded firmware and chip design, and see which employers, countries and seniority levels ask for each.",
         cap="Compare ideas, not just keywords",
         show=both(tryit(lambda pg: click(pg, vis(pg, "Embedded & firmware"), 600)), tryit(lambda pg: click(pg, vis(pg, "VLSI & chip design"), 600)),
                   tryit(lambda pg: click(pg, vis(pg, "Compare", exact=True), 6000)))),
    Step("upload", prep=both(tab("My programmes"), tryit(clean_programmes)), chapter="3. Start from your own syllabus",
         say="Everything else is measured against your own programmes. So start there. Upload a brochure, a course plan or a syllabus. "
             "The reader is rule-based text matching. It is not an AI model, and nothing is stored except the programmes you confirm.",
         cap="Upload a syllabus", show=upload_syllabus, focus="#view-org input[type=file]"),
    Step("review", say="It found the programme, matched it to the closest catalogue programme, and pulled out sixteen skills. You can fix a name, remove a skill that does not belong, or add one it missed. "
         "Nothing is saved until you press Save.", cap="Review what was read",
         focus=lambda pg: holder(pg, "Review what we read", "Skills found"), zoom=0, show=tryit(lambda pg: scroll(pg, 300))),
    Step("save", say="Save it. The programme now drives every insight, comparison and report.", cap="Confirm and save", show=tryit(save_programme)),
    Step("catalogue", say="No document? Choose from the catalogue instead, by level, then field, then programme, and add a specialisation that brings its own skills.",
         cap="Or pick from the catalogue", focus=lambda pg: holder(pg, "Pick from the catalogue", "Level, then field"), zoom=0),
    Step("curriculum", prep=tab("Curriculum check"), chapter="4. From skills gap to curriculum change",
         say="The question for a curriculum committee is this. Of what employers ask today, how much does our syllabus cover? Choose your saved programme and press Check coverage.",
         cap="Curriculum check", show=tryit(check_coverage)),
    Step("gap", say="The answer has three parts. Coverage, the share of live postings that ask for at least one skill you teach. Demand-weighted coverage, which counts common skills more. "
         "And the lists that drive decisions. Skills employers ask for that you do not teach, and skills you teach that employers rarely ask for. "
         "Notice that the filters are wide open here. Coverage is measured against every role in the market, so it is low, and the missing list is led by general skills.",
         cap="Coverage, missing skills, low-demand skills", show=tryit(lambda pg: scroll(pg, 450))),
    Step("decision", say="So narrow the filters to your graduates' field, with the function and region chips at the top. The same check then reads against the roles your graduates actually apply for. "
         "That list goes to the board of studies. Missing skills are candidates for a module or lab. Low-demand skills are candidates to shrink. Save the list, and the check reruns on live roles at every refresh.",
         cap="Narrow the filters, then decide", show=tryit(lambda pg: scroll(pg, -450))),
    Step("demand", prep=tab("Programme demand"), chapter="5. Where each programme has employers",
         say="Programme demand shows which degree levels employers ask for in each field. A dot means no roles at all. "
             "Below it, each field is split across the eight biggest places. Use it to see where a programme has employers, and where it has none.",
         cap="Degree level by field, field by place"),
    Step("insights", prep=tab("Programme insights"),
         say="Programme insights is the one-page case for a programme. For the electronics programme we just saved, the market side shows about three thousand four hundred live entry-level roles, "
             "with about four hundred twenty-five employers hiring. About a third are internships. Every figure is labelled as market side. None is a placement result.",
         cap="One programme, the whole market", facts=["Entry-level roles"],
         cut="Pick a programme and see its roles, employers, cities and skills gap.", cutcap="Programme insights"),
    Step("insights2", say="Scroll down for cities, countries, and the employers hiring these graduates, ranked by live entry-level roles. Add any of them to your outreach list in one click.",
         cap="Cities, countries, employers", show=tryit(lambda pg: scroll(pg, 900, pause=30))),
    Step("insights3", say="Further down are the skills gap against this programme, pay where it is stated, the weekly trend, and roles abroad.",
         cap="Skills gap, pay, trend, abroad", show=tryit(lambda pg: scroll(pg, 1200, pause=30))),
    Step("compare", prep=tab("Compare"), chapter="6. Compare programmes, campuses and peers",
         say="Compare sets programmes against each other, your campuses against each other, or you against a peer you define. "
             "It is market side only. We never infer another institution's placements, fees or outcomes.",
         cap="Programme, campus and peer comparison", show=tryit(lambda pg: click(pg, vis(pg, "Campus, school or peer"), 1500))),
    Step("outreach", prep=tab("Placement outreach"), chapter="7. Build the placement outreach list",
         say="Placement outreach ranks the employers hiring graduates in your regions. Rank by entry-level roles, all roles, new roles in thirty days, or growth. "
             "Set a minimum, search by name, and add the employers your team should call.",
         cap="Employers to call", show=tryit(lambda pg: click(pg, vis(pg, "New in 30 days"), 3000))),
    Step("outreach2", say="Added employers collect in My outreach list, ready to export for the placement team.", cap="Your outreach list",
         show=tryit(lambda pg: click(pg, pg.locator("#view-org button", has_text=re.compile(r"^\s*Add\s*$")).first, 2000))),
    Step("report", prep=tab("Report and evidence"), chapter="8. Evidence for accreditation and leadership",
         say="The report page makes a printable report for leadership. It also exports an evidence file for N A A C and N I R F. "
             "Figures are grouped under suggested slots, such as curricular aspects, industry linkages and internships. The slot names are suggestions for your own file, not an official mapping.",
         cap="Printable report, NAAC / NIRF evidence CSV", focus=lambda pg: vis(pg, "Download evidence CSV"), zoom=0,
         cut="Export an evidence file for accreditation, with every figure dated.", cutcap="NAAC / NIRF evidence export"),
    Step("tools-roles", prep=tab("Role explorer"), chapter="9. Everything else you can do",
         say="Role explorer lists the live roles behind any number, so every figure can be traced to postings.", cap="Role explorer"),
    Step("tools-geo", prep=tab("Geography"), say="Geography shows where roles are, by country and city.", cap="Geography"),
    Step("tools-visa", prep=tab("Visa & labour"),
         say="Visa and labour shows where employers state sponsorship, for graduates who plan to work abroad. Stated sponsorship is shown as stated. Anything inferred is labelled as inferred.",
         cap="Visa and labour: stated vs inferred"),
    Step("tools-news", prep=tab("News"), say="News gathers hiring-related headlines for the employers and sectors you follow.", cap="News"),
    Step("tools-settings", prep=tab("Settings"), say="Settings keep your regions, programmes and saved concepts, so the workspace opens where you left it.", cap="Settings"),
    Step("help", prep=wait(300), say="Every screen has a help guide that explains what it measures and how to read it. Take the tour replays a short walkthrough.",
         cap="Built-in help and tour", show=tryit(help_guide)),
    Step("helpclose", prep=close_help),
    Step("dark", say="Dark mode follows your system, for long reading sessions.", cap="Dark mode", show=dark),
    Step("light", prep=light),
    Step("api", prep=tab("Data & API"), chapter="10. The same data by API, datasets and Claude",
         say="Everything in this workspace is also available by machine. A J S O N A P I takes the same filters. Daily point-in-time Parquet panels load into pandas, polars or DuckDB. "
             "The organisation's plan sets how much history each returns.", cap="API and Parquet datasets",
         cut="The same data by API, Parquet and inside Claude.", cutcap="API, datasets and MCP"),
    Step("api2", say="The quick start shows curl, the Python client, the command line and DuckDB. And the same data is available inside Claude and ChatGPT through M C P, "
         "so a dean can ask a question in plain words and get the same numbers.", cap="curl, Python, CLI, DuckDB, MCP",
         show=tryit(lambda pg: scroll(pg, 500))),
    Step("limits", chapter="11. What is stated, what is inferred, what is not covered",
         say="Three honest limits. First, every figure is about employers' postings. It is not your own placement result. "
             "Second, a field is shown as stated or sourced where the posting or company record says so. Where we judge it, it is labelled inferred. "
             "Third, the daily panel is about eighty days deep, so read trends as trends. This is a live read of demand. It is not a forecast of hiring.",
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
