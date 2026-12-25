"""company_events.py detectors: pure functions, no database. The daily job, lm_changes and the email are in
test_private_markets_db."""
import datetime as dt
import unittest

import company_events as H

D0 = dt.date(2026, 6, 1)


def mk(levels, opened=None, closed=None, patch=None):
    """Series from daily levels; the index follows the level (no source events unless set)."""
    out = [{"d": (D0 + dt.timedelta(days=i)).isoformat(), "level": lv, "index": 100.0 * lv / levels[0],
            "opened": (opened or [0] * len(levels))[i], "closed": (closed or [0] * len(levels))[i],
            "new_boards": 0, "coverage_steps": 0} for i, lv in enumerate(levels)]
    for i, kv in (patch or {}).items():
        out[i].update(kv)
    return out


class Detectors(unittest.TestCase):
    def test_a_jump_a_stop_and_a_removal(self):
        jump = H.flow_events(mk([100 + i % 3 for i in range(60)] + [140] * 3))
        self.assertEqual([(e["type"], e["confidence"]) for e in jump], [("surge", "high")])
        stop = H.flow_events(mk([100] * 48, opened=[4] * 40 + [0] * 8))
        self.assertEqual([e["type"] for e in stop], ["freeze"])
        gone = H.flow_events(mk([100] * 30 + [60] * 5, closed=[0] * 30 + [40] + [0] * 4))
        self.assertEqual([(e["type"], e["basis"]["closed_7d"]) for e in gone], [("mass_removal", 40)])
        self.assertEqual(H.flow_events(mk([100 + i % 3 for i in range(80)])), [])

    def test_short_history_is_low_confidence(self):
        self.assertEqual([e["confidence"] for e in H.flow_events(mk([100] * 12 + [140] * 2))], ["low"])

    def test_nothing_is_raised_across_a_change_on_our_side(self):
        s = mk([100 + i % 3 for i in range(60)] + [140] * 3, patch={60: {"coverage_steps": 1}})
        self.assertEqual(H.flow_events(s), [])

    def test_a_start_date_gives_the_same_recent_events(self):
        s = mk([100 + i % 3 for i in range(60)] + [140] * 3)
        start = D0 + dt.timedelta(days=50)
        self.assertEqual(H.detect_events(s, start=start), H.detect_events(s))
        self.assertEqual(H.detect_events(s, start=D0 + dt.timedelta(days=62)), [])       # it began on day 60

    def test_one_place_a_day(self):
        geo = [H._event("new_geography", D0, n, "medium", scope=s, place=p, roles=n) for s, p, n in
               (("city", "warsaw", 7), ("country", "poland", 7), ("country", "italy", 3))]
        b = H.one_place_a_day(geo)
        self.assertEqual((len(b), b[0]["basis"]["place"], b[0]["basis"]["city_name"], b[0]["basis"]["also"]), (1, "poland", "warsaw", ["italy"]))

    def test_a_board_added_in_the_baseline_is_not_a_freeze(self):
        # 120 roles read on the day a board was added are not 120 openings, so the quiet week after is no freeze
        n = 40
        opened = [0] * n + [0] * 8
        opened[30] = 120
        lv = [40] * 30 + [160] * 18
        s = mk(lv, opened=opened, patch={30: {"new_boards": 1, "index": 100.0}})
        self.assertNotIn("freeze", {e["type"] for e in H.flow_events(s)})
        self.assertIn("freeze", {e["type"] for e in H.flow_events(mk([100] * 48, opened=opened))})

    def test_mix_events_need_a_steady_source_and_a_real_place(self):
        def rows(place):
            return [{"d": (D0 + dt.timedelta(days=i)).isoformat(), "observed": True, "by_city": {}, "by_seniority": {},
                     "by_country": {"us": 50, **({place: 5} if i == 40 else {})}} for i in range(41)]
        s = mk([50] * 41)
        self.assertEqual([e["type"] for e in H.detect_events(s, rows("japan"))], ["new_geography"])
        self.assertEqual(H.detect_events(mk([50] * 41, patch={39: {"new_boards": 1}}), rows("japan")), [])
        for word in ("remote", "2 Locations", "multiple"):
            self.assertEqual(H.detect_events(s, rows(word)), [])


if __name__ == "__main__":
    unittest.main()
