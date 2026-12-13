"""Crawl conduct: identifying UA, robots.txt enforcement, Crawl-delay, allowlist, no stealth.
No network: robots files are seeded into the policy cache."""
import asyncio
import os
import re
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import crawl_policy as cp  # noqa: E402
import httpx  # noqa: E402

SCRAPER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def seed(host, robots_txt, scheme="https"):
    rp = None
    if robots_txt is not None:
        rp = cp.Robots9309()
        rp.parse(robots_txt.splitlines())
    cp._cache[f"{scheme}://{host}"] = (time.monotonic(), rp)


class Robots(unittest.TestCase):
    def setUp(self):
        cp._cache.clear()
        cp._next_slot.clear()

    def test_disallow_all_blocks(self):
        seed("blocked.example", "User-agent: *\nDisallow: /")
        self.assertFalse(cp.is_allowed("https://blocked.example/jobs"))

    def test_specific_path_and_our_own_agent(self):
        seed("a.example", "User-agent: *\nDisallow: /private\n\nUser-agent: EmployedBot\nDisallow: /nope")
        self.assertTrue(cp.is_allowed("https://a.example/private/x"))   # our group wins
        self.assertFalse(cp.is_allowed("https://a.example/nope"))

    def test_missing_robots_allows(self):
        seed("none.example", None)
        self.assertTrue(cp.is_allowed("https://none.example/anything"))

    def test_allowlisted_host_skips_disallow(self):
        seed("api.smartrecruiters.com", "User-agent: *\nDisallow: /")
        self.assertTrue(cp.is_allowed("https://api.smartrecruiters.com/v1/companies/x/postings"))

    def test_robots_txt_itself_always_allowed(self):
        seed("blocked.example", "User-agent: *\nDisallow: /")
        self.assertTrue(cp.is_allowed("https://blocked.example/robots.txt"))

    def test_crawl_delay_read_and_capped(self):
        seed("slow.example", "User-agent: *\nCrawl-delay: 2")
        self.assertEqual(cp.crawl_delay("https://slow.example/x"), 2.0)
        seed("huge.example", "User-agent: *\nCrawl-delay: 9999")
        self.assertEqual(cp.crawl_delay("https://huge.example/x"), cp.MAX_CRAWL_DELAY)

    def test_crawl_delay_spaces_requests(self):
        seed("slow.example", "User-agent: *\nCrawl-delay: 5")
        self.assertEqual(cp._reserve("https://slow.example/a"), 0.0)
        self.assertGreater(cp._reserve("https://slow.example/b"), 4.0)

    def test_httpx_hook_raises_before_sending(self):
        seed("blocked.example", "User-agent: *\nDisallow: /")
        sent = []

        def handler(request):
            sent.append(request)
            return httpx.Response(200)

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler),
                                         event_hooks={"request": [cp.request_hook]}) as c:
                await c.get("https://blocked.example/jobs")
        with self.assertRaises(cp.RobotsDisallowed):
            asyncio.run(go())
        self.assertEqual(sent, [])

    def test_host_concurrency_cap(self):
        from unittest import mock
        live = peak = 0

        async def fake(self_, request):
            nonlocal live, peak
            live += 1
            peak = max(peak, live)
            await asyncio.sleep(0.02)
            live -= 1
            return httpx.Response(200)

        async def go():
            cp._host_sems.clear()
            with mock.patch.object(cp, "HOST_CONCURRENCY", 2),                     mock.patch.object(httpx.AsyncHTTPTransport, "handle_async_request", fake):
                async with httpx.AsyncClient(transport=cp.PoliteTransport()) as c:
                    await asyncio.gather(*[c.get("https://capped.example/x") for _ in range(8)])
        asyncio.run(go())
        self.assertEqual(peak, 2)

    def test_check_sync_raises(self):
        seed("blocked.example", "User-agent: *\nDisallow: /")
        with self.assertRaises(cp.RobotsDisallowed):
            cp.check_sync("https://blocked.example/api")


class Conduct(unittest.TestCase):
    """Source-level guards so the public /bot claims stay true."""

    def test_ua_identifies_us(self):
        self.assertIn("EmployedBot", cp.BOT_UA)
        self.assertIn("https://jobs.guaqai.me/bot", cp.BOT_UA)
        self.assertNotIn("Chrome", cp.BOT_UA)

    def _source(self, name):
        with open(os.path.join(SCRAPER, name), encoding="utf-8") as f:
            return f.read()

    def test_no_browser_spoofing_ua_in_ingestion_code(self):
        for name in ("scraper.py", "target_resolver.py", "repair_targets.py", "discover_targets.py",
                     "discover_ats_tenants.py", "verify_targets.py", "refresh_postings.py"):
            self.assertIsNone(re.search(r"Mozilla/5\.0|Chrome/\d", self._source(name)), name)

    def test_shared_client_and_playwright_go_through_policy(self):
        src = self._source("scraper.py")
        self.assertIn('event_hooks={"request": [crawl_policy.request_hook]}', src)
        self.assertNotRegex(src, r"await page\.goto\(")
        self.assertIn("crawl_policy.PoliteTransport(", src)

    def test_bot_page_is_published(self):
        from legal_pages import LEGAL_PAGES
        text = " ".join(t for _, t in LEGAL_PAGES["bot"]["blocks"])
        self.assertIn(cp.BOT_UA, text)


class DisallowLogging(unittest.TestCase):
    def test_a_blocked_host_warns_once_then_drops_to_debug(self):
        import unittest.mock as m
        cp._warned_hosts.clear()
        with m.patch.object(cp.log, "warning") as w, m.patch.object(cp.log, "debug") as d:
            cp._note_disallowed("https://blocked.example/a")
            cp._note_disallowed("https://blocked.example/b")
            cp._note_disallowed("https://other.example/a")
        self.assertEqual(w.call_count, 2)
        self.assertEqual(d.call_count, 1)


if __name__ == "__main__":
    unittest.main()
