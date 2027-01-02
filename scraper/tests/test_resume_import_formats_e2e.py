"""Every resume format the onboarding UI claims to accept must actually come back with
onboarding answers pre-filled - over HTTP, through the real endpoint.

The file picker advertises `.pdf,.docx,.txt,.tex,.zip` and there is a separate Google Doc
link field. Each of those is a separate extractor in resume_parser.py, and "supported"
here means more than "didn't 500": a format that parses to a blank dict costs the user the
whole point of uploading. So each case asserts real onboarding keys came back, and that
their values match what the source document actually says.

PDFs, .tex and .txt come from the real resume corpus in the repo (master/, ai/, ...) rather
than synthesised strings - a handcrafted sample proves the regex works on a handcrafted
sample. .docx and the LinkedIn .zip are built here with `zipfile` because the corpus has no
representative of either.

Runs against TEST_BASE_URL if set (defaults to a dashboard.py this file spawns itself):
    TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_resume_import_formats_e2e
"""
import base64
import io
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

sys.path.insert(0, str(Path(__file__).parent.parent))

PORT = 8098
EXTERNAL = os.getenv("TEST_BASE_URL")
BASE_URL = EXTERNAL or f"http://127.0.0.1:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"
REPO = Path(__file__).parent.parent.parent

# Onboarding keys the parser is allowed to produce. Anything outside this set would be
# silently dropped by the wizard (it copies fields straight onto state.profile), so a typo
# in the parser would look like a working import and pre-fill nothing.
ONBOARDING_KEYS = {
    "skills", "categories", "education", "education_status", "field_of_study",
    "grad_year", "grad_month", "stage", "exp", "work_history", "cities", "location_countries",
    # Read by the wizard, not copied onto the profile: a guess to confirm, and the list of
    # answers that were inferred rather than stated.
    "leadership_track", "work_auth_guess", "inferred",
}


def corpus(*relative):
    """First existing path among the candidates - the corpus is a personal vault, so an
    individual file may legitimately not be there on someone else's checkout."""
    for rel in relative:
        p = REPO / rel
        if p.exists():
            return p
    return None


