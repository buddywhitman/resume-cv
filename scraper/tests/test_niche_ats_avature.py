"""Avature reader (added 2027-01-03): niche_ats.parse_avature / avature_total (pure) and scraper.AvatureScraper's
paging loop (fake fetch, no network). Fixtures in tests/fixtures/niche_ats/avature_*: trimmed real listing pages
(first 3-5 results, share pop-ups, images and page chrome removed) and RSS feeds of Tesco, TSMC, Woolworths,
TotalEnergies and Omterra, fetched 2027-01-03."""
import asyncio
import contextvars
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import niche_ats  # noqa: E402

try:
    import httpx  # noqa: F401
    HAVE_HTTPX = True
except ImportError:
    HAVE_HTTPX = False

HERE = Path(__file__).resolve().parent / "fixtures" / "niche_ats"
KEYS = {"title", "url", "location", "posted_at", "description", "job_id", "company"}
parse_avature, avature_total = niche_ats.parse_avature, niche_ats.avature_total


def load(name):
    return (HERE / name).read_text(encoding="utf-8")


class Shape(unittest.TestCase):
    def check(self, recs, n):
        self.assertEqual(len(recs), n)
        for r in recs:
            self.assertEqual(set(r), KEYS)
            self.assertTrue(r["title"])
            self.assertTrue(r["url"].startswith("https://"))
            self.assertRegex(r["url"], r"/(JobDetail|FolderDetail)(/|\?jobId=)")
            self.assertNotIn("source=", r["url"])
            self.assertTrue(r["job_id"].isdigit())
            self.assertTrue(r["url"].rstrip("/").endswith(r["job_id"]))
        self.assertEqual(len({r["url"] for r in recs}), len(recs))


class HtmlListing(Shape):
    def test_tesco(self):
        text = load("avature_tesco.html")
        recs = parse_avature(text)
        self.check(recs, 5)
        self.assertEqual(recs[0]["title"], "Tesco Colleague - Evesham Elm Street")
        self.assertEqual(recs[0]["url"],
                         "https://careers.tesco.com/en_GB/careers/JobDetail/Tesco-Colleague-Evesham-Elm-Street/224466")
        self.assertEqual(recs[1]["location"], "Salisbury")
        self.assertEqual(recs[1]["company"], "Tesco UK")
        # Tesco lists only a closing date: no posted date, no description invented
        self.assertTrue(all(r["posted_at"] == "" and r["description"] == "" for r in recs))
        self.assertEqual(avature_total(text), 743)

    def test_tsmc_query_style_urls(self):
        text = load("avature_tsmc.html")
        recs = parse_avature(text)
        self.check(recs, 3)
        self.assertEqual(recs[1], {"title": "Accounting Associate",
                                   "url": "https://careers.tsmc.com/en_US/careers/JobDetail?jobId=346",
                                   "location": "Taiwan", "posted_at": "Mar 17, 2026", "description": "",
                                   "job_id": "346", "company": ""})
        self.assertEqual(avature_total(text), 797)

    def test_woolworths(self):
        text = load("avature_woolies.html")
        recs = parse_avature(text)
        self.check(recs, 3)
        self.assertEqual(recs[0]["location"], "Australia, VIC, Barnawartha")  # not list-item-locationSource
        self.assertEqual(recs[0]["posted_at"], "24-Dec-2026")
        self.assertEqual(recs[0]["company"], "Primary Connect")
        self.assertEqual(avature_total(text), 401)

    def test_totalenergies(self):
        text = load("avature_total.html")
        recs = parse_avature(text)
        self.check(recs, 3)
        self.assertEqual(recs[2]["company"], "TotalEnergies Integrated Power US, LLC")
        self.assertEqual(recs[0]["location"], "France")
        self.assertEqual(recs[0]["posted_at"], "02-01-2027")
        self.assertIsNone(avature_total(text))  # "999+": page until a page adds nothing

    def test_omterra_folder_list(self):
        text = load("avature_omterra.html")
        recs = parse_avature(text)
        self.check(recs, 3)
        self.assertEqual(recs[0]["location"], "Beijing, Beijing Shi, China")
        self.assertEqual(recs[0]["posted_at"], "31-Dec-2026")
        self.assertIsNone(avature_total(text))  # legend says "of <strong>999+</strong>"


