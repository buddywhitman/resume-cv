"""A course is not a degree, and an internship is not a year of experience.

Both put freshers in the wrong place: a "Data Science Masters" bootcamp certificate read as a
master's degree, and a current internship made a graduate an experienced professional.
"""
import unittest

import resume_parser as rp
import taxonomy

BOOTCAMP = """EDUCATION
B.Tech in Computer Science, PES University, 2021 - 2025
CERTIFICATIONS
Full Stack Data Science Masters, PW Skills, 2025
EXPERIENCE
Data Science Intern, Acme Analytics, Jan 2025 - Present
"""


class DegreeAndStage(unittest.TestCase):
    def test_a_bootcamp_named_masters_is_not_a_masters_degree(self):
        r = rp.parse_profile_fields(BOOTCAMP)
        self.assertEqual(r["education"], "bachelors")

    def test_a_current_internship_leaves_a_graduate_a_fresher(self):
        r = rp.parse_profile_fields(BOOTCAMP)
        self.assertEqual((r["stage"], r["exp"]), ("professional", [0, 1]))

    def test_an_open_date_range_means_still_in_college(self):
        r = rp.parse_profile_fields("EDUCATION\nB.Tech, NIT, 2023 - Present\nSKILLS\nPython")
        self.assertEqual(r["stage"], "in_college")
        self.assertNotIn("grad_year", r)

    def test_a_real_masters_still_reads_as_one(self):
        r = rp.parse_profile_fields("Education\nMS in Data Science, University of Illinois, 2023 - 2025\nB.Tech, VIT, 2019 - 2023")
        self.assertEqual(r["education"], "masters")

    def test_scrum_master_is_not_a_degree(self):
        r = rp.parse_profile_fields("Certified Scrum Master\nEDUCATION\nB.E. in Mechanical Engineering, 2015 - 2019")
        self.assertEqual(r["education"], "bachelors")


class TestRolesStayTestRoles(unittest.TestCase):
    def test_a_data_word_does_not_make_an_sdet_a_data_scientist(self):
        for title in ("Data Science SDET", "Data Quality Engineer in Test", "SDET, Machine Learning"):
            self.assertEqual(taxonomy.classify_category(title, ""), "engineering/software/qa", title)


class AJobUnderTheDegreeIsNotTheDegree(unittest.TestCase):
    def test_a_current_job_on_the_next_line_leaves_the_degree_finished(self):
        r = rp.parse_profile_fields("Priya\nMaster of Science in Statistics, Columbia University, May 2021\n"
                                    "Data Scientist, Acme Analytics, New York, 2021 - Present\n")
        self.assertEqual((r["education"], r["education_status"], r["stage"]), ("masters", "completed", "professional"))

    def test_dates_on_their_own_line_under_the_degree_still_count(self):
        r = rp.parse_profile_fields("EDUCATION\nB.Tech in Mechanical Engineering, NIT Trichy\nAug 2024 - Present\n")
        self.assertEqual(r["stage"], "in_college")


if __name__ == "__main__":
    unittest.main()
