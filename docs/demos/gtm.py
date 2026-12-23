"""GTM films: one per audience, one for sales and marketing teams, one for everyone. ~50 s, narration-led, no screen recording.

Scenes are simplified product views and charts drawn in gtm_film.html, driven by numbers copied from the live index
(14 Dec 2026) and by named public research. Every figure's origin is listed in gtm-evidence.md: change both together.
A time written "@word" (or "@word#2", "@word+0.4") means "when the narrator says it".

Run: python docs/demos/gtm.py [edu gov vc quant saas all]          -> .agent/demo-videos/employed-<name>-gtm.mp4 + srt/vtt
     python docs/demos/gtm.py --stills <name> [t ...]         -> .agent/demo-videos/gtm/<name>/still-*.png (fast check)
     python docs/demos/gtm.py --hero [name ...]            -> .agent/demo-videos/gtm/<name>/hero.mp4 (used by web.py)
"""
import json
import math
import pathlib
import re
import subprocess
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import captions
import engine as E
import gtm_score

HERE = pathlib.Path(__file__).parent
FD = pathlib.Path.home() / "AppData/Local/Microsoft/Windows/Fonts"
FPS, BEAT, LEAD = 30, gtm_score.BEAT, 0.4
AS_OF = "Employed index, 14 Dec 2026"
LIME, INK, VIOLET, CREAM = "#CCFF33", "#14110F", "#6C3BF4", "#FFF9EC"
L = lambda t, at: dict(t=t, at=at)

RAW = [679263, 682876, 690969, 703773, 714596, 714913, 719271, 720081, 745452, 755409, 777234, 782957, 782417, 787562, 787445]
SAME = [98.23, 98.77, 99.57, 101.3, 102.47, 102.9, 103.01, 102.48, 103.9, 105.05, 106.53, 107.15, 107.37, 107.63, 107.62]
rebase = lambda xs: [[i / (len(xs) - 1), 100 * x / xs[0]] for i, x in enumerate(xs)]
CHIPS = {"NVDA": [100, 100.05, 100.46, 100.69, 100.55, 108.13, 111.85, 114.93], "INTC": [100, 102.03, 104.4, 106.3, 104.81, 110.56, 113.47, 120.04],
         "AMD": [100, 100.32, 92.5, 91.63, 91.86, 95.42, 94.79, 93.6]}
chip = lambda k: [[i / 7, v] for i, v in enumerate(CHIPS[k])]

