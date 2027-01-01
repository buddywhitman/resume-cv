"""A "Remote" role is often open to one country's residents. Its own page says which."""
import asyncio
import json
import unittest

import scraper
from custom_site import jsonld_location, remote_places
from scraper import JobPosting, apply_locations, clearance_country_scope, page_remote_places, title_country_scope


def markup(need, kind="TELECOMMUTE"):
    return {"@type": "JobPosting", "jobLocationType": kind, "applicantLocationRequirements": need}


def country(name):
    return {"@type": "Country", "name": name}


def post(title, desc="", loc="Remote"):
    return JobPosting(target_id="x", company="Acme", title=title, url="https://acme.applytojob.com/apply/Ab12Cd/x", location=loc,
                      description=desc)


class Markup(unittest.TestCase):
    def test_codes_and_names(self):
        self.assertEqual(remote_places(markup(country("PH"))), ["Remote (Philippines)"])
        self.assertEqual(remote_places(markup([country("US"), country("Canada")])), ["Remote (United States)", "Remote (Canada)"])
        self.assertEqual(remote_places(markup(country("GB"))), ["Remote (United Kingdom)"])

    def test_nothing_usable_says_nothing(self):
        for need in (None, [], country(""), country("Anywhere"), country("ZZ"), [country(c) for c in "US CA MX PE BR AR CL CO IN".split()]):
            self.assertEqual(remote_places(markup(need)), [], need)
        self.assertEqual(remote_places(markup(country("PH"), kind="")), [])
        self.assertEqual(jsonld_location(markup(None)), "Remote")
        self.assertEqual(jsonld_location(markup(country("MX"))), "Remote (Mexico)")

    def test_read_from_a_page(self):
        page = '<script type="application/ld+json">%s</script>'
        self.assertEqual(page_remote_places(page % json.dumps({"@type": "Organization"}) + page % json.dumps(markup(country("SV")))),
                         ["Remote (El Salvador)"])
        self.assertEqual(page_remote_places(page % '{"applicantLocationRequirements": broken'), [])


class Applied(unittest.TestCase):
    def test_bare_remote_takes_the_country(self):
        j = post("QA Administrator")
        self.assertEqual(j.location_scope, "remote")
        self.assertTrue(apply_locations(j, ["Remote (Philippines)"]))
        j.enrich()
        self.assertEqual((j.location_scope, j.location_scopes, j.work_arrangement), ("ph", ["ph"], "remote"))

    def test_a_place_already_named_stays(self):
        for loc in ("Remote (India)", "Austin, TX", "Remote, Europe"):
            j = post("Engineer", loc=loc)
            self.assertFalse(apply_locations(j, ["Remote (Philippines)"]), loc)
        self.assertFalse(apply_locations(post("Engineer"), ["Austin, TX"]))
        self.assertFalse(apply_locations(post("Engineer", loc="5 Locations"), ["Remote (Mexico)"]))

    def test_a_bulk_board_reads_only_its_new_remote_roles(self):
        jobs = [JobPosting(target_id="x", company="A", title=title, url=f"https://a.applytojob.com/apply/{title.split()[0]}", location=loc)
                for title, loc in (("Payroll Clerk", "Remote"), ("Office Clerk", "Austin, TX"), ("Sales Manager", "Remote"),
                                   ("Staff Nurse", "Remote (Mexico)"))]
        for j in jobs:
            j.compute_fingerprint()
        read = []

        async def fetch(client, job, target=None):
            read.append(job.title)
            return "", ["Remote (Mexico)"]
        real, scraper.fetch_posting = scraper.fetch_posting, fetch
        try:
            n = asyncio.run(scraper.backfill_descriptions(None, jobs, {jobs[2].fingerprint}, {"id": "x", "scrape_method": "jazzhr_api"}))
        finally:
            scraper.fetch_posting = real
        self.assertEqual((read, n, jobs[0].location_scope), (["Payroll Clerk"], 1, "mx"))


class Words(unittest.TestCase):
    def test_a_country_at_the_end_of_the_title(self):
        for title, scope in {"Drug Screening Specialist - Philippines": "ph", "Account Executive – UK": "uk", "Nurse | Remote India": "india",
                             "Engineer - Java": "", "Designer - Jordan Brand": "", "Philippines": "", "Lead - EMEA": ""}.items():
            self.assertEqual(title_country_scope(title), scope, title)

    def test_a_clearance_names_its_country(self):
        for text, scope in {"DoD SkillBridge Intern": "us", "Active TS/SCI required.": "us", "Must be a U.S. citizen.": "us",
                            "SC clearance required.": "uk", "NV1 required.": "au", "We welcome U.S. citizens and visa holders.": "",
                            "TS/SCI or DV clearance": ""}.items():
            self.assertEqual(clearance_country_scope(text), scope, text)
        self.assertEqual(post("DoD SkillBridge Intern (CNO Developer)").location_scope, "us")
        self.assertEqual(post("Engineer", "Active TS/SCI required.", "Berlin, Germany").location_scope, "de")


if __name__ == "__main__":
    unittest.main()
