"""Each screen has a real URL, and Back moves between screens instead of leaving.

The app shell is one document with five screens. Without history entries it was also one
history entry, so Back from any tab left the site - a tester reported landing on Google
from the Profile tab - and no screen could be linked, bookmarked or reloaded in place.

Three things have to hold together, and each fails differently:
  * pushState on navigation, or Back leaves the site.
  * the server serving the shell on those paths, or a reload 404s - worse than the
    original bug, because it breaks a URL the user was invited to keep.
  * the client reading the path on load, or every deep link opens the feed.
"""
import asyncio
import os
import socket
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ServerCase(unittest.TestCase):
    """One dashboard process per class.

    The server's output goes to DEVNULL, never an unread PIPE. The hangs this suite used
    to show ("networkidle never arrives", HTTP checks stalling after a browser run) were
    that pipe: every request writes an access-log line, nothing read them, and once the
    ~64KB pipe buffer filled each request thread blocked in write(). Whichever test ran
    after enough traffic hung - it looked like a Chromium interaction, it was the harness.
    Separate servers per class are kept only for isolation, not as the fix.
    """

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        env = dict(os.environ, ENABLE_DEV_BYPASS="true")
        cls.proc = subprocess.Popen(
            [sys.executable, "dashboard.py", "--port", str(cls.port)],
            cwd=HERE, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=1).close()
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError("dashboard did not start")

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

    def base(self, path=""):
        return f"http://127.0.0.1:{self.port}{path}"


class TestServedPaths(ServerCase):
    def test_screen_paths_are_served_not_404(self):
        """A reload of a pushed URL must return the shell. If this fails, routing has
        made the product worse than it was.

        `Connection: close` is belt-and-braces - these checks have their own server
        now (see ServerCase), so nothing else is holding a socket against it.
        """
        import urllib.request
        for path in ("/feed", "/saved", "/referrals", "/feedback", "/profile",
                     "/profile/edit"):
            req = urllib.request.Request(self.base(path),
                                         headers={"Connection": "close"})
            with urllib.request.urlopen(req, timeout=20) as r:
                self.assertEqual(r.status, 200, path)
                body = r.read().decode("utf-8", "replace")
            self.assertIn("view-app", body, path)

    def test_client_and_server_agree_on_the_path_list(self):
        """A path the client pushes that the server does not serve 404s on reload."""
        import dashboard
        with open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8") as fh:
            tpl = fh.read()
        block = tpl[tpl.index("var SCREEN_PATHS = {"):tpl.index("function screenForPath")]
        for path in dashboard.APP_SCREEN_PATHS:
            if path == "/profile/edit":
                continue          # handled explicitly by screenForPath
            self.assertIn('"' + path + '"', block, path)


class TestBrowserRouting(ServerCase):
    def test_navigation_and_back(self):
        asyncio.run(self._navigation_and_back())

    async def _navigation_and_back(self):
        from playwright.async_api import async_playwright
        async with async_playwright() as pw:
            b = await pw.chromium.launch()
            page = await b.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            try:
                await page.goto(self.base("/?e2e_bypass=1"), wait_until="networkidle")
                await page.wait_for_selector(".card[data-job]", timeout=20000)
                self.assertTrue(page.url.endswith("/feed"),
                                f"load should settle on /feed, got {page.url}")

                # Wide header: the avatar opens the account menu, and "Your profile" navigates.
                await page.locator("#profileBtn").click()
                await page.wait_for_timeout(150)
                if await page.locator("#acctPop .acct-item[data-go=\"profile\"]").is_visible():
                    await page.locator("#acctPop .acct-item[data-go=\"profile\"]").click()
                await page.wait_for_timeout(400)
                self.assertTrue(page.url.endswith("/profile"), page.url)

                await page.locator('.tab[data-go="saved"]').click()
                await page.wait_for_timeout(400)
                self.assertTrue(page.url.endswith("/saved"), page.url)

                # The actual complaint: Back used to leave the site.
                await page.go_back()
                await page.wait_for_timeout(400)
                self.assertTrue(page.url.endswith("/profile"), page.url)
                cls = await page.locator("#s-profile").get_attribute("class")
                self.assertIn("on", cls or "", "Back must show the profile screen")

                await page.go_back()
                await page.wait_for_timeout(400)
                self.assertTrue(page.url.endswith("/feed"), page.url)

                self.assertEqual(errors, [])
            finally:
                await b.close()

    def test_deep_link_opens_that_screen(self):
        asyncio.run(self._deep_link())

    async def _deep_link(self):
        from playwright.async_api import async_playwright
        async with async_playwright() as pw:
            b = await pw.chromium.launch()
            page = await b.new_page()
            try:
                await page.goto(self.base("/profile?e2e_bypass=1"), wait_until="networkidle")
                await page.wait_for_timeout(1500)
                cls = await page.locator("#s-profile").get_attribute("class")
                self.assertIn("on", cls or "",
                              "a direct hit on /profile must open Profile, not the feed")
            finally:
                await b.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
