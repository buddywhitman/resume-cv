"""niche_ats: fixtures are trimmed copies of real responses fetched 2026-12 (tenants named per fixture).
No network."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import niche_ats as na  # noqa: E402

# jobleads.jobs.personio.de/xml
PERSONIO = """<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
<position>
    <id>2730769</id>
    <subcompany>JobLeads GmbH</subcompany>
    <office>Remote DE</office>
    <department>AI</department>
    <name>AI Engineer (Search &amp; Matching) - fully remote within Germany (m/f/d)</name>
    <jobDescriptions></jobDescriptions>
    <createdAt>2026-07-27T18:16:54+00:00</createdAt>
    <applyUrl>https://jobleads.jobs.personio.de/job/2730769</applyUrl>
</position>
</workzag-jobs>"""

# cardmarket.jobs.personio.com/xml (descriptions in CDATA sections)
PERSONIO_DESC = """<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs><position><id>2824450</id><office>Berlin</office>
<name>Customer Support Agent GER/ENG (all genders)</name>
<jobDescriptions><jobDescription><name>Our Vision</name><value><![CDATA[<p>People come first.</p>]]></value></jobDescription>
<jobDescription><name>Your profile</name><value><![CDATA[<ul><li>Fluent German</li></ul>]]></value></jobDescription></jobDescriptions>
<createdAt>2026-10-02T08:53:08+00:00</createdAt>
<applyUrl>https://cardmarket.jobs.personio.com/job/2824450</applyUrl></position>
<position><id>9</id><name>No apply url</name></position></workzag-jobs>"""

# urrly.breezy.hr/json
BREEZY = json.dumps([
    {"id": "36028fb8ea4f", "name": "AI Automation Engineer (Remote - U.S.)",
     "url": "https://urrly.breezy.hr/p/36028fb8ea4f-ai-automation-engineer-remote-u-s",
     "published_date": "2026-10-19T17:49:10.246Z",
     "location": {"name": "Beverly Hills, CA", "is_remote": True},
     "company": {"name": "Urrly", "friendly_id": "urrly"}},
    {"id": "x", "name": "", "url": "https://urrly.breezy.hr/p/x"},
])

# clearspace.bamboohr.com/careers/list
BAMBOO = json.dumps({"meta": {"totalCount": 2}, "result": [
    {"id": "31", "jobOpeningName": "Senior Product/Quality Assurance Engineer (Luxembourg)",
     "departmentId": None, "employmentStatusLabel": "Full-Time",
     "location": {"city": "Luxembourg", "state": None}, "isRemote": None},
    {"id": "32", "jobOpeningName": "Support Engineer", "location": {"city": None, "state": None},
     "isRemote": True},
]})

# api.rippling.com/.../board/steno-careers-page/jobs (a role in several places repeats its uuid)
RIPPLING = json.dumps([
    {"uuid": "163de179-1c5a-4b89-b3b7-82f7c30586af", "name": "Account Executive (Atlanta Metro, GA)",
     "department": {"id": "GTM", "label": "GTM"},
     "url": "https://ats.rippling.com/steno-careers-page/jobs/163de179-1c5a-4b89-b3b7-82f7c30586af",
     "workLocation": {"label": "Remote (United States)", "id": "Remote (United States)"}},
    {"uuid": "163de179-1c5a-4b89-b3b7-82f7c30586af", "name": "Account Executive (Atlanta Metro, GA)",
     "url": "https://ats.rippling.com/steno-careers-page/jobs/163de179-1c5a-4b89-b3b7-82f7c30586af",
     "workLocation": {"label": "Atlanta, GA"}},
])

# api.gem.com/job_board/v0/modular/job_posts/
GEM = json.dumps([
    {"absolute_url": "https://jobs.gem.com/modular/4606150005", "content": "<h3>About Modular</h3>",
     "created_at": "2025-09-05T22:50:15.000Z", "first_published_at": "2025-09-05T22:59:09.000Z",
     "id": "4606150005", "location": {"name": "United States - Remote"},
     "title": "Principal Mojo Libraries Engineer"},
    {"id": "2", "title": "No URL"},
])

# carto.pinpointhq.com/postings.json
PINPOINT = json.dumps({"data": [
    {"id": "617514", "title": "Solutions Engineer",
     "url": "https://carto.pinpointhq.com/en/postings/0f0c36c8-0aaf-4060-9765-4ef8a538c2e9",
     "description": "<div>Spatial analytics</div>", "key_responsibilities": "<div>Demo</div>",
     "skills_knowledge_expertise": "<ul><li>Communication</li></ul>",
     "location": {"city": "New York", "name": "USA", "province": "New York"}},
]})


class ParserTests(unittest.TestCase):
    def test_personio(self):
        r = na.parse("personio", PERSONIO, "jobleads")
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["title"], "AI Engineer (Search & Matching) - fully remote within Germany (m/f/d)")
        self.assertEqual(r[0]["url"], "https://jobleads.jobs.personio.de/job/2730769")
        self.assertEqual((r[0]["company"], r[0]["location"], r[0]["job_id"]), ("JobLeads GmbH", "Remote DE", "2730769"))
        self.assertTrue(r[0]["posted_at"].startswith("2026-07-27"))

    def test_personio_cdata_description_and_skips(self):
        r = na.parse("personio", PERSONIO_DESC)
        self.assertEqual(len(r), 1)  # the item without applyUrl is dropped
        self.assertIn("<h3>Our Vision</h3><p>People come first.</p>", r[0]["description"])
        self.assertIn("Fluent German", r[0]["description"])

    def test_breezy(self):
        r = na.parse("breezy", BREEZY)
        self.assertEqual(len(r), 1)  # titleless row dropped
        self.assertEqual((r[0]["location"], r[0]["company"], r[0]["description"]), ("Beverly Hills, CA (Remote)", "Urrly", ""))  # its is_remote flag

    def test_bamboohr_builds_own_url(self):
        r = na.parse("bamboohr", BAMBOO, "clearspace")
        self.assertEqual(r[0]["url"], "https://clearspace.bamboohr.com/careers/31")
        self.assertEqual(r[0]["location"], "Luxembourg")
        self.assertEqual(r[1]["location"], "Remote")
        self.assertEqual(na.parse("bamboohr", BAMBOO), [])  # no slug, no URL: nothing invented

    def test_rippling_dedupes_by_uuid(self):
        r = na.parse("rippling", RIPPLING)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["location"], "Remote (United States)")

    def test_gem(self):
        r = na.parse("gem", GEM)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["url"], "https://jobs.gem.com/modular/4606150005")
        self.assertEqual(r[0]["posted_at"], "2025-09-05T22:59:09.000Z")
        self.assertEqual(r[0]["description"], "<h3>About Modular</h3>")

    def test_pinpoint(self):
        r = na.parse("pinpoint", PINPOINT)
        self.assertEqual(r[0]["location"], "New York, New York, USA")
        self.assertIn("Spatial analytics", r[0]["description"])
        self.assertIn("Communication", r[0]["description"])
        self.assertEqual(r[0]["posted_at"], "")

    def test_garbage_and_wrong_shapes_give_empty(self):
        for v in na.VENDORS:
            for body in ("", "not json <", "{}", "[]", "null", '"x"', "[1,2]"):
                self.assertEqual(na.parse(v, body, "s"), [], (v, body))

    def test_dtd_refused(self):
        evil = ('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "boom">]><workzag-jobs><position>'
                '<name>&a;</name><applyUrl>https://x.jobs.personio.de/job/1</applyUrl></position></workzag-jobs>')
        self.assertEqual(na.parse("personio", evil), [])
        with self.assertRaises(na.ET.ParseError):
            na._parse_xml(evil)


class DetectTests(unittest.TestCase):
    def test_detect(self):
        cases = {
            "https://docuware.jobs.personio.de/": ("personio", "docuware"),
            "https://Cardmarket.jobs.personio.com/?language=en": ("personio", "cardmarket:com"),
            "https://urrly.breezy.hr/p/36028fb8ea4f-x": ("breezy", "urrly"),
            "https://clearspace.bamboohr.com/careers/31": ("bamboohr", "clearspace"),
            "https://ats.rippling.com/steno-careers-page/jobs": ("rippling", "steno-careers-page"),
            "https://ats.rippling.com/en-CA/astra/jobs": ("rippling", "astra"),
            "https://jobs.gem.com/modular": ("gem", "modular"),
            "https://carto.pinpointhq.com/en/postings/abc": ("pinpoint", "carto"),
        }
        for url, want in cases.items():
            self.assertEqual(na.detect_vendor(url), want, url)

    def test_detect_rejects_vendor_own_hosts_and_others(self):
        for url in ("https://jobs.breezy.hr/", "https://www.bamboohr.com/careers/", "https://www.pinpointhq.com/about",
                    "https://boards.greenhouse.io/x", "", "https://example.com/careers"):
            self.assertIsNone(na.detect_vendor(url), url)

    def test_feed_and_board_urls(self):
        self.assertEqual(na.feed_url("personio", "docuware"), "https://docuware.jobs.personio.de/xml")
        self.assertEqual(na.feed_url("personio", "cardmarket:com"), "https://cardmarket.jobs.personio.com/xml")
        self.assertEqual(na.feed_url("gem", "modular"), "https://api.gem.com/job_board/v0/modular/job_posts/")
        self.assertEqual(na.feed_url("rippling", "astra"),
                         "https://api.rippling.com/platform/api/ats/v1/board/astra/jobs")
        self.assertEqual(na.feed_url("bamboohr", "clearspace"), "https://clearspace.bamboohr.com/careers/list")
        self.assertEqual(na.board_url("rippling", "astra"), "https://ats.rippling.com/astra/jobs")
        self.assertEqual(na.board_url("personio", "cardmarket:com"), "https://cardmarket.jobs.personio.com/")
        sample = {"talentio": "acme/homes/1"}   # a Talentio board is a company's numbered "home"
        for v in na.VENDORS:
            slug = sample.get(v, "acme")
            self.assertTrue(na.feed_url(v, slug).startswith("https://"))
            self.assertEqual(na.detect_vendor(na.board_url(v, slug)), (v, slug))


if __name__ == "__main__":
    unittest.main()
