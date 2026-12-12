"""The free tier's ten roles are one per-visitor ledger, not a per-endpoint slice."""
import unittest

import free_reveals as fr


class PickTests(unittest.TestCase):
    def test_first_visit_takes_the_best_ten(self):
        vis, fresh = fr.pick(list(range(1, 40)), set(), 10)
        self.assertEqual(vis, list(range(1, 11)))
        self.assertEqual(fresh, list(range(1, 11)))

    def test_a_different_question_does_not_reveal_new_roles_once_full(self):
        held = set(range(1, 11))
        vis, fresh = fr.pick(list(range(100, 140)), held, 10)      # other pin, other filters
        self.assertEqual(vis, [])
        self.assertEqual(fresh, [])

    def test_held_roles_stay_visible_wherever_they_are_asked_for(self):
        held = set(range(1, 11))
        vis, fresh = fr.pick([500, 3, 501, 7, 502], held, 10)
        self.assertEqual(vis, [3, 7])                               # candidate order, no new ones
        self.assertEqual(fresh, [])

    def test_partial_ledger_fills_only_the_remaining_slots(self):
        vis, fresh = fr.pick([9, 8, 7, 6, 5], {1, 2, 3, 4, 10, 11, 12, 13}, 10)
        self.assertEqual(fresh, [9, 8])
        self.assertEqual(vis, [9, 8])

    def test_duplicates_and_nulls_never_burn_slots(self):
        vis, fresh = fr.pick([1, 1, None, 2, 2], set(), 10)
        self.assertEqual(vis, [1, 2])
        self.assertEqual(fresh, [1, 2])

    def test_cap_zero_shows_nothing(self):
        self.assertEqual(fr.pick([1, 2], set(), 0), ([], []))


class VisitorKeyTests(unittest.TestCase):
    def test_signed_in_is_the_account_and_anonymous_is_a_hash_of_the_address(self):
        self.assertEqual(fr.visitor_key("user_abc", "1.2.3.4"), "u:user_abc")
        a = fr.visitor_key("dev_admin", "1.2.3.4")
        self.assertTrue(a.startswith("a:"))
        self.assertNotIn("1.2.3.4", a)
        self.assertEqual(a, fr.visitor_key("", "1.2.3.4"))
        self.assertNotEqual(a, fr.visitor_key("", "1.2.3.5"))


class _Cur:
    def __init__(self, db): self.db, self.rows = db, []
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def execute(self, sql, args=()):
        s = " ".join(sql.split())
        if s.startswith("DELETE FROM free_reveals WHERE visitor = %s") and "first_seen" not in s:
            self.db["held"].clear()
        if s.startswith("SELECT job_id"):
            self.rows = [(j,) for j in sorted(self.db["held"])]
        elif s.startswith("INSERT"):
            self.db["held"].add(args[1])
    def fetchall(self): return self.rows


class _Conn:
    def __init__(self, held=()): self.db = {"held": set(held)}; self.commits = 0
    def cursor(self): return _Cur(self.db)
    def commit(self): self.commits += 1


class AdmitTests(unittest.TestCase):
    def test_walking_pin_to_pin_never_exceeds_ten_distinct_roles(self):
        conn, seen = _Conn(), set()
        for start in range(0, 500, 7):                              # many pins / filters / sorts
            vis, withheld = fr.admit(conn, "a:x", range(start, start + 20))
            seen.update(vis)
        self.assertLessEqual(len(seen), 10)
        self.assertEqual(seen, conn.db["held"])

    def test_withheld_count_is_reported(self):
        conn = _Conn(held=range(1, 11))
        vis, withheld = fr.admit(conn, "a:x", [1, 2, 99, 98])
        self.assertEqual((vis, withheld), ([1, 2], 2))

    def test_feed_never_shows_a_free_account_nothing_while_it_has_matches(self):
        conn = _Conn(held=range(1, 11))             # the day's ten went on other roles
        vis, withheld, left = fr.admit_left(conn, "u:x", [101, 102, 103], rotate=True)
        self.assertEqual(vis, [101, 102, 103])
        self.assertLessEqual(len(conn.db["held"]), 10)

    def test_without_rotate_the_map_stays_gated(self):
        conn = _Conn(held=range(1, 11))
        vis, withheld, left = fr.admit_left(conn, "u:x:map", [101, 102])
        self.assertEqual((vis, left), ([], 0))

    def test_rotate_keeps_what_is_still_in_the_list(self):
        conn = _Conn(held=range(1, 11))
        vis, _, _ = fr.admit_left(conn, "u:x", [3, 4, 101], rotate=True)
        self.assertEqual(vis, [3, 4])               # still the same roles; no new ones let in


if __name__ == "__main__":
    unittest.main()
