"""niche_ats gupy reader (added 2027-01-03); fixture is a trimmed real response, see tests/fixtures/niche_ats/."""
import os
import re
import sys
import unittest

HERE = str(__import__('pathlib').Path(__file__).resolve().parent / 'fixtures' / 'niche_ats')
if HERE not in sys.path:  # python -I drops the cwd and script dir from sys.path
    sys.path.insert(0, HERE)

import niche_ats  # noqa: E402
parse_gupy = niche_ats.parse_gupy
ENTRY = {'detect': niche_ats.VENDORS['gupy']['detect'].pattern, 'feed_url': niche_ats.VENDORS['gupy']['feed_url'],
         'board': niche_ats._BOARD['gupy']}

KEYS = {"title", "url", "location", "posted_at", "description", "job_id", "company"}


def _fixture() -> str:
    with open(os.path.join(HERE, "gupy.html"), encoding="utf-8") as f:
        return f.read()


class GupyReaderTest(unittest.TestCase):
    def setUp(self):
        self.recs = parse_gupy(_fixture(), "pagseguro")

    def test_count_and_titles(self):
        self.assertEqual(len(self.recs), 5)
        self.assertEqual(self.recs[0]["title"], "Administrador de Dados Sr.")  # trailing space collapsed
        self.assertEqual(self.recs[0]["job_id"], "12956356")
        self.assertEqual(self.recs[0]["company"], "PagBank")

    def test_urls_absolute_and_own(self):
        for r in self.recs:
            self.assertEqual(set(r), KEYS)
            self.assertEqual(r["url"], f"https://pagseguro.gupy.io/jobs/{r['job_id']}")

    def test_locations(self):
        self.assertEqual(self.recs[0]["location"], "São Paulo, SP, Brasil (Hybrid)")
        remote = [r for r in self.recs if r["job_id"] == "12896603"][0]
        self.assertEqual(remote["location"], "Brazil (Remote)")

    def test_no_invented_fields(self):
        for r in self.recs:
            self.assertEqual(r["posted_at"], "")
            self.assertEqual(r["description"], "")

    def test_slug_fallback_and_missing_subdomain(self):
        text = _fixture().replace('"subdomain": "pagseguro"', '"subdomain": ""')
        self.assertEqual(len(parse_gupy(text, "pagseguro")), 5)
        self.assertEqual(parse_gupy(text, ""), [])

    def test_empty_and_garbage(self):
        for bad in ("", "<html></html>", '<script id="__NEXT_DATA__" type="application/json">{oops</script>',
                    '<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{}}}</script>',
                    "[]", None, 7):
            self.assertEqual(parse_gupy(bad, "x"), [])

    def test_entry(self):
        m = re.search(ENTRY["detect"], "https://vemproitau.gupy.io/jobs/12930352?jobBoardSource=gupy_public_page")
        self.assertEqual(m.group(1), "vemproitau")
        self.assertIsNone(re.search(ENTRY["detect"], "https://portal.gupy.io/job-search"))
        self.assertEqual(ENTRY["feed_url"].format(slug="ambev"), "https://ambev.gupy.io/")


if __name__ == "__main__":
    unittest.main()
