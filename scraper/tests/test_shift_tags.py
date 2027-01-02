"""When the work is done, read from a posting's words and hours (shift_tags.py). Every line is from a real posting."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("SKIP_DB_POOL", "true")

import feed_index
import scraper
import shift_tags
from shift_tags import classify_shifts


class Titles(unittest.TestCase):
    def test_a_shift_named_in_the_title(self):
        for title, want in {
            "Warehouse Associate (Nights)": ["night"], "Grocery Night Clerk": ["night"], "Grocery Overnight Clerk": ["night"],
            "Nightshift Box Truck Shuttle Driver": ["night"], "Nightfill Team Member": ["night"],
            "Warehouse Quality Coordinator - Day Shift": ["day"], "RN ICU - Days": ["day"],
            "Warehouse Material Handler 2nd Shift": ["evening"], "Flow inventory Associate Night (Second Shift)": ["evening", "night"],
            "Technical Services Engineer (Weekend Shift)": ["weekend"], "Clinical Pharmacist Inpatient PRN": ["as_needed"],
        }.items():
            self.assertEqual(classify_shifts(title), want, title)

    def test_a_title_that_only_uses_the_word(self):
        for title in ("Nightlife Host", "Night Club Manager", "Daycare Teacher", "Day Surgery Nurse", "Truck Driver CDL A Home Weekends",
                      "Casual Dining Manager", "Shift Supervisor", "Software Engineer, Night Vision", "Lead Generation Associate"):
            self.assertEqual(classify_shifts(title), [], title)


class Words(unittest.TestCase):
    def reads(self, text, *want):
        self.assertEqual(classify_shifts("Associate", text), list(want), text)

    def test_named_in_the_text(self):
        self.reads("Willingness to work in Night shift , complex environment", "night")
        self.reads("This is a nightshift role working US hours", "night")
        self.reads("Willingness to work nights and weekends to support the market", "night", "weekend")
        self.reads("Willingness to work rotating shifts, weekends, and holidays", "rotating", "weekend")
        self.reads("Full-time, 40 hours per week, rotating day and evening 10-hr shifts", "rotating")
        self.reads("Ability to work a flexible schedule, including evenings, weekends and holidays", "evening", "weekend")
        self.reads("Shifts: Days/Afternoons/Nights Sunday - Saturday", "day", "evening", "night")
        self.reads("Shift Details : Full-time (36 Hours), Overnight with rotating weekends", "night", "weekend")
        self.reads("Schedule: PRN (as needed)", "as_needed")

    def test_read_from_the_hours(self):
        self.reads("Schedule and Pay Rate: Sunday to Thursday, 9:00 PM to 5:30 AM", "night")
        self.reads("Location: Bangalore Shift:- EST (5:30 P.M IST- 2:30 A.M IST)", "night")
        self.reads("The work timings will be from 2pm IST to 11pm IST.", "evening")
        self.reads("Shifts for this position are from 7am-5:30pm.", "day")
        self.reads("Shifts available: Monday to Friday 9:00PM - until shift is complete.", "night")

    def test_pay_for_a_shift_is_not_the_shift(self):
        self.reads("Additional Pay: $2.00 per hour when assigned to second shift")
        self.reads("Shift differentials given for evenings, nights and weekends")
        self.reads("Night Shift differential, $1.25")
        self.reads("2nd Shift premium pay")

    def test_what_the_posting_rules_out(self):
        self.reads("No nights. No weekends. No on-call.")
        self.reads("Schedule: Monday-Friday, weekends off. Work flexible schedules including shift work, weekends, holidays")

    def test_other_uses_of_the_words(self):
        for text in ("Priorities shift, and everyone pitches in", "We organise team trivia nights and board game marathons",
                     "Ability to travel overnight and work overtime as needed", "Participate in the on-call rotation",
                     "Travel as needed, including weekends", "Willingness to work occasional weekends",
                     "expected to work at least six hours between 8 am and 5 pm Pacific time",
                     "We have OPEN interviews Monday- Thursday 2-6pm", "Pharmacy Hours: 12:00 PM to 9:00 PM",
                     "Daily per diem provided for each day working onsite", "keeps it running 24/7",
                     "Stay ahead of platform shifts", "rotating credentials and recovering safely"):
            self.reads(text)

    def test_hours_vary_only_when_nothing_nearer_is_said(self):
        self.reads("Reliable and willing to work various shifts", "rotating")
        self.reads("Afternoon Shift. Reliable and willing to work various shifts", "evening")


class WhatAPersonCanWork(unittest.TestCase):
    def test_only_stated_hours_clash(self):
        for stated, can, want in ((["night"], ["day"], True), (["night", "weekend"], ["day", "evening"], True), (["day", "night"], ["day"], False),
                                  (["weekend"], ["day"], False), (["as_needed"], ["day"], False), ([], ["day"], False), (None, ["day"], False),
                                  (["night"], [], False), (["night"], None, False), (["rotating"], ["day"], True),
                                  (["night"], ["day", "evening", "night", "rotating"], False)):
            self.assertEqual(shift_tags.clashes(stated, can), want, (stated, can))

    def test_the_match_score_follows(self):
        from suitability_scorer import score_job_match
        meta = {"category_path": "healthcare/nursing", "role_type": "mid", "yoe_min": 2}
        who = {"stage": "professional", "categories": ["healthcare/nursing"], "exp": [2, 5]}
        score = lambda stated, can: score_job_match("", "Registered Nurse", "", job_meta=dict(meta, shifts=stated), user_prefs=dict(who, shifts=can))
        self.assertLess(score(["night"], ["day"]), score([], ["day"]))
        self.assertGreaterEqual(score(["day"], ["day"]), score([], ["day"]))
        self.assertEqual(score(["night"], []), score([], []))


class Stored(unittest.TestCase):
    def posting(self, title, text):
        return scraper.JobPosting(target_id="t", company="Acme", title=title, url="https://x.example/1", location="", description=text)

    def test_a_posting_carries_it_and_says_when_nobody_looked(self):
        self.assertEqual(self.posting("Staff Nurse - Nights", "").shifts, ["night"])
        self.assertEqual(self.posting("Staff Nurse", "Care for patients on the ward.").shifts, [])
        self.assertIsNone(self.posting("Staff Nurse", "").shifts)

    def test_the_index_query_uses_the_same_bits(self):
        for name, bit in shift_tags.BITS.items():
            want = f"('{name}' = ANY(shifts))::int"
            self.assertIn(want if bit == 1 else f"{bit} * {want}", feed_index.FAST_SQL)

    def test_the_quick_look_passes_every_title_the_reader_knows(self):
        for t in ("Associate (Nights)", "Overnight Clerk", "Dayshift Lead", "2nd Shift Handler", "Pharmacist PRN", "Per-Diem RN",
                  "Evening Cook", "Zero hours Cleaner", "Twilight Picker"):
            self.assertTrue(classify_shifts(t), t)
            self.assertTrue(shift_tags._ANY_RE.search(t), t)


if __name__ == "__main__":
    unittest.main()
