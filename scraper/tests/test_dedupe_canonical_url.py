"""dedupe_by_url.canonical_url: one key per posting, never one key for two postings."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from dedupe_by_url import canonical_url as C
except Exception as e:  # psycopg2 / dotenv absent in a bare environment
    C = None
    _ERR = e


@unittest.skipIf(C is None, "dedupe_by_url needs psycopg2 and python-dotenv")
class TestCanonicalUrl(unittest.TestCase):
    def test_workday_locale_and_host_spelling_fold(self):
        a = "https://Nvidia.wd5.myworkdayjobs.com/en-US/Ext/job/US-CA/Engineer_JR1/"
        b = "http://www.nvidia.wd5.myworkdayjobs.com/Ext/job/US-CA/Engineer_JR1"
        self.assertEqual(C(a), C(b))

    def test_tracking_params_and_fragment_fold(self):
        self.assertEqual(C("https://jobs.lever.co/acme/abc?lever-source=Linkedin&utm_source=x#apply"),
                         C("https://jobs.lever.co/acme/abc"))

    def test_identifying_query_params_survive(self):
        self.assertNotEqual(C("https://acme.com/careers?gh_jid=111"), C("https://acme.com/careers?gh_jid=222"))
        self.assertEqual(C("https://acme.com/c?b=2&a=1"), C("https://acme.com/c?a=1&b=2"))

    def test_different_postings_stay_different(self):
        self.assertNotEqual(C("https://boards.greenhouse.io/acme/jobs/1"), C("https://boards.greenhouse.io/acme/jobs/2"))
        self.assertNotEqual(C("https://x.com/Job/AbC"), C("https://x.com/Job/abc"))   # ids are case-sensitive

    def test_only_a_leading_locale_segment_is_dropped(self):
        self.assertIn("en-us", C("https://x.com/jobs/en-us/1"))
        self.assertEqual(C("https://x.com/de/jobs/1"), "x.com/de/jobs/1")             # 2-letter language stays


if __name__ == "__main__":
    unittest.main()
