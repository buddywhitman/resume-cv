"""niche_ats deel reader (added 2027-01-03); fixture is a trimmed real response, see tests/fixtures/niche_ats/."""
import os
import re
import unittest

import niche_ats  # noqa: E402
parse_deel = niche_ats.parse_deel
ENTRY = {'detect': niche_ats.VENDORS['deel']['detect'].pattern, 'feed_url': niche_ats.VENDORS['deel']['feed_url'],
         'board': niche_ats._BOARD['deel']}

HERE = str(__import__('pathlib').Path(__file__).resolve().parent / 'fixtures' / 'niche_ats')
KEYS = {"title", "url", "location", "posted_at", "description", "job_id", "company"}
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def load(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


class LlmsFeed(unittest.TestCase):
    def setUp(self):
        self.recs = parse_deel(load("deel.md"), "klarna")

    def test_count_and_titles(self):
        self.assertEqual(len(self.recs), 5)  # the Sitemap link under "## Optional" is not a job
        self.assertEqual(self.recs[0]["title"], "Senior Analytics Manager - Pricing & Optimisation")
        self.assertEqual(self.recs[1]["title"], "Senior/Lead Data Scientist-Fraud")

    def test_fields(self):
        r = self.recs[0]
        self.assertEqual(set(r), KEYS)
        self.assertEqual(r["url"], "https://jobs.deel.com/klarna/job-details/18d2f158-45f7-47d4-a3a7-f314d9b76a5b/overview")
        self.assertEqual(r["job_id"], "18d2f158-45f7-47d4-a3a7-f314d9b76a5b")
        self.assertEqual(r["location"], "London, New York, Columbus")
        self.assertEqual(r["company"], "Klarna")
        # llms.txt carries no date and no description: never invented
        self.assertEqual(r["posted_at"], "")
        self.assertEqual(r["description"], "")

    def test_urls_absolute_and_own(self):
        for r in self.recs:
            self.assertRegex(r["url"], rf"^https://jobs\.deel\.com/klarna/job-details/{UUID}/overview$")
            self.assertIn(r["job_id"], r["url"])
        self.assertEqual(len({r["url"] for r in self.recs}), 5)

    def test_partial_line_has_no_guessed_location(self):
        text = ("# Acme careers\n\n## Open jobs\n\n"
                "- [Engineer](https://jobs.deel.com/acme/job-details/18d2f158-45f7-47d4-a3a7-f314d9b76a5b/overview)"
                ": Full-time. Markdown: x\n- [No link]\n- [Rel](/acme/job-details/x/overview): a · b · c\n")
        recs = parse_deel(text, "acme")
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["location"], "")
        self.assertEqual(recs[0]["company"], "Acme")


class BoardPage(unittest.TestCase):
    def setUp(self):
        self.recs = parse_deel(load("deel.html"), "klarna")

    def test_count_and_fields(self):
        self.assertEqual(len(self.recs), 5)
        r = self.recs[0]
        self.assertEqual(set(r), KEYS)
        self.assertEqual(r["title"], "Senior Analytics Manager - Pricing & Optimisation")
        self.assertEqual(r["posted_at"], "2026-10-13T15:42:34.149Z")
        self.assertEqual(r["location"], "London, New York, Columbus")
        self.assertEqual(r["company"], "Klarna")
        self.assertTrue(r["description"].startswith("<p><strong>Klarna, briefly</strong>"))

    def test_descriptions_resolved_from_text_rows(self):
        for r in self.recs:
            self.assertTrue(r["description"].startswith("<"), r["title"])
            self.assertTrue(r["description"].rstrip().endswith(">"), r["title"])

    def test_same_jobs_as_llms(self):
        llms = parse_deel(load("deel.md"), "klarna")
        self.assertEqual([r["url"] for r in self.recs], [r["url"] for r in llms])


class Garbage(unittest.TestCase):
    def test_empty_and_garbage(self):
        for t in ("", "   ", "null", "{}", "[]", "<html><body>hi</body></html>", "# x careers\n",
                  "self.__next_f.push([1,\"garbage\"])", None, 42):
            self.assertEqual(parse_deel(t, "klarna"), [])


class Entry(unittest.TestCase):
    def test_detect(self):
        rx = re.compile(ENTRY["detect"])
        self.assertEqual(rx.search("https://jobs.deel.com/klarna").group(1), "klarna")
        self.assertEqual(rx.search("https://jobs.deel.com/job-boards/klarna").group(1), "klarna")
        self.assertEqual(rx.search("https://jobs.deel.com/deel/job-details/abc/overview").group(1), "deel")
        self.assertIsNone(rx.search("https://jobs.deel.com/_next/static/x.js"))
        self.assertEqual(ENTRY["feed_url"].format(slug="klarna"), "https://jobs.deel.com/klarna/llms.txt")
        self.assertNotIn(":", ENTRY["feed_url"].split("//", 1)[1])


if __name__ == "__main__":
    unittest.main()
