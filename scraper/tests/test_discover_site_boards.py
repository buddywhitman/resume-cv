"""discover_site_boards: the ATS link a careers page itself carries becomes a target; nothing is guessed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import discover_site_boards as d  # noqa: E402

PAGE = '''<html><a href="/about">About</a><a href="/careers">Careers</a>
<iframe src="https://job-boards.greenhouse.io/acme/jobs/123"></iframe></html>'''
GEM = '<a href="https://jobs.gem.com/nominal">Open roles</a>'


class T(unittest.TestCase):
    def test_classic_board_from_iframe(self):
        self.assertEqual(d.find_board(PAGE, "https://acme.com/"), ("greenhouse_api", ("greenhouse_api", "acme")))

    def test_niche_vendor_from_link(self):
        self.assertEqual(d.find_board(GEM, "https://x.com/"), ("niche_ats", ("gem", "nominal")))

    def test_no_ats_link_means_no_board(self):
        self.assertIsNone(d.find_board('<a href="https://acme.com/jobs/1">Engineer</a>', "https://acme.com/"))

    def test_career_links_stay_on_host(self):
        html = '<a href="/careers">c</a><a href="https://other.com/careers">x</a><a href="/blog">b</a>'
        self.assertEqual(d.career_links(html, "https://acme.com/"), ["https://acme.com/careers"])

    def test_entry_uses_the_seed_name_and_api_url(self):
        e = d.entry({"name": "Acme Labs", "url": "https://acme.com"}, "greenhouse_api", ("greenhouse_api", "acme"))
        self.assertEqual((e["id"], e["name"], e["scrape_method"]), ("acme-labs", "Acme Labs", "greenhouse_api"))
        self.assertIn("boards-api.greenhouse.io/v1/boards/acme", e["scrape_url"])
        n = d.entry({"name": "Nominal", "url": "https://n.com"}, "niche_ats", ("gem", "nominal"))
        self.assertEqual(n["board"], {"vendor": "gem", "slug": "nominal"})


if __name__ == "__main__":
    unittest.main()
