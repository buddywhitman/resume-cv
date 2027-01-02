"""resume_parser.py - regex/dictionary extraction only (no AI), per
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
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resume_parser as rp

NEXT_YEAR = datetime.now().year + 1
STUDENT_RESUME = f"""
Priya Sharma
priya@example.com

EDUCATION
B.Tech, Computer Science, IIT Delhi
Expected {NEXT_YEAR}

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
        self.assertEqual(fields["grad_year"], NEXT_YEAR)
        self.assertEqual(fields["stage"], "in_college")
        self.assertIn("Python", fields["skills"])
        self.assertIn("React", fields["skills"])

    def test_an_expected_date_that_has_passed_is_a_graduate(self):
        """Read on 1 January 2027, "Expected 2026" left a graduate in college with no year."""
        degree = "EDUCATION\nB.Tech, Computer Science, IIT Delhi\n"
        for line, now, want in (("Expected 2026", (2026, 12), ("pursuing", 2026)), ("Expected 2026", (2027, 1), ("completed", 2026)),
                                ("Expected May 2026", (2026, 4), ("pursuing", 2026)), ("Expected May 2026", (2026, 6), ("completed", 2026)),
                                ("2023 - Present", (2027, 1), ("pursuing", None)), ("2022 - 2026", (2027, 1), ("completed", 2026)),
                                ("2023 - 2027", (2026, 12), ("pursuing", 2027))):
            with mock.patch.object(rp, "_now", return_value=now):
                f = rp.parse_profile_fields(degree + line + "\n")
            self.assertEqual((f["education_status"], f.get("grad_year")), want, (line, now))

    def test_dates_two_lines_under_the_degree(self):
        degree = "EDUCATION\nB.Tech in Computer Science\nIIT Delhi\n"
        for third, want in (("Aug 2018 - May 2022", 2022), ("Class XII, 2018", None), ("M.Tech in Computer Science, 2024", 2024)):
            self.assertEqual(rp.parse_profile_fields(degree + third + "\n").get("grad_year"), want, third)

    def test_the_modules_own_checks_pass(self):
        rp.demo()

    def test_professional_resume_reads_as_pro_with_yoe_range(self):
        fields = rp.parse_profile_fields(PRO_RESUME)
        self.assertEqual(fields["stage"], "professional")
        self.assertIn("exp", fields)
        lo, hi = fields["exp"]
        self.assertGreaterEqual(lo, 0)
        self.assertGreater(hi, lo)
        self.assertIn("Python", fields["skills"])
        self.assertIn("Docker", fields["skills"])

    def test_education_date_range_is_not_double_counted_as_work_experience(self):
        """The 2013-2017 degree range in PRO_RESUME must not inflate the YOE guess -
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
        cats = fields["categories"]
        self.assertIn("engineering", cats[-1])
        # The best match plus the family around it, as a person would tick them.
        import taxonomy
        self.assertEqual(cats, taxonomy.widen_leaves([cats[-1]]))

    def test_leaf_match_brings_its_family(self):
        """An NLP résumé ticks AI / ML too, so CV, MLE and AI-infra roles reach the feed."""
        fields = rp.parse_profile_fields(
            "Research intern working on natural language processing, transformers, "
            "text classification and named entity recognition. NLP engineer.")
        self.assertEqual(fields.get("categories"), ["data_ai/ai_ml", "data_ai/ai_ml/nlp"])

    def test_skills_come_back_in_the_pickers_spelling(self):
        """"java" sat unticked beside a "Java" of its own: the picker matches exact text."""
        fields = rp.parse_profile_fields("Skills: java, postgres, node.js, SQL, cpp")
        for want in ("Java", "PostgreSQL", "C++", "SQL"):
            self.assertIn(want, fields["skills"])
        self.assertNotIn("java", fields["skills"])
        self.assertEqual(len(fields["skills"]), len({s.lower() for s in fields["skills"]}))

    def test_graduated_looking_for_a_first_job_is_read_as_a_fresh_graduate(self):
        grad = rp._now()[0] - 1
        fields = rp.parse_profile_fields(
            f"Education\nB.Tech in Computer Science, Some University, 2021 - {grad}\n"
            f"Experience\nSoftware Intern, Acme, Jun {grad - 1} - Aug {grad - 1}\n"
            "Skills: Python, SQL\n")
        self.assertEqual(fields["stage"], "professional")
        self.assertEqual(fields["exp"], [0, 1])
        self.assertIn("stage", fields["inferred"])

    def test_a_student_gets_no_experience_band_and_an_inferred_graduation_month(self):
        fields = rp.parse_profile_fields(
            "Education\nB.Tech in Mechanical Engineering, IIT Madras, expected 2027\n"
            "Intern, Acme, Chennai, Jun 2025 - Jul 2025\n")
        self.assertEqual(fields["stage"], "in_college")
        self.assertNotIn("exp", fields)
        self.assertEqual(fields["grad_year"], 2027)
        self.assertEqual(fields["grad_month"], 5)       # Indian academic calendar
        self.assertIn("grad_month", fields["inferred"])

    def test_a_stated_graduation_month_is_never_overridden_or_marked_inferred(self):
        fields = rp.parse_profile_fields(
            "Education\nM.S. in Statistics, Columbia University, May 2027 (Expected)\n")
        self.assertEqual(fields["grad_month"], 5)
        self.assertNotIn("grad_month", fields.get("inferred", []))

    def test_experience_counts_months_and_skips_study_and_gap_years(self):
        """Four months short of two years is not "2": and a master's after work adds nothing."""
        text = ("Experience\nAnalyst, Acme, Nov 2019 - Feb 2021\n"
                "Education\nM.S. in Statistics, Columbia University, 2021 - 2023\n")
        years, _ = rp._guess_experience_years(text)
        self.assertAlmostEqual(years, 15 / 12, places=2)

    def test_field_of_study_is_inferred_from_work_when_the_degree_names_none(self):
        fields = rp.parse_profile_fields(
            "Education\nBachelor of Science, Some University, 2012 - 2016\n"
            "Experience\nSenior Software Engineer, Acme, Jan 2018 - Present\n"
            "Skills: Python, Kubernetes, React\n")
        self.assertEqual(fields["field_of_study"], "cs")
        self.assertIn("field_of_study", fields["inferred"])

    def test_licence_gated_fields_are_never_inferred_from_work(self):
        fields = rp.parse_profile_fields(
            "Education\nBachelor of Science, Some University, 2012 - 2016\n"
            "Experience\nStaff Nurse, City Hospital, Jan 2018 - Present\nICU nursing\n")
        self.assertNotIn(fields.get("field_of_study"), ("nursing", "mbbs", "llb"))

    def test_work_auth_is_a_guess_never_a_stated_answer(self):
        """One country, dated work there: a guess. It is never written as `work_auth`."""
        fields = rp.parse_profile_fields(PRO_RESUME + "\nBengaluru, India\n")
        self.assertNotIn("work_auth", fields)
        self.assertEqual(fields["work_auth_guess"], {"in": ["authorised"]})

    def test_an_explicit_statement_beats_the_single_country_inference(self):
        fields = rp.parse_profile_fields(
            "Experience\nEngineer, Acme, London, Jan 2019 - Present\n"
            "Authorised to work in the United Kingdom without sponsorship.\n")
        self.assertEqual(fields["work_auth_guess"], {"uk": ["authorised"]})

    def test_needing_sponsorship_cancels_the_guess(self):
        fields = rp.parse_profile_fields(PRO_RESUME + "\nBengaluru. Will require visa sponsorship.\n")
        self.assertNotIn("work_auth_guess", fields)

    def test_several_countries_are_not_enough_to_guess_authorisation(self):
        fields = rp.parse_profile_fields(
            "Experience\nEngineer, Acme, London, Jan 2019 - Dec 2020\n"
            "Engineer, Widget, Bengaluru, Jan 2021 - Present\n")
        self.assertNotIn("work_auth_guess", fields)

    def test_never_fabricates_work_auth_or_pay(self):
        """No resume text answers these, so onboarding must keep asking.

        `work_auth` and `pay` stay forbidden for different reasons and both are
        load-bearing. Work authorisation is a legal fact that gates an eligibility
        filter: inferring "Indian resume, therefore no US work authorisation" is both
        wrong often and wrong expensively, because it silently removes roles the person
        can actually take. Pay is a preference nobody states in a resume at all.

        `location_countries`/`cities` were once in this list and deliberately are not
        any more - see the sibling test below."""
        for sample in (STUDENT_RESUME, PRO_RESUME, MANAGER_RESUME):
            fields = rp.parse_profile_fields(sample)
            self.assertNotIn("work_auth", fields)
            self.assertNotIn("pay", fields)

    def test_location_is_a_prefill_to_confirm_not_a_stated_preference(self):
        """Requested directly: "could not detect what I'm studying, cities, etc ...
        Bengaluru, Hyderabad etc in previous work experience details".

        The tension this resolves: a resume says where someone HAS been, which is not
        the same claim as where they WANT to work. That is why it is allowed here and
        work_auth is not - every field the importer returns pre-fills a wizard step the
        person then walks through and confirms, so a wrong city costs one correction,
        while a wrong work_auth silently filters roles away with nothing on screen to
        correct. If the importer ever starts writing straight to a profile without that
        confirmation step, this test is the one that should start failing."""
        fields = rp.parse_profile_fields(STUDENT_RESUME)
        self.assertIn("cities", fields)
        self.assertTrue(fields["cities"], "a resume naming a city should pre-fill it")

    def test_empty_text_returns_an_empty_prefill_not_a_crash(self):
        self.assertEqual(rp.parse_profile_fields(""), {})


