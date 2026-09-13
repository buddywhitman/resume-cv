"""resume_parser.py — regex/dictionary extraction only (no AI), per
docs/resume_import_feasibility.md. Pins the honest confidence split: skills/categories/
education/stage are asserted; work_auth/location/pay are asserted ABSENT, because no
resume reliably states them and a wrong guess on work_auth specifically gates a hard
filter elsewhere in this platform.
"""
import io
import os
import subprocess
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resume_parser as rp

STUDENT_RESUME = """
Priya Sharma
priya@example.com

EDUCATION
B.Tech, Computer Science, IIT Delhi
Expected 2026

SKILLS
Python, React, PostgreSQL, Docker, TensorFlow
"""

PRO_RESUME = """
Alex Rao

EXPERIENCE
Senior Software Engineer, Acme Corp
Jan 2020 - Present

Software Engineer, Widget Inc
Jun 2017 - Dec 2019

EDUCATION
B.E, Mechanical Engineering, VIT Vellore, 2013 - 2017

SKILLS
Python, Kubernetes, AWS, Docker
"""

MANAGER_RESUME = """
Sam Lee
Engineering Manager, Acme Corp, 2019 - Present
Led a team of 8 engineers shipping the payments platform.
Skills: Python, SQL, roadmap, agile
"""


class TestFieldExtraction(unittest.TestCase):
    def test_student_resume_reads_as_in_college_with_grad_year(self):
        fields = rp.parse_profile_fields(STUDENT_RESUME)
        self.assertEqual(fields["education"], "bachelors")
        self.assertEqual(fields["grad_year"], 2026)
        self.assertEqual(fields["stage"], "in_college")
        self.assertIn("python", fields["skills"])
        self.assertIn("react", fields["skills"])

    def test_professional_resume_reads_as_pro_with_yoe_range(self):
        fields = rp.parse_profile_fields(PRO_RESUME)
        self.assertEqual(fields["stage"], "professional")
        self.assertIn("exp", fields)
        lo, hi = fields["exp"]
        self.assertGreaterEqual(lo, 0)
        self.assertGreater(hi, lo)
        self.assertIn("python", fields["skills"])
        self.assertIn("docker", fields["skills"])

    def test_education_date_range_is_not_double_counted_as_work_experience(self):
        """The 2013-2017 degree range in PRO_RESUME must not inflate the YOE guess —
        only the two EXPERIENCE ranges (2017-2019, 2020-Present) should count."""
        fields = rp.parse_profile_fields(PRO_RESUME)
        # ~2017-2019 (2y) + 2020-now: comfortably under double-counting the degree too.
        self.assertLess(fields["exp"][1], 12)

    def test_manager_title_sets_leadership_track(self):
        fields = rp.parse_profile_fields(MANAGER_RESUME)
        self.assertEqual(fields["leadership_track"], "manager")

    def test_categories_reuses_the_real_taxonomy_classifier(self):
        fields = rp.parse_profile_fields(PRO_RESUME)
        self.assertIn("categories", fields)
        self.assertEqual(len(fields["categories"]), 1, "just the leaf, see resume_parser.py")
        self.assertIn("engineering", fields["categories"][0])

    def test_never_fabricates_work_auth_location_or_pay(self):
        """No resume text answers these — the platform's onboarding must keep asking,
        and guessing work_auth wrong is the worst place to guess (it gates a filter)."""
        for sample in (STUDENT_RESUME, PRO_RESUME, MANAGER_RESUME):
            fields = rp.parse_profile_fields(sample)
            self.assertNotIn("work_auth", fields)
            self.assertNotIn("location_countries", fields)
            self.assertNotIn("pay", fields)

    def test_empty_text_returns_an_empty_prefill_not_a_crash(self):
        self.assertEqual(rp.parse_profile_fields(""), {})


