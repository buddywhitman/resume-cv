"""A term one person typed is provable by the employers who advertise it.

The onboarding "Don't see it? Type it" box promises "we look for it on the next run and
add it to the list if it keeps coming up". Until now the only route into the dictionary
was five separate users typing the same term, which is neither what the copy says nor
reachable for a term that is real but niche — the one person in a field we cover badly is
often the only one who will ever type it. The second route counts job descriptions: three
employers advertising a term is the market saying it exists.

Counting has to happen during a scrape. `jobs` stores no description text (only
description_fetched_at and the signals derived from it), and `tech_stack` is filled from a
fixed keyword dict, so it can never contain a term that dict does not already know.

No DB: `watch_custom_skills` is driven through a stub connection, and the dictionary write
is pointed at a temp file.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import skill_syncer


class _StubCursor:
    def __init__(self, rows):
        self._rows = rows

    def execute(self, *_a, **_k):
        pass

    def fetchall(self):
        return self._rows

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class _StubConn:
    """user_preferences.skills as the syncer reads it: one list per row."""

    def __init__(self, *skill_lists):
        self._rows = [(list(s),) for s in skill_lists]

    def cursor(self):
        return _StubCursor(self._rows)


class SyncerCase(unittest.TestCase):
    def setUp(self):
        skill_syncer.JD_HITS.clear()
        skill_syncer._WATCH_RX = None
        self.addCleanup(skill_syncer.JD_HITS.clear)


class TestWatchlist(SyncerCase):
    def test_known_dictionary_terms_are_not_watched(self):
        known = next(iter(next(iter(skill_syncer.SKILL_DICTIONARY.values()))))
        terms = skill_syncer.watch_custom_skills(_StubConn([known, "reflow soldering"]))
        self.assertIn("reflow soldering", terms)
        self.assertNotIn(known.lower(), terms)

    def test_watchlist_is_capped_so_the_per_posting_cost_stays_flat(self):
        many = ["madeupterm%03d" % n for n in range(skill_syncer.WATCH_LIMIT + 50)]
        terms = skill_syncer.watch_custom_skills(_StubConn(many))
        self.assertEqual(len(terms), skill_syncer.WATCH_LIMIT)

    def test_no_watchlist_means_counting_is_a_no_op(self):
        skill_syncer.note_description("all the vhdl you could want")
        self.assertEqual(dict(skill_syncer.JD_HITS), {})


class TestCountingDescriptions(SyncerCase):
    """Invented terms, because the shapes worth testing — a two-letter name, one ending
    in punctuation — are all terms the dictionary already knows (go, c++, vhdl), and a
    known term is never watched. `zo` and `zorp++` stand in for `go` and `c++`."""

    def setUp(self):
        super().setUp()
        skill_syncer.watch_custom_skills(
            _StubConn(["reflow soldering", "zorplang", "zorp++", "zo"]))

    def test_a_posting_counts_once_however_often_it_says_the_word(self):
        skill_syncer.note_description("Zorplang. We live and breathe zorplang. Zorplang!")
        self.assertEqual(skill_syncer.JD_HITS["zorplang"], 1)
        skill_syncer.note_description("Some zorplang experience welcome")
        self.assertEqual(skill_syncer.JD_HITS["zorplang"], 2)

    def test_a_term_is_not_matched_inside_a_longer_word(self):
        # The "go in Django" problem: a short term must not be found inside a longer word.
        skill_syncer.note_description("Zones, gonzo journalism and zorplang")
        self.assertEqual(skill_syncer.JD_HITS["zo"], 0)
        skill_syncer.note_description("We write Zo and some Python")
        self.assertEqual(skill_syncer.JD_HITS["zo"], 1)

    def test_punctuation_edged_terms_still_match(self):
        # \b after "zorp++" sits between '+' and a space and never fires; the lookarounds do.
        skill_syncer.note_description("Strong Zorp++ and embedded background")
        self.assertEqual(skill_syncer.JD_HITS["zorp++"], 1)

    def test_multi_word_terms_match_as_a_phrase(self):
        skill_syncer.note_description("Hand and reflow soldering to IPC-A-610")
        self.assertEqual(skill_syncer.JD_HITS["reflow soldering"], 1)


class TestPromotionRoutes(SyncerCase):
    def _sync(self, conn, tmp):
        with mock.patch.object(skill_syncer, "DYNAMIC_SKILLS_FILE", tmp):
            skill_syncer.sync_custom_skills(conn)
        import json
        return set(json.loads(tmp.read_text(encoding="utf-8"))) if tmp.exists() else set()

    def setUp(self):
        super().setUp()
        import pathlib
        import tempfile
        self.tmp = pathlib.Path(tempfile.mkdtemp()) / "dynamic_skills.json"

    def test_two_users_plus_three_postings_promotes(self):
        conn = _StubConn(["reflow soldering"], ["Reflow Soldering"])
        skill_syncer.watch_custom_skills(conn)
        for _ in range(3):
            skill_syncer.note_description("reflow soldering experience required")
        self.assertIn("reflow soldering", self._sync(conn, self.tmp))

    def test_one_user_plus_three_postings_does_not(self):
        """One person's typing is not a market signal, however common the word is in ads."""
        conn = _StubConn(["reflow soldering"])
        skill_syncer.watch_custom_skills(conn)
        for _ in range(3):
            skill_syncer.note_description("reflow soldering experience required")
        self.assertNotIn("reflow soldering", self._sync(conn, self.tmp))

    def test_one_user_typing_a_term_five_times_is_still_one_user(self):
        conn = _StubConn(["reflow soldering"] * 5)
        self.assertNotIn("reflow soldering", self._sync(conn, self.tmp))

    def test_stopwords_short_terms_and_pii_are_never_promoted(self):
        junk = ["it", "hr", "team player", "jane@example.com", "+91 98765 43210",
                "https://github.com/jane"]
        conn = _StubConn(*[junk] * 6)
        skill_syncer.watch_custom_skills(conn)
        for _ in range(5):
            skill_syncer.note_description("IT and HR team player, see https://github.com/jane")
        self.assertEqual(self._sync(conn, self.tmp), set())

    def test_one_user_plus_two_postings_does_not(self):
        """Two employers is a coincidence. The bar is the bar."""
        conn = _StubConn(["reflow soldering"])
        skill_syncer.watch_custom_skills(conn)
        for _ in range(2):
            skill_syncer.note_description("reflow soldering experience required")
        self.assertNotIn("reflow soldering", self._sync(conn, self.tmp))

    def test_the_five_user_route_still_works_with_no_postings_at_all(self):
        conn = _StubConn(*[["reflow soldering"]] * 5)
        self.assertIn("reflow soldering", self._sync(conn, self.tmp))


class TestWiredIntoTheScrape(unittest.TestCase):
    """Read as source: importing scraper.py connects to Postgres."""

    SRC = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "scraper.py"), encoding="utf-8").read()

    def test_every_posting_is_counted_at_the_one_choke_point_that_has_the_text(self):
        i = self.SRC.index("    def enrich(self) -> None:")
        self.assertIn("note_description(", self.SRC[i:i + 4000])

    def test_the_watchlist_is_armed_before_any_target_is_scraped(self):
        i = self.SRC.index("async def main(")
        body = self.SRC[i:]
        self.assertIn("watch_custom_skills(db.conn)", body)
        self.assertLess(body.index("watch_custom_skills(db.conn)"),
                        body.index("sync_custom_skills(db.conn)"))

    def test_a_broken_syncer_import_cannot_fail_a_scrape(self):
        self.assertIn("except Exception:  # rapidfuzz missing", self.SRC)


if __name__ == "__main__":
    unittest.main()
