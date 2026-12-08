"""retire_unconfirmed_rows.classify: the policy for rows no scan can confirm."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "maintenance"))

import retire_unconfirmed_rows as R  # noqa: E402

KNOWN = {"live-co", "broken-co"}


def row(**kw):
    base = {"target_id": "live-co", "unconfirmed_days": 30.0, "health": "ok",
            "live_state": None, "live_age_days": None}
    base.update(kw)
    return base


class TestClassify(unittest.TestCase):
    def test_orphan_after_threshold(self):
        self.assertEqual(R.classify(row(target_id="gone", unconfirmed_days=15), KNOWN, 14, 21), "orphan")
        self.assertIsNone(R.classify(row(target_id="gone", unconfirmed_days=10), KNOWN, 14, 21))

    def test_healthy_target_is_left_to_the_board_diff(self):
        self.assertIsNone(R.classify(row(health="ok", unconfirmed_days=90), KNOWN, 14, 21))

    def test_failing_target_needs_the_longer_wait(self):
        for h in ("error", "timeout", "empty", "degraded", None):
            self.assertEqual(R.classify(row(target_id="broken-co", health=h, unconfirmed_days=22), KNOWN, 14, 21),
                             "failing", h)
            self.assertIsNone(R.classify(row(target_id="broken-co", health=h, unconfirmed_days=15), KNOWN, 14, 21), h)

    def test_recently_verified_open_is_never_touched(self):
        r = row(target_id="gone", unconfirmed_days=60, live_state="open", live_age_days=3)
        self.assertIsNone(R.classify(r, KNOWN, 14, 21))
        r["live_age_days"] = 40                               # an old verification no longer protects
        self.assertEqual(R.classify(r, KNOWN, 14, 21), "orphan")

    def test_closed_or_suspect_state_does_not_protect(self):
        r = row(target_id="gone", unconfirmed_days=60, live_state="suspect", live_age_days=1)
        self.assertEqual(R.classify(r, KNOWN, 14, 21), "orphan")
