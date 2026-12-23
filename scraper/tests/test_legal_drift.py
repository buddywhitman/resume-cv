"""The legal pages must describe what the product actually does.

test_legal_pages checks that legal_pages.py was regenerated from legal/*.html. This checks the
content against the code: every vendor the product loads in the browser or sends data to is
named in the privacy policy, the terms and the privacy policy state the same minimum age, no page
promises a free trial the checkout does not give, and no page links a host we do not serve.
Found on 2026-12-16: GitHub/LinkedIn/Microsoft sign-in, PostHog replays, Google Analytics,
AI-assistant connectors, Hunter logos and map tiles were all live and none was disclosed; the
terms linked employed.guaqai.me (which does not resolve), offered a 7-day trial and allowed 13-year-olds.
"""
import re
import unittest
from pathlib import Path

import legal_pages

SCRAPER = Path(__file__).resolve().parent.parent


def text(slug: str) -> str:
    return " ".join(t for _, t in legal_pages.LEGAL_PAGES[slug]["blocks"])


def code(*names: str) -> str:
    return "\n".join((SCRAPER / n).read_text(encoding="utf-8") for n in names if (SCRAPER / n).exists())


CLIENT = code("src/shell.html", "src/app.js", "consent.js", "jobmap.js", "dashboard.py")

# (marker in the code, files it is looked for in, name the privacy policy must use)
VENDORS = [
    ("us.i.posthog.com", CLIENT, "PostHog"),
    ("googletagmanager.com", CLIENT, "Google Tag Manager"),
    ("clarity.ms", CLIENT, "Microsoft Clarity"),
    ("fonts.googleapis.com", CLIENT, "Google Fonts"),
    ("logos.hunter.io", CLIENT, "Hunter"),
    ("openfreemap.org", CLIENT, "OpenFreeMap"),
    ("clerk", CLIENT, "Clerk"),
    ("sentry_sdk", code("telemetry.py"), "Sentry"),
    ("axiom", code("axiom_sink.py"), "Axiom"),
    ("resend", code("email_alerts.py"), "Resend"),
    ("dodo", code("dodo_payments.py"), "Dodo Payments"),
    ("api.telegram.org", code("telegram_bot.py", "user_notify.py"), "Telegram"),
    ("/mcp", code("mcp_transport.py", "dashboard.py"), "AI assistants"),
]
# The social sign-ins switched on in Clerk production (docs/handoff.md). Turning one on or off
# is a change to this tuple and to the privacy policy together.
SIGN_IN = ("Google", "GitHub", "LinkedIn", "Microsoft")


class PrivacyNamesEveryVendor(unittest.TestCase):
    def test_vendors(self):
        privacy = text("privacy-policy")
        for marker, src, name in VENDORS:
            with self.subTest(vendor=name):
                self.assertIn(marker, src.lower() if marker.islower() else src,
                              f"{marker!r} no longer in the code: drop {name} from VENDORS (and the policy if unused)")
                self.assertIn(name, privacy, f"the code uses {name} ({marker}) but the privacy policy does not name it")

    def test_sign_in_methods(self):
        privacy = text("privacy-policy")
        for p in SIGN_IN:
            self.assertRegex(privacy, rf"sign in with[^.]*\b{p}\b", f"{p} sign-in is on but not disclosed")


class PagesAgree(unittest.TestCase):
    def min_age(self, slug):
        m = re.search(r"at least (\d+) years", text(slug))
        return int(m.group(1)) if m else None

    def test_same_minimum_age(self):
        self.assertEqual(self.min_age("privacy-policy"), self.min_age("terms-of-service"))

    def test_no_trial_the_checkout_does_not_give(self):
        trials = {int(n) for n in re.findall(r'"trial_period_days":\s*(\d+)', code("dodo_payments.py"))}
        if trials <= {0}:
            for slug in legal_pages.LEGAL_PAGES:
                self.assertNotRegex(text(slug), r"\d+\s*-?\s*day free trial", f"{slug} promises a free trial")

    def test_only_hosts_we_serve(self):
        served = {"jobs.guaqai.me", "guaqai.me", "www.guaqai.me", "clerk.guaqai.me"}   # clerk.: Clerk's frontend API on our domain
        for slug in legal_pages.LEGAL_PAGES:
            for host in set(re.findall(r"\b((?:[a-z0-9-]+\.)*guaqai\.me)\b", text(slug))):
                with self.subTest(slug=slug, host=host):
                    self.assertIn(host, served, f"{slug} links {host}, which we do not serve")


if __name__ == "__main__":
    unittest.main()
