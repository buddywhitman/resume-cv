"""The employer's own workplace type decides remote, hybrid or on-site (#86).

Ashby sends `isRemote: true` on hybrid roles, and no reader looked at the field beside it that says "Hybrid", so most
hybrid roles on Ashby boards were offered as remote to people in every city."""
import asyncio
import json
import unittest

import niche_ats
import scraper
from hierarchical_tagger import classify_work_arrangement, with_workplace, workplace_type


class _Client:
    def __init__(self, payload):
        self.payload = payload

    async def get(self, *a, **k):
        payload = self.payload

        class R:
            status_code, headers, text = 200, {}, json.dumps(payload)

            def raise_for_status(self):
                pass

            def json(self):
                return payload
        return R()

    post = get


def read(cls, target, payload):
    jobs = asyncio.run(cls(_Client(payload)).scrape({"id": "acme", "name": "Acme", **target}))
    return [(j.location, j.work_arrangement) for j in jobs]


class TheBoardsOwnField(unittest.TestCase):
    def test_every_spelling(self):
        for raw, want in (("Hybrid", "hybrid"), ("ORA_HYBRID", "hybrid"), ("Hybrid Job", "hybrid"), ("OnSite", "on_site"),
                          ("ORA_ON_SITE", "on_site"), ("onsite", "on_site"), ("In Office", "on_site"), ("Remote", "remote"),
                          ("remote_local", "remote"), ("remote-location", "remote"), ("unspecified", ""), ("", ""), (None, ""),
                          ("Not Remote", ""), ("Remote Eligible", ""), ("Flexible", "")):
            self.assertEqual(workplace_type(raw), want, raw)

    def test_it_goes_on_the_main_place_once(self):
        self.assertEqual(with_workplace("Austin, TX; Denver, CO", "Hybrid"), "Austin, TX (Hybrid); Denver, CO")
        self.assertEqual(with_workplace("San Francisco, CA (Hybrid)", "hybrid"), "San Francisco, CA (Hybrid)")
        self.assertEqual(with_workplace("Remote - US", "remote"), "Remote - US")
        self.assertEqual(with_workplace("", "remote"), "Remote")
        self.assertEqual(with_workplace("", "hybrid"), "", "a mode is not a place")

    def test_it_beats_the_words_around_it(self):
        perk = "We offer a WFH policy and fully remote weeks in August."
        self.assertEqual(classify_work_arrangement("Engineer", "Austin, TX (On-site)", perk), "on_site")
        self.assertEqual(classify_work_arrangement("Remote Sensing Engineer", "Austin, TX (On-site)"), "on_site")
        self.assertEqual(classify_work_arrangement("Engineer", "San Francisco, CA (Hybrid) (Remote)"), "hybrid")

    def test_ashby_is_remote_flag_is_not_the_workplace_type(self):
        text = "You will build software with our platform team and own services end to end. " * 5
        rows = [{"id": str(i), "title": "Software Engineer", "jobUrl": f"https://jobs.ashbyhq.com/acme/{i}", "location": "New York, NY",
                 "isListed": True, "descriptionPlain": text, **extra} for i, extra in enumerate((
                     {"isRemote": True, "workplaceType": "Hybrid"}, {"isRemote": True, "workplaceType": "Remote"},
                     {"isRemote": False, "workplaceType": "OnSite"}, {"isRemote": True, "workplaceType": None}, {"isRemote": None}))]
        self.assertEqual(read(scraper.AshbyScraper, {"ashby_slug": "acme"}, {"jobs": rows}), [
            ("New York, NY (Hybrid)", "hybrid"), ("New York, NY (Remote)", "remote"), ("New York, NY (On-site)", "on_site"),
            ("New York, NY (Remote)", "remote"), ("New York, NY", "unspecified")])

    def test_lever(self):
        rows = [{"id": str(i), "text": "Software Engineer", "hostedUrl": f"https://jobs.lever.co/acme/{i}", "workplaceType": w,
                 "categories": {"location": "Paris, France"}, "descriptionPlain": "Build our product."}
                for i, w in enumerate(("hybrid", "onsite", "remote", "unspecified"))]
        self.assertEqual([m for _, m in read(scraper.LeverScraper, {"lever_slug": "acme"}, rows)],
                         ["hybrid", "on_site", "remote", "unspecified"])

    def test_recruitee(self):
        offer = {"status": "published", "title": "Software Engineer", "city": "Utrecht", "country": "Netherlands", "description": "x"}
        rows = [{**offer, "id": i, "careers_url": f"https://acme.recruitee.com/o/{i}", **f} for i, f in enumerate((
            {"remote": False, "hybrid": True, "on_site": True}, {"remote": False, "hybrid": False, "on_site": True}, {"remote": True}))]
        got = scraper.RecruiteeScraper.parse({"offers": rows}, {"id": "acme", "name": "Acme"})
        self.assertEqual([j.work_arrangement for j in got], ["hybrid", "on_site", "remote"])

    def test_small_vendors(self):
        bamboo = {"result": [{"id": i, "jobOpeningName": "Engineer", "location": {"city": "Lagos"} if t != "1" else {}, "locationType": t}
                             for i, t in enumerate("012")]}
        self.assertEqual([r["location"] for r in niche_ats.parse_bamboohr(json.dumps(bamboo), "acme")],
                         ["Lagos (On-site)", "Remote", "Lagos (Hybrid)"])
        breezy = [{"id": "1", "name": "Engineer", "url": "https://acme.breezy.hr/p/1",
                   "location": {"name": "Boston, MA", "is_remote": True, "remote_details": {"value": "hybrid"}}}]
        self.assertEqual(niche_ats.parse_breezy(json.dumps(breezy))[0]["location"], "Boston, MA (Hybrid)")
        pin = {"data": [{"id": 1, "title": "Engineer", "url": "https://acme.pinpointhq.com/1", "location": {"city": "Leeds"},
                         "workplace_type": "onsite"}]}
        self.assertEqual(niche_ats.parse_pinpoint(json.dumps(pin))[0]["location"], "Leeds (On-site)")


