"""Best match must move: a newer posting outranks an equal or slightly better older one.
The age tie-break was clipped to a constant (epoch ceiling minus now exceeded 30 bits), so the
top of a feed stayed the same for weeks."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import feed_index as fi
import suitability_scorer as sc
from test_feed_index import STUDENT, _Companies, _index, _row


def top(rows):
    ix = _index(rows)
    r = fi.Engine({}, lambda: _Companies()).run(ix, STUDENT, {"sort": "match"})
    return [int(ix.id[p]) for p in r.order]


def intern(i, days, skills=()):
    return _row(i, f"Data Engineering Intern {i}", "data_ai/data/data_eng", "Bengaluru, India", "india",
                rt="internship", emp="internship", posted_days=days, skills=list(skills))


class BestMatchRecency(unittest.TestCase):
    def test_equal_matches_are_newest_first(self):
        self.assertEqual(top([intern(1, 25), intern(2, 20), intern(3, 16)]), [3, 2, 1])

    def test_a_new_role_beats_a_stale_one_with_one_more_skill(self):
        self.assertEqual(top([intern(1, 100, ["python"]), intern(2, 2)]), [2, 1])

    def test_at_similar_age_the_better_match_still_leads(self):
        self.assertEqual(top([intern(1, 2), intern(2, 2, ["python"])]), [2, 1])


class AgeLowersTheShownScore(unittest.TestCase):
    PREFS = {"skills": ["python", "sql"], "categories": ["data_ai/data/data_eng"], "cities": ["bengaluru"]}
    META = {"category_path": "data_ai/data/data_eng", "location": "Bengaluru", "role_type": "internship"}

    def score(self, age):
        return sc.score_job_match("python sql", "Data Engineering Intern", "python sql", [],
                                  dict(self.META, age_days=age), self.PREFS)

    def test_older_never_scores_higher_and_nothing_passes_the_ceiling(self):
        scores = [self.score(d) for d in (0, 3, 5, 10, 20, 45, 90, 400)]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertLessEqual(scores[0], 98)
        self.assertLess(scores[-1], scores[0])
        self.assertEqual(self.score(0), self.score(None))   # unknown age is not penalised

    def test_the_sort_adjustment_only_ever_penalises(self):
        self.assertTrue((fi._RECENCY_PTS <= 0).all())


if __name__ == "__main__":
    unittest.main()
