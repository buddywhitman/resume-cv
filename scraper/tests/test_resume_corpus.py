"""resume_corpus.scrub(): nobody's name or contact details survive, and doubt stores nothing."""
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import account_deletion  # noqa: E402
import resume_corpus as rc  # noqa: E402

BODY = """
EDUCATION
B.Tech in Mechanical Engineering, Example Institute of Technology, 2020 - 2024, CGPA 8.4
EXPERIENCE
Design Intern, Example Motors, Pune (06/2023 - 08/2023)
Cut fixture setup time by 30% across 12 stations; built a test rig in SolidWorks and Python.
Worked under the guidance of Prof. Ramesh Iyer on thermal simulation.
PROJECTS
Heat exchanger optimiser: 1200 runs, 18% lower pressure drop
SKILLS
SolidWorks, ANSYS, Python, GD&T, MATLAB
"""
IN = """ASHA VERMA
Flat 12, Lake View Apartments, MG Road, Pune 411001
+91 98765 43210 | asha.verma99@example.com | linkedin.com/in/ashaverma | github.com/averma
""" + BODY + """
PERSONAL DETAILS
Father's Name: Suresh Verma
Date of Birth: 12/03/2002
Gender: Female
Permanent Address:
45 Shanti Nagar, Nagpur 440001
Passport No: K1234567
Aadhaar: 1234 5678 9012
Declaration: I, Asha Verma, declare the above is true.
REFERENCES
Meera Joshi, HR, Example Motors, 9123456780
"""
US = """Jordan A. Smith
Austin, TX 78701 - (512) 555-0147 - jordan@smith.example.org - https://jordansmith.example.dev
SUMMARY
Nurse with 6 years in intensive care. Jordan's units averaged 14 beds.
EXPERIENCE
Registered Nurse, Example General Hospital, Jan 2019 - Present
Trained 22 new nurses and cut medication errors by 15 percent over two years on the night shift.
LICENSES
RN license 123456789, Texas
"""


def leaked(text, *words):
    return [w for w in words if re.search(re.escape(w), text, re.I)]


class Scrub(unittest.TestCase):
    def test_an_indian_resume_loses_every_identifier(self):
        clean, removed = rc.scrub(IN, "Asha Verma", "asha.verma99@example.com", "Asha_Verma_CV.pdf")
        self.assertEqual(leaked(clean, "asha", "verma", "98765", "example.com", "linkedin.com", "averma",
                                "411001", "440001", "Lake View", "Shanti", "Suresh", "12/03", "Female",
                                "K1234567", "1234 5678", "Meera", "9123456780", "Ramesh", "Iyer"), [])
        for kept in ("Example Motors", "Mechanical Engineering", "2020 - 2024", "06/2023 - 08/2023",
                     "30% across 12", "SolidWorks", "CGPA 8.4", "1200 runs"):
            self.assertIn(kept, clean)
        self.assertGreaterEqual(removed["phone"] + removed["email"] + removed["link"], 3)

    def test_a_us_resume_with_no_account_name(self):
        clean, _ = rc.scrub(US)
        self.assertEqual(leaked(clean, "jordan", "smith", "512", "0147", "78701", "123456789"), [])
        self.assertIn("Jan 2019 - Present", clean)
        self.assertIn("averaged 14 beds", clean)

    def test_no_name_found_means_nothing_is_kept(self):
        self.assertIsNone(rc.scrub("Curriculum Vitae\nMechanical Engineer\n" + BODY))
        self.assertIsNone(rc.scrub("9876543210\n" + BODY, "Someone Else"))

    def test_a_scan_with_no_text_is_not_kept(self):
        self.assertIsNone(rc.scrub("Asha Verma\n", "Asha Verma"))
        self.assertIsNone(rc.scrub("", "Asha Verma"))

    def test_the_account_name_is_found_when_the_header_is_a_title(self):
        clean, _ = rc.scrub("Resume\nMechanical Engineer - ASHA K VERMA\n" + BODY, "Asha Verma")
        self.assertEqual(leaked(clean, "asha", "verma"), [])

    def test_names_joined_into_other_words_are_refused(self):
        self.assertIsNone(rc.scrub("Prabhakar Rao\nportfolio prabhakarrao codes daily\n" + BODY))

    def test_written_out_addresses_and_handles_go(self):
        clean, _ = rc.scrub("Lena Fischer\nlena (at) example (dot) org\nGitHub: lenaf\n@lena_f\n" + BODY)
        self.assertEqual(leaked(clean, "lena", "fischer", "example (dot)"), [])

    def test_non_latin_names_are_removed_or_refused(self):
        got = rc.scrub("राहुल शर्मा\nrahul@example.com\n" + BODY)
        self.assertTrue(got is None or "राहुल" not in got[0])


class Rules(unittest.TestCase):
    def test_the_copy_is_exported_and_deleted_with_the_account(self):
        self.assertIn("resume_corpus", account_deletion.BY_CLERK_ID)

    def test_a_copy_is_kept_only_from_a_screen_that_showed_the_current_notice(self):
        app = open(os.path.join(HERE, "src", "app.js"), encoding="utf-8").read()
        server = open(os.path.join(HERE, "dashboard.py"), encoding="utf-8").read()
        version = re.search(r'^PRIVACY_NOTICE_VERSION = "([^"]+)"', server, re.M).group(1)
        self.assertIn('var PRIVACY_NOTICE = "%s";' % version, app)
        self.assertIn('if body.get("notice") == PRIVACY_NOTICE_VERSION:', server)
        self.assertIn('href="/privacy-policy"', app[app.index('id="obResumeStatus"'):][:600])

    def test_the_privacy_page_says_so(self):
        policy = open(os.path.join(HERE, "legal", "privacy-policy.html"), encoding="utf-8").read()
        self.assertIn("copy of your resume without your name", policy)


if __name__ == "__main__":
    unittest.main()
