"""Listed hub pages are built before a crawler asks, without competing with visitors. No database."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard  # noqa: E402
import job_hubs  # noqa: E402


class Prewarm(unittest.TestCase):
    def test_builds_only_missing_listed_pages_without_waiting(self):
        urls = [("/jobs", None), ("/jobs/india", None), ("/jobs/united-kingdom", None)]
        calls = []
        have = mock.Mock(exists=lambda: True)
        missing = mock.Mock(exists=lambda: False)
        with mock.patch.object(job_hubs, "all_urls", return_value=urls), \
             mock.patch.object(job_hubs, "resolve", side_effect=lambda u, i: {"kind": "root"} if u == "/jobs"
                               else {"kind": "place", "scope": u.rsplit("/", 1)[1]}), \
             mock.patch.object(job_hubs, "url_for", side_effect=lambda s: "/jobs/" + s.get("scope", "")), \
             mock.patch.object(dashboard, "_hub_disk_path",
                               side_effect=lambda k: have if k.endswith("india") else missing), \
             mock.patch.object(dashboard, "_render_job_hub_fresh",
                               side_effect=lambda spec, i, key, wait_s: calls.append((key, wait_s)) or "page"):
            built = dashboard.prewarm_hubs(index={"x": 1}, pause=0)
        self.assertEqual((built, calls), (1, [("hub:/jobs/united-kingdom", 0)]))

    def test_crawlers_may_read_every_map_and_job_page(self):
        for line in dashboard.ROBOTS_TXT.splitlines():
            self.assertFalse(line.startswith(("Disallow: /map", "Disallow: /jobs")), line)


if __name__ == "__main__":
    unittest.main()
