"""niche_ats talentio reader (added 2027-01-03); fixture is a trimmed real response, see tests/fixtures/niche_ats/."""
import os
import re
import sys
import unittest

HERE = str(__import__('pathlib').Path(__file__).resolve().parent / 'fixtures' / 'niche_ats')
if HERE not in sys.path:  # python -I drops the cwd and script dir from sys.path
    sys.path.insert(0, HERE)

import niche_ats  # noqa: E402
parse_talentio = niche_ats.parse_talentio
ENTRY = {'detect': niche_ats.VENDORS['talentio']['detect'].pattern, 'feed_url': niche_ats.VENDORS['talentio']['feed_url'],
         'board': niche_ats._BOARD['talentio']}
KEYS = {"title", "url", "location", "posted_at", "description", "job_id", "company"}


def _fixture() -> str:
    with open(os.path.join(HERE, "talentio.html"), encoding="utf-8") as f:
        return f.read()


class TalentioReaderTest(unittest.TestCase):
    def setUp(self):
        self.recs = parse_talentio(_fixture(), "layerx/homes/3589")

    def test_count_dedup_and_referral_skip(self):
        # 6 entries in the fixture: 5 unique pages, one referral-only page listed twice -> 4 records
        self.assertEqual(len(self.recs), 4)
        self.assertEqual(len({r["job_id"] for r in self.recs}), 4)
        self.assertFalse(any("社員紹介専用" in r["title"] for r in self.recs))

    def test_titles_and_urls(self):
        titles = [r["title"] for r in self.recs]
        self.assertEqual(titles[0], "【バクラク】シニアプロダクトエンジニア_フルスタック")
        self.assertIn("【バクラク】AI・LLMエンジニア_実務インターン", titles)
        for r in self.recs:
            self.assertEqual(set(r), KEYS)
            self.assertTrue(r["url"].startswith("https://open.talentio.com/r/1/c/layerx/pages/"))
            self.assertTrue(r["url"].endswith("/" + r["job_id"]))

    def test_no_invented_fields(self):
        for r in self.recs:
            self.assertEqual(r["location"], "")
            self.assertEqual(r["posted_at"], "")
            self.assertEqual(r["description"], "")
            self.assertEqual(r["company"], "株式会社LayerX")

    def test_empty_and_garbage(self):
        for bad in ("", "not html", "<html></html>", '<div data-react-props="{bad json"></div>',
                    '<div data-react-props="{&quot;recruitmentOpenPageHome&quot;:{}}"></div>', None, 42):
            self.assertEqual(parse_talentio(bad), [])

    def test_entry(self):
        m = re.search(ENTRY["detect"], "https://open.talentio.com/r/1/c/preferred/homes/4678?group_ids=1")
        self.assertEqual(m.group(1), "preferred/homes/4678")
        self.assertIsNone(re.search(ENTRY["detect"], "https://open.talentio.com/r/1/c/preferred/pages/88328"))
        self.assertEqual(ENTRY["feed_url"].format(slug="preferred/homes/4678"),
                         "https://open.talentio.com/r/1/c/preferred/homes/4678")
        self.assertNotIn(":", m.group(1))


if __name__ == "__main__":
    unittest.main()