FILMS = {
    "edu": dict(reveal=2, scenes=[
        dict(type="grids", bg="cream", say="Eighty-nine percent of educators say their students are ready for work. Nearly half of graduates say they don't feel ready to apply.",
             p=dict(src="Cengage Group, 2025 Graduate Employability Report (US)", items=[
                 dict(n=89, label="of educators believe their students are prepared for work", color=INK, at="@eighty-nine"),
                 dict(n=48, label="of graduates feel unprepared to even apply for entry-level jobs", color=VIOLET, at="@nearly")])),
        dict(type="line", bg="ink", say="Between those two numbers sits one document.", quiet=True,
             p=dict(lines=[L("Between those two numbers", "@between"), L("sits one <span class='hl'>document</span>.", "@sits")])),
        dict(type="syllabus", bg="cream", say="So start there. Drop in a syllabus you already have, and it becomes a list of skills.",
             p=dict(kicker="Sample syllabus", title="B.Tech Electronics", scan="@drop", chips="@becomes", lines=[
                 "Digital design with [Verilog]", "[FPGA] prototyping lab", "[Embedded C] and [FreeRTOS]", "[Signal processing] in [MATLAB]", "[PCB design] project", "[Python] for engineers"],
                 skills=["Verilog", "FPGA", "Embedded C", "FreeRTOS", "Signal processing", "MATLAB", "PCB design", "Python", "ARM Cortex-M", "UART", "SPI", "I2C", "VLSI", "SPICE simulation", "Prototyping", "Network analysis"])),
        dict(type="bars", bg="cream", say="Then it meets the market. Three thousand five hundred open entry-level hardware roles. Python is covered. C plus plus is not on the page, and four hundred and forty-seven of those roles ask for it.",
             p=dict(view="Curriculum check", meta="3,505 open entry-level hardware roles", title="What those roles ask for", at="@three", foot=f"Selected skills. {AS_OF}.", rows=[
                 dict(label="Python", v=935, note="<span class='tag'>Taught</span>", noteAt="@python", hi=None),
                 dict(label="C++", v=447, note="<span class='tag' style='background:#14110F;color:#CCFF33;border-color:#14110F'>Not in syllabus</span>", noteAt="@page", hi="@plus"),
                 dict(label="MATLAB", v=305, note="<span class='tag'>Taught</span>", noteAt="@python+.15"),
                 dict(label="FPGA", v=235, note="<span class='tag'>Taught</span>", noteAt="@python+.3"),
                 dict(label="Verilog", v=219, note="<span class='tag'>Taught</span>", noteAt="@python+.45"),
                 dict(label="SystemVerilog", v=175, note="<span class='tag' style='background:#14110F;color:#CCFF33;border-color:#14110F'>Not in syllabus</span>", noteAt="@page+.2")])),
        dict(type="table", bg="cream", say="The same screen names who is hiring. Four hundred and twenty-nine employers, and what each one is asking for. That is a placement call with a reason behind it.",
             p=dict(view="Placement outreach", meta="429 employers", title="Hiring entry-level hardware engineers", cols="1fr 360px 290px", right=[1], at="@names", hiCol=1, hiAt="@four",
                    head=["Employer", "Open entry-level roles", ""], foot=f"Six of 429. {AS_OF}.", pad=11, rows=[
                        [n, f"<span class='n'>{v}</span>", "<span class='tag'>+ Add to list</span>"] for n, v in (("SpaceX", 137), ("Hewlett Packard Enterprise", 115), ("NVIDIA", 101), ("Intel India", 99), ("Micron", 95), ("Applied Materials", 78))])),
        dict(type="cite", bg="violet", say="And when a review panel asks where a figure came from, the answer is already attached.",
             p=dict(value="3,505", label="open entry-level hardware roles", parts=[
                 dict(k="Source", v="Employers' own job postings", at="@asks"), dict(k="As of", v="14 December 2026", at="@where"),
                 dict(k="Method", v="Live roles. No job-board copies.", at="@answer"), dict(k="Scope", v="Market side only. No student data.", at="@attached")])),
        dict(type="end", bg="cream", say="Next year's syllabus is being written now. Start from this week's jobs. Employed, at jobs dot g u a q a i dot me.",
             p=dict(who="for universities", urlAt="@employed", lines=[L("Next year's syllabus is", "@next"), L("being written now. Start", "@being"), L("from <span class='hl'>this week's jobs</span>.", "@from")], size=122)),
    ]),
    "gov": dict(reveal=2, scenes=[
        dict(type="line", bg="ink", say="Before an investor picks a place, they ask one thing. Can we hire there?",
             p=dict(size=150, lines=[L("One question first.", .15), L("Can we <span class='hl'>hire</span> there?", "@can")], sub=L("Skilled labour was rated important by 100% of respondents.", "@there+.2"), src="Area Development, site selection survey, 2026", srcAt="@there+.4")),
        dict(type="chart", bg="cream", say="The usual answer is a survey. In twenty fifteen, sixty-two percent of the American employers asked would answer. By last year, forty-two did.",
             p=dict(title="Employers answering the US payroll survey", src="US Government Accountability Office, GAO-26-107538", min=30, max=70, grid=[30, 40, 50, 60, 70], x=[[0, "2015"], [.45, "Jan 2020"], [1, "Sep 2025"]],
                    series=[dict(name="response rate", color=VIOLET, pts=[[0, 62], [.45, 60], [1, 42]], at="@fifteen", d=5.2, suf="%", w=12, marks=[[0, 62, "62%"], [.45, 60, "60%"]])])),
        dict(type="line", bg="lime", say="Employers still say exactly what they need. They post it, in public, every day.",
             quiet=True, p=dict(lines=[L("Employers still say", "@employers"), L("exactly what they need.", "@exactly"), L("They <span class='hl'>post</span> it. In public.", "@post"), L("Every day.", "@every")], size=126)),
        dict(type="bars", bg="cream", say="So read that. Bengaluru, twenty-one thousand nine hundred open roles, and six in ten want experience. London. Singapore. Side by side, on the same day, counted the same way.",
             p=dict(view="Compare regions", meta="14 Dec 2026", title="Open roles, and the share asking for experience", cols="280px 1fr 190px 330px", pad=30, foot=f"Live roles from employers' own career pages. {AS_OF}.", rows=[
                 dict(label="Bengaluru", v=21900, at="@bengaluru", note="60% experienced", noteAt="@six", color=VIOLET),
                 dict(label="London", v=11524, at="@london", note="48% experienced", noteAt="@london+.5"),
                 dict(label="Singapore", v=10244, at="@singapore", note="43% experienced", noteAt="@singapore+.5")])),
        dict(type="table", bg="cream", say="Then, who to call. Employers hiring by the thousand in the countries you compete with, and not yet in yours.",
             p=dict(view="Foreign employers", meta="Region: India", title="Hiring in peer countries, not here", cols="1fr 280px 350px 220px", right=[2, 3], at="@employers", hiCol=3, hiAt="@not", pad=17,
                    head=["Employer sector", "Headquarters", "Roles in peer countries", "Roles in India"], foot=f"Names are in the product. 0 means none in our index. {AS_OF}.", rows=[
                        [a, b, f"<span class='n'>{c:,}</span>", "0"] for a, b, c in (("Home improvement retail", "United States", 3309), ("Telecoms", "United States", 2846), ("Banking", "United States", 2368), ("Industrials", "United Kingdom", 2116), ("Food distribution", "United States", 1907))])),
        dict(type="duo", bg="ink", say="Some figures come from company records. Some we infer. You see both, labelled, because someone in the room will ask.",
             p=dict(title="Bengaluru: share of roles from foreign employers", items=[
                 dict(tag="Sourced", fill=1, v="91%", d="where a company record names the headquarters", at="@records"), dict(tag="Inferred", v="60%", d="where we work it out from the employer's postings", at="@infer")])),
        dict(type="end", bg="cream", say="The next investor meeting is already in the calendar. Bring this week's answer. Employed, at jobs dot g u a q a i dot me.",
             p=dict(who="for government", urlAt="@employed", lines=[L("The next investor meeting", "@next"), L("is already in the calendar.", "@already"), L("Bring <span class='hl'>this week's</span> answer.", "@bring")], size=122)),
    ]),
    "vc": dict(reveal=1, scenes=[
        dict(type="timeline", bg="cream", say="A company decides to enter a new market. The first public trace is a job posting. The investor update comes later. In one study, twenty-two of thirty startups sent one or two reports in eight months.",
             p=dict(d=7, src="ESMT Berlin: 30 startups reporting to one venture fund, no reporting format imposed", srcAt="@study", stops=[
                 dict(x=0, t="The decision", d="Made in private", color=CREAM, at="@decides", w=430), dict(x=30, t="The posting", d="Public, dated, on the company's own careers page", color=LIME, at="@first", below=1, w=560),
                 dict(x=71, t="The update", d="22 of 30 startups sent one or two reports in eight months", color=VIOLET, at="@investor", w=470)])),
        dict(type="line", bg="ink", say="So the plan was public the whole time.", quiet=True, p=dict(lines=[L("The plan was <span class='hl'>public</span>", "@plan"), L("the whole time.", "@whole")], size=140)),
        dict(type="table", bg="cream", say="Paste the names you hold. Each one is matched, counted, and read for what it is hiring.",
             p=dict(view="Portfolio board", meta="Sample portfolio of public names", title="Open roles today", cols="1fr 230px 290px 400px", right=[1, 2], at="@paste", hiCol=3, hiAt="@read", pad=22, head=["Company", "Open roles", "New in 30 days", "Mostly hiring for"], foot=f"{AS_OF}. New means first seen by us in the last 30 days.", rows=[
                 [n, f"<span class='n'>{a}</span>", f"<span class='n'>{b}</span>", f"{c}"] for n, a, b, c in (("Databricks", 795, 138, "58% engineering"), ("Snowflake", 411, 159, "52% engineering"), ("Ramp", 185, 38, "51% business"), ("Notion", 172, 32, "40% business"))])),
        dict(type="cities", bg="cream", say="Look closer. Snowflake has ten cities where every open role is less than thirty days old to us. Delhi. Dubai. Stockholm. Nobody had to announce it.",
             p=dict(kicker="Company view", company="Snowflake", sub="Cities where every live role was first seen in the last 30 days. First ten shown. " + AS_OF + ".", at="@ten", step=.17,
                    cities=["Delhi", "Dubai", "Stockholm", "Boston", "Mexico City", "Barcelona", "Shanghai", "Auckland", "Tel Aviv", "McLean"])),
        dict(type="bars", bg="cream", say="Then the question every founder asks. Who else is after our people? The same skills, in the same cities, by name. Sometimes it is one you already back.",
             p=dict(view="Peer benchmark", meta="Company: Databricks", title="Competing for the same skills in the same cities", at="@question", cols="280px 1fr 170px 420px", pad=19, foot=f"Postings that share a skill and a city with Databricks. {AS_OF}.", rows=[
                 dict(label="Salesforce", v=3826), dict(label="Okta", v=1211), dict(label="MongoDB", v=1104), dict(label="Braze", v=906), dict(label="Snowflake", v=730, note="also in your portfolio", hi="@back", noteAt="@back")])),
        dict(type="cite", bg="violet", say="And where we can't match a name, or the history is too short to call, it says so.",
             p=dict(value="5 of 5", size=200, label="names matched in this portfolio", parts=[dict(k="Match", v="Shown for every name", at="@match"), dict(k="History", v="Growth left blank until the window is covered", at="@history"), dict(k="Headquarters and sector", v="Marked sourced or inferred", at="@says")])),
        dict(type="end", bg="cream", say="Somewhere in your thesis, someone is hiring for their next round. Employed, at jobs dot g u a q a i dot me.",
             p=dict(who="for private markets", urlAt="@employed", lines=[L("Somewhere in your thesis,", "@somewhere"), L("someone is hiring for", "@someone"), L("their <span class='hl'>next round</span>.", "@next")], size=122)),
    ]),
    "quant": dict(reveal=1, scenes=[
        dict(type="chart", bg="ink", say="In two weeks, our job count rose sixteen percent. It would have made a lovely chart. But part of that was us, reading more employers. Like for like, hiring rose nine point six.",
             p=dict(title="Open roles, 30 Nov to 14 Dec 2026", src="Employed panel. 30 Nov = 100. Like for like leaves out newly added career boards.", min=98, max=118, right=470, grid=[100, 105, 110, 115], x=[[0, "30 Nov"], [.5, "7 Dec"], [1, "14 Dec"]], series=[
                 dict(name="everything we count", color="#a39b90", pts=rebase(RAW), at="@job", d=2.0, base=100, pre=1, dp=1, suf="%", w=9), dict(name="the same employers", color=LIME, pts=rebase(SAME), at="@like", d=2.0, base=100, pre=1, dp=1, suf="%", w=13)])),
        dict(type="line", bg="lime", say="We publish the second number.", quiet=True, p=dict(lines=[L("We publish the", "@we"), L("<span class='hl'>second</span> number.", "@second")], size=160)),
        dict(type="line", bg="cream", say="Why read hiring at all? Across listed American companies, growth in job postings went with higher sales and earnings growth a year later.",
             p=dict(src="Gutiérrez, Lourie, Nekrasov, Shevlin. Management Science, 2020", srcAt="@across", size=106, lines=[L("Why read hiring at all?", "@why"), L("More postings this year.", "@growth"), L("Higher <span class='hl'>sales and earnings</span>", "@sales"), L("growth the next.", "@year")], sub=L("An association in US listed companies, not a promise.", "@later+.2"))),
        dict(type="chart", bg="cream", say="So take three chipmakers over thirty days. One market. Three different plans.",
             p=dict(title="Open roles, like for like. 14 Nov = 100", min=88, max=124, right=360, grid=[90, 100, 110, 120], x=[[0, "14 Nov"], [1, "13 Dec 2026"]], series=[
                 dict(name="Intel", color="#2563EB", pts=chip("INTC"), at="@three", d=2.6, dp=1, w=11, dy=-16), dict(name="NVIDIA", color=VIOLET, pts=chip("NVDA"), at="@three+.15", d=2.6, dp=1, w=11, dy=48), dict(name="AMD", color=INK, pts=chip("AMD"), at="@three+.3", d=2.6, dp=1, w=11)])),
        dict(type="code", bg="cream", say="Pull it the way you already work. A Python client. Daily point in time files. Or ask in plain English.",
             p=dict(tabs=["Python", "Parquet", "Claude"], blocks=[
                 dict(at="@pull", cps=62, t='from guaq_client import Guaq\n\ng = Guaq(api_key="guaq_sk_...")\nnvda = g.intel("series", entity="T:NVDA", days=30)'),
                 dict(at="@daily", cps=170, t='# one file per day, as it was known that day\ncompany_daily\ncompany_breakdown\nmarket_breakdown\nentity_map\nticker_features'),
                 dict(at="@ask", cps=78, t='"Compare NVIDIA, Intel and AMD on hiring\n over the last 30 days, like for like."\n\nIntel    +20.0%\nNVIDIA   +14.9%\nAMD       -6.4%\n# 14 Nov to 13 Dec 2026, same employers only')])),
        dict(type="cite", bg="violet", say="The daily panel starts in September twenty twenty-six. That's short. It's printed where you can't miss it.",
             p=dict(value="6 Sep", label="2026, the first day of the daily panel", parts=[dict(k="Coverage", v="Employers observed, every day", at="@starts"), dict(k="Sector and headquarters", v="Marked sourced or inferred", at="@september"), dict(k="Newly added boards", v="Left out of like-for-like change", at="@short")])),
        dict(type="end", bg="cream", say="Read the method first. Then the signal. Employed, at jobs dot g u a q a i dot me.",
             p=dict(who="for public markets", urlAt="@employed", lines=[L("Read the method first.", "@read"), L("Then the <span class='hl'>signal</span>.", "@then")], size=140)),
    ]),
    "saas": dict(reveal=1, scenes=[
        dict(type="grids", bg="cream", say="Ninety-two percent of winning vendors were on the buyer's shortlist from day one. And nearly sixty percent of the journey is over before anyone talks to sales.",
             p=dict(src="6sense, 2026 B2B Buyer Experience Report. 4,611 buyers.", items=[
                 dict(n=92, label="of winning vendors were on the shortlist on day one", color=INK, at="@ninety-two"),
                 dict(n=59, label="of the journey is over before first contact with a seller", color=VIOLET, at="@nearly")])),
        dict(type="line", bg="lime", say="The demo request comes late. The job posting doesn't.", quiet=True,
             p=dict(size=140, lines=[L("The demo request", "@demo"), L("comes late.", "@comes"), L("The <span class='hl'>job posting</span> doesn't.", "@job")])),
        dict(type="table", bg="cream", say="This fortnight, twenty-four employers began asking for Databricks. In the sixty days before, not one of their roles mentioned it.",
             p=dict(view="New adopters", meta="Databricks, 6 to 20 Dec 2026", title="Just started hiring for it", cols="1fr 270px 300px 330px", right=[1, 2, 3], at="@twenty-four", hiCol=3, hiAt="@not", pad=15,
                    head=["Employer", "First named", "Roles naming it", "In the 60 days before"], foot="Six of 24. Employed index, 20 Dec 2026.", rows=[
                        [n, d, str(k), "0"] for n, d, k in (("Twilio", "16 Dec", 2), ("Farfetch", "9 Dec", 2), ("Figma", "15 Dec", 1), ("Waymo", "9 Dec", 1), ("Rocket Lab", "9 Dec", 1), ("Qualtrics", "15 Dec", 1))])),
        dict(type="bars", bg="cream", say="Step back, and it is your whole category. Which product employers name when they hire. Snowflake, sixty-one percent. Databricks, fifty-three. Then everyone chasing them.",
             p=dict(view="Vendor share", meta="1,405 employers hiring for a data platform", title="Which one do they name?", at="@which", suf="%", max=61, cols="280px 1fr 150px 330px", foot=f"An employer can name more than one. Share of hiring demand, not of revenue. {AS_OF}.", rows=[
                 dict(label=n, v=v, note=f"{e} employers", color=c) for n, v, e, c in (("Snowflake", 60.6, 852, VIOLET), ("Databricks", 53.1, 746, VIOLET), ("BigQuery", 35.3, 496, INK), ("Redshift", 23.7, 333, INK), ("Synapse", 13.4, 188, INK), ("ClickHouse", 12.7, 178, INK))])),
        dict(type="table", bg="cream", say="And how it moves. The same employers, thirty days apart. Small names show up here first. DuckDB went from forty-two mentions to fifty-five.",
             p=dict(view="Vendor trend", meta="Same employers on both days", title="Mentions in live roles", cols="1fr 260px 260px 260px", right=[1, 2, 3], at="@same", hiCol=3, hiAt="@small", pad=17, head=["Product", "13 Nov", "13 Dec", "Change"], foot="Newly added career boards left out. Employed index, 13 Dec 2026.", rows=[
                 [n, f"{a:,}", f"{b:,}", f"{100 * (b / a - 1):+.0f}%".replace("-0%", "0%")] for n, a, b in (("DuckDB", 42, 55), ("Snowflake", 4124, 4327), ("ClickHouse", 525, 550), ("Databricks", 4912, 5080), ("BigQuery", 1508, 1504))])),
        dict(type="cities", bg="cream", say="Then look at the competitor itself. MongoDB has fresh roles in ten cities. Seoul. Madrid. Munich. It reads like a territory plan.",
             p=dict(kicker="Competitor view", company="MongoDB", sub="Cities where every live role was first seen in the last 30 days. First ten shown. " + AS_OF + ".", at="@fresh", step=.17,
                    cities=["Seoul", "Madrid", "Munich", "Seattle", "Barcelona", "Hong Kong", "Shanghai", "Brisbane", "Raleigh", "Detroit"])),
        dict(type="cite", bg="violet", say="No guesswork about who might be interested. The employer wrote it down, and we show you the rule.",
             p=dict(value="24", label="employers newly asking for Databricks", parts=[
                 dict(k="Counts when", v="A live role names the product", at="@guesswork"), dict(k="And", v="None did in the 60 days before", at="@interested"),
                 dict(k="Left out", v="Career boards we only just added", at="@wrote"), dict(k="Not a claim about", v="Revenue or installed base", at="@show")])),
        dict(type="end", bg="cream", say="Someone is hiring the team that will run what you sell. Be on their day one list. Employed, at jobs dot g u a q a i dot me.",
             p=dict(who="for sales and marketing teams", urlAt="@employed", size=122, lines=[L("Someone is hiring the team", "@someone"), L("that will run what you sell.", "@run"), L("Be on their <span class='hl'>day one</span> list.", "@be")])),
    ]),
    "all": dict(reveal=1, scenes=[
        dict(type="job", bg="cream", say="A job posting looks like a small thing. But someone argued for it. Someone found the money. Someone decided it couldn't wait.",
             p=dict(kicker="Careers", title="Embedded Engineer", meta="Bengaluru. Full time. Posted today.", stamps=[L("Argued for", "@argued"), L("Budgeted", "@money"), L("Can't wait", "@wait")])),
        dict(type="dots", bg="ink", say="On the fourteenth of December, we counted seven hundred and eighty-one thousand of those decisions. A student sees the ones open to a beginner. A dean sees what a degree is asked for. A minister sees who is hiring at home. An investor sees what is new this month.",
             p=dict(total=781, src="One dot is 1,000 live roles, read from employers' own career pages. " + AS_OF, groups=[
                 dict(at="@seven", n=781, v=781005, label="open roles"), dict(at="@student", n=199, v=199358, label="open to entry level"), dict(at="@dean", n=77, v=76623, label="entry level, asking for a bachelor's degree"),
                 dict(at="@minister", n=63, v=62846, label="in one country: India"), dict(at="@investor", n=271, v=271423, label="first seen in the last 30 days")])),
        dict(type="line", bg="lime", say="Same jobs. Same day. A different question every time.", quiet=True, p=dict(size=150, lines=[L("Same jobs.", "@same"), L("Same day.", "@day"), L("A different <span class='hl'>question</span>.", "@different")])),
        dict(type="duo", bg="cream", say="What the employer said is marked stated. What we worked out is marked inferred. The two are never mixed.",
             p=dict(title="Does this job sponsor a visa?", items=[dict(tag="Stated", fill=1, v="Yes", d="the posting says so in words", at="@stated"), dict(tag="Inferred", v="Likely", d="our estimate, never shown as fact", at="@inferred")])),
        dict(type="end", bg="ink", say="The plans are already public. Start reading them. Employed, at jobs dot g u a q a i dot me.",
             p=dict(who="by Guaq AI", urlAt="@employed", lines=[L("The plans are already public.", "@plans"), L("Start <span class='hl'>reading</span> them.", "@start")], size=122)),
    ]),
}


