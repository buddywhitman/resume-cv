"""The signed-in map's filters: what is accepted, how counts and SQL apply them."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import map_pins as P

ROWS = [("Acme", "Bengaluru", "india", 3, "data", "remote", "junior", "full_time", True, 1),
        ("Acme", "Bengaluru", "india", 5, "tech", "onsite", "senior", "contract", False, 30),
        ("Beta", "Pune", "india", 2, "tech", "hybrid", "internship", "internship", False, 7)]


class Filters(unittest.TestCase):
    def test_only_listed_values_are_accepted(self):
        got = P.parse_filters({"w": ["2"], "l": ["9"], "field": ["data,x'; drop"], "visa": ["1"], "age": ["3"],
                               "role": ["senior"], "type": [""]})
        self.assertEqual(got, {"w": 2, "field": ("data",), "visa": True, "role": ("senior",)})

    def test_counts_follow_every_filter(self):
        ix = P.build(ROWS)
        by = lambda **f: sum(P.counts(ix, f).values())
        self.assertEqual(by(), 10)
        self.assertEqual(by(field=("data",)), 3)
        self.assertEqual(by(age=7), 5)
        self.assertEqual(by(visa=True, w=2), 3)
        self.assertEqual(by(type=("contract",), role=("senior",)), 5)
        self.assertEqual(by(l=0), 2)

    def test_the_sql_takes_values_as_parameters(self):
        sql, args = P.where({"l": 2, "field": ("data",), "age": 7, "visa": True})
        self.assertEqual(sql.count("%s"), len(args))
        self.assertNotIn("data", sql)
        for query in (P.CITY_JOBS_SQL, P.JOBS_SQL, P.OFFICE_JOBS_SQL):
            self.assertIn(sql, query.format(extra=sql))


if __name__ == "__main__":
    unittest.main()