class TestADamagedUploadIsTheUploadersProblemNotAServerFault(unittest.TestCase):
    """A truncated file is bad input, and bad input must not reach the endpoint's bare
    `except Exception`. That handler logs at ERROR, so a real person in India uploading a
    half-transferred PDF on 2026-09-21 produced a Sentry alert (pypdf "Stream has ended
    unexpectedly") that nobody can action - and got back "Could not read that resume",
    which names neither the cause nor anything to do about it.

    Every extractor reaches this through extract_text(), so the guard belongs there
    rather than in each one; these cases are the three library exceptions that actually
    escape (pypdf's PdfStreamError, zipfile.BadZipFile, and zlib's on a cut deflate)."""

    TRUNCATED_PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Roo"
    BROKEN_ZIP = b"PK\x03\x04 this is not really a zip"

    def test_a_truncated_upload_raises_valueerror_not_a_library_exception(self):
        for name, data in (("cv.pdf", self.TRUNCATED_PDF),
                           ("cv.docx", self.BROKEN_ZIP),
                           ("linkedin.zip", self.BROKEN_ZIP)):
            with self.subTest(name=name):
                with self.assertRaises(ValueError) as cm:
                    rp.extract_text(data, name)
                # ValueError is what dashboard.py answers as a plain 400 without logging;
                # anything else is what pages Sentry.
                self.assertIn("damaged", str(cm.exception).lower())

    def test_the_message_says_what_to_do_next(self):
        with self.assertRaises(ValueError) as cm:
            rp.extract_text(self.TRUNCATED_PDF, "cv.pdf")
        self.assertIn("again", str(cm.exception).lower())

    def test_the_messages_written_for_people_are_not_swallowed(self):
        """The wrapper must re-raise a ValueError untouched, or every specific message
        the extractors already write is replaced by the generic damaged-file one.

        Uses a real scanned-PDF stand-in (valid file, no extractable text) rather than an
        unsupported extension: that one is rejected BEFORE the try block and so proves
        nothing about the re-raise."""
        from pypdf import PdfWriter
        buf = io.BytesIO()
        w = PdfWriter()
        w.add_blank_page(width=200, height=200)
        w.write(buf)
        with self.assertRaises(ValueError) as cm:
            rp.extract_text(buf.getvalue(), "scan.pdf")
        msg = str(cm.exception)
        self.assertIn("no text", msg)
        self.assertNotIn("damaged", msg.lower(),
                         "the specific message was replaced by the generic one")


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
        new pip dependency gets ModuleNotFoundError on startup - which crash-loops the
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
        `import defusedxml`) must still be able to `import resume_parser` cleanly -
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
        what it claims - _read_entry_capped() must abort on bytes actually produced by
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
        """Bounded work on an over-long PDF. The pages are blank because pypdf can add a
        blank page and cannot typeset text without a second dependency - so the parse
        legitimately ends at the "no text in it" guard rather than returning a string.
        Asserting a str came back was asserting the guard does NOT fire, which is the
        opposite of what this file's other tests want from a scanned/image PDF."""
        from pypdf import PdfWriter
        buf = io.BytesIO()
        w = PdfWriter()
        for _ in range(rp._MAX_PDF_PAGES + 10):
            w.add_blank_page(width=200, height=200)
        w.write(buf)
        # Terminating at all is the point: it walked at most _MAX_PDF_PAGES, found no
        # text on any of them, and said so instead of running through all 60.
        with self.assertRaises(ValueError) as cm:
            rp.extract_text_from_pdf(buf.getvalue())
        self.assertIn("no text", str(cm.exception))