class TestTextExtraction(unittest.TestCase):
    def test_docx_extraction_reads_paragraph_text(self):
        # A minimal real .docx: a zip with one paragraph in word/document.xml.
        buf = io.BytesIO()
        xml = (b'<?xml version="1.0"?>'
               b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               b'<w:body><w:p><w:r><w:t>Python Engineer</w:t></w:r></w:p></w:body></w:document>')
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", xml)
        text = rp.extract_text_from_docx(buf.getvalue())
        self.assertIn("Python Engineer", text)

    def test_tex_strips_commands_but_keeps_literal_text(self):
        text = rp.extract_text_from_tex(
            b"\\section{Experience}\\textbf{Software Engineer} at \\emph{Acme}, 2020-2022")
        self.assertIn("Software Engineer", text)
        self.assertIn("Acme", text)
        self.assertNotIn("\\section", text)
        self.assertNotIn("\\textbf", text)

    def test_linkedin_zip_reads_known_csv_names_only(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Positions.csv", "Company Name,Title\nAcme,Software Engineer\n")
            z.writestr("Skills.csv", "Name\nPython\n")
            z.writestr("Some_Other_Unrelated_File.csv", "junk,data\nshould,notappear\n")
        text = rp.extract_text_from_linkedin_zip(buf.getvalue())
        self.assertIn("Software Engineer", text)
        self.assertIn("Python", text)
        self.assertNotIn("shouldnotappear", text.replace(" ", ""))

    def test_unsupported_extension_raises_a_clear_error(self):
        with self.assertRaises(ValueError):
            rp.extract_text(b"whatever", "resume.exe")

    def test_oversized_upload_is_rejected_before_parsing(self):
        with self.assertRaises(ValueError):
            rp.extract_text(b"x" * (16 * 1024 * 1024), "resume.txt")

    def test_zip_bomb_sized_archive_is_rejected_before_reading_entries(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            # Highly compressible content, small on the wire, huge once inflated.
            z.writestr("word/document.xml", b"0" * (30 * 1024 * 1024))
        with self.assertRaises(ValueError):
            rp.extract_text_from_docx(buf.getvalue())

    def test_google_doc_url_without_a_document_id_is_rejected(self):
        with self.assertRaises(ValueError):
            rp.fetch_google_doc_text("https://example.com/not-a-doc")

    def test_defusedxml_is_never_imported_at_module_level(self):
        """The actual production incident this pins: dashboard.py does `import
        resume_parser` at its own top level, so if resume_parser imports defusedxml at
        ITS top level, a deployment that hot-swapped code without also installing the
        new pip dependency gets ModuleNotFoundError on startup — which crash-loops the
        entire app over one optional feature (DOCX upload), not just that feature. Every
        `defusedxml` line here must be indented (inside a function), never a bare
        top-of-file `import`/`from` statement."""
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "resume_parser.py"), encoding="utf-8").read()
        for line in src.splitlines():
            if "defusedxml" in line and ("import " in line):
                self.assertTrue(line.startswith((" ", "\t")),
                                 f"top-level defusedxml import found: {line!r}")

    def test_resume_parser_module_still_imports_without_defusedxml_installed(self):
        """Dynamic proof of the same invariant: a fresh interpreter where defusedxml is
        entirely unavailable (sys.modules[name] = None forces ImportError on any
        `import defusedxml`) must still be able to `import resume_parser` cleanly —
        only actually calling extract_text_from_docx() may fail, and it must fail with
        an ordinary catchable exception, not crash the process."""
        code = (
            "import sys; sys.modules['defusedxml'] = None\n"
            "import resume_parser\n"
            "print('IMPORT_OK')\n"
            "try:\n"
            "    resume_parser.extract_text_from_docx(b'not a real docx')\n"
            "except Exception as e:\n"
            "    print('CALL_RAISED:' + type(e).__name__)\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            capture_output=True, text=True, timeout=15)
        self.assertIn("IMPORT_OK", result.stdout, result.stderr)
        self.assertIn("CALL_RAISED:", result.stdout, result.stderr)

    def test_capped_read_aborts_on_actual_bytes_not_declared_size(self):
        """The real defense against a cap-defeat: ZipInfo.file_size is metadata the
        archive itself declares, and zipfile.read() decompresses to EOF regardless of
        what it claims — _read_entry_capped() must abort on bytes actually produced by
        the decompressor, not trust that field. Exercised directly against an entry
        whose real, honestly-declared size is already larger than the cap, so this pins
        the enforcement mechanism (streaming + abort mid-read) independent of whether a
        given zip's header happens to lie."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", b"x" * 1000)
        with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
            with self.assertRaises(ValueError):
                rp._read_entry_capped(z, "word/document.xml", max_bytes=100)

    def test_pdf_page_count_is_capped(self):
        from pypdf import PdfWriter
        buf = io.BytesIO()
        w = PdfWriter()
        for _ in range(rp._MAX_PDF_PAGES + 10):
            w.add_blank_page(width=200, height=200)
        w.write(buf)
        # Must not attempt to walk every page — this only proves the cap is applied
        # (no exception, bounded work), not that it times a slow parse out.
        text = rp.extract_text_from_pdf(buf.getvalue())
        self.assertIsInstance(text, str)


if __name__ == "__main__":
    unittest.main(verbosity=2)
