"""TCS iBegin next API: token handshake, paging, links; 403 stops without a browser fallback."""
import asyncio
import sys
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
import scraper  # noqa: E402

ROW = lambda i, t: {"id": f"{i}J", "title": t, "location": "Bengaluru", "skills": ["Java"]}  # noqa: E731


def server(forbid=False):
    seen = []

    def h(req):
        seen.append((req.method, req.url.path, req.headers.get("next-xsrf-token"), req.headers.get("origin")))
        if req.url.path.endswith("/api/ready/config"):
            return httpx.Response(200, json={"appReady": True}, headers={"x-next-xsrf-token": "tok"})
        if forbid or req.headers.get("next-xsrf-token") != "tok":
            return httpx.Response(403, json={"status": 403})
        import json
        pg = json.loads(req.content)["page"]
        rows = [ROW(1, "Java Developer"), ROW(2, "Software Engineer")] if pg == 1 else [ROW(3, "Data Engineer")]
        return httpx.Response(200, json={"payload": {"content": rows, "totalElements": 3, "last": pg == 2}})
    return h, seen


class T(unittest.TestCase):
    def run_scrape(self, forbid=False):
        h, seen = server(forbid)
        s = scraper.TcsIbeginScraper(None)
        orig = httpx.AsyncClient

        class C(orig):
            def __init__(self, *a, **k):
                k.pop("event_hooks", None)
                super().__init__(*a, transport=httpx.MockTransport(h), **k)
        httpx.AsyncClient = C
        try:
            async def go():
                scraper.no_fallback_ctx.set(False)
                return await s._scrape_next({"id": "tcs", "name": "TCS"}), scraper.no_fallback_ctx.get()
            return (*asyncio.run(go()), seen)
        finally:
            httpx.AsyncClient = orig

    def test_pages_and_links(self):
        jobs, _, seen = self.run_scrape()
        self.assertEqual(len(jobs), 3)
        self.assertEqual(jobs[0].url, "https://ibegin.tcsapps.com/candidate/next/en-IN/jobs/1J")
        self.assertEqual([x[1] for x in seen].count("/candidate/next/api/en-IN/search/jobs"), 2)
        self.assertTrue(all(x[3] == "https://ibegin.tcsapps.com" for x in seen if x[0] == "POST"))

    def test_403_stops_no_fallback(self):
        jobs, nofb, _ = self.run_scrape(forbid=True)
        self.assertIsNone(jobs)
        self.assertTrue(nofb)


if __name__ == "__main__":
    unittest.main()