def tidy(words):
    """Captions read 'C++' and 'jobs.guaqai.me'; the voice needs them spelled."""
    out = captions.spelled(words)
    for i in range(len(out) - 2):
        if [w[0].strip(",.").lower() for w in out[i:i + 3]] == ["c", "plus", "plus"]:
            out[i:i + 3] = [["C++", out[i][1], out[i + 2][2]]]
            break
    return out


def cue(expr, words, end):
    m = re.fullmatch(r"@([\w'-]+)(?:#(\d))?(?:\+([\d.]+))?", expr)
    want, nth, plus = captions._norm(m[1]), int(m[2] or 1), float(m[3] or 0)
    hits = [s for w, s, _ in words if captions._norm(w) == want]
    if len(hits) < nth:
        raise SystemExit(f"cue {expr} is not in the narration")
    return round(min(max(hits[nth - 1] - .12, .1) + plus, end), 3)


def plan(name):
    """Lay the scenes on a beat grid and turn every '@word' into seconds."""
    scenes, cues, voice, t0 = [], [], [], 0.0
    for s in FILMS[name]["scenes"]:
        wav = E.tts(s["say"])
        d = E.dur(wav)
        dur = math.ceil((LEAD + d + (1.6 if s["type"] == "end" else .55)) / BEAT) * BEAT
        raw = [[w, a + LEAD, b + LEAD] for w, a, b in captions.align(s["say"], captions._heard(wav), d)]

        def walk(x):
            if isinstance(x, dict):
                return {k: walk(v) for k, v in x.items()}
            if isinstance(x, list):
                return [walk(v) for v in x]
            return cue(x, raw, dur) if isinstance(x, str) and x.startswith("@") else x
        scenes.append(dict(quiet=bool(s.get("quiet") or s["type"] == "end"), type=s["type"], bg=s["bg"], t0=round(t0, 3), dur=round(dur, 3), p=walk(s["p"])))
        cues += [[[w, a + t0, b + t0] for w, a, b in line] for line in captions.lines(tidy(raw))]
        voice.append((t0 + LEAD, wav))
        t0 += dur
    return dict(scenes=scenes, cues=cues), voice, t0