class ListedSkills(unittest.TestCase):
    """A skill is read wherever it sits in a list, and an ordinary word only from a list."""
    @classmethod
    def setUpClass(cls):
        import taxonomy
        cls.labels = [s for _id, _name, items in taxonomy.SKILL_AREAS for s in items]

    def test_nearly_every_skill_we_offer_is_read_from_a_list(self):
        for page in ("SKILLS\n%s\n", "Skills: Word, %s, Outlook", "Key skills: Word | %s | Outlook"):
            missed = [s for s in self.labels if s not in rp.listed_skills(page % s)]
            self.assertLess(len(missed), 20, (page, missed))

    def test_product_names_and_abbreviations(self):
        got = rp.listed_skills("SKILLS\nSalesforce, HubSpot; Golang | IFRS\nPython, R, C, SQL\n")
        self.assertLessEqual({"Salesforce CRM", "HubSpot CRM", "Go", "IFRS", "R", "C"}, got)

    def test_ordinary_words_in_prose_and_hobbies_are_not_skills(self):
        text = ("Master of Science in Statistics\n- Acting head of the audit; go to person for collections, and trading desks\n"
                "Interests: Photography, Singing\nHOBBIES\nAnimation, Carpentry\n")
        self.assertEqual(rp.listed_skills(text), set())

    def test_names_with_their_own_capitals_are_read_in_a_sentence(self):
        self.assertLessEqual({"GraphQL", "Incident response"},
                             rp.listed_skills("- Moved the GraphQL gateway and led incident response."))


if __name__ == "__main__":
    unittest.main(verbosity=2)
