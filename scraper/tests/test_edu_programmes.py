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

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hierarchical_tagger  # noqa: E402
import intel  # noqa: E402
import labour_market as lm  # noqa: E402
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
        ids = {s["id"] for s in m["sources"]}
        self.assertEqual(ids, {"m", "a", "c"})
        for s in m["sources"]:
            self.assertTrue(re.match(r"\d{4}-\d{2}-\d{2}$", s["fetched"]))
        self.assertTrue(any("manipal.edu" in s["url"] for s in m["sources"]))
        self.assertTrue(any("amity.edu" in s["url"] for s in m["sources"]))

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
            self.assertTrue(set(p["sources"]) <= {"m", "a", "c"})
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

    def test_both_institutions_are_covered(self):
        mahe = {p["id"] for p in programmes.all_programmes() if "m" in p["sources"]}
        amity = {p["id"] for p in programmes.all_programmes() if "a" in p["sources"]}
        for need in ("mbbs", "dental", "nursing_prog", "pharm", "hotel_mgmt", "architecture", "law_prog", "physio"):
            self.assertIn(need, mahe)
        for need in ("bba", "mba", "bca_mca", "forensic", "animation_vfx", "fashion", "psychology"):
            self.assertIn(need, amity)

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
        self.assertIn("self.intel_role(conn, clerk_id)", h)
        self.assertLess(h.index("intel_role"), h.index("parse_syllabus_upload"))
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
        for sub in ("lm_programmes", "lm_programme", "lm_programme_compare", "lm_institutions", "lm_institution", "lm_institution_compare"):
            self.assertIn(sub, lm.ENDPOINTS)
            self.assertRegex(SRC, r'"%s": \d+' % sub)                      # INTEL_TTL
            self.assertRegex(SRC, r'\n    "%s": "' % sub)                  # INTEL_API_DOCS
        mcp = open(os.path.join(HERE, "..", "guaq_mcp.py"), encoding="utf-8").read()
        for sub in ("lm_programmes", "lm_programme", "lm_programme_compare", "lm_institutions", "lm_institution", "lm_institution_compare"):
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
        self.assertEqual(d["meta"]["sources"][0]["id"], "m")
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


class TestInstitutions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build(rows())

    def call(self, _ep, **kw):
        return lm.ENDPOINTS[_ep](self.ctx, None, q(**kw))

    def test_catalogue_institutions(self):
        d = self.call("lm_institutions")
        ids = {i["id"]: i for i in d["institutions"]}
        self.assertEqual(set(ids), {"mahe", "amity"})
        self.assertGreaterEqual(ids["mahe"]["titles"], 400)
        self.assertGreaterEqual(ids["amity"]["titles"], 600)
        mahe_camp = {c["id"] for c in ids["mahe"]["campuses"]}
        self.assertTrue({"manipal", "bengaluru", "mangalore", "jamshedpur"} <= mahe_camp)
        units = {u["code"] for u in ids["mahe"]["units"]}
        self.assertTrue({"mit", "kmc", "mcops", "mcods", "mcon", "mchp", "msap", "wgsha", "mic", "mls", "msls", "dod"} <= units)
        self.assertIn("tapmi", units)
        basis = {u["code"]: u["basis"] for u in ids["mahe"]["units"]}
        self.assertEqual(basis["mit"], "sourced")
        self.assertEqual(basis["tapmi"], "known")
        amity_units = {u["code"] for u in ids["amity"]["units"]}
        self.assertTrue({"aset", "abs", "als", "aip", "asap", "aiht"} <= amity_units)
        self.assertTrue(all(u["basis"] == "known" for u in ids["amity"]["units"]))

    def test_titles_are_mapped_or_listed_as_unmapped(self):
        d = self.call("lm_institutions", id="amity", campus="noida", plevel="pg", limit="2000")
        self.assertTrue(d["titles"])
        self.assertTrue(all(t["level"] == "pg" and "noida" in t["campuses"] for t in d["titles"]))
        self.assertIn("mba", {f["field"] for f in d["fields"]})
        d = self.call("lm_institutions", id="mahe", unit="mcops")
        self.assertIn("pharm", {f["field"] for f in d["fields"]})
        with self.assertRaises(ValueError):
            self.call("lm_institutions", id="nope")
        total = self.call("lm_institutions", id="mahe", limit="1500")
        self.assertLess(total["titles_unmapped"], 0.15 * total["titles_total"])

    def test_institution_demand_scope(self):
        d = self.call("lm_institution", institution="mahe:manipal:mcon")      # default: catchment
        self.assertEqual(d["institution"]["unit"], "mcon")
        self.assertEqual(d["entry_roles"], 0)                                 # no Udupi/Mangaluru roles in fixture
        self.assertIn("udupi", d["institution"]["catchment"])
        d = self.call("lm_institution", institution="mahe:manipal:mcon", scope="all")
        self.assertEqual(d["entry_roles"], 8)
        self.assertEqual(d["programmes"][0]["field"], "nursing_prog")

    def test_priority_cities_come_first(self):
        d = self.call("lm_institution", institution="mahe:manipal:mcon", scope="all", priority_cities="pune,mumbai")
        self.assertEqual([c["key"] for c in d["cities"]][:2], ["pune", "mumbai"])
        d = self.call("lm_institution", institution="mahe:manipal:mcon", scope="all")
        self.assertEqual(d["cities"][0]["key"], "bengaluru")   # default priority list leads with Bengaluru

    def test_abroad_and_market_side_only(self):
        d = self.call("lm_institution", institution="mahe:manipal:mcon", scope="all")
        self.assertEqual(d["visa"]["roles_stating_sponsorship"], 1)
        self.assertNotIn("placement_rate", d)

    def test_compare_institutions(self):
        d = self.call("lm_institution_compare", institutions="mahe:manipal:mcon,mahe:manipal:mcops", scope="all")
        self.assertEqual(len(d["institutions"]), 2)
        by = {c["id"]: c for c in d["institutions"]}
        self.assertEqual(by["mahe:manipal:mcon"]["entry_roles"], 8)
        with self.assertRaises(ValueError):
            self.call("lm_institution_compare", institutions="mahe")
        with self.assertRaises(ValueError):
            self.call("lm_institution", institution="mahe:atlantis")
        with self.assertRaises(ValueError):
            self.call("lm_institution", institution="mahe:bengaluru:mcon")   # nursing not offered there

    def test_programme_extras(self):
        d = self.call("lm_programme", programme="nursing_prog")
        self.assertEqual(d["student_programmes"]["internship"], 1)
        self.assertIn("batches", d)
        self.assertIn("salary_entry", d)
        self.assertIn("STATED", d["salary_note"].upper())


class TestUiWiring(unittest.TestCase):
    def test_tabs_are_registered_in_every_list(self):
        for tab in ("edu_catalogue", "edu_insights", "edu_compare", "edu_report"):
            self.assertIn(tab, intel.PERSONA_TAB_IDS)
            self.assertIn(tab, lm.PERSONA_TABS["edu"])
            self.assertIn('["%s", "' % tab, TPL)
            self.assertIn('iaTab("%s"' % tab, TPL)

    def test_upload_ui_calls_the_endpoint_and_has_states(self):
        self.assertIn("/api/intel/syllabus/parse", TPL)
        for token in ("eduDrop", "accept=", "Nothing was stored", "eduReview"):
            self.assertIn(token, TPL)


if __name__ == "__main__":
    unittest.main()
