"""The /jobs hubs carry PostHog and a free and a paid call to action."""
import datetime
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import job_hubs
import links


def _items(n):
    return [f'<li class="hub-job">role {i}</li>' for i in range(n)]


class HubCallsToAction(unittest.TestCase):
    SPEC = {"kind": "company", "company": "Acme", "slug": "acme"}

    def test_long_list_gets_a_band_in_the_middle_and_at_the_end(self):
        out = job_hubs._listing(_items(20), self.SPEC)
        self.assertEqual(out.count('class="hub-band"'), 2)
        self.assertIn('<ol class="hub-list" start="9">', out)
        self.assertLess(out.index("role 7<"), out.index("hub-band"))
        self.assertLess(out.index("hub-band"), out.index("role 8<"))
        self.assertEqual(out.count('class="hub-job"'), 20)

    def test_short_list_gets_one_band(self):
        out = job_hubs._listing(_items(5), self.SPEC)
        self.assertEqual(out.count('class="hub-band"'), 1)

    def test_band_offers_free_and_plans_and_keeps_the_visitor_s_utm(self):
        out = links.carry(job_hubs._cta_band(self.SPEC, "end"), "utm_source=newsletter")
        self.assertEqual(out.count("utm_source=newsletter"), 2)
        self.assertIn('data-cta="free"', out)
        self.assertIn('data-cta="plans"', out)
        self.assertEqual(out.count("plans=1"), 1)

    def test_first_button_phone_bar_and_follow_on_link_are_tracked_sign_ups(self):
        out = links.carry(job_hubs._hero(self.SPEC, "Show roles") + job_hubs._sticky(self.SPEC), "utm_source=newsletter")
        self.assertEqual(out.count("utm_source=newsletter"), 2)
        for placement in ("top", "sticky"):
            self.assertIn(f'data-cta="free" data-placement="{placement}"', out)
        # The link under an opened role is a copy of the bar's, re-labelled for the funnel.
        self.assertIn("setAttribute('data-placement','after_role')", out)

    def test_no_key_means_no_script(self):
        self.assertEqual(job_hubs.analytics_tag("", "https://us.i.posthog.com"), "")

    def test_the_script_waits_for_consent_before_storing_or_recording(self):
        js = job_hubs.analytics_tag("phc_test", "https://us.i.posthog.com")
        self.assertIn("persistence:ok?'localStorage+cookie':'sessionStorage'", js)
        self.assertIn("disable_session_recording:!ok", js)
        self.assertNotIn("__K__", js)
        self.assertNotIn("__H__", js)

    def test_app_opens_plans_for_the_link(self):
        app = open(os.path.join(os.path.dirname(__file__), "..", "src", "app.js"), encoding="utf-8").read()
        self.assertIn("openWantedPlans(true);", app)
        self.assertIn("if (!state.user) openWantedPlans(false);", app)


class ReverseProxy(unittest.TestCase):
    """Browsers go through our subdomain when one is set; the server does not."""

    def test_the_browser_host_is_the_proxy_when_set(self):
        src = (Path(__file__).resolve().parents[1] / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn('POSTHOG_BROWSER_HOST = os.getenv("POSTHOG_PROXY_HOST") or POSTHOG_HOST', src)
        self.assertIn('.replace("__POSTHOG_HOST__", POSTHOG_BROWSER_HOST)', src)
        self.assertIn("analytics_tag(POSTHOG_KEY, POSTHOG_BROWSER_HOST)", src)
        self.assertNotIn("PROXY", (Path(__file__).resolve().parents[1] / "analytics.py").read_text(encoding="utf-8"))
        self.assertIn("ui_host:'https://us.posthog.com'", job_hubs.analytics_tag("phc_t", "https://t.example.com"))


if __name__ == "__main__":
    unittest.main()