def page_html(film):
    fonts = "".join(f"@font-face{{font-family:'{n}';src:url('{(FD / f).as_uri()}');font-weight:{w}}}" for n, f, w in
                    (("Bricolage Grotesque", "BricolageGrotesque-Variable.ttf", "200 800"), ("Hanken Grotesk", "HankenGrotesk-Variable.ttf", "100 900")))
    return (HERE / "gtm_film.html").read_text(encoding="utf-8").replace("/*FONTS*/", fonts).replace("/*FILM*/", json.dumps(film))


def open_film(pw, name, film):
    tmp = E.OUT / "gtm" / name
    tmp.mkdir(parents=True, exist_ok=True)
    f = tmp / "film.html"
    f.write_text(page_html(film), encoding="utf-8")
    pg = pw.chromium.launch().new_page(viewport={"width": 1920, "height": 1080})
    pg.on("pageerror", lambda e: print("  !! page:", str(e)[:200]))
    pg.goto(f.resolve().as_uri())
    ok = pg.evaluate("Promise.all(['800 40px Bricolage Grotesque','600 40px Hanken Grotesk'].map(f => document.fonts.load(f))).then(r => r.every(x => x.length))")
    if not ok:
        raise SystemExit("brand fonts did not load")
    return pg, tmp


def stills(name, times):
    from playwright.sync_api import sync_playwright
    film, _, total = plan(name)
    times = times or [round(s["t0"] + s["dur"] - .25, 2) for s in film["scenes"]]
    with sync_playwright() as pw:
        pg, tmp = open_film(pw, name, film)
        for i, t in enumerate(times):
            pg.evaluate(f"render({t})")
            pg.screenshot(path=str(tmp / f"still-{i:02d}.png"))
    print(name, f"{total:.1f}s", [(s["type"], s["t0"], s["dur"]) for s in film["scenes"]])


