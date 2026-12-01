#!/usr/bin/env python3
"""Rebuild the two reusable letters of recommendation (Word files) from the text below.

    python3 career-kb/cv/letters/make_letters.py

The letters are written for the writers to sign: no application-specific wording, so the same file serves corporate roles, pre-doctoral
fellowships and MS-by-research applications. Every fact comes from career-kb (see README.md in this folder). No writer name, title or date:
the writer's letterhead and signature supply them. Update the two status lines (paper status, graduation date) when they change.
"""
import os
from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH

HERE = os.path.dirname(os.path.abspath(__file__))

RE = "Letter of recommendation: Pulkit Kumar"
SALUTATION = "To the selection committee,"

THESIS_GUIDE = [
    "I am writing in strong support of Pulkit Kumar. I supervised his thesis for the Minor in Data Science (MAHE, jointly with the Johns Hopkins Bloomberg School of Public Health), and I am a co-author of the paper that came out of it, which is currently under peer review at a machine-learning conference.",
    "The thesis asks a question that matters to anyone who relies on automated estimates: when can a causal estimate from a time series with a hidden regime be trusted? Pulkit led the work and is first author. He showed that the standard reliability check, a confident inferred state and a well-conditioned score, can fail in a checkable way, because a wrongly inferred state can make an estimate look better identified than it is. He derived exact laws for the resulting bias, built an estimator that removes the leakage, and tested it on a factorial experiment of 4,900 runs, which the derived law matches within 2%, and on air-quality data from four Indian cities.",
    "What sets his work apart is how he reports it. He kept the awkward results in the paper: in one city the effect estimate moved from 3.02 to 0.38 once he screened out faulty sensor readings, and he reported both numbers together with the share of data removed. After submission he corrected the estimator's uncertainty calculation and added regression tests for the corrected figures, instead of leaving the earlier numbers in place. That habit of checking whether a confident answer is actually right is the most useful trait a researcher or engineer can have, and it is rare in a student.",
    "He writes clean, tested code. The estimator, its purged cross-validation and its tests are his own work, and he explains the ideas clearly to readers outside the field. His interest in measuring when a system is confidently wrong, and in the infrastructure that such evaluation runs on, makes him a strong fit for both research and engineering work.",
    "Pulkit graduates in July 2027 and is applying for the roles and programmes that follow. I recommend him strongly and would be glad to answer any question.",
]

FACULTY_MENTOR = [
    "I am writing in strong support of Pulkit Kumar. I have been his faculty mentor at MIT Manipal since he joined the B.Tech programme in Electrical and Electronics Engineering in 2023, so I can speak to how he has developed over four years rather than to a single result.",
    "Over that time he has taken on far more than the curriculum asks, and he has finished what he started. He led the electronics for the institute's solar race team, and the energy-management control paper that came out of that work was accepted at IEEE VTC 2026 with him as first author. He is second author on a 2026 Scientific Reports paper from his biomedical-signal research in the School of EEE, and he holds three Indian provisional patents with collaborators. He led the research for his data-science minor thesis on causal inference, which is described in a colleague's letter and is now under review as a paper with him as first author.",
    "Outside research he has carried real responsibility. On the student council's development team he introduced code reviews and Agile sprints, he built the portals for the institute's hackathon (300+ teams, 15,000+ peak daily active sessions), and he mentored younger students through the following year's build. Since July 2026 he has also run a software company as its CTO while continuing his degree.",
    "His degree is in electrical engineering, not computer science, so his software depth is self-built: he has submitted changes to open-source inference engines such as vLLM and SGLang, and he runs a production system of his own. The pattern across all of this is the same. He takes on work with real users and real deadlines, a race car, a hackathon, paying clients, and he ships it.",
    "Pulkit graduates in July 2027 and is applying for the roles and programmes that follow. I recommend him strongly and would be glad to answer any question.",
]


def build(path, paras):
    d = Document()
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21.0), Cm(29.7)
    s.top_margin = Cm(4.0)          # room for the writer's letterhead
    s.bottom_margin = Cm(2.5)
    s.left_margin = s.right_margin = Cm(2.5)
    st = d.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(11.5)
    st.paragraph_format.space_after = Pt(9)
    st.paragraph_format.line_spacing = 1.15

    def para(text, bold=False, after=None, justify=False):
        p = d.add_paragraph()
        p.add_run(text).bold = bold
        if after is not None:
            p.paragraph_format.space_after = Pt(after)
        if justify:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        return p

    para(RE, bold=True, after=14)
    para(SALUTATION, after=9)
    for t in paras:
        para(t, justify=True)
    para("Sincerely,", after=44)    # space for the signature
    d.save(path)


if __name__ == "__main__":
    build(os.path.join(HERE, "Pulkit_Kumar_LoR_Minor-Thesis-Guide.docx"), THESIS_GUIDE)
    build(os.path.join(HERE, "Pulkit_Kumar_LoR_Faculty-Mentor.docx"), FACULTY_MENTOR)
    for name, p in (("thesis guide", THESIS_GUIDE), ("faculty mentor", FACULTY_MENTOR)):
        print(name, sum(len(x.split()) for x in p), "words")
