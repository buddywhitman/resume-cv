"""Every public page and link answers from memory: no page asks Postgres again on a repeat visit, a campaign link
(?utm_source=...) costs nothing extra, and the first visit to a place, field or employer page never counts the jobs table.

What it protects (1 Jan 2027): 200,000 map pages a day at a quarter of a second each, and visitors who waited 15 to 28 s
because they were the first after a cached count expired."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

DSN = os.getenv("DATABASE_URL")
PORT = 8127
BASE = f"http://127.0.0.1:{PORT}"
SCRAPER = Path(__file__).parent.parent
TARGET = "pages-from-memory"
UTM = "utm_source=instagram&utm_medium=reel&utm_campaign=jan&utm_content=a1"
PAGES = ["/", "/feed", "/map", "/jobs", "/index", "/index.json", "/now", "/docs", "/llms.txt", "/llms-full.txt", "/sitemap.xml",
         "/sitemap-more.xml", "/blogs", "/intel", "/intel/government", "/intel/investors", "/intel/markets", "/intel/adopters",
         "/hiring-intelligence", "/campus", "/connectors", "/support", "/privacy-policy",
         "/api/stats/live", "/api/landing/sample", "/api/domains", "/api/taxonomy", "/api/taxonomy/find?q=nurse",
         "/api/onboarding/popularity", "/api/search/suggest?q=eng", "/api/companies/search?q=mem", "/api/build",
         "/api/map/pins", "/og/map.png"]


# Reads of every live role: counts, groupings and listings without an id or an employer to go by.
WALK = re.compile(r"(?i)\bfrom jobs(?:_now)?\b(?!.*\b(?:id|company) ?(?:=|IN\b))")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None


def visit(path):
    """(status, queries this request ran)."""
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130"})
    try:
        r = urllib.request.build_opener(_NoRedirect).open(req, timeout=30)
    except urllib.error.HTTPError as e:
        r = e
    r.read()
    m = re.search(r'db;dur=[\d.]+;desc="(\d+)', r.headers.get("Server-Timing") or "")
    return r.status, int(m[1]) if m else 0


def tagged(path):
    return path + ("&" if "?" in path else "?") + UTM


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class PagesAnswerFromMemory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = psycopg2.connect(DSN)
        cls.conn.autocommit = True
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE target_id = %s", (TARGET,))
            cur.execute("""
                INSERT INTO jobs (fingerprint, target_id, company, title, url, location, location_scope, location_scopes, role_type,
                    category_path, employment_type, is_aggregator, is_active, scraped_at, last_seen_at)
                SELECT 'pfm-' || g, %s, 'Memory Works ' || g %% 3, 'Software Engineer ' || g, 'https://example.com/pfm/' || g,
                    (ARRAY['Bengaluru, Karnataka, India','Pune, Maharashtra, India'])[1 + g %% 2], 'india', ARRAY['india'],
                    (ARRAY['internship','new_grad','mid'])[1 + g %% 3], (ARRAY['engineering/software','data_ai/research'])[1 + g %% 2],
                    'full_time', FALSE, TRUE, NOW() - (g || ' minutes')::interval, NOW()
                FROM generate_series(1, 240) g""", (TARGET,))
        cls.dir = tempfile.TemporaryDirectory()
        cls.seen = Path(cls.dir.name) / "queries.jsonl"
        env = {**os.environ, "QUERY_CAPTURE": str(cls.seen), "ENABLE_DEV_BYPASS": "true",
               "FEED_INDEX_SNAPSHOT": str(Path(cls.dir.name) / "index")}
        cls.log = open(Path(cls.dir.name) / "server.log", "w+")
        cls.proc = subprocess.Popen([sys.executable, str(SCRAPER / "dashboard.py"), "--port", str(PORT)], env=env,
                                    stdout=cls.log, stderr=subprocess.STDOUT)
        wait_listening(PORT, cls.proc)
        for _ in range(120):                # the feed index is loaded behind the first requests
            cls.log.flush()
            if "[feed_index] warmed" in Path(cls.log.name).read_text():
                break
            time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)
        cls.log.close()
        cls.dir.cleanup()
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE target_id = %s", (TARGET,))
        cls.conn.close()

    def places(self):
        """The /jobs and /map pages of the roles above, as the sitemap lists them."""
        text = ""
        for p in ("/sitemap.xml", "/sitemap-more.xml"):
            text += urllib.request.urlopen(BASE + p, timeout=30).read().decode()
        found = re.findall(r"<loc>https?://[^/]+(/(?:jobs|map)/[^<]*)</loc>", text)
        mine = [u for u in found if "india" in u or "memory-works" in u]
        self.assertTrue(any(u.startswith("/map/") for u in mine) and any(u.startswith("/jobs/") for u in mine), found[:20])
        return mine[:40]

    def captured(self):
        if not self.seen.exists():
            return []
        return [json.loads(x) for x in self.seen.read_text().splitlines() if x.strip()]

    def test_a_repeat_visit_and_a_campaign_link_cost_no_query(self):
        asked = []
        for p in PAGES + self.places():
            visit(p)
            again, campaign = visit(p), visit(tagged(p))
            self.assertNotEqual(again[0], 500, p)               # /index is 503 until its first daily snapshot
            if again[1] or campaign[1]:
                asked.append((p, again[1], campaign[1]))
        self.assertEqual(asked, [])

    def test_a_campaign_link_is_as_cheap_as_the_page_when_nobody_has_been_there(self):
        """Every tag is a new address, so a page kept by its address would be rendered again for each reel."""
        for i, p in enumerate(self.places()[:12]):
            visit(p)
            self.assertEqual([visit(f"{p}?utm_source=reel{i}-{k}&fbclid=x{k}")[1] for k in range(3)], [0, 0, 0], p)

    def test_the_first_visit_to_a_place_reads_rows_by_id_and_counts_nothing(self):
        for p in self.places():
            n = visit(p)[1]
            self.assertLessEqual(n, 1 if "/at/" not in p else 3, p)

    def test_a_search_or_filter_click_never_scans_the_jobs_table(self):
        for q in ("", "?search=engineer", "?work_mode=remote", "?location=india", "?company=Memory+Works+1", "?role_type=internship",
                  "?categories=engineering", "?sort=newest", "?offset=20", "?auth=sponsored", "?posted_within=24"):
            visit("/api/jobs" + q)
            self.assertLessEqual(visit(tagged("/api/jobs" + q))[1], 5, q)        # the person's own rows: profile, plan, tracker
        for p in PAGES + self.places():
            visit(p)
        # What ran for a visitor, whichever page: single rows by id, the person's own rows, never a walk over every role.
        scans = [(r["route"], " ".join(r["sql"].split())[:160]) for r in self.captured()
                 if not r["route"].startswith("background:") and WALK.search(" ".join(r["sql"].split()))]
        self.assertEqual(scans, [])


if __name__ == "__main__":
    unittest.main()
