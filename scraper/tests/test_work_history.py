"""The jobs a person has had (work_history.py): what is read, what is kept, and how little it may move the feed."""
import csv
import datetime
import io
import json
import re
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import dashboard as d
import feed_index
import resume_parser
import work_history as wh
from tests.test_feed_index import STUDENT, EngineCase as _EngineCase

HERE = Path(__file__).resolve().parent.parent
APP = (HERE / "src" / "app.js").read_text(encoding="utf-8")

ONE_LINE = """Asha Rao
EXPERIENCE
Senior Data Analyst | Acme Foods | Jan 2023 - Present
- Built the weekly demand report
Data Analyst Intern, Beta Labs, Pune, May 2022 - Jul 2022
EDUCATION
B.Tech, Some University, 2018 - 2022
PROJECTS
Traffic model, Jan 2021 - Mar 2021
"""
TWO_LINES = """EXPERIENCE
Registered Nurse
City Hospital, Leeds
March 2019 - April 2024
- Ward of 30 beds
"""


class EngineCase(_EngineCase):
    """The small index test_feed_index builds."""


class Reading(unittest.TestCase):
    def test_one_line_per_job_newest_first_without_study_or_projects(self):
        rows = wh.parse(ONE_LINE)
        self.assertEqual([(r["title"], r["employer"], r["start"], r["end"]) for r in rows],
                         [("Senior Data Analyst", "Acme Foods", "2023-01", ""), ("Data Analyst Intern", "Beta Labs", "2022-05", "2022-07")])

    def test_title_and_employer_above_the_dates(self):
        (r,) = wh.parse(TWO_LINES)
        self.assertEqual((r["title"], r["employer"], r["start"], r["end"]), ("Registered Nurse", "City Hospital", "2019-03", "2024-04"))
        self.assertEqual(r["category"], "healthcare/nursing")

    def test_a_year_alone_stays_a_year(self):
        (r,) = wh.parse("EXPERIENCE\nNurse, City Hospital, 2016 - 2019\n")
        self.assertEqual((r["start"], r["end"]), ("2016", "2019"))
        (r,) = wh.clean([{"title": "Nurse", "start": "2024-05", "end": "2024"}])
        self.assertEqual((r["start"], r["end"]), ("2024-05", "2024"))

    def test_a_dated_line_with_no_job_title_is_dropped_not_guessed(self):
        self.assertEqual(wh.parse("EXPERIENCE\nAcme Foods, Jan 2020 - Mar 2021\n"), [])

    def test_the_import_returns_it(self):
        self.assertEqual(len(resume_parser.parse_profile_fields(ONE_LINE)["work_history"]), 2)

    def test_linkedin_export(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Positions.csv", "Company Name,Title,Description,Location,Started On,Finished On\n"
                                        "Acme Foods,Account Executive,Sold things,Mumbai,Jan 2021,Dec 2024\n")
        rows = wh.parse(resume_parser.extract_text_from_linkedin_zip(buf.getvalue()))
        self.assertEqual([(r["title"], r["employer"], r["start"], r["end"]) for r in rows],
                         [("Account Executive", "Acme Foods", "2021-01", "2024-12")])

    def test_json_resume(self):
        doc = {"basics": {"name": "Asha Rao", "email": "asha@example.com", "phone": "555", "location": {"city": "Pune", "address": "1 Lane"}},
               "work": [{"name": "Acme Foods", "position": "Account Executive", "startDate": "2021-01-04", "endDate": "2024-12", "highlights": ["Sold"]},
                        {"company": "Beta Labs", "position": "Sales Intern", "startDate": "2019", "endDate": "2020"}, "junk"],
               "education": [{"institution": "Some University", "area": "Commerce", "studyType": "Bachelor", "endDate": "2019-05"}],
               "skills": [{"name": "Sales", "keywords": ["Salesforce", "Excel"]}], "certificates": "wrong type"}
        text = resume_parser.extract_text(json.dumps(doc).encode(), "resume.json")
        self.assertEqual([(r["title"], r["employer"], r["start"], r["end"]) for r in wh.parse(text)],
                         [("Account Executive", "Acme Foods", "2021-01", "2024-12"), ("Sales Intern", "Beta Labs", "2019", "2020")])
        for private in ("asha@example.com", "555", "1 Lane"):
            self.assertNotIn(private, text)
        fields = resume_parser.parse_profile_fields(text)
        self.assertEqual(fields["education"], "bachelors")
        self.assertIn("Salesforce CRM", fields["skills"])

    def test_jobs_come_whole_from_a_file_that_keeps_them_in_fields(self):
        """Read from flattened text: a nurse at "ICU", a trainee at "Java", two jobs lost and a certificate taken for a job."""
        jobs = [("Apollo Hospitals, Chennai", "Staff Nurse - ICU", "Audit lead 2019 - 2020", "Jan 2022", "", "2022-01", ""),
                ("Tata Consultancy Services (TCS)", "Assistant System Engineer, Trainee", "Java", "Aug 2016", "Feb 2018", "2016-08", "2018-02"),
                ("DPS School", "PGT Physics", "", "2012", "2014", "2012", "2014"), ("Zomato", "SDR", "", "Mar 2011", "Jan 2012", "2011-03", "2012-01")]
        out, certs, buf = io.StringIO(), io.StringIO(), io.BytesIO()
        csv.writer(out).writerows([("Company Name", "Title", "Description", "Started On", "Finished On"), *(j[:5] for j in jobs)])
        csv.writer(certs).writerows([("Name", "Authority", "Started On", "Finished On"), ("Registered Nurse", "Nurses Council", "2001", ""), ("BLS Provider", "AHA", "Mar 2003", "Mar 2005")])
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("Certifications.csv", certs.getvalue())
            z.writestr("Positions.csv", out.getvalue())
        data = buf.getvalue()
        want = [(t, e, a, b) for e, t, _, _, _, a, b in jobs]
        history = resume_parser.structured_history(data, "Basic_LinkedInDataExport.zip")
        self.assertEqual([(r["title"], r["employer"], r["start"], r["end"]) for r in history], want)
        fields = resume_parser.parse_profile_fields(resume_parser.extract_text(data, "x.zip"), history)
        self.assertEqual(fields["work_history"], history)
        years = (datetime.datetime.now().year - 2022) + 1.5 + 2 + 0.9          # the certificates of 2001 to 2005 add nothing
        self.assertAlmostEqual(sum(fields["exp"]) / 2, years, delta=1.5)
        doc = {"work": [{"name": "Apollo Hospitals, Chennai", "position": "Staff Nurse - ICU", "startDate": "2022-01-04"}, {"position": 5}, "junk"]}
        self.assertEqual([(r["title"], r["employer"], r["start"], r["end"]) for r in resume_parser.structured_history(json.dumps(doc).encode(), "me.json")], want[:1])
        self.assertIsNone(resume_parser.structured_history(b"%PDF", "cv.pdf"))

    def test_any_other_json_says_what_to_do(self):
        for data in (b"[1, 2]", b'{"a": 1}', b'"x"'):
            with self.assertRaisesRegex(ValueError, "not a JSON Resume"):
                resume_parser.extract_text(data, "resume.json")
        with self.assertRaisesRegex(ValueError, "damaged"):
            resume_parser.extract_text(b'{"work": [', "resume.json")


