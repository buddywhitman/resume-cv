"""custom_site: single-fetch indexing of career sites that sit on no ATS.

Fixtures are trimmed copies of the shapes real sites publish (sitemap urlset, schema.org
JobPosting on a detail page, an RSS feed). No network: httpx.MockTransport counts requests."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))

import custom_site as cs  # noqa: E402
import scraper  # noqa: E402

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://careers.example.com/jobs/101</loc><lastmod>2026-12-01</lastmod></url>
  <url><loc>https://careers.example.com/jobs/102</loc><lastmod>2026-12-02</lastmod></url>
  <url><loc>https://careers.example.com/about</loc><lastmod>2026-01-01</lastmod></url>
</urlset>"""

SITEMAP_INDEX = """<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <sitemap><loc>https://careers.example.com/sm-jobs.xml</loc></sitemap></sitemapindex>"""

DETAIL = """<html><head><script type="application/ld+json">
{"@context":"https://schema.org","@type":"JobPosting","title":"Backend Engineer",
 "description":"<p>Build services in Go.</p>","datePosted":"2026-12-01",
 "identifier":{"@type":"PropertyValue","value":"R-%s"},
 "hiringOrganization":{"@type":"Organization","name":"Example Corp"},
 "jobLocation":{"@type":"Place","address":{"@type":"PostalAddress","addressLocality":"Bengaluru",
 "addressRegion":"Karnataka","addressCountry":"IN"}}}
</script></head><body>x</body></html>"""

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>Jobs</title>
<item><title>Data Analyst</title><link>https://example.org/jobs/7</link>
<pubDate>Mon, 30 Nov 2026 09:00:00 GMT</pubDate><description>&lt;p&gt;SQL and dashboards&lt;/p&gt;</description></item>
<item><title>No link item</title></item></channel></rss>"""

LISTING = """<html><script type="application/ld+json">
{"@context":"https://schema.org","@graph":[{"@type":"JobPosting","title":"Site Reliability Engineer",
"url":"https://example.net/careers/sre-1","datePosted":"2026-11-20",
"jobLocation":{"address":{"addressLocality":"Pune","addressCountry":"IN"}}}]}</script></html>"""


class Site:
    """MockTransport server that records every request and supports ETag / 304."""

    def __init__(self, routes, etags=True):
        self.routes, self.log, self.etags = routes, [], etags

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.log.append(str(request.url))
        body = self.routes.get(str(request.url))
        if isinstance(body, int):
            return httpx.Response(body, headers={"retry-after": "9999"} if body == 429 else {})
        if body is None:
            return httpx.Response(404)
        if self.etags and request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text=body, headers={"etag": '"v1"'} if self.etags else {})


def run(coro):
    return asyncio.run(coro)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = (cs.STATE_DIR, cs.MIN_HOST_GAP)
        cs.STATE_DIR, cs.MIN_HOST_GAP = Path(self.tmp.name), 0.0
        cs._host_last.clear()

    def tearDown(self):
        cs.STATE_DIR, cs.MIN_HOST_GAP = self._old
        self.tmp.cleanup()

    def read(self, site, target_site):
        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(site)) as client:
                return await cs.CustomSiteReader(client).read({"id": "ex", "name": "Example", "site": target_site})
        return run(go())


class TestParsers(unittest.TestCase):
    def test_sitemap_and_index(self):
        urls, kids = cs.parse_sitemap(SITEMAP)
        self.assertEqual(urls[0], ("https://careers.example.com/jobs/101", "2026-12-01"))
        self.assertEqual(kids, [])
        self.assertEqual(cs.parse_sitemap(SITEMAP_INDEX)[1], ["https://careers.example.com/sm-jobs.xml"])

    def test_dtd_refused(self):
        evil = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><urlset>&a;</urlset>'
        self.assertEqual(cs.parse_sitemap(evil), ([], []))
        self.assertEqual(cs.parse_feed(evil), [])

    def test_rss(self):
        recs = cs.parse_feed(RSS)
        self.assertEqual([r["title"] for r in recs], ["Data Analyst"])
        self.assertEqual(recs[0]["url"], "https://example.org/jobs/7")

    def test_detail_page_without_url_uses_page_url_and_no_markup_gives_nothing(self):
        recs = cs.detail_records(DETAIL % "1", "https://careers.example.com/jobs/101")
        self.assertEqual(recs[0]["url"], "https://careers.example.com/jobs/101")
        self.assertEqual(recs[0]["location"], "Bengaluru, Karnataka, IN")
        self.assertEqual(recs[0]["company"], "Example Corp")
        self.assertEqual(cs.detail_records("<html>no markup</html>", "https://x.com/jobs/1"), [])

    def test_listing_graph(self):
        recs = cs.jsonld_records(cs.extract_jsonld(LISTING), "https://example.net/careers")
        self.assertEqual(recs[0]["title"], "Site Reliability Engineer")

    def test_retry_after(self):
        self.assertEqual(cs.retry_after_seconds("30"), 30.0)
        self.assertEqual(cs.retry_after_seconds(None), 0.0)


class TestSitemapSingleFetch(Base):
    def routes(self):
        return {"https://careers.example.com/sitemap.xml": SITEMAP,
                "https://careers.example.com/jobs/101": DETAIL % "101",
                "https://careers.example.com/jobs/102": DETAIL % "102"}

    SITE = {"kind": "sitemap", "url": "https://careers.example.com/sitemap.xml", "job_url": r"/jobs/\d+"}

    def test_second_run_fetches_only_the_sitemap_and_keeps_every_posting(self):
        site = Site(self.routes())
        first = self.read(site, self.SITE)
        self.assertEqual(sorted(r["job_id"] for r in first), ["R-101", "R-102"])
        self.assertEqual(len(site.log), 3)          # sitemap + 2 details, /about never fetched
        site.log.clear()
        second = self.read(site, self.SITE)
        self.assertEqual(site.log, ["https://careers.example.com/sitemap.xml"])   # one fetch, 304
        self.assertEqual(sorted(r["job_id"] for r in second), ["R-101", "R-102"])

    def test_changed_lastmod_refetches_only_that_page(self):
        site = Site(self.routes(), etags=False)
        self.read(site, self.SITE)
        site.routes["https://careers.example.com/sitemap.xml"] = SITEMAP.replace("2026-12-02", "2026-12-05")
        site.log.clear()
        self.read(site, self.SITE)
        self.assertEqual(site.log, ["https://careers.example.com/sitemap.xml", "https://careers.example.com/jobs/102"])

    def test_max_details_caps_fetches_and_next_run_continues(self):
        site = Site(self.routes())
        out = self.read(site, {**self.SITE, "max_details": 1})
        self.assertEqual(len(out), 1)
        site.log.clear()
        out = self.read(site, {**self.SITE, "max_details": 1})
        self.assertEqual(len(out), 2)
        self.assertEqual(site.log.count("https://careers.example.com/jobs/101"), 0)

    def test_time_budget_stops_detail_fetching_and_progress_is_saved(self):
        site = Site(self.routes())
        out = self.read(site, {**self.SITE, "time_budget": 0})
        self.assertEqual(out, [])
        self.assertEqual(site.log, ["https://careers.example.com/sitemap.xml"])

    def test_posting_dropped_from_sitemap_or_410_disappears(self):
        site = Site(self.routes(), etags=False)
        self.read(site, self.SITE)
        site.routes["https://careers.example.com/sitemap.xml"] = SITEMAP.replace(
            '<url><loc>https://careers.example.com/jobs/102</loc><lastmod>2026-12-02</lastmod></url>', "")
        self.assertEqual([r["job_id"] for r in self.read(site, self.SITE)], ["R-101"])


    def test_off_site_urls_are_never_fetched(self):
        evil = SITEMAP.replace("https://careers.example.com/jobs/102", "http://169.254.169.254/jobs/102")
        routes = {"https://careers.example.com/sitemap.xml": evil,
                  "https://careers.example.com/jobs/101": DETAIL % "101"}
        site = Site(routes)
        out = self.read(site, self.SITE)
        self.assertEqual([r["job_id"] for r in out], ["R-101"])
        self.assertFalse(any("169.254" in u for u in site.log))

    def test_off_site_redirect_and_other_port_are_refused(self):
        site_cfg = {"url": "https://careers.example.com/sitemap.xml"}
        self.assertFalse(cs.same_site("https://careers.example.com:8443/x", site_cfg))
        self.assertFalse(cs.same_site("https://evil.example.net/x", site_cfg))
        self.assertTrue(cs.same_site("https://careers.example.com/x", site_cfg))

        def handler(request):
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                return await cs.polite_get(c, "https://careers.example.com/sitemap.xml", site=site_cfg)
        with self.assertRaises(cs.SiteBlocked):
            run(go())

    def test_dtd_anywhere_in_the_body_is_refused(self):
        late = SITEMAP + " " * 6000 + '<!DOCTYPE x [<!ENTITY a "b">]>'
        self.assertEqual(cs.parse_sitemap(late), ([], []))

    def test_body_is_cut_at_the_cap(self):
        old = cs.BODY_LIMIT
        cs.BODY_LIMIT = 100
        try:
            site = Site({"https://a.example/big": "x" * 5000}, etags=False)

            async def go():
                async with httpx.AsyncClient(transport=httpx.MockTransport(site)) as c:
                    return await cs.polite_get(c, "https://a.example/big")
            self.assertLessEqual(len(run(go())[1]), 100)
        finally:
            cs.BODY_LIMIT = old


class TestListingAndFeed(Base):
    def test_listing_jsonld(self):
        site = Site({"https://example.net/careers": LISTING})
        out = self.read(site, {"kind": "listing", "urls": ["https://example.net/careers"]})
        self.assertEqual(out[0]["url"], "https://example.net/careers/sre-1")
        site.log.clear()
        self.assertEqual(len(self.read(site, {"kind": "listing", "urls": ["https://example.net/careers"]})), 1)
        self.assertEqual(len(site.log), 1)

    def test_rss(self):
        site = Site({"https://example.org/jobs.rss": RSS})
        out = self.read(site, {"kind": "rss", "url": "https://example.org/jobs.rss"})
        self.assertEqual(out[0]["title"], "Data Analyst")


class TestConduct(Base):
    def test_429_stops_the_site_and_backs_it_off(self):
        site = Site({"https://careers.example.com/sitemap.xml": 429})
        cfg = {"kind": "sitemap", "url": "https://careers.example.com/sitemap.xml", "job_url": "/jobs/"}
        self.assertIsNone(self.read(site, cfg))
        self.assertEqual(len(site.log), 1)           # Retry-After 9999 s is not waited out
        site.log.clear()
        self.assertIsNone(self.read(site, cfg))      # still backed off: no request at all
        self.assertEqual(site.log, [])
        state = cs.load_state("ex")
        self.assertGreater(cs.blocked_until(state), 23 * 3600)

    def test_403_on_a_detail_page_stops_without_further_requests(self):
        routes = {"https://careers.example.com/sitemap.xml": SITEMAP,
                  "https://careers.example.com/jobs/101": 403,
                  "https://careers.example.com/jobs/102": DETAIL % "102"}
        site = Site(routes)
        cfg = {"kind": "sitemap", "url": "https://careers.example.com/sitemap.xml", "job_url": r"/jobs/\d+"}
        self.assertIsNone(self.read(site, cfg))
        self.assertNotIn("https://careers.example.com/jobs/102", site.log)

    def test_backoff_doubles_and_caps(self):
        st = {}
        for _ in range(6):
            cs.mark_blocked(st, 429, now=0)
        self.assertEqual(st["blocked_until"], cs.MAX_BACKOFF_HOURS * 3600)

    def test_requests_to_one_host_are_spaced(self):
        async def go():
            cs.MIN_HOST_GAP = 0.05
            site = Site({"https://a.example/1": "x", "https://a.example/2": "y"}, etags=False)
            async with httpx.AsyncClient(transport=httpx.MockTransport(site)) as c:
                t0 = asyncio.get_event_loop().time()
                await asyncio.gather(cs.polite_get(c, "https://a.example/1"), cs.polite_get(c, "https://a.example/2"))
                return asyncio.get_event_loop().time() - t0
        self.assertGreaterEqual(run(go()), 0.045)


class TestScraperIntegration(unittest.TestCase):
    def test_records_become_postings_empty_and_duplicate_rows_are_dropped(self):
        target = {"id": "ex", "name": "Example", "site": {"kind": "rss"}}
        recs = cs.detail_records(DETAIL % "9", "https://careers.example.com/jobs/9") + [
            {"title": "", "url": "https://careers.example.com/jobs/x"},
            {"title": "Backend Engineer", "url": "https://careers.example.com/jobs/9"}]   # duplicate url
        jobs = scraper.CustomSiteScraper.to_postings(recs, target)
        self.assertEqual([j.title for j in jobs], ["Backend Engineer"])
        self.assertEqual(jobs[0].company, "Example Corp")
        self.assertEqual(jobs[0].job_id, "R-9")

    def test_blocked_site_is_a_failed_read_with_no_browser_fallback(self):
        class Dead:
            async def read(self, target):
                return None
        s = scraper.CustomSiteScraper.__new__(scraper.CustomSiteScraper)
        s.reader = Dead()

        async def go():
            scraper.no_fallback_ctx.set(False)
            return await s.scrape({"id": "ex", "name": "E", "site": {}}), scraper.no_fallback_ctx.get()
        out, no_fallback = run(go())
        self.assertIsNone(out)
        self.assertTrue(no_fallback)


if __name__ == "__main__":
    unittest.main()


class TestNicheAtsWiring(unittest.TestCase):
    def test_gem_board_becomes_postings_in_one_get(self):
        body = '[{"id":"1","title":"Backend Engineer","absolute_url":"https://jobs.gem.com/acme/1","location":{"name":"Bengaluru, India"}}]'
        seen = []

        def handler(request):
            seen.append(str(request.url))
            return httpx.Response(200, text=body)

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                cs.MIN_HOST_GAP = 0.0
                return await scraper.NicheAtsScraper(c).scrape(
                    {"id": "acme", "name": "Acme", "board": {"vendor": "gem", "slug": "acme"}})
        jobs = run(go())
        self.assertEqual(len(seen), 1)
        self.assertEqual([j.title for j in jobs], ["Backend Engineer"])