class Total(unittest.TestCase):
    def legend(self, inner):
        return f'<div class="list-controls__text__legend" aria-label="x">{inner}</div>'

    def test_locales_and_separators(self):
        self.assertEqual(avature_total(self.legend("1-10 of 743 results")), 743)
        self.assertEqual(avature_total(self.legend("1-10 743")), 743)                 # hu_HU
        self.assertEqual(avature_total(self.legend("1 - 10 of 1,234 results")), 1234)
        self.assertEqual(avature_total(self.legend("1-10 sur 1 234 résultats")), 1234)
        self.assertEqual(avature_total(self.legend("1-10 von 1.234 Ergebnissen")), 1234)

    def test_unreadable_is_none(self):
        for t in ("", None, "<div>1-10 of 743</div>", self.legend("743 results"), self.legend("1-20 of 999+"),
                  self.legend("1-10 of results")):
            self.assertIsNone(avature_total(t), t)


class Rss(Shape):
    def test_tesco_rss(self):
        recs = parse_avature(load("avature_tesco_rss.xml"))
        self.check(recs, 5)
        self.assertEqual(recs[0]["title"], "Duty Pharmacy Manager - Eston P/T")
        self.assertEqual(recs[0]["posted_at"], "Thu, 27 Feb 2025 00:00:00 +0000")
        self.assertTrue(all(r["location"] == "" and r["company"] == "" for r in recs))
        self.assertTrue(all(r["description"] == "" for r in recs))  # " - 926404" is only a req number

    def test_duplicates_dropped(self):
        self.check(parse_avature(load("avature_total_rss.xml")), 3)

    def test_rss_description_kept_verbatim(self):
        recs = parse_avature(load("avature_omterra_rss.xml"))
        self.check(recs, 3)
        self.assertEqual(recs[0]["description"], "Hungary")
        self.assertEqual(recs[0]["location"], "")


class Garbage(unittest.TestCase):
    def test_empty_and_garbage(self):
        for bad in ("", "   ", None, 42, "not xml", "{}", "[]", "<html><body>no jobs</body></html>",
                    "<?xml version='1.0'?><rss><channel></channel></rss>",
                    "<?xml version='1.0'?><foo/>", "<rss><channel><item><title>x</title></item>",
                    '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "b">]><rss><channel/></rss>'):
            self.assertEqual(parse_avature(bad), [])

    def test_items_without_title_or_url_skipped(self):
        xml = ("<?xml version='1.0'?><rss><channel>"
               "<item><title></title><link>https://x.example/careers/JobDetail/A/1</link></item>"
               "<item><title>No link</title></item>"
               "<item><title>Relative</title><link>/careers/JobDetail/B/2</link></item>"
               "<item><title>Not a job</title><link>https://x.example/careers/Home</link></item>"
               "<item><title>Ok</title><link>https://x.example/careers/JobDetail/C/3</link></item>"
               "</channel></rss>")
        self.assertEqual([r["title"] for r in parse_avature(xml)], ["Ok"])
        html = ('<h3 class="article__header__text__title"><a href="/careers/JobDetail/A/1">Rel</a></h3>'
                '<h3 class="article__header__text__title"><a href="https://x.example/careers/JobDetail/B/2"> </a></h3>'
                '<h3 class="article__header__text__title"><a href="https://x.example/careers/JobDetail/C/3?source=rss">Ok</a></h3>')
        recs = parse_avature(html)
        self.assertEqual([(r["title"], r["url"]) for r in recs], [("Ok", "https://x.example/careers/JobDetail/C/3")])

    def test_not_a_niche_ats_vendor(self):
        # paged by scraper.AvatureScraper, never by the one-GET niche_ats reader
        self.assertNotIn("avature", niche_ats.VENDORS)