def encode(pg, times, out):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-f", "image2pipe", "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-crf", "16",
                          "-preset", "medium", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    for t in times:
        pg.evaluate(f"render({t})")
        p.stdin.write(pg.screenshot(type="jpeg", quality=95))
    p.stdin.close()
    if p.wait():
        raise SystemExit("ffmpeg failed")


HERO_SCENE = {"edu": 2, "gov": 3, "vc": 2, "quant": 3}     # the landing-page loop starts at this scene


def hero(name, secs=12):
    """Silent, caption-free loop of the product scenes for the landing page."""
    from playwright.sync_api import sync_playwright
    film, _, _ = plan(name)
    film["cues"] = []
    t0 = film["scenes"][HERO_SCENE[name]]["t0"] + .5
    with sync_playwright() as pw:
        pg, tmp = open_film(pw, name, film)
        encode(pg, [t0 + i / FPS for i in range(secs * FPS)], tmp / "hero.mp4")
    print("hero", name, flush=True)


def build(name):
    from playwright.sync_api import sync_playwright
    from scipy.io import wavfile
    film, voice, total = plan(name)
    n = round(total * FPS)
    with sync_playwright() as pw:
        pg, tmp = open_film(pw, name, film)
        encode(pg, [i / FPS for i in range(n)], tmp / "picture.mp4")
    music = gtm_score.score(total, [s["t0"] for s in film["scenes"]], FILMS[name]["reveal"])
    wavfile.write(tmp / "music.wav", gtm_score.SR, (music * 32767).astype(np.int16))
    ins = [x for _, w in voice for x in ("-i", w)]
    k = len(voice)
    fc = "".join(f"[{i}:a]aresample=48000,adelay={int(t * 1000)}:all=1[v{i}];" for i, (t, _) in enumerate(voice))
    fc += "".join(f"[v{i}]" for i in range(k)) + f"amix=inputs={k}:normalize=0,apad=whole_dur={total:.3f},aformat=channel_layouts=stereo,asplit[vo][key];"
    fc += (f"[{k}:a]volume=0.5[m];[m][key]sidechaincompress=threshold=0.02:ratio=5:attack=30:release=500[d];"
           "[vo][d]amix=inputs=2:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11[a]")
    out = E.OUT / f"employed-{name}-gtm.mp4"
    E.sh(*ins, "-i", tmp / "music.wav", "-i", tmp / "picture.mp4", "-filter_complex", fc, "-map", f"{k + 1}:v", "-map", "[a]", "-t", f"{total:.3f}",
         "-c:v", "copy", "-c:a", "aac", "-ar", 48000, "-b:a", "192k", "-movflags", "+faststart", out)
    E.write_subs([[tuple(w) for w in c] for c in film["cues"]], out.with_suffix(""))
    print("done", name, f"{total:.1f}s", flush=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--stills"]:
        stills(a[1], [float(x) for x in a[2:]])
    elif a[:1] == ["--hero"]:
        for x in a[1:] or list(HERO_SCENE):
            hero(x)
    else:
        for x in a or list(FILMS):
            build(x)
