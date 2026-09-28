"""One vote per person per idea, and it survives a reload.

The feature board decides what gets built, and it used to count clicks. `/api/feedback/vote`
was a bare `upvotes = upvotes + 1` with no idea who was calling, and `/api/feedback` handed
back a hardcoded `v: 0` — so nothing stopped one person from sending the same request a
thousand times, your own vote came back unlit after a refresh, and pressing the arrow again
to take it back added a second vote instead of removing the first.

These cases pin the transition table: pressing the arrow you already pressed takes the vote
back, pressing the other one moves it, and no single identity can shift a count by more than
one no matter how many times it asks.

Spawns its own dashboard.py on a scratch port. Needs a reachable Postgres.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data,
                                 method="POST" if data is not None else "GET")
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, json.loads(body or "{}")
        except ValueError:
            return e.code, {"raw": body}


class TestOneVotePerPerson(unittest.TestCase):
    proc = None

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        # A file, not a PIPE: nobody reads a pipe while the server runs, and once its
        # ~64KB buffer fills with access-log lines every request thread blocks on write.
        cls.log = tempfile.TemporaryFile()
        cls.addClassCleanup(cls.log.close)
        cls.proc = subprocess.Popen(
            [sys.executable, "dashboard.py", "--port", str(cls.port)],
            cwd=SCRAPER_DIR, env=dict(os.environ, ENABLE_DEV_BYPASS="true"),
            stdout=cls.log, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                urllib.request.urlopen(cls.base + "/api/domains", timeout=2).read()
                break
            except Exception:
                if cls.proc.poll() is not None:
                    raise RuntimeError("dashboard exited:\n" +
                                       (cls.log.seek(0) or cls.log.read()).decode(errors="replace")[-3000:])
                time.sleep(0.5)
        else:
            raise RuntimeError("dashboard did not come up")

        # A throwaway idea of our own, so the assertions are about deltas we caused and
        # not about whatever the seeded board happens to hold.
        status, body = call(cls.base + "/api/feedback",
                            {"title": "vote-transition fixture %d" % cls.port,
                             "description": "created by tests/test_feedback_votes.py",
                             "tag": "Bug"})
        assert status == 200 and body.get("id"), body
        cls.idea = body["id"]

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        try:
            import psycopg2
            from dotenv import load_dotenv
            load_dotenv(os.path.join(SCRAPER_DIR, ".env"))
            conn = psycopg2.connect(os.getenv("DATABASE_URL"))
            with conn, conn.cursor() as cur:
                # feedback_votes cascades on delete, so the fixture takes its votes with it.
                cur.execute("DELETE FROM feedback_ideas WHERE id = %s;", (cls.idea,))
            conn.close()
        except Exception as e:  # a leftover fixture row is not worth failing a suite over
            print("could not clean up fixture idea %s: %s" % (cls.idea, e))

    def vote(self, who, direction):
        status, body = call(self.base + "/api/feedback/vote",
                            {"id": self.idea, "direction": direction, "clerk_id": who})
        self.assertEqual(status, 200, body)
        return body

    def stored(self, who):
        """The idea as this person sees it — counts plus their own vote."""
        status, body = call(self.base + "/api/feedback?clerk_id=" + who)
        self.assertEqual(status, 200, body)
        for i in body["ideas"]:
            if i["id"] == self.idea:
                return i
        self.fail("the fixture idea is missing from /api/feedback")

    def test_the_same_person_pressing_up_ten_times_counts_once(self):
        """The whole point. Ten identical requests, at most one vote's worth of movement."""
        before = self.stored("fbvote_spammer")["up"]
        seen = set()
        for _ in range(10):
            seen.add(self.vote("fbvote_spammer", "up")["up"] - before)
        # Every intermediate state is either "voted" or "took it back" — never a third,
        # fourth or tenth vote. An increment-only endpoint would have reached 10 here.
        self.assertEqual({0, 1}, seen, "a single identity moved the count past one vote")
        # An even number of presses lands back where it started.
        self.assertEqual(before, self.stored("fbvote_spammer")["up"])

    def test_pressing_the_other_arrow_moves_the_vote_rather_than_adding_one(self):
        start = self.stored("fbvote_switcher")
        up = self.vote("fbvote_switcher", "up")
        self.assertEqual((start["up"] + 1, start["down"]), (up["up"], up["down"]))
        down = self.vote("fbvote_switcher", "down")
        self.assertEqual((start["up"], start["down"] + 1), (down["up"], down["down"]),
                         "switching sides left the old vote behind")
        self.assertEqual(-1, down["v"])
        self.vote("fbvote_switcher", "down")   # and back to nothing

    def test_two_people_both_count(self):
        """The guard is per person, not a global one-vote lock."""
        before = self.stored("fbvote_a")["up"]
        self.vote("fbvote_a", "up")
        after = self.vote("fbvote_b", "up")
        self.assertEqual(before + 2, after["up"])
        self.vote("fbvote_a", "up")
        self.vote("fbvote_b", "up")

    def test_your_own_vote_comes_back_after_a_reload(self):
        """`v` was hardcoded to 0, so the arrow you pressed was unlit on the next visit."""
        self.vote("fbvote_reloader", "down")
        self.assertEqual(-1, self.stored("fbvote_reloader")["v"])
        # ...and it is *yours*, not everyone's.
        self.assertEqual(0, self.stored("fbvote_stranger")["v"])
        self.vote("fbvote_reloader", "down")
        self.assertEqual(0, self.stored("fbvote_reloader")["v"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