class Cleaning(unittest.TestCase):
    def test_client_rows_are_made_safe(self):
        rows = wh.clean([{"title": "  Data   Analyst ", "employer": "x" * 500, "start": "2024-13", "end": "soon", "category": "sales", "evil": 1},
                         {"title": ""}, "nonsense", {"title": "Nurse", "start": "2024-05", "end": "2020-01"}])
        self.assertEqual([r["title"] for r in rows], ["Data Analyst", "Nurse"])
        self.assertEqual(set(rows[0]), {"title", "employer", "start", "end", "category"})
        self.assertEqual((len(rows[0]["employer"]), rows[0]["start"], rows[0]["end"]), (120, "", ""))
        self.assertNotEqual(rows[0]["category"], "sales")          # worked out here, never taken from a client
        self.assertEqual((rows[1]["start"], rows[1]["end"]), ("2020-01", "2024-05"))
        self.assertEqual(wh.clean(None), [])
        self.assertEqual(len(wh.clean([{"title": "Nurse"}] * 50)), wh.MAX_ROLES)

    def test_an_agent_gets_a_plain_error_for_the_wrong_shape(self):
        with self.assertRaisesRegex(ValueError, "work_history must be a list"):
            d.merge_profile_patch({}, True, {"work_history": "nurse"})


