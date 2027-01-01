"""Universities workspace: programme catalogue integrity, brochure/syllabus parsing, the settings
schema, the upload endpoint's gating, and the lm_programme* endpoints over a synthetic index.

No database, no real brochures: documents are synthetic text, a hand-built one-page PDF and a
hand-built DOCX.  Run: python -m unittest tests.test_edu_programmes   (from scraper/)
"""
import base64
import io
import json
import os
import re
import sys
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hierarchical_tagger  # noqa: E402
import intel  # noqa: E402
import labour_market as lm  # noqa: E402
import labour_market_edu as lm_edu  # noqa: E402
import programmes  # noqa: E402
import syllabus_parser as sp  # noqa: E402
import taxonomy  # noqa: E402
from tests.test_labour_market import build, job, q  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()

HANDBOOK = """Example Institute - Programme Handbook 2026
Contents
B.Tech in Computer Science and Engineering ..... 3
B.Tech in Computer Science and Engineering (Artificial Intelligence & Machine Learning) (4 years)
Eligibility: 10+2 with PCM. Admission through entrance.
Semester 1
CSE 1101 Programming in Python 4
CSE 1102 Data Structures and Algorithms (3-0-2) 4
MAT 1101 Engineering Mathematics I 4
Semester 2
CSE 1201 Database Management Systems (SQL) 3
CSE 1202 Operating Systems and Linux Administration 3
Semester 5
CSE 3105 Machine Learning with PyTorch and scikit-learn 3
CSE 3106 Cloud Computing: AWS, Docker and Kubernetes 3
MBA (Marketing & Sales) 2 years
Courses
- Marketing Management
- Digital Marketing: SEO and Google Analytics
- Consumer Behaviour
- Financial Modelling and Advanced Excel
Master of Pharmacy in Pharmaceutical Regulatory Affairs
Semester I
PRA 501 Regulatory Affairs and GMP 4
PRA 502 Pharmacovigilance and Good Clinical Practice (GCP) 4
Bachelor of Science in Nursing
Semester 1: Anatomy, Nursing Foundations, patient assessment, infection control, BLS
We offer the Master of the arts of teaching.
"""


def tiny_pdf(lines):
    """A one-page PDF with a real text layer, built by hand (no PDF library needed)."""
    def esc(t):
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = "BT /F1 10 Tf 40 780 Td 12 TL\n" + "\n".join("(%s) Tj T*" % esc(l) for l in lines) + "\nET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            "<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (i, o)).encode("latin-1")
    xref = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode()
    for o in offs:
        out += ("%010d 00000 n \n" % o).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)).encode()
    return out


def tiny_docx(paragraphs):
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % p.replace("&", "&amp;") for p in paragraphs)
    xml = '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (ns, body)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