class WhatTheTextSays(unittest.TestCase):
    """For the boards with no such field. Real wordings from 430 Lever and Ashby boards, whose field gave the answer."""
    WORDS = {
        "on_site": ("Work location: In person", "Workplace type: On-site", "Lieu de travail : sur site", "Arbeitsort: vor Ort", "#LI-Onsite",
                    "San Francisco, CA | 5 days / week in-office", "Location: Culver City (onsite).", "On-site presence required",
                    "be in our new downtown Nashville, TN office five days a week", "Work is performed in a warehouse environment",
                    "This is a hospital-based role"),
        "hybrid": ("Workplace type: Hybrid", "#LI-Hybrid", "#LI - hybrid #REQ5", "This role is hybrid. You will live near the office.", "You may work from home up to two days a week", "on average one day of remote work per week",
                   "work from home 2 days per week", "2 jours de télétravail par semaine", "zwei Tage Homeoffice pro Woche",
                   "we ask for three days a week in our London office", "required to be in office 4 days/week (Mon-Thurs)",
                   "You will work on-site at Fort Carson, Colorado, three days per week", "up to 40 % remote", "a hybrid remote role"),
        "remote": ("Work Location: Remote", "#LI-Remote", "We are a fully distributed team", "You will work remotely from Europe",
                   "This is a work from home position", "télétravail complet", "trabajo remoto", "You can work from anywhere"),
        "unspecified": ("WFH stipend", "Work From Home Allowance", "we value the flexibility of remote working", "Some team members work remotely",
                        "work from anywhere for 4 weeks a year", "We can't accommodate remote-based interns", "not eligible for full-time remote work",
                        "if you need a remote or hybrid schedule, this is not it", "This isn't a remote role", "Remote Patient Monitoring",
                        "a cloud-native, hybrid environment spanning Kubernetes", "Experience managing remote teams",
                        "a fully remote exercise to evaluate your skills", "in-person work affords more creative outcomes",
                        "You like to work remotely", "We have an onsite gym and onsite parking"),
    }

    def test_words(self):
        for want, texts in self.WORDS.items():
            for text in texts:
                self.assertEqual(classify_work_arrangement("Analyst", "", text), want, text)


if __name__ == "__main__":
    unittest.main()