def post_import(payload):
    req = urllib.request.Request(
        BASE_URL + "/api/onboarding/import-resume",
        data=json.dumps(payload).encode(),
        # Cloudflare answers the default Python-urllib UA with a 403 "error code: 1010"
        # before the request ever reaches us, so against TEST_BASE_URL every case failed
        # identically and looked like a broken endpoint. Same block that bites Dodo
        # (docs/observability.md). A browser UA is what the real caller sends anyway.
        headers={"Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                               "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def upload(path_or_bytes, filename):
    data = path_or_bytes if isinstance(path_or_bytes, bytes) else path_or_bytes.read_bytes()
    return post_import({"filename": filename,
                        "data_base64": base64.b64encode(data).decode()})


def make_docx(paragraphs):
    """The smallest .docx python-docx-free code can produce that Word and our extractor
    both read: the two required parts plus document.xml."""
    body = "".join(
        "<w:p><w:r><w:t xml:space='preserve'>%s</w:t></w:r></w:p>" % p for p in paragraphs)
    doc = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           "<w:body>" + body + "</w:body></w:document>")
    rels = ("<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
            "<Relationships xmlns='http://schemas.openxmlformats.org/package/2006/relationships'>"
            "<Relationship Id='rId1' Target='word/document.xml' Type='http://schemas."
            "openxmlformats.org/officeDocument/2006/relationships/officeDocument'/>"
            "</Relationships>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   "<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
                   "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>"
                   "<Default Extension='xml' ContentType='application/xml'/>"
                   "<Override PartName='/word/document.xml' ContentType='application/vnd."
                   "openxmlformats-officedocument.wordprocessingml.document.main+xml'/>"
                   "</Types>")
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


def make_linkedin_zip():
    """LinkedIn's own "Get a copy of your data" export: a flat bag of CSVs. Only the four
    the extractor names are read; the rest of a real export is noise and is included here
    so the test exercises the skipping too."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Positions.csv",
                   "Company Name,Title,Description,Location,Started On,Finished On\n"
                   "Acme Corp,Senior Backend Engineer,Built Django and PostgreSQL services"
                   " on Kubernetes,\"Bengaluru, India\",Jan 2019,Jan 2024\n")
        z.writestr("Education.csv",
                   "School Name,Start Date,End Date,Notes,Degree Name,Activities\n"
                   "IIT Bombay,2015,2019,,Bachelor of Technology in Computer Science,\n")
        z.writestr("Skills.csv", "Name\nPython\nDocker\nKubernetes\nPostgreSQL\n")
        z.writestr("Ad_Targeting.csv", "Member Age,Company Size\n25-34,1001-5000\n")
        z.writestr("Messages.csv", "FROM,TO,CONTENT\na,b,hello\n")
    return buf.getvalue()


class ImportFormatsBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = None
        if not EXTERNAL:
            env = os.environ.copy()
            env.setdefault("ENABLE_DEV_BYPASS", "true")
            env.setdefault("ADMIN_EMAIL", "resume-import@test.local")
            env.setdefault("ADMIN_PASSWORD", "resume-import-pw")
            cls.proc = subprocess.Popen(
                [sys.executable, str(DASHBOARD_PY), "--port", str(PORT)], env=env)
            wait_listening(PORT, cls.proc)

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(timeout=15)   # the next suite reuses the port

    def assertPrefills(self, status, body, expected_subset=None):
        self.assertEqual(status, 200, body)
        fields = body.get("fields") or {}
        self.assertTrue(fields, f"parsed to nothing: {body}")
        unknown = set(fields) - ONBOARDING_KEYS
        self.assertFalse(unknown, f"keys the wizard would silently drop: {unknown}")
        for key, want in (expected_subset or {}).items():
            self.assertEqual(fields.get(key), want, f"{key} in {fields}")
        return fields


class TestEveryClaimedFormat(ImportFormatsBase):
    """One test per entry in the file picker's `accept` attribute, plus the Doc link."""

    def test_pdf(self):
        path = corpus("master/software-resume.pdf", "master/pulkit-kumar-swe.pdf",
                      "master/hardware-resume.pdf")
        if not path:
            self.skipTest("no PDF in the local resume corpus")
        fields = self.assertPrefills(*upload(path, path.name))
        self.assertTrue(fields.get("skills"), fields)
        self.assertIn(fields.get("education"), ("bachelors", "masters"), fields)

    def test_tex(self):
        path = corpus("master/software-resume.tex", "master/pulkit-kumar-swe.tex")
        if not path:
            self.skipTest("no .tex in the local resume corpus")
        fields = self.assertPrefills(*upload(path, path.name))
        self.assertTrue(fields.get("skills"), fields)

    def test_a_tex_and_its_compiled_pdf_agree(self):
        """They are the same document. A divergence means one extractor is lying about
        the person - `\\&` surviving unescaped once made the .tex read as a different
        degree branch than the PDF it compiles to."""
        tex, pdf = corpus("master/software-resume.tex"), corpus("master/software-resume.pdf")
        if not (tex and pdf):
            self.skipTest("need a matched .tex/.pdf pair in the corpus")
        a = self.assertPrefills(*upload(tex, tex.name))
        b = self.assertPrefills(*upload(pdf, pdf.name))
        for key in ("education", "education_status", "field_of_study", "grad_year", "stage"):
            self.assertEqual(a.get(key), b.get(key), f"{key}: tex={a.get(key)} pdf={b.get(key)}")

    def test_txt(self):
        text = ("Priya Sharma\n"
                "Master of Science in Statistics, Columbia University, May 2021\n"
                "Data Scientist, Acme Analytics, New York, 2021 - Present\n"
                "Skills: Python, SQL, TensorFlow, Docker\n")
        fields = self.assertPrefills(*upload(text.encode(), "resume.txt"), {
            "education": "masters",
            "education_status": "completed",
            "field_of_study": "statistics",
            "grad_year": 2021,
            "grad_month": 5,
            "stage": "professional",
            "location_countries": ["us"],
        })
        self.assertIn("Python", fields.get("skills", []))
        self.assertIn("new york", fields.get("cities", []))

    def test_docx(self):
        fields = self.assertPrefills(*upload(make_docx([
            "Rahul Verma",
            "Bachelor of Engineering in Mechanical Engineering, Pune, Expected 2027",
            "Skills: Python, SolidWorks, MATLAB",
        ]), "resume.docx"), {
            "education": "bachelors",
            "education_status": "pursuing",
            "field_of_study": "mech",
            "grad_year": 2027,
            "stage": "in_college",
        })
        self.assertIn("pune", fields.get("cities", []))

    def test_linkedin_zip(self):
        fields = self.assertPrefills(*upload(make_linkedin_zip(), "Basic_LinkedInDataExport.zip"), {
            "education": "bachelors",
            "field_of_study": "cs",
            "stage": "professional",
        })
        self.assertIn("Python", fields.get("skills", []))

    def test_google_doc_link(self):
        """The one input that leaves our network. A private/nonexistent doc must fail with
        a readable message rather than a stack trace - that is the common case, since the
        export endpoint only works for link-shared docs."""
        status, body = post_import({"google_doc_url":
                                    "https://docs.google.com/document/d/1NotARealDocId/edit"})
        if status == 200:
            self.assertIn("fields", body)
        else:
            self.assertIn("error", body)
            self.assertNotIn("Traceback", body["error"])


class TestRejectionsAreUsable(ImportFormatsBase):
    """Every failure path the user can hit by accident has to say what to do next."""

    def test_an_unsupported_extension_is_refused_by_name(self):
        status, body = upload(b"%!PS-Adobe-3.0\n", "resume.ps")
        self.assertEqual(status, 400, body)
        self.assertIn(".ps", body.get("error", ""))

    def test_a_scanned_pdf_says_it_has_no_text_layer(self):
        """An image-only PDF used to parse to ~nothing and report success. It is the single
        most common bad upload (people "print to PDF" from a photo or scan)."""
        path = corpus("master/github.pdf", "software/cisco/PulkitKumar_230906192.pdf",
                      "embedded/ultraviolette/diagrams.pdf")
        if not path:
            self.skipTest("no image-only PDF in the local corpus")
        status, body = upload(path, path.name)
        self.assertEqual(status, 400, body)
        self.assertRegex(body.get("error", "").lower(), r"scan|image|no text")

    def test_an_empty_request_is_refused(self):
        status, body = post_import({})
        self.assertEqual(status, 400, body)
        self.assertTrue(body.get("error"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
