"""The India-only Amazon target passes its server-side country filter and its own page cap."""
import asyncio
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scraper as S


class FakeResp:
    def __init__(self, data): self._d = data
    def raise_for_status(self): pass
    def json(self): return self._d


class FakeClient:
    def __init__(self): self.calls = []
    async def get(self, url, params=None, timeout=None):
        self.calls.append(dict(params))
        n = params["offset"]
        jobs = [{"title": f"Software Engineer {n + i}", "job_path": f"/en/jobs/{n + i}/x",
                 "normalized_location": "Bengaluru, Karnataka, IND", "id_icims": str(n + i),
                 "description": "Build services in Java.", "basic_qualifications": "BS"}
                for i in range(100)]
        return FakeResp({"hits": 5000, "jobs": jobs})


class AmazonIndia(unittest.TestCase):
    def test_params_and_cap(self):
        t = [x for x in json.load(open(os.path.join(os.path.dirname(S.__file__), "targets.json"),
                                       encoding="utf-8")) if x["id"] == "amazon-india"][0]
        self.assertEqual(t["scrape_method"], "amazon_api")
        c = FakeClient()
        t = dict(t, max_pages=3)
        jobs = asyncio.run(S.AmazonScraper(c).scrape(t))
        self.assertEqual(len(c.calls), 3)
        self.assertTrue(all(call["normalized_country_code[]"] == "IND" for call in c.calls))
        self.assertTrue(jobs and all("IND" in j.location for j in jobs))

    def test_default_target_unchanged(self):
        c = FakeClient()
        asyncio.run(S.AmazonScraper(c).scrape({"id": "amazon", "name": "Amazon"}))
        self.assertEqual(len(c.calls), S.AmazonScraper.MAX_PAGES)
        self.assertNotIn("normalized_country_code[]", c.calls[0])


if __name__ == "__main__":
    unittest.main()