# --------------------------------------------------------------------------- paging loop (fake fetch)

BASE = "https://careers.example.com/en_GB/careers/SearchJobs"


def page_html(ids, total="12"):
    legend = (f'<div class="list-controls__text__legend">{ids[0] + 1 if ids else 0}-{ids[-1] + 1 if ids else 0} '
              f'of {total} results</div>') if total is not None else ""
    items = "".join(
        f'<article><h3 class="article__header__text__title"><a href="https://careers.example.com/en_GB/careers/'
        f'JobDetail/Software-Engineer-{i}/{1000 + i}?source=web">Software Engineer {i}</a></h3>'
        f'<span class="list-item-location">London</span></article>' for i in ids)
    return f"<html><body>{legend}{items}</body></html>"


def _scraper_module():
    try:
        import scraper
        return scraper
    except ImportError as e:   # httpx, psycopg2, playwright ... absent outside the scraper image
        raise unittest.SkipTest(f"scraper.py not importable here: {e}")


@unittest.skipUnless(HAVE_HTTPX, "httpx not installed")
class Paging(unittest.TestCase):
    def setUp(self):
        self.S = _scraper_module()
        self.urls = []

    def run_read(self, serve, target_extra=None, clock=None):
        """Run AvatureScraper.scrape with polite_get faked by serve(offset, size) -> text | Exception.
        Returns (jobs, incomplete reasons, no_fallback)."""
        S = self.S
        import urllib.parse as up

        async def fake_get(client, url, validators=None, accept="*/*", timeout=20.0, site=None, headers=None):
            self.urls.append(url)
            q = dict(up.parse_qsl(up.urlsplit(url).query))
            res = serve(int(q.get("jobOffset", q.get("folderOffset", 0))),
                        int(q.get("jobRecordsPerPage", q.get("folderRecordsPerPage", 0))))
            if isinstance(res, Exception):
                raise res
            return 200, res, {}

        target = {"id": "example", "name": "Example", "scrape_method": "avature_api", "scrape_url": BASE,
                  "avature": {"page_size": 5, "offset_param": "jobOffset", "size_param": "jobRecordsPerPage"}}
        target.update(target_extra or {})
        incomplete = []

        async def go():
            S.read_incomplete_ctx.set(incomplete)
            S.no_fallback_ctx.set(False)
            if clock is not None:
                S.read_clock_ctx.set(clock)
            jobs = await S.AvatureScraper(None).scrape(target)
            return jobs, S.no_fallback_ctx.get()

        with mock.patch.object(S.custom_site_reader, "polite_get", fake_get), \
                mock.patch.object(S, "is_eligible", lambda *a, **k: True):
            jobs, no_fb = contextvars.copy_context().run(asyncio.run, go())
        return jobs, incomplete, no_fb

    def test_pages_to_total_stepping_by_what_the_tenant_returns(self):
        # asked for 5, the tenant caps at 4: offsets 0, 4, 8; 12 of 12 -> stop without a 4th request
        jobs, incomplete, _ = self.run_read(lambda off, size: page_html(list(range(off, min(off + 4, 12)))))
        self.assertEqual(len(jobs), 12)
        self.assertEqual(len(self.urls), 3)
        self.assertEqual(self.urls[0], BASE + "/?jobRecordsPerPage=5&jobOffset=0")
        self.assertTrue(self.urls[1].endswith("jobOffset=4") and self.urls[2].endswith("jobOffset=8"))
        self.assertEqual(incomplete, [])
        self.assertEqual(jobs[0].url, "https://careers.example.com/en_GB/careers/JobDetail/Software-Engineer-0/1000")
        self.assertEqual((jobs[0].job_id, jobs[0].location), ("1000", "London"))

    def test_capped_total_pages_until_a_page_adds_nothing(self):
        # "999+": no total; a portal past its end repeats the last page -> no new URL -> stop, complete
        def serve(off, size):
            return page_html(list(range(off, off + 5)) if off < 10 else [5, 6, 7, 8, 9], total="999+")
        jobs, incomplete, _ = self.run_read(serve)
        self.assertEqual(len(jobs), 10)
        self.assertEqual(len(self.urls), 3)
        self.assertEqual(incomplete, [])

    def test_empty_board(self):
        jobs, incomplete, _ = self.run_read(lambda off, size: page_html([], total=None))
        self.assertEqual((jobs, incomplete, len(self.urls)), ([], [], 1))

    def test_later_page_failure_keeps_rows_and_marks_incomplete(self):
        def serve(off, size):
            return page_html(list(range(0, 5))) if off == 0 else RuntimeError("502 Bad Gateway")
        jobs, incomplete, _ = self.run_read(serve)
        self.assertEqual(len(jobs), 5)
        self.assertEqual(len(incomplete), 1)
        self.assertIn("offset 5", incomplete[0])

    def test_later_page_blocked_marks_incomplete(self):
        S = self.S

        def serve(off, size):
            return page_html(list(range(0, 5))) if off == 0 else S.custom_site_reader.SiteBlocked("429 from host")
        jobs, incomplete, no_fb = self.run_read(serve)
        self.assertEqual(len(jobs), 5)
        self.assertEqual(len(incomplete), 1)
        self.assertFalse(no_fb)

    def test_first_page_blocked_is_a_failed_read_without_fallback(self):
        S = self.S
        jobs, incomplete, no_fb = self.run_read(lambda off, size: S.custom_site_reader.SiteBlocked("403 from host"))
        self.assertIsNone(jobs)
        self.assertTrue(no_fb)

    def test_time_up_stops_after_first_page(self):
        S = self.S
        clock = (time.monotonic() - 1000.0, S.LoopLag.blocked, 100.0)   # 1000 s used of a 100 s limit
        jobs, incomplete, _ = self.run_read(lambda off, size: page_html(list(range(off, off + 5)), total="50"),
                                            clock=clock)
        self.assertEqual(len(jobs), 5)
        self.assertEqual(len(self.urls), 1)
        self.assertTrue(any("time limit" in r for r in incomplete))

    def test_cap_marks_incomplete(self):
        with mock.patch.object(self.S, "MAX_JOBS_PER_TARGET", 7):
            jobs, incomplete, _ = self.run_read(lambda off, size: page_html(list(range(off, off + 5)), total="50"))
        self.assertEqual(len(self.urls), 2)
        self.assertEqual(len(jobs), 10)
        self.assertTrue(any("capped" in r for r in incomplete))

    def test_folder_style_list_keeps_its_query(self):
        jobs, _, _ = self.run_read(
            lambda off, size: page_html(list(range(off, min(off + 5, 8))), total="8"),
            target_extra={"scrape_url": "https://jobs.example.org/en_US/jobs/Jobs?listFilterMode=1",
                          "avature": {"page_size": 20, "offset_param": "folderOffset",
                                      "size_param": "folderRecordsPerPage"}})
        self.assertEqual(len(jobs), 8)
        self.assertEqual(self.urls[0],
                         "https://jobs.example.org/en_US/jobs/Jobs/?listFilterMode=1&folderRecordsPerPage=20&folderOffset=0")
        self.assertTrue(self.urls[1].endswith("folderOffset=5"))

    def test_dispatched(self):
        import inspect
        self.assertIn('"avature_api": avature_scraper', inspect.getsource(self.S.scrape_target))
        self.assertIn("avature_api", self.S.CADENCE_METHODS)


if __name__ == "__main__":
    unittest.main()