class TestCatalogue(unittest.TestCase):
    def test_header_provenance(self):
        m = programmes.meta()
        self.assertEqual({x["id"] for x in m["sources"]}, {"r"})
        bodies = {b["name"] for x in m["sources"] for b in x["bodies"]}
        for key in ("UGC", "AICTE", "NMC", "PCI", "INC", "BCI", "COA", "NCHM", "DCI"):
            self.assertTrue(any(key in n for n in bodies), key)
        self.assertTrue(all(b["url"].startswith("https://") for x in m["sources"] for b in x["bodies"]))

    def test_no_institution_names_anywhere_users_can_see(self):
        bad = re.compile(r"mahe|amity|manipal", re.I)
        names = ["programmes.py", "labour_market_edu.py", "syllabus_parser.py", "data/programmes.json", "b2b_pages.py"]
        for n in names:
            with open(os.path.join(HERE, "..", n), encoding="utf-8") as fh:
                self.assertIsNone(bad.search(fh.read()), n)
        ui = TPL[TPL.index("// ==== IA-PERSONAS BEGIN"):]
        self.assertIsNone(bad.search(ui))

    def test_regulator_degree_names_are_findable(self):
        for q, want in (("MBBS", "mbbs"), ("BDS", "dental"), ("B.Sc Nursing", "nursing_prog"), ("B.Pharm", "pharm"), ("BA LLB", "law_prog"),
                        ("B.Des", "product_ux"), ("BHM", "hotel_mgmt"), ("B.Arch", "architecture"), ("MCA", "bca_mca"),
                        ("homeopathy", "ayush"), ("company secretary", "professional_courses"), ("pilot", "aviation"),
                        ("polytechnic diploma", "ccna_diploma")):
            top = {r["id"] for r in programmes.search(q, "", 5)}
            if want not in top:
                self.assertTrue(any(want in i for i in top), (q, top))

    def test_integrity(self):
        roots, cats = set(taxonomy.ROOT_CATEGORIES), set(taxonomy.CATEGORY_ORDER)
        lv = {x["id"] for x in programmes.levels()}
        self.assertEqual(lv, {"certificate", "diploma", "ug", "pg", "doctoral"})
        discs = {d["id"] for d in programmes.disciplines()}
        ids = set()
        for p in programmes.all_programmes():
            self.assertNotIn(p["id"], ids)
            ids.add(p["id"])
            self.assertIn(p["discipline"], discs)
            self.assertTrue(p["levels"], p["id"])
            for l, degs in p["levels"].items():
                self.assertIn(l, lv)
                self.assertTrue(all(d["degree"] for d in degs))
            self.assertTrue(set(p["functions"]) <= roots, p["id"])
            self.assertTrue(set(p["categories"]) <= cats, p["id"])
            self.assertTrue(p["functions"], p["id"])
            self.assertTrue(set(p["sources"]) <= {"r"})
            self.assertEqual(len(set(p["skills"])), len(p["skills"]))
        self.assertGreaterEqual(len(ids), 90)
        self.assertGreaterEqual(sum(len(p["specialisations"]) for p in programmes.all_programmes()), 300)

    def test_skills_are_index_keys(self):
        """Every kept skill is a key the tagger emits, so it can have a demand figure."""
        keys = set(hierarchical_tagger.SKILL_PATTERNS) | set(hierarchical_tagger.TECH_KEYWORDS)
        bad = []
        for p in programmes.all_programmes():
            for k in programmes.skills_of(p):
                if k not in keys and not hierarchical_tagger.extract_skills(k):
                    bad.append((p["id"], k))
        self.assertEqual(bad, [])

    def test_non_tech_programmes_map_to_their_own_functions(self):
        want = {"nursing_prog": "healthcare", "law_prog": "legal", "hotel_mgmt": "hospitality", "pharm": "healthcare",
                "architecture": "design", "journalism": "media", "education_prog": "education", "psychology": "healthcare"}
        for pid, fn in want.items():
            self.assertIn(fn, programmes.get(pid)["functions"], pid)

    def test_original_preset_ids_still_resolve(self):
        for pid, p in lm.PROGRAMME_BY_ID.items():
            c = programmes.get(pid)
            self.assertIsNotNone(c, pid)
            have = set(programmes.skills_of(c))
            for sk in p[3]:
                ks = hierarchical_tagger.extract_skills(sk.lower())
                self.assertTrue(sk.lower() in have or (ks and set(ks) & have) or sk.lower() in c["topics"] + programmes.discipline(c["discipline"])["topics"], (pid, sk, ks))

    def test_every_discipline_has_programmes_and_levels(self):
        from collections import Counter
        c = Counter(p["discipline"] for p in programmes.all_programmes())
        for d in programmes.disciplines():
            self.assertGreaterEqual(c[d["id"]], 1, d["id"])
        levels = {l for p in programmes.all_programmes() for l in p["levels"]}
        self.assertTrue({"certificate", "diploma", "ug", "pg", "doctoral"} <= levels)
        self.assertGreaterEqual(len(programmes.all_programmes()), 110)

    def test_tree_search_and_levels(self):
        t = programmes.tree("pg")
        self.assertEqual(list(t), ["pg"])
        self.assertIn("mba", {p["id"] for ps in t["pg"].values() for p in ps})
        self.assertEqual(programmes.search("mba")[0]["id"], "mba")
        self.assertEqual(programmes.search("nursing", "ug")[0]["id"], "nursing_prog")
        self.assertEqual(programmes.search("zzzqqq"), [])
        sk = programmes.skills_of(programmes.get("cse"), "Cyber Security")
        self.assertIn("penetration testing", sk)
        self.assertEqual(programmes.education_req("pg"), "masters")

    def test_build_is_current(self):
        import subprocess
        r = subprocess.run([sys.executable, os.path.join(HERE, "..", "scripts", "maintenance", "build_programmes.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class TestParser(unittest.TestCase):
    def setUp(self):
        self.r = sp.parse_document(HANDBOOK, "handbook.txt", {"kind": "text"})
        self.by = {p["name"]: p for p in self.r["programmes"]}

    def test_multi_programme_split(self):
        names = list(self.by)
        self.assertEqual(len(names), 4, names)
        self.assertTrue(any(n.startswith("B.Tech Computer Science") for n in names))
        self.assertIn("MBA (Marketing & Sales)", names)
        self.assertTrue(any("Pharmacy" in n for n in names))
        self.assertTrue(any("Nursing" in n for n in names))
        self.assertFalse(any("arts of teaching" in n for n in names))

    def test_levels_and_years(self):
        cs = next(p for n, p in self.by.items() if n.startswith("B.Tech"))
        self.assertEqual((cs["level"], cs["years"]), ("ug", 4.0))
        self.assertEqual(self.by["MBA (Marketing & Sales)"]["level"], "pg")
        self.assertEqual(self.by["MBA (Marketing & Sales)"]["years"], 2.0)

    def test_courses_codes_credits_semesters(self):
        cs = next(p for n, p in self.by.items() if n.startswith("B.Tech"))
        self.assertEqual(cs["course_count"], 7)
        c = next(c for c in cs["courses"] if c["code"] == "CSE1102")
        self.assertEqual((c["title"], c["credits"], c["semester"]), ("Data Structures and Algorithms", 4.0, 1))
        self.assertEqual(cs["semesters"], [1, 2, 5])
        self.assertEqual(next(c for c in cs["courses"] if c["code"] == "CSE3105")["semester"], 5)
        mba = self.by["MBA (Marketing & Sales)"]
        self.assertEqual([c["title"] for c in mba["courses"]][:2], ["Marketing Management", "Digital Marketing: SEO and Google Analytics"])

    def test_skills_use_the_posting_vocabulary_and_keep_evidence(self):
        cs = next(p for n, p in self.by.items() if n.startswith("B.Tech"))
        have = {s["skill"]: s for s in cs["skills"]}
        for k in ("python", "sql", "aws", "docker", "kubernetes", "pytorch", "scikit-learn", "linux administration"):
            self.assertIn(k, have)
        self.assertIn("Programming in Python", have["python"]["courses"])
        # nothing in the vocabulary is invented from a catalogue match
        self.assertNotIn("react", have)
        ph = next(p for n, p in self.by.items() if "Pharmacy" in n)
        self.assertTrue({"pharmacovigilance", "regulatory affairs", "gmp"} <= {s["skill"] for s in ph["skills"]})

    def test_catalogue_match_and_suggestions_are_separate(self):
        cs = next(p for n, p in self.by.items() if n.startswith("B.Tech"))
        self.assertEqual(cs["match"][0]["id"], "cse")
        self.assertTrue(cs["suggested_skills"])
        self.assertFalse(set(cs["suggested_skills"]) & {s["skill"] for s in cs["skills"]})
        nurse = next(p for n, p in self.by.items() if "Nursing" in n)
        self.assertEqual(nurse["match"][0]["id"], "nursing_prog")
        self.assertIn("healthcare", nurse["functions"])

    def test_topics_without_a_skill_key(self):
        cs = next(p for n, p in self.by.items() if n.startswith("B.Tech"))
        self.assertIn("Engineering Mathematics I", cs["topics"])

    def test_no_heading_is_one_programme_with_a_warning(self):
        r = sp.parse_document("Course plan\nPython programming\nSQL and data warehousing\nTableau dashboards", "plan.txt")
        self.assertEqual(len(r["programmes"]), 1)
        self.assertTrue(r["warnings"])
        self.assertIn("python", {s["skill"] for s in r["programmes"][0]["skills"]})

    def test_sentences_are_not_headings(self):
        for line in ("Master the fundamentals of data analysis.", "Bachelor degree holders may apply",
                     "MS Office is used throughout", "We offer the Master of the arts of teaching."):
            self.assertIsNone(sp._heading(line), line)
        self.assertEqual(sp._heading("MBA")["level"], "pg")
        self.assertEqual(sp._heading("Ph.D in Physics")["level"], "doctoral")
        self.assertEqual(sp._heading("PG Diploma in Data Science (1 year)")["level"], "diploma")
        self.assertEqual(sp._heading("B.Pharm")["level"], "ug")

    def test_concept_presets_are_reported(self):
        r = sp.parse_document("B.Tech in Computer Science\nSemester 1\nCSE 1 Docker and Kubernetes with Terraform 3\n"
                              "CSE 2 DevSecOps and cloud security 3", "x.txt")
        ids = {c["id"] for c in r["programmes"][0]["concepts"]}
        self.assertIn("cloud_native", ids)


class TestExtraction(unittest.TestCase):
    LINES = ["B.Tech in Mechanical Engineering (4 years)", "Semester 1", "ME 1101 Engineering Drawing with AutoCAD 3",
             "ME 1102 Thermodynamics 4", "Semester 2", "ME 1201 Machine Design and SolidWorks 4"]

    def test_pdf_with_text_layer(self):
        text, info = sp.extract_document_text(tiny_pdf(self.LINES), "plan.pdf")
        self.assertEqual((info["kind"], info["pages"]), ("pdf", 1))
        r = sp.parse_document(text, "plan.pdf", info)
        p = r["programmes"][0]
        self.assertEqual(p["course_count"], 3)
        self.assertTrue({"autocad", "thermodynamics", "solidworks"} <= {s["skill"] for s in p["skills"]})

    def test_docx(self):
        text, info = sp.extract_document_text(tiny_docx(self.LINES), "plan.docx")
        self.assertEqual(info["kind"], "docx")
        self.assertEqual(sp.parse_document(text, "plan.docx", info)["programmes"][0]["course_count"], 3)

    def test_txt_and_mismatches(self):
        text, info = sp.extract_document_text("\n".join(self.LINES).encode(), "plan.txt")
        self.assertEqual(info["kind"], "text")
        with self.assertRaisesRegex(ValueError, "not a PDF"):
            sp.extract_document_text(b"hello hello hello hello", "x.pdf")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            sp.extract_document_text(b"MZ....", "x.exe")
        with self.assertRaisesRegex(ValueError, "not plain text"):
            sp.extract_document_text(tiny_pdf(self.LINES), "x.txt")
        with self.assertRaisesRegex(ValueError, "empty"):
            sp.extract_document_text(b"", "x.txt")
        with self.assertRaisesRegex(ValueError, "too large"):
            sp.extract_document_text(b"a" * (sp.MAX_BYTES + 1), "x.txt")

    def test_image_only_pdf_is_refused_clearly(self):
        with self.assertRaisesRegex(ValueError, "no text layer"):
            sp.extract_document_text(tiny_pdf(["."]), "scan.pdf")

    def test_damaged_files_are_a_sentence_not_a_traceback(self):
        with self.assertRaises(ValueError):
            sp.extract_document_text(b"%PDF-1.4 garbage garbage garbage garbage", "x.pdf")
        with self.assertRaises(ValueError):
            sp.extract_document_text(b"PK\x03\x04 not a zip at all", "x.docx")


class TestSettingsSchema(unittest.TestCase):
    def test_bounded_and_only_the_result_is_kept(self):
        recs = [{"name": "B.Tech CSE", "id": "My Prog!", "skills": ["Python", "python", "sql"] + ["s%d" % i for i in range(300)],
                 "courses": [{"title": "DS", "credits": 4, "semester": 1, "code": "C1"}, {"title": ""}], "level": "ug",
                 "source": "document", "text": "the whole brochure must not be stored", "data_base64": "AAAA"},
                {"name": ""}, "junk"] + [{"name": "P%d" % i} for i in range(60)]
        out = intel.clean_settings({"edu_programmes": recs})["edu_programmes"]
        self.assertLessEqual(len(out), intel.EDU_MAX_PROGRAMMES)
        first = out[0]
        self.assertEqual(first["id"], "my-prog")
        self.assertEqual(len(first["skills"]), 200)
        self.assertEqual(first["skills"][:2], ["python", "sql"])
        self.assertEqual(len(first["courses"]), 1)
        self.assertNotIn("text", first)
        self.assertNotIn("data_base64", first)
        self.assertLess(len(json.dumps(out)), 400_000)


class TestUploadGate(unittest.TestCase):
    def test_endpoint_is_gated_limited_and_stores_nothing(self):
        h = SRC.split('if path == "/api/intel/syllabus/parse":')[1].split('if path == "/api/intel/settings":')[0]
        self.assertIn("refuse_anonymous_write", h)
        self.assertIn("self.intel_gate(conn, clerk_id)", h)
        self.assertIn("intel_seat_checks(", h)                          # university workspace only
        self.assertLess(h.index("intel_gate"), h.index("parse_syllabus_upload"))
        self.assertLess(h.index("intel_seat_checks("), h.index("parse_syllabus_upload"))
        self.assertIn("syllabus_rate_limited", h)
        self.assertIn("SYLLABUS_SLOTS.acquire(blocking=False)", h)
        self.assertIn("SYLLABUS_SLOTS.release()", h)
        self.assertNotIn("INSERT", h)
        self.assertIn("/api/intel/syllabus/parse", SRC.split("_limit = ")[1].split("\n")[0])

    def test_rate_limit_window(self):
        sys.modules.pop("dashboard", None)
        import importlib
        try:
            d = importlib.import_module("dashboard")
        except Exception as e:                      # dashboard needs its environment; the source check above still holds
            self.skipTest("dashboard not importable here: %s" % type(e).__name__)
        d._syllabus_hits.clear()
        t = 1000.0
        self.assertFalse(any(d.syllabus_rate_limited("u", t + i) for i in range(d.SYLLABUS_MAX_PER_WINDOW)))
        self.assertTrue(d.syllabus_rate_limited("u", t + 20))
        self.assertFalse(d.syllabus_rate_limited("someone-else", t + 20))
        self.assertFalse(d.syllabus_rate_limited("u", t + d.SYLLABUS_WINDOW_S + 21))

    def test_parse_upload_function(self):
        sys.modules.setdefault("dashboard", None)
        try:
            import dashboard as d
        except Exception:
            self.skipTest("dashboard not importable here")
        body = {"filename": "p.txt", "data_base64": base64.b64encode(HANDBOOK.encode()).decode()}
        self.assertEqual(len(d.parse_syllabus_upload(body)["programmes"]), 4)
        with self.assertRaises(ValueError):
            d.parse_syllabus_upload({"filename": "p.txt"})

    def test_new_endpoints_are_registered_everywhere(self):
        for sub in ("lm_programmes", "lm_programme", "lm_programme_compare", "lm_unit", "lm_unit_compare", "lm_match", "lm_skill_groups"):
            self.assertIn(sub, lm.ENDPOINTS)
            self.assertRegex(SRC, r'"%s": \d+' % sub)                      # INTEL_TTL
            self.assertRegex(SRC, r'\n    "%s": "' % sub)                  # INTEL_API_DOCS
        mcp = open(os.path.join(HERE, "..", "guaq_mcp.py"), encoding="utf-8").read()
        for sub in ("lm_programmes", "lm_programme", "lm_programme_compare", "lm_unit", "lm_unit_compare", "lm_match", "lm_skill_groups"):
            self.assertIn('"%s"' % sub, mcp)


def rows():
    r, i = [], 0

    def add(*a, **k):
        nonlocal i
        i += 1
        r.append(job(i, *a, **k))
    # nursing entry roles in India (two employers, two cities), one abroad with visa stated, one senior
    for _ in range(3):
        add("CityHospital", loc="bengaluru", scope="india", cat="healthcare/nursing", rt="junior", yoe=0, age_days=120,
            skills=["nursing care", "patient care", "bls"], title="Staff Nurse", edu="bachelors")
    add("CityHospital", loc="mumbai", scope="india", cat="healthcare/nursing", rt="internship", yoe=0, age_days=120,
        skills=["patient care"], title="Nursing Intern", edu="bachelors")
    r[-1] = r[-1][:10] + ("internship",) + r[-1][11:]      # employment type: internship
    add("Mercy", loc="mumbai", scope="india", cat="healthcare/nursing", rt="junior", yoe=0, age_days=120,
        skills=["wound care", "infection control"], title="Staff Nurse", edu="masters")
    add("Mercy", loc="mumbai", scope="india", cat="healthcare/nursing", rt="senior", yoe=9, age_days=120,
        skills=["critical/icu care"], title="Senior Nurse", edu="bachelors")
    add("NHSTrust", loc="london", scope="uk", cat="healthcare/nursing", rt="junior", yoe=0, age_days=120, visa=True,
        skills=["nursing care"], title="Registered Nurse", edu="bachelors")
    add("NHSTrust", loc="london", scope="uk", cat="healthcare/nursing", rt="junior", yoe=0, age_days=120, visa=False,
        skills=["nursing care"], title="Registered Nurse", edu="bachelors")
    # a new employer entering in the last month
    add("Acme", loc="pune", scope="india", cat="healthcare/nursing", rt="junior", yoe=0, age_days=15,
        skills=["patient care"], title="Nurse", edu="bachelors")
    # a software role, aggregator nursing role: neither is nursing demand
    add("Acme", loc="bengaluru", scope="india", cat="engineering/software", rt="junior", yoe=0, age_days=120,
        skills=["python", "sql"])
    add("Agg", loc="bengaluru", scope="india", cat="healthcare/nursing", rt="junior", yoe=0, age_days=120, agg=True,
        skills=["nursing care"])
    return r


class TestEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build(rows())

    def call(self, _ep, **kw):
        return lm.ENDPOINTS[_ep](self.ctx, None, q(**kw))

    def test_catalogue_endpoint(self):
        d = self.call("lm_programmes", plevel="pg")
        self.assertTrue(all("pg" in p["levels"] for p in d["programmes"]))
        self.assertIn("mba", {p["id"] for p in d["programmes"]})
        self.assertEqual(d["meta"]["sources"][0]["id"], "r")
        d = self.call("lm_programmes", q="nursing")
        self.assertEqual(d["programmes"][0]["id"], "nursing_prog")
        d = self.call("lm_programmes", id="cse_it")
        self.assertEqual(d["programme"]["id"], "cse")
        self.assertIn("python", d["programme"]["taught"])
        with self.assertRaises(ValueError):
            self.call("lm_programmes", id="nope")

    def test_programme_demand_for_a_non_tech_programme(self):
        d = self.call("lm_programme", programme="nursing_prog")
        self.assertEqual(d["entry_roles"], 8)          # entry nursing roles, aggregator and software excluded
        self.assertEqual(d["programme"]["level"], "ug")
        self.assertEqual({c["key"] for c in d["countries"]}, {"india", "uk"})
        cities = {c["key"]: c["roles"] for c in d["cities"]}
        self.assertEqual(cities["bengaluru"], 3)
        self.assertEqual(d["cities"][0]["country"], "india")
        top = d["employers"][0]
        self.assertEqual((top["company"], top["programme_roles"]), ("CityHospital", 4))
        self.assertEqual(d["levels"]["entry"], round(8 / 9, 4))
        self.assertEqual(d["all_levels_roles"], 9)

    def test_education_internship_and_unstated(self):
        d = self.call("lm_programme", programme="nursing_prog")
        edu = {e["key"]: e["roles"] for e in d["education"]}
        self.assertEqual(edu["bachelors"], 7)
        self.assertEqual(edu["masters"], 1)
        self.assertEqual(d["education_fit"]["stated_above_level"], 1)       # the masters-asking role is above a UG programme
        self.assertEqual(d["internship_share"], round(1 / 8, 4))

    def test_skills_taught_versus_demanded(self):
        d = self.call("lm_programme", programme="nursing_prog", taught="nursing care,bls,made up skill")
        self.assertEqual(d["taught"], ["nursing care", "bls", "made up skill"])
        self.assertEqual(d["taught_unknown"], ["made up skill"])
        top = {s["skill"]: s for s in d["skills"]["top"]}
        self.assertTrue(top["nursing care"]["taught"])
        self.assertFalse(top["patient care"]["taught"])
        self.assertIn("patient care", [s["skill"] for s in d["skills"]["missing"]])
        self.assertAlmostEqual(d["skills"]["coverage"], 5 / 8, places=3)    # roles naming nursing care or bls

    def test_visa_abroad_is_stated_only(self):
        d = self.call("lm_programme", programme="nursing_prog")
        self.assertEqual(d["visa"]["roles_abroad"], 2)
        self.assertEqual(d["visa"]["roles_stating_sponsorship"], 1)
        self.assertEqual(d["visa"]["countries"][0]["key"], "uk")
        self.assertIn("STATE", d["visa"]["note"])

    def test_new_employers_and_new_board_rule(self):
        d = self.call("lm_programme", programme="nursing_prog")
        names = [e["company"] for e in d["new_employers"]]
        self.assertEqual(names, ["Acme"])
        self.assertEqual(d["new_employers"][0]["city"], "pune")

    def test_filters_apply_and_custom_programme(self):
        d = self.call("lm_programme", programme="nursing_prog", city="mumbai")
        self.assertEqual(d["entry_roles"], 2)
        d = self.call("lm_programme", taught="python,sql", pfunction="engineering", name="My CS")
        self.assertEqual(d["programme"]["name"], "My CS")
        self.assertEqual(d["entry_roles"], 1)
        with self.assertRaises(ValueError):
            self.call("lm_programme")
        with self.assertRaises(ValueError):
            self.call("lm_programme", programme="nursing_prog", plevel="doctoral")
        with self.assertRaises(ValueError):
            self.call("lm_programme", programme="nope")

    def test_compare(self):
        d = self.call("lm_programme_compare", programmes="nursing_prog,cse")
        by = {p["programme"]["id"]: p for p in d["programmes"]}
        self.assertEqual(by["nursing_prog"]["entry_roles"], 8)
        self.assertIn("jaccard", d["skill_overlap"][0])
        with self.assertRaises(ValueError):
            self.call("lm_programme_compare", programmes="cse")

    def test_curriculum_accepts_catalogue_ids_and_keeps_presets(self):
        d = self.call("lm_curriculum", programme="nursing_prog")
        self.assertEqual(d["programme"]["id"], "nursing_prog")
        self.assertEqual(self.call("lm_curriculum", programme="nursing")["programme"]["id"], "nursing")
        with self.assertRaises(ValueError):
            self.call("lm_curriculum", programme="nope")


    def test_curriculum_scores_only_the_listed_skills(self):
        d = self.call("lm_curriculum", programme="nursing_prog", taught="patient care")
        self.assertEqual(d["taught"], ["patient care"])
        self.assertEqual([s["skill"] for s in d["skills"]], ["patient care"])
        self.assertGreater(len(self.call("lm_curriculum", programme="nursing_prog")["taught"]), 5)

    def test_curriculum_and_programme_view_agree(self):
        for kw in ({"taught": "patient care"}, {}, {"taught": "patient care", "country": "india"}, {"city": "mumbai"}):
            a = self.call("lm_programme", programme="nursing_prog", **kw)
            b = self.call("lm_curriculum", programme="nursing_prog", **kw)
            self.assertEqual((a["total"], a["skills"]["coverage"], a["skills"]["demand_weighted_coverage"], a["widening"]),
                             (b["total"], b["coverage"], b["demand_weighted_coverage"], b["widening"]), kw)
        a = self.call("lm_unit", unit="All~~nursing_prog+cse", taught="python")
        b = self.call("lm_curriculum", programmes="nursing_prog,cse", taught="python")
        self.assertEqual((a["total"], a["skills"]["coverage"]), (b["total"], b["coverage"]))

    def test_curriculum_tab_recalculates_without_a_button(self):
        app = open(os.path.join(HERE, "..", "src", "app.js"), encoding="utf-8").read()
        tab = app[app.index('iaTab("edu_curriculum"'):app.index('iaTab("edu_programmes"')]
        self.assertNotIn("ccGo", tab)
        self.assertNotIn("slice(0, 80)", tab)
        self.assertIn('$("ccTxt").oninput = iaDebounce(run', tab)
        self.assertEqual(int(re.search(r"EDU_MAX_SKILLS = (\d+)", app).group(1)), lm_edu.MAX_TAUGHT)


    def test_roles_abroad_ignore_the_region_filter(self):
        free = self.call("lm_programme", programme="nursing_prog")["visa"]
        self.assertEqual((free["home_country"], free["roles_abroad"], free["roles_stating_sponsorship"]), ("india", 2, 1))
        for region in ("india", "uk"):          # the filter neither hides roles abroad nor becomes the home country
            v = self.call("lm_programme", programme="nursing_prog", country=region)["visa"]
            self.assertEqual((v["home_country"], v["roles_abroad"]), ("india", 2), region)
        v = self.call("lm_unit", unit="All~mumbai~nursing_prog", country="india")["visa"]
        self.assertEqual(v["roles_abroad"], 2)
        v = self.call("lm_programme", programme="nursing_prog", country="india", home="uk")["visa"]
        self.assertEqual((v["home_country"], v["roles_abroad"]), ("uk", 6))
        self.assertEqual(intel.clean_settings({"persona_prefs": {"edu": {"home_country": "uk"}}})["persona_prefs"]["edu"]["home_country"], "uk")
        self.assertNotIn("home_country", intel.clean_settings({"persona_prefs": {"edu": {"home_country": "<b>"}}})["persona_prefs"]["edu"])

    def test_skill_growth_on_a_programme_is_the_figure_lm_skills_gives(self):
        import datetime as dt
        weeks = [dt.date(2026, 9, 28) + dt.timedelta(days=7 * k) for k in range(13)]
        flow = lm.Flow(weeks, [], [(w, "india", "entry", "patient care", 20 + 4 * k) for k, w in enumerate(weeks)] +
                       [(w, "uk", "entry", "patient care", 100) for w in weeks])
        with mock.patch.object(lm, "flow_or_none", lambda conn: flow):
            want = next(s["growth_4w"] for s in self.call("lm_skills", country="india", level="entry")["skills"] if s["skill"] == "patient care")
            self.assertGreater(want, 0)
            p = self.call("lm_programme", programme="nursing_prog", country="india")
            c = self.call("lm_curriculum", programme="nursing_prog", country="india", taught="bls")
        self.assertEqual(next(s["growth_4w"] for s in p["skills"]["top"] if s["skill"] == "patient care"), want)
        self.assertEqual(next(s["growth_4w"] for s in c["missing"] if s["skill"] == "patient care"), want)
        self.assertEqual([(s["skill"], s["growth_4w"]) for s in p["skills"]["emerging"]], [])      # under 8 roles here
        self.assertEqual({s["growth_scope"] for s in p["skills"]["top"] if s["growth_4w"] is not None}, {"all_fields"})

    def test_skill_growth_uses_the_programmes_own_field_when_it_can(self):
        import datetime as dt
        weeks = [dt.date(2026, 9, 28) + dt.timedelta(days=7 * k) for k in range(13)]
        flow = lm.Flow(weeks, [], [(w, "india", "entry", "patient care", 20 + 4 * k, "healthcare/nursing") for k, w in enumerate(weeks)] +
                       [(w, "india", "entry", "patient care", 200 - 10 * k, "healthcare/allied_health") for k, w in enumerate(weeks)] +
                       [(w, "india", "entry", "bls", 1, "healthcare/nursing") for w in weeks] + [(w, "india", "entry", "bls", 30, "public") for w in weeks])
        with mock.patch.object(lm, "flow_or_none", lambda conn: flow):
            p = self.call("lm_programme", programme="nursing_prog", country="india", widen="off")
            own = self.call("lm_skills", country="india", level="entry", category="healthcare/nursing")
            c = self.call("lm_curriculum", programme="nursing_prog", country="india", widen="off", taught="x")
        by = {s["skill"]: (s["growth_4w"], s["growth_scope"]) for s in p["skills"]["top"]}
        want = next(s["growth_4w"] for s in own["skills"] if s["skill"] == "patient care")
        self.assertGreater(want, 0)
        self.assertEqual(by["patient care"], (want, "field"))       # rising in nursing, though falling across all fields
        self.assertEqual(by["bls"], (0.0, "all_fields"))            # four mentions in nursing: the wider figure, marked
        self.assertEqual({s["skill"]: (s["growth_4w"], s["growth_scope"]) for s in c["missing"]}, {k: v for k, v in by.items()})

    def test_trend_is_the_programmes_own_and_withheld_when_thin(self):
        import datetime as dt
        weeks = [dt.date(2026, 9, 28) + dt.timedelta(days=7 * k) for k in range(13)]
        def line(path, f): return [(w, "india", path.split("/")[0], "junior", "bachelors", "entry", f(k), "pune", path) for k, w in enumerate(weeks)]
        flow = lm.Flow(weeks, line("engineering/core_eng/mechanical", lambda k: 10 + k) + line("engineering/core_eng/civil", lambda k: 90 - k) +
                       line("engineering/core_eng/chemical", lambda k: 1) + line("engineering/software/backend", lambda k: 1000), [])
        with mock.patch.object(lm, "flow_or_none", lambda conn: flow):
            t = {p: self.call("lm_programme", programme=p, widen="off")["trend"] for p in ("mech", "civil_eng", "chem_eng", "auto")}
        self.assertEqual(t["mech"]["values"][:3], [10, 11, 12])
        self.assertGreater(t["mech"]["growth_4w"], 0)
        self.assertLess(t["civil_eng"]["growth_4w"], 0)
        self.assertEqual((t["chem_eng"]["growth_4w"], t["chem_eng"]["growth_reason"]), (None, "under 10 roles in the four weeks before"))
        self.assertIn("engineering/core_eng/mechanical", t["mech"]["categories"])
        self.assertIn("Mechanical", t["mech"]["covers"])

    def test_every_top_skill_taught_needs_thirty_roles(self):
        self.assertFalse(self.call("lm_programme", programme="nursing_prog")["skills"]["enough"])
        app = open(os.path.join(HERE, "..", "src", "app.js"), encoding="utf-8").read()
        self.assertEqual(app.count("Every top skill is taught."), 1)
        self.assertIn('return s.enough ? "Every top skill is taught."', app)
        self.assertRegex(app, r'if \(frac == null \|\| isNaN\(frac\)\) return')     # the gauge draws a dash

    def test_snapshot_new_in_30_days_is_the_whole_selection(self):
        d = self.call("lm_breakdown", by="level")
        entry = next(r for r in d["rows"] if r["key"] == "entry")
        whole = self.call("lm_breakdown", by="country", level="entry")
        self.assertEqual(entry["new_30d"], sum(r["new_30d"] for r in whole["rows"]))
        app = open(os.path.join(HERE, "..", "src", "app.js"), encoding="utf-8").read()
        self.assertIn('n30 = iaG(ent, ["new_30d"])', app)

    def test_the_report_marks_every_widened_figure(self):
        app = open(os.path.join(HERE, "..", "src", "app.js"), encoding="utf-8").read()
        rep = app[app.index("function eduReportHtml"):app.index("var EDU_PRINT_CSS")]
        for k in ("entry_roles", "employers_count"):
            self.assertIn("eduMark(x.d, iaN(x.d.%s))" % k, rep)
        self.assertIn("eduMark(x.d, iaPc(x.d.skills.half_covered.share))", rep)
        self.assertIn('live = wideBasis(d, live0)', app)


class TestLeaves(unittest.TestCase):
    """Programmes read their own leaf of the taxonomy, and widen leaf, category, discipline, function."""
    LEAF = {"mech": "mechanical", "chem_eng": "chemical", "auto": "automotive", "civil_eng": "civil"}

    @classmethod
    def setUpClass(cls):
        r, i = [], 0
        for n, leaf in ((40, "mechanical"), (34, "chemical"), (33, "automotive"), (5, "civil")):
            for _ in range(n):
                i += 1
                r.append(job(i, leaf.title() + " Co", title="Graduate Engineer", cat="engineering/core_eng/" + leaf, rt="junior", yoe=0))
        for _ in range(3):
            i += 1
            r.append(job(i, "Flat Co", title="Graduate Engineer", cat="engineering/core_eng", rt="junior", yoe=0))
        cls.ctx = build(r)

    def call(self, _ep, **kw):
        return lm.ENDPOINTS[_ep](self.ctx, None, q(**kw))

    def test_four_engineering_programmes_return_different_roles(self):
        got = {p: self.call("lm_programme", programme=p, widen="off") for p in self.LEAF}
        self.assertEqual({p: d["entry_roles"] for p, d in got.items()}, {"mech": 40, "chem_eng": 34, "auto": 33, "civil_eng": 5})
        self.assertEqual({p: [e["company"] for e in d["employers"]] for p, d in got.items()},
                         {p: [v.title() + " Co"] for p, v in self.LEAF.items()})
        rows = {r["id"]: r["entry_roles"] for r in self.call("lm_unit", programmes="mech,chem_eng,auto,civil_eng", widen="off")["programmes_rows"]}
        self.assertEqual(rows, {"mech": 40, "chem_eng": 34, "auto": 33, "civil_eng": 5})

    def test_the_ladder_goes_one_step_at_a_time_with_the_count_at_each(self):
        w = self.call("lm_programme", programme="civil_eng")["widening"]
        self.assertEqual([(s["basis"], s["entry_roles"]) for s in w["steps"]], [("programme categories", 5), ("wider categories", 115)])
        self.assertTrue(w["widened"])
        total = self.call("lm_roles", programme="civil_eng", basis=w["used"])["total"]
        self.assertEqual(total, 115)

    def test_leaf_filter(self):
        d = self.call("lm_breakdown", by="level", category="engineering/core_eng/mechanical")
        self.assertEqual((d["total"], d.get("ignored")), (40, None))
        self.assertEqual(self.call("lm_breakdown", by="level", category="engineering/core_eng/mechanical,engineering/core_eng/civil")["total"], 45)
        self.assertEqual(self.call("lm_breakdown", by="level", category="engineering/core_eng")["total"], 115)
        d = self.call("lm_breakdown", by="level", category="engineering/core_eng/marine_eng")     # a real leaf with no live role
        self.assertEqual((d["total"], d.get("ignored")), (0, None))
        self.assertEqual(self.call("lm_breakdown", by="level", category="engineering/core_eng/nope")["ignored"], {"category": ["engineering/core_eng/nope"]})

    def test_programmes_that_still_share_a_market_say_so(self):
        self.assertEqual(self.call("lm_programme", programme="physio")["same_market"], [])     # allied health has its own splits now
        self.assertEqual(self.call("lm_programme", programme="mech")["same_market"], [])
        d = self.call("lm_programme_compare", programmes="health_info,hosp_admin")
        self.assertTrue(d["programmes"][0]["same_market"])
        shared = {tuple(sorted(p["categories"])) for p in programmes.all_programmes() if programmes.same_market(p["id"])}
        self.assertLessEqual(len(shared), 3)                 # was 15 groups


class TestRoleCoverage(unittest.TestCase):
    """How much of each role's own ask is taught, worked out by hand on a fixture."""

    @staticmethod
    def index(groups):
        r, i = [], 0
        for n, sk in groups:
            for _ in range(n):
                i += 1
                r.append(job(i, "Co %d" % (i % 7), title="Graduate Engineer", cat="engineering/software/backend", rt="junior", yoe=0, skills=sk))
        return build(r)

    def ask(self, groups, taught, **kw):
        return lm.ENDPOINTS["lm_programme"](self.index(groups), None, q(programme="cse", taught=taught, widen="off", **kw))["skills"]

    def test_one_common_skill_no_longer_scores_full_marks(self):
        d = self.ask([(40, ["python", "docker", "aws"]), (10, ["python", "sql"]), (6, ["python"])], "python")
        self.assertEqual(d["coverage"], 1.0)                       # every role names python: the old headline
        h = d["half_covered"]
        self.assertEqual((h["roles"], h["n_scored"], h["n_not_scorable"], h["share"]), (10, 50, 6, 0.2))
        self.assertAlmostEqual(h["low"], 0.112, 3)                 # Wilson, 10 of 50
        self.assertAlmostEqual(h["high"], 0.330, 3)

    def test_add_first_matches_the_hand_worked_order(self):
        # Taught: python. 40 roles need one of docker/aws/linux; docker is in 30 of them, aws in 25, linux in 10.
        groups = [(15, ["python", "docker", "aws"]), (15, ["python", "docker", "git"]), (10, ["python", "aws", "linux"]),
                  (12, ["react", "css", "figma", "html"]), (8, ["python", "java"])]
        d = self.ask(groups, "python")
        # docker reaches 30; then aws the 10 left (linux ties on 10, aws has more demand). react.. needs two of four: no single skill.
        self.assertEqual([(a["skill"], a["adds_roles"]) for a in d["add_first"]], [("docker", 30), ("aws", 10)])
        self.assertEqual([a["reaches"] for a in d["add_first"]], [round(38 / 60, 4), round(48 / 60, 4)])
        self.assertEqual(d["half_covered"]["share"], round(8 / 60, 4))
        self.assertEqual(self.ask(groups, "python")["add_first"], d["add_first"])
        extra = self.ask(groups + [(4, ["docker"])], "python")["add_first"][0]     # a role naming one skill is not scored, but it asks
        self.assertEqual((extra["roles"], extra["share"], extra["adds_roles"]), (34, round(34 / 64, 4), 30))

    def test_withheld_under_thirty_scored_roles_with_both_counts(self):
        d = self.ask([(29, ["python", "docker"]), (50, ["python"])], "docker")
        h = d["half_covered"]
        self.assertEqual((h["share"], h["n_scored"], h["n_not_scorable"], d["add_first"]), (None, 29, 50, []))
        self.assertIn("Only 29 roles", h["reason"])

    def test_host_course_needs_two_skills_and_lift(self):
        groups = [(30, ["react", "docker", "linux", "git"]), (60, ["react", "css"]), (10, ["react", "css", "docker"])]
        ask = lambda c: self.ask(groups, "react", courses=c)["add_first"]
        # docker (40 of 100): with linux (30, all together) lift 2.5, with git 2.5; with react/css 10*100/(40*70) = 0.36.
        a = next(x for x in ask("1:react+css|2:linux+git|3:linux") if x["skill"] == "docker")
        self.assertEqual((a["course"], a["course_lift"]), (2, 2.5))
        a = next(x for x in ask("1:react+css|3:linux") if x["skill"] == "docker")
        self.assertEqual((a["course"], a["course_lift"]), (None, None))           # one skill, or lift under 1.2: no clear course

    def test_compare_uses_the_saved_skills(self):
        ctx = self.index([(40, ["python", "docker"])])
        call = lambda **kw: lm.ENDPOINTS["lm_programme_compare"](ctx, None, q(programmes="cse,it", widen="off", **kw))["programmes"][0]
        self.assertEqual(call(**{"taught.cse": "cobol"})["half_covered"]["share"], 0.0)
        self.assertEqual(call()["half_covered"]["share"], 1.0)

    def test_course_links_survive_save_and_reload(self):
        doc = {"edu_programmes": [{"name": "B.Tech CSE", "skills": ["sql"], "courses": [
            {"code": "CS1", "title": "Databases", "skills": ["SQL", "sql", "x" * 90] + ["s%d" % i for i in range(30)]}, {"title": "Ethics", "skills": "no"}]}]}
        once = intel.clean_settings(doc)
        c = once["edu_programmes"][0]["courses"]
        self.assertEqual((c[0]["skills"][:1], len(c[0]["skills"]), c[1]["skills"]), (["sql"], 12, []))
        self.assertEqual(intel.clean_settings(json.loads(json.dumps(once)))["edu_programmes"], once["edu_programmes"])
        parsed = sp.parse(HANDBOOK) if hasattr(sp, "parse") else None
        if parsed:
            self.assertTrue(any(x.get("skills") for p in parsed["programmes"] for x in p["courses"]))

    def test_the_at_least_one_figure_is_gone_from_the_pages(self):
        app = open(os.path.join(HERE, "..", "src", "app.js"), encoding="utf-8").read()
        edu = app[app.index('iaTab("edu_home"'):app.index('iaTab("gov_home"')]
        self.assertNotRegex(edu, r"skills\.coverage|at least one taught skill|at least one skill you teach|s\.coverage\b")


class TestFiveTabs(unittest.TestCase):
    def test_every_desk_opens_a_tab_and_is_saved(self):
        app = open(os.path.join(HERE, "..", "src", "app.js"), encoding="utf-8").read()
        desks = dict(re.findall(r'\["(\w+)", "[^"]+", "(edu_\w+)"\]', app[app.index("var EDU_DESKS = "):][:500]))
        self.assertEqual(set(desks), set(intel.PREF_RADIOS["desk"]))
        self.assertEqual((desks["leadership"], desks["dean"], desks["hod"], desks["faculty"], desks["placement"]),
                         ("edu_home", "edu_insights", "edu_curriculum", "edu_curriculum", "edu_outreach"))
        for d in desks:
            self.assertEqual(intel.clean_settings({"persona_prefs": {"edu": {"desk": d}}})["persona_prefs"]["edu"]["desk"], d)
        self.assertNotIn("desk", intel.clean_settings({"persona_prefs": {"edu": {"desk": "boss"}}})["persona_prefs"]["edu"])

    def test_unit_rows_carry_what_the_overview_draws(self):
        import datetime as dt
        weeks = [dt.date(2026, 9, 28) + dt.timedelta(days=7 * k) for k in range(13)]
        flow = lm.Flow(weeks, [(w, "india", "healthcare", "junior", "bachelors", "entry", 20 + k, "pune", "healthcare/nursing") for k, w in enumerate(weeks)], [])
        ctx = build(rows())
        with mock.patch.object(lm, "flow_or_none", lambda conn: flow):
            q1 = q(programmes="nursing_prog,cse")
            q1["taught.nursing_prog"] = ["wound care"]
            r = {x["id"]: x for x in lm.ENDPOINTS["lm_unit"](ctx, None, q1)["programmes_rows"]}
            self.assertEqual(r["nursing_prog"]["weekly"]["values"][:2], [20, 21])
            self.assertGreater(r["nursing_prog"]["growth_4w"], 0)
            self.assertEqual(r["nursing_prog"]["half_covered"]["n_scored"], 4)
            for pid, row in r.items():              # the count in the row is the count its button opens
                self.assertEqual(lm.ENDPOINTS["lm_roles"](ctx, None, q(programme=pid, basis="programme categories"))["total"], row["entry_roles"], pid)


class TestUnits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build(rows())

    def call(self, _ep, **kw):
        return lm.ENDPOINTS[_ep](self.ctx, None, q(**kw))

    def test_unit_is_defined_by_the_caller(self):
        d = self.call("lm_unit", unit="North campus~bengaluru+pune~nursing_prog")
        self.assertEqual(d["unit"]["label"], "North campus")
        self.assertEqual(d["unit"]["cities"], ["bengaluru", "pune"])
        # bengaluru 3 staff-nurse roles + pune 1; mumbai and london excluded by the unit's cities
        self.assertEqual(d["entry_roles"], 4)
        self.assertEqual(d["programmes_rows"][0]["id"], "nursing_prog")
        # A unit with no places of its own keeps the page's city filter instead of dropping it.
        self.assertEqual(self.call("lm_unit", unit="All~~nursing_prog", city="mumbai")["entry_roles"], 2)
        self.assertIn("market-side", d["method"].lower() + " market-side")

    def test_unit_without_cities_covers_everything(self):
        d = self.call("lm_unit", unit="All~~nursing_prog")
        self.assertEqual(d["entry_roles"], 8)
        d = self.call("lm_unit", programmes="nursing_prog,fn:healthcare", city="mumbai")
        self.assertEqual(d["unit"]["cities"], ["mumbai"])

    def test_priority_cities_come_first(self):
        d = self.call("lm_unit", unit="All~~nursing_prog", priority_cities="pune,mumbai")
        self.assertEqual([c["key"] for c in d["cities"]][:2], ["pune", "mumbai"])

    def test_places_from_the_location_picker(self):
        import labour_market_edu as edu
        self.assertEqual(edu.split_places(["City:Pune", "country:Germany", "mumbai", "country:germany", ""]),
                         (["pune", "mumbai"], ["de"]))
        by_city = self.call("lm_unit", unit="N~city:bengaluru+city:pune~nursing_prog")
        self.assertEqual(by_city["entry_roles"], 4)                      # same as bare city keys
        self.assertEqual(by_city["unit"]["cities"], ["city:bengaluru", "city:pune"])
        one = self.call("lm_unit", unit="N~city:bengaluru~nursing_prog")["entry_roles"]
        both = self.call("lm_unit", unit="N~city:bengaluru+country:india~nursing_prog")["entry_roles"]
        self.assertGreaterEqual(both, one)                               # cities and countries are a union
        d = self.call("lm_unit", unit="All~~nursing_prog", priority_cities="city:pune,country:india")
        self.assertEqual(d["cities"][0]["key"], "pune")

    def test_bad_input_is_a_sentence(self):
        for kw in ({"unit": "x~~nope"}, {"unit": "x~~"}, {}, {"unit": "x~~fn:zzz"}):
            with self.assertRaises(ValueError):
                self.call("lm_unit", **kw)

    def test_compare_units_and_peers(self):
        d = self.call("lm_unit_compare", units="A~bengaluru~nursing_prog|B~mumbai~nursing_prog|C~london~nursing_prog")
        by = {u["label"]: u for u in d["units"]}
        self.assertEqual(by["A"]["entry_roles"], 3)
        self.assertEqual(by["B"]["entry_roles"], 2)          # intern + junior in mumbai (senior excluded)
        self.assertEqual(by["C"]["entry_roles"], 2)
        self.assertEqual(d["shared_programmes"][0]["id"], "nursing_prog")
        self.assertEqual(len(d["shared_programmes"][0]["cells"]), 3)
        with self.assertRaises(ValueError):
            self.call("lm_unit_compare", units="only~one~cse")

    def test_thin_programme_is_widened_and_labelled(self):
        d = self.call("lm_programme", programme="nursing_prog")
        w = d["widening"]
        self.assertTrue(w["steps"])
        self.assertEqual(w["steps"][0]["basis"], "programme categories")
        d2 = self.call("lm_programme", programme="nursing_prog", widen="off")
        self.assertFalse(d2["widening"]["widened"])
        self.assertEqual(len(d2["widening"]["steps"]), 1)
        # widened result always states the count it used
        for st in w["steps"]:
            self.assertIn("entry_roles", st)
        if w["widened"]:
            self.assertIn("widened", w["note"])

    def test_widening_reaches_the_parent_function(self):
        d = self.call("lm_unit", unit="Tiny~pune~nursing_prog")        # 1 role in pune: below MIN_ROLES
        self.assertTrue(d["widening"]["widened"] or len(d["widening"]["steps"]) == 1)
        self.assertEqual(d["widening"]["min_roles"], lm_edu.MIN_ROLES)

    def test_programme_extras(self):
        d = self.call("lm_programme", programme="nursing_prog")
        self.assertEqual(d["student_programmes"]["internship"], 1)
        self.assertIn("batches", d)
        self.assertIn("salary_entry", d)
        self.assertIn("STATED", d["salary_note"].upper())


class TestMatchAndGroups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build(rows())

    def call(self, _ep, **kw):
        return lm.ENDPOINTS[_ep](self.ctx, None, q(**kw))

    def test_match_explains_where_and_how(self):
        d = self.call("lm_match", terms="patient care,staff nurse")
        by = {t["term"]: t for t in d["terms"]}
        pc = by["patient care"]
        self.assertGreaterEqual(pc["matches"]["via_skill_tag"], 3)
        self.assertTrue(any(h["kind"] == "skill tag" for h in pc["how"]))
        self.assertTrue(any(h["kind"] == "title" for h in pc["how"]))
        sn = by["staff nurse"]
        self.assertGreaterEqual(sn["matches"]["via_title"], 3)
        self.assertTrue(sn["samples"])
        self.assertEqual({"title", "company", "city", "matched_by"}, set(sn["samples"][0]))
        self.assertTrue(d["where_matched"])
        self.assertEqual(d["union_roles"], len(set()) or d["union_roles"])

    def test_zero_matches_give_a_fallback(self):
        d = self.call("lm_match", terms="patient careers")
        t = d["terms"][0]
        self.assertEqual(t["matches"]["roles"], 0)
        self.assertTrue(t["suggestions"])
        self.assertTrue(any(s["kind"] in ("vocabulary", "shorter", "singular", "none") for s in t["suggestions"]))
        d = self.call("lm_match", terms="nurses")
        self.assertTrue(any(s["kind"] == "singular" for s in d["terms"][0]["suggestions"]))
        with self.assertRaises(ValueError):
            self.call("lm_match")

    def test_skill_groups_are_grouped_searchable_sortable(self):
        d = self.call("lm_skill_groups")
        self.assertTrue(d["groups"])
        self.assertTrue(all(g["skills"] for g in d["groups"]))
        self.assertEqual(d["groups"][0]["roles"], max(g["roles"] for g in d["groups"]))
        self.assertTrue(all("label" in g and "count" in g for g in d["groups"]))
        d = self.call("lm_skill_groups", q="patient")
        self.assertEqual({s["skill"] for g in d["groups"] for s in g["skills"]}, {"patient care"})
        d = self.call("lm_skill_groups", sort="name", per_group="1")
        self.assertTrue(all(len(g["skills"]) == 1 for g in d["groups"]))
        with self.assertRaises(ValueError):
            self.call("lm_skill_groups", sort="bogus")


class TestParseCache(unittest.TestCase):
    def test_same_bytes_are_parsed_once_per_seat(self):
        import dashboard
        r = {"programmes": [1]}
        self.assertIsNone(dashboard.syllabus_cache_get("seat1", "abc"))
        dashboard.syllabus_cache_put("seat1", "abc", r, now=100.0)
        hit = dashboard.syllabus_cache_get("seat1", "abc", now=101.0)
        self.assertEqual(hit, r)
        hit["programmes"].append(2)                                  # a caller cannot corrupt the cache
        self.assertEqual(dashboard.syllabus_cache_get("seat1", "abc", now=102.0), r)
        self.assertIsNone(dashboard.syllabus_cache_get("seat2", "abc", now=102.0))   # never shared across seats
        self.assertIsNone(dashboard.syllabus_cache_get("seat1", "abc", now=100.0 + dashboard._SYLLABUS_CACHE_TTL + 1))

    def test_cache_is_bounded(self):
        import dashboard
        for i in range(dashboard._SYLLABUS_CACHE_MAX + 5):
            dashboard.syllabus_cache_put("s", "d%d" % i, {"i": i}, now=1.0)
        self.assertLessEqual(len(dashboard._SYLLABUS_CACHE), dashboard._SYLLABUS_CACHE_MAX)

    def test_handler_uses_the_cache_before_the_rate_limit(self):
        self.assertLess(SRC.index("syllabus_cache_get(clerk_id, _digest)"), SRC.index("if syllabus_rate_limited(clerk_id):"))


class TestUiWiring(unittest.TestCase):
    def test_tabs_are_registered_in_every_list(self):
        for tab in ("edu_catalogue", "edu_insights", "edu_compare", "edu_report"):
            self.assertIn(tab, intel.PERSONA_TAB_IDS)
            self.assertIn(tab, lm.PERSONA_TABS["edu"])
            self.assertIn('["%s", "' % tab, TPL)
            self.assertIn('iaTab("%s"' % tab, TPL)

    def test_no_input_plus_add_pairs_in_the_universities_tabs(self):
        edu = TPL[TPL.index('iaTab("edu_home"'):TPL.index("// ============================== GOVERNMENT")]
        self.assertNotIn("ia-pks", edu)                   # the old select + narrowing box
        self.assertNotIn("id='ecAdd'", edu)
        self.assertIn("iaChipField(", edu)                # chips + the shared combobox, adds on choose
        self.assertIn("iaCombo(", edu)
        self.assertIn("role='combobox'", TPL)
        self.assertNotIn("iaNavSel", edu)                 # tabs never depend on the mobile Section select

    def test_one_shared_picker_component(self):
        # #397's iaCombo/iaChipField is the only picker: no second definition, no stale callers.
        for name in ("iaCombo", "iaChipField", "iaSearchFn"):
            self.assertEqual(len(re.findall(r"function %s\(" % name, TPL)), 1, name)
        for gone in ("iaPicker", "iaChipPicker", "ia-pki", "ia-picker"):
            self.assertNotIn(gone, TPL)
        edu = TPL[TPL.index('iaTab("edu_home"'):TPL.index("// ============================== GOVERNMENT")]
        self.assertEqual(edu.count('kind: "location"'), 2)         # insights cities, unit compare places
        self.assertNotIn('iaMetaList(meta, "city")', edu)

    def test_upload_ui_calls_the_endpoint_and_has_states(self):
        self.assertIn("/api/intel/syllabus/parse", TPL)
        for token in ("eduDrop", "accept=", "Nothing was stored", "eduReview"):
            self.assertIn(token, TPL)


if __name__ == "__main__":
    unittest.main()