class Ordering(unittest.TestCase):
    HISTORY = wh.clean([{"title": "Registered Nurse", "employer": "City Hospital Ltd", "start": "2019-01", "end": "2024-01"}])

    def test_bounded(self):
        self.assertEqual(wh.points(self.HISTORY, "healthcare/nursing/icu", "CITY HOSPITAL"), wh.CATEGORY_POINTS + wh.EMPLOYER_POINTS)
        self.assertEqual(wh.points(self.HISTORY, "healthcare", "Other"), 0)
        self.assertEqual(wh.points(self.HISTORY, "sales", "Other"), 0)
        self.assertLessEqual(wh.CATEGORY_POINTS + wh.EMPLOYER_POINTS, 8)        # one matched skill (feed_index)

    def test_work_next_to_it_counts_half_and_an_employer_alone_counts_nothing(self):
        icu = wh.clean([{"title": "ICU Registered Nurse", "employer": "City Hospital", "start": "2019-01", "end": "2024-01"}])
        self.assertEqual(icu[0]["category"], "healthcare/nursing/icu")
        self.assertEqual(wh.points(icu, "healthcare/nursing/icu", ""), wh.CATEGORY_POINTS)
        for near in ("healthcare/nursing", "healthcare/nursing/midwifery"):
            self.assertEqual(wh.points(icu, near, ""), wh.CATEGORY_POINTS // 2, near)
            self.assertEqual(wh.worked_here(icu, near, ""), {"as": "ICU Registered Nurse"})
        self.assertEqual(wh.points(icu, "healthcare/physician", ""), 0)
        # They left City Hospital: its finance jobs are not for them, and the card does not claim a reason.
        self.assertEqual(wh.points(icu, "finance/accounting", "City Hospital"), 0)
        self.assertIsNone(wh.worked_here(icu, "finance/accounting", "City Hospital"))

    def test_the_closest_work_is_the_one_named(self):
        both = wh.clean([{"title": "ICU Registered Nurse", "start": "2022-01"}, {"title": "Midwife", "start": "2015-01", "end": "2021-12"}])
        self.assertEqual(wh.worked_here(both, "healthcare/nursing/midwifery", ""), {"as": "Midwife"})

    def test_a_summer_counts_for_less_than_a_year(self):
        summer = wh.clean([{"title": "Registered Nurse", "start": "2024-05", "end": "2024-07"}])
        self.assertLess(wh.points(summer, "healthcare/nursing", ""), wh.points(self.HISTORY, "healthcare/nursing", ""))

    def test_the_card_repeats_only_what_they_said(self):
        self.assertEqual(wh.worked_here(self.HISTORY, "healthcare/nursing", "City Hospital"), {"at": "City Hospital Ltd"})
        self.assertEqual(wh.worked_here(self.HISTORY, "healthcare/nursing", "Other"), {"as": "Registered Nurse"})
        self.assertIsNone(wh.worked_here(self.HISTORY, "sales", "Other"))
        self.assertIsNone(wh.worked_here(None, "healthcare/nursing", "City Hospital"))

    def test_the_switch_turns_the_ordering_off(self):
        with mock.patch.object(wh, "ENABLED", False):
            self.assertEqual(wh.points(self.HISTORY, "healthcare/nursing", "City Hospital"), 0)
            self.assertIsNone(wh.worked_here(self.HISTORY, "healthcare/nursing", "City Hospital"))


class InTheFeed(EngineCase):
    def test_it_orders_and_never_admits_or_removes(self):
        _, before, _, _ = self.run_feed(STUDENT)
        for row, title in {int(i): t for i, t in zip(self.ix.id, (self.ix.v_title.values[c] for c in self.ix.title))}.items():
            history = wh.clean([{"title": title, "employer": "Nobody", "start": "2020-01", "end": "2024-01"}])
            _, after, _, _ = self.run_feed(dict(STUDENT, work_history=history))
            self.assertEqual(sorted(after), sorted(before))
            if row in before and history and "/" in history[0]["category"]:
                self.assertLessEqual(after.index(row), before.index(row), title)


class Wiring(unittest.TestCase):
    def test_the_address_of_a_feed_request_never_carries_it(self):
        body = re.search(r"function feedUrl\(.*?\n\}", APP, re.S).group(0)
        self.assertIn("work_history: undefined", body)

    def test_the_server_reads_it_from_the_saved_profile(self):
        cur = mock.Mock()
        cur.fetchone.return_value = (Ordering.HISTORY,)
        sent = json.dumps({"categories": ["healthcare"], "work_history": [{"title": "CEO"}]})
        self.assertEqual(json.loads(d.with_work_history(sent, cur, 7))["work_history"], Ordering.HISTORY)
        cur.fetchone.return_value = (None,)
        self.assertNotIn("work_history", json.loads(d.with_work_history(sent, cur, 7)))
        self.assertEqual(d.with_work_history("{}", cur, 7), "{}")       # the onboarding counter ranks nothing

    def test_a_page_that_does_not_send_it_does_not_erase_it(self):
        src = (HERE / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn("COALESCE(EXCLUDED.work_history, user_preferences.work_history)", src)
        self.assertIn("ADD COLUMN IF NOT EXISTS work_history JSONB", src)


if __name__ == "__main__":
    unittest.main()
